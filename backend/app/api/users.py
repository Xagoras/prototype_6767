"""用户接口：用户列表与管理员账号维护。"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import get_current_user, hash_password, require_admin
from ..database import get_db
from ..models import User
from ..schemas import UserAdminCreate, UserAdminUpdate, UserOut

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """所有登录用户均可查看用户列表（原型简化，分配任务需要）。"""
    return db.query(User).order_by(User.id).all()


@router.post("", response_model=UserOut)
def create_user(
    body: UserAdminCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已存在")
    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
        display_name=body.display_name or body.username,
        roles=body.roles,
        is_admin="system_admin" in body.roles,
        can_adjudicate=body.can_adjudicate,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserAdminUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "用户不存在")
    updates = body.model_dump(exclude_unset=True)
    if user.id == admin.id and updates.get("is_active") is False:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "不能停用当前管理员账号")
    for key, value in updates.items():
        setattr(user, key, value)
    if "roles" in updates:
        user.is_admin = "system_admin" in (user.roles or [])
    db.commit()
    db.refresh(user)
    return user
