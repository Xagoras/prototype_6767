"""初始化可重复运行的 Vue 安全演示账号、正式任务与独立练习案例。"""
from .auth import hash_password
from .database import SessionLocal
from .models import PracticeCase, SecureTask, User

DEMO_USERS = [
    ("admin", "系统管理员", ["admin"], False),
    ("leader", "项目负责人", ["project_leader"], True),
    ("labeler", "标注员", ["labeler"], False),
    ("student", "练习学生", ["student"], False),
]
DEMO_PASSWORD = "123456"

DOCUMENT = (
    "本院认为，依法成立的合同，自成立时生效。当事人应当按照约定全面履行自己的义务。"
    "本案中，原告已依约提供劳务，被告应按照约定给付劳务报酬。"
)
STANDARD_ANSWER = {
    "propositions": [
        {"text": "依法成立的合同，自成立时生效。", "type_code": "GM", "subtype_code": "GM-L"},
        {"text": "当事人应当按照约定全面履行自己的义务。", "type_code": "GM", "subtype_code": "GM-L"},
        {"text": "原告已依约提供劳务", "type_code": "SF"},
        {"text": "被告应按照约定给付劳务报酬。", "type_code": "SM"},
    ],
    "relations": [{"type": "S", "args": [0, 1]}, {"type": "M", "args": [{"type": "J", "args": [2, 3]}, 1]}],
}


def _stamp_offsets(content: str, answer: dict) -> dict:
    """为参考答案补全字符起止偏移（Unicode 码点），供前端定位与比对使用。"""
    cursor = 0
    propositions = []
    for item in answer.get("propositions", []):
        updated = dict(item)
        start = content.find(item["text"], cursor)
        if start == -1:
            start = content.find(item["text"])
        if start != -1:
            updated["char_start"] = start
            updated["char_end"] = start + len(item["text"])
            cursor = start + len(item["text"])
        propositions.append(updated)
    return {**answer, "propositions": propositions}


def seed_secure_demo() -> None:
    db = SessionLocal()
    try:
        users: dict[str, User] = {}
        for username, display, roles, review_permit in DEMO_USERS:
            record = db.query(User).filter_by(username=username).first()
            if record is None:
                record = User(username=username, password_hash=hash_password(DEMO_PASSWORD),
                              display_name=display, roles=roles,
                              is_admin="admin" in roles, review_permit=review_permit,
                              can_adjudicate=review_permit, is_active=True, status="active")
                db.add(record)
            users[username] = record
        db.flush()

        task = db.query(SecureTask).filter_by(name="安全演示任务：劳务报酬争议").first()
        if task is None:
            task = SecureTask(name="安全演示任务：劳务报酬争议", document_content=DOCUMENT,
                              created_by=users["leader"].id,
                              assign_label_users=[users["labeler"].id],
                              assign_review_users=[users["leader"].id], status="assigned")
            db.add(task)

        cases = [
            ("劳务报酬纠纷练习", DOCUMENT, _stamp_offsets(DOCUMENT, STANDARD_ANSWER)),
            ("合同履行争议练习", "依法成立的合同受法律保护。原告已履行合同义务，被告未按约支付费用，应承担继续履行责任。", _stamp_offsets(
                "依法成立的合同受法律保护。原告已履行合同义务，被告未按约支付费用，应承担继续履行责任。", {
                    "propositions": [
                        {"text": "依法成立的合同受法律保护。", "type_code": "GM", "subtype_code": "GM-L"},
                        {"text": "原告已履行合同义务", "type_code": "SF"},
                        {"text": "被告未按约支付费用", "type_code": "SF"},
                        {"text": "应承担继续履行责任。", "type_code": "SM"},
                    ],
                    "relations": [{"type": "S", "args": [1, 3]}, {"type": "A", "args": [2, 1]}],
                })),
        ]
        for title, content, answer in cases:
            case = db.query(PracticeCase).filter_by(title=title).first()
            if case is None:
                db.add(PracticeCase(title=title, document_content=content,
                                    standard_answer=answer, is_published=True))
            elif not any("char_start" in item for item in (case.standard_answer or {}).get("propositions", [])):
                case.standard_answer = answer
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    seed_secure_demo()
