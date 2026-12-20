"""元信息接口：接口契约清单与模块-代码对照表（评审自证用）。

两个端点的数据全部由运行时反射与文件系统扫描派生，不手写清单：

- ``GET /api/meta/api-contract``：遍历 FastAPI 路由表，取处理函数、请求体/响应体模型、
  依赖链上的权限断言，并用 AST 读端点与其被调用的同模块辅助函数的源码，
  抽出**真实抛出**的 HTTPException 状态码与消息。
- ``GET /api/meta/module-map``：扫描 ``backend/app`` 与 ``frontend/src`` 的真实目录结构，
  映射到《软件设计说明书》第 1 章的包划分。

因此代码一改，页面自动同步，不会与实现漂移。
"""
import ast
import inspect
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, get_args, get_origin

from fastapi import APIRouter, Depends
from fastapi.routing import APIRoute
from pydantic import BaseModel

from ..auth import get_current_user
from ..models import User

router = APIRouter(prefix="/meta", tags=["meta"])

# 仓库根：backend/app/api/meta.py → parents[3]
REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend" / "app"
FRONTEND_SRC = REPO_ROOT / "frontend" / "src"

TAG_TITLES = {
    "auth": "认证",
    "users": "用户",
    "guides": "标注指南",
    "tasks": "标注任务",
    "documents": "文书与文档",
    "assignments": "人员分配",
    "annotations": "标注与版本",
    "adjudication": "裁定与比对",
    "exports": "导出与锁定",
    "meta": "系统元信息",
}

# 依赖断言 → 权限语义（未登记的依赖按函数名原样展示）
AUTH_DEPENDENCY_MEANINGS = {
    "get_current_user": "登录校验（Bearer JWT）",
    "require_admin": "仅管理员",
    "require_task_creator": "任务创建者或管理员",
    "require_arbiter": "裁定者 / 任务创建者 / 管理员",
    "require_document_exporter": "管理员 / 任务创建者 / 该文档裁定者",
    "require_document_participant": "管理员 / 任务创建者 / 该文档参与者",
}

# 非权限类依赖（数据访问），单独列出、不计入权限判定
INFRA_DEPENDENCIES = {"get_db"}

# ---------- 类型与模型的反射工具 ----------


def _type_name(ann: Any) -> str:
    """把类型注解渲染成可读的类型名。"""
    if ann is None:
        return ""
    if ann is type(None):
        return "null"
    origin = get_origin(ann)
    if origin is None:
        if isinstance(ann, type):
            return ann.__name__
        return str(ann)
    args = get_args(ann)
    if origin is list:
        return f"list[{_type_name(args[0])}]" if args else "list"
    if origin is dict:
        return f"dict[str, {_type_name(args[1])}]" if len(args) > 1 else "dict"
    if len(args) == 2 and type(None) in args:
        other = args[0] if args[1] is type(None) else args[1]
        return f"{_type_name(other)} | null"
    base = getattr(origin, "__name__", str(origin))
    return f"{base}[{', '.join(_type_name(a) for a in args)}]"


def _find_model(ann: Any) -> type[BaseModel] | None:
    """从注解里找出 Pydantic 模型类（支持 Optional[Model] / list[Model]）。"""
    if ann is None:
        return None
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        return ann
    origin = get_origin(ann)
    if origin is not None:
        for arg in get_args(ann):
            found = _find_model(arg)
            if found is not None:
                return found
    return None


def _model_fields(model: type[BaseModel] | None) -> list[dict]:
    if model is None:
        return []
    out = []
    for name, info in model.model_fields.items():
        out.append({
            "name": name,
            "type": _type_name(info.annotation),
            "required": bool(info.is_required()),
            "description": info.description or "",
        })
    return out


def _response_model_name(model: Any) -> str:
    if model is None:
        return ""
    if isinstance(model, type) and issubclass(model, BaseModel):
        return model.__name__
    origin = get_origin(model)
    if origin is list:
        args = get_args(model)
        inner = getattr(args[0], "__name__", str(args[0])) if args else ""
        return f"list[{inner}]"
    return _type_name(model)


# ---------- HTTPException 抽取（AST，不用正则，避免误匹配） ----------


def _status_code_of(node: ast.expr) -> int | None:
    if isinstance(node, ast.Attribute):
        # status.HTTP_403_FORBIDDEN → 403（数字在中间段，不一定在末段）
        for part in node.attr.split("_"):
            if len(part) == 3 and part.isdigit():
                return int(part)
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    return None


def _raises_in(func: Any) -> list[dict]:
    """解析函数源码，取出其中显式抛出的 HTTPException。"""
    try:
        src = textwrap.dedent(inspect.getsource(func))
        tree = ast.parse(src)
    except (OSError, TypeError, SyntaxError):
        return []
    found: list[dict] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.id if isinstance(fn, ast.Name) else (
            fn.attr if isinstance(fn, ast.Attribute) else "")
        if name != "HTTPException" or not node.args:
            continue
        code = _status_code_of(node.args[0])
        if code is None:
            continue
        message = ""
        if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) \
                and isinstance(node.args[1].value, str):
            message = node.args[1].value
        found.append({"code": code, "message": message})
    return found


def _called_names(func: Any) -> set[str]:
    try:
        src = textwrap.dedent(inspect.getsource(func))
        tree = ast.parse(src)
    except (OSError, TypeError, SyntaxError):
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                names.add(fn.id)
            elif isinstance(fn, ast.Attribute):
                names.add(fn.attr)
    return names


def _collect_errors(func: Any, depth: int = 0,
                    visited: set[int] | None = None) -> list[dict]:
    """端点自身的 HTTPException + 其直接调用的辅助函数里的 HTTPException。

    辅助函数按名称在函数所在模块的全局命名空间里查找（含 from-import 进来的），
    因此 ``get_document_or_404``（定义在 auth.py）抛的 404 也会被算到使用它的端点上。
    """
    if visited is None:
        visited = set()
    if id(func) in visited or depth > 2:
        return []
    visited.add(id(func))
    errors = _raises_in(func)
    if depth < 2:
        glb = getattr(func, "__globals__", {})
        for name in _called_names(func):
            helper = glb.get(name)
            if inspect.isfunction(helper):
                errors.extend(_collect_errors(helper, depth + 1, visited))
    # 去重（同一状态码只保留一条信息量最大的）
    merged: dict[int, dict] = {}
    for e in errors:
        cur = merged.get(e["code"])
        if cur is None or len(e["message"]) > len(cur["message"]):
            merged[e["code"]] = e
    return sorted(merged.values(), key=lambda x: x["code"])


# ---------- 依赖链 ----------


def _collect_dependencies(dependant: Any, acc: list[str] | None = None) -> list[str]:
    """递归收集依赖链上的依赖函数名（按出现顺序去重）。"""
    if acc is None:
        acc = []
    for dep in dependant.dependencies:
        call = dep.call
        name = getattr(call, "__name__", None)
        if name and name not in acc:
            acc.append(name)
        _collect_dependencies(dep, acc)
    return acc


def _dependency_errors(names: list[str]) -> list[dict]:
    """依赖断言自身抛出的 HTTPException（如 require_admin 的 403）。"""
    from .. import auth as auth_module

    errors: dict[int, dict] = {}
    for name in names:
        func = getattr(auth_module, name, None)
        if not inspect.isfunction(func):
            continue
        for e in _collect_errors(func):
            cur = errors.get(e["code"])
            if cur is None or len(e["message"]) > len(cur["message"]):
                errors[e["code"]] = e
    return sorted(errors.values(), key=lambda x: x["code"])


# ---------- 路由契约 ----------


def _route_params(route: APIRoute) -> list[dict]:
    params = []
    for p in route.dependant.path_params:
        params.append({
            "name": p.name, "in": "path",
            "type": _type_name(p.field_info.annotation),
            "required": bool(p.field_info.is_required()),
            "description": p.field_info.description or "",
        })
    for p in route.dependant.query_params:
        params.append({
            "name": p.name, "in": "query",
            "type": _type_name(p.field_info.annotation),
            "required": bool(p.field_info.is_required()),
            "description": p.field_info.description or "",
        })
    return params


def _iter_routes(router: Any, prefix: str = ""):
    """递归展开 FastAPI 的路由树，产出 (APIRoute, 完整路径)。

    FastAPI 0.143 起 ``include_router`` 不再把路由平铺进 ``app.routes``，
    而是生成一个包装对象，真实路由挂在 ``original_router`` 上，
    附加的前缀记录在 ``include_context.prefix`` 里——两者都要顺着取。
    """
    for r in getattr(router, "routes", []):
        if isinstance(r, APIRoute):
            yield r, prefix + r.path
            continue
        original = getattr(r, "original_router", None)
        if original is not None:
            ctx = getattr(r, "include_context", None)
            sub_prefix = getattr(ctx, "prefix", "") or "" if ctx else ""
            yield from _iter_routes(original, prefix + sub_prefix)
            continue
        if hasattr(r, "routes"):
            yield from _iter_routes(r, prefix)


def _route_entry(route: APIRoute, full_path: str) -> dict:
    endpoint = route.endpoint
    handler = f"{endpoint.__module__}.{endpoint.__name__}"
    doc = (endpoint.__doc__ or "").strip()
    summary = route.summary or (doc.splitlines()[0].strip() if doc else "")

    body_field = getattr(route, "body_field", None)
    body_model = None
    if body_field is not None:
        body_model = _find_model(getattr(body_field.field_info, "annotation", None))
    resp_model = _response_model_name(route.response_model)
    resp_inner = _find_model(route.response_model)

    dep_names = _collect_dependencies(route.dependant)
    auth = [{"name": n, "meaning": AUTH_DEPENDENCY_MEANINGS.get(n, n)}
            for n in dep_names if n not in INFRA_DEPENDENCIES]
    infra = [n for n in dep_names if n in INFRA_DEPENDENCIES]

    errors = _collect_errors(endpoint)
    for e in _dependency_errors(dep_names):
        if e["code"] not in {x["code"] for x in errors}:
            errors.append(e)
    errors.sort(key=lambda x: x["code"])

    return {
        "id": f"{' '.join(sorted(route.methods - {'HEAD', 'OPTIONS'}))} {full_path}",
        "method": sorted(route.methods - {"HEAD", "OPTIONS"})[0],
        "path": full_path,
        "tag": route.tags[0] if route.tags else "default",
        "tag_title": TAG_TITLES.get(route.tags[0] if route.tags else "", "其他"),
        "handler": handler,
        "summary": summary,
        "description": doc,
        "request_model": body_model.__name__ if body_model else "",
        "request_fields": _model_fields(body_model),
        "response_model": resp_model,
        "response_fields": _model_fields(resp_inner),
        "params": _route_params(route),
        "auth": auth,
        "infra": infra,
        "errors": errors,
    }


@router.get("/api-contract")
def api_contract(user: User = Depends(get_current_user)) -> dict:
    """接口契约清单（全部由路由表反射派生，不手写）。"""
    from ..main import app

    routes = [_route_entry(r, p) for r, p in _iter_routes(app)]
    routes.sort(key=lambda r: (r["tag"], r["path"], r["method"]))

    by_method: dict[str, int] = {}
    by_tag: dict[str, int] = {}
    for r in routes:
        by_method[r["method"]] = by_method.get(r["method"], 0) + 1
        by_tag[r["tag"]] = by_tag.get(r["tag"], 0) + 1

    return {
        "title": "法律论证标注系统",
        "api_version": app.version,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total": len(routes),
        "by_method": by_method,
        "tags": [
            {"tag": t, "title": TAG_TITLES.get(t, t), "count": c}
            for t, c in sorted(by_tag.items(), key=lambda kv: TAG_TITLES.get(kv[0], kv[0]))
        ],
        "routes": routes,
    }


# ---------- 模块-代码对照表 ----------

# 包定义取自《软件设计说明书 v2.0》第 1 章表 1-2 / 表 1-3，
# 目录与文件清单由文件系统实时扫描，二者并列即可逐行核对。
PACKAGES = [
    {
        "name": "api", "layer": "接口层", "side": "backend",
        "rel": "backend/app/api",
        "duty": "HTTP 端点、鉴权断言、事务编排、HTTP 状态码与错误语义",
        "depends": ["services", "models", "schemas", "auth", "database"],
        "key_types": ["compare_document", "adjudicate", "save_content",
                      "submit_version", "export_document"],
    },
    {
        "name": "services", "layer": "业务层", "side": "backend",
        "rel": "backend/app/services",
        "duty": "领域规则与算法：关系结构校验、差异比对、标签体系、切割、提取、导出组装",
        "depends": ["仅 export_json / export_excel / guards 依赖 models"],
        "key_types": ["validate_relations", "align_propositions", "diff_relations",
                      "granularity_rate", "build_export_json", "assert_not_locked"],
    },
    {
        "name": "models", "layer": "数据层", "side": "backend",
        "rel": "backend/app/models",
        "duty": "持久化对象（PO）与表结构；承载全部数据访问",
        "depends": ["database"],
        "key_types": ["User", "Task", "Guide", "Document", "Assignment",
                      "AnnotationVersion", "Proposition", "RelationNode",
                      "Adjudication", "ExportRecord"],
    },
    {
        "name": "schemas", "layer": "契约层", "side": "backend",
        "rel": "backend/app/schemas",
        "duty": "接口契约：请求体与响应体的 Pydantic 模型",
        "depends": [],
        "key_types": ["VersionContentIn", "VersionOut", "CompareOut",
                      "AdjudicateRequest", "PropDiffOut"],
    },
    {
        "name": "auth", "layer": "认证层", "side": "backend",
        "rel": "backend/app/auth.py",
        "duty": "认证与授权：JWT 签发校验、对象级访问控制断言",
        "depends": ["models", "database"],
        "key_types": ["get_current_user", "require_arbiter", "can_manage_document",
                      "require_document_exporter"],
    },
    {
        "name": "database", "layer": "基础设施", "side": "backend",
        "rel": "backend/app/database.py",
        "duty": "基础设施：引擎、会话工厂、ORM 基类",
        "depends": ["SQLite（外部）"],
        "key_types": ["Base", "get_db"],
    },
    {
        "name": "main / config / seed", "layer": "入口与配置", "side": "backend",
        "rel": "backend/app/main.py",
        "duty": "应用装配：路由注册、CORS、启动建表；另有 config 与 seed",
        "depends": ["api", "database"],
        "key_types": ["app", "on_startup"],
    },
    {
        "name": "web::pages", "layer": "页面层", "side": "frontend",
        "rel": "frontend/src/pages",
        "duty": "页面级编排：装配组件、绑定路由参数、触发 store 动作",
        "depends": ["web::components::*", "web::stores"],
        "key_types": ["AnnotatePage", "AdjudicatePage", "ComparePage",
                      "ExportCenterPage"],
    },
    {
        "name": "web::components::annotate", "layer": "交互组件", "side": "frontend",
        "rel": "frontend/src/components/annotate",
        "duty": "标注交互：原文选区、要素列表、标签选择、关系构造",
        "depends": ["web::stores"],
        "key_types": ["TextPanel", "PropositionList", "LabelPicker", "RelationBuilder"],
    },
    {
        "name": "web::components::graph", "layer": "交互组件", "side": "frontend",
        "rel": "frontend/src/components/graph",
        "duty": "论证图示渲染：把关系树展开为可拖拽的节点与有向边",
        "depends": ["web::utils"],
        "key_types": ["ArgumentGraph", "treeToGraph"],
    },
    {
        "name": "web::components::adjudicate", "layer": "交互组件", "side": "frontend",
        "rel": "frontend/src/components/adjudicate",
        "duty": "裁定界面：并排版本列、差异清单、差异热力图",
        "depends": ["web::stores"],
        "key_types": ["DiffPanel", "VersionColumn", "DiffHeatmap"],
    },
    {
        "name": "web::components::common", "layer": "交互组件", "side": "frontend",
        "rel": "frontend/src/components/common",
        "duty": "通用交互：上传、理由范围校正、切割确认、确认弹窗、引导卡、状态徽章",
        "depends": ["web::utils"],
        "key_types": ["UploadDropzone", "ExtractionPreview", "SegmentationEditor",
                      "ResizableTriPanel", "ConfirmDialog", "OnboardingCard",
                      "StatusBadge", "SaveIndicator", "ToastHost"],
    },
    {
        "name": "web::stores", "layer": "状态中枢", "side": "frontend",
        "rel": "frontend/src/stores",
        "duty": "客户端状态：版本内容、撤销/重做快照栈、防抖保存",
        "depends": ["web::api", "web::utils"],
        "key_types": ["annotationStore", "authStore", "toastStore"],
    },
    {
        "name": "web::api", "layer": "通信出口", "side": "frontend",
        "rel": "frontend/src/api",
        "duty": "HTTP 客户端：统一附带 JWT、统一错误消息提取",
        "depends": [],
        "key_types": ["client.ts（api、errMsg、errMsgFromBlob）"],
    },
    {
        "name": "web::utils", "layer": "纯函数工具", "side": "frontend",
        "rel": "frontend/src/utils",
        "duty": "字符偏移与形式化表达式的纯函数工具、权限判定与状态字典",
        "depends": [],
        "key_types": ["charIndex", "expr", "layout", "permissions", "statusLabel"],
    },
]

# 单文件包（后端 auth.py / database.py）与其他并列处理：
# 目录包列目录下全部文件，单文件包列该文件本身。
_SINGLE_FILE_SUFFIXES = (".py", ".ts", ".tsx")


def _scan_package(rel: str) -> list[dict]:
    """扫描包目录（或单文件）下的源文件，产出路径与行数。"""
    target = REPO_ROOT / rel
    files: list[dict] = []
    if target.is_file():
        candidates = [target]
    elif target.is_dir():
        candidates = sorted(
            p for p in target.rglob("*")
            if p.is_file() and p.suffix in _SINGLE_FILE_SUFFIXES
            and "node_modules" not in p.parts
        )
    else:
        return files
    for p in candidates:
        try:
            lines = len(p.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            lines = 0
        files.append({
            "path": str(p.relative_to(REPO_ROOT)).replace("\\", "/"),
            "lines": lines,
        })
    return files


@router.get("/module-map")
def module_map(user: User = Depends(get_current_user)) -> dict:
    """模块-代码对照表：设计说明书的包划分 ↔ 真实目录与文件。"""
    packages = []
    for spec in PACKAGES:
        files = _scan_package(spec["rel"])
        packages.append({
            "name": spec["name"],
            "layer": spec["layer"],
            "side": spec["side"],
            "path": spec["rel"],
            "duty": spec["duty"],
            "depends": spec["depends"],
            "key_types": spec["key_types"],
            "file_count": len(files),
            "line_count": sum(f["lines"] for f in files),
            "files": files,
        })
    return {
        "sdd_reference": "《法律论证标注与教学支持系统-软件设计说明书 v2.0》第 1 章"
                         "（1.3 分层与包职责：表 1-2 前端 / 表 1-3 后端）",
        "repo_root": REPO_ROOT.name,
        "frontend_present": FRONTEND_SRC.exists(),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "packages": packages,
        "totals": {
            "package_count": len(packages),
            "file_count": sum(p["file_count"] for p in packages),
            "line_count": sum(p["line_count"] for p in packages),
        },
    }
