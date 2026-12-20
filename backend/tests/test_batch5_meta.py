"""第五批：接口契约页与模块对照表的数据完整性回归测试。

契约数据全部由后端在运行时从 FastAPI 路由表反射 + 端点源码 AST 派生，
因此这些断言等价于「页面展示的内容必须与真实实现一致」。
"""
from fastapi.routing import APIRoute


def _routes(app):
    """展开 include_router 包装后的全部真实路由（FastAPI 0.143 行为）。"""
    out = []

    def walk(router, prefix=""):
        for r in getattr(router, "routes", []):
            if isinstance(r, APIRoute):
                out.append((r, prefix + r.path))
                continue
            original = getattr(r, "original_router", None)
            if original is not None:
                ctx = getattr(r, "include_context", None)
                sub = (getattr(ctx, "prefix", "") or "") if ctx else ""
                walk(original, prefix + sub)
                continue
            if hasattr(r, "routes"):
                walk(r, prefix)

    walk(app)
    return out


def test_meta_endpoints_require_login(client, users):
    """契约页与模块对照表均需登录（未登录返回 401）。"""
    assert client.get("/api/meta/api-contract").status_code == 401
    assert client.get("/api/meta/module-map").status_code == 401
    assert client.get("/api/meta/api-contract",
                       headers=users["stu1"]["headers"]).status_code == 200
    assert client.get("/api/meta/module-map",
                       headers=users["stu1"]["headers"]).status_code == 200


def test_contract_covers_every_real_route(client, users):
    """契约端点数与真实路由数一致（include_router 的路由不被漏掉）。"""
    from app.main import app
    real = _routes(app)
    data = client.get("/api/meta/api-contract",
                      headers=users["stu1"]["headers"]).json()
    assert data["total"] == len(real)
    assert data["total"] == len(data["routes"])
    paths = {r["path"] for r in data["routes"]}
    for _, path in real:
        assert path in paths, f"契约缺少路由 {path}"


def test_contract_entry_shape(client, users):
    """每个契约条目都带齐前端渲染所需字段。"""
    data = client.get("/api/meta/api-contract",
                      headers=users["stu1"]["headers"]).json()
    for r in data["routes"]:
        assert r["id"] and r["method"] and r["path"] and r["tag"]
        assert r["handler"]
        assert isinstance(r["request_fields"], list)
        assert isinstance(r["response_fields"], list)
        assert isinstance(r["params"], list)
        assert isinstance(r["auth"], list)
        assert isinstance(r["errors"], list)
        for f in r["request_fields"] + r["response_fields"]:
            assert f["name"] and f["type"]


def test_contract_known_routes_present(client, users):
    """关键端点在契约中可检索（含本次新增的三个）。"""
    data = client.get("/api/meta/api-contract",
                      headers=users["stu1"]["headers"]).json()
    paths = {r["path"] for r in data["routes"]}
    for p in ("/api/auth/login", "/api/tasks", "/api/documents/{document_id}/compare",
              "/api/meta/api-contract", "/api/meta/module-map",
              "/api/documents/{document_id}/trace"):
        assert p in paths, f"契约缺少 {p}"


def test_contract_permission_and_errors_are_real(client, users):
    """权限判定与错误码来自真实依赖链 / 真实抛出的 HTTPException。"""
    data = client.get("/api/meta/api-contract",
                      headers=users["stu1"]["headers"]).json()
    by_path = {r["path"]: r for r in data["routes"]}

    login = by_path["/api/auth/login"]
    assert login["auth"] == []          # 公开端点

    login_user = by_path["/api/auth/me"]
    assert any(a["name"] == "get_current_user" for a in login_user["auth"])

    # 仅管理员可导入指南：权限依赖 + 403 错误码都应被反射到
    imp = by_path["/api/guides/import"]
    assert any(a["name"] == "require_admin" for a in imp["auth"])
    assert 403 in {e["code"] for e in imp["errors"]}

    # 文档不存在 → 404
    docs = by_path["/api/documents/{document_id}"]
    assert 404 in {e["code"] for e in docs["errors"]}


def test_contract_request_model_fields(client, users):
    """请求体字段取自 Pydantic 模型，非手写。"""
    data = client.get("/api/meta/api-contract",
                      headers=users["stu1"]["headers"]).json()
    by_path = {r["path"]: r for r in data["routes"]}
    login = by_path["/api/auth/login"]
    assert login["request_model"]
    names = {f["name"] for f in login["request_fields"]}
    assert {"username", "password"} <= names


def test_module_map_structure(client, users):
    """模块对照表：包清单与扫描统计自洽。"""
    data = client.get("/api/meta/module-map",
                      headers=users["stu1"]["headers"]).json()
    assert data["packages"], "模块对照表为空"
    assert data["totals"]["file_count"] == sum(p["file_count"] for p in data["packages"])
    assert data["totals"]["line_count"] == sum(p["line_count"] for p in data["packages"])

    names = {p["name"] for p in data["packages"]}
    for expect in ("api", "services", "models", "schemas", "web::pages", "web::stores"):
        assert expect in names, f"模块对照表缺少 {expect}"

    for p in data["packages"]:
        assert p["layer"] and p["duty"]
        assert isinstance(p["depends"], list)
        assert p["file_count"] == len(p["files"])
        for f in p["files"]:
            assert f["path"] and f["lines"] > 0


def test_module_map_backend_paths_are_real(client, users):
    """后端包的相对路径在真实仓库中存在（不是编出来的）。"""
    from app.api.meta import REPO_ROOT
    data = client.get("/api/meta/module-map",
                      headers=users["stu1"]["headers"]).json()
    checked = 0
    for p in data["packages"]:
        if p["side"] != "backend":
            continue
        for f in p["files"]:
            assert (REPO_ROOT / f["path"]).exists(), f"文件不存在：{f['path']}"
            checked += 1
    assert checked > 0
