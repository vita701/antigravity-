"""ransomware.live /map/KOR 페이지 HTML을 파싱해 피해 기업 목록 JSON을 만든다.

사용: python3 -I parse_page.py <map_kor.html> <api_kr.json> <out.json>
- 페이지 카드(제목·그룹·발견일·공격추정일·요약·아이콘 상태·섹터)가 기본 데이터
- API(v2/countryvictims/KR)는 전체 설명·웹사이트·게시일 보강에만 사용
"""
import html
import json
import re
import sys


def clean(s):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or ""))).strip()


def parse(page_html):
    t = page_html
    head = re.search(r"<h2[^>]*>(.*?)</h2>", t, re.S)
    title = clean(head.group(1)) if head else ""
    csirt = re.search(r'href="/csirt/KR"[^>]*>(.*?)</a>', t, re.S)
    labels = re.search(r"const groupLabels = (\[.*?\]);", t)
    counts = re.search(r"const groupCounts = (\[.*?\]);", t)
    top = []
    if labels and counts:
        top = [{"group": g, "count": c} for g, c in zip(json.loads(labels.group(1)), json.loads(counts.group(1)))]

    start = t.find('id="victim-list"')
    body = t[start:]
    cards = re.split(r'<div class="col-12 col-sm-6 col-md-6 col-xxl-4 mb-4\s+victim-item">', body)[1:]
    rows = []
    for c in cards:
        m = re.search(r'<a href="(/id/[^"]+)" class="victim-title[^"]*">(.*?)</a>', c, re.S)
        g = re.search(r'<a href="/group/([^"]+)" class="rl-group-badge">(.*?)</a>', c, re.S)
        disc = re.search(r"<strong>Discovered:</strong>\s*([\d-]+)", c)
        att = re.search(r"<strong>Attack est\.:</strong>\s*([\d-]+)", c)
        desc = re.search(r'<div class="victim-desc[^"]*">(.*?)</div>', c, re.S)
        logo = re.search(r'<img src="(/logo/[^"]+)"', c)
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

        def flag(icon):
            i = re.search(r'<i class="[^"]*' + re.escape(icon) + r'[^"]*" title="([^"]*)"', c)
            cls = re.search(r'<i class="([^"]*' + re.escape(icon) + r'[^"]*)"', c)
            return {"on": bool(cls and "text-success" in cls.group(1) or cls and "text-danger" in cls.group(1)),
                    "title": i.group(1) if i else ""}

        rows.append({
            "name": clean(m.group(2)) if m else "",
            "rl_path": m.group(1) if m else "",
            "group": clean(g.group(2)) if g else "",
            "group_slug": html.unescape(g.group(1)) if g else "",
            "discovered": disc.group(1) if disc else "",
            "attack_est": att.group(1) if att else "",
            "desc_short": clean(desc.group(1)) if desc else "",
            "logo": logo.group(1) if logo else "",
            "website": web.group(1) if web else "",
            "sector": clean(sector.group(1)) if sector else "Not Found",
            "infostealer": infostealer,
            "icons": {
                "website": flag("fa-globe-americas"),
                "infostealer": {"on": bool(infostealer), "title": "Infostealer info available" if infostealer else "No infostealer info"},
                "screenshot": flag("fa-camera"),
                "ransom": flag("fa-dollar-sign"),
                "leak": flag("fa-database"),
                "duplicate": flag("fa-copy"),
                "press": flag("fa-newspaper"),
                "update": flag("fa-pen-to-square"),
            },
        })
    return {"title": title, "csirt": clean(csirt.group(1)) if csirt else "", "top_groups": top, "victims": rows}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def merge_api(data, api):
    idx = {}
    for a in api:
        idx.setdefault((norm(a["post_title"]), norm(a["group_name"])), a)
    for v in data["victims"]:
        a = idx.get((norm(v["name"]), norm(v["group_slug"]))) or idx.get((norm(v["name"]), norm(v["group"])))
        v["desc_full"] = (a or {}).get("description") or ""
        v["published"] = ((a or {}).get("published") or "")[:10]
        v["data_size"] = (a or {}).get("data_size")
        v["ransom"] = (a or {}).get("ransom")
        if not v["website"] and a and a.get("website"):
            v["website"] = a["website"]
        v["in_api"] = bool(a)
    return data


if __name__ == "__main__":
    page = open(sys.argv[1], encoding="utf-8", errors="replace").read()
    api = json.load(open(sys.argv[2], encoding="utf-8"))
    out = merge_api(parse(page), api)
    for i, v in enumerate(out["victims"]):
        v["id"] = i + 1
    json.dump(out, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(out["victims"]), "victims;", sum(v["in_api"] for v in out["victims"]), "matched API")
