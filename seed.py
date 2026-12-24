"""DB를 새로 만들고 문서와 시연 계정을 넣는다. 실행하면 기존 DB는 지워진다."""

import os
from pathlib import Path

from dotenv import load_dotenv

import auth
import store
from embed import embed_passages
from seed_data import CHUNKS

# 계정: (등급, 관리자 여부)
ACCOUNTS = {"staff": (1, False), "hr": (2, False), "exec": (3, False), "admin": (3, True)}


def seed(path, passwords: dict[str, str], embed_fn=embed_passages):
    vectors = embed_fn([f"{title}\n{body}" for _, _, title, body, _ in CHUNKS])
    Path(path).unlink(missing_ok=True)
    with store.connect(path) as db:
        store.init_db(db)
        for (chunk_id, doc_id, title, body, level), vector in zip(CHUNKS, vectors, strict=True):
            store.insert_chunk(db, chunk_id, doc_id, title, body, level, vector)
        for username, (level, is_admin) in ACCOUNTS.items():
            store.create_user(db, username, auth.hash_password(passwords[username]), level, is_admin)


if __name__ == "__main__":
    load_dotenv(Path(__file__).with_name(".env"), encoding="utf-8-sig")
    passwords = {name: os.getenv(f"SEED_PASSWORD_{name.upper()}", "") for name in ACCOUNTS}
    short = [f"SEED_PASSWORD_{name.upper()}" for name, value in passwords.items() if len(value) < 8]
    if short:
        raise SystemExit(f".env에 8자 이상으로 지정하세요: {', '.join(short)}")
    seed(store.db_path(), passwords)
    print(f"청크 {len(CHUNKS)}건, 계정 {len(ACCOUNTS)}개를 만들었습니다: {store.db_path()}")
