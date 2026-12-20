"""操作日志（审计）的请求/响应模型。"""
from datetime import datetime

from pydantic import BaseModel


class AuditLogOut(BaseModel):
    id: int
    user_id: int | None = None
    username: str | None = None
    action: str
    target_type: str = ""
    target_id: int | None = None
    task_id: int | None = None
    document_id: int | None = None
    summary: str = ""
    detail: dict = {}
    created_at: datetime
