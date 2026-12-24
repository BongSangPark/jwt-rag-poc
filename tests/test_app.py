from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import embed
import rag
from conftest import PASSWORD
from store import connect

APP = str(Path(__file__).resolve().parents[1] / "app.py")
SECRET = "s" * 32


def cite_first_permitted(question, chunks):
    ids = [c.id for c in chunks]
    used = "C-2" if "C-2" in ids else ids[0]
    return rag.Draft(found=True, answer=f"{used} 근거 답변", source_ids=[used])


@pytest.fixture
def app(db_path, monkeypatch):
    monkeypatch.setenv("APP_DB_PATH", str(db_path))
    monkeypatch.setenv("JWT_SECRET", SECRET)
    # C-2가 검색 상위에 오도록 질문 벡터를 C-2의 가짜 벡터와 같게 둔다.
    from seed_data import CHUNKS

    index = [c[0] for c in CHUNKS].index("C-2")
    monkeypatch.setattr(embed, "embed_query", lambda text: [1.0, index / 100])
    monkeypatch.setattr(rag, "generate", cite_first_permitted)
    return AppTest.from_file(APP, default_timeout=30).run()


def login(at, username, password=PASSWORD):
    at.text_input(key="username").input(username)
    at.text_input(key="password").input(password)
    return at.button(key="login").click().run()


def ask(at, question):
    at.text_input(key="question").input(question)
    return at.button(key="ask").click().run()


def open_chunk(at, chunk_id):
    at.text_input(key="chunk_id").input(chunk_id)
    return at.button(key="open").click().run()


def texts(at):
    """화면에 보이는 글자를 모두 모은다."""
    values = []
    for kind in ("title", "subheader", "caption", "markdown", "text", "error", "warning", "info", "success"):
        values += [str(element.value) for element in getattr(at, kind)]
    values += [frame.value.to_string() for frame in at.dataframe]
    return "\n".join(values)


def set_db_level(db_path, username, level):
    with connect(db_path) as db:
        db.execute("UPDATE users SET level = ? WHERE username = ?", (level, username))


def test_login_shows_name_and_level(app):
    assert "노바랩스" not in texts(app) and "연차" not in texts(app)
    login(app, "staff")
    assert "staff" in texts(app) and "사원" in texts(app)
    assert "연차휴가 규정" in texts(app) and "노바랩스" not in texts(app)


def test_wrong_password_same_message(app):
    login(app, "nobody")
    unknown = [e.value for e in app.error]
    login(app, "staff", "wrong-password")
    assert unknown and [e.value for e in app.error] == unknown


def test_demotion_hides_previous_result(app, db_path):
    login(app, "exec")
    ask(app, "인수합병 검토 중인 회사가 어디야?")
    assert "C-2 근거 답변" in texts(app) and "노바랩스" in texts(app)
    set_db_level(db_path, "exec", 1)
    app.run()
    assert "근거 답변" not in texts(app) and "노바랩스" not in texts(app)


def test_body_rendered_verbatim(app):
    login(app, "hr")
    open_chunk(app, "B-1")
    assert any("3,800만 원~4,600만 원" in element.value for element in app.text)


def test_model_failure_is_not_not_found(app, monkeypatch):
    def broken(question, chunks):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(rag, "generate", broken)
    login(app, "staff")
    ask(app, "연차는?")
    assert [e.value for e in app.error] == ["답변 생성에 실패했습니다. 잠시 후 다시 시도하세요."]
    assert rag.NOT_FOUND not in texts(app) and "secret detail" not in texts(app)
    assert not app.exception


def test_too_long_question_explained(app):
    login(app, "staff")
    ask(app, "가" * 301)
    assert any("300자" in e.value for e in app.error)
    assert not app.exception


@pytest.mark.parametrize("chunk_id", ["C-2", "Z-9"])
def test_open_chunk_same_for_forbidden_and_missing(app, chunk_id):
    login(app, "staff")
    open_chunk(app, chunk_id)
    assert [w.value for w in app.warning] == ["찾을 수 없습니다"]
    assert "노바랩스" not in texts(app)


def test_logout_returns_to_login(app):
    login(app, "staff")
    app.button(key="logout").click().run()
    assert app.text_input(key="username") is not None
    assert "연차휴가 규정" not in texts(app)
    app.run()
    assert "연차휴가 규정" not in texts(app)


def test_model_value_error_is_not_shown_to_user(app, monkeypatch):
    # 구조화 출력 파싱 실패는 ValueError 계열이라 입력 오류로 오인하면 안 된다.
    def broken(question, chunks):
        raise ValueError("internal parser detail")

    monkeypatch.setattr(rag, "generate", broken)
    login(app, "staff")
    ask(app, "연차는?")
    assert [e.value for e in app.error] == ["답변 생성에 실패했습니다. 잠시 후 다시 시도하세요."]
    assert "internal parser detail" not in texts(app)


# --- 관리자 화면 ---

def tab_labels(at):
    return [tab.label for tab in at.tabs]


def level_of(db_path, username):
    with connect(db_path) as db:
        return db.execute("SELECT level FROM users WHERE username = ?", (username,)).fetchone()[0]


def test_admin_tab_only_for_admin(app):
    login(app, "staff")
    assert "관리자" not in tab_labels(app)
    app.button(key="logout").click().run()
    login(app, "admin")
    assert "관리자" in tab_labels(app)


def test_admin_changes_level(app, db_path):
    login(app, "admin")
    app.selectbox(key="target_user").set_value("staff")
    app.selectbox(key="target_level").set_value(3)
    app.button(key="save_level").click().run()
    assert level_of(db_path, "staff") == 3
    assert any("staff" in s.value for s in app.success)
    # 저장한 화면의 유저 목록에도 바로 반영된다.
    assert "3" in app.dataframe[-1].value.query("아이디 == 'staff'")["등급"].iloc[0]


def test_admin_adds_document(app, db_path, monkeypatch):
    monkeypatch.setattr(embed, "embed_passages", lambda items: [[1.0, 0.0] for _ in items])
    login(app, "admin")
    app.text_input(key="doc_title").input("보안 수칙")
    app.text_area(key="doc_body").input("첫 문단\n\n둘째 문단")
    app.selectbox(key="doc_level").set_value(2)
    app.button(key="add_document").click().run()
    assert any("2개" in s.value for s in app.success)
    with connect(db_path) as db:
        rows = db.execute("SELECT min_level FROM chunks WHERE title = '보안 수칙'").fetchall()
    assert rows == [(2,), (2,)]


def test_admin_document_error_explained(app):
    login(app, "admin")
    app.text_area(key="doc_body").input("본문")
    app.button(key="add_document").click().run()
    assert any("제목" in e.value for e in app.error)
    assert not app.exception


def test_demoted_admin_flag_hides_tab(app, db_path):
    login(app, "admin")
    with connect(db_path) as db:
        db.execute("UPDATE users SET is_admin = 0 WHERE username = 'admin'")
    app.run()
    assert "관리자" not in tab_labels(app)


def test_expired_token_cannot_run_admin_action(app, db_path):
    import time

    import auth

    login(app, "admin")
    app.selectbox(key="target_user").set_value("staff")
    app.selectbox(key="target_level").set_value(3)
    with connect(db_path) as db:
        admin_id = db.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0]
    app.session_state["token"] = auth.issue_token(admin_id, SECRET, now=int(time.time()) - 7200)
    app.button(key="save_level").click().run()
    assert level_of(db_path, "staff") == 1
    assert app.text_input(key="username") is not None
