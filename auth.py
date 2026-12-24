"""비밀번호 확인과 JWT. 토큰에는 유저 ID만 담고 등급은 DB에서 읽는다."""

import os
import secrets
import time
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

import store

ALGORITHM = "HS256"
TTL_SECONDS = 3600
COOKIE = "jwt_rag_token"
PASSWORDS = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)


def hash_password(password: str) -> str:
    return PASSWORDS.hash(password)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return PASSWORDS.hash(secrets.token_urlsafe(32))


def authenticate(db, username: str, password: str) -> int | None:
    account = store.find_credentials(db, username.strip().lower())
    try:
        # 없는 ID도 같은 시간이 걸리도록 더미 해시를 검증한다.
        PASSWORDS.verify(account[1] if account else _dummy_hash(), password)
    except VerificationError:
        return None
    return account[0] if account else None


def load_secret() -> str:
    secret = os.getenv("JWT_SECRET", "")
    if len(secret.encode()) < 32:
        raise RuntimeError("JWT_SECRET은 32바이트 이상이어야 합니다.")
    return secret


def issue_token(user_id: int, secret: str, now: int | None = None) -> str:
    issued = int(time.time()) if now is None else now
    claims = {"sub": str(user_id), "iat": issued, "exp": issued + TTL_SECONDS}
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def verify_token(token: str | None, secret: str) -> int | None:
    if not token:
        return None
    try:
        claims = jwt.decode(
            token, secret, algorithms=[ALGORITHM], options={"require": ["sub", "iat", "exp"]}
        )
        return int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None


def current_user(db, token: str | None, secret: str) -> store.User | None:
    user_id = verify_token(token, secret)
    return None if user_id is None else store.get_user(db, user_id)
