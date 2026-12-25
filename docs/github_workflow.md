# GitHub 작업 규칙

## 흐름

1. 이슈를 만든다. 완료를 직접 확인할 수 있는 결과 하나가 이슈 하나다.
2. `develop`에서 이슈 번호가 든 작업 브랜치를 만든다.
3. 커밋하고 `develop`으로 PR을 연다. PR이 머지되면 이슈가 닫힌다.
4. 릴리스할 때 `develop`에서 `main`으로 PR을 연다.

`develop`이 기본 브랜치다. `main`에는 릴리스만 들어간다.

## 이름 규칙

| 항목 | 형식 | 예시 |
|---|---|---|
| 이슈·PR 제목 | `[영역/유형] 제목` (둘을 같게) | `[AI/Feat] 기준일 조회 추가` |
| 브랜치 | `유형/이슈번호-영어-설명` | `feat/12-asof-query` |
| 커밋 | `유형(#이슈번호) : 내용` | `feat(#12) : 기준일 조회 함수 추가` |
| 릴리스 PR | `[Release] v버전` | `[Release] v0.1.0` |

- 영역: `AI`, `Data`, `Front`, `Back`, `Infra`
- 유형: `feat`, `fix`, `docs`, `chore`, `test`, `refactor`
- PR 본문에 `Closes #이슈번호`를 적는다.

## 자동 검사

| 검사 | 내용 |
|---|---|
| `CI` | Ruff 검사, 형식 확인, pytest |
| `PR rules` | 브랜치명, 제목, 연결 이슈, `main`으로 가는 출발 브랜치 |

PR을 열기 전에 로컬에서 같은 검사를 실행한다.

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

## 올리지 않는 것

원본·가공 데이터, 학습 모델, 예측 결과, 로컬 판단 DB, `.env`는 커밋하지 않는다.
실험 결과는 `AI/reports/`의 요약표만 커밋한다.
