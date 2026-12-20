"""第二批修复的回归测试（修复 3：状态机与流程守卫）。

覆盖：
- 任务阶段不可跳阶段（CREATED 不能直接跳到 OUTPUT）
- 被任务引用的指南版本不可就地覆盖（保护在途标注的标签体系）
- 文档无任何已提交版本时不可裁定
- 同一文档同一用户同一类型不得产生两个标注版本（唯一约束）
"""
import pytest
from sqlalchemy import text

from app.database import engine


def _ensure_guide(client, headers) -> int:
    guides = client.get("/api/guides", headers=headers).json()
    for g in guides:
        if g["version"] == "v1.1":
            return g["id"]
    from app.services.taxonomy import default_taxonomy
    r = client.post("/api/guides", headers=headers, json={
        "version": "v1.1", "name": "测试指南",
        "content_text": "测试", "taxonomy": default_taxonomy(),
    })
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _make_task_doc(client, users, name):
    th = users["teacher"]["headers"]
    task = client.post("/api/tasks", headers=th,
                       json={"name": name, "guide_id": _ensure_guide(client, users["admin"]["headers"])}).json()
    text = ("本院认为，依法成立的合同，自成立时生效。当事人应当按照约定全面履行义务。"
            "本案中，原告已依约提供劳务，被告应给付报酬。判决如下：支持原告。")
    doc = client.post(f"/api/tasks/{task['id']}/documents/text", headers=th,
                      json={"name": name, "text": text}).json()
    return doc, task


def _put_prop(client, headers, version_id, reasoning_text):
    a = reasoning_text.index("依法成立")
    ae = reasoning_text.index("。", a) + 1
    payload = {"propositions": [{"char_start": a, "char_end": ae,
                                 "text": reasoning_text[a:ae], "type_code": "GM"}],
               "relations": [], "graph_layout": {"positions": {}}}
    return client.put(f"/api/versions/{version_id}/content", headers=headers, json=payload)


def test_task_status_cannot_skip_stage(client, users):
    """CREATED 不可直接跳到 OUTPUT（必须经由标注、裁定两阶段）。"""
    th = users["teacher"]["headers"]
    _, task = _make_task_doc(client, users, "跳阶段")
    # 直接 finish → OUTPUT：应被拒
    r = client.post(f"/api/tasks/{task['id']}/status", headers=th, json={"action": "finish"})
    assert r.status_code == 409, r.text
    assert "跳阶段" in r.json()["detail"]
    # 正常逐级流转
    assert client.post(f"/api/tasks/{task['id']}/status", headers=th,
                       json={"action": "start"}).status_code == 200
    assert client.post(f"/api/tasks/{task['id']}/status", headers=th,
                       json={"action": "to_adjudication"}).status_code == 200
    assert client.post(f"/api/tasks/{task['id']}/status", headers=th,
                       json={"action": "finish"}).status_code == 200


def test_referenced_guide_cannot_be_overwritten(client, users):
    """已被任务引用的指南版本不可覆盖（否则在途标注的标签体系被改写）。"""
    th = users["teacher"]["headers"]
    doc, task = _make_task_doc(client, users, "指南覆盖")
    guide_id = task["guide_id"]
    ah = users["admin"]["headers"]
    guide = client.get(f"/api/guides/{guide_id}", headers=ah).json()
    r = client.post("/api/guides", headers=ah, json={
        "version": guide["version"], "name": "改名后的指南",
        "content_text": "新内容", "taxonomy": guide["taxonomy"], "overwrite": True,
    })
    assert r.status_code == 409, r.text
    assert "另存为新版本" in r.json()["detail"]
    # 原指南内容未被改写
    after = client.get(f"/api/guides/{guide_id}", headers=ah).json()
    assert after["name"] == guide["name"]
    assert after["content_text"] == guide["content_text"]


def test_adjudicate_requires_submitted_version(client, users):
    """文档无任何已提交版本时不可裁定（防止空文档直接定稿）。"""
    th = users["teacher"]["headers"]
    doc, task = _make_task_doc(client, users, "裁定前置")
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["stu1"]["id"]],
                      "roles": ["annotator"]})
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["teacher"]["id"]],
                      "roles": ["reference", "arbiter"]})
    mv = client.get(f"/api/documents/{doc['id']}/my-version", headers=th).json()
    # 标准答案未提交 → 裁定被拒
    r = client.post(f"/api/documents/{doc['id']}/adjudicate", headers=th,
                    json={"base_version_id": mv["id"], "note": ""})
    assert r.status_code == 409, r.text
    assert "尚无已提交的标注" in r.json()["detail"]
    # 提交标准答案后允许裁定
    _put_prop(client, th, mv["id"], doc["reasoning_text"])
    assert client.post(f"/api/versions/{mv['id']}/submit", headers=th).status_code == 200
    r2 = client.post(f"/api/documents/{doc['id']}/adjudicate", headers=th,
                     json={"base_version_id": mv["id"], "note": ""})
    assert r2.status_code == 200, r2.text
    assert r2.json()["kind"] == "final"


def test_annotation_version_unique_index_exists(client):
    """库级唯一索引存在：同一文档同一用户同一类型只能有一条版本。"""
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='annotation_versions' AND name='ux_annotation_versions'"
        )).fetchall()
    assert rows, "唯一索引 ux_annotation_versions 未建立"


def test_duplicate_version_insert_rejected(client):
    """绕过应用层直接插入重复版本会被数据库唯一索引拒绝。"""
    with engine.begin() as conn:
        row = conn.execute(text(
            "SELECT id, document_id, annotator_id, kind FROM annotation_versions LIMIT 1"
        )).fetchone()
        assert row is not None
        with pytest.raises(Exception):
            conn.execute(text(
                "INSERT INTO annotation_versions "
                "(document_id, annotator_id, kind, status, graph_layout, note, "
                " created_at, updated_at) "
                "VALUES (:d, :a, :k, 'draft', '{}', '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ), {"d": row["document_id"], "a": row["annotator_id"], "k": row["kind"]})
