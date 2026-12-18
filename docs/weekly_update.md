# 주간 갱신 절차 (예약 작업이 매주 월요일 실행)

출처 3종: KOR 유출 주장(leak), 국가 재분류(reclass, 연도별 전체 데이터에서 한국 기업 검출), 언론 보도(press: ransomware.live 보도 목록 + 데일리시큐 '랜섬웨어' 제목 기사).
언론 보도와 유출 주장은 같은 기업·60일 이내면 같은 사건으로 자동 연결된다(overrides.json `incident_links`/`incident_unlinks`로 수동 조정).
`.kr` 도메인·한글 표기 건은 자동 포함, 'Korea/Seoul' 등 언급만 있는 건은 검토 후 포함.

| 단계 | 명령·작업 | 실패 시 |
|------|----------|--------|
| 1. 원본 수집·비교 | `python3 scripts/rwlive_kr.py update` | 접속 차단·파싱 실패(10건 미만)면 이후 단계 중단, 원인 보고 |
| 1-2. 재분류 후보 검토 | `data/reclass_candidates.json`이 비어 있지 않으면 건별로 한국 기업인지 판단해 `data/review_out.json`({key: {"include": true/false, "note": "근거"}}) 작성 → `python3 scripts/rwlive_kr.py review data/review_out.json` → `rm data/review_out.json` | 판단이 안 되면 include false + note에 사유. 국내 언급만 있는 해외 기업은 제외. KOR 목록에 이미 있는 같은 게시는 제외 |
| 1-3. 국내 기사 후보 검토 | `data/knews_candidates.json`이 비어 있지 않으면 건별로 판단해 `data/knews_review_out.json` 작성 → `python3 scripts/rwlive_kr.py kreview data/knews_review_out.json` → 파일 삭제. 형식: `{기사ID: {"include": bool, "same_as": 키 또는 [키,…], "victim": "기관명", "group": "그룹", "note": "근거"}}`. 이미 있는 건(후보의 `suggest` 참고)을 다룬 기사는 `same_as`, 새 사건이면 `victim`(한글 기관명)·`group`. 해외 사건, 동향·기술·제품 기사, 실명 없는 복수·익명 기관 기사는 include false | 실명이 본문 요약에만 있으면 요약 기준으로 판단. ransomware.live에 국가 공란으로 있는 유출 주장이면 `data/reclass_review.json`에 그 키(`/id/` 뒤 값)를 include true로 넣고 `update` 재실행(과거 연도는 `update --full`) 후 same_as로 연결 |
| 2. 보강 | `data/pending_enrich.json`이 비어 있지 않으면 `docs/enrich_brief.md`대로 `data/enrich_out.json` 작성 | 건별로 확인 안 되면 null + match_confidence "none" |
| 3. 반영 | `python3 scripts/rwlive_kr.py merge data/enrich_out.json` 후 `rm data/enrich_out.json` | 보강 대기 건은 페이지에 '보강 대기'로 표시됨 |
| 4. 페이지 재반영 | 아티팩트 `a5e8757a-9cd2-4162-9d8b-d19b1eb68b81`에 `site/index.html`, `site/data.json` 재게시 (같은 링크 유지) | 충돌이면 버전 다시 읽고 재시도 |
| 5. 저장 | `data/`, `site/` 커밋 후 브랜치 `claude/sleepy-ramanujan-jxruz4`에 푸시 | 네트워크 오류는 최대 4회 재시도 |
| 6. 결과 보고 | 신규·삭제·설명 변경 건수와 목록, 식별 신뢰도 낮음·불가 신규 건, 자동차 밸류체인 신규 건, 페이지 링크 | — |

변경이 없으면(신규·삭제·변경 0건, 보강 대기 0건) 4~5단계는 건너뛰지 않고 그대로 실행한다. 수집 시각이 페이지에 표시되므로 갱신 확인 기록이 남는다.
