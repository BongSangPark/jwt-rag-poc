# JWT 권한별 청크 조회 RAG PoC

로그인한 유저의 등급에 따라 **검색되는 문서 청크 자체가 달라지는** 사내 문서 챗봇입니다. 문서는 가상 회사 '한빛테크'의 실습용 자료이며 모두 지어낸 것입니다.

- 화면: Streamlit
- 저장소: SQLite
- 임베딩: `intfloat/multilingual-e5-small` (내 PC에서 실행)
- 답변: Claude API (`claude-opus-5-6`)

## 등급

| 등급 | 시연 계정 | 볼 수 있는 자료 | 청크 수(시드) |
| --- | --- | --- | --- |
| 1 사원 | `staff` | 인사규정, 사업계획 전사 목표 | 5 |
| 2 인사담당 | `hr` | 위 + 연봉·보상, 채용 계획 | 10 |
| 3 임원 | `exec` | 위 + 경영·재무 기밀, 매출 목표 | 15 |
| 3 + 관리자 | `admin` | 전부 + 등급 변경, 문서 추가 | 15 |

## 동작 방식

```mermaid
sequenceDiagram
    actor U as 사용자
    participant A as Streamlit 앱
    participant D as SQLite
    participant E as 로컬 임베딩
    participant C as Claude API

    U->>A: 아이디, 비밀번호
    A->>D: username으로 비밀번호 해시 조회
    A->>A: argon2 비밀번호 확인
    A-->>U: JWT 발급 (sub = 유저 ID, 1시간, HS256)

    U->>A: 질문 + JWT
    A->>A: 서명·만료 검증
    A->>D: 유저 ID로 현재 level 조회
    A->>E: 질문 임베딩
    E-->>A: 숫자 384개
    A->>D: min_level ≤ level 인 청크 중 코사인 유사도 상위 4개
    D-->>A: 허용된 청크만
    A->>C: 질문 + 허용된 청크
    C-->>A: found, answer, source_ids
    alt 근거 있음
        A-->>U: 답변 + 사용한 청크
    else 근거 없음 또는 권한 밖
        A-->>U: 관련 자료를 찾지 못했습니다
    end
```

- **토큰에 등급을 넣지 않습니다.** 발급한 JWT는 회수할 수 없어, 토큰에 담으면 강등해도 만료 전까지 옛 권한이 남습니다. 등급과 관리자 여부는 매번 DB에서 읽습니다.
- **LLM에게 걸러 달라고 하지 않습니다.** 권한 없는 청크는 SQL 단계에서 빠지므로 Claude에 전달되지 않습니다.
- **존재를 숨깁니다.** 권한 없는 자료를 물으면 자료가 없는 질문과 똑같이 "관련 자료를 찾지 못했습니다"로 답합니다. 청크 ID로 직접 열어도 "찾을 수 없습니다"입니다.
- 화면을 다시 그릴 때 등급이 낮아졌으면 이전에 받은 답과 청크도 지웁니다.

## 실행

Python 3.11 이상이 필요합니다. PowerShell 기준입니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # JWT_SECRET, ANTHROPIC_API_KEY, SEED_PASSWORD_* 입력
.\.venv\Scripts\python.exe -X utf8 seed.py
.\.venv\Scripts\python.exe -X utf8 -m streamlit run app.py --server.address=127.0.0.1 --server.port=8510
```

`JWT_SECRET`은 `python -c "import secrets; print(secrets.token_urlsafe(48))"`로 만듭니다. 임베딩 모델(약 470MB)은 처음 한 번 내려받습니다.

`seed.py`는 **DB를 지우고 새로 만듭니다.** 관리자 화면에서 추가한 문서와 바꾼 등급도 사라집니다.

테스트: `.\.venv\Scripts\python.exe -X utf8 -m pytest -q` (Claude API를 호출하지 않습니다)

## 파일

| 파일 | 역할 |
| --- | --- |
| `app.py` | 로그인, 챗봇, 관리자 화면 |
| `auth.py` | 비밀번호 확인, JWT 발급·검증 |
| `store.py`, `schema.sql` | SQLite, 권한 필터, 관리자 작업 |
| `embed.py` | 로컬 임베딩 |
| `rag.py` | 검색 결과를 Claude에 전달하고 답을 검사 |
| `seed.py`, `seed_data.py` | 문서와 시연 계정 생성 |

## 구현 계획

7단계를 모두 마쳤습니다.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 400}}}%%
flowchart TD
    S["설계 승인<br/>Streamlit · SQLite · 로컬 임베딩 · Claude"] --> T1
    T1["1. 환경 구성<br/>로컬 임베딩, 쿠키 확인"] --> T2
    T2["2. 저장소와 인증<br/>등급별 청크 필터, JWT"] --> T3
    T3["3. 검색과 답변<br/>Claude 호출, 고정 문구"] --> T4
    T4["4. 관리자 기능<br/>등급 변경, 문서 추가"] --> T5
    T5["5. 로그인·챗봇 화면"] --> T6
    T6["6. 관리자 탭<br/>ego-lite 7개 시나리오 확인"] --> R
    R{"전체 코드 검토<br/>심각한 문제?"} -->|없음| T7
    T7["7. GitHub 공개<br/>시연 영상 녹화"] --> A["추가: 컬럼 한글 설명"]
    classDef done fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    class S,T1,T2,T3,T4,T5,T6,T7,A done
```

## PoC의 한계

- Streamlit은 HttpOnly 쿠키를 만들 수 없어, 페이지의 JavaScript가 JWT를 읽을 수 있습니다. 실서비스라면 별도 서버에서 HttpOnly·Secure 쿠키를 발급해야 합니다.
- 로그아웃은 브라우저 쿠키를 지울 뿐이며, 이미 복사된 토큰은 만료(1시간)까지 유효합니다.
- Streamlit은 서버가 먼저 화면을 바꾸지 않으므로, 강등 전에 이미 표시된 답은 그 화면에서 다음 동작을 할 때 지워집니다.
- 로그인 시도 제한, 회원가입, 문서 수정·삭제가 없습니다.
- 권한 필터는 SQL `WHERE` 조건 하나입니다. `chunks`를 읽는 쿼리를 `store.py` 밖에 만들면 안 됩니다.
- 질문과 검색된 청크 본문이 Claude API로 전송됩니다.
