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

```
로그인 → argon2 비밀번호 확인 → JWT 발급 {sub: 유저ID, 1시간, HS256}
질문   → 토큰 검증 → DB에서 현재 등급 조회
       → SELECT ... WHERE min_level <= 내등급 ORDER BY 코사인 유사도 LIMIT 4
       → 걸러진 청크만 Claude에 전달 → 답변 + 사용한 청크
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

## PoC의 한계

- Streamlit은 HttpOnly 쿠키를 만들 수 없어, 페이지의 JavaScript가 JWT를 읽을 수 있습니다. 실서비스라면 별도 서버에서 HttpOnly·Secure 쿠키를 발급해야 합니다.
- 로그아웃은 브라우저 쿠키를 지울 뿐이며, 이미 복사된 토큰은 만료(1시간)까지 유효합니다.
- Streamlit은 서버가 먼저 화면을 바꾸지 않으므로, 강등 전에 이미 표시된 답은 그 화면에서 다음 동작을 할 때 지워집니다.
- 로그인 시도 제한, 회원가입, 문서 수정·삭제가 없습니다.
- 권한 필터는 SQL `WHERE` 조건 하나입니다. `chunks`를 읽는 쿼리를 `store.py` 밖에 만들면 안 됩니다.
- 질문과 검색된 청크 본문이 Claude API로 전송됩니다.
