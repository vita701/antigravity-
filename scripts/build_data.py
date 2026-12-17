"""파싱 결과(victims.json) + 기업정보 보강(enrich/*.json)을 합쳐 site/data.json 생성.

사용: python3 -I build_data.py <victims.json> <enrich_dir> <map_kor.html> <out.json> [overrides.json]
"""
import collections
import glob
import json
import os
import re
import sys

victims_path, enrich_dir, page_path, out_path = sys.argv[1:5]
overrides_path = sys.argv[5] if len(sys.argv) > 5 else None
ov = json.load(open(overrides_path, encoding="utf-8")) if overrides_path else {}
foreign = set(ov.get("foreign_suspect", []))
src = json.load(open(victims_path, encoding="utf-8"))
page = open(page_path, encoding="utf-8", errors="replace").read()
upd = re.search(r"Updated:\s*([0-9-]+ [0-9:]+ UTC)", page)

enrich = {}
for f in sorted(glob.glob(os.path.join(enrich_dir, "*.json"))):
    for r in json.load(open(f, encoding="utf-8")):
        enrich[int(r["id"])] = r

KEEP = ["desc_ko", "name_ko", "name_en", "industry_ko", "business_ko", "hq_ko", "founded", "listing",
        "corp_group", "size_ko", "revenue_ko", "employees_ko", "homepage", "company_key",
        "auto_value_chain", "match_confidence", "match_note_ko", "country_check", "sources"]

rows = []
for v in src["victims"]:
    e = enrich.get(v["id"], {})
    co = {k: e.get(k) for k in KEEP}
    co.update(ov.get("co", {}).get(str(v["id"]), {}))
    co["foreign_suspect"] = v["id"] in foreign
    if isinstance(co.get("founded"), int):
        co["founded"] = str(co["founded"])
    co["sources"] = [s for s in (co.get("sources") or []) if isinstance(s, str) and s.startswith(("https://", "http://"))][:3]
    co["match_confidence"] = co.get("match_confidence") or "none"
    co["auto_value_chain"] = bool(co.get("auto_value_chain"))
    ck = (co.get("company_key") or "").strip().lower()
    ck = re.sub(r"^https?://", "", ck)
    ck = re.sub(r"^www\.", "", ck).split("/")[0] or None
    co["company_key"] = ck
    rows.append({
        "id": v["id"], "name": v["name"], "rl_path": v["rl_path"], "group": v["group"],
        "group_slug": v["group_slug"], "discovered": v["discovered"], "published": v.get("published", ""),
        "attack_est": v["attack_est"], "sector": v["sector"], "website": v["website"],
        "desc_short": v["desc_short"], "desc_full": v["desc_full"], "data_size": v.get("data_size"),
        "icons": {k: x["on"] for k, x in v["icons"].items()}, "infostealer": v.get("infostealer"),
        "co": co,
    })

# 동일 기업(대표 도메인) 묶음
by_key = collections.defaultdict(list)
for r in rows:
    if r["co"]["company_key"]:
        by_key[r["co"]["company_key"]].append(r["id"])
for r in rows:
    k = r["co"]["company_key"]
    r["same_company"] = [i for i in by_key.get(k, []) if i != r["id"]] if k else []

out = {
    "meta": {
        "title": src["title"],
        "source_url": "https://www.ransomware.live/map/KOR",
        "api_url": "https://api.ransomware.live/v2/countryvictims/KR",
        "updated": upd.group(1) if upd else "",
        "csirt": src["csirt"],
        "csirt_url": "https://www.ransomware.live/csirt/KR",
        "stats_url": "https://www.ransomware.live/countrystats/KR",
        "top_groups": src["top_groups"],
        "enriched": len(enrich),
    },
    "victims": rows,
}
json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(len(rows), "rows;", len(enrich), "enriched;", os.path.getsize(out_path), "bytes")
