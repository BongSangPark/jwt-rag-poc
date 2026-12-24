"""JWT 로그인 유저의 등급에 따라 조회되는 청크가 달라지는 사내 문서 챗봇."""

import json
import logging
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

import auth
import rag
import store

load_dotenv(Path(__file__).with_name(".env"), encoding="utf-8-sig")
logger = logging.getLogger(__name__)

LEVELS = {1: "사원", 2: "인사담당", 3: "임원"}
BAD_LOGIN = "아이디 또는 비밀번호가 올바르지 않습니다."
GENERATION_ERROR = "답변 생성에 실패했습니다. 잠시 후 다시 시도하세요."
CHUNK_MISSING = "찾을 수 없습니다"


def write_cookie(token):
    """토큰을 브라우저 쿠키에 쓰거나(token) 지운다(None). HttpOnly는 만들 수 없다."""
    max_age = auth.TTL_SECONDS if token else 0
    value = f"{auth.COOKIE}={token or ''}; Path=/; SameSite=Lax; Max-Age={max_age}"
    st.html(f"<script>document.cookie={json.dumps(value)};</script>", unsafe_allow_javascript=True)


def resolve_user(secret):
    """실행마다 토큰을 검증하고 등급을 DB에서 다시 읽는다."""
    token = st.session_state.get("token")
    if token is None and not st.session_state.get("logged_out"):
        # 접속 시점의 쿠키라서 로그아웃한 세션에서는 읽지 않는다.
        token = st.context.cookies.get(auth.COOKIE)
    with store.connect() as db:
        user = auth.current_user(db, token, secret)
    if user:
        st.session_state.token = token
    else:
        st.session_state.pop("token", None)
        st.session_state.pop("result", None)
    return user


def login_screen(secret):
    if st.session_state.get("logged_out"):
        write_cookie(None)
    with st.form("login_form"):
        username = st.text_input("아이디", key="username")
        password = st.text_input("비밀번호", type="password", key="password")
        submitted = st.form_submit_button("로그인", key="login")
    if not submitted:
        return
    with store.connect() as db:
        user_id = auth.authenticate(db, username, password)
    if user_id is None:
        st.error(BAD_LOGIN)
        return
    st.session_state.pop("logged_out", None)
    st.session_state.token = auth.issue_token(user_id, secret)
    st.rerun()


def chunk_card(chunk, extra=""):
    # 원문 그대로 보여준다. 마크다운으로 해석하면 '~'가 취소선이 된다.
    with st.container(border=True):
        st.text(f"{chunk.id} · {chunk.title} · {LEVELS[chunk.min_level]} 이상{extra}")
        st.text(chunk.body)


def ask_section(user):
    with st.form("question_form"):
        question = st.text_input("질문", key="question", placeholder="예: 인수합병 검토 중인 회사가 어디야?")
        asked = st.form_submit_button("질문하기", key="ask")
    if asked:
        st.session_state.pop("result", None)
        try:
            with st.spinner("문서를 찾는 중입니다. 처음 질문은 시간이 걸릴 수 있습니다."):
                with store.connect() as db:
                    answer, chunks = rag.ask(db, user, question)
        except rag.QuestionError as error:
            st.error(str(error))
        except Exception as error:
            logger.warning("답변 생성 실패 (%s)", type(error).__name__)
            st.error(GENERATION_ERROR)
        else:
            st.session_state.result = (user.id, question, answer, chunks)

    result = st.session_state.get("result")
    if not result:
        return
    owner, asked_question, answer, chunks = result
    # 강등된 뒤에는 이전에 받은 답과 청크를 다시 보여주지 않는다.
    if owner != user.id or not rag.still_visible(chunks, user.level):
        st.session_state.pop("result")
        return
    st.subheader("답변")
    st.text(f"Q. {asked_question}")
    st.text(answer.text)
    st.subheader("이번에 검색된 청크")
    for chunk in chunks:
        cited = " · 인용" if chunk.id in answer.source_ids else ""
        chunk_card(chunk, f" · 유사도 {chunk.score:.3f}{cited}")


def browse_section(user):
    st.subheader("내가 볼 수 있는 청크")
    with store.connect() as db:
        chunks = store.list_chunks(db, user.level)
    st.dataframe(
        [{"ID": c.id, "제목": c.title, "등급": LEVELS[c.min_level]} for c in chunks],
        hide_index=True,
    )
    with st.form("open_form"):
        chunk_id = st.text_input("청크 ID로 열기", key="chunk_id")
        opened = st.form_submit_button("열기", key="open")
    if opened and chunk_id.strip():
        with store.connect() as db:
            chunk = store.get_chunk(db, user.level, chunk_id.strip())
        if chunk:
            chunk_card(chunk)
        else:
            st.warning(CHUNK_MISSING)


def chat_screen(user):
    ask_section(user)
    st.divider()
    browse_section(user)


def acting_user_id(db):
    """콜백은 화면을 다시 그리기 전에 실행되므로 토큰을 여기서도 검증한다."""
    user = auth.current_user(db, st.session_state.get("token"), auth.load_secret())
    if user is None:
        raise PermissionError("다시 로그인하세요.")
    return user.id


def run_admin_action(action):
    try:
        with store.connect() as db:
            st.session_state.notice = ("success", action(db, acting_user_id(db)))
    except (PermissionError, ValueError) as error:
        st.session_state.notice = ("error", str(error))
    except Exception as error:
        logger.warning("관리자 작업 실패 (%s)", type(error).__name__)
        st.session_state.notice = ("error", "저장하지 못했습니다. 잠시 후 다시 시도하세요.")


def save_level():
    username, level = st.session_state.target_user, st.session_state.target_level

    def action(db, actor_id):
        store.set_level(db, actor_id, username, level)
        return f"{username} 등급을 {LEVELS[level]}(으)로 바꿨습니다."

    run_admin_action(action)


def add_document():
    title, body = st.session_state.doc_title, st.session_state.doc_body
    level = st.session_state.doc_level

    def action(db, actor_id):
        count = store.add_document(db, actor_id, title, body, level)
        st.session_state.doc_title = st.session_state.doc_body = ""
        return f"'{title.strip()}' 문서를 청크 {count}개로 저장했습니다."

    run_admin_action(action)


def level_label(level):
    return f"{level} {LEVELS[level]}"


def admin_screen(user):
    notice = st.session_state.pop("notice", None)
    if notice:
        getattr(st, notice[0])(notice[1])
    with store.connect() as db:
        users = store.list_users(db, user.id)

    st.subheader("유저 등급 변경")
    with st.form("level_form"):
        st.selectbox("유저", [u.username for u in users], key="target_user")
        st.selectbox("새 등급", list(LEVELS), format_func=level_label, key="target_level")
        st.form_submit_button("저장", key="save_level", on_click=save_level)
    st.dataframe(
        [{"아이디": u.username, "등급": level_label(u.level), "관리자": "O" if u.is_admin else ""} for u in users],
        hide_index=True,
    )

    st.subheader("문서 추가")
    with st.form("document_form"):
        st.text_input("제목", key="doc_title")
        st.text_area("본문 (빈 줄로 나눈 문단이 청크가 됩니다)", key="doc_body", height=200)
        st.selectbox("열람 등급", list(LEVELS), format_func=level_label, key="doc_level")
        st.form_submit_button("추가", key="add_document", on_click=add_document)


def main():
    st.set_page_config(page_title="한빛테크 사내 문서 챗봇")
    st.title("한빛테크 사내 문서 챗봇")
    if not store.db_path().exists():
        st.error("DB가 없습니다. 먼저 python seed.py 를 실행하세요.")
        return
    secret = auth.load_secret()
    user = resolve_user(secret)
    if user is None:
        login_screen(secret)
        return
    write_cookie(st.session_state.token)
    st.text(f"{user.username} · {LEVELS[user.level]} 등급")
    if st.button("로그아웃", key="logout"):
        st.session_state.clear()
        st.session_state.logged_out = True
        st.rerun()
    if not user.is_admin:
        chat_screen(user)
        return
    chat_tab, admin_tab = st.tabs(["챗봇", "관리자"])
    with chat_tab:
        chat_screen(user)
    with admin_tab:
        admin_screen(user)


main()
