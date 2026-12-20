"""标注一致性反馈的响应模型（教学支持）。"""
from pydantic import BaseModel


class ConsistencyItemOut(BaseModel):
    """一条要素级差异（仅列出与标准答案不一致的部分）。"""
    category: str  # identical/boundary/type/subtype/edited_text/only_ref/only_mine
    my_seq: int | None = None
    my_text: str | None = None
    my_type: str | None = None
    my_subtype: str | None = None
    ref_seq: int | None = None
    ref_text: str | None = None
    ref_type: str | None = None
    ref_subtype: str | None = None


class ConsistencyRelOut(BaseModel):
    """一条关系级差异。"""
    category: str  # type/direction/nested/missing/extra
    my_expr: str | None = None
    ref_expr: str | None = None


class ConsistencyOut(BaseModel):
    reference_version_id: int
    reference_annotator: str | None = None
    granularity_rate: float | None = None
    threshold_exceeded: bool = False
    type_match_rate: float | None = None
    aligned_count: int = 0
    counts: dict = {}
    relation_counts: dict = {}
    items: list[ConsistencyItemOut] = []
    relation_items: list[ConsistencyRelOut] = []
