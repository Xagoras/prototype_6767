"""第六批（评审报告 4.3 / 4.4）后端测试：讲评写入与可见性、一致性反馈门禁、审计日志可见范围。"""
import pytest

from tests.test_flow import _put_props


def _make_doc(client, users, name):
    """建任务 + 文档 + 分配（teacher: reference/arbiter，stu1: annotator）。"""
    th = users["teacher"]["headers"]
    guides = client.get("/api/guides", headers=th).json()
    if guides:
        guide_id = guides[0]["id"]
    else:
        from app.services.taxonomy import default_taxonomy
        guide_id = client.post("/api/guides", headers=users["admin"]["headers"], json={
            "version": "v1.1", "name": "测试指南",
            "content_text": "测试", "taxonomy": default_taxonomy(),
        }).json()["id"]
    task = client.post("/api/tasks", headers=th,
                       json={"name": name, "guide_id": guide_id}).json()
    text = ("本院认为，依法成立的合同，自成立时生效。当事人应当按照约定全面履行自己的义务。"
            "本案中，原告已依约提供劳务，被告应按照约定给付劳务报酬。判决如下：支持原告。")
    doc = client.post(f"/api/tasks/{task['id']}/documents/text", headers=th,
                      json={"name": name + "文书", "text": text}).json()
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["stu1"]["id"]],
                      "roles": ["annotator"]})
    client.post(f"/api/tasks/{task['id']}/assignments", headers=th,
                json={"document_ids": [doc["id"]],
                      "user_ids": [users["teacher"]["id"]],
                      "roles": ["reference", "arbiter"]})
    return doc, task


@pytest.fixture(scope="module")
def b6_doc(client, users):
    return _make_doc(client, users, "第六批测试任务")


def test_teaching_writable_after_reference_submitted(client, users, b6_doc):
    """标准答案已提交后仍可补写讲评（讲评是教学层数据，不受标注版本只读限制）。"""
    doc, _ = b6_doc
    th = users["teacher"]["headers"]
    ref = client.get(f"/api/documents/{doc['id']}/my-version", headers=th).json()
    assert ref["kind"] == "reference"
    assert _put_props(client, th, ref["id"], doc["reasoning_text"]).status_code == 200
    assert client.post(f"/api/versions/{ref['id']}/submit", headers=th).status_code == 200

    r = client.put(f"/api/versions/{ref['id']}/teaching", headers=th, json={
        "items": [{"seq": 1, "teaching_point": "合同成立要件",
                   "legal_basis": "《民法典》第502条", "pitfall": "成立与生效之分"}]})
    assert r.status_code == 200, r.text
    note = r.json()["notes"][0]
    assert note["teaching_point"] == "合同成立要件"
    assert note["legal_basis"] == "《民法典》第502条"
    assert note["pitfall"] == "成立与生效之分"

    # 标注员无权写讲评
    s1h = users["stu1"]["headers"]
    assert client.put(f"/api/versions/{ref['id']}/teaching", headers=s1h, json={
        "items": [{"seq": 1, "teaching_point": "x", "legal_basis": "y", "pitfall": "z"}]
    }).status_code == 403


def test_teaching_and_consistency_gated_until_submit(client, users, b6_doc):
    """提交前看不到标准答案讲评与一致性反馈；提交后开放。"""
    doc, _ = b6_doc
    s1h = users["stu1"]["headers"]
    mv = client.get(f"/api/documents/{doc['id']}/my-version", headers=s1h).json()

    r = client.get(f"/api/documents/{doc['id']}/teaching", headers=s1h)
    assert r.status_code == 403
    assert "提交" in r.json()["detail"]
    r = client.get(f"/api/documents/{doc['id']}/consistency", headers=s1h)
    assert r.status_code == 403

    assert _put_props(client, s1h, mv["id"], doc["reasoning_text"]).status_code == 200
    assert client.post(f"/api/versions/{mv['id']}/submit", headers=s1h).status_code == 200

    r = client.get(f"/api/documents/{doc['id']}/teaching", headers=s1h)
    assert r.status_code == 200
    assert len(r.json()["notes"]) == 2
    assert r.json()["notes"][0]["teaching_point"] == "合同成立要件"

    r = client.get(f"/api/documents/{doc['id']}/consistency", headers=s1h)
    assert r.status_code == 200
    data = r.json()
    assert data["aligned_count"] == 2
    assert data["counts"]["identical"] == 2
    assert data["granularity_rate"] == 0.0
    assert data["relation_counts"]["missing"] == 0
    assert data["relation_counts"]["extra"] == 0


def test_consistency_reports_type_difference(client, users):
    """类型不同 → 计入 type 差异并给出定位。"""
    doc, _ = _make_doc(client, users, "第六批类型差异任务")
    th = users["teacher"]["headers"]
    s1h = users["stu1"]["headers"]
    text = doc["reasoning_text"]
    p1 = text.index("依法成立")
    e1 = text.index("。", p1) + 1

    ref = client.get(f"/api/documents/{doc['id']}/my-version", headers=th).json()
    assert client.put(f"/api/versions/{ref['id']}/content", headers=th, json={
        "propositions": [{"char_start": p1, "char_end": e1, "text": text[p1:e1],
                          "type_code": "SM", "subtype_code": None}],
        "relations": [], "graph_layout": {"positions": {}}}).status_code == 200

    mv = client.get(f"/api/documents/{doc['id']}/my-version", headers=s1h).json()
    assert client.put(f"/api/versions/{mv['id']}/content", headers=s1h, json={
        "propositions": [{"char_start": p1, "char_end": e1, "text": text[p1:e1],
                          "type_code": "GM", "subtype_code": "GM-L"}],
        "relations": [], "graph_layout": {"positions": {}}}).status_code == 200
    assert client.post(f"/api/versions/{mv['id']}/submit", headers=s1h).status_code == 200

    data = client.get(f"/api/documents/{doc['id']}/consistency", headers=s1h).json()
    type_items = [it for it in data["items"] if it["category"] == "type"]
    assert len(type_items) == 1
    assert type_items[0]["my_type"] == "GM"
    assert type_items[0]["ref_type"] == "SM"
    assert data["counts"]["type"] == 1


def test_audit_visibility_scope(client, users, b6_doc):
    """审计日志可见范围：管理员全部、任务创建者本任务、其他用户仅本人。"""
    _, task = b6_doc
    admin_h = users["admin"]["headers"]
    th = users["teacher"]["headers"]
    s1h = users["stu1"]["headers"]

    all_rows = client.get("/api/audit-logs", headers=admin_h, params={"limit": 300}).json()
    assert len(all_rows) > 0
    assert len({r["user_id"] for r in all_rows}) > 1

    mine = client.get("/api/audit-logs", headers=s1h, params={"limit": 300}).json()
    assert mine
    assert all(r["user_id"] == users["stu1"]["id"] for r in mine)

    task_rows = client.get("/api/audit-logs", headers=th, params={"task_id": task["id"]}).json()
    assert all(r["task_id"] == task["id"] for r in task_rows)

    actions = {r["action"] for r in all_rows}
    assert "teaching_edit" in actions
    # 登录也要留痕
    assert client.post("/api/auth/login",
                       json={"username": "stu1", "password": "demo123"}).status_code == 200
    after = client.get("/api/audit-logs", headers=admin_h, params={"limit": 300}).json()
    assert "login" in {r["action"] for r in after}
