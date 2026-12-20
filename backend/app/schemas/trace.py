"""追溯链的请求/响应模型。

链路自上而下：文书 → 任务 → 指南版本 → 标注版本 → 标注人 → 命题 → 关系 → 子图。
"""
from pydantic import BaseModel


class TraceDocumentOut(BaseModel):
    id: int
    name: str
    doc_type: str
    status: str
    guide_version_snapshot: str
    task_id: int


class TraceTaskOut(BaseModel):
    id: int
    name: str
    status: str
    creator_name: str | None


class TraceGuideOut(BaseModel):
    id: int
    version: str
    name: str
    is_active: bool


class TraceVersionOut(BaseModel):
    id: int
    kind: str
    status: str
    annotator_id: int
    annotator_name: str | None
    created_at: str
    submitted_at: str | None


class TracePropositionOut(BaseModel):
    id: int
    seq: int
    char_start: int
    char_end: int
    text: str
    type_code: str | None
    subtype_code: str | None
    flagged: bool


class TraceArgOut(BaseModel):
    kind: str  # P（命题）/ R（嵌套关系）
    id: int  # P 传 seq、R 传关系下标（与 treeToGraph 的输入约定一致）
    seq: int | None = None
    text: str | None = None
    type_code: str | None = None


class TraceRelationOut(BaseModel):
    id: int
    index: int
    rel_type: str
    expr: str
    args: list[TraceArgOut]
    flagged: bool


class TraceLinkOut(BaseModel):
    """焦点命题与某条关系之间的连接。"""

    relation_index: int
    relation_id: int
    rel_type: str
    expr: str
    role: str  # upstream（支持方）/ downstream（被支持方）/ peer（组合或同一）
    propositions: list[TracePropositionOut]


class TraceOut(BaseModel):
    document: TraceDocumentOut
    task: TraceTaskOut
    guide: TraceGuideOut | None
    version: TraceVersionOut
    propositions: list[TracePropositionOut]
    relations: list[TraceRelationOut]
    focus_seq: int | None
    links: list[TraceLinkOut]
    visible_versions: list[TraceVersionOut]
