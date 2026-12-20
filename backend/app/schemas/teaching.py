"""讲解模式的响应模型：标准答案逐条讲评。"""
from pydantic import BaseModel


class TeachingNoteOut(BaseModel):
    """标准答案版本的一条要素及其讲评三要素。"""
    seq: int
    text: str
    type_code: str | None = None
    subtype_code: str | None = None
    teaching_point: str | None = None
    legal_basis: str | None = None
    pitfall: str | None = None


class TeachingOut(BaseModel):
    version_id: int
    kind: str
    annotator_name: str | None = None
    notes: list[TeachingNoteOut] = []


class TeachingItemIn(BaseModel):
    """讲评写入项：按命题序号定位（序号随内容实时重排）。"""
    seq: int
    teaching_point: str | None = None
    legal_basis: str | None = None
    pitfall: str | None = None


class TeachingIn(BaseModel):
    """讲评批量写入请求。"""
    items: list[TeachingItemIn] = []
