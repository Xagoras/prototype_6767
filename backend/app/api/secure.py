"""面向 Vue 演示端的安全 API。每个业务入口先校验角色，再校验业务行权限。"""
from datetime import datetime, timezone
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import create_access_token, get_current_user, hash_password, verify_password
from ..config import MAX_UPLOAD_SIZE
from ..database import get_db
from ..models import (
    FormalAnnotation, PracticeCase, PracticeDraft, SecureExportRecord,
    SecureTask, User,
)
from ..services.parser import parse_file

router = APIRouter()

ROLES = {"admin", "project_leader", "labeler", "student"}
PROP_TYPES = {"SF", "GF", "SM", "GM"}
NON_PROP_TYPES = {"IS", "AS", "SS", "JG", "JD", "Non-O"}
GM_SUBTYPES = {"GM-L", "GM-I", "GM-U", "GM-M", "GM-O"}
RELATION_TYPES = {"S", "A", "J", "M", "I"}


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserCreateBody(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    display_name: str = Field(default="", max_length=64)
    roles: list[Literal["admin", "project_leader", "labeler", "student"]] = Field(default_factory=list)
    review_permit: bool = False


class UserUpdateBody(BaseModel):
    display_name: str | None = Field(default=None, max_length=64)
    roles: list[Literal["admin", "project_leader", "labeler", "student"]] | None = None
    review_permit: bool | None = None
    is_active: bool | None = None
    status: Literal["active", "disabled"] | None = None


class TaskCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    document_content: str = Field(min_length=10, max_length=500_000)


class AssignmentBody(BaseModel):
    label_user_ids: list[int] = Field(default_factory=list, max_length=100)
    review_user_ids: list[int] = Field(default_factory=list, max_length=100)


class LabelBody(BaseModel):
    payload: dict[str, Any]
    submitted: bool = False


class ReviewBody(BaseModel):
    source_annotation_id: int | None = None
    payload: dict[str, Any] | None = None
    expert_note: str = Field(default="", max_length=10_000)


class PracticeBody(BaseModel):
    payload: dict[str, Any]
    submitted: bool = False


def deny(message: str = "禁止访问") -> None:
    raise HTTPException(status.HTTP_403_FORBIDDEN, message)


def require_roles(user: User, *roles: str) -> None:
    actual = set(user.roles or [])
    if user.is_admin:
        actual.add("admin")
    if not actual.intersection(roles):
        deny("当前账号没有此功能权限")


def task_or_404(db: Session, task_id: int) -> SecureTask:
    task = db.get(SecureTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在")
    return task


def leader_task(db: Session, user: User, task_id: int) -> SecureTask:
    require_roles(user, "admin", "project_leader")
    task = task_or_404(db, task_id)
    if not user.is_admin and "admin" not in (user.roles or []) and task.created_by != user.id:
        deny("无权访问该任务数据")
    return task


def labeler_task(db: Session, user: User, task_id: int) -> SecureTask:
    require_roles(user, "labeler")
    task = task_or_404(db, task_id)
    if user.id not in (task.assign_label_users or []):
        deny("该任务未分配给当前标注员")
    return task


def reviewer_task(db: Session, user: User, task_id: int) -> SecureTask:
    if not user.review_permit:
        deny("当前账号未获裁定附加权限")
    task = task_or_404(db, task_id)
    if user.id not in (task.assign_review_users or []):
        deny("当前裁定者未分配到该任务")
    return task


def validate_annotation(payload: dict[str, Any]) -> None:
    if len(json.dumps(payload, ensure_ascii=False)) > 2_000_000:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "标注内容超过 2MB 限制")
    propositions = payload.get("propositions", [])
    relations = payload.get("relations", [])
    if not isinstance(propositions, list) or not isinstance(relations, list):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "命题和关系必须是数组")
    if len(propositions) > 5000 or len(relations) > 5000:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "标注数量超出限制")
    for item in propositions:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "命题缺少有效文本")
        code = item.get("type_code") or item.get("type")
        subtype = item.get("subtype_code") or item.get("subtype")
        allowed = PROP_TYPES | NON_PROP_TYPES
        if not isinstance(code, str) or code not in allowed:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "命题标签不在允许的标签体系内")
        if code == "GM" and (not isinstance(subtype, str) or subtype not in GM_SUBTYPES):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "GM 命题必须选择有效二级标签")
        if code != "GM" and subtype:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "只有 GM 命题允许二级标签")
    def validate_relation(relation: Any, depth: int = 0) -> None:
        if (depth > 24 or not isinstance(relation, dict)
            or not isinstance(relation.get("type"), str)
            or relation.get("type") not in RELATION_TYPES):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "关系类型或嵌套层级无效")
        args = relation.get("args")
        if not isinstance(args, list) or len(args) < 2:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "关系至少需要两个命题或子关系")
        if relation["type"] in {"S", "A", "M"} and len(args) != 2:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{relation['type']} 关系必须恰有两个参数")
        for arg in args:
            if isinstance(arg, dict):
                validate_relation(arg, depth + 1)
            elif isinstance(arg, bool) or not isinstance(arg, int) or arg < 0 or arg >= len(propositions):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "关系引用了不存在的命题")

    for relation in relations:
        validate_relation(relation)


@router.post("/auth/login")
def login(body: LoginBody, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == body.username).first()
    if user is None or not user.is_active or user.status != "active" or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "账号或密码错误")
    return {"access_token": create_access_token(user.id), "token_type": "bearer"}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"user_id": user.id, "username": user.username,
            "display_name": user.display_name, "roles": user.roles or [],
            "review_permit": user.review_permit, "is_active": user.is_active,
            "status": user.status}


@router.get("/user")
def list_users(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "admin")
    return [{"user_id": row.id, "username": row.username, "display_name": row.display_name,
             "roles": row.roles or [], "review_permit": row.review_permit,
             "is_active": row.is_active, "status": row.status}
            for row in db.query(User).order_by(User.id).all()]


@router.post("/user", status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreateBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "admin")
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "账号已存在")
    record = User(username=body.username, password_hash=hash_password(body.password),
                  display_name=body.display_name or body.username, roles=body.roles,
                  is_admin="admin" in body.roles, review_permit=body.review_permit,
                  can_adjudicate=body.review_permit, is_active=True, status="active")
    db.add(record)
    db.commit()
    db.refresh(record)
    return {"user_id": record.id, "username": record.username, "roles": record.roles,
            "review_permit": record.review_permit, "status": record.status}


@router.patch("/user/{target_user_id}")
def update_user(target_user_id: int, body: UserUpdateBody,
                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "admin")
    target = db.get(User, target_user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "账号不存在")
    updates = body.model_dump(exclude_unset=True)
    if target.id == user.id and (updates.get("is_active") is False or updates.get("status") == "disabled"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "不能停用当前管理员账号")
    for field, value in updates.items():
        setattr(target, field, value)
    if "status" in updates:
        target.is_active = target.status == "active"
    elif "is_active" in updates:
        target.status = "active" if target.is_active else "disabled"
    if "roles" in updates:
        target.is_admin = "admin" in (target.roles or [])
    if "review_permit" in updates:
        target.can_adjudicate = bool(target.review_permit)
    db.commit()
    return {"user_id": target.id, "username": target.username, "roles": target.roles,
            "review_permit": target.review_permit, "is_active": target.is_active,
            "status": target.status}


@router.get("/task")
def list_tasks(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "admin", "project_leader")
    query = db.query(SecureTask)
    if not user.is_admin and "admin" not in (user.roles or []):
        query = query.filter(SecureTask.created_by == user.id)
    return [_task_json(task) for task in query.order_by(SecureTask.id.desc()).all()]


def _task_json(task: SecureTask) -> dict:
    return {"task_id": task.id, "name": task.name, "document_content": task.document_content,
            "assign_label_users": task.assign_label_users or [],
            "assign_review_users": task.assign_review_users or [], "status": task.status,
            "created_by": task.created_by, "created_at": task.created_at.isoformat()}


@router.post("/task", status_code=status.HTTP_201_CREATED)
def create_task(body: TaskCreateBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "admin", "project_leader")
    task = SecureTask(name=body.name, document_content=body.document_content,
                      created_by=user.id, status="created")
    db.add(task)
    db.commit()
    db.refresh(task)
    return _task_json(task)


@router.get("/task/assignees")
def assignment_candidates(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "admin", "project_leader")
    people = db.query(User).filter_by(is_active=True).all()
    return [{"user_id": person.id, "username": person.username,
             "display_name": person.display_name, "roles": person.roles or [],
             "review_permit": person.review_permit}
            for person in people if person.status == "active"
            and ("labeler" in (person.roles or []) or person.review_permit)]


@router.post("/task/{task_id}/document")
async def upload_document(task_id: int, file: UploadFile, db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    task = leader_task(db, user, task_id)
    data = await file.read(MAX_UPLOAD_SIZE + 1)
    if len(data) > MAX_UPLOAD_SIZE:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "文件最大 10MB")
    try:
        content = parse_file(file.filename or "document.txt", data)
    except Exception as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "文件无法解析") from exc
    if not content.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "文档内容为空")
    task.document_content = content[:500_000]
    db.commit()
    return {"task_id": task.id, "filename": file.filename, "character_count": len(task.document_content)}


@router.put("/task/{task_id}/assign")
def assign_task(task_id: int, body: AssignmentBody,
                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = leader_task(db, user, task_id)
    users = {row.id: row for row in db.query(User).filter(User.id.in_(set(body.label_user_ids + body.review_user_ids))).all()}
    if len(users) != len(set(body.label_user_ids + body.review_user_ids)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "分配列表中存在无效账号")
    for user_id in body.label_user_ids:
        if "labeler" not in (users[user_id].roles or []) or not users[user_id].is_active or users[user_id].status != "active":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "标注人员必须是启用中的 labeler 账号")
    for user_id in body.review_user_ids:
        if not users[user_id].review_permit or not users[user_id].is_active or users[user_id].status != "active":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "裁定人员必须启用并拥有 review_permit")
    task.assign_label_users = sorted(set(body.label_user_ids))
    task.assign_review_users = sorted(set(body.review_user_ids))
    task.status = "assigned"
    db.commit()
    return _task_json(task)


@router.get("/label/tasks")
def label_tasks(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "labeler")
    tasks = [task for task in db.query(SecureTask).all() if user.id in (task.assign_label_users or [])]
    return [_task_json(task) for task in tasks]


@router.get("/label/task/{task_id}")
def get_label(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = labeler_task(db, user, task_id)
    annotation = db.query(FormalAnnotation).filter_by(task_id=task.id, user_id=user.id, is_final=False).first()
    return {"task": _task_json(task), "annotation_id": annotation.id if annotation else None,
            "payload": annotation.payload if annotation else {"propositions": [], "relations": []},
            "submitted": bool(annotation.submitted) if hasattr(annotation, "submitted") else False}


@router.put("/label/task/{task_id}")
def save_label(task_id: int, body: LabelBody,
               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = labeler_task(db, user, task_id)
    validate_annotation(body.payload)
    annotation = db.query(FormalAnnotation).filter_by(task_id=task.id, user_id=user.id, is_final=False).first()
    if annotation is not None and annotation.submitted:
        raise HTTPException(status.HTTP_409_CONFLICT, "已提交的标注版本为只读")
    if annotation is None:
        annotation = FormalAnnotation(task_id=task.id, user_id=user.id, is_final=False)
        db.add(annotation)
    annotation.payload = body.payload
    annotation.submitted = body.submitted
    db.commit()
    return {"annotation_id": annotation.id, "submitted": body.submitted,
            "saved_at": datetime.now(timezone.utc).isoformat()}


@router.get("/review/tasks")
def review_tasks(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not user.review_permit:
        deny("当前账号未获裁定附加权限")
    tasks = [task for task in db.query(SecureTask).all() if user.id in (task.assign_review_users or [])]
    return [_task_json(task) for task in tasks]


@router.get("/review/task/{task_id}")
def get_review(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = reviewer_task(db, user, task_id)
    annotations = db.query(FormalAnnotation).filter_by(task_id=task.id, is_final=False).all()
    final = db.query(FormalAnnotation).filter_by(task_id=task.id, is_final=True).first()
    return {"task": _task_json(task),
            "annotations": [{"annotation_id": row.id, "user_id": row.user_id, "payload": row.payload}
                            for row in annotations],
            "final": {"annotation_id": final.id, "payload": final.payload, "expert_note": final.expert_note} if final else None}


@router.post("/review/task/{task_id}/final")
def save_final(task_id: int, body: ReviewBody,
               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = reviewer_task(db, user, task_id)
    if body.source_annotation_id is None and body.payload is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "需选择标注版本或提交编辑后的终版")
    if body.source_annotation_id is not None:
        source = db.get(FormalAnnotation, body.source_annotation_id)
        if source is None or source.task_id != task.id or source.is_final:
            deny("所选标注版本不属于当前任务")
        payload = body.payload if body.payload is not None else source.payload
    else:
        payload = body.payload or {}
    validate_annotation(payload)
    final = db.query(FormalAnnotation).filter_by(task_id=task.id, is_final=True).first()
    if final is None:
        final = FormalAnnotation(task_id=task.id, user_id=user.id, is_final=True)
        db.add(final)
    final.payload = payload
    final.expert_note = body.expert_note
    task.status = "finalized"
    db.commit()
    return {"task_id": task.id, "final_annotation_id": final.id,
            "expert_note": final.expert_note, "status": task.status}


@router.get("/practice/cases")
def practice_cases(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "student")
    return [{"case_id": case.id, "title": case.title, "document_content": case.document_content}
            for case in db.query(PracticeCase).filter_by(is_published=True).all()]


@router.get("/practice/case/{case_id}")
def get_practice_case(case_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "student")
    case = db.get(PracticeCase, case_id)
    if case is None or not case.is_published:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "练习案例不存在")
    draft = db.query(PracticeDraft).filter_by(case_id=case.id, student_id=user.id).first()
    return {"case_id": case.id, "title": case.title, "document_content": case.document_content,
            "payload": draft.payload if draft else {"propositions": [], "relations": []},
            "submitted": draft.submitted if draft else False,
            "standard_answer": case.standard_answer if draft and draft.submitted else None}


@router.put("/practice/case/{case_id}")
def save_practice(case_id: int, body: PracticeBody,
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "student")
    case = db.get(PracticeCase, case_id)
    if case is None or not case.is_published:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "练习案例不存在")
    validate_annotation(body.payload)
    draft = db.query(PracticeDraft).filter_by(case_id=case.id, student_id=user.id).first()
    if draft is None:
        draft = PracticeDraft(case_id=case.id, student_id=user.id)
        db.add(draft)
    draft.payload = body.payload
    draft.submitted = body.submitted
    db.commit()
    return {"draft_id": draft.id, "submitted": draft.submitted,
            "standard_answer": case.standard_answer if body.submitted else None}


@router.get("/export/records")
def export_records(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "admin", "project_leader")
    query = db.query(SecureExportRecord)
    if not user.is_admin and "admin" not in (user.roles or []):
        owned = db.query(SecureTask.id).filter(SecureTask.created_by == user.id)
        query = query.filter(SecureExportRecord.task_id.in_(owned))
    return [{"export_id": row.id, "task_id": row.task_id, "format": row.format,
             "created_at": row.created_at.isoformat()} for row in query.order_by(SecureExportRecord.id.desc()).all()]


@router.post("/export/task/{task_id}")
def export_task(task_id: int, format: Literal["json"] = "json",
                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = leader_task(db, user, task_id)
    final = db.query(FormalAnnotation).filter_by(task_id=task.id, is_final=True).first()
    if final is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "该任务尚无确认终版，不能导出")
    data = {"task_id": task.id, "task_name": task.name,
            "document_content": task.document_content, "annotation": final.payload,
            "expert_note": final.expert_note, "exported_at": datetime.now(timezone.utc).isoformat()}
    record = SecureExportRecord(task_id=task.id, user_id=user.id, format=format)
    db.add(record)
    db.commit()
    return Response(content=json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="task-{task.id}.json"'})
