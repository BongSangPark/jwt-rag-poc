CREATE TABLE users (
    -- 로그인 계정
    id INTEGER PRIMARY KEY AUTOINCREMENT,                  -- 유저 고유 번호(자동 증가). JWT의 sub에 담기며 로그인 아이디가 아니다
    username TEXT NOT NULL UNIQUE,                         -- 로그인 아이디
    password_hash TEXT NOT NULL,                           -- 비밀번호의 argon2 해시(원래 비밀번호는 복원 불가)
    level INTEGER NOT NULL CHECK (level IN (1, 2, 3)),     -- 열람 등급: 1 사원, 2 인사담당, 3 임원
    is_admin INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1))  -- 관리자 여부: 1이면 관리자 탭 사용(열람 범위는 level이 결정)
);

CREATE TABLE chunks (
    -- 검색 단위로 나눈 문서 조각
    id TEXT PRIMARY KEY,                                   -- 청크 번호(예: A-1, 관리자가 추가한 문서는 D+6자리-순번)
    doc_id TEXT NOT NULL,                                  -- 문서 번호: 같은 문서에서 나온 청크는 값이 같다
    title TEXT NOT NULL,                                   -- 문서 제목
    body TEXT NOT NULL,                                    -- 청크 본문(암호화하지 않은 원문)
    min_level INTEGER NOT NULL CHECK (min_level IN (1, 2, 3)),  -- 이 청크를 볼 수 있는 최소 등급
    embedding BLOB NOT NULL                                -- 제목+본문의 임베딩(float32 384개, 1536바이트)
);
