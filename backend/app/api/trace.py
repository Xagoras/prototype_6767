"""追溯链接口：从任一命题回溯到关系、论证子图、所属版本、标注人与指南版本。

访问控制与 ``GET /documents/{id}/compare`` 完全一致：
裁定者 / 创建者 / 管理员可见全部版本；被分配的标注员仅可追溯"本人版本"，
且须已提交（原型 2.1：教学入口不得在学生提交前暴露标准答案）。
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import (
    can_manage_document, get_current_user, get_document_or_404,
    is_document_participant,
)
from ..database import get_db
from ..models import (
    AnnotationVersion, Document, Guide, Proposition, RelationNode, Task, User,
)
from ..schemas.trace import (
    TraceArgOut, TraceDocumentOut, TraceGuideOut, TraceLinkOut, TraceOut,
    TracePropositionOut, TraceRelationOut, TraceTaskOut, TraceVersionOut,
)

router = APIRouter(prefix="", tags=["trace"])


def _load_content(db: Session, version_id: int):
    """加载版本内容：命题（带 seq）与关系（args 用 seq / 关系下标表达）。

    args 的表达约定与前端 ``treeToGraph`` 一致：
    ``{"kind": "P", "id": seq}`` / ``{"kind": "R", "id": 关系在列表中的下标}``。
    """
    props = (
        db.query(Proposition)
        .filter(Proposition.version_id == version_id)
        .order_by(Proposition.char_start)
        .all()
    )
    seq_to_id: dict[int, int] = {}
    prop_dicts: list[dict] = []
    for seq, p in enumerate(props, start=1):
        seq_to_id[seq] = p.id
        prop_dicts.append({
            "id": p.id, "seq": seq, "char_start": p.char_start, "char_end": p.char_end,
            "text": p.text, "type_code": p.type_code, "subtype_code": p.subtype_code,
            "flagged": p.flagged,
        })
    id_to_seq = {pid: s for s, pid in seq_to_id.items()}
    prop_by_seq = {d["seq"]: d for d in prop_dicts}

    rels = (
        db.query(RelationNode)
        .filter(RelationNode.version_id == version_id)
        .order_by(RelationNode.id)
        .all()
    )
    id_to_idx = {r.id: i for i, r in enumerate(rels)}
    rel_dicts: list[dict] = []
    for i, r in enumerate(rels):
        args = []
        for a in r.args:
            if a["kind"] == "P":
                seq = id_to_seq.get(a["id"])
                prop = prop_by_seq.get(seq) if seq else None
                args.append({
                    "kind": "P", "id": seq or 0, "seq": seq,
                    "text": prop["text"] if prop else None,
                    "type_code": prop["type_code"] if prop else None,
                })
            else:
                args.append({"kind": "R", "id": id_to_idx.get(a["id"], 0)})
        rel_dicts.append({
            "id": r.id, "index": i, "rel_type": r.rel_type, "args": args,
            "expr": "", "flagged": r.flagged,
        })
    for d in rel_dicts:
        d["expr"] = _render(d["index"], rel_dicts, set())
    return prop_dicts, rel_dicts


def _render(index: int, rels: list[dict], seen: set[int]) -> str:
    if index in seen:
        return "?"
    seen.add(index)
    rel = rels[index]
    parts = []
    for a in rel["args"]:
        if a["kind"] == "P":
            parts.append(f"P{a['id']}")
        else:
            parts.append(_render(a["id"], rels, seen))
    return f"{rel['rel_type']}({', '.join(parts)})"


def _seqs_of(index: int, rels: list[dict], seen: set[int] | None = None) -> set[int]:
    """关系（含嵌套关系）直接涉及的命题 seq 集合。"""
    if seen is None:
        seen = set()
    if index in seen or index >= len(rels):
        return set()
    seen.add(index)
    out: set[int] = set()
    for a in rels[index]["args"]:
        if a["kind"] == "P":
            out.add(a["id"])
        else:
            out |= _seqs_of(a["id"], rels, seen)
    return out


def _role_of(index: int, rels: list[dict], focus_seq: int,
             seen: set[int] | None = None) -> str:
    """焦点命题在该关系中的角色。

    S/A/M 为二元有向关系：第 1 个参数是来源（支持方 / 被匹配方），
    第 2 个参数是目标（被支持方 / 一般判断）；J（组合）与 I（同一）为多元无向关系。

    焦点可能藏在嵌套关系里（如 ``S(M(J(p4,p5),p2),p6)`` 中的 p4）：
    此时先向内找到焦点真正所在的那一层，若该层是多元关系（J/I，方向不敏感），
    则沿外层二元关系继承方向。
    """
    if seen is None:
        seen = set()
    if index in seen or index >= len(rels):
        return "peer"
    seen.add(index)
    rel = rels[index]
    args = rel["args"]
    if rel["rel_type"] in ("J", "I"):
        for a in args:
            if a["kind"] == "P" and a["id"] == focus_seq:
                return "peer"
            if a["kind"] == "R" and focus_seq in _seqs_of(a["id"], rels, set()):
                inner = _role_of(a["id"], rels, focus_seq, seen)
                return inner if inner != "peer" else "peer"
        return "peer"
    for i, a in enumerate(args):
        if a["kind"] == "P" and a["id"] == focus_seq:
            return "upstream" if i == 0 else "downstream"
        if a["kind"] == "R" and focus_seq in _seqs_of(a["id"], rels, set()):
            inner = _role_of(a["id"], rels, focus_seq, seen)
            if inner != "peer":
                return inner
            return "upstream" if i == 0 else "downstream"
    return "peer"


@router.get("/documents/{document_id}/trace", response_model=TraceOut)
def trace_document(
    document_id: int,
    version_id: int | None = None,
    proposition_id: int | None = None,
    proposition_seq: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """命题级追溯链：文书 → 任务 → 指南版本 → 标注版本 → 标注人 → 命题 → 关系 → 子图。

    焦点命题可用数据库 id（``proposition_id``）或序号（``proposition_seq``）指定，
    两者都省略时取该版本第一条命题。
    """
    doc = get_document_or_404(db, document_id)
    versions = (
        db.query(AnnotationVersion)
        .filter(AnnotationVersion.document_id == document_id)
        .order_by(AnnotationVersion.id)
        .all()
    )
    if not versions:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "该文档还没有任何标注版本")

    is_manager = can_manage_document(db, user, doc)
    if is_manager:
        visible = versions
    else:
        if not is_document_participant(db, user, doc):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "无权查看该文档的追溯链")
        own = [v for v in versions if v.annotator_id == user.id]
        if not own:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "您还没有可追溯的标注版本")
        if not any(v.status == "submitted" for v in own) \
                and doc.status not in ("ADJUDICATED", "OUTPUT"):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "请先提交标注，之后方可查看追溯链",
            )
        visible = own

    version = None
    if version_id is not None:
        version = next((v for v in visible if v.id == version_id), None)
        if version is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "无权追溯该标注版本")
    if version is None:
        version = next((v for v in visible if v.status == "submitted"), None) \
            or next((v for v in visible if v.kind == "final"), None) \
            or next((v for v in visible if v.kind == "reference"), None) \
            or visible[0]

    props, rels = _load_content(db, version.id)

    # 焦点命题：默认取该版本第一条
    focus_seq: int | None = None
    if proposition_id is not None:
        hit = next((p for p in props if p["id"] == proposition_id), None)
        if hit is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "该命题不属于此版本")
        focus_seq = hit["seq"]
    elif proposition_seq is not None:
        hit = next((p for p in props if p["seq"] == proposition_seq), None)
        if hit is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "该序号不属于此版本")
        focus_seq = hit["seq"]
    elif props:
        # 默认焦点优先取"参与了关系"的第一条命题：孤立命题的子图没有信息量
        involved: set[int] = set()
        for rel in rels:
            involved |= _seqs_of(rel["index"], rels, set())
        focus_seq = next(
            (p["seq"] for p in props if p["seq"] in involved),
            props[0]["seq"],
        )

    links: list[TraceLinkOut] = []
    if focus_seq is not None:
        for rel in rels:
            if focus_seq not in _seqs_of(rel["index"], rels, set()):
                continue
            involved = [
                TracePropositionOut(**p)
                for p in props
                if p["seq"] in _seqs_of(rel["index"], rels, set())
            ]
            links.append(TraceLinkOut(
                relation_index=rel["index"], relation_id=rel["id"],
                rel_type=rel["rel_type"], expr=rel["expr"],
                role=_role_of(rel["index"], rels, focus_seq), propositions=involved,
            ))

    task = db.get(Task, doc.task_id)
    guide = db.get(Guide, task.guide_id) if task else None
    creator = db.get(User, task.created_by) if task else None
    annotator = db.get(User, version.annotator_id)

    def _version_out(v: AnnotationVersion) -> TraceVersionOut:
        u = db.get(User, v.annotator_id)
        return TraceVersionOut(
            id=v.id, kind=v.kind, status=v.status, annotator_id=v.annotator_id,
            annotator_name=(u.display_name or u.username) if u else None,
            created_at=v.created_at.isoformat(timespec="seconds"),
            submitted_at=v.submitted_at.isoformat(timespec="seconds") if v.submitted_at else None,
        )

    return TraceOut(
        document=TraceDocumentOut(
            id=doc.id, name=doc.name, doc_type=doc.doc_type, status=doc.status,
            guide_version_snapshot=doc.guide_version_snapshot, task_id=doc.task_id,
        ),
        task=TraceTaskOut(
            id=task.id if task else 0, name=task.name if task else "",
            status=task.status if task else "",
            creator_name=(creator.display_name or creator.username) if creator else None,
        ),
        guide=TraceGuideOut(
            id=guide.id, version=guide.version, name=guide.name, is_active=guide.is_active,
        ) if guide else None,
        version=_version_out(version),
        propositions=[TracePropositionOut(**p) for p in props],
        relations=[TraceRelationOut(
            id=r["id"], index=r["index"], rel_type=r["rel_type"], expr=r["expr"],
            args=[TraceArgOut(**a) for a in r["args"]], flagged=r["flagged"],
        ) for r in rels],
        focus_seq=focus_seq,
        links=links,
        visible_versions=[_version_out(v) for v in visible],
    )
