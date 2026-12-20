"""统一操作日志（审计日志）：谁在什么时候对什么做了什么。

与既有的 adjudications（裁定依据）、exports（导出痕迹）不同，
本表覆盖全流程关键动作，供教学场景的"过程可追"与评分表的"操作可查"。
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class AuditLog(Base):
    """一条操作痕迹。

    action 取值见 ``services/audit.py`` 的 ACTIONS 常量；
    detail 存结构化补充信息（JSON），便于后续按动作类型筛选。
    """

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(32), index=True)
    # 动作对象类型：task / document / version / assignment / guide / export / auth
    target_type: Mapped[str] = mapped_column(String(32), default="")
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"), nullable=True, index=True)
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id"), nullable=True, index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), index=True)
