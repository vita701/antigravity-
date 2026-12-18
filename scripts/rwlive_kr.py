"""ransomware.live 대한민국(KOR) 피해 주장 수집·보강·빌드 파이프라인.

출처 3종
  leak    : /map/KOR 페이지 (ransomware.live가 KR로 분류한 유출 사이트 주장)
  reclass : 전체 연도별 데이터 중 다른 국가·공란으로 분류됐지만 한국 기업으로 보이는 유출 주장
            (.kr 도메인·한글 = 자동 포함, 'Korea/Seoul' 등 언급만 있으면 검토 후 포함,
             신호가 없어도 국내 보도로 확인된 건은 reclass_review.json에 include true로 넣으면 포함 — 과거 연도는 update --full 필요)
  press   : 언론 보도된 사고. ① ransomware.live 대한민국 보도 목록(origin rl)
            ② 국내 보안 언론 데일리시큐 '랜섬웨어' 제목 기사 중 검토에서 국내 피해로 판단한 것(origin kr)
            국내 기사가 이미 있는 건(유출 주장·보도)을 다룬 경우 새 건을 만들지 않고 그 건의 관련 기사로 붙인다.

사건 연결: 언론 보도와 유출 주장이 같은 회사(company_key)이고 발견일 차이가 60일 이내면 같은 사건으로 묶는다.
  overrides.json의 incident_links / incident_unlinks([키, 키] 쌍)로 수동 연결·해제.

기업정보·번역은 순번이 아니라 원본 상세 경로(/id/<키>)로 연결한다.
원본 목록에 새 건이 추가돼 순서가 바뀌어도 보강값이 다른 기업에 붙지 않는다.

명령
  update [--full] [--offline MAP_HTML API_JSON [victims_YYYY.json ...] [press.json]]
      원본 수집 → 파싱 → 변경 비교 → site/data.json 빌드.
      연도별 전체 데이터는 첫 실행·--full이면 2021년부터, 평소엔 올해(1~2월엔 작년 포함)만 다시 받는다.
      보강이 필요한 건(신규, 설명 변경)은 data/pending_enrich.json에 기록.
  review REVIEW_JSON
      재분류 후보 검토 결과({key: {include, note}})를 data/reclass_review.json에 반영하고 다시 빌드.
  kreview REVIEW_JSON
      국내 기사 후보 검토 결과({기사ID: {include, victim, same_as(키 또는 키 목록), group, website, note}})를
      data/knews_review.json에 반영하고 다시 빌드.
  merge ENRICH_JSON
      보강 결과(키별 레코드 배열)를 data/enrichment.json에 반영하고 다시 빌드.
  build
      data/victims_raw.json + enrichment + overrides로 site/data.json만 다시 빌드.

파일
  data/victims_raw.json   마지막 수집본(파싱 결과)
  data/enrichment.json    키별 번역·기업정보 (누적, 수동 검수 대상)
  data/overrides.json     키별 수동 수정값, 해외 기업 오분류 의심 키 목록
  data/pending_enrich.json 보강 대기 건 (보강 작업 입력)
  data/reclass_review.json 재분류 후보 검토 결정 (key → include true/false, note)
  data/reclass_candidates.json 검토 대기 재분류 후보
  data/knews_review.json  국내 기사 검토 결정 (기사ID → include, victim, same_as ...)
  data/knews_candidates.json 검토 대기 국내 기사 후보 (기존 건 매칭 제안 포함)
  data/last_update.json   마지막 갱신 요약 (신규·삭제·변경 건)
  site/data.json          페이지 데이터
"""
import base64
import collections
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SITE = os.path.join(ROOT, "site")
MAP_URL = "https://www.ransomware.live/map/KOR"
API_URL = "https://api.ransomware.live/v2/countryvictims/KR"
YEAR_URL = "https://api.ransomware.live/v2/victims/{}"
PRESS_URL = "https://api.ransomware.live/v2/countrycyberattacks/KR"
KNEWS_URL = "https://www.dailysecu.com/news/articleList.html?sc_area=T&view_type=sm&sc_word=%EB%9E%9C%EC%84%AC%EC%9B%A8%EC%96%B4&page={}"
KNEWS_NAME = "데일리시큐"
KNEWS_SINCE = "2024-01-01"
LINK_DAYS = 60
FIRST_YEAR = 2021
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
    with urllib.request.urlopen(req, timeout=180) as r:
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


def rl_key(victim, group):
    return base64.urlsafe_b64encode(f"{victim}@{group}".encode("utf-8")).decode().rstrip("=")


STRONG = re.compile(r"\.kr\b|[가-힣]", re.I)
WEAK = re.compile(r"\bsouth korea\b|\bkorea\b|\bseoul\b|\bbusan\b|\bincheon\b|\bdaegu\b|\bdaejeon\b|\bgwangju\b|"
                  r"\bgyeonggi\b|\bulsan\b|\bchangwon\b|\bpyeongtaek\b|\bhwaseong\b|\bansan\b|\bcheonan\b|\bpangyo\b|\bseongnam\b", re.I)


def detect_reclass(year_rows, force=()):
    """KR이 아닌 국가(또는 공란)로 분류된 건 중 한국 기업 신호가 있는 것.
    force: 신호는 없지만 검토(국내 보도 등)로 국내 기업임을 확인해 포함하기로 한 키."""
    out = []
    for v in year_rows:
        if (v.get("country") or "").upper() == "KR":
            continue
        name_dom = " ".join(str(v.get(k) or "") for k in ("victim", "domain"))
        desc = str(v.get("description") or "")
        key = rl_key(v.get("victim") or "", v.get("group") or "")
        sig = "strong" if STRONG.search(name_dom) else ("weak" if WEAK.search(name_dom + " " + desc) else None)
        if not sig and key in force:
            sig = "review"
        if not sig:
            continue
        m = WEAK.search(name_dom + " " + desc) if sig == "weak" else (STRONG.search(name_dom) if sig == "strong" else None)
        dom = (v.get("domain") or "").strip()
        row = {
            "key": key, "source": "reclass", "signal": sig, "signal_text": m.group(0) if m else "",
            "orig_country": (v.get("country") or "").upper(), "name": (v.get("victim") or "").strip(),
            "rl_path": "/id/" + key, "group": v.get("group") or "", "group_slug": v.get("group") or "",
            "discovered": (v.get("discovered") or "")[:10], "attack_est": (v.get("attackdate") or "")[:10],
            "desc_short": desc[:200], "desc_full": desc, "published": "",
            "website": dom if dom.startswith("http") else ("https://" + dom if dom else ""),
            "sector": v.get("activity") or "Not Found", "data_size": v.get("data_size"), "infostealer": None,
            "icons": {"website": bool(dom), "infostealer": False, "screenshot": bool(v.get("screenshot")),
                      "ransom": bool(v.get("ransom")), "leak": bool(v.get("data_size")), "duplicate": False,
                      "press": bool(v.get("press")), "update": False},
        }
        if row["attack_est"] == row["discovered"]:
            row["attack_est"] = ""
        row["src_hash"] = src_hash(row)
        out.append(row)
    return out


def normalize_press(items):
    """언론 보도 목록: 같은 기관·7일 이내 기사는 한 사건으로 묶는다."""
    def dom(x):
        return re.sub(r"^www\.", "", (x.get("domain") or "").strip().lower())

    clusters = []
    for x in sorted(items, key=lambda x: x.get("date") or ""):
        d = dt.date.fromisoformat((x.get("date") or "1970-01-01")[:10])
        hit = None
        for c in clusters:
            same = (dom(x) and dom(x) in c["doms"]) or (norm(x.get("victim")) in c["names"])
            if same and (d - c["last"]).days <= 7:
                hit = c
                break
        if hit:
            hit["items"].append(x)
            hit["last"] = d
            hit["doms"].add(dom(x))
            hit["names"].add(norm(x.get("victim")))
        else:
            clusters.append({"first": d, "last": d, "items": [x], "k": dom(x) or norm(x.get("victim")),
                             "doms": {dom(x)} - {""}, "names": {norm(x.get("victim"))}})
    out = []
    for c in clusters:
        k = c["k"]
        x0 = c["items"][0]
        gang = x0.get("claim_gang")
        gang = "" if str(gang).lower() in ("false", "none", "") else str(gang)
        site = (x0.get("domain") or "").strip()
        row = {
            "key": "p" + hashlib.sha1(f"{k}|{c['first'].isoformat()}".encode()).hexdigest()[:16],
            "source": "press", "name": (x0.get("victim") or "").strip(), "rl_path": "",
            "group": gang, "group_slug": gang, "discovered": c["first"].isoformat(), "attack_est": "",
            "desc_short": (x0.get("summary") or x0.get("description") or "")[:200],
            "desc_full": "\n\n".join(dict.fromkeys((i.get("summary") or i.get("description") or "").strip() for i in c["items"] if (i.get("summary") or i.get("description")))),
            "published": "", "website": site if site.startswith("http") else ("https://" + site if site else ""),
            "sector": "Not Found", "data_size": None, "infostealer": None,
            "articles": [{"date": (i.get("date") or "")[:10], "title": i.get("title") or "", "url": i.get("url") or ""} for i in c["items"]],
            "icons": {"website": bool(site), "infostealer": False, "screenshot": False, "ransom": False, "leak": False,
                      "duplicate": False, "press": True, "update": False},
        }
        row["src_hash"] = src_hash(row)
        out.append(row)
    return out


# ---------------------------------------------------------------- 국내 언론 (데일리시큐)
def parse_knews(t, today):
    """기사 목록 페이지 → [{id, date, title, summary, section, url}]. 올해 기사는 'MM-DD HH:MM'로만 표기된다."""
    out = []
    for li in re.findall(r'<li class="altlist-webzine-item">(.*?)</li>', t, re.S):
        a = re.search(r'class="altlist-subject"[^>]*>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', li, re.S)
        if not a:
            continue
        idx = re.search(r"idxno=(\d+)", a.group(1))
        info = [clean(x) for x in re.findall(r'<div class="altlist-info-item">(.*?)</div>', li, re.S)]
        d = info[-1] if info else ""
        if re.match(r"\d{4}-\d{2}-\d{2}", d):
            d = d[:10]
        elif re.match(r"\d{2}-\d{2}", d):
            d = f"{today.year}-{d[:5]}"
            if d > today.isoformat():
                d = f"{today.year - 1}-{d[5:]}"
        else:
            continue
        summ = re.search(r'class="altlist-summary"[^>]*>(.*?)</p>', li, re.S)
        url = a.group(1) if a.group(1).startswith("http") else "https://www.dailysecu.com" + a.group(1)
        out.append({"id": "ds" + (idx.group(1) if idx else hashlib.sha1(url.encode()).hexdigest()[:10]), "date": d,
                    "title": clean(a.group(2)), "summary": clean(summ.group(1)) if summ else "",
                    "section": info[0] if len(info) >= 3 else "", "url": url})
    return out


def fetch_knews(since, max_pages=80):
    today, out = dt.date.today(), []
    for page in range(1, max_pages + 1):
        items = parse_knews(fetch(KNEWS_URL.format(page)), today)
        if not items:
            break
        out += items
        if min(i["date"] for i in items) < since:
            break
        time.sleep(1.2)
    return [i for i in out if i["date"] >= since]


KN_INC = re.compile(r"감염|공격|피해|당해|당했|마비|장애|중단|차질|유출|해킹|주장|게시|협박|신고|침해|암호화|뚫|털|정황|지목|탈취")
CORP_SUFFIX = re.compile(r"\(주\)|㈜|주식회사|\(유\)|유한회사|\(재\)|재단법인|\(사\)|\s|\(.*?\)")


def core_names(r):
    co = r.get("co") or {}
    ko = CORP_SUFFIX.sub("", co.get("name_ko") or "")
    names = {ko} if len(ko) >= 2 else set()
    for en in (co.get("name_en"), r.get("name")):
        w = re.sub(r"\b(co|ltd|inc|corp|corporation|company|group|the|and|of)\b|[^a-z0-9 ]", " ", (en or "").lower()).split()
        if w and len(w[0]) >= 4:
            names.add(w[0])
    host = re.sub(r"^https?://(www\.)?", "", (r.get("website") or "").lower()).split(".")[0]
    if len(host) >= 4:
        names.add(host)
    return names


def knews_candidates(raw, kreview, rows):
    out = []
    for a in raw.get("knews", []):
        if a["id"] in kreview or a.get("section") == "해외" or not KN_INC.search(a["title"]):
            continue
        t = re.sub(r"\s", "", a["title"]).lower()
        d = dt.date.fromisoformat(a["date"])
        sug = [r for r in rows if any(n.lower() in t for n in core_names(r))]
        sug.sort(key=lambda r: abs((dt.date.fromisoformat(r["discovered"]) - d).days))
        out.append({**a, "suggest": [{"key": r["key"], "source": r["source"], "name": (r.get("co") or {}).get("name_ko") or r["name"],
                                      "group": r["group"], "discovered": r["discovered"]} for r in sug[:5]]})
    return out


def knews_rows(raw, kreview):
    """검토에서 포함된 국내 기사 → (기존 건에 붙일 기사 {key: [기사]}, 새 보도 건 목록)."""
    arts = {a["id"]: a for a in raw.get("knews", [])}
    attach, fresh = collections.defaultdict(list), []
    for aid, r in kreview.items():
        a = arts.get(aid)
        if not a or not r.get("include"):
            continue
        art = {"date": a["date"], "title": a["title"], "url": a["url"], "outlet": KNEWS_NAME}
        same = r.get("same_as")
        if same:
            for k in (same if isinstance(same, list) else [same]):
                attach[k].append(art)
        elif r.get("victim"):
            fresh.append((a, r, art))
    clusters = []
    for a, r, art in sorted(fresh, key=lambda x: x[0]["date"]):
        d, nm = dt.date.fromisoformat(a["date"]), CORP_SUFFIX.sub("", r["victim"]).lower()
        hit = next((c for c in clusters if c["nm"] == nm and (d - c["last"]).days <= 14), None)
        if hit:
            hit["items"].append((a, r, art))
            hit["last"] = d
        else:
            clusters.append({"nm": nm, "first": d, "last": d, "items": [(a, r, art)]})
    rows = []
    for c in clusters:
        a0, r0, _ = c["items"][0]
        g = next((r.get("group") for _, r, _ in c["items"] if r.get("group")), "")
        site = next((r.get("website") for _, r, _ in c["items"] if r.get("website")), "")
        row = {
            "key": "k" + hashlib.sha1(f"{c['nm']}|{c['first'].isoformat()}".encode()).hexdigest()[:16],
            "source": "press", "origin": ["kr"], "name": r0["victim"], "rl_path": "", "group": g, "group_slug": g,
            "discovered": c["first"].isoformat(), "attack_est": "", "published": "",
            "desc_short": a0["summary"][:200],
            "desc_full": "\n\n".join(dict.fromkeys(f"{a['title']} — {a['summary']}".strip(" —") for a, _, _ in c["items"])),
            "website": site if not site or site.startswith("http") else "https://" + site,
            "sector": "Not Found", "data_size": None, "infostealer": None,
            "articles": [art for _, _, art in c["items"]],
            "icons": {"website": bool(site), "infostealer": False, "screenshot": False, "ransom": False, "leak": False,
                      "duplicate": False, "press": True, "update": False},
        }
        row["src_hash"] = src_hash(row)
        rows.append(row)
    return attach, rows


def included_rows(raw, review, kreview=None):
    if kreview is None:
        kreview = load(p("data", "knews_review.json"), {})
    rows = [dict(v, source="leak") for v in raw["victims"]]
    for v in raw.get("reclass_pool", []):
        r = review.get(v["key"], {})
        if (v["signal"] == "strong" and r.get("include", True)) or (v["signal"] in ("weak", "review") and r.get("include") is True):
            rows.append(v)
    rows += [dict(v, origin=["rl"]) for v in raw.get("press", [])]
    attach, kr = knews_rows(raw, kreview)
    rows += kr
    for i, v in enumerate(rows):
        extra = attach.get(v["key"])
        if extra:
            v = dict(v, articles=sorted((v.get("articles") or []) + extra, key=lambda a: a["date"]))
            if v["source"] == "press":
                v["origin"] = sorted(set(v.get("origin", [])) | {"kr"}, key=["rl", "kr"].index)
            rows[i] = v
    return rows


def reclass_candidates(raw, review):
    return [{"key": v["key"], "name": v["name"], "group": v["group"], "discovered": v["discovered"],
             "orig_country": v["orig_country"] or "(공란)", "website": v["website"], "signal_text": v["signal_text"],
             "description": v["desc_full"][:800]}
            for v in raw.get("reclass_pool", []) if v["signal"] == "weak" and v["key"] not in review]


# ---------------------------------------------------------------- 빌드
def build(raw, enrichment, overrides, last_update, review):
    foreign = set(overrides.get("foreign_suspect", []))
    ov_co = overrides.get("co", {})
    new_keys = set((last_update.get("new") or {}).keys())
    group_names = {v["group_slug"].lower(): v["group"] for v in raw["victims"]}
    rows = []
    for i, v in enumerate(included_rows(raw, review), 1):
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
        g = v["group"]
        if v["source"] == "reclass":
            g = group_names.get(g.lower(), g[:1].upper() + g[1:])
        row = {
            "id": i, "key": v["key"], "source": v["source"], "name": v["name"], "rl_path": v["rl_path"], "group": g,
            "group_slug": v["group_slug"], "discovered": v["discovered"], "published": v.get("published", ""),
            "attack_est": v["attack_est"], "sector": v["sector"], "website": v["website"],
            "desc_short": v["desc_short"], "desc_full": v.get("desc_full", ""), "data_size": v.get("data_size"),
            "icons": v["icons"], "infostealer": v.get("infostealer"), "is_new": v["key"] in new_keys, "co": co,
        }
        if v["source"] == "reclass":
            row["orig_country"] = v.get("orig_country", "")
            row["review_note"] = (review.get(v["key"]) or {}).get("note", "") or ("한국 도메인·한글 표기로 자동 포함" if v["signal"] == "strong" else "")
            row["signal"] = v["signal"]
        if v.get("articles"):
            row["articles"] = v["articles"]
        if v["source"] == "press":
            row["origin"] = v.get("origin", ["rl"])
        rows.append(row)
    by_ck = collections.defaultdict(list)
    for r in rows:
        if r["co"]["company_key"]:
            by_ck[r["co"]["company_key"]].append(r["id"])
    for r in rows:
        ck = r["co"]["company_key"]
        r["same_company"] = [i for i in by_ck.get(ck, []) if i != r["id"]] if ck else []
    link_incidents(rows, overrides)
    counts = collections.Counter(r["source"] for r in rows)
    return {
        "meta": {
            "title": raw["title"], "source_url": MAP_URL, "api_url": API_URL, "press_url": PRESS_URL,
            "year_url": YEAR_URL.format("<연도>"), "updated": raw["updated"],
            "fetched_at": raw.get("fetched_at", ""), "csirt": raw["csirt"],
            "csirt_url": "https://www.ransomware.live/csirt/KR", "stats_url": "https://www.ransomware.live/countrystats/KR",
            "top_groups": raw["top_groups"], "source_counts": dict(counts),
            "incident_count": sum(1 for r in rows if not r.get("dup_of")),
            "knews_url": KNEWS_URL.format(1), "knews_name": KNEWS_NAME, "knews_count": len(raw.get("knews", [])),
            "link_days": LINK_DAYS,
            "global_blank_country": raw.get("global_blank_country"), "global_total": raw.get("global_total"),
            "last_update": {k: last_update.get(k) for k in ("run_at", "previous_updated", "new_count", "removed_count", "changed_count", "pending_count")},
            "removed": list((last_update.get("removed") or {}).values()),
        },
        "victims": rows,
    }


def link_incidents(rows, overrides):
    """같은 사건 묶기: 언론 보도 ↔ 유출 주장(같은 company_key·도메인·한글 상호, LINK_DAYS 이내) + 수동 연결, 수동 해제 반영.
    묶음에 유출 주장이 있으면 보도 건에 dup_of(대표 유출 주장 id)를 단다."""
    by_key = {r["key"]: i for i, r in enumerate(rows)}
    pair = lambda a, b: tuple(sorted((a, b)))
    unlinks = {pair(*x) for x in overrides.get("incident_unlinks", []) if len(x) == 2}
    edges = set()
    def keys(r):
        hosts = {re.sub(r"^https?://(www\.)?", "", (u or "").lower()).split("/")[0] for u in (r["website"], r["co"].get("homepage"))}
        ko = CORP_SUFFIX.sub("", r["co"].get("name_ko") or "")
        return ({r["co"]["company_key"]} | {h for h in hosts if "." in h} | ({"ko:" + ko} if len(ko) >= 2 else set())) - {None, ""}
    claims = collections.defaultdict(set)
    for i, r in enumerate(rows):
        if r["source"] != "press":
            for k in keys(r):
                claims[k].add(i)
    for i, r in enumerate(rows):
        if r["source"] == "press":
            d = dt.date.fromisoformat(r["discovered"])
            for j in set().union(*(claims.get(k, set()) for k in keys(r))):
                if abs((dt.date.fromisoformat(rows[j]["discovered"]) - d).days) <= LINK_DAYS:
                    edges.add(pair(r["key"], rows[j]["key"]))
    edges |= {pair(*x) for x in overrides.get("incident_links", []) if len(x) == 2 and x[0] in by_key and x[1] in by_key}
    edges -= unlinks
    parent = list(range(len(rows)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b in edges:
        parent[find(by_key[a])] = find(by_key[b])
    groups = collections.defaultdict(list)
    for i in range(len(rows)):
        groups[find(i)].append(i)
    for g in groups.values():
        if len(g) < 2:
            continue
        cl = sorted((i for i in g if rows[i]["source"] != "press"), key=lambda i: (rows[i]["discovered"], rows[i]["id"]))
        for i in g:
            rows[i]["linked"] = [rows[j]["id"] for j in g if j != i]
            if cl and rows[i]["source"] == "press":
                rows[i]["dup_of"] = rows[cl[0]]["id"]


def write_site():
    raw = load(p("data", "victims_raw.json"), None)
    if not raw:
        sys.exit("data/victims_raw.json 없음: 먼저 update 실행")
    review = load(p("data", "reclass_review.json"), {})
    out = build(raw, load(p("data", "enrichment.json"), {}), load(p("data", "overrides.json"), {}),
                load(p("data", "last_update.json"), {}), review)
    save(p("site", "data.json"), out, compact=True)
    save(p("data", "reclass_candidates.json"), reclass_candidates(raw, review))
    kc = knews_candidates(raw, load(p("data", "knews_review.json"), {}), out["victims"])
    save(p("data", "knews_candidates.json"), kc)
    pend = [r for r in out["victims"] if r["co"]["match_confidence"] == "pending" or r["co"]["stale"]]
    print(f"site/data.json: {len(out['victims'])}건 {out['meta']['source_counts']}, 사건 단위 {out['meta']['incident_count']}건, "
          f"보강 대기 {len(pend)}건, 재분류 검토 대기 {len(reclass_candidates(raw, review))}건, 국내 기사 검토 대기 {len(kc)}건")
    return out


def pending_records(raw, enrichment, review):
    out = []
    for v in included_rows(raw, review):
        e = enrichment.get(v["key"])
        if e is None or e.get("_src_hash") != v["src_hash"]:
            rec = {"key": v["key"], "source": v["source"], "name": v["name"], "group": v["group"],
                   "discovered": v["discovered"], "sector": v["sector"], "website": v["website"],
                   "description": (v.get("desc_full") or v["desc_short"])[:1500],
                   "reason": "신규" if e is None else "설명 변경"}
            if v["source"] == "press":
                rec["articles"] = v.get("articles", [])
                rec["origin"] = v.get("origin", ["rl"])
            if v["source"] == "reclass":
                rec["orig_country"] = v.get("orig_country") or "(공란)"
            out.append(rec)
    return out


# ---------------------------------------------------------------- 명령
def cmd_update(args):
    prev = load(p("data", "victims_raw.json"), {"victims": [], "updated": ""})
    this_year = dt.date.today().year
    if args[:1] == ["--offline"]:
        page = open(args[1], encoding="utf-8", errors="replace").read()
        api = json.load(open(args[2], encoding="utf-8"))
        year_files = {int(m.group(1)): f for f in args[3:] for m in [re.search(r"victims_(\d{4})\.json$", f)] if m}
        press_files = [f for f in args[3:] if "press" in f]
        years = {y: json.load(open(f, encoding="utf-8")) for y, f in year_files.items()}
        press = json.load(open(press_files[0], encoding="utf-8")) if press_files else None
        knews = []
    else:
        page, api = fetch(MAP_URL), json.loads(fetch(API_URL))
        full = "--full" in args or "reclass_pool" not in prev
        want = range(FIRST_YEAR, this_year + 1) if full else ([this_year - 1, this_year] if dt.date.today().month <= 2 else [this_year])
        years = {y: json.loads(fetch(YEAR_URL.format(y))) for y in want}
        press = json.loads(fetch(PRESS_URL))
        kn_since = KNEWS_SINCE if (full or "knews" not in prev) else (dt.date.today() - dt.timedelta(days=30)).isoformat()
        knews = fetch_knews(kn_since)
    raw = merge_api(parse_page(page), api)
    if len(raw["victims"]) < 10:
        sys.exit(f"파싱 결과 {len(raw['victims'])}건: 원본 페이지 구조가 바뀐 것으로 보임. 갱신 중단")
    raw["fetched_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # 재분류 후보: 다시 받은 연도는 교체, 나머지 연도는 이전 값 유지
    review = load(p("data", "reclass_review.json"), {})
    pool = [v for v in prev.get("reclass_pool", []) if int(v["discovered"][:4] or 0) not in years]
    year_rows = [r for y in years.values() for r in (y if isinstance(y, list) else [])]
    pool += detect_reclass(year_rows, {k for k, r in review.items() if r.get("include")})
    raw["reclass_pool"] = sorted({v["key"]: v for v in pool}.values(), key=lambda v: v["discovered"], reverse=True)
    if year_rows:
        raw["global_total"] = sum(len(y) for y in years.values()) if len(years) > 2 else prev.get("global_total")
        raw["global_blank_country"] = sum(1 for r in year_rows if not r.get("country")) if len(years) > 2 else prev.get("global_blank_country")
    else:
        raw["global_total"], raw["global_blank_country"] = prev.get("global_total"), prev.get("global_blank_country")
    raw["press"] = normalize_press(press) if isinstance(press, list) else prev.get("press", [])
    kpool = {a["id"]: a for a in prev.get("knews", [])}
    kpool.update({a["id"]: a for a in knews})
    raw["knews"] = sorted(kpool.values(), key=lambda a: (a["date"], a["id"]), reverse=True)

    label = lambda v: f"{v['discovered']} · {v['group'] or '그룹 미상'} · {v['name']}" + {"reclass": " (재분류)", "press": " (언론 보도)"}.get(v["source"], "")
    cur_by = {v["key"]: v for v in included_rows(raw, review)}
    prev_by = {v["key"]: v for v in included_rows(prev, review)} if prev["victims"] else {}
    prev_sources = {"leak"} | ({"reclass"} if "reclass_pool" in prev else set()) | ({"press"} if "press" in prev else set())
    new = {k: label(v) for k, v in cur_by.items() if k not in prev_by and v["source"] in prev_sources and v.get("origin") != ["kr"]} if prev_by else {}
    removed = {k: label(v) for k, v in prev_by.items() if k not in cur_by}
    changed = {k: label(v) for k, v in cur_by.items() if k in prev_by and prev_by[k].get("src_hash") != v["src_hash"]}

    enrichment = load(p("data", "enrichment.json"), {})
    pending = pending_records(raw, enrichment, review)
    save(p("data", "victims_raw.json"), raw)
    save(p("data", "pending_enrich.json"), pending)
    summary = {"run_at": raw["fetched_at"], "source_updated": raw["updated"], "previous_updated": prev.get("updated", ""),
               "total": len(cur_by), "new_count": len(new), "removed_count": len(removed),
               "changed_count": len(changed), "pending_count": len(pending),
               "new": new, "removed": removed, "changed": changed}
    save(p("data", "last_update.json"), summary)
    write_site()
    print(json.dumps({k: summary[k] for k in ("source_updated", "previous_updated", "total", "new_count", "removed_count", "changed_count", "pending_count")}, ensure_ascii=False))
    for k, title in (("new", "신규"), ("removed", "삭제"), ("changed", "설명 변경")):
        for x in summary[k].values():
            print(f"  [{title}] {x}")
    print(f"국내 기사 {len(knews)}건 수집(누적 {len(raw['knews'])}건)")


def cmd_review(args):
    recs = load(args[0], None)
    if not isinstance(recs, dict):
        sys.exit("검토 결과 파일은 {key: {include: bool, note: str}} 형식이어야 함")
    review = load(p("data", "reclass_review.json"), {})
    for k, r in recs.items():
        review[k] = {"include": bool(r.get("include")), "note": r.get("note", ""), "_name": r.get("_name", "")}
    save(p("data", "reclass_review.json"), review)
    raw = load(p("data", "victims_raw.json"), {"victims": []})
    enrichment = load(p("data", "enrichment.json"), {})
    pending = pending_records(raw, enrichment, review)
    save(p("data", "pending_enrich.json"), pending)
    lu = load(p("data", "last_update.json"), {})
    lu["pending_count"] = len(pending)
    save(p("data", "last_update.json"), lu)
    print(f"검토 반영 {len(recs)}건")
    write_site()


def cmd_kreview(args):
    recs = load(args[0], None)
    if not isinstance(recs, dict):
        sys.exit("검토 결과 파일은 {기사ID: {include, victim, same_as, group, website, note}} 형식이어야 함")
    raw = load(p("data", "victims_raw.json"), {"victims": []})
    review = load(p("data", "reclass_review.json"), {})
    kreview = load(p("data", "knews_review.json"), {})
    titles = {a["id"]: a["title"] for a in raw.get("knews", [])}
    before = {v["key"] for v in included_rows(raw, review, kreview)}
    for k, r in recs.items():
        if k not in titles:
            print("  건너뜀(수집본에 없는 기사):", k)
            continue
        kreview[k] = {"include": bool(r.get("include")), "victim": r.get("victim") or "", "same_as": r.get("same_as") or "",
                      "group": r.get("group") or "", "website": r.get("website") or "", "note": r.get("note", ""),
                      "_title": titles[k]}
    save(p("data", "knews_review.json"), kreview)
    rows = included_rows(raw, review, kreview)
    known = {v["key"] for v in rows}
    bad = {k for r in kreview.values() if r.get("include") and r.get("same_as")
           for k in (r["same_as"] if isinstance(r["same_as"], list) else [r["same_as"]]) if k not in known}
    for k in bad:
        print("  경고: same_as 키가 현재 목록에 없음:", k)
    enrichment = load(p("data", "enrichment.json"), {})
    pending = pending_records(raw, enrichment, review)
    save(p("data", "pending_enrich.json"), pending)
    lu = load(p("data", "last_update.json"), {})
    lu.setdefault("new", {})
    for v in rows:
        if v["key"] not in before:
            lu["new"][v["key"]] = f"{v['discovered']} · {v['group'] or '그룹 미상'} · {v['name']} (국내 언론)"
    lu["new_count"], lu["pending_count"] = len(lu["new"]), len(pending)
    save(p("data", "last_update.json"), lu)
    print(f"국내 기사 검토 반영 {len(recs)}건, 새 보도 건 {len(known - before)}건")
    write_site()


def cmd_merge(args):
    recs = load(args[0], None)
    if not isinstance(recs, list):
        sys.exit("보강 결과 파일은 JSON 배열이어야 함")
    raw = load(p("data", "victims_raw.json"), {"victims": []})
    review = load(p("data", "reclass_review.json"), {})
    by = {v["key"]: v for v in included_rows(raw, review)}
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
    save(p("data", "pending_enrich.json"), pending_records(raw, enrichment, review))
    lu = load(p("data", "last_update.json"), {})
    lu["pending_count"] = len(pending_records(raw, enrichment, review))
    save(p("data", "last_update.json"), lu)
    print(f"보강 반영 {n}건")
    write_site()


if __name__ == "__main__":
    cmds = {"update": cmd_update, "review": cmd_review, "kreview": cmd_kreview, "merge": cmd_merge, "build": lambda a: write_site()}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    cmds[sys.argv[1]](sys.argv[2:])
