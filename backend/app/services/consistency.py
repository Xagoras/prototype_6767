"""标注一致性反馈：本人已提交的标注与标准答案的差异统计。

教学意图（评审报告 4.3 第 8 条）：标注员提交后看到"我与标准答案差在哪"，
从而获得可操作的改进反馈。

隐私边界：仅在**本人标注已提交**后开放；返回的是差异定位与统计量，
参考版本内容不整体泄露（只列出与本人存在差异的要素）。
"""
from sqlalchemy.orm import Session

from ..models import AnnotationVersion, Document, Proposition, RelationNode, User


def _load_props(db: Session, version_id: int) -> list[Proposition]:
    return (db.query(Proposition)
            .filter(Proposition.version_id == version_id)
            .order_by(Proposition.char_start)
            .all())


def _load_rels(db: Session, version_id: int) -> list[RelationNode]:
    return (db.query(RelationNode)
            .filter(RelationNode.version_id == version_id)
            .order_by(RelationNode.id)
            .all())


def _expr_of(rid: int, rels: list[RelationNode], id_to_seq: dict[int, int],
             seen: frozenset[int] = frozenset()) -> str:
    if rid in seen:
        return "⟳"
    for r in rels:
        if r.id == rid:
            parts = []
            for a in r.args:
                if a["kind"] == "P":
                    parts.append(f"P{id_to_seq.get(a['id'], '?')}")
                else:
                    parts.append(_expr_of(a["id"], rels, id_to_seq, seen | {rid}))
            return f"{r.rel_type}({', '.join(parts)})"
    return "?"


def _rel_exprs(rels: list[RelationNode], id_to_seq: dict[int, int]) -> list[dict]:
    out = []
    for r in rels:
        parts = []
        for a in r.args:
            if a["kind"] == "P":
                parts.append(f"P{id_to_seq.get(a['id'], '?')}")
            else:
                parts.append(_expr_of(a["id"], rels, id_to_seq, frozenset({r.id})))
        out.append({"rel_type": r.rel_type, "expr": f"{r.rel_type}({', '.join(parts)})"})
    return out


def compute_consistency(db: Session, doc: Document,
                        own: AnnotationVersion,
                        ref: AnnotationVersion) -> dict:
    """计算本人版本 vs 标准答案版本的一致性统计与差异定位。"""
    from .diff import (align_map, align_propositions, build_prop_rows,
                       diff_relations, granularity_rate)

    ref_props = _load_props(db, ref.id)
    own_props = _load_props(db, own.id)
    ref_rows = build_prop_rows(ref_props)
    own_rows = build_prop_rows(own_props)

    # seq 映射：参考侧 seq → 本人侧 seq（仅精确边界匹配）
    ref_to_own = align_map(ref_rows, own_rows)

    ref_rels = _load_rels(db, ref.id)
    own_rels = _load_rels(db, own.id)
    ref_id_to_seq = {p.id: s for s, p in enumerate(ref_props, start=1)}
    own_id_to_seq = {p.id: s for s, p in enumerate(own_props, start=1)}
    ref_rel_exprs = _rel_exprs(ref_rels, ref_id_to_seq)
    own_rel_exprs = _rel_exprs(own_rels, own_id_to_seq)

    counts = {"identical": 0, "boundary": 0, "type": 0, "subtype": 0,
              "edited_text": 0, "only_ref": 0, "only_mine": 0}
    items: list[dict] = []
    aligned_total = 0
    type_same = 0
    for d in align_propositions(ref_rows, own_rows):
        a, b = d.get("a"), d.get("b")
        cat = d["category"]
        if cat in ("only_a", "only_b"):
            cat = "only_ref" if cat == "only_a" else "only_mine"
        counts[cat] = counts.get(cat, 0) + 1
        if a is not None and b is not None:
            aligned_total += 1
            if a.type_code == b.type_code and a.subtype_code == b.subtype_code:
                type_same += 1
        if cat == "identical":
            continue
        items.append({
            "category": cat,
            "my_seq": b.seq if b else None,
            "my_text": b.text if b else None,
            "my_type": b.type_code if b else None,
            "my_subtype": b.subtype_code if b else None,
            "ref_seq": a.seq if a else None,
            "ref_text": a.text if a else None,
            "ref_type": a.type_code if a else None,
            "ref_subtype": a.subtype_code if a else None,
        })

    rel_counts = {"type": 0, "direction": 0, "nested": 0, "missing": 0, "extra": 0}
    rel_items: list[dict] = []
    for d in diff_relations(ref_rel_exprs, own_rel_exprs, ref_to_own):
        rel_counts[d["category"]] = rel_counts.get(d["category"], 0) + 1
        rel_items.append({
            "category": d["category"],
            "my_expr": d.get("b_expr"),
            "ref_expr": d.get("a_expr"),
        })

    rate = granularity_rate(ref_rows, own_rows)
    ref_author = db.get(User, ref.annotator_id)
    return {
        "reference_version_id": ref.id,
        "reference_annotator": (
            (ref_author.display_name or ref_author.username) if ref_author else None
        ),
        "granularity_rate": rate,
        "threshold_exceeded": rate is not None and rate > 0.10,
        "type_match_rate": round(type_same / aligned_total, 4) if aligned_total else None,
        "aligned_count": aligned_total,
        "counts": counts,
        "relation_counts": rel_counts,
        "items": items,
        "relation_items": rel_items,
    }
