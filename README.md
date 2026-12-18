# 국내 랜섬웨어 피해 주장 현황 (ransomware.live KOR 한글판)

ransomware.live `/map/KOR` 페이지 데이터를 그대로 수집해 한국어로 보여주고, 기업정보(한글 상호·업종·상장·소재지·식별 신뢰도)를 덧붙인 정적 페이지.

## 출처 3종

| 구분 | 원본 | 포함 기준 |
|------|------|----------|
| 유출 주장(KOR) `leak` | `/map/KOR` 페이지 + `/v2/countryvictims/KR` | 원본 그대로 |
| 유출 주장(국가 재분류) `reclass` | `/v2/victims/{연도}` 전체 목록 중 국가가 공란·타국인 건 | `.kr` 도메인·한글 표기는 자동 포함, 'Korea/Seoul' 등 언급만 있는 건은 `data/reclass_review.json` 검토 결과로 포함 |
| 언론 보도 `press` | `/v2/countrycyberattacks/KR` + 데일리시큐 '랜섬웨어' 제목 기사(2024년~) | 같은 기관·7일 이내 기사는 한 건. 국내 기사는 검토(`kreview`) 후 반영, 기존 건을 다룬 기사는 그 건의 관련 보도로 붙임 |

**사건 연결:** 언론 보도와 유출 주장이 같은 기업(회사 키·도메인·한글 상호)이고 60일 이내면 같은 사건으로 묶고, 페이지에서 '같은 사건 보도 중복 제외'로 사건 단위 집계 가능.

**국내 언론 선택 근거:** 데일리시큐는 기사 검색 목록으로 과거분 수집 가능. 보안뉴스는 목록 페이지 이동·검색이 외부 요청에 동작하지 않고 RSS가 1~2일치만 제공해 주간 수집에 부적합. Google 뉴스 RSS는 개인 피드 리더 외 사용 금지 조건이라 제외.

페이지의 헤드라인·그룹·섹터·연도 분포는 유출 주장(KOR+재분류) 기준, 언론 보도는 출처별·식별 신뢰도 분포와 목록에 포함.

| 경로 | 내용 |
|------|------|
| `site/index.html` | 조회 페이지 (월별 추이, 그룹·섹터 분포, 검색·필터, 기업 상세) |
| `site/data.json` | 페이지 데이터 (빌드 결과) |
| `scripts/rwlive_kr.py` | 수집·비교·재분류·국내 기사 검토·보강 반영·빌드 파이프라인 (`update` / `review` / `kreview` / `merge` / `build`) |
| `data/victims_raw.json` | 마지막 수집본 |
| `data/enrichment.json` | 번역·기업정보 누적 저장소. **원본 상세 경로 키** 기준이라 원본 순서가 바뀌어도 어긋나지 않음 |
| `data/overrides.json` | 검수 후 수동 수정값, 해외 기업 오분류 의심 목록 |
| `data/reclass_review.json` | 국가 재분류 후보(약한 신호) 포함·제외 판단 기록 |
| `data/reclass_candidates.json` | 검토 대기 재분류 후보 (빌드 시 생성) |
| `data/knews_review.json` | 국내 기사 검토 결정 (포함·제외, 연결 대상 키) |
| `data/knews_candidates.json` | 검토 대기 국내 기사 후보, 기존 건 매칭 제안 포함 (빌드 시 생성) |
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
# data/knews_candidates.json 검토 → data/knews_review_out.json 작성
python3 scripts/rwlive_kr.py kreview data/knews_review_out.json  # 국내 기사 판단 반영
# docs/enrich_brief.md 대로 data/enrich_out.json 작성
python3 scripts/rwlive_kr.py merge data/enrich_out.json   # 보강 반영·빌드
python3 -m http.server -d site 8765                       # 로컬 확인
```

## 유의사항

- 목록은 랜섬웨어 그룹의 **주장**이며 검증되지 않음. 원 사이트 약관상 영업·권유 목적 사용 금지.
- 기업정보는 공개 정보 기반 보강값. 식별 신뢰도 '낮음·불가' 건은 실제 기업과 다를 수 있음.
