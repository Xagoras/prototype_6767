"""任务接口：创建、列表、详情、阶段流转。"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import get_current_user, get_task_or_404, require_project_manager, require_task_creator
from ..database import get_db
from ..models import Assignment, Document, Guide, Task, User
from ..models.task import TASK_STATUSES
from ..schemas.task import TaskCreate, TaskOut, TaskStatusAction, TaskUpdate

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _task_out(db: Session, t: Task, user: User | None = None) -> TaskOut:
    out = TaskOut.model_validate(t)
    guide = db.get(Guide, t.guide_id)
    out.guide_version = guide.version if guide else None
    out.document_count = (
        db.query(Document).filter(Document.task_id == t.id).count()
    )
    if user is not None:
        out.can_manage = bool(user.is_admin or t.created_by == user.id)
    return out


@router.get("", response_model=list[TaskOut])
def list_tasks(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """我相关的任务：我创建的 + 我参与的（有分配记录）。"""
    owned_ids = db.query(Task.id).filter(Task.created_by == user.id)
    joined_ids = (
        db.query(Assignment.task_id)
        .filter(Assignment.user_id == user.id)
        .distinct()
    )
    query = db.query(Task)
    if not user.is_admin:
        query = query.filter(Task.id.in_(owned_ids) | Task.id.in_(joined_ids))
    tasks = query.order_by(Task.id.desc()).all()
    return [_task_out(db, t, user) for t in tasks]


@router.post("", response_model=TaskOut)
def create_task(body: TaskCreate, db: Session = Depends(get_db),
                user: User = Depends(require_project_manager)):
    """创建标注任务（阶段一入口）。"""
    guide = db.get(Guide, body.guide_id)
    if guide is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "指南不存在")
    task = Task(
        name=body.name,
        guide_id=body.guide_id,
        created_by=user.id,
        annotators_per_doc=body.annotators_per_doc,
        settings=body.settings,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    from ..services.audit import record as audit_record
    audit_record(db, user, "task_create", target_type="task", target_id=task.id,
                 task_id=task.id, summary=f"创建标注任务：{task.name}",
                 detail={"guide_id": task.guide_id})
    db.commit()
    return _task_out(db, task, user)


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: int, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    task = get_task_or_404(db, task_id)
    return _task_out(db, task, user)


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskUpdate, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    task = get_task_or_404(db, task_id)
    require_task_creator(task, user)
    if body.name is not None:
        task.name = body.name
    if body.settings is not None:
        task.settings = body.settings
    db.commit()
    db.refresh(task)
    return _task_out(db, task, user)


@router.post("/{task_id}/status", response_model=TaskOut)
def change_status(task_id: int, body: TaskStatusAction, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """阶段流转（单向校验）：CREATED → ANNOTATING → ADJUDICATING → OUTPUT。"""
    task = get_task_or_404(db, task_id)
    require_task_creator(task, user)
    mapping = {"start": "ANNOTATING", "to_adjudication": "ADJUDICATING", "finish": "OUTPUT"}
    target = mapping[body.action]
    cur = TASK_STATUSES.index(task.status)
    tgt = TASK_STATUSES.index(target)
    if tgt <= cur:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"流程不可回退：当前阶段 {task.status}，无法流转到 {target}")
    # 不允许跳阶段：CREATED 直接跳到 OUTPUT 会跳过标注与裁定环节
    if tgt != cur + 1:
        nxt = TASK_STATUSES[cur + 1] if cur + 1 < len(TASK_STATUSES) else None
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"不可跳阶段：当前阶段 {task.status}，下一步应为 {nxt}",
        )
    task.status = target
    db.commit()
    from ..services.audit import record as audit_record
    audit_record(db, user, "task_status", target_type="task", target_id=task.id,
                 task_id=task.id, summary=f"任务阶段流转：{task.name} → {target}",
                 detail={"action": body.action, "from": cur, "to": target})
    db.commit()
    db.refresh(task)
    return _task_out(db, task, user)
