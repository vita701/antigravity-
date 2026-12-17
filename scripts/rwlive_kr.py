"""ransomware.live 대한민국(KOR) 피해 주장 수집·보강·빌드 파이프라인.

기업정보·번역은 순번이 아니라 원본 상세 경로(/id/<키>)로 연결한다.
원본 목록에 새 건이 추가돼 순서가 바뀌어도 보강값이 다른 기업에 붙지 않는다.

명령
  update [--offline MAP_HTML API_JSON]
      원본 수집 → 파싱 → 변경 비교 → site/data.json 빌드.
      보강이 필요한 건(신규, 설명 변경)은 data/pending_enrich.json에 기록.
  merge ENRICH_JSON
      보강 결과(키별 레코드 배열)를 data/enrichment.json에 반영하고 다시 빌드.
  build
      data/victims_raw.json + enrichment + overrides로 site/data.json만 다시 빌드.

파일
  data/victims_raw.json   마지막 수집본(파싱 결과)
  data/enrichment.json    키별 번역·기업정보 (누적, 수동 검수 대상)
  data/overrides.json     키별 수동 수정값, 해외 기업 오분류 의심 키 목록
  data/pending_enrich.json 보강 대기 건 (보강 작업 입력)
  data/last_update.json   마지막 갱신 요약 (신규·삭제·변경 건)
  site/data.json          페이지 데이터
"""
import collections
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SITE = os.path.join(ROOT, "site")
MAP_URL = "https://www.ransomware.live/map/KOR"
API_URL = "https://api.ransomware.live/v2/countryvictims/KR"
UA = "Mozilla/5.0 (compatible; kr-ransomware-viewer/1.0)"

CO_FIELDS = ["desc_ko", "name_ko", "name_en", "industry_ko", "business_ko", "hq_ko", "founded", "listing",
             "corp_group", "size_ko", "revenue_ko", "employees_ko", "homepage", "company_key",
             "auto_value_chain", "match_confidence", "match_note_ko", "country_check", "sources"]


# ---------------------------------------------------------------- 공통
def p(*parts):
    return os.path.join(ROOT, *parts)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, obj, compact=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.write("\n")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read().decode("utf-8", errors="replace")


def clean(s):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or ""))).strip()


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def src_hash(v):
    return hashlib.sha1((v.get("desc_full") or v.get("desc_short") or "").encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- 파싱
def parse_page(t):
    head = re.search(r"<h2[^>]*>(.*?)</h2>", t, re.S)
    csirt = re.search(r'href="/csirt/KR"[^>]*>(.*?)</a>', t, re.S)
    labels = re.search(r"const groupLabels = (\[.*?\]);", t)
    counts = re.search(r"const groupCounts = (\[.*?\]);", t)
    upd = re.search(r"Updated:\s*([0-9-]+ [0-9:]+ UTC)", t)
    top = []
    if labels and counts:
        top = [{"group": g, "count": c} for g, c in zip(json.loads(labels.group(1)), json.loads(counts.group(1)))]

    body = t[t.find('id="victim-list"'):]
    cards = re.split(r'<div class="col-12 col-sm-6 col-md-6 col-xxl-4 mb-4\s+victim-item">', body)[1:]
    rows = []
    for c in cards:
        m = re.search(r'<a href="(/id/[^"]+)" class="victim-title[^"]*">(.*?)</a>', c, re.S)
        g = re.search(r'<a href="/group/([^"]+)" class="rl-group-badge">(.*?)</a>', c, re.S)
        disc = re.search(r"<strong>Discovered:</strong>\s*([\d-]+)", c)
        att = re.search(r"<strong>Attack est\.:</strong>\s*([\d-]+)", c)
        desc = re.search(r'<div class="victim-desc[^"]*">(.*?)</div>', c, re.S)
        web = re.search(r'<a href="(https?://[^"]+)"[^>]*>\s*<i class="fas fa-globe-americas text-success"', c)
        sector = re.search(r'title="View more victims in (.*?)"', c, re.S)
        istl = re.search(r"data-is='(\{.*?\})'\s*data-domain=\"([^\"]*)\"", c, re.S)
        infostealer = None
        if istl:
            try:
                infostealer = json.loads(html.unescape(istl.group(1)))
                infostealer["domain"] = istl.group(2)
            except ValueError:
                infostealer = None

        def on(icon):
            cls = re.search(r'<i class="([^"]*' + re.escape(icon) + r'[^"]*)"', c)
            return bool(cls and ("text-success" in cls.group(1) or "text-danger" in cls.group(1)))

        name = clean(m.group(2)) if m else ""
        group = clean(g.group(2)) if g else ""
        rl_path = m.group(1) if m else ""
        key = rl_path[4:] if rl_path.startswith("/id/") else "h" + hashlib.sha1(f"{name}@{group}".encode()).hexdigest()[:16]
        rows.append({
            "key": key, "name": name, "rl_path": rl_path, "group": group,
            "group_slug": html.unescape(g.group(1)) if g else "",
            "discovered": disc.group(1) if disc else "", "attack_est": att.group(1) if att else "",
            "desc_short": clean(desc.group(1)) if desc else "",
            "website": web.group(1) if web else "",
            "sector": clean(sector.group(1)) if sector else "Not Found",
            "infostealer": infostealer,
            "icons": {"website": on("fa-globe-americas"), "infostealer": bool(infostealer),
                      "screenshot": on("fa-camera"), "ransom": on("fa-dollar-sign"), "leak": on("fa-database"),
                      "duplicate": on("fa-copy"), "press": on("fa-newspaper"), "update": on("fa-pen-to-square")},
        })
    return {"title": clean(head.group(1)) if head else "", "csirt": clean(csirt.group(1)) if csirt else "",
            "updated": upd.group(1) if upd else "", "top_groups": top, "victims": rows}


def merge_api(data, api):
    idx = {}
    for a in api:
        idx.setdefault((norm(a.get("post_title")), norm(a.get("group_name"))), a)
    for v in data["victims"]:
        a = idx.get((norm(v["name"]), norm(v["group_slug"]))) or idx.get((norm(v["name"]), norm(v["group"]))) or {}
        v["desc_full"] = a.get("description") or ""
        v["published"] = (a.get("published") or "")[:10]
        v["data_size"] = a.get("data_size")
        if not v["website"] and a.get("website"):
            v["website"] = a["website"]
        v["in_api"] = bool(a)
        v["src_hash"] = src_hash(v)
    return data


# ---------------------------------------------------------------- 빌드
def build(raw, enrichment, overrides, last_update):
    foreign = set(overrides.get("foreign_suspect", []))
    ov_co = overrides.get("co", {})
    new_keys = set(last_update.get("new", {}).keys()) if isinstance(last_update.get("new"), dict) else set()
    rows = []
    for i, v in enumerate(raw["victims"], 1):
        e = enrichment.get(v["key"])
        co = {k: (e or {}).get(k) for k in CO_FIELDS}
        co.update({k: x for k, x in ov_co.get(v["key"], {}).items() if not k.startswith("_")})
        if isinstance(co.get("founded"), int):
            co["founded"] = str(co["founded"])
        co["sources"] = [s for s in (co.get("sources") or []) if isinstance(s, str) and s.startswith(("https://", "http://"))][:3]
        co["match_confidence"] = co.get("match_confidence") or ("pending" if not e else "none")
        co["auto_value_chain"] = bool(co.get("auto_value_chain"))
        co["foreign_suspect"] = v["key"] in foreign
        co["stale"] = bool(e) and e.get("_src_hash") not in (None, v["src_hash"])
        ck = re.sub(r"^www\.", "", re.sub(r"^https?://", "", (co.get("company_key") or "").strip().lower())).split("/")[0]
        co["company_key"] = ck or None
        rows.append({
            "id": i, "key": v["key"], "name": v["name"], "rl_path": v["rl_path"], "group": v["group"],
            "group_slug": v["group_slug"], "discovered": v["discovered"], "published": v.get("published", ""),
            "attack_est": v["attack_est"], "sector": v["sector"], "website": v["website"],
            "desc_short": v["desc_short"], "desc_full": v.get("desc_full", ""), "data_size": v.get("data_size"),
            "icons": v["icons"], "infostealer": v.get("infostealer"), "is_new": v["key"] in new_keys, "co": co,
        })
    by_ck = collections.defaultdict(list)
    for r in rows:
        if r["co"]["company_key"]:
            by_ck[r["co"]["company_key"]].append(r["id"])
    for r in rows:
        ck = r["co"]["company_key"]
        r["same_company"] = [i for i in by_ck.get(ck, []) if i != r["id"]] if ck else []
    return {
        "meta": {
            "title": raw["title"], "source_url": MAP_URL, "api_url": API_URL, "updated": raw["updated"],
            "fetched_at": raw.get("fetched_at", ""), "csirt": raw["csirt"],
            "csirt_url": "https://www.ransomware.live/csirt/KR", "stats_url": "https://www.ransomware.live/countrystats/KR",
            "top_groups": raw["top_groups"],
            "last_update": {k: last_update.get(k) for k in ("run_at", "previous_updated", "new_count", "removed_count", "changed_count", "pending_count")},
            "removed": list((last_update.get("removed") or {}).values()),
        },
        "victims": rows,
    }


def write_site():
    raw = load(p("data", "victims_raw.json"), None)
    if not raw:
        sys.exit("data/victims_raw.json 없음: 먼저 update 실행")
    out = build(raw, load(p("data", "enrichment.json"), {}), load(p("data", "overrides.json"), {}),
                load(p("data", "last_update.json"), {}))
    save(p("site", "data.json"), out, compact=True)
    pend = [r for r in out["victims"] if r["co"]["match_confidence"] == "pending" or r["co"]["stale"]]
    print(f"site/data.json: {len(out['victims'])}건, 보강 대기 {len(pend)}건")
    return out


def pending_records(raw, enrichment):
    out = []
    for v in raw["victims"]:
        e = enrichment.get(v["key"])
        if e is None or e.get("_src_hash") != v["src_hash"]:
            out.append({"key": v["key"], "name": v["name"], "group": v["group"], "discovered": v["discovered"],
                        "sector": v["sector"], "website": v["website"],
                        "description": (v.get("desc_full") or v["desc_short"])[:1500],
                        "reason": "신규" if e is None else "설명 변경"})
    return out


# ---------------------------------------------------------------- 명령
def cmd_update(args):
    if args[:1] == ["--offline"]:
        page = open(args[1], encoding="utf-8", errors="replace").read()
        api = json.load(open(args[2], encoding="utf-8"))
    else:
        page, api = fetch(MAP_URL), json.loads(fetch(API_URL))
    raw = merge_api(parse_page(page), api)
    if len(raw["victims"]) < 10:
        sys.exit(f"파싱 결과 {len(raw['victims'])}건: 원본 페이지 구조가 바뀐 것으로 보임. 갱신 중단")
    raw["fetched_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    prev = load(p("data", "victims_raw.json"), {"victims": [], "updated": ""})
    prev_by = {v["key"]: v for v in prev["victims"]}
    cur_by = {v["key"]: v for v in raw["victims"]}
    label = lambda v: f"{v['discovered']} · {v['group']} · {v['name']}"
    new = {k: label(v) for k, v in cur_by.items() if k not in prev_by} if prev_by else {}
    removed = {k: label(v) for k, v in prev_by.items() if k not in cur_by}
    changed = {k: label(v) for k, v in cur_by.items() if k in prev_by and prev_by[k].get("src_hash") != v["src_hash"]}

    enrichment = load(p("data", "enrichment.json"), {})
    pending = pending_records(raw, enrichment)
    save(p("data", "victims_raw.json"), raw)
    save(p("data", "pending_enrich.json"), pending)
    summary = {"run_at": raw["fetched_at"], "source_updated": raw["updated"], "previous_updated": prev.get("updated", ""),
               "total": len(raw["victims"]), "new_count": len(new), "removed_count": len(removed),
               "changed_count": len(changed), "pending_count": len(pending),
               "new": new, "removed": removed, "changed": changed}
    save(p("data", "last_update.json"), summary)
    write_site()
    print(json.dumps({k: summary[k] for k in ("source_updated", "previous_updated", "total", "new_count", "removed_count", "changed_count", "pending_count")}, ensure_ascii=False))
    for k, title in (("new", "신규"), ("removed", "삭제"), ("changed", "설명 변경")):
        for s in summary[k].values():
            print(f"  [{title}] {s}")


def cmd_merge(args):
    recs = load(args[0], None)
    if not isinstance(recs, list):
        sys.exit("보강 결과 파일은 JSON 배열이어야 함")
    raw = load(p("data", "victims_raw.json"), {"victims": []})
    by = {v["key"]: v for v in raw["victims"]}
    enrichment = load(p("data", "enrichment.json"), {})
    today = dt.date.today().isoformat()
    n = 0
    for r in recs:
        k = r.get("key")
        if k not in by:
            print("  건너뜀(현재 목록에 없는 키):", k)
            continue
        entry = {f: r.get(f) for f in CO_FIELDS}
        entry.update({"_name": by[k]["name"], "_group": by[k]["group"], "_src_hash": by[k]["src_hash"], "_enriched_at": today})
        enrichment[k] = entry
        n += 1
    save(p("data", "enrichment.json"), enrichment)
    save(p("data", "pending_enrich.json"), pending_records(raw, enrichment))
    lu = load(p("data", "last_update.json"), {})
    lu["pending_count"] = len(pending_records(raw, enrichment))
    save(p("data", "last_update.json"), lu)
    print(f"보강 반영 {n}건")
    write_site()


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("update", "merge", "build"):
        sys.exit(__doc__)
    {"update": cmd_update, "merge": cmd_merge, "build": lambda a: write_site()}[sys.argv[1]](sys.argv[2:])
