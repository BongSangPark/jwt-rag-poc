import pytest

from conftest import fake_passages
from store import (add_document, connect, find_credentials, get_user, list_chunks, list_users,
                   set_level, split_paragraphs)


def _id(db, name):
    return find_credentials(db, name)[0]


@pytest.mark.parametrize("actor", ["staff", "exec"])
def test_non_admin_cannot_manage(db_path, actor):
    with connect(db_path) as db:
        actor_id = _id(db, actor)
        with pytest.raises(PermissionError):
            list_users(db, actor_id)
        with pytest.raises(PermissionError):
            set_level(db, actor_id, "staff", 3)
        with pytest.raises(PermissionError):
            add_document(db, actor_id, "제목", "본문", 1, embed_fn=fake_passages)
        assert get_user(db, _id(db, "staff")).level == 1
        assert len(list_chunks(db, 3)) == 15


def test_unknown_actor_cannot_manage(db_path):
    with connect(db_path) as db, pytest.raises(PermissionError):
        list_users(db, 9999)


def test_set_level(db_path):
    with connect(db_path) as db:
        admin = _id(db, "admin")
        assert [u.username for u in list_users(db, admin)] == ["admin", "exec", "hr", "staff"]
        set_level(db, admin, "staff", 3)
        assert get_user(db, _id(db, "staff")).level == 3
        for username, level in (("staff", 0), ("staff", 4), ("nobody", 2)):
            with pytest.raises(ValueError):
                set_level(db, admin, username, level)


def test_added_document_respects_level(db_path):
    with connect(db_path) as db:
        count = add_document(db, _id(db, "admin"), " 보안 수칙 ", "첫 문단\n\n둘째 문단", 2, embed_fn=fake_passages)
        assert count == 2
        assert not [c for c in list_chunks(db, 1) if c.title == "보안 수칙"]
        added = [c for c in list_chunks(db, 2) if c.title == "보안 수칙"]
    assert [c.body for c in added] == ["첫 문단", "둘째 문단"]
    assert len({c.doc_id for c in added}) == 1
    assert [c.id for c in added] == [f"{added[0].doc_id}-1", f"{added[0].doc_id}-2"]


def test_split_paragraphs():
    assert split_paragraphs("가\r\n\r\n   \r\n\r\n나\r\n") == ["가", "나"]
    assert [len(p) for p in split_paragraphs("a" * 1100)] == [500, 500, 100]
    assert split_paragraphs("aaaa bbbb", limit=6) == ["aaaa", "bbbb"]


@pytest.mark.parametrize("title,body,level", [
    ("", "본문", 1), ("   ", "본문", 1), ("가" * 101, "본문", 1),
    ("제목", "", 1), ("제목", " \n\n ", 1), ("제목", "a" * 5001, 1), ("제목", "본문", 4),
])
def test_add_document_validation(db_path, title, body, level):
    with connect(db_path) as db:
        with pytest.raises(ValueError):
            add_document(db, _id(db, "admin"), title, body, level, embed_fn=fake_passages)
        assert len(list_chunks(db, 3)) == 15


def test_embed_failure_leaves_no_partial_document(db_path):
    def broken(texts):
        raise RuntimeError("model unavailable")

    with connect(db_path) as db:
        with pytest.raises(RuntimeError):
            add_document(db, _id(db, "admin"), "제목", "가\n\n나", 1, embed_fn=broken)
        assert len(list_chunks(db, 3)) == 15
