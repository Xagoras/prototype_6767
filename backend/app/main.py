"""FastAPI 入口：仅注册执行角色与数据行双重校验的新业务 API。"""
import json
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from . import models as _models  # noqa: F401
from .api import secure
from .config import DATA_DIR
from .database import Base, engine
from .secure_seed import seed_secure_demo

app = FastAPI(title="裁判文书法律论证标注系统", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(secure.router, prefix="/api")


@app.on_event("startup")
def on_startup() -> None:
    Base.metadata.create_all(bind=engine)
    _migrate_user_security_columns()
    seed_secure_demo()


def _migrate_user_security_columns() -> None:
    """兼容现有 SQLite 文件，同时将旧角色别名迁到新权限枚举。"""
    with engine.begin() as conn:
        existing = {row[1] for row in conn.execute(text("PRAGMA table_info(users)"))}
        additions = {
            "roles": "JSON NOT NULL DEFAULT '[]'",
            "can_adjudicate": "BOOLEAN NOT NULL DEFAULT 0",
            "review_permit": "BOOLEAN NOT NULL DEFAULT 0",
            "is_active": "BOOLEAN NOT NULL DEFAULT 1",
            "status": "VARCHAR(16) NOT NULL DEFAULT 'active'",
        }
        for column, definition in additions.items():
            if column not in existing:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN {column} {definition}"))
        rows = conn.execute(text(
            "SELECT id, is_admin, roles, can_adjudicate, review_permit FROM users"
        )).all()
        aliases = {
            "system_admin": "admin", "project_manager": "project_leader",
            "annotator": "labeler", "practice_student": "student",
        }
        allowed = {"admin", "project_leader", "labeler", "student"}
        for user_id, is_admin, raw_roles, can_adjudicate, review_permit in rows:
            roles = json.loads(raw_roles or "[]")
            normalized = sorted({aliases.get(role, role) for role in roles
                                 if aliases.get(role, role) in allowed})
            if is_admin and "admin" not in normalized:
                normalized.append("admin")
            permit = bool(review_permit or can_adjudicate)
            conn.execute(text(
                "UPDATE users SET roles = :roles, review_permit = :permit, "
                "status = CASE WHEN is_active = 1 THEN 'active' ELSE 'disabled' END "
                "WHERE id = :user_id"
            ), {"roles": json.dumps(normalized), "permit": permit, "user_id": user_id})


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/heartbeat")
def heartbeat():
    try:
        (DATA_DIR / "heartbeat.txt").write_text(str(time.time()))
    except OSError:
        pass
    return {"ok": True}
