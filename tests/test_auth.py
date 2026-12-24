import time

import jwt
import pytest

from auth import authenticate, current_user, issue_token, load_secret, verify_token
from conftest import PASSWORD
from store import connect

SECRET = "s" * 32


def test_login(db_path):
    with connect(db_path) as db:
        assert isinstance(authenticate(db, "staff", PASSWORD), int)
        assert authenticate(db, " Staff ", PASSWORD) == authenticate(db, "staff", PASSWORD)
        assert authenticate(db, "staff", "wrong-password") is None
        assert authenticate(db, "nobody", PASSWORD) is None


def test_token_roundtrip_and_claims():
    token = issue_token(7, SECRET)
    assert verify_token(token, SECRET) == 7
    claims = jwt.decode(token, SECRET, algorithms=["HS256"])
    assert set(claims) == {"sub", "iat", "exp"}
    assert claims["exp"] - claims["iat"] == 3600


def _claims():
    now = int(time.time())
    return {"sub": "7", "iat": now, "exp": now + 3600}


@pytest.mark.parametrize("token", [
    issue_token(7, SECRET)[:-2] + ("aa" if not issue_token(7, SECRET).endswith("aa") else "bb"),
    issue_token(7, SECRET, now=int(time.time()) - 7200),
    issue_token(7, "x" * 32),
    jwt.encode(_claims(), None, algorithm="none"),
    jwt.encode(_claims(), "s" * 64, algorithm="HS512"),
    jwt.encode({"sub": "7"}, SECRET, algorithm="HS256"),
    jwt.encode({**_claims(), "sub": "seven"}, SECRET, algorithm="HS256"),
    "garbage", "a.b.c", "", None,
])
def test_bad_token_rejected(token):
    assert verify_token(token, SECRET) is None


def test_current_user_reads_level_from_db(db_path):
    with connect(db_path) as db:
        user_id = authenticate(db, "staff", PASSWORD)
        token = issue_token(user_id, SECRET)
        assert current_user(db, token, SECRET).level == 1
        db.execute("UPDATE users SET level = 3 WHERE id = ?", (user_id,))
        assert current_user(db, token, SECRET).level == 3
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        assert current_user(db, token, SECRET) is None


def test_short_secret_refused(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(RuntimeError):
        load_secret()
    monkeypatch.setenv("JWT_SECRET", SECRET)
    assert load_secret() == SECRET
