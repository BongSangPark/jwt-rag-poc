import pytest

from rag import NOT_FOUND, Answer, Draft, ask, still_visible
from store import Chunk, connect, find_credentials, get_user


def _user(db, name):
    return get_user(db, find_credentials(db, name)[0])


def _run(db_path, draft=None, question="인수합병?", name="staff"):
    seen = []

    def fake(q, chunks):
        seen.extend(chunks)
        return draft or Draft(found=False, answer="", source_ids=[])

    with connect(db_path) as db:
        answer, chunks = ask(db, _user(db, name), question, embed_fn=lambda q: [1.0, 0.0], generate_fn=fake)
    return answer, chunks, seen


def test_only_permitted_chunks_reach_model(db_path):
    _, chunks, seen = _run(db_path)
    assert seen and seen == chunks
    assert all(c.min_level <= 1 for c in seen)


@pytest.mark.parametrize("draft", [
    Draft(found=False, answer="비밀", source_ids=["A-1"]),
    Draft(found=True, answer="근거 없음", source_ids=[]),
    Draft(found=True, answer="범위 밖", source_ids=["C-2"]),
])
def test_unsupported_draft_becomes_fixed_message(db_path, draft):
    answer, _, _ = _run(db_path, draft)
    assert answer == Answer(False, NOT_FOUND, ())


def test_supported_draft_passes_through(db_path):
    _, chunks, _ = _run(db_path)
    used = chunks[0].id
    answer, _, _ = _run(db_path, Draft(found=True, answer="답", source_ids=[used]))
    assert answer == Answer(True, "답", (used,))


@pytest.mark.parametrize("question", ["", "   ", "가" * 301])
def test_question_length_rejected(db_path, question):
    with pytest.raises(ValueError):
        _run(db_path, question=question)


def test_question_of_300_characters_allowed(db_path):
    _run(db_path, question="가" * 300)


def test_generation_error_propagates(db_path):
    def broken(q, chunks):
        raise RuntimeError("boom")

    with connect(db_path) as db, pytest.raises(RuntimeError):
        ask(db, _user(db, "staff"), "연차?", embed_fn=lambda q: [1.0, 0.0], generate_fn=broken)


def test_still_visible():
    chunks = [Chunk("a", "a", "t", "b", 1), Chunk("c", "c", "t", "b", 3)]
    assert still_visible(chunks, 3)
    assert not still_visible(chunks, 1)
