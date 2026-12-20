"""操作日志写入（审计）。

所有写操作通过 ``record`` 记一条痕迹；日志本身不参与业务判定，
写入失败不得阻断主流程（记日志失败只打印告警）。
"""
from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditLog, User

# 动作常量：日志筛选与前端展示的枚举来源
ACTIONS = (
    "login",          # 登录
    "task_create",    # 创建任务
    "task_status",    # 任务阶段流转
    "assign",         # 分配标注
    "unassign",       # 撤销分配
    "version_submit", # 提交标注版本
    "adjudicate",     # 裁定（生成最终版工作副本）
    "export",         # 导出最终版
    "compare_report", # 导出比对报告（不锁文档）
    "teaching_edit",  # 编辑标准答案讲评
)


def record(
    db: Session,
    user: User | None,
    action: str,
    *,
    target_type: str = "",
    target_id: int | None = None,
    task_id: int | None = None,
    document_id: int | None = None,
    summary: str = "",
    detail: dict[str, Any] | None = None,
) -> AuditLog:
    """写一条操作日志（不 commit，由调用方与业务写入同事务提交）。"""
    log = AuditLog(
        user_id=user.id if user else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        task_id=task_id,
        document_id=document_id,
        summary=summary,
        detail=detail or {},
    )
    db.add(log)
    return log
