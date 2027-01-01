"""论证反事实分析：模拟移除要素/关系，识别关键前提与可替代前提。

语义约定（可解释、确定）：
- P_i 成立 = 该命题仍在存活集合中；
- J 全部参数成立才成立（缺一不可）；I 任一参数存活即成立；M/S/A 两端都成立。
- 支持来自 S 关系；A 关系作为 attacked / contested 标记，不自动取消结构支持。
- 仅基于标注结构本身，不构成法律评价。
"""
from collections import defaultdict
from typing import Any

DISCLAIMER = "以上仅为基于标注结构的反事实分析，不构成法律评价。"


def _expr(node: dict) -> str:
    parts = []
    for arg in node.get("args", []) or []:
        if isinstance(arg, dict):
            parts.append(_expr(arg))
        elif isinstance(arg, int) and not isinstance(arg, bool):
            parts.append(f"P{arg + 1}")
        else:
            parts.append("?")
    return f"{node.get('type', '?')}({','.join(parts)})"


def _walk(node: Any):
    if not isinstance(node, dict):
        return
    yield node
    for arg in node.get("args", []) or []:
        if isinstance(arg, dict):
            yield from _walk(arg)


def _leaves(value: Any, prop_count: int) -> list[int]:
    found: list[int] = []
    seen: set[int] = set()

    def visit(item: Any) -> None:
        if isinstance(item, int) and not isinstance(item, bool):
            if 0 <= item < prop_count and item not in seen:
                seen.add(item)
                found.append(item)
        elif isinstance(item, dict):
            for arg in item.get("args", []) or []:
                visit(arg)

    visit(value)
    return found


def _holds(value: Any, alive: set[int], prop_count: int) -> bool:
    if isinstance(value, int) and not isinstance(value, bool):
        return 0 <= value < prop_count and value in alive
    if not isinstance(value, dict):
        return False
    rel_type = value.get("type")
    args = value.get("args", []) or []
    if rel_type == "J":
        return len(args) >= 2 and all(_holds(arg, alive, prop_count) for arg in args)
    if rel_type == "I":
        return len(args) >= 2 and any(_holds(arg, alive, prop_count) for arg in args)
    if rel_type in {"M", "S", "A"}:
        return len(args) >= 2 and all(_holds(arg, alive, prop_count) for arg in args)
    return False


def _unique_nodes(relations: list) -> dict[str, dict]:
    nodes: dict[str, dict] = {}
    for relation in relations:
        if not isinstance(relation, dict):
            continue
        for node in _walk(relation):
            expression = _expr(node)
            if expression not in nodes:
                nodes[expression] = node
    return nodes


def _compute_states(propositions: list[dict], nodes: dict[str, dict], alive: set[int]) -> dict:
    prop_count = len(propositions)
    supporters_by_target: dict[int, list[dict]] = defaultdict(list)
    attacked_props: set[int] = set()
    attacked_exprs: set[str] = set()

    for expression, node in nodes.items():
        if node.get("type") != "A":
            continue
        args = node.get("args", []) or []
        if len(args) >= 2 and _holds(args[0], alive, prop_count) and _holds(args[1], alive, prop_count):
            if isinstance(args[1], dict):
                attacked_exprs.add(_expr(args[1]))
            for index in _leaves(args[1], prop_count):
                if index in alive:
                    attacked_props.add(index)

    for expression, node in nodes.items():
        if node.get("type") != "S":
            continue
        args = node.get("args", []) or []
        if len(args) < 2 or not _holds(args[0], alive, prop_count) or not _holds(args[1], alive, prop_count):
            continue
        premises = [index + 1 for index in _leaves(args[0], prop_count) if index in alive]
        for target in _leaves(args[1], prop_count):
            if target not in alive:
                continue
            attacked = (target in attacked_props or expression in attacked_exprs
                        or (isinstance(args[1], dict) and _expr(args[1]) in attacked_exprs))
            supporters_by_target[target].append({
                "expression": expression,
                "premises": premises,
                "attacked": attacked,
            })

    conclusion_indexes = {index for index, item in enumerate(propositions)
                          if (item.get("type_code") or item.get("type")) == "SM"}
    for node in nodes.values():
        if node.get("type") == "S":
            args = node.get("args", []) or []
            if len(args) >= 2:
                conclusion_indexes.update(_leaves(args[1], prop_count))

    conclusions: list[dict] = []
    for index in sorted(conclusion_indexes):
        if not (0 <= index < prop_count) or index not in alive:
            continue
        item = propositions[index]
        support = supporters_by_target.get(index, [])
        attacked = index in attacked_props or any(entry["attacked"] for entry in support)
        status = "contested" if attacked else ("supported" if support else "unsupported")
        conclusions.append({
            "index": index,
            "seq": index + 1,
            "text": item.get("text", ""),
            "type_code": item.get("type_code") or item.get("type"),
            "status": status,
            "support_count": len(support),
            "supporters": support,
        })

    return {
        "conclusions": conclusions,
        "supporters_by_target": dict(supporters_by_target),
        "attacked_props": attacked_props,
        "attacked_exprs": attacked_exprs,
    }


def analyze_counterfactual(payload: dict[str, Any]) -> dict[str, Any]:
    propositions = payload.get("propositions", []) if isinstance(payload, dict) else []
    relations = payload.get("relations", []) if isinstance(payload, dict) else []
    if not isinstance(propositions, list):
        propositions = []
    if not isinstance(relations, list):
        relations = []
    propositions = [item for item in propositions if isinstance(item, dict)]
    relations = [item for item in relations if isinstance(item, dict)]
    prop_count = len(propositions)
    all_alive = set(range(prop_count))
    nodes = _unique_nodes(relations)
    baseline = _compute_states(propositions, nodes, all_alive)
    baseline_conclusions = baseline["conclusions"]
    baseline_by_seq = {item["seq"]: item for item in baseline_conclusions}

    # 关键命题：移除后导致其他结论失去全部支持
    critical: list[dict] = []
    critical_seqs: set[int] = set()
    for index in range(prop_count):
        alive = all_alive - {index}
        after = _compute_states(propositions, nodes, alive)
        after_by_seq = {item["seq"]: item for item in after["conclusions"]}
        affects = []
        for seq, before_item in baseline_by_seq.items():
            if seq == index + 1:
                continue
            if before_item["support_count"] <= 0:
                continue
            after_item = after_by_seq.get(seq)
            if after_item is None or after_item["support_count"] == 0:
                affects.append(seq)
        if affects:
            critical_seqs.add(index + 1)
            critical.append({
                "index": index,
                "seq": index + 1,
                "text": propositions[index].get("text", ""),
                "affects": sorted(affects),
            })

    # 可替代命题：参与支持、但移除后不影响任何结论
    premise_targets: dict[int, set[int]] = defaultdict(set)
    for target_index, supporters in baseline["supporters_by_target"].items():
        for supporter in supporters:
            for premise_seq in supporter["premises"]:
                premise_targets[premise_seq].add(target_index + 1)
    substitutable = []
    for seq, targets in sorted(premise_targets.items()):
        if seq in critical_seqs:
            continue
        index = seq - 1
        if not (0 <= index < prop_count):
            continue
        substitutable.append({
            "index": index,
            "seq": seq,
            "text": propositions[index].get("text", ""),
            "targets": sorted(targets),
        })

    # 关键关系：移除某条根关系表达式后结论失去全部支持
    critical_relations = []
    for index, relation in enumerate(relations):
        expression = _expr(relation)
        reduced_nodes = {key: value for key, value in nodes.items() if key != expression}
        after = _compute_states(propositions, reduced_nodes, all_alive)
        after_by_seq = {item["seq"]: item for item in after["conclusions"]}
        affects = []
        for seq, before_item in baseline_by_seq.items():
            if before_item["support_count"] <= 0:
                continue
            after_item = after_by_seq.get(seq)
            if after_item is None or after_item["support_count"] == 0:
                affects.append(seq)
        if affects:
            critical_relations.append({
                "index": index,
                "expression": expression,
                "affects": sorted(affects),
            })

    single_point = [item["seq"] for item in baseline_conclusions
                    if item["support_count"] == 1 and item["status"] in {"supported", "contested"}]

    teaching_notes: list[str] = []
    for conclusion in baseline_conclusions:
        for supporter in conclusion["supporters"]:
            node = nodes.get(supporter["expression"])
            if not node:
                continue
            args = node.get("args", []) or []
            if node.get("type") == "S" and len(args) >= 2 and isinstance(args[0], dict) \
                    and args[0].get("type") == "J":
                leaves = _leaves(args[0], prop_count)
                premise_text = "、".join(f"P{i + 1}" for i in leaves)
                note = (f"组合提示：{premise_text} 通过组合关系 J 共同支持 P{conclusion['seq']}，"
                        "任一组合前提缺失都会使结论失去支撑（缺一不可）。")
                if note not in teaching_notes:
                    teaching_notes.append(note)
        if conclusion["support_count"] >= 2:
            note = (f"独立支持提示：P{conclusion['seq']} 同时受到 {conclusion['support_count']} 条支持关系支持，"
                    "移除其中一条前提仍可由其他支持维持（可替代前提）。")
            if note not in teaching_notes:
                teaching_notes.append(note)

    return {
        "conclusions": baseline_conclusions,
        "critical_propositions": critical,
        "substitutable_propositions": substitutable,
        "critical_relations": critical_relations,
        "single_point_conclusions": single_point,
        "teaching_notes": teaching_notes,
        "disclaimer": DISCLAIMER,
    }


def simulate_remove(payload: dict[str, Any], action: dict[str, Any]) -> dict[str, Any]:
    propositions = payload.get("propositions", []) if isinstance(payload, dict) else []
    relations = payload.get("relations", []) if isinstance(payload, dict) else []
    if not isinstance(propositions, list):
        propositions = []
    if not isinstance(relations, list):
        relations = []
    propositions = [item for item in propositions if isinstance(item, dict)]
    relations = [item for item in relations if isinstance(item, dict)]
    prop_count = len(propositions)
    kind = action.get("kind")
    index = action.get("index")
    if isinstance(index, bool) or not isinstance(index, int):
        raise ValueError("无效的反事实动作下标")
    all_alive = set(range(prop_count))
    nodes = _unique_nodes(relations)
    baseline = _compute_states(propositions, nodes, all_alive)
    before_by_seq = {item["seq"]: item for item in baseline["conclusions"]}

    if kind == "proposition":
        if not (0 <= index < prop_count):
            raise ValueError("要移除的命题下标越界")
        alive = all_alive - {index}
        after = _compute_states(propositions, nodes, alive)
        removed_label = f"P{index + 1}"
    elif kind == "relation":
        if not (0 <= index < len(relations)):
            raise ValueError("要移除的关系下标越界")
        removed_expression = _expr(relations[index])
        reduced_nodes = {key: value for key, value in nodes.items() if key != removed_expression}
        after = _compute_states(propositions, reduced_nodes, all_alive)
        removed_label = f"关系 {removed_expression}"
    else:
        raise ValueError("反事实动作类型无效")

    after_conclusions = after["conclusions"]
    after_by_seq = {item["seq"]: item for item in after_conclusions}
    lost_support = []
    for seq, before_item in before_by_seq.items():
        if before_item["support_count"] <= 0:
            continue
        if kind == "proposition" and seq == index + 1:
            continue
        after_item = after_by_seq.get(seq)
        if after_item is None or after_item["support_count"] > 0:
            continue
        if kind == "relation":
            reason = f"关系 {removed_expression} 被移除"
        else:
            reason = "支持前提缺失，结论失去支撑"
            for supporter in before_item["supporters"]:
                if f"P{index + 1}" in [f"P{p}" for p in supporter["premises"]] and "J(" in supporter["expression"]:
                    reason = "组合前提缺失，J 不成立（缺一不可）"
                    break
        lost_support.append({
            "seq": seq,
            "text": before_item["text"],
            "reason": reason,
        })

    if lost_support:
        explanations = [f"若移除 {removed_label}：P{item['seq']} 失去支撑（{item['reason']}）"
                        for item in lost_support]
        explanation = "；".join(explanations)
    else:
        explanation = f"移除 {removed_label} 后，未导致任何结论失去支撑（可替代或未影响结论）"

    return {
        "action": {"kind": kind, "index": index},
        "before": [{"seq": item["seq"], "status": item["status"], "support_count": item["support_count"]}
                   for item in baseline["conclusions"]],
        "after": [{"seq": item["seq"], "status": item["status"], "support_count": item["support_count"]}
                  for item in after_conclusions],
        "lost_support": lost_support,
        "explanation": explanation,
    }
