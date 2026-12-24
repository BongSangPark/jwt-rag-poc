# JWT 로그인 + 권한 등급별 청크 조회 RAG PoC (Streamlit, 로컬 실행)

## Context

2026-12-24 강의 과제(AI 심화 노트: "세션 → JWT, 유저 권한별 조회 문서 분류, public repo 푸시"). 목표는 **같은 질문이라도 로그인한 사람의 등급에 따라 검색되는 청크가 달라지는 것**을 눈으로 확인할 수 있는 사내 AI 챗봇 PoC다. 관리자는 화면에서 등급을 바꾸고 문서를 추가해 그 차이를 바로 시험한다.

## 설계

### 목표 / 비목표 / 실패 조건
- 목표: JWT 로그인, 청크별 등급, 등급에 따른 검색·답변 차이, 관리자 화면, 내 PC에서 실행.
- 비목표: Vercel 배포, 회원가입·유저 생성, 비밀번호 재설정, 리프레시 토큰, 토큰 블랙리스트, 로그인 시도 제한, 문서 수정·삭제, 파일 업로드, 채팅 기록.
- 실패 조건: 권한 없는 청크 본문이 LLM·화면 어디에든 나타남 / 권한 없는 자료의 존재가 드러남 / 일반 유저가 관리자 기능을 실행함 / 공개 저장소에 키·비밀번호·DB 파일이 올라감.

### 접근 방식 (검토 후 사용자 선택)
| 방식 | 장단점 | 결정 |
| --- | --- | --- |
| SQL `WHERE`로 검색 전에 거르기 | 가장 단순. 조건을 빠뜨린 쿼리가 생기면 샌다 | **채택** |
| SQL `WHERE` + DB 행 보안(RLS) | 이중 차단. SQLite에는 없는 기능 | 미채택 |
| 검색 후 결과에서 제거 | 금지 청크가 상위를 차지하고 본문이 앱까지 올라옴 | 제외 |

청크 조회 SQL은 `store.py`의 청크 함수에만 둔다.

### 사용자가 정한 것
- **Python Streamlit 앱 하나, SQLite, 로컬 임베딩, Claude API, 내 PC 실행.**
- **관리자 기능:** 유저 등급 변경, 문서를 등급과 함께 추가.
- 가상 회사 "한빛테크" 문서 재활용, 청크별 등급 저장.
- 권한 없는 자료는 **존재를 숨긴다**: 자료가 없는 질문과 똑같이 "관련 자료를 찾지 못했습니다".
- 필터는 SQL 조건만.

### 제가 정한 것 (승인 시 확인)
- 등급: `1` 사원, `2` 인사담당, `3` 임원. 조건은 `min_level <= 내 등급`.
- 관리자는 등급과 별개인 `is_admin` 표시. 시드 계정은 `staff`(1), `hr`(2), `exec`(3), `admin`(3, 관리자). 비밀번호는 `.env`의 `SEED_PASSWORD_*`.
- 로컬 실행이므로 평소 규칙의 Vercel 배포는 뺀다. GitHub 공개 저장소 push와 ego-lite 시연·녹화는 한다.
- 답변 모델 `claude-opus-5-6`(`ANTHROPIC_MODEL`로 변경 가능).

## 동작

### 로그인과 JWT
- argon2로 비밀번호 확인 → PyJWT로 `{sub: userId}`, 1시간, HS256 발급.
- 토큰은 `st.session_state`와 브라우저 쿠키(`SameSite=Lax`)에 저장한다. 쓰기는 `st.html(..., unsafe_allow_javascript=True)`, 읽기는 `st.context.cookies`라서 새로고침해도 로그인이 유지된다.
- **Streamlit의 한계:** HttpOnly 쿠키를 만들 수 없어 페이지의 JavaScript가 토큰을 읽을 수 있다. 로컬 PoC라 감수하고 README에 적는다.
- `st.context.cookies`는 접속 시점 값이라, 로그아웃 뒤에는 세션 표시로 옛 쿠키를 무시한다. 쿠키 쓰기 직후의 `st.rerun()`은 스크립트 실행 전에 화면을 지울 수 있으니 순서에 주의한다.
- **화면을 다시 그릴 때마다** 서명·만료를 검증하고, 등급과 관리자 여부를 DB에서 읽는다. 토큰에는 넣지 않는다(발급한 토큰은 회수할 수 없어, 넣으면 강등해도 옛 권한이 남는다).
- 토큰 위조·만료·삭제된 유저 → 로그인 화면. 로그인 실패 문구는 "없는 ID"와 "틀린 비밀번호"가 같다.

### 검색과 답변
```sql
SELECT id, title, body, min_level, cosine(embedding, ?) AS score
FROM chunks WHERE min_level <= ?
ORDER BY score DESC LIMIT 4
```
- `cosine`은 `sqlite3`의 `create_function`으로 등록한다(청크 수가 적어 벡터 확장 없음).
- 임베딩: fastembed `intfloat/multilingual-e5-small`(384차원), 문서는 `passage: `, 질문은 `query: ` 접두어.
- Claude 구조화 출력 `{found, answer, source_ids}`. 주어진 청크만 근거로 답한다. 질문과 허용된 청크 본문만 API로 전송한다.
- `found=false`이거나 `source_ids`가 비었거나 검색 결과 밖의 ID면 고정 문구 "관련 자료를 찾지 못했습니다". 유사도 임계값은 두지 않는다. 질문은 300자 이내.

### 화면
- **로그인:** ID, 비밀번호.
- **챗봇:** 이름·등급·로그아웃 / 질문과 답변 / 이번에 검색된 청크(ID, 제목, 등급, 유사도, 인용 여부) / 내가 볼 수 있는 청크 목록 / 청크 ID로 열기(없는 ID와 권한 없는 ID 모두 "찾을 수 없습니다"). 전체 청크 수나 숨김 개수는 표시하지 않는다.
- **관리자** (관리자에게만 탭이 보임)
  - 유저 등급 변경: 유저 목록에서 등급 선택 후 저장. 대상의 다음 동작부터 반영된다.
  - 문서 추가: 제목, 본문, 등급 → 빈 줄 기준 문단을 청크로 나누고(긴 문단은 약 500자에서 분할) 임베딩해 저장. 한 문서의 청크는 모두 같은 등급. 본문 5,000자 이내.
- 관리자 함수는 화면에서 숨기는 것과 별개로, **함수 안에서** 호출자의 `is_admin`을 DB에서 확인한다.

### 데이터
- `users(id, username unique, password_hash, level 1..3, is_admin)`
- `chunks(id text primary key, doc_id, title, body, min_level 1..3, embedding blob)`
- DB 파일 `data/app.db` (git 제외).
- 시드: `2026-12-22/permission-rag-poc/lib/docs.ts`의 `DOCS` 12건을 Python으로 옮김(주제 A/B/C → 등급 1/2/3) + 문단마다 등급이 다른 "2027년 사업계획" 1건(청크 3개: 1/2/3). 총 15청크.

## 만들 위치와 파일

`C:\AI심화-15\2026-12-24\jwt-rag-poc`, 공개 저장소 `BongSangPark/jwt-rag-poc`. Python 3.11.9 + `.venv`.

| 파일 | 역할 |
| --- | --- |
| `app.py` | Streamlit 화면(로그인, 챗봇, 관리자) |
| `auth.py` | 비밀번호, JWT 발급·검증, 현재 유저 조회 |
| `store.py`, `schema.sql` | SQLite, 청크 조회, 관리자 작업 |
| `embed.py` | 로컬 임베딩 |
| `rag.py` | Claude 호출, 고정 문구 처리 |
| `seed.py`, `seed_data.py` | 테이블, 문서, 계정 생성 |
| `tests/` | pytest |
| `README.md`, `.env.example`, `requirements.txt`, `.gitignore` | 실행법, 구조 |

재사용 (`C:\AI심화-15\2026-12-23(복습)\nutrition-rag-poc`)
- `retrieval_models.py`의 `embedding_model()`, `embed()`: fastembed에 e5-small을 등록하는 코드.
- `accounts.py`의 `PASSWORDS`, `dummy_hash()`, `authenticate()`의 검증 흐름.
- `rag.py`의 `claude_json()`: `messages.parse` + Pydantic.

환경변수(`.env`, git 제외): `JWT_SECRET`(32바이트 이상 난수), `ANTHROPIC_API_KEY`(`C:\AI심화-15\.env`에서 옮김), `SEED_PASSWORD_STAFF|HR|EXEC|ADMIN`.

## 진행 순서

1. 폴더 생성 → `git init` → `orca repo add --path` → `.venv`.
2. 먼저 확인할 것: 임베딩 모델 로드, JS로 쓴 쿠키가 새로고침 후 `st.context.cookies`에 보이는지.
3. 테스트 먼저 작성하며 구현: store → auth → embed → rag → 챗봇 화면 → 관리자. Claude 호출 코드는 `claude-api` 스킬 확인 후 작성.
4. 시드 실행, `streamlit run app.py --server.address=127.0.0.1`.
5. GitHub 공개 저장소 push(비밀값·DB 파일 포함 여부 점검).
6. ego-lite 시연, 영상 녹화(영상은 프로젝트 폴더에 저장).

## 검증

자동 테스트 (Claude 호출은 대체)
- JWT: 정상 / 서명 변조 / 만료 / 다른 알고리즘 / 삭제된 유저 → 거부.
- 청크: 등급 1·2·3의 검색·목록에 상위 등급 0건, 목록 건수 5·10·15.
- `get_chunk`: 권한 없는 ID와 없는 ID의 결과 동일.
- 답변: `found=false`, 범위 밖 `source_ids` → 고정 문구.
- 관리자: 일반 유저의 등급 변경·문서 추가 거부. 등급 2로 추가한 문서는 `staff`에게 안 보이고 `hr`에게 보임.

ego-lite 시연
1. `staff` → "인수합병 검토 중인 회사가 어디야?" → 자료 없음.
2. `exec` → 같은 질문 → "노바랩스" + 출처.
3. `hr` → 연봉 질문은 답, 인수합병은 자료 없음.
4. `staff`에서 청크 `C-2` 열기 → 찾을 수 없음.
5. `staff` 화면(`127.0.0.1:8501`)을 둔 채 `admin`(`localhost:8501`, 쿠키 분리)에서 `staff` 등급을 3으로 변경 → `staff`가 재로그인 없이 같은 질문에 답을 받음 → 원복.
6. `admin`이 등급 2 문서를 추가 → `hr`은 답을 받고 `staff`는 자료 없음.
7. 새로고침 후 로그인 유지, 로그아웃 후 새로고침하면 로그인 화면.
