"""SQLite 저장소. chunks 테이블을 읽는 SQL은 이 파일에만 둔다."""

import math
import os
import re
import secrets
import sqlite3
import struct
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import embed

ROOT = Path(__file__).parent


@dataclass(frozen=True)
class User:
    id: int
    username: str
    level: int
    is_admin: bool


@dataclass(frozen=True)
class Chunk:
    id: str
    doc_id: str
    title: str
    body: str
    min_level: int
    score: float | None = None


def db_path() -> Path:
    return Path(os.getenv("APP_DB_PATH") or ROOT / "data" / "app.db")


def pack(vector) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


def _cosine(left: bytes, right: bytes) -> float:
    a = struct.unpack(f"{len(left) // 4}f", left)
    b = struct.unpack(f"{len(right) // 4}f", right)
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


@contextmanager
def connect(path=None):
    path = Path(path or db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.create_function("cosine", 2, _cosine, deterministic=True)
    try:
        with db:
            yield db
    finally:
        db.close()


def init_db(db):
    db.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))


# --- 청크: 모든 조회는 호출자의 등급으로 먼저 거른다 ---

CHUNK_COLUMNS = "id, doc_id, title, body, min_level"


def search_chunks(db, level, query_vec, k=4) -> list[Chunk]:
    rows = db.execute(
        f"""SELECT {CHUNK_COLUMNS}, cosine(embedding, ?) AS score
            FROM chunks WHERE min_level <= ?
            ORDER BY score DESC, id LIMIT ?""",
        (pack(query_vec), level, k),
    )
    return [Chunk(*row) for row in rows]


def list_chunks(db, level) -> list[Chunk]:
    rows = db.execute(f"SELECT {CHUNK_COLUMNS} FROM chunks WHERE min_level <= ? ORDER BY id", (level,))
    return [Chunk(*row) for row in rows]


def get_chunk(db, level, chunk_id) -> Chunk | None:
    """없는 ID와 권한 없는 ID를 구분하지 않는다."""
    row = db.execute(
        f"SELECT {CHUNK_COLUMNS} FROM chunks WHERE id = ? AND min_level <= ?", (chunk_id, level)
    ).fetchone()
    return Chunk(*row) if row else None


def insert_chunk(db, chunk_id, doc_id, title, body, min_level, embedding):
    db.execute(
        "INSERT INTO chunks (id, doc_id, title, body, min_level, embedding) VALUES (?, ?, ?, ?, ?, ?)",
        (chunk_id, doc_id, title, body, min_level, pack(embedding)),
    )


# --- 유저 ---

def get_user(db, user_id) -> User | None:
    row = db.execute("SELECT id, username, level, is_admin FROM users WHERE id = ?", (user_id,)).fetchone()
    return User(row[0], row[1], row[2], bool(row[3])) if row else None


def find_credentials(db, username) -> tuple[int, str] | None:
    return db.execute("SELECT id, password_hash FROM users WHERE username = ?", (username,)).fetchone()


def create_user(db, username, password_hash, level, is_admin=False) -> int:
    return db.execute(
        "INSERT INTO users (username, password_hash, level, is_admin) VALUES (?, ?, ?, ?)",
        (username, password_hash, level, int(is_admin)),
    ).lastrowid


# --- 관리자 작업: 화면에서 숨기는 것과 별개로 여기서 권한을 확인한다 ---

MAX_TITLE, MAX_BODY, CHUNK_LIMIT = 100, 5000, 500


def _require_admin(db, actor_id):
    actor = get_user(db, actor_id)
    if actor is None or not actor.is_admin:
        raise PermissionError("관리자만 할 수 있습니다.")


def _require_level(level):
    if level not in (1, 2, 3):
        raise ValueError("등급은 1, 2, 3 중 하나여야 합니다.")


def list_users(db, actor_id) -> list[User]:
    _require_admin(db, actor_id)
    rows = db.execute("SELECT id, username, level, is_admin FROM users ORDER BY username")
    return [User(r[0], r[1], r[2], bool(r[3])) for r in rows]


def set_level(db, actor_id, username, level):
    _require_admin(db, actor_id)
    _require_level(level)
    if db.execute("UPDATE users SET level = ? WHERE username = ?", (level, username)).rowcount != 1:
        raise ValueError("없는 유저입니다.")


def split_paragraphs(body: str, limit: int = CHUNK_LIMIT) -> list[str]:
    """빈 줄로 문단을 나누고, 긴 문단은 limit 이하의 마지막 공백에서 자른다."""
    pieces = []
    for paragraph in re.split(r"\n\s*\n", body.replace("\r\n", "\n")):
        rest = paragraph.strip()
        while len(rest) > limit:
            space = rest.rfind(" ", 0, limit + 1)
            cut = space if space > 0 else limit
            pieces.append(rest[:cut].rstrip())
            rest = rest[cut:].lstrip()
        if rest:
            pieces.append(rest)
    return pieces


def add_document(db, actor_id, title, body, level, embed_fn=None) -> int:
    _require_admin(db, actor_id)
    _require_level(level)
    title = title.strip()
    if not 1 <= len(title) <= MAX_TITLE:
        raise ValueError(f"제목은 1~{MAX_TITLE}자로 입력하세요.")
    pieces = split_paragraphs(body) if len(body) <= MAX_BODY else []
    if not pieces:
        raise ValueError(f"본문은 1~{MAX_BODY}자로 입력하세요.")
    # 임베딩을 모두 만든 뒤에 넣는다. 실패하면 문서가 반쪽으로 남지 않는다.
    vectors = (embed_fn or embed.embed_passages)([f"{title}\n{piece}" for piece in pieces])
    doc_id = f"D{secrets.token_hex(3)}"
    for number, (piece, vector) in enumerate(zip(pieces, vectors, strict=True), 1):
        insert_chunk(db, f"{doc_id}-{number}", doc_id, title, piece, level, vector)
    return len(pieces)
