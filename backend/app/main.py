"""FastAPI 入口：CORS、路由注册、启动建表、心跳（供一键启动脚本检测浏览器状态）。"""
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .api import (adjudication, annotations, assignments, audit, auth, documents,
                  exports, guides, meta, tasks, trace, users)
from .config import DATA_DIR
from .database import Base, engine

app = FastAPI(title="法律论证标注系统", version="0.1.0")

# 开发环境 CORS 放行 Vite 开发服务器
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(guides.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(documents.router, prefix="/api")
app.include_router(assignments.router, prefix="/api")
app.include_router(annotations.router, prefix="/api")
app.include_router(adjudication.router, prefix="/api")
app.include_router(exports.router, prefix="/api")
app.include_router(trace.router, prefix="/api")
app.include_router(meta.router, prefix="/api")
app.include_router(audit.router, prefix="/api")


@app.on_event("startup")
def on_startup() -> None:
    """启动时自动建表（原型简化，不做迁移工具）。"""
    Base.metadata.create_all(bind=engine)
    _ensure_version_unique_index()
    _ensure_teaching_columns()


def _ensure_version_unique_index() -> None:
    """为历史库补建"每文档每用户每类型一个版本"的唯一索引。

    create_all 不会修改已存在的表，故模型上的 UniqueConstraint 只对新建库生效；
    这里用 CREATE UNIQUE INDEX 幂等补建。历史数据若已存在重复版本则跳过并告警，
    不阻塞服务启动（重复版本不影响读取，仅影响约束强度）。
    """
    try:
        with engine.begin() as conn:
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_annotation_versions "
                "ON annotation_versions (document_id, annotator_id, kind)"
            ))
    except IntegrityError:
        print("[warn] annotation_versions 存在重复版本，唯一索引未建立；"
              "请清理重复数据后重启")


def _ensure_teaching_columns() -> None:
    """为历史库补建命题讲评三列（teaching_point / legal_basis / pitfall）。

    与 UniqueConstraint 同理：模型新增列只对新建库生效，
    已存在的库需幂等 ALTER TABLE ADD COLUMN（重复执行会报错，故先查列）。
    """
    cols = ("teaching_point", "legal_basis", "pitfall")
    with engine.begin() as conn:
        existing = {
            row[1] for row in conn.execute(text("PRAGMA table_info(propositions)"))
        }
        for col in cols:
            if col in existing:
                continue
            conn.execute(text(f"ALTER TABLE propositions ADD COLUMN {col} TEXT"))


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/heartbeat")
def heartbeat():
    """前端页面每 3 秒调用：记录心跳时间。

    一键启动脚本（start_manager.py）监控此文件：心跳停止 12 秒
    （即网页已关闭）后自动停止前后端服务。无需认证。
    """
    try:
        (DATA_DIR / "heartbeat.txt").write_text(str(time.time()))
    except OSError:
        pass  # 目录不存在等极端情况忽略，不影响业务
    return {"ok": True}
