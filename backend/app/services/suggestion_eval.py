"""AI 预标注评测：将规则建议与当前/终版标注对比，统计采纳与改标情况。"""
from collections import defaultdict
from typing import Any

from .preannotate import suggest_annotations


def _norm_subtype(item: dict) -> str | None:
    value = item.get("subtype_code") or item.get("subtype")
    return value or None


def _prop_label(prop: dict) -> str:
    return str(prop.get("type_code") or prop.get("type") or "")


def _matches_span(prop: dict, suggestion: dict) -> bool:
    prop_start, prop_end = prop.get("char_start"), prop.get("char_end")
    sug_start, sug_end = suggestion.get("char_start"), suggestion.get("char_end")
    if isinstance(prop_start, int) and isinstance(prop_end, int) \
            and isinstance(sug_start, int) and isinstance(sug_end, int):
        return (prop_start == sug_start and prop_end == sug_end
                and prop.get("text") == suggestion.get("text"))
    return bool(prop.get("text")) and prop.get("text") == suggestion.get("text")


def _expr(node: Any) -> str:
    if not isinstance(node, dict):
        return "?"
    parts = []
    for arg in node.get("args", []) or []:
        if isinstance(arg, dict):
            parts.append(_expr(arg))
        elif isinstance(arg, int) and not isinstance(arg, bool):
            parts.append(f"P{arg + 1}")
        else:
            parts.append("?")
    return f"{node.get('type', '?')}({','.join(parts)})"


def _collect_expressions(relations: list) -> set[str]:
    result: set[str] = set()

    def visit(value: Any) -> None:
        if not isinstance(value, dict):
            return
        result.add(_expr(value))
        for arg in value.get("args", []) or []:
            visit(arg)

    for relation in relations:
        visit(relation)
    return result


def _rate(part: int, total: int) -> float:
    return round(part / total, 4) if total else 0.0


def evaluate_suggestions(document_content: str, payload: dict[str, Any]) -> dict[str, Any]:
    suggestions = suggest_annotations(document_content or "")
    suggested_elements = suggestions.get("elements", [])
    suggested_relations = suggestions.get("relations", [])
    propositions = payload.get("propositions", []) if isinstance(payload, dict) else []
    relations = payload.get("relations", []) if isinstance(payload, dict) else []
    if not isinstance(propositions, list):
        propositions = []
    if not isinstance(relations, list):
        relations = []
    propositions = [item for item in propositions if isinstance(item, dict)]
    relations = [item for item in relations if isinstance(item, dict)]

    used: set[int] = set()
    by_label: dict[str, dict] = defaultdict(lambda: {
        "total": 0, "adopted": 0, "label_modified": 0, "ignored": 0,
    })
    adopted = modified = ignored = 0

    for suggestion in suggested_elements:
        if not isinstance(suggestion, dict):
            continue
        label_key = suggestion.get("subtype_code") or suggestion.get("type_code") or "?"
        bucket = by_label[label_key]
        bucket["total"] += 1
        matched_index = -1
        for index, prop in enumerate(propositions):
            if index in used:
                continue
            if _matches_span(prop, suggestion):
                matched_index = index
                break
        if matched_index < 0:
            ignored += 1
            bucket["ignored"] += 1
            continue
        used.add(matched_index)
        prop = propositions[matched_index]
        if (_prop_label(prop) == suggestion.get("type_code")
                and _norm_subtype(prop) == _norm_subtype(suggestion)):
            adopted += 1
            bucket["adopted"] += 1
        else:
            modified += 1
            bucket["label_modified"] += 1

    element_total = adopted + modified + ignored
    by_label_list = []
    for label in sorted(by_label):
        bucket = by_label[label]
        by_label_list.append({
            "label": label,
            "total": bucket["total"],
            "adopted": bucket["adopted"],
            "label_modified": bucket["label_modified"],
            "ignored": bucket["ignored"],
            "acceptance_rate": _rate(bucket["adopted"], bucket["total"]),
        })

    # 建议要素 → payload 命题下标映射（用于关系建议）
    element_to_payload: list[int] = []
    for suggestion in suggested_elements:
        if not isinstance(suggestion, dict):
            element_to_payload.append(-1)
            continue
        mapped = -1
        for index, prop in enumerate(propositions):
            if _matches_span(prop, suggestion):
                mapped = index
                break
        element_to_payload.append(mapped)

    payload_expressions = _collect_expressions(relations)
    relation_adopted = relation_ignored = 0
    for suggestion in suggested_relations:
        if not isinstance(suggestion, dict):
            continue
        from_index = suggestion.get("from_index")
        to_index = suggestion.get("to_index")
        if not isinstance(from_index, int) or not isinstance(to_index, int) \
                or from_index < 0 or to_index < 0 \
                or from_index >= len(element_to_payload) or to_index >= len(element_to_payload):
            relation_ignored += 1
            continue
        from_prop = element_to_payload[from_index]
        to_prop = element_to_payload[to_index]
        if from_prop < 0 or to_prop < 0:
            relation_ignored += 1
            continue
        expected = f"{suggestion.get('type')}(P{from_prop + 1},P{to_prop + 1})"
        if expected in payload_expressions:
            relation_adopted += 1
        else:
            relation_ignored += 1
    relation_total = relation_adopted + relation_ignored

    return {
        "elements": {
            "total": element_total,
            "adopted": adopted,
            "label_modified": modified,
            "ignored": ignored,
            "acceptance_rate": _rate(adopted, element_total),
            "modification_rate": _rate(modified, element_total),
            "by_label": by_label_list,
        },
        "relations": {
            "total": relation_total,
            "adopted": relation_adopted,
            "ignored": relation_ignored,
            "acceptance_rate": _rate(relation_adopted, relation_total),
        },
        "manual_extras": max(0, len(propositions) - len(used)),
    }
