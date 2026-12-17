# 국내 랜섬웨어 피해 주장 현황 (ransomware.live KOR 한글판)

ransomware.live `/map/KOR` 페이지 데이터를 그대로 수집해 한국어로 보여주고, 기업정보(한글 상호·업종·상장·소재지·식별 신뢰도)를 덧붙인 정적 페이지.

| 경로 | 내용 |
|------|------|
| `site/index.html` | 조회 페이지 (월별 추이, 그룹·섹터 분포, 검색·필터, 기업 상세) |
| `site/data.json` | 페이지 데이터 (원본 174건 + 번역·기업정보) |
| `scripts/parse_page.py` | `/map/KOR` HTML 파싱 + API 전체 설명 병합 |
| `scripts/build_data.py` | 파싱 결과 + 기업정보 보강 + 수동 수정 → `site/data.json` |
| `data/overrides.json` | 검수 후 수동 수정값, 해외 기업 오분류 의심 목록 |

## 갱신 절차

```bash
curl -sS -o map_kor.html https://www.ransomware.live/map/KOR
curl -sS -o api_kr.json https://api.ransomware.live/v2/countryvictims/KR
python3 -I scripts/parse_page.py map_kor.html api_kr.json victims.json
# enrich/*.json: 신규 건만 번역·기업정보 보강 (id, desc_ko, name_ko, industry_ko, listing, ... )
python3 -I scripts/build_data.py victims.json enrich map_kor.html site/data.json data/overrides.json
python3 -m http.server -d site 8765   # 로컬 확인
```

## 유의사항

- 목록은 랜섬웨어 그룹의 **주장**이며 검증되지 않음. 원 사이트 약관상 영업·권유 목적 사용 금지.
- 기업정보는 공개 정보 기반 보강값. 식별 신뢰도 '낮음·불가' 건은 실제 기업과 다를 수 있음.
