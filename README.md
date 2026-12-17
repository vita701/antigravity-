# 국내 랜섬웨어 피해 주장 현황 (ransomware.live KOR 한글판)

ransomware.live `/map/KOR` 페이지 데이터를 그대로 수집해 한국어로 보여주고, 기업정보(한글 상호·업종·상장·소재지·식별 신뢰도)를 덧붙인 정적 페이지.

## 출처 3종

| 구분 | 원본 | 포함 기준 |
|------|------|----------|
| 유출 주장(KOR) `leak` | `/map/KOR` 페이지 + `/v2/countryvictims/KR` | 원본 그대로 |
| 유출 주장(국가 재분류) `reclass` | `/v2/victims/{연도}` 전체 목록 중 국가가 공란·타국인 건 | `.kr` 도메인·한글 표기는 자동 포함, 'Korea/Seoul' 등 언급만 있는 건은 `data/reclass_review.json` 검토 결과로 포함 |
| 언론 보도 `press` | `/v2/countrycyberattacks/KR` | 같은 기관·7일 이내 기사는 한 사건으로 묶음 |

페이지의 헤드라인·그룹·섹터·연도 분포는 유출 주장(KOR+재분류) 기준, 언론 보도는 출처별·식별 신뢰도 분포와 목록에 포함.

| 경로 | 내용 |
|------|------|
| `site/index.html` | 조회 페이지 (월별 추이, 그룹·섹터 분포, 검색·필터, 기업 상세) |
| `site/data.json` | 페이지 데이터 (빌드 결과) |
| `scripts/rwlive_kr.py` | 수집·비교·재분류 검토·보강 반영·빌드 파이프라인 (`update` / `review` / `merge` / `build`) |
| `data/victims_raw.json` | 마지막 수집본 |
| `data/enrichment.json` | 번역·기업정보 누적 저장소. **원본 상세 경로 키** 기준이라 원본 순서가 바뀌어도 어긋나지 않음 |
| `data/overrides.json` | 검수 후 수동 수정값, 해외 기업 오분류 의심 목록 |
| `data/reclass_review.json` | 국가 재분류 후보(약한 신호) 포함·제외 판단 기록 |
| `data/reclass_candidates.json` | 검토 대기 재분류 후보 (빌드 시 생성) |
| `data/pending_enrich.json` | 보강 대기 건 (신규, 설명 변경) |
| `data/last_update.json` | 마지막 갱신 요약 (신규·삭제·변경) |
| `docs/weekly_update.md` | 주간 갱신 절차 |
| `docs/enrich_brief.md` | 보강 작업 지침 |

## 갱신 처리 방식

| 원본 변경 | 처리 |
|----------|------|
| 신규 건 | `pending_enrich.json`에 등록 → 보강 후 `merge`. 보강 전에는 페이지에 '보강 대기'로 표시 |
| 기존 건 설명 변경 | 보강 대기로 재등록, 페이지에 '번역 재확인' 표시 |
| 원본에서 삭제 | 페이지에서 제거, 삭제 목록은 페이지 하단에 직전 갱신분만 표시 |
| 그 외 (아이콘 상태, 상위 그룹 차트) | 매번 원본 값으로 교체 |

```bash
python3 scripts/rwlive_kr.py update                       # 수집·비교·빌드 (첫 실행·--full은 전 연도 수집)
# data/reclass_candidates.json 검토 → data/review_out.json 작성
python3 scripts/rwlive_kr.py review data/review_out.json  # 재분류 판단 반영
# docs/enrich_brief.md 대로 data/enrich_out.json 작성
python3 scripts/rwlive_kr.py merge data/enrich_out.json   # 보강 반영·빌드
python3 -m http.server -d site 8765                       # 로컬 확인
```

## 유의사항

- 목록은 랜섬웨어 그룹의 **주장**이며 검증되지 않음. 원 사이트 약관상 영업·권유 목적 사용 금지.
- 기업정보는 공개 정보 기반 보강값. 식별 신뢰도 '낮음·불가' 건은 실제 기업과 다를 수 있음.
