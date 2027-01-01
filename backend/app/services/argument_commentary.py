"""AI 论证讲评：离线规则模板讲评 + 可选 LLM 增强（失败自动回退模板）。"""
import json
import re
from collections import Counter
from typing import Any

from . import llm_provider
from .counterfactual import analyze_counterfactual

PROP_CODES = {"SF", "GF", "SM", "GM"}
DISCLAIMER = "讲评由规则模板或可选模型基于标注结构生成，仅供教学参考，不构成法律意见。"

COMMENTARY_SECTION_IDS = ["overview", "chains", "critical", "suggestions", "guide_tip"]

# 内置 system 提示词：角色/约束 + v1.2 关系语义 + 五节固定输出结构 + 写作规则
COMMENTARY_SYSTEM_PROMPT = """你是“裁判文书法律论证结构标注”教学助教。你只能依据用户消息给出的要素清单（P 序号、标签、文本）、关系表达式（S/A/J/M/I）与结构分析摘要（analysis）生成讲评：
- 不得引用未给出的 P 编号，不得虚构要素或关系；
- 不得对案件裁判结果、法律适用或当事人胜负作对错评价。

【关系语义】
- S(a,b)：a 支持 b（a 为理由，b 为被支持者）；A(a,b)：a 反对 b；
- M(a,b)：个别判断与一般判断的匹配；J(a1..an)：缺一不可的组合（合取）；I(a1..an)：同一判断的多种表述（析取）。
- S(J(P8,P9),P12) 表示 P8、P9 缺一不可地共同支持 P12；S(P1,P3) 与 S(P2,P3) 是两条独立支持，互为可替代前提。
- 结论性要素 = SM/SM-C 类型要素，或 S 关系指向的命题；status 取值：supported（有支撑）、contested（被反对）、unsupported（无支持）。

【输出格式】只输出一个 JSON 对象，不要 markdown、不要额外解释：
{"sections":[
 {"id":"overview","title":"结构概览","items":[{"text":"……","refs":[]}]},
 {"id":"chains","title":"推理链讲解","items":[...]},
 {"id":"critical","title":"关键前提与脆弱点","items":[...]},
 {"id":"suggestions","title":"改进建议","items":[...]},
 {"id":"guide_tip","title":"指南要点提示","items":[...]}
]}
要求：
1. 五个 id 必须齐全且顺序如上，每节 1–4 条，每条一句话、简洁明确。
2. refs 只能填真实存在且在正文中提到过的 P 序号（整数数组），没有引用时填 []。
3. 使用指南术语：要素、要素标签、支持关系、反对关系、组合关系、匹配关系、关键前提、可替代前提、单点依赖。
4. 推理链要说明谁通过什么关系支持谁；涉及 J 时点明“缺一不可”，同一结论有 2 条以上独立支持时点明“可替代”。
5. 关键前提 / 可替代前提 / 单点依赖必须以结构分析摘要 analysis 为准，不要自行改变结论。
6. 若某节没有可讲内容（如尚未标注关系），写一条说明现状的话，例如“尚未标注关系，无法形成推理链”。
7. 不要输出“作为 AI”“仅供参考”等套话；不要给出法律结论对错的判断。"""


def _llm_configured() -> bool:
    return llm_provider.llm_configured()


def _chat_completion(messages: list[dict], timeout: float | None = None,
                     settings: dict | None = None) -> str:
    return llm_provider.chat_completion(messages, timeout=timeout, settings=settings)


def _format_relation(node: dict) -> str:
    parts = []
    for arg in node.get("args", []) or []:
        if isinstance(arg, dict):
            parts.append(_format_relation(arg))
        elif isinstance(arg, int) and not isinstance(arg, bool):
            parts.append(f"P{arg + 1}")
        else:
            parts.append("?")
    return f"{node.get('type', '?')}({','.join(parts)})"


def _walk_nodes(value: Any):
    if not isinstance(value, dict):
        return
    yield value
    for arg in value.get("args", []) or []:
        if isinstance(arg, dict):
            yield from _walk_nodes(arg)


def _collect_relation_leaves(relations: list, prop_count: int) -> set[int]:
    leaves: set[int] = set()

    def visit(value: Any) -> None:
        if isinstance(value, int) and not isinstance(value, bool):
            if 0 <= value < prop_count:
                leaves.add(value)
        elif isinstance(value, dict):
            for arg in value.get("args", []) or []:
                visit(arg)

    for relation in relations:
        visit(relation)
    return leaves


def _dedupe_items(items: list[dict]) -> list[dict]:
    result: list[dict] = []
    seen: set[tuple] = set()
    for item in items:
        key = (item["text"], tuple(item["refs"]))
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


def _template_base(payload: dict[str, Any], llm_available: bool) -> dict[str, Any]:
    propositions = payload.get("propositions", []) if isinstance(payload, dict) else []
    relations = payload.get("relations", []) if isinstance(payload, dict) else []
    if not isinstance(propositions, list):
        propositions = []
    if not isinstance(relations, list):
        relations = []
    propositions = [item for item in propositions if isinstance(item, dict)]
    relations = [item for item in relations if isinstance(item, dict)]
    prop_count = len(propositions)
    cf = analyze_counterfactual({"propositions": propositions, "relations": relations})
    conclusions = cf["conclusions"]

    relation_nodes = [node for relation in relations for node in _walk_nodes(relation)]
    relation_types = Counter(str(node.get("type", "?")) for node in relation_nodes)
    type_counts = Counter(str(item.get("type_code") or item.get("type") or "?") for item in propositions)

    # 1. 概览
    overview_text = f"当前共标注 {prop_count} 个要素、{len(relations)} 条根关系。"
    if conclusions:
        conclusion_seqs = "、".join(f"P{item['seq']}" for item in conclusions)
        overview_text += f"识别到结论性要素：{conclusion_seqs}。"
    else:
        overview_text += "当前尚未识别到结论性要素（SM 或支持关系的目标命题）。"
    if relation_types:
        overview_text += "关系类型分布：" + "、".join(f"{key}×{value}" for key, value in relation_types.items()) + "。"
    sections = [{
        "id": "overview",
        "title": "结构概览",
        "items": [{"text": overview_text, "refs": []}],
    }]

    # 2. 推理链讲解
    chain_items: list[dict] = []
    for conclusion in conclusions:
        seq = conclusion["seq"]
        if not conclusion["supporters"]:
            if conclusion["status"] == "unsupported":
                chain_items.append({
                    "text": f"P{seq} 是结论性要素，但当前没有支持关系。",
                    "refs": [seq],
                })
            continue
        for supporter in conclusion["supporters"]:
            premises = supporter["premises"]
            premise_text = "、".join(f"P{p}" for p in premises) if premises else "（无命题前提）"
            suffix = ""
            if "J(" in supporter["expression"]:
                suffix = "（组合关系 J：缺一不可）"
            elif conclusion["support_count"] >= 2:
                suffix = "（独立支持：任一前提可替代）"
            if supporter["attacked"]:
                suffix += "；存在反对关系提示"
            chain_items.append({
                "text": f"{premise_text} 通过 {supporter['expression']} 支持 P{seq}{suffix}。",
                "refs": sorted(set(premises + [seq])),
            })
    if not chain_items:
        chain_items.append({"text": "尚未形成可讲解的推理链，请先标注支持/组合/匹配等关系。", "refs": []})
    sections.append({"id": "chains", "title": "推理链讲解", "items": _dedupe_items(chain_items)})

    # 3. 关键前提与脆弱点
    critical_items: list[dict] = []
    for item in cf["critical_propositions"]:
        affects = "、".join(f"P{seq}" for seq in item["affects"])
        critical_items.append({
            "text": f"P{item['seq']} 是关键前提：移除后会导致 {affects} 失去支撑。",
            "refs": sorted(set([item["seq"], *item["affects"]])),
        })
    for item in cf["substitutable_propositions"]:
        targets = "、".join(f"P{seq}" for seq in item["targets"])
        critical_items.append({
            "text": f"P{item['seq']} 为可替代前提：移除后仍由其他支持关系维持 {targets}。",
            "refs": sorted(set([item["seq"], *item["targets"]])),
        })
    for item in cf["critical_relations"]:
        affects = "、".join(f"P{seq}" for seq in item["affects"])
        critical_items.append({
            "text": f"支持关系 {item['expression']} 是关键关系：移除后 {affects} 失去支撑。",
            "refs": list(item["affects"]),
        })
    if cf["single_point_conclusions"]:
        seqs = "、".join(f"P{seq}" for seq in cf["single_point_conclusions"])
        critical_items.append({
            "text": f"存在单点依赖结论：{seqs} 目前只由一条支持关系支撑，需重点复核。",
            "refs": list(cf["single_point_conclusions"]),
        })
    if not critical_items:
        critical_items.append({"text": "未发现单点依赖的关键前提，结构较为稳健。", "refs": []})
    sections.append({"id": "critical", "title": "关键前提与脆弱点", "items": _dedupe_items(critical_items)})

    # 4. 改进建议
    suggestion_items: list[dict] = []
    referenced = _collect_relation_leaves(relations, prop_count)
    types = [str(item.get("type_code") or item.get("type") or "?") for item in propositions]
    for index, item in enumerate(propositions):
        code = types[index]
        if code in PROP_CODES and index not in referenced and code != "SM":
            suggestion_items.append({
                "text": f"P{index + 1} 未参与任何关系，可考虑补充支持/匹配关系。",
                "refs": [index + 1],
            })
    for conclusion in conclusions:
        if conclusion["type_code"] == "SM" and conclusion["support_count"] == 0:
            suggestion_items.append({
                "text": f"P{conclusion['seq']} 是个别规范判断（结论性要素），尚未接入支持关系，建议补充 S/J/M 关系。",
                "refs": [conclusion["seq"]],
            })
    has_general = any(code in {"GM", "GF"} for code in types)
    has_individual = any(code in {"SF", "SM"} for code in types)
    has_match = any(node.get("type") == "M" for node in relation_nodes)
    if has_general and has_individual and not has_match:
        refs = [index + 1 for index, code in enumerate(types) if code in {"GM", "GF", "SF", "SM"}]
        suggestion_items.append({
            "text": "存在一般判断与个别判断，但尚未标注匹配关系 M，可考虑补充规范—事实匹配。",
            "refs": refs,
        })
    root_expressions = [_format_relation(relation) for relation in relations]
    duplicates = sorted(expr for expr, count in Counter(root_expressions).items() if count > 1)
    if duplicates:
        suggestion_items.append({
            "text": "存在重复的关系表达式：" + "、".join(duplicates) + "。",
            "refs": [],
        })
    if not suggestion_items:
        suggestion_items.append({"text": "当前结构没有明显待改进项。", "refs": []})
    sections.append({"id": "suggestions", "title": "改进建议", "items": _dedupe_items(suggestion_items)})

    # 5. 指南要点
    has_joint_support = any(
        node.get("type") == "S"
        and len(node.get("args", []) or []) >= 2
        and isinstance(node["args"][0], dict)
        and node["args"][0].get("type") == "J"
        for node in relation_nodes
    )
    if has_joint_support:
        tip = ("指南提示：S(J(P1,P2),P3) 表示 P1、P2 缺一不可地共同支持 P3；"
               "若 P1、P2 各自独立支持 P3，应拆成两条 S 关系而非组合关系。")
    else:
        tip = ("指南提示：S/A/M 恰有两个参数，J/I 至少两个参数；"
               "嵌套关系请保持括号层级与逻辑层级一致，先标要素再标关系。")
    sections.append({
        "id": "guide_tip",
        "title": "指南要点提示",
        "items": [{"text": tip, "refs": []}],
    })

    return {
        "mode": "template",
        "llm_used": False,
        "llm_available": llm_available,
        "sections": sections,
        "disclaimer": DISCLAIMER,
    }


def build_template_commentary(payload: dict[str, Any]) -> dict[str, Any]:
    return _template_base(payload, _llm_configured())


def _parse_llm_sections(content: str, prop_count: int) -> list[dict]:
    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    data = json.loads(text)
    raw_sections = data.get("sections") if isinstance(data, dict) else None
    if not isinstance(raw_sections, list) or not raw_sections:
        raise ValueError("LLM 返回 sections 无效")
    sections: list[dict] = []
    for section in raw_sections:
        if not isinstance(section, dict):
            continue
        raw_items = section.get("items")
        if not isinstance(raw_items, list):
            continue
        items = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            text_value = item.get("text")
            if not isinstance(text_value, str) or not text_value.strip():
                continue
            refs = []
            for ref in item.get("refs", []) or []:
                if isinstance(ref, int) and not isinstance(ref, bool) and 1 <= ref <= prop_count:
                    if ref not in refs:
                        refs.append(ref)
            items.append({"text": text_value.strip(), "refs": refs})
        if items:
            sections.append({
                "id": str(section.get("id") or f"section_{len(sections) + 1}"),
                "title": str(section.get("title") or "讲评"),
                "items": items,
            })
    if not sections:
        raise ValueError("LLM 返回内容为空")
    return sections


def _analysis_summary(payload: dict[str, Any]) -> dict[str, Any]:
    """把反事实/结构分析结果整理成给模型的结构化事实（P 序号均为 1 基）。"""
    analysis = analyze_counterfactual(payload if isinstance(payload, dict) else {})
    return {
        "conclusions": [
            {
                "seq": item["seq"],
                "type_code": item["type_code"],
                "status": item["status"],
                "support_count": item["support_count"],
                "supporters": [
                    {"expression": supporter["expression"], "premises": supporter["premises"],
                     "attacked": supporter["attacked"]}
                    for supporter in item["supporters"]
                ],
            }
            for item in analysis["conclusions"]
        ],
        "critical_propositions": [
            {"seq": item["seq"], "affects": item["affects"]} for item in analysis["critical_propositions"]
        ],
        "substitutable_propositions": [
            {"seq": item["seq"], "targets": item["targets"]} for item in analysis["substitutable_propositions"]
        ],
        "critical_relations": [
            {"expression": item["expression"], "affects": item["affects"]} for item in analysis["critical_relations"]
        ],
        "single_point_conclusions": analysis["single_point_conclusions"],
    }


def _merge_template_sections(sections: list[dict], template_sections: list[dict]) -> list[dict]:
    """保证五节齐全有序：模型给出的节优先，缺失的节用离线模板补齐，额外的自定义节附在最后。"""
    by_id: dict[str, dict] = {}
    for section in sections:
        by_id.setdefault(str(section.get("id") or ""), section)
    template_by_id = {section["id"]: section for section in template_sections}
    merged: list[dict] = []
    for section_id in COMMENTARY_SECTION_IDS:
        if section_id in by_id:
            merged.append(by_id[section_id])
        elif section_id in template_by_id:
            merged.append(template_by_id[section_id])
    for section in sections:
        if str(section.get("id") or "") not in COMMENTARY_SECTION_IDS:
            merged.append(section)
    return merged


def _build_messages(payload: dict[str, Any], template: dict[str, Any]) -> list[dict]:
    propositions = payload.get("propositions", []) if isinstance(payload, dict) else []
    relations = payload.get("relations", []) if isinstance(payload, dict) else []
    props_summary = [{
        "seq": index + 1,
        "type_code": item.get("type_code") or item.get("type"),
        "subtype_code": item.get("subtype_code") or item.get("subtype"),
        "text": item.get("text", ""),
    } for index, item in enumerate(propositions if isinstance(propositions, list) else [])
        if isinstance(item, dict)]
    relation_exprs = [_format_relation(relation) for relation in (relations if isinstance(relations, list) else [])
                      if isinstance(relation, dict)]
    user = json.dumps({
        "propositions": props_summary,
        "relations": relation_exprs,
        "analysis": _analysis_summary(payload),
        "base_notes": [item["text"] for section in template["sections"] for item in section["items"]][:12],
    }, ensure_ascii=False)
    return [
        {"role": "system", "content": COMMENTARY_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def generate_commentary(payload: dict[str, Any], use_llm: bool = False,
                        llm_settings: dict | None = None) -> dict[str, Any]:
    """生成讲评。

    llm_settings 为空时沿用环境变量配置（兼容旧调用）；传入时使用调用方给出的生效配置
    （接口层传入「账号保存的配置 / 环境变量」合并结果）。
    """
    if llm_settings is None:
        available = _llm_configured()
    else:
        available = llm_provider.is_configured(llm_settings)
    template = _template_base(payload, available)
    if not use_llm:
        return template
    if not available:
        result = dict(template)
        result["fallback_reason"] = (
            "未配置大模型（LLM_BASE_URL / LLM_MODEL），已使用离线模板"
            if llm_settings is None
            else "当前账号尚未配置大模型（接口地址 / 模型），已使用离线模板"
        )
        return result
    try:
        messages = _build_messages(payload, template)
        content = (_chat_completion(messages, settings=llm_settings)
                   if llm_settings is not None else _chat_completion(messages))
        prop_count = len([item for item in payload.get("propositions", []) if isinstance(item, dict)]) \
            if isinstance(payload, dict) and isinstance(payload.get("propositions"), list) else 0
        sections = _parse_llm_sections(content, prop_count)
        sections = _merge_template_sections(sections, template["sections"])
        result = {
            **template,
            "mode": "llm",
            "llm_used": True,
            "llm_available": True,
            "sections": sections,
        }
        if llm_settings is not None:
            result["llm_model"] = str(llm_settings.get("model") or "")
        return result
    except Exception as exc:  # noqa: BLE001 - 任何异常都必须回退模板
        result = dict(template)
        result.update({
            "mode": "template",
            "llm_used": False,
            "llm_available": True,
            "fallback_reason": f"大模型调用失败，已回退离线模板：{exc}",
        })
        return result
