import re

import pytest

from store import connect, find_credentials, get_chunk, get_user, list_chunks, search_chunks


@pytest.mark.parametrize("level,count", [(1, 5), (2, 10), (3, 15)])
def test_level_limits_list_and_search(db_path, level, count):
    with connect(db_path) as db:
        listed = list_chunks(db, level)
        found = search_chunks(db, level, [1.0, 0.0], k=100)
    assert len(listed) == len(found) == count
    assert max(c.min_level for c in listed + found) <= level


def test_search_orders_by_similarity_within_permitted(db_path):
    with connect(db_path) as db:
        found = search_chunks(db, 1, [0.0, 1.0])
    assert len(found) == 4
    assert [c.score for c in found] == sorted((c.score for c in found), reverse=True)
    assert all(c.min_level == 1 for c in found)


def test_forbidden_and_missing_chunk_look_the_same(db_path):
    with connect(db_path) as db:
        assert get_chunk(db, 1, "C-2") is None
        assert get_chunk(db, 1, "Z-9") is None
        assert get_chunk(db, 3, "C-2").title == "인수합병 검토안(대외비)"


def test_seed_accounts(db_path):
    expected = {"staff": (1, False), "hr": (2, False), "exec": (3, False), "admin": (3, True)}
    with connect(db_path) as db:
        for name, (level, is_admin) in expected.items():
            user_id, _ = find_credentials(db, name)
            user = get_user(db, user_id)
            assert (user.username, user.level, user.is_admin) == (name, level, is_admin)


def test_seed_recreates_database(db_path):
    from conftest import PASSWORD, USERS, fake_passages
    from seed import seed

    with connect(db_path) as db:
        db.execute("DELETE FROM chunks")
    seed(db_path, {name: PASSWORD for name in USERS}, embed_fn=fake_passages)
    with connect(db_path) as db:
        assert len(list_chunks(db, 3)) == 15


@pytest.mark.parametrize("table", ["users", "chunks"])
def test_every_column_has_korean_description(db_path, table):
    with connect(db_path) as db:
        ddl = db.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
        columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
    for column in columns:
        line = next(line.strip() for line in ddl.splitlines() if line.strip().startswith(column + " "))
        assert re.search(r"--.*[가-힣]", line), column
