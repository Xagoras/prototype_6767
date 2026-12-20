"""操作日志读取接口。

可见范围（评审报告 4.4 第 10 条）：
- 管理员：全局全部日志
- 任务创建者：本任务全部日志
- 其他登录用户：仅本人产生的日志
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import get_current_user, get_task_or_404
from ..database import get_db
from ..models import AuditLog, Task, User
from ..schemas.audit import AuditLogOut

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("", response_model=list[AuditLogOut])
def list_audit_logs(
    task_id: int | None = None,
    document_id: int | None = None,
    action: str | None = None,
    limit: int = 200,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """操作日志列表（按时间倒序）。"""
    limit = max(1, min(limit, 500))
    q = db.query(AuditLog)

    if task_id is not None:
        task = get_task_or_404(db, task_id)
        if not (user.is_admin or task.created_by == user.id):
            # 非本任务创建者：只能看自己在这项任务里留下的痕迹
            q = q.filter(AuditLog.user_id == user.id)
        q = q.filter(AuditLog.task_id == task_id)
    elif document_id is not None:
        from ..models import Document
        doc = db.get(Document, document_id)
        if doc is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "文档不存在")
        task = db.get(Task, doc.task_id)
        if not (user.is_admin or (task is not None and task.created_by == user.id)):
            q = q.filter(AuditLog.user_id == user.id)
        q = q.filter(AuditLog.document_id == document_id)
    elif not user.is_admin:
        q = q.filter(AuditLog.user_id == user.id)

    if action:
        q = q.filter(AuditLog.action == action)

    rows = q.order_by(AuditLog.id.desc()).limit(limit).all()
    out = []
    for r in rows:
        u = db.get(User, r.user_id) if r.user_id else None
        out.append({
            "id": r.id, "user_id": r.user_id,
            "username": (u.display_name or u.username) if u else None,
            "action": r.action, "target_type": r.target_type,
            "target_id": r.target_id, "task_id": r.task_id,
            "document_id": r.document_id, "summary": r.summary,
            "detail": r.detail or {},
            "created_at": r.created_at,
        })
    return out


@router.get("/actions", response_model=list[str])
def list_actions(user: User = Depends(get_current_user)):
    """可用的动作枚举（前端筛选下拉用）。"""
    from ..services.audit import ACTIONS
    return list(ACTIONS)
