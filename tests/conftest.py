import os
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 테스트에는 모델 캐시 위치만 가져온다. API 키는 읽지 않는다.
_cache = dotenv_values(ROOT / ".env").get("FASTEMBED_CACHE_PATH")
if _cache:
    os.environ.setdefault("FASTEMBED_CACHE_PATH", _cache)

USERS = ("staff", "hr", "exec", "admin")
PASSWORD = "pw-12345678"


def fake_passages(texts):
    return [[1.0, i / 100] for i, _ in enumerate(texts)]


@pytest.fixture
def db_path(tmp_path):
    from seed import seed

    path = tmp_path / "t.db"
    seed(path, {name: PASSWORD for name in USERS}, embed_fn=fake_passages)
    return path
