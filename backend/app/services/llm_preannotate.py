"""大模型预标注：用当前账号配置的 OpenAI 兼容模型生成候选要素与关系。

模型输出经服务端校验/规范化后才返回：文本必须能在原文中逐字定位（计算 Unicode 码点偏移），
标签/子类型/关系类型必须在 v1.2 标签体系内，无法定位或越界的项直接丢弃。
任何失败由接口层回退到规则引擎（preannotate.suggest_annotations）。
"""
import json
import re
from typing import Any

from ..label_taxonomy import GM_SUBTYPES, NON_PROP_TYPES, PROP_TYPES, RELATION_TYPES
from . import llm_provider

MAX_ELEMENTS = 200
MAX_RELATIONS = 200
MAX_DOCUMENT_CHARS = 12000

SYSTEM_PROMPT = """你是“裁判文书法律论证结构标注”助教。请从用户给出的裁判理由原文中切分要素并给出标签，只输出一个 JSON 对象，不要 markdown 或解释：
{"elements":[{"text":"原文中的连续片段（必须与原文逐字一致）","type_code":"...","subtype_code":"...","confidence":"high|medium|low","reason":"命中依据"}],"relations":[{"type":"S|A|M|J|I","from_index":0,"to_index":1,"confidence":"high|medium|low","reason":"依据"}]}
标签体系（v1.2）：
- SF 个别事实判断；GF 一般事实判断；
- SM 个别规范判断（subtype_code 留空，或填 "SM-C" 表示合同及合同解释）；
- GM 一般规范判断（subtype_code 必填：GM-L 法律条文 / GM-I 法律解释 / GM-U 习惯与行业惯例 / GM-M 道德与价值观念 / GM-O 其他规范判断）；
- IS 争议焦点；AS 态度声明；SS 总结性陈述；JG 判决依据；JD 判决结果；Non-O 其它非论证成分。
要求：
1. elements 按原文出现顺序排列、互不重叠；text 必须是从原文原样复制的连续片段（不改写、不加省略号），保留必要标点。
2. 颗粒度以完整句子或分句为准，不要整段笼统标注。
3. relations 仅在文本有明确提示（如“因此/据此/所以/故/由此可见/足以证明”引出的支持关系）时给出；from_index、to_index 是 elements 数组的 0 基下标且不能相同；没有把握就不给。
4. 全部使用中文；不得编造原文中不存在的文字。
5. confidence 含义：high=典型表述、把握大；medium=较可能；low=不确定、需人工确认。
6. reason 用简短中文说明依据（不超过 30 字），例如“命中‘因此’过渡词，前项支持后项”。
7. 最多给出 60 条要素；同一段文字只给一个最贴切的标签；没有合适标签时宁可不出候选。
8. 关系建议以 S（支持）为主；只有原文存在明确反驳/否定表述时才给 A（反对）；不要臆测其他关系类型。"""


def _extract_json(text: str) -> Any:
    raw = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        raw = raw[start:end + 1]
    return json.loads(raw)


def _confidence(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in {"high", "medium", "low"}:
        return text
    if text in {"高", "高置信"}:
        return "high"
    if text in {"中", "中置信"}:
        return "medium"
    if text in {"低", "低置信"}:
        return "low"
    return "medium"


def _normalize_label(type_code: Any, subtype: Any) -> tuple[str, str | None] | None:
    code = str(type_code or "").strip()
    sub = str(subtype or "").strip() or None
    if code not in (PROP_TYPES | NON_PROP_TYPES):
        return None
    if code == "GM":
        if sub not in GM_SUBTYPES:
            matched = next((candidate for candidate in sorted(GM_SUBTYPES) if sub and candidate in sub), None)
            sub = matched or "GM-O"
        return code, sub
    if code == "SM":
        return code, ("SM-C" if sub and "SM-C" in sub else None)
    return code, None


def _locate(document: str, text: str, cursor: int) -> int:
    start = document.find(text, cursor)
    if start < 0:
        start = document.find(text)
    return start


def normalize_llm_suggestions(document: str, data: Any) -> dict:
    """校验并规范化模型输出，返回与规则引擎同结构的 elements / relations。"""
    if not isinstance(data, dict):
        raise ValueError("大模型返回格式无效")
    raw_elements = data.get("elements")
    if not isinstance(raw_elements, list):
        raise ValueError("大模型返回缺少 elements 数组")

    elements: list[dict] = []
    seen_spans: set[tuple[int, int]] = set()
    raw_to_old: dict[int, int] = {}
    cursor = 0
    for raw_index, item in enumerate(raw_elements[:MAX_ELEMENTS * 2]):
        if len(elements) >= MAX_ELEMENTS:
            break
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        text = text.strip()
        if len(text) > 5000:
            continue
        start = _locate(document, text, cursor)
        if start < 0:
            continue
        end = start + len(text)
        if (start, end) in seen_spans:
            continue
        label = _normalize_label(
            item.get("type_code") or item.get("type"),
            item.get("subtype_code") or item.get("subtype"),
        )
        if label is None:
            continue
        seen_spans.add((start, end))
        cursor = max(cursor, start)
        raw_to_old[raw_index] = len(elements)
        reason = str(item.get("reason") or "").strip()[:300] or "大模型建议，请人工确认"
        element: dict[str, Any] = {
            "text": text,
            "char_start": start,
            "char_end": end,
            "type_code": label[0],
            "confidence": _confidence(item.get("confidence")),
            "reason": reason,
        }
        if label[1]:
            element["subtype_code"] = label[1]
        elements.append(element)
    if not elements:
        raise ValueError("大模型未返回可定位的候选要素")

    # 按原文出现顺序排序，并建立 旧下标 -> 新下标 映射（关系建议随之重映射）
    order = sorted(range(len(elements)), key=lambda i: elements[i]["char_start"])
    old_to_new = {old: new for new, old in enumerate(order)}
    elements = [elements[i] for i in order]

    relations: list[dict] = []
    raw_relations = data.get("relations")
    if isinstance(raw_relations, list):
        for item in raw_relations[:MAX_RELATIONS * 2]:
            if len(relations) >= MAX_RELATIONS:
                break
            if not isinstance(item, dict):
                continue
            rel_type = str(item.get("type") or "").strip().upper()
            if rel_type not in RELATION_TYPES:
                continue
            raw_from, raw_to = item.get("from_index"), item.get("to_index")
            if isinstance(raw_from, bool) or isinstance(raw_to, bool):
                continue
            if not isinstance(raw_from, int) or not isinstance(raw_to, int):
                continue
            if raw_from not in raw_to_old or raw_to not in raw_to_old:
                continue
            from_index = old_to_new[raw_to_old[raw_from]]
            to_index = old_to_new[raw_to_old[raw_to]]
            if from_index == to_index:
                continue
            if any(r["type"] == rel_type and r["from_index"] == from_index
                   and r["to_index"] == to_index for r in relations):
                continue
            reason = str(item.get("reason") or "").strip()[:300] or "大模型建议，请人工确认"
            relations.append({
                "type": rel_type,
                "from_index": from_index,
                "to_index": to_index,
                "confidence": _confidence(item.get("confidence")),
                "reason": reason,
            })

    return {"elements": elements, "relations": relations, "engine": "llm"}


def suggest_with_llm(document: str, settings: dict) -> dict:
    """调用大模型生成候选；失败抛出异常，由接口层回退规则引擎。"""
    excerpt = (document or "")[:MAX_DOCUMENT_CHARS]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"document_content": excerpt}, ensure_ascii=False)},
    ]
    content = llm_provider.chat_completion(messages, settings=settings)
    data = _extract_json(content)
    result = normalize_llm_suggestions(document, data)
    result["llm_model"] = str(settings.get("model") or "")
    return result
