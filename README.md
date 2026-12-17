# 국내 랜섬웨어 피해 주장 현황 (ransomware.live KOR 한글판)

ransomware.live `/map/KOR` 페이지 데이터를 그대로 수집해 한국어로 보여주고, 기업정보(한글 상호·업종·상장·소재지·식별 신뢰도)를 덧붙인 정적 페이지.

| 경로 | 내용 |
|------|------|
| `site/index.html` | 조회 페이지 (월별 추이, 그룹·섹터 분포, 검색·필터, 기업 상세) |
| `site/data.json` | 페이지 데이터 (빌드 결과) |
| `scripts/rwlive_kr.py` | 수집·비교·보강 반영·빌드 파이프라인 (`update` / `merge` / `build`) |
| `data/victims_raw.json` | 마지막 수집본 |
| `data/enrichment.json` | 번역·기업정보 누적 저장소. **원본 상세 경로 키** 기준이라 원본 순서가 바뀌어도 어긋나지 않음 |
| `data/overrides.json` | 검수 후 수동 수정값, 해외 기업 오분류 의심 목록 |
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
python3 scripts/rwlive_kr.py update                       # 수집·비교·빌드
# docs/enrich_brief.md 대로 data/enrich_out.json 작성
python3 scripts/rwlive_kr.py merge data/enrich_out.json   # 보강 반영·빌드
python3 -m http.server -d site 8765                       # 로컬 확인
```

## 유의사항

- 목록은 랜섬웨어 그룹의 **주장**이며 검증되지 않음. 원 사이트 약관상 영업·권유 목적 사용 금지.
- 기업정보는 공개 정보 기반 보강값. 식별 신뢰도 '낮음·불가' 건은 실제 기업과 다를 수 있음.
