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
from ..label_taxonomy import (
    GM_SUBTYPES, NON_PROP_TYPES, PROP_TYPES, RELATION_TYPES, SM_SUBTYPES,
    taxonomy_payload,
)
from ..models import (
    FormalAnnotation, PracticeCase, PracticeDraft, SecureExportRecord,
    SecureTask, User, UserLlmSetting,
)
from ..services import llm_provider
from ..services.argument_commentary import generate_commentary
from ..services.llm_preannotate import suggest_with_llm
from ..services.counterfactual import analyze_counterfactual, simulate_remove
from ..services.parser import parse_file
from ..services.preannotate import suggest_annotations
from ..services.suggestion_eval import evaluate_suggestions

router = APIRouter()

ROLES = {"admin", "project_leader", "labeler", "student"}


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


class CounterfactualBody(BaseModel):
    payload: dict[str, Any]
    action: dict[str, Any] | None = None


class CommentaryBody(BaseModel):
    payload: dict[str, Any]
    use_llm: bool = False


class EvaluationBody(BaseModel):
    payload: dict[str, Any]


class LlmConfigBody(BaseModel):
    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=4096)
    timeout_sec: int = Field(default=15, ge=3, le=120)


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


def validate_annotation(payload: dict[str, Any], document_content: str | None = None,
                        require_offsets: bool = False) -> None:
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
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "要素标签不在允许的标签体系内")
        if code == "GM":
            if not isinstance(subtype, str) or subtype not in GM_SUBTYPES:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "GM 要素必须选择有效二级标签")
        elif code == "SM":
            if subtype and (not isinstance(subtype, str) or subtype not in SM_SUBTYPES):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "SM 要素二级标签只能是 SM-C")
        elif subtype:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "只有 GM/SM 要素允许二级标签")

        start = item.get("char_start")
        end = item.get("char_end")
        if start is None or end is None:
            if require_offsets:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "要素缺少字符起止偏移 char_start/char_end")
        else:
            if (isinstance(start, bool) or isinstance(end, bool)
                    or not isinstance(start, int) or not isinstance(end, int)):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "字符偏移必须是整数")
            if start < 0 or end <= start:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "字符偏移范围无效")
            if document_content is not None:
                if end > len(document_content):
                    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "字符偏移超出裁判理由原文范围")
                if document_content[start:end] != item["text"]:
                    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "要素文本与原文对应区间不一致")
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


@router.get("/taxonomy")
def get_taxonomy(user: User = Depends(get_current_user)):
    return taxonomy_payload()


def _user_llm_settings(db: Session, user: User) -> dict | None:
    row = db.query(UserLlmSetting).filter_by(user_id=user.id).first()
    if row is None:
        return None
    return {"base_url": row.base_url, "model": row.model,
            "api_key": row.api_key or "", "timeout": row.timeout_sec}


def _llm_config_view(db: Session, user: User) -> dict:
    """返回当前账号的 LLM 配置视图：绝不回显 api_key，只给出是否已设置。"""
    row = db.query(UserLlmSetting).filter_by(user_id=user.id).first()
    effective = llm_provider.resolve_settings(_user_llm_settings(db, user))
    return {
        "configured": llm_provider.is_configured(effective),
        "source": effective["source"],
        "base_url": row.base_url if row is not None else effective["base_url"],
        "model": row.model if row is not None else effective["model"],
        "timeout_sec": row.timeout_sec if row is not None else max(1, int(round(effective["timeout"]))),
        "api_key_set": bool(effective.get("api_key")),
        "user_saved": row is not None,
    }


@router.get("/llm/config")
def get_llm_config(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _llm_config_view(db, user)


@router.put("/llm/config")
def save_llm_config(body: LlmConfigBody, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    base_url = body.base_url.strip().rstrip("/")
    model = body.model.strip()
    if not base_url.lower().startswith(("http://", "https://")):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "LLM 接口地址需以 http:// 或 https:// 开头")
    if not model:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "模型名称不能为空")
    row = db.query(UserLlmSetting).filter_by(user_id=user.id).first()
    if row is None:
        row = UserLlmSetting(user_id=user.id, base_url=base_url, model=model,
                             api_key=(body.api_key or "").strip(), timeout_sec=body.timeout_sec)
        db.add(row)
    else:
        row.base_url = base_url
        row.model = model
        row.timeout_sec = body.timeout_sec
        # api_key 为 None（未提交）表示保持原有 Key；显式传空串表示清空
        if body.api_key is not None:
            row.api_key = body.api_key.strip()
    db.commit()
    return _llm_config_view(db, user)


@router.delete("/llm/config")
def delete_llm_config(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(UserLlmSetting).filter_by(user_id=user.id).first()
    if row is not None:
        db.delete(row)
        db.commit()
    return _llm_config_view(db, user)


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
    if not body.roles and not body.review_permit:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "账号至少需要一个角色或附加裁定权限")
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
    name = body.name.strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "任务名称不能为空")
    if not body.document_content.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "判决理由文本不能为空")
    task = SecureTask(name=name, document_content=body.document_content,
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
    if task.status == "finalized" or db.query(FormalAnnotation).filter_by(task_id=task.id).first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "任务已有标注或定稿数据，不能替换文书；如需更换请新建任务")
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
    # 已有终版的保持 finalized，避免重新分配后导出入口被误判为不可导出
    has_final = db.query(FormalAnnotation).filter_by(task_id=task.id, is_final=True).first() is not None
    if not has_final and task.status != "finalized":
        task.status = "assigned"
    db.commit()
    return _task_json(task)


@router.delete("/task/{task_id}")
def delete_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """删除任务（仅管理员或任务创建者）：级联清理标注版本、终版与导出记录。"""
    task = leader_task(db, user, task_id)
    task_name = task.name
    removed_annotations = db.query(FormalAnnotation).filter_by(task_id=task.id).delete(synchronize_session=False)
    removed_exports = db.query(SecureExportRecord).filter_by(task_id=task.id).delete(synchronize_session=False)
    db.delete(task)
    db.commit()
    return {"deleted": True, "task_id": task_id, "task_name": task_name,
            "removed_annotations": removed_annotations, "removed_export_records": removed_exports}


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


@router.get("/label/task/{task_id}/suggestions")
def label_suggestions(task_id: int, use_llm: bool = False,
                      db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = labeler_task(db, user, task_id)
    rules = suggest_annotations(task.document_content)
    if not use_llm:
        return {**rules, "engine": "rules"}
    settings = llm_provider.resolve_settings(_user_llm_settings(db, user))
    if not llm_provider.is_configured(settings):
        return {**rules, "engine": "rules",
                "fallback_reason": "当前账号尚未配置大模型（接口地址 / 模型），已使用规则引擎"}
    try:
        return suggest_with_llm(task.document_content, settings)
    except Exception as exc:  # noqa: BLE001 - 大模型预标注失败一律回退规则引擎
        return {**rules, "engine": "rules",
                "fallback_reason": f"大模型预标注失败，已回退规则引擎：{exc}"}


@router.post("/label/task/{task_id}/counterfactual")
def label_counterfactual(task_id: int, body: CounterfactualBody,
                         db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = labeler_task(db, user, task_id)
    validate_annotation(body.payload, task.document_content, require_offsets=True)
    result = analyze_counterfactual(body.payload)
    if body.action is not None:
        try:
            result["scenario"] = simulate_remove(body.payload, body.action)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return result


@router.post("/label/task/{task_id}/commentary")
def label_commentary(task_id: int, body: CommentaryBody,
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = labeler_task(db, user, task_id)
    validate_annotation(body.payload, task.document_content, require_offsets=True)
    settings = llm_provider.resolve_settings(_user_llm_settings(db, user))
    return generate_commentary(body.payload, use_llm=body.use_llm, llm_settings=settings)


@router.post("/label/task/{task_id}/suggestion-evaluation")
def label_suggestion_evaluation(task_id: int, body: EvaluationBody,
                                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = labeler_task(db, user, task_id)
    validate_annotation(body.payload, task.document_content, require_offsets=True)
    return evaluate_suggestions(task.document_content, body.payload)


@router.get("/evaluation/suggestions")
def suggestion_evaluation_summary(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_roles(user, "admin", "project_leader")
    query = db.query(SecureTask)
    if not user.is_admin and "admin" not in (user.roles or []):
        query = query.filter(SecureTask.created_by == user.id)
    overview = {
        "total_tasks": 0, "element_total": 0, "element_adopted": 0,
        "element_modified": 0, "element_ignored": 0,
        "relation_total": 0, "relation_adopted": 0, "relation_ignored": 0,
        "manual_extras": 0,
    }
    label_totals: dict[str, dict[str, int]] = {}
    task_rows = []
    for task in query.order_by(SecureTask.id).all():
        final = db.query(FormalAnnotation).filter_by(task_id=task.id, is_final=True).first()
        if final is None:
            continue
        result = evaluate_suggestions(task.document_content, final.payload or {})
        elements = result["elements"]
        relations = result["relations"]
        overview["total_tasks"] += 1
        overview["element_total"] += elements["total"]
        overview["element_adopted"] += elements["adopted"]
        overview["element_modified"] += elements["label_modified"]
        overview["element_ignored"] += elements["ignored"]
        overview["relation_total"] += relations["total"]
        overview["relation_adopted"] += relations["adopted"]
        overview["relation_ignored"] += relations["ignored"]
        overview["manual_extras"] += result["manual_extras"]
        for item in elements["by_label"]:
            bucket = label_totals.setdefault(item["label"], {
                "total": 0, "adopted": 0, "label_modified": 0, "ignored": 0,
            })
            bucket["total"] += item["total"]
            bucket["adopted"] += item["adopted"]
            bucket["label_modified"] += item["label_modified"]
            bucket["ignored"] += item["ignored"]
        task_rows.append({
            "task_id": task.id,
            "task_name": task.name,
            "element_total": elements["total"],
            "element_adopted": elements["adopted"],
            "element_modified": elements["label_modified"],
            "element_ignored": elements["ignored"],
            "acceptance_rate": elements["acceptance_rate"],
            "modification_rate": elements["modification_rate"],
            "relation_total": relations["total"],
            "relation_adopted": relations["adopted"],
            "relation_ignored": relations["ignored"],
            "relation_acceptance_rate": relations["acceptance_rate"],
            "manual_extras": result["manual_extras"],
        })
    def rate(part: int, total: int) -> float:
        return round(part / total, 4) if total else 0.0
    overview["acceptance_rate"] = rate(overview["element_adopted"], overview["element_total"])
    overview["modification_rate"] = rate(overview["element_modified"], overview["element_total"])
    overview["relation_acceptance_rate"] = rate(overview["relation_adopted"], overview["relation_total"])
    by_label = []
    for label in sorted(label_totals):
        bucket = label_totals[label]
        by_label.append({
            "label": label,
            "total": bucket["total"],
            "adopted": bucket["adopted"],
            "label_modified": bucket["label_modified"],
            "ignored": bucket["ignored"],
            "acceptance_rate": rate(bucket["adopted"], bucket["total"]),
        })
    return {"overview": overview, "by_label": by_label, "tasks": task_rows}


@router.put("/label/task/{task_id}")
def save_label(task_id: int, body: LabelBody,
               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = labeler_task(db, user, task_id)
    validate_annotation(body.payload, task.document_content, require_offsets=True)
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
    validate_annotation(payload, task.document_content, require_offsets=True)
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
    validate_annotation(body.payload, case.document_content, require_offsets=True)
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
