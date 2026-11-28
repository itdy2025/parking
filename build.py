#!/usr/bin/env python3
"""
무료주차찾기 — 정적 사이트 생성 스크립트

    python3 build.py                 # 전체 생성
    python3 build.py --only gyeonggi-ansan   # 특정 지역 페이지만 다시 생성

입력  data/parking.json   (scripts/collect.py 가 만든 정제 데이터)
      data/regions.json   (시·도 / 시·군·구 집계)
출력  index.html, regions.html, regions/*.html, guide*.html, guide/*.html
      about.html, contact.html, privacy.html, 404.html
      sitemap.xml, robots.txt, ads.txt, .nojekyll, README.md
      static/search-index.json   (메인 페이지 전국 검색용 경량 색인)
"""
import argparse
import json
import os
import re
import shutil
from urllib.parse import quote
from datetime import datetime, timedelta, timezone
from html import escape as _esc

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
OUT_REGIONS = os.path.join(ROOT, "regions")
OUT_GUIDE = os.path.join(ROOT, "guide")
STATIC = os.path.join(ROOT, "static")

# 실제 도메인을 연결하면 이 값만 바꾸면 됩니다. (끝에 / 없이)
# GitHub Pages 프로젝트 페이지: https://itdy2025.github.io/parking — 모든 내부 링크는 상대경로라
# 이 서브경로 아래에서도 그대로 동작합니다.
SITE_URL = "https://itdy2025.github.io/parking"
SITE_NAME = "무료주차찾기"
SITE_TAGLINE = "전국 무료 공영주차장 안내"
CONTACT_EMAIL = "itdy2025@naver.com"
ADSENSE_CLIENT = ""          # 승인 후 "ca-pub-0000000000000000" 형태로 채웁니다.
BUILD_DATE = "2026-11-29"
KST = timezone(timedelta(hours=9))

SIDO_META = {
    "서울": ("서울특별시", "seoul"), "부산": ("부산광역시", "busan"), "대구": ("대구광역시", "daegu"),
    "인천": ("인천광역시", "incheon"), "광주": ("광주광역시", "gwangju"), "대전": ("대전광역시", "daejeon"),
    "울산": ("울산광역시", "ulsan"), "세종": ("세종특별자치시", "sejong"), "경기": ("경기도", "gyeonggi"),
    "강원": ("강원특별자치도", "gangwon"), "충북": ("충청북도", "chungbuk"), "충남": ("충청남도", "chungnam"),
    "전북": ("전북특별자치도", "jeonbuk"), "전남": ("전라남도", "jeonnam"), "경북": ("경상북도", "gyeongbuk"),
    "경남": ("경상남도", "gyeongnam"), "제주": ("제주특별자치도", "jeju"),
}

# ---------------------------------------------------------------- 포맷 유틸
def esc(s):
    return _esc("" if s is None else str(s), quote=True)


def n(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def comma(v):
    return "{:,}".format(n(v))


def rel_prefix(depth):
    return "" if depth == 0 else "../"


def iso_now():
    return datetime.now(KST).strftime("%Y-%m-%d")


def url_for(path):
    return SITE_URL + ("/" + path.lstrip("/") if path else "/")


def json_ld(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return raw.replace("</", "<\\/")


def hours_text(pair):
    if not pair:
        return ""
    o, c = pair
    if not o or not c or o == c:
        return "확인 필요"
    if o in ("00:00", "00:01") and c in ("23:59", "24:00"):
        return "24시간"
    return "%s–%s" % (o, c)


def day_label(day):
    return {"weekday": "평일", "sat": "토요일", "holiday": "공휴일"}[day]


def hours_attr(lot):
    h = lot["hours"]
    def one(k):
        p = h.get(k)
        return "%s-%s" % (p[0], p[1]) if p else ""
    return "|".join([one("weekday"), one("sat"), one("holiday")])


def days_attr(lot):
    return ",".join(lot["days"])


def badges(lot, with_region=False):
    out = ['<span class="badge mint">무료</span>']
    if lot["open24"]:
        out.append('<span class="badge mint">24시간</span>')
    elif lot["night"]:
        out.append('<span class="badge amber">야간 개방</span>')
    if lot["type"]:
        out.append('<span class="badge">%s</span>' % esc(lot["type"]))
    if lot["no_enforce"]:
        out.append('<span class="badge gray">단속 미시행</span>')
    if lot["disabled"]:
        out.append('<span class="badge gray">장애인 구역</span>')
    if with_region:
        out.append('<span class="badge gray">%s %s</span>' % (esc(lot["sido"]), esc(lot["sigungu"])))
    return "".join(out)


def map_links(lot):
    q = lot["name"] + " " + lot["addr"]
    from urllib.parse import quote
    naver = "https://map.naver.com/p/search/" + quote(q)
    kakao = "https://map.kakao.com/link/search/" + quote(q)
    return naver, kakao


def lot_card(lot, depth=1):
    naver, kakao = map_links(lot)
    h = lot["hours"]
    hours_rows = []
    for key in ("weekday", "sat", "holiday"):
        pair = h.get(key)
        txt = hours_text(pair) if pair else ""
        off = "" if txt else " off"
        hours_rows.append('<div><dt>%s</dt><dd class="%s">%s</dd></div>'
                          % (day_label(key), off.strip(), esc(txt or "미운영")))
    tel = ""
    if lot["phone"] and re.match(r"^[0-9\-() ]{7,}$", lot["phone"]):
        tel = '<a class="btn tel" href="tel:%s">전화 %s</a>' % (re.sub(r"[^0-9+]", "", lot["phone"]), esc(lot["phone"]))
    meta = ['<span>주차면 <b>%s면</b></span>' % (comma(lot["spaces"]) if lot["spaces"] else "미기재")]
    if lot["inst"]:
        meta.append("<span>관리 %s</span>" % esc(lot["inst"]))
    meta.append("<span>%s</span>" % ("단속 미시행" if lot["no_enforce"] else ("단속 " + esc(lot["enforce"]) if lot["enforce"] else "단속 정보 없음")))
    return """<article class="lot" id="lot-{id}" data-id="{id}">
  <div class="lot-top">
    <div>
      <h3>{name}</h3>
      <div class="badges">{badges}</div>
    </div>
    <span class="status status-slot" data-days="{days}" data-h="{hours}">운영시간 확인</span>
  </div>
  <p class="addr">{addr}</p>
  <div class="lot-meta">{meta}</div>
  <dl class="hours">{hours_rows}</dl>
  <div class="lot-actions">
    <a class="btn primary" target="_blank" rel="noopener nofollow" href="{naver}">네이버지도</a>
    <a class="btn" target="_blank" rel="noopener nofollow" href="{kakao}">카카오맵</a>
    {tel}
  </div>
</article>""".format(
        id=lot["id"], name=esc(lot["name"]), badges=badges(lot), days=esc(days_attr(lot)),
        hours=esc(hours_attr(lot)), addr=esc(lot["addr"]), meta="".join(meta),
        hours_rows="".join(hours_rows), naver=esc(naver), kakao=esc(kakao), tel=tel)


def compact_lot(lot):
    return {
        "i": lot["id"], "n": lot["name"], "a": lot["addr"], "t": lot["type"], "s": lot["spaces"],
        "d": lot["days"], "w": {"weekday": lot["hours"].get("weekday"), "sat": lot["hours"].get("sat"),
                                "holiday": lot["hours"].get("holiday")},
        "p": lot["phone"], "m": lot["inst"], "e": lot["enforce"], "g": lot["disabled"],
        "y": lot.get("lat"), "x": lot.get("lng"), "o": lot["open24"], "ni": lot["night"],
        "ne": lot["no_enforce"],
    }


def ad_slot(kind="top"):
    label = {"top": "상단", "middle": "본문 중간", "bottom": "하단"}.get(kind, "광고")
    return ('<div class="ad-slot%s" role="complementary" aria-label="광고 영역">'
            '<span>광고</span><small>%s 광고 영역</small></div>'
            % (" tall" if kind == "top" else "", label))


# ---------------------------------------------------------------- 페이지 뼈대
def head(title, desc, path, depth=0, extra="", jsonld=None, og_type="website", keywords=""):
    prefix = rel_prefix(depth)
    icon = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
            "%3Crect width='32' height='32' rx='9' fill='%230d3a52'/%3E"
            "%3Cpath d='M11 8h6.6c3.3 0 5.4 1.9 5.4 4.9 0 3.1-2.2 5-5.6 5H14v5.3h-3V8zm3 2.7v4.5h3.2c1.7 0 2.7-.9 2.7-2.3s-1-2.2-2.7-2.2H14z' fill='%237ee0cd'/%3E%3C/svg%3E")
    ads = ""
    if ADSENSE_CLIENT:
        ads = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
               '?client=%s" crossorigin="anonymous"></script>\n' % ADSENSE_CLIENT)
    else:
        ads = ("<!-- 애드센스 승인 후 아래 주석을 풀고 data-ad-client / 슬롯 ID 를 채웁니다.\n"
               "<script async src=\"https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-XXXXXXXXXXXXXXXX\"\n"
               "        crossorigin=\"anonymous\"></script> -->\n")
    ld = ""
    if jsonld:
        ld = '<script type="application/ld+json">%s</script>\n' % json_ld(jsonld)
    kw = ('<meta name="keywords" content="%s">\n' % esc(keywords)) if keywords else ""
    return """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
{kw}<meta name="robots" content="index,follow">
<meta name="author" content="{site}">
<link rel="canonical" href="{canon}">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="{site}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{canon}">
<meta property="og:locale" content="ko_KR">
<meta name="twitter:card" content="summary">
<meta name="theme-color" content="#0d3a52">
<link rel="icon" href="{icon}">
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="{prefix}static/style.css">
{ads}{extra}{ld}</head>
<body>
<a class="sr-only" href="#main">본문으로 바로 가기</a>
<header class="site-header">
  <div class="wrap">
    <a class="brand" href="{prefix}index.html">
      <span class="brand-mark" aria-hidden="true">P</span>
      <span class="brand-name">{site}</span>
      <span class="brand-sub">· {tagline}</span>
    </a>
    <nav class="site-nav" aria-label="주요 메뉴">
      <a href="{prefix}index.html#search">주차장 찾기</a>
      <a href="{prefix}regions.html">지역별</a>
      <a href="{prefix}guide.html">이용 안내</a>
      <a href="{prefix}about.html">소개</a>
    </nav>
  </div>
</header>
<main id="main">
""".format(title=esc(title), desc=esc(desc), kw=kw, site=SITE_NAME, tagline=SITE_TAGLINE,
           canon=url_for(path), og_type=og_type, icon=icon, prefix=prefix, ads=ads, extra=extra, ld=ld)


def foot(depth=0, meta=None):
    prefix = rel_prefix(depth)
    ref = ""
    if meta:
        ref = '<p>자료: 공공데이터포털 「전국주차장정보표준데이터」(지방자치단체 제공) · 기준 %s</p>' % esc(meta.get("reference_month", "2026년 11월"))
    return """</main>
<footer class="site-footer">
  <div class="wrap footer-grid">
    <div>
      <p><strong>{site}</strong> — {tagline}</p>
      {ref}
      <p>요금·운영시간은 지자체가 등록한 기준일자 시점의 값입니다. 방문 전 현장 안내를 확인하세요.</p>
    </div>
    <div>
      <p><strong>안내</strong></p>
      <p><a href="{prefix}about.html">사이트 소개·데이터 출처</a></p>
      <p><a href="{prefix}guide.html">이용 안내</a></p>
      <p><a href="{prefix}contact.html">문의·정보 수정 요청</a></p>
      <p><a href="{prefix}privacy.html">개인정보처리방침</a></p>
    </div>
    <div>
      <p><strong>문의</strong></p>
      <p><a href="mailto:{mail}">{mail}</a></p>
      <p>운영: {site}</p>
      <p>© 2026 {site}</p>
    </div>
  </div>
</footer>
<script src="{prefix}static/app.js" defer></script>
</body>
</html>
""".format(site=SITE_NAME, tagline=SITE_TAGLINE, ref=ref, prefix=prefix, mail=CONTACT_EMAIL)


def breadcrumb(items, depth=0):
    """items: [(label, href or None)]"""
    prefix = rel_prefix(depth)
    parts = []
    for i, (label, href) in enumerate(items):
        if href is None:
            parts.append('<span aria-current="page">%s</span>' % esc(label) if i == len(items) - 1 else esc(label))
        else:
            target = href if href.startswith("http") else prefix + href
            parts.append('<a href="%s">%s</a>' % (esc(target), esc(label)))
    return '<nav class="breadcrumb" aria-label="위치">%s</nav>' % '<span>›</span>'.join(parts)


# ---------------------------------------------------------------- 데이터 로드
def load():
    with open(os.path.join(DATA, "parking.json"), encoding="utf-8") as f:
        bundle = json.load(f)
    with open(os.path.join(DATA, "regions.json"), encoding="utf-8") as f:
        regions = json.load(f)
    return bundle["meta"], bundle["lots"], bundle.get("partial", []), regions


def group_by_region(lots, regions):
    """slug → (sido, sigungu, [lots])"""
    by_region = {}
    for s in regions:
        for g in s["sigungu"]:
            by_region[g["slug"]] = {"sido": s["sido"], "sido_full": s["full"],
                                    "sido_slug": s["slug"], "sigungu": g["name"],
                                    "count": g["count"], "spaces": g["spaces"], "lots": []}
    for lot in lots:
        mg = SIDO_META[lot["sido"]]
        tail = "-".join(token_slug(t) for t in lot["sigungu"].split())
        slug = mg[1] + "-" + tail
        if slug in by_region:
            by_region[slug]["lots"].append(lot)
    return by_region


def region_slug(sido, sigungu):
    return SIDO_META[sido][1] + "-" + "-".join(token_slug(t) for t in sigungu.split())


# collect.py 와 같은 로마자 규칙
_INITIAL = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
_VOWEL = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi", "yu", "eu", "ui", "i"]
_FINAL = ["", "k", "k", "ks", "n", "nj", "nh", "t", "l", "lk", "lm", "lb", "ls", "lt", "lp", "lh",
          "m", "p", "ps", "t", "t", "ng", "t", "t", "k", "t", "p", "h"]


def romanize(text):
    out = []
    for ch in text:
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            idx = code - 0xAC00
            out.append(_INITIAL[idx // 588] + _VOWEL[(idx % 588) // 28] + _FINAL[idx % 28])
        elif ch.isalnum():
            out.append(ch.lower())
        else:
            out.append("-")
    return re.sub(r"-+", "-", "".join(out)).strip("-")


def token_slug(token):
    if token.endswith("시") and len(token) > 1:
        return romanize(token[:-1])
    if token.endswith("군") and len(token) > 1:
        return romanize(token[:-1]) + "-gun"
    if token.endswith("구") and len(token) > 1:
        return romanize(token[:-1]) + "-gu"
    return romanize(token)


def top_lots(lots, limit=3):
    return sorted(lots, key=lambda x: (-x["spaces"], x["name"]))[:limit]


def type_phrase(tc):
    parts = []
    for k in ("노외", "노상", "부설"):
        if tc.get(k):
            parts.append("%s %s곳" % (k, comma(tc[k])))
    return "·".join(parts) if parts else "유형 미기재"


def type_counts(lots):
    return {t: sum(1 for x in lots if x["type"] == t) for t in ("노외", "노상", "부설")}


def map_panel(sido, sg, lots):
    """지역 페이지 상단 전체 지도 패널 (좌표가 있는 주차장만 핀 표시)."""
    mapped = [x for x in lots if x.get("lat") and x.get("lng")]
    if not mapped:
        return ""
    open24 = sum(1 for x in mapped if x["open24"])
    day = len(mapped) - open24
    return """<div class="map-panel" id="map-panel">
    <div class="map-head">
      <div class="map-head-text">
        <h2>지도에서 한눈에 보기</h2>
        <p>핀을 누르면 주차장 이름·주차면 수·운영시간과 길찾기 링크가 바로 뜹니다. <b id="map-visible">{n}</b>곳 표시 중</p>
      </div>
      <div class="map-legend" aria-label="지도 범위">
        <span><i class="pin-key pin-24" aria-hidden="true">24</i>24시간 개방 <b>{open24}</b></span>
        <span><i class="pin-key pin-day" aria-hidden="true">P</i>시간제 운영 <b>{day}</b></span>
        <span class="map-btns" id="map-btns"></span>
      </div>
    </div>
    <div id="map" role="application" aria-label="{aria}"></div>
    <noscript><p class="map-noscript">지도를 보려면 브라우저에서 자바스크립트를 켜 주세요. 아래 목록에서 주소와 네이버지도·카카오맵 링크를 확인할 수 있습니다.</p></noscript>
    <p class="map-foot"><span id="map-note">지도는 확대·축소 단추로 조정하고, 핀을 누르면 주차장 정보가 열립니다.</span><span>지도 &copy; OpenStreetMap contributors</span></p>
  </div>
""".format(n=comma(len(mapped)), open24=comma(open24), day=comma(day),
           aria=esc("%s %s 무료 공영주차장 지도" % (sido, sg)))


def faq_block(items, with_schema=True):
    html = []
    for q, a in items:
        html.append('<details class="faq"><summary>%s</summary><p>%s</p></details>' % (esc(q), a))
    schema = None
    if with_schema:
        schema = {
            "@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q,
                             "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", a)}}
                            for q, a in items],
        }
    return "".join(html), schema


# ================================================================ 메인
CHIPS_INDEX = [
    ("all", "전체"), ("24", "24시간 개방"), ("night", "야간에도 개방"),
    ("weekend", "주말·공휴일"), ("road", "노상"), ("off", "노외"),
]


def build_index(meta, lots, partial, regions):
    c = meta["counts"]
    total = c["kept_free_public"]
    sido_opts = ['<option value="">전체 시·도</option>']
    for s in regions:
        sido_opts.append('<option value="%s">%s (%s곳)</option>'
                         % (esc(s["sido"]), esc(s["sido"]), comma(s["count"])))
    chips = []
    for key, label in CHIPS_INDEX:
        pressed = ' aria-pressed="true"' if key == "all" else ' aria-pressed="false"'
        chips.append('<button type="button" class="chip" data-filter="%s"%s><span class="dot"></span>%s</button>'
                     % (key, pressed, esc(label)))

    # 인기 지역: 주차장 많은 시·군·구
    all_sg = []
    for s in regions:
        for g in s["sigungu"]:
            all_sg.append((g["count"], g["name"], s["sido"], g["slug"], g["spaces"]))
    all_sg.sort(reverse=True)
    popular = all_sg[:10]
    pop_cards = "".join(
        '<a class="region-card" href="regions/%s.html"><em>%s %s</em><span>%s곳</span></a>'
        % (esc(slug), esc(sido), esc(name), comma(cnt)) for cnt, name, sido, slug, _ in popular)

    sido_cards = "".join(
        '<a class="region-card" href="regions/%s.html"><em>%s</em><span>%s곳</span></a>'
        % (esc(s["slug"]), esc(s["sido"]), comma(s["count"])) for s in regions)

    guide_cards = "".join(
        '<a class="region-card" href="%s"><em>%s</em><span>읽기</span></a>' % (href, esc(title))
        for title, href in [
            ("노상·노외·부설, 무엇이 다른가요", "guide/public-parking-types.html"),
            ("야간·주말 무료 주차장 찾는 법", "guide/night-weekend-free.html"),
            ("주차 전에 확인할 다섯 가지", "guide/check-before-park.html"),
            ("이 사이트의 데이터는 어디서 오나요", "about.html"),
        ])

    faqs = [
        ("무료 공영주차장은 몇 곳인가요?",
         "공공데이터포털 전국주차장정보표준데이터에서 주차장구분이 공영이고 요금정보가 무료인 주차장은 %s곳입니다. "
         "주차면은 모두 %s면이고, 17개 시·도 %d개 시·군·구에 걸쳐 있습니다." % (comma(total), comma(c["total_spaces"]), c["sigungu"])),
        ("이 목록의 주차장은 정말 무료인가요?",
         "지자체가 표준데이터에 요금정보를 '무료'로 등록한 주차장만 모았습니다. 다만 등록 기준일자가 지자체마다 달라 "
         "(%s ~ %s), 이후 요금이 바뀌었거나 행사·공사로 임시 유료 운영하는 경우가 있을 수 있습니다. "
         "방문 전에 현장 안내판이나 관리기관에 확인하세요." % (meta["reference_date_range"][0], meta["reference_date_range"][1])),
        ("24시간 개방이라고 되어 있는데 실제로도 그런가요?",
         "24시간은 지자체가 평일·토요일·공휴일 운영시간을 00:00~23:59로 등록한 경우를 말합니다. "
         "이 사이트에서는 %s곳이 24시간 개방으로 등록되어 있습니다. 다만 입력값이 기본값으로 채워진 경우가 있어 "
         "야간에 출입문이 닫히거나 정해진 시간에만 개방하는 곳도 있으니 늦은 시간 이용 전에는 전화로 확인하는 편이 안전합니다." % comma(c["open24"])),
        ("주차 단속이나 견인이 걱정됩니다.",
         "공영주차장이라도 주차 구획 밖 주차, 장기 방치, 소방시설 앞 주차는 견인·과태료 대상이 될 수 있습니다. "
         "표준데이터의 단속 여부는 %s곳이 '미시행'으로 등록되어 있지만, 이는 주차장 안에서의 단속 시행 여부를 뜻하고 "
         "주변 도로의 불법주정차 단속과는 별개입니다." % comma(c["no_enforce"])),
        ("목록에 없는 무료 주차장도 있나요?",
         "있습니다. 이 사이트는 지자체가 공공데이터포털에 등록한 자료만 사용합니다. 아직 등록되지 않았거나 "
         "민영·사설 무료 주차장, 건물 부설로 개방 중인 곳은 빠져 있을 수 있습니다. "
         "목록에 없다고 해서 무료 주차장이 없는 것은 아닙니다."),
        ("주말이나 공휴일에 무료로 주차할 수 있는 곳이 있나요?",
         "토요일이나 공휴일에도 운영하는 무료 공영주차장이 %s곳입니다. 요금 정보가 '무료'이므로 요일과 관계없이 "
         "무료이지만, 공휴일 무료 주차장은 평일과 운영시간이 다를 수 있습니다. 지역 페이지의 지도에서 위치를 확인하고 "
         "각 카드의 공휴일 운영시간을 함께 보세요." % comma(c["weekend"])),
        ("동네 무료 공영주차장이 어디 있는지 어떻게 알 수 있나요?",
         "시·도와 시·군·구를 골라 지역 페이지를 열면 위쪽 전체 지도에 그 지역 무료 공영주차장이 핀으로 표시됩니다. "
         "핀을 누르면 주차장 이름·주차면 수·운영시간과 네이버지도·카카오맵 길찾기 링크가 열리고, 목록에서 "
         "'내 위치에서 가까운 순'으로 정렬하면 지금 있는 곳 가까운 동네 무료 공영주차장부터 볼 수 있습니다."),
    ]
    faq_html, faq_schema = faq_block(faqs)

    jsonld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "name": SITE_NAME, "url": SITE_URL + "/", "inLanguage": "ko",
         "description": "전국 무료 공영주차장 %s곳의 위치·운영시간·주차면 수를 시·군·구별로 안내합니다." % comma(total)},
        {"@type": "Dataset", "name": "전국 무료 공영주차장 목록",
         "description": "공공데이터포털 전국주차장정보표준데이터에서 공영·무료 주차장만 추려 시·도·시·군·구별 위치와 운영시간·주차면 수로 정리한 전국 무료 공영주차장 목록",
         "url": SITE_URL + "/about.html", "license": "https://www.data.go.kr/ugs/selectPortalPolicyView.do",
         "creator": {"@type": "Organization", "name": SITE_NAME},
         "keywords": ["무료 공영주차장", "24시간 무료 주차장", "야간 무료 개방 주차장",
                      "주말 무료 주차장", "공휴일 무료 주차장", "동네 무료 공영주차장 위치"],
         "spatialCoverage": "대한민국", "temporalCoverage": "2026",
         "isAccessibleForFree": True,
         "distribution": {"@type": "DataDownload", "encodingFormat": "text/csv",
                          "contentUrl": SITE_URL + "/data/parking.csv"}},
        faq_schema,
    ]}

    body = """
<section class="hero">
  <div class="wrap">
    <span class="hero-eyebrow">공공데이터 기준 · {ref}</span>
    <h1>전국 <em>무료 공영주차장</em><br>{total}곳, 지역과 시간으로 찾기</h1>
    <p class="lead">지자체가 공공데이터포털에 등록한 전국 주차장 자료에서 <b>요금이 무료인 공영주차장만</b> 모았습니다.
      시·군·구별 목록과 운영시간, 주차면 수, 지도 링크를 한 화면에서 확인하세요.
      24시간 무료 주차장, 야간 무료 개방 주차장, 주말·공휴일 무료 주차장까지 조건별로 골라 볼 수 있습니다.</p>
    <div class="hero-stats">
      <div class="stat"><b>{total}곳</b><span>무료 공영주차장</span></div>
      <div class="stat"><b>{spaces}면</b><span>주차면 합계</span></div>
      <div class="stat"><b>{open24}곳</b><span>24시간 개방 등록</span></div>
      <div class="stat"><b>{sg}개</b><span>시·군·구</span></div>
    </div>
    <p class="hero-note">기준 {ref} · 자료에 등록된 값이며 현장 상황과 다를 수 있습니다.</p>
  </div>
</section>

<section class="search-panel" id="search">
  <div class="wrap">
    <form class="search-card" id="search-form" role="search" onsubmit="return false">
      <div class="search-grid">
        <div class="field"><label for="sido">시·도</label>
          <select id="sido">{sido_opts}</select></div>
        <div class="field"><label for="sigungu">시·군·구</label>
          <select id="sigungu"><option value="">시·도를 먼저 선택</option></select></div>
        <div class="field field-wide"><label for="q">주차장명·주소 검색</label>
          <input type="search" id="q" placeholder="예: 안산, 초지동, 역전주차장" autocomplete="off"></div>
      </div>
      <div class="chips" id="quick-filters">{chips}</div>
      <p class="search-hint">시·도와 시·군·구를 고르면 지역 페이지로 이동합니다. 이름이나 주소를 입력하면 전국에서 찾습니다.</p>
    </form>
  </div>
</section>

<section class="results" id="search-results" hidden>
  <div class="wrap">
    <div class="results-head">
      <h2 id="search-title">검색 결과</h2>
      <p class="results-count" id="search-count" aria-live="polite"></p>
    </div>
    <div class="card-grid" id="search-list"></div>
    <div class="more-row"><button type="button" class="btn" id="search-more" hidden>더 보기</button></div>
    <div class="empty" id="search-empty" hidden>
      <h3>조건에 맞는 주차장이 없습니다</h3>
      <p>지역 이름을 줄이거나 다른 검색어로 다시 시도해 보세요. 아래 지역별 목록에서도 찾을 수 있습니다.</p>
      <a class="btn primary" href="#regions">지역별로 찾기</a>
    </div>
  </div>
</section>

{ad_top}

<section class="region-links" id="regions">
  <div class="wrap">
    <h2>시·도별 무료 공영주차장</h2>
    <p class="sub">17개 시·도 전체 {total}곳. 지역을 누르면 시·군·구 목록과 상세 정보를 볼 수 있습니다.</p>
    <div class="region-grid">{sido_cards}</div>
  </div>
</section>

<section class="region-links">
  <div class="wrap">
    <h2>무료 공영주차장이 많은 지역</h2>
    <p class="sub">등록된 주차장 수 기준입니다.</p>
    <div class="region-grid">{pop_cards}</div>
    <p class="search-hint"><a href="regions.html">전체 시·군·구 목록 보기 →</a></p>
  </div>
</section>

{ad_mid}

<section class="guide" id="guide">
  <div class="wrap">
    <h2>무료 주차, 이렇게 찾으면 놓치지 않습니다</h2>
    <ol class="steps">
      <li><strong>지역을 고릅니다.</strong> 시·도와 시·군·구를 선택하면 그 지역의 무료 공영주차장 목록이 열립니다.</li>
      <li><strong>운영시간과 단속 여부를 봅니다.</strong> 24시간 개방, 야간 개방, 주말·공휴일 운영 여부와 단속 미시행 표시를 확인하세요.</li>
      <li><strong>지도로 위치를 확인합니다.</strong> 각 주차장의 네이버지도·카카오맵 링크로 실제 입구와 주변 도로를 확인합니다.</li>
      <li><strong>현장 안내를 한 번 더 봅니다.</strong> 요금과 운영시간은 바뀔 수 있습니다. 입구 안내판이 가장 정확합니다.</li>
    </ol>
    <h2 style="margin-top:28px">읽어두면 좋은 안내</h2>
    <div class="region-grid">{guide_cards}</div>
  </div>
</section>

<section class="guide">
  <div class="wrap">
    <h2>자주 묻는 질문</h2>
    {faq}
  </div>
</section>

{ad_bottom}
""".format(ref=esc(meta["reference_month"]), total=comma(total), spaces=comma(c["total_spaces"]),
           open24=comma(c["open24"]), sg=c["sigungu"], sido_opts="".join(sido_opts), chips="".join(chips),
           sido_cards=sido_cards, pop_cards=pop_cards, guide_cards=guide_cards, faq=faq_html,
           ad_top=ad_slot("top"), ad_mid=ad_slot("middle"), ad_bottom=ad_slot("bottom"))

    # 시·군·구 선택용 데이터(경량)
    tree = {s["sido"]: [[g["name"], g["slug"], g["count"]] for g in s["sigungu"]] for s in regions}
    extra = ('<script>window.__REGION_TREE__=%s;</script>\n' % json_ld(tree))

    title = "전국 무료 공영주차장 %s곳 — 24시간·야간·주말 무료 주차 지도" % comma(total)
    desc = ("전국 무료 공영주차장 %s곳을 시·도·시·군·구별 지도와 목록으로 정리했습니다. 24시간 무료 주차장 %s곳, "
            "야간·주말·공휴일 무료 개방 여부와 주차면·운영시간, 동네 무료 공영주차장 위치까지 한 번에 확인하세요."
            % (comma(total), comma(c["open24"])))
    html = head(title, desc, "", 0, extra=extra, jsonld=jsonld,
                keywords="무료주차장,공영주차장 무료,무료 공영주차장,24시간 무료 주차장,야간 무료 개방 주차장,주말 무료 주차장,공휴일 무료 주차장,동네 무료 공영주차장 위치,주차장 찾기")
    html += body + foot(0, meta)
    write("index.html", html)
    return total


def build_regions_page(meta, regions):
    total = sum(s["count"] for s in regions)
    blocks = []
    for s in regions:
        links = "".join('<li><a href="regions/%s.html"><span>%s</span><span>%s곳</span></a></li>'
                        % (esc(g["slug"]), esc(g["name"]), comma(g["count"])) for g in s["sigungu"])
        blocks.append("""<section class="guide" style="padding-top:22px">
  <h2><a href="regions/{slug}.html">{sido} 무료 공영주차장</a> <span class="results-count" style="font-weight:600">({n}곳)</span></h2>
  <ul class="sg-list">{links}</ul>
</section>""".format(slug=esc(s["slug"]), sido=esc(s["sido"]), n=comma(s["count"]), links=links))
    jsonld = {"@context": "https://schema.org", "@type": "CollectionPage",
              "name": "지역별 무료 공영주차장", "url": url_for("regions.html"), "inLanguage": "ko",
              "description": "전국 17개 시·도, %d개 시·군·구의 무료 공영주차장 목록" % sum(len(s["sigungu"]) for s in regions)}
    body = """
<div class="wrap">
  {crumb}
  <header class="page-head">
    <h1>지역별 무료 공영주차장</h1>
    <p>전국 17개 시·도, {sg}개 시·군·구의 무료 공영주차장 {total}곳을 정리했습니다. 지역을 고르면 주차장별 주소·운영시간·주차면 수와 지도 링크를 볼 수 있습니다.</p>
    <p class="meta">기준 {ref} · 공공데이터포털 전국주차장정보표준데이터</p>
  </header>
  {ad}
  {blocks}
</div>
""".format(crumb=breadcrumb([("홈", "index.html"), ("지역별", None)]), sg=sum(len(s["sigungu"]) for s in regions),
           total=comma(total), ref=esc(meta["reference_month"]), ad=ad_slot("top"), blocks="".join(blocks))
    html = head("지역별 무료 공영주차장 — 시·도·시·군·구 목록",
                "전국 17개 시·도, %d개 시·군·구 무료 공영주차장 %s곳 목록. 지역별 주소·운영시간·주차면 수 안내."
                % (sum(len(s["sigungu"]) for s in regions), comma(total)), "regions.html", 0, jsonld=jsonld)
    html += body + foot(0, meta)
    write("regions.html", html)


# ================================================================ 시·도 허브
def build_sido(s, lots, meta, prev_reg, next_reg):
    sido = s["sido"]
    full = s["full"]
    cnt = s["count"]
    tc = type_counts(lots)
    no_enforce = sum(1 for x in lots if x["no_enforce"])
    weekend = sum(1 for x in lots if x["weekend"])
    biggest = top_lots(lots, 3)
    big_names = ", ".join(x["name"] for x in biggest)

    sg_items = "".join(
        '<li><a href="%s.html"><span>%s</span><span>%s곳</span></a></li>'
        % (esc(g["slug"]), esc(g["name"]), comma(g["count"])) for g in s["sigungu"])

    top = sorted(lots, key=lambda x: (-x["spaces"], x["name"]))[:12]
    rows = "".join(
        '<tr><td><a href="%s.html?q=%s">%s</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
        % (esc(region_slug(x["sido"], x["sigungu"])), quote(x["name"]), esc(x["name"]),
           esc(x["sigungu"]), esc(x["type"]), comma(x["spaces"]),
           esc(hours_text(x["hours"].get("weekday")) or "미운영")) for x in top)

    faqs = [
        ("%s에는 무료 공영주차장이 몇 곳 있나요?" % full,
         "%s 지역에서 요금이 무료로 등록된 공영주차장은 %s곳입니다. 주차면은 모두 %s면이고, "
         "%d개 시·군·구에 나뉘어 있습니다." % (full, comma(cnt), comma(s["spaces"]), len(s["sigungu"]))),
        ("%s에서 24시간 무료로 주차할 수 있는 곳은 어디인가요?" % sido,
         "24시간 개방으로 등록된 곳은 %s곳입니다. 주차면이 큰 곳으로는 %s 등이 있습니다. "
         "다만 입력값이 기본값인 경우가 있어 늦은 시간 이용 전에는 전화 확인을 권합니다."
         % (comma(s["open24"]), esc(big_names or "자료 없음"))),
        ("%s에서 주말이나 공휴일에도 무료인 곳이 있나요?" % sido,
         "토요일이나 공휴일 운영으로 등록된 곳이 %s곳입니다. 공휴일 운영시간은 평일과 다를 수 있으니 "
         "각 주차장의 공휴일 시간을 확인하세요." % comma(weekend)),
        ("단속은 하나요?",
         "%s 지역 무료 공영주차장 중 %s곳이 단속 '미시행'으로 등록되어 있습니다. 다만 이는 주차장 안에서의 "
         "단속 여부이고, 주차 구획 밖 주차나 소방시설 앞 주차는 별도로 제재될 수 있습니다." % (sido, comma(no_enforce))),
    ]
    faq_html, faq_schema = faq_block(faqs)

    jsonld = {"@context": "https://schema.org", "@graph": [
        {"@type": "CollectionPage", "name": "%s 무료 공영주차장 %s곳" % (full, comma(cnt)),
         "url": url_for("regions/%s.html" % s["slug"]), "inLanguage": "ko",
         "description": "%s 무료 공영주차장 %s곳의 시·군·구별 목록과 운영시간·주차면 수" % (full, comma(cnt))},
        {"@type": "ItemList", "name": "%s 시·군·구" % full, "numberOfItems": len(s["sigungu"]),
         "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": g["name"],
                             "url": url_for("regions/%s.html" % g["slug"])}
                            for i, g in enumerate(s["sigungu"])]},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "홈", "item": SITE_URL + "/"},
            {"@type": "ListItem", "position": 2, "name": "지역별", "item": url_for("regions.html")},
            {"@type": "ListItem", "position": 3, "name": sido, "item": url_for("regions/%s.html" % s["slug"])}]},
        faq_schema,
    ]}

    pager = []
    if prev_reg:
        pager.append('<a class="btn" href="%s.html">← %s</a>' % (esc(prev_reg["slug"]), esc(prev_reg["sido"])))
    if next_reg:
        pager.append('<a class="btn" href="%s.html">%s →</a>' % (esc(next_reg["slug"]), esc(next_reg["sido"])))

    body = """
<div class="wrap">
  {crumb}
  <header class="page-head">
    <h1>{full} 무료 공영주차장 {cnt}곳</h1>
    <p>{full}에서 요금이 무료인 공영주차장은 {cnt}곳, 주차면은 모두 {spaces}면입니다. 이 가운데 24시간 개방으로 등록된 곳이 {open24}곳이고, {type_txt}입니다. 아래에서 시·군·구를 고르면 주차장별 주소와 운영시간을 볼 수 있습니다.</p>
    <p class="meta">기준 {ref} · 자료: 공공데이터포털 전국주차장정보표준데이터 · 방문 전 현장 확인 권장</p>
  </header>
  {ad}
  <div class="results-head"><h2>{full} 시·군·구</h2><p class="results-count">{sg}개 지역 · {cnt}곳</p></div>
  <ul class="sg-list">{sg_items}</ul>

  {ad_mid}
  <div class="results-head"><h2>주차면이 많은 무료 공영주차장</h2><p class="results-count">상위 12곳</p></div>
  <div class="table-wrap"><table>
    <thead><tr><th>주차장</th><th>시·군·구</th><th>유형</th><th>주차면</th><th>평일 운영</th></tr></thead>
    <tbody>{rows}</tbody>
  </table></div>

  <section class="guide"><h2>자주 묻는 질문</h2>{faq}</section>
  <div class="pager">{pager}</div>
  {ad_bottom}
</div>
""".format(crumb=breadcrumb([("홈", "index.html"), ("지역별", "regions.html"), (sido, None)], 1),
           full=esc(full), cnt=comma(cnt), spaces=comma(s["spaces"]), open24=comma(s["open24"]),
           type_txt=type_phrase(tc), ref=esc(meta["reference_month"]),
           ad=ad_slot("top"), ad_mid=ad_slot("middle"), sg=len(s["sigungu"]), sg_items=sg_items, rows=rows, faq=faq_html,
           pager="".join(pager), ad_bottom=ad_slot("bottom"))

    title = "%s 무료 공영주차장 %s곳 — 24시간·야간·주말 무료 주차" % (full, comma(cnt))
    desc = ("%s 무료 공영주차장 %s곳을 시·군·구별로 정리했습니다. 24시간 무료 주차장 %s곳, 주차면 %s면. "
            "주소·운영시간·지도 링크와 주말·공휴일 무료 여부까지 한 번에 확인하세요."
            % (full, comma(cnt), comma(s["open24"]), comma(s["spaces"])))
    html = head(title, desc, "regions/%s.html" % s["slug"], 1, jsonld=jsonld,
                keywords="%s 무료주차장,%s 공영주차장 무료,%s 24시간 무료 주차장,%s 주말 무료 주차" % (sido, sido, sido, sido))
    html += body + foot(1, meta)
    write("regions/%s.html" % s["slug"], html)


# ================================================================ 시·군·구 상세
CHIPS_REGION = [("24", "24시간"), ("night", "야간 개방"), ("weekend", "주말·공휴일"),
                ("road", "노상"), ("off", "노외"), ("etc", "부설")]


def build_region(s, g, lots, partials, meta, prev_reg, next_reg):
    sido, sg = s["sido"], g["name"]
    full_sido = s["full"]
    cnt = len(lots)
    spaces = sum(x["spaces"] for x in lots)
    open24 = sum(1 for x in lots if x["open24"])
    night = sum(1 for x in lots if x["night"])
    weekend = sum(1 for x in lots if x["weekend"])
    no_enforce = sum(1 for x in lots if x["no_enforce"])
    tc = type_counts(lots)
    biggest = top_lots(lots, 2)
    night_top = top_lots([x for x in lots if x["open24"]], 2)
    map_html = map_panel(sido, sg, lots)

    lead = ("%s %s에서 요금이 무료인 공영주차장은 %s곳, 주차면은 모두 %s면입니다. "
            "24시간 개방으로 등록된 곳이 %s곳, 밤 10시 이후까지 여는 곳이 %s곳이고 %s입니다. " % (
                sido, sg, comma(cnt), comma(spaces), comma(open24), comma(night), type_phrase(tc)))
    if map_html:
        lead += "아래 지도에서 동네 무료 공영주차장 위치를 한눈에 확인하고, 카드에서 주말·공휴일 무료 여부와 운영시간을 보세요."
    else:
        lead += "아래 목록에서 주차장별 주소·운영시간·주차면 수를 확인하세요."

    chips = "".join('<button type="button" class="chip" data-filter="%s" aria-pressed="false">%s</button>'
                    % (k, esc(v)) for k, v in CHIPS_REGION)

    static_cards = "".join(lot_card(x, 1) for x in lots[:40])
    more_hidden = " hidden" if cnt <= 40 else ""

    partial_html = ""
    if partials:
        items = []
        for x in partials[:30]:
            items.append("""<article class="lot">
  <div class="lot-top"><div><h3>{name}</h3><div class="badges"><span class="badge amber">부분 무료</span><span class="badge">{t}</span></div></div></div>
  <p class="addr">{addr}</p>
  <p class="lot-meta" style="color:#84451c;background:#fdf3e4;border:1px solid #f0dccb;border-radius:8px;padding:8px 10px;font-size:12.5px;line-height:1.6">비고: {note}</p>
  <div class="lot-actions"><a class="btn" target="_blank" rel="noopener nofollow" href="{naver}">네이버지도</a><a class="btn" target="_blank" rel="noopener nofollow" href="{kakao}">카카오맵</a></div>
</article>""".format(name=esc(x["name"]), t=esc(x["type"]), addr=esc(x["addr"]),
                     note=esc(x["note"]), naver=esc(map_links(x)[0]), kakao=esc(map_links(x)[1])))
        partial_html = """
  <section class="guide" id="partial">
    <h2>일부 시간만 무료인 곳 (%d곳)</h2>
    <p>요금 정보가 '혼합'으로 등록되어 있고, 비고에 무료 운영 시간이 적힌 주차장입니다. 아래 비고는 지자체가 입력한 원문을 그대로 옮겼습니다. 무료 시간과 할인 조건이 바뀔 수 있으니 이용 전 확인하세요.</p>
    <div class="card-grid">%s</div>
  </section>""" % (len(partials), "".join(items))

    faqs = [
        ("%s %s에서 무료 공영주차장은 몇 곳인가요?" % (sido, sg),
         "%s곳이고 주차면은 %s면입니다. 24시간 개방으로 등록된 곳은 %s곳입니다." % (comma(cnt), comma(spaces), comma(open24))),
        ("24시간 무료로 주차할 수 있는 곳은 어디인가요?",
         "%s곳이 24시간 개방으로 등록되어 있습니다. 그중 주차면이 큰 곳은 %s입니다. "
         "다만 지자체가 운영시간을 일괄로 00:00~23:59로 입력한 경우가 있어, 늦은 밤 이용 전에는 현장 안내나 전화 확인이 안전합니다."
         % (comma(open24), esc(", ".join(x["name"] for x in night_top) or "자료 없음"))),
        ("주말·공휴일에도 무료인가요?",
         "토요일이나 공휴일 운영으로 등록된 곳은 %s곳입니다. 요금 정보가 '무료'이므로 요일과 관계없이 무료지만, "
         "공휴일 무료 주차장은 평일과 운영시간이 다를 수 있습니다. 각 주차장 카드의 공휴일 시간을 확인하세요." % comma(weekend)),
        ("내 동네(집 근처) 무료 공영주차장 위치는 어떻게 찾나요?",
         "이 페이지 위쪽 전체 지도에 %s %s의 무료 공영주차장 %s곳 위치가 핀으로 표시됩니다. 핀을 누르면 주차장 이름·주차면 수·"
         "운영시간과 네이버지도·카카오맵 길찾기 링크가 열립니다. 목록에서 정렬을 '내 위치에서 가까운 순'으로 바꾸면 지금 있는 곳에서 "
         "가까운 동네 무료 공영주차장부터 볼 수 있습니다." % (sido, sg, comma(cnt))),
        ("주차 단속이나 견인은 없나요?",
         "이 지역 무료 공영주차장 %s곳 중 %s곳이 단속 '미시행'으로 등록되어 있습니다. "
         "다만 주차 구획 밖 주차, 소방시설 앞 주차, 장기 방치는 별도로 제재될 수 있고, 주차장 주변 도로의 불법주정차 단속과는 다릅니다."
         % (comma(cnt), comma(no_enforce))),
        ("요금 정보가 현장과 다를 수 있나요?",
         "네. 이 목록은 지자체가 공공데이터포털에 등록한 값을 기준으로 하며, 기준일자는 %s부터 %s까지로 지역마다 다릅니다. "
         "이후 유료로 전환되었거나 행사·공사로 임시 운영하는 경우가 있을 수 있으니 입구 안내판을 확인하세요."
         % (meta["reference_date_range"][0], meta["reference_date_range"][1])),
    ]
    faq_html, faq_schema = faq_block(faqs)

    siblings = [x for x in s["sigungu"] if x["slug"] != g["slug"]]
    nearby = "".join('<li><a href="%s.html"><span>%s</span><span>%s곳</span></a></li>'
                     % (esc(x["slug"]), esc(x["name"]), comma(x["count"])) for x in siblings[:9])

    pager = []
    if prev_reg:
        pager.append('<a class="btn" href="%s.html">← %s</a>' % (esc(prev_reg["slug"]), esc(prev_reg["label"])))
    if next_reg:
        pager.append('<a class="btn" href="%s.html">%s →</a>' % (esc(next_reg["slug"]), esc(next_reg["label"])))

    data = {"slug": g["slug"], "label": "%s %s" % (sido, sg), "count": cnt,
            "lots": [compact_lot(x) for x in lots]}
    data_json = json_ld(data)

    item_list = [{"@type": "ListItem", "position": i + 1, "item": {
        "@type": "ParkingFacility", "name": x["name"],
        "address": {"@type": "PostalAddress", "streetAddress": x["addr"], "addressCountry": "KR"},
        **({"geo": {"@type": "GeoCoordinates", "latitude": x["lat"], "longitude": x["lng"]}}
           if "lat" in x else {}),
        **({"telephone": x["phone"]} if x["phone"] else {}),
    }} for i, x in enumerate(sorted(lots, key=lambda z: (-z["spaces"], z["name"]))[:25])]

    jsonld = {"@context": "https://schema.org", "@graph": [
        {"@type": "CollectionPage", "name": "%s %s 무료 공영주차장 %s곳" % (sido, sg, comma(cnt)),
         "url": url_for("regions/%s.html" % g["slug"]), "inLanguage": "ko",
         "description": "%s %s 무료 공영주차장 %s곳의 지도 위치·주소·운영시간·주차면 수" % (sido, sg, comma(cnt))},
        {"@type": "ItemList", "name": "%s %s 무료 공영주차장" % (sido, sg), "numberOfItems": len(item_list),
         "itemListElement": item_list},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "홈", "item": SITE_URL + "/"},
            {"@type": "ListItem", "position": 2, "name": sido, "item": url_for("regions/%s.html" % s["slug"])},
            {"@type": "ListItem", "position": 3, "name": sg, "item": url_for("regions/%s.html" % g["slug"])}]},
        faq_schema,
    ]}

    body = """
<div class="wrap">
  {crumb}
  <header class="page-head">
    <h1>{sido} {sg} 무료 공영주차장 {cnt}곳</h1>
    <p>{lead}</p>
    <p class="meta">기준 {ref} · 자료: 공공데이터포털 전국주차장정보표준데이터 · 방문 전 현장 확인 권장</p>
  </header>
  {ad_top}
  {map}
  <div class="toolbar">
    <div class="grow"><input type="search" id="region-q" placeholder="{sg} 주차장명·주소로 찾기" autocomplete="off" aria-label="이 지역에서 검색"></div>
    <select id="region-sort" aria-label="정렬">
      <option value="size">주차면 많은 순</option>
      <option value="name">이름 순</option>
      <option value="near">내 위치에서 가까운 순</option>
    </select>
    <p class="count">총 <b id="region-count">{cnt}</b>곳</p>
  </div>
  <div class="chips" id="region-filters">{chips}</div>
  <div class="results-head"><h2>{sg} 주차장 목록</h2><p class="results-count" id="region-shown">전체 {cnt}곳 중 40곳 표시</p></div>
  <div class="card-grid" id="lot-list">{cards}</div>
  <div class="more-row"><button type="button" class="btn primary" id="region-more"{more_hidden}>더 보기</button></div>
  <div class="empty" id="region-empty" hidden><h3>조건에 맞는 주차장이 없습니다</h3><p>검색어나 필터를 바꿔 보세요.</p></div>
  {partial}
  {ad_mid}
  <section class="guide"><h2>자주 묻는 질문</h2>{faq}</section>
  <section class="guide"><h2>{sido} 다른 지역</h2><ul class="sg-list">{nearby}</ul>
    <p class="search-hint"><a href="{sido_slug}.html">{full_sido} 전체 보기 →</a></p></section>
  <div class="pager">{pager}</div>
  {ad_bottom}
</div>
<script type="application/json" id="region-data">{data}</script>
""".format(crumb=breadcrumb([("홈", "index.html"), (sido, "regions/%s.html" % s["slug"]), (sg, None)], 1),
           sido=esc(sido), sg=esc(sg), cnt=comma(cnt), lead=esc(lead), ref=esc(meta["reference_month"]),
           ad_top=ad_slot("top"), map=map_html, chips=chips, cards=static_cards, more_hidden=more_hidden,
           partial=partial_html, ad_mid=ad_slot("middle"), faq=faq_html, nearby=nearby,
           sido_slug=esc(s["slug"]), full_sido=esc(full_sido), pager="".join(pager),
           ad_bottom=ad_slot("bottom"), data=data_json)

    title = (("%s %s 무료 공영주차장 %s곳 — 지도·운영시간·주차면" if map_html else
              "%s %s 무료 공영주차장 %s곳 — 주소·운영시간·주차면") % (sido, sg, comma(cnt)))
    if map_html:
        desc = ("%s %s 무료 공영주차장 %s곳을 지도에서 한눈에. 24시간 무료 주차장 %s곳의 주차면·운영시간과 "
                "동네 무료 공영주차장 위치, 주말·공휴일 무료 여부를 함께 정리했습니다."
                % (sido, sg, comma(cnt), comma(open24)))
    else:
        desc = ("%s %s 무료 공영주차장 %s곳. 24시간 무료 주차장 %s곳의 주소·주차면·운영시간과 "
                "주말·공휴일 무료 여부, 네이버지도·카카오맵 길찾기 링크를 정리했습니다."
                % (sido, sg, comma(cnt), comma(open24)))
    map_head = ""
    if map_html:
        map_head = ('<link rel="stylesheet" href="../static/leaflet/leaflet.css">\n'
                    '<link rel="stylesheet" href="../static/map.css">\n'
                    '<script src="../static/leaflet/leaflet.js" defer></script>\n'
                    '<script src="../static/map.js" defer></script>\n')
    html = head(title, desc, "regions/%s.html" % g["slug"], 1, extra=map_head, jsonld=jsonld,
                keywords="%s %s 무료주차장,%s 공영주차장 무료,%s 24시간 무료 주차장,%s 야간 무료 개방,동네 무료 공영주차장 위치" % (sido, sg, sg, sg, sg))
    html += body + foot(1, meta)
    write("regions/%s.html" % g["slug"], html)


# ================================================================ 안내 글
def article_page(slug, title, desc, h1, lead, sections, meta, related, keywords=""):
    """sections: [(h2, [문단 또는 ('ul', [항목]) ...])]"""
    body = []
    body.append('<div class="wrap">')
    body.append(breadcrumb([("홈", "index.html"), ("이용 안내", "guide.html"), (h1, None)], 1))
    body.append('<header class="page-head"><h1>%s</h1><p>%s</p><p class="meta">기준 %s · %s</p></header>'
                % (esc(h1), esc(desc), esc(meta["reference_month"]), BUILD_DATE))
    body.append('<div class="prose"><p class="prose-lead">%s</p>' % lead)
    for h2, blocks in sections:
        body.append("<h2>%s</h2>" % esc(h2))
        for b in blocks:
            if isinstance(b, tuple) and b[0] == "ul":
                body.append("<ul>%s</ul>" % "".join("<li>%s</li>" % x for x in b[1]))
            elif isinstance(b, tuple) and b[0] == "ol":
                body.append("<ol>%s</ol>" % "".join("<li>%s</li>" % x for x in b[1]))
            elif isinstance(b, tuple) and b[0] == "table":
                head_row, rows = b[1], b[2]
                body.append('<div class="table-wrap"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
                            % ("".join("<th>%s</th>" % c for c in head_row),
                               "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in r) for r in rows)))
            elif isinstance(b, tuple) and b[0] == "notice":
                body.append('<div class="notice">%s</div>' % b[1])
            else:
                body.append("<p>%s</p>" % b)
    body.append("</div>")
    body.append('<section class="guide"><h2>함께 읽기</h2><ul class="sg-list">%s</ul></section>'
                % "".join('<li><a href="%s"><span>%s</span><span>보기</span></a></li>' % (u, esc(t)) for t, u in related))
    body.append(ad_slot("bottom"))
    body.append("</div>")

    jsonld = {"@context": "https://schema.org", "@graph": [
        {"@type": "Article", "headline": h1, "description": desc, "inLanguage": "ko",
         "url": url_for("guide/%s.html" % slug), "datePublished": BUILD_DATE, "dateModified": BUILD_DATE,
         "author": {"@type": "Organization", "name": SITE_NAME},
         "publisher": {"@type": "Organization", "name": SITE_NAME}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "홈", "item": SITE_URL + "/"},
            {"@type": "ListItem", "position": 2, "name": "이용 안내", "item": url_for("guide.html")},
            {"@type": "ListItem", "position": 3, "name": h1, "item": url_for("guide/%s.html" % slug)}]},
    ]}
    html = head(title, desc, "guide/%s.html" % slug, 1, jsonld=jsonld, og_type="article", keywords=keywords)
    html += "\n".join(body) + foot(1, meta)
    write("guide/%s.html" % slug, html)


def build_guides(meta):
    c = meta["counts"]
    total = comma(c["kept_free_public"])
    tc = c["by_type"]
    total_typed = tc["노외"] + tc["노상"] + tc["부설"]
    pct = lambda v: "%.0f%%" % (v * 100.0 / total_typed)

    article_page(
        "public-parking-types",
        "노상·노외·부설 공영주차장의 차이 — 무료 주차장 고를 때 보는 법",
        "노상·노외·부설 공영주차장이 각각 무엇인지, 무료로 이용할 때 무엇을 확인해야 하는지 정리했습니다.",
        "노상·노외·부설, 무엇이 다른가요",
        "공영주차장이라고 다 같은 주차장이 아닙니다. 도로 위에 그린 노상주차장, 도로 밖에 만든 노외주차장, "
        "건물에 딸린 부설주차장은 관리 주체도 이용 규칙도 다릅니다. 무료 주차장을 찾을 때 이 구분을 알면 "
        "왜 어떤 곳은 밤에만 무료이고, 어떤 곳은 낮에도 무료인지 이해하기 쉬워집니다.",
        [
            ("세 가지 주차장의 차이", [
                '주차장법은 주차장을 설치 위치에 따라 나눕니다. <strong>노상주차장</strong>은 도로의 일부나 도로에 인접한 부지에 설치한 주차장으로, 주로 시내 도로변에 주차선을 그어 만든 곳입니다. ' 
                '<strong>노외주차장</strong>은 도로가 아닌 장소에 설치한 주차장으로, 공터·공원 지하·고가 아래처럼 별도 부지에 만든 곳이 여기에 해당합니다. '
                '<strong>부설주차장</strong>은 건축물이나 시설에 딸려 설치한 주차장입니다.',
                ("table", ["구분", "설치 위치", "무료 공영주차장 예", "무료로 쓸 때 주의할 점"], [
                    ["노상", "도로 위·도로변", "시내 이면도로 주차선", "주차 가능 시간·구간 제한, 도로 단속 대상"],
                    ["노외", "도로 밖 별도 부지", "공터·공원 지하·고가 아래", "출입구 폐쇄 시간, 야간 조명"],
                    ["부설", "건물·시설 부지", "공공청사·체육시설 주차장", "시설 이용자 우선, 개방 시간 제한"],
                ]),
                "이 사이트에 등록된 무료 공영주차장 %s곳을 유형별로 보면 노외가 %s곳(%s), 노상이 %s곳(%s), 부설이 %s곳(%s)입니다. "
                "노외주차장이 가장 많고, 노상주차장도 네 곳 중 한 곳꼴로 적지 않습니다." % (
                    total, comma(tc["노외"]), pct(tc["노외"]), comma(tc["노상"]), pct(tc["노상"]), comma(tc["부설"]), pct(tc["부설"])),
            ]),
            ("노상주차장: 시간과 구간을 꼭 확인하세요", [
                "노상주차장은 도로를 빌려 쓰는 곳이라 무료라 해도 아무 때나 오래 세워둘 수 있는 곳은 아닙니다. "
                "지자체 조례에 따라 주차 가능 시간대가 정해져 있고, 견인지역이나 소방도로 구간은 주차 자체가 금지된 경우도 있습니다. "
                "출근 시간대에는 주차를 막는 '전일제' 구간도 있어, 표지판에 적힌 시간을 그대로 따라야 합니다.",
                "표준데이터의 운영시간은 주차장 자체의 개방 시간입니다. 도로 표지판에 적힌 주차 허용 시간이 이와 다를 수 있으므로, "
                "노상주차장은 도착 후 표지판을 한 번 더 보는 것이 안전합니다.",
            ]),
            ("노외주차장: 규모가 크고 야간 개방이 많은 이유", [
                "노외주차장은 부지가 넓어 주차면이 많은 경우가 많습니다. 주차면 100면이 넘는 큰 무료 주차장은 대부분 노외주차장입니다. "
                "공원이나 체육시설, 공공청사 옆 공터를 무료로 개방하는 경우가 여기에 해당합니다.",
                "다만 노외주차장은 출입구가 하나뿐이거나 밤에 게이트를 닫는 곳도 있습니다. 표준데이터에 24시간으로 등록되어 있어도 "
                "현장에서 출입문이 닫혀 있으면 이용할 수 없으므로, 늦은 시간에는 미리 확인하는 편이 좋습니다.",
            ]),
            ("부설주차장: 건물 이용자가 아니어도 될까?", [
                "부설주차장은 원래 건물 이용자를 위해 만든 주차장입니다. 공공기관이나 공공체육시설의 부설주차장을 일반에 개방하는 경우가 있지만, "
                "관공서 업무 시간에만 열거나 시설 이용자에게 우선권을 주는 곳도 있습니다. 무료로 등록되어 있어도 '누구나 언제든'은 아닐 수 있습니다.",
            ]),
            ("지도에서 한 번 더 확인하기", [
                "목록의 주소는 지번 주소인 경우가 많아 내비게이션 검색이 잘 되지 않을 수 있습니다. 각 주차장의 네이버지도·카카오맵 링크로 "
                "실제 위치와 입구를 확인하고, 큰 주차장은 어느 쪽 출입구가 가까운지도 함께 보세요.",
                'notice:노상주차장은 도로 단속과, 노외·부설주차장은 관리기관의 운영 규칙과 기준이 다릅니다. 무료 표시만 보고 오래 주차했다가 과태료를 받는 일이 없도록 주차장 입구 안내판을 확인하세요.',
            ]),
        ],
        meta,
        [("야간·주말 무료 주차장 찾는 법", "night-weekend-free.html"),
         ("주차 전에 확인할 다섯 가지", "check-before-park.html"),
         ("지역별 무료 공영주차장", "../regions.html")],
        keywords="노상주차장,노외주차장,부설주차장,공영주차장 차이,무료주차장",
    )

    article_page(
        "night-weekend-free",
        "야간·주말 무료 주차장 찾는 법 — 운영요일과 시간 읽기",
        "야간이나 주말에 무료로 쓸 수 있는 공영주차장을 찾는 방법과, 표준데이터의 운영요일·운영시간을 읽는 법을 정리했습니다.",
        "야간·주말 무료 주차장, 이렇게 찾습니다",
        "무료 공영주차장이라도 밤에 문을 닫거나 주말에는 운영하지 않는 곳이 있습니다. '무료'와 '지금 들어갈 수 있음'은 다른 문제입니다. "
        "운영요일과 운영시간을 읽는 법을 익히면 헛걸음을 줄일 수 있습니다.",
        [
            ("운영요일부터 보세요", [
                "표준데이터에는 운영요일이 '평일+토요일+공휴일', '평일+토요일', '평일'처럼 적혀 있습니다. "
                "'평일'만 적힌 곳은 토요일과 공휴일에 문을 닫습니다. 이 사이트에서는 운영요일에 토요일이나 공휴일이 포함된 곳을 "
                "'주말·공휴일' 필터로 골라볼 수 있습니다.",
            ]),
            ("운영시간은 요일별로 다릅니다", [
                "같은 주차장이라도 평일 09:00–18:00, 토요일 09:00–13:00처럼 요일별 시간이 다를 수 있습니다. "
                "목록에서 평일·토요일·공휴일 시간을 각각 보여주는 이유입니다. '미운영'으로 표시된 요일은 그날은 문을 열지 않는다는 뜻입니다.",
                "공휴일은 지자체 조례에 따라 범위가 조금씩 다릅니다. 보통 일요일과 국경일, 설날·추석 연휴를 포함하지만, "
                "임시공휴일이나 지자체가 정한 휴무일까지 반영되지는 않습니다. 연휴에는 현장 안내를 확인하는 편이 좋습니다.",
            ]),
            ("'24시간' 표시를 곧이곧대로 믿지 마세요", [
                "표준데이터에 24시간으로 등록된 곳은 많습니다. 이 사이트 기준으로도 전체의 90%가 넘습니다. "
                "그런데 지자체 담당자가 운영시간을 일괄로 00:00–23:59로 입력한 경우가 있어, 실제로는 야간에 출입문을 잠그는 곳도 있습니다.",
                "늦은 밤이나 새벽에 이용할 계획이라면, 24시간 표시가 있어도 전화로 한 번 확인하는 것이 가장 확실합니다. "
                "특히 공원·체육시설 부설 주차장은 시설 운영 시간에 맞춰 닫는 경우가 많습니다.",
            ]),
            ("이 사이트에서 야간·주말 주차장 고르기", [
                ("ol", [
                    "지역 페이지에서 <strong>야간 개방</strong> 필터를 켭니다. 밤 10시 이후까지 운영하는 곳만 남습니다.",
                    "<strong>주말·공휴일</strong> 필터로 토요일이나 공휴일에도 여는 곳을 추립니다.",
                    "카드의 평일·토요일·공휴일 시간을 보고 도착 시간이 운영 시간 안에 들어오는지 확인합니다.",
                    "'지금 운영 중' 표시는 오늘 요일 기준으로 계산한 값입니다. 내일 새벽에 갈 계획이라면 그 요일의 시간을 직접 보세요.",
                ]),
            ]),
            ("전화할 때 물어볼 것", [
                ("ul", [
                    "오늘 밤(또는 주말) 몇 시까지 출입할 수 있는지",
                    "무료인지, 정해진 시간 이후에 요금이 붙는지",
                    "출입문이나 게이트가 닫히는 시간이 있는지",
                    "행사·공사로 임시 폐쇄 중인지",
                ]),
                "관리기관 전화번호는 각 주차장 카드에 표시되어 있습니다. 전화번호가 없는 곳은 지자체 주차관리 부서나 120(지자체 대표 상담)으로 문의할 수 있습니다.",
                'notice:무료 개방 시간이 정해진 주차장(예: 평일 18시 이후·주말 무료)은 요금 정보가 <strong>혼합</strong>으로 등록되어 있습니다. 지역 페이지 아래의 “일부 시간만 무료인 곳”에서 비고를 확인하세요.',
            ]),
        ],
        meta,
        [("노상·노외·부설의 차이", "public-parking-types.html"),
         ("주차 전에 확인할 다섯 가지", "check-before-park.html"),
         ("지역별 무료 공영주차장", "../regions.html")],
        keywords="야간 무료 주차장,주말 무료 주차,공휴일 주차,24시간 주차장,공영주차장 운영시간",
    )

    article_page(
        "check-before-park",
        "무료 공영주차장, 주차 전에 확인할 다섯 가지",
        "무료 공영주차장을 이용할 때 놓치기 쉬운 운영시간, 단속·견인, 출입구, 임시 폐쇄, 장기주차 제한을 정리했습니다.",
        "주차 전에 확인할 다섯 가지",
        "무료 주차장에 도착한 뒤에야 '오늘은 문을 닫았다'거나 '견인지역이었다'는 걸 알면 시간을 그대로 잃습니다. "
        "출발 전에 다섯 가지만 확인하면 대부분의 헛걸음을 막을 수 있습니다.",
        [
            ("1. 오늘 운영하는지", [
                "평일만 운영하는 곳, 주말만 운영하는 곳이 있습니다. 목록의 운영요일과 요일별 시간을 확인하세요. "
                "공휴일에는 평일 시간표가 적용되지 않을 수 있습니다.",
            ]),
            ("2. 무료가 맞는지, 언제부터 유료인지", [
                "이 사이트는 요금정보가 '무료'인 곳만 본 목록에 담았습니다. 다만 지자체가 자료를 등록한 뒤 요금이 바뀌었을 수 있습니다. "
                "입구에 요금 안내판이 있다면 그쪽이 우선입니다. 무료 개방 시간이 정해진 곳은 지역 페이지의 '일부 시간만 무료인 곳'에서 확인하세요.",
            ]),
            ("3. 단속·견인 기준은 어떤지", [
                "주차장 안이라도 다음 경우에는 견인이나 과태료 대상이 될 수 있습니다.",
                ("ul", [
                    "주차 구획선 밖 주차, 통로·소방시설 앞 주차",
                    "장애인 전용 구역에 비해당 차량 주차",
                    "며칠씩 이어서 세워두는 장기 주차",
                    "전기차 충전 구역에 일반 차량 주차",
                ]),
                "특히 소방시설 앞과 통로는 어떤 주차장에서든 가장 엄격하게 관리되는 구역입니다.",
            ]),
            ("4. 출입구와 높이 제한", [
                "지하나 건물 부설 주차장은 진입 높이 제한(예: 2.3m)이 있습니다. SUV나 승합차, 루프박스를 단 차량은 미리 확인해야 합니다. "
                "노외주차장도 비포장이거나 경사가 심한 곳이 있어, 지도 링크로 주변 도로 상황을 보는 것이 도움이 됩니다.",
            ]),
            ("5. 임시 폐쇄·공사 공지", [
                "공원 정비, 도로 공사, 축제 행사로 주차장이 며칠씩 닫히는 경우가 있습니다. 표준데이터에는 이런 임시 정보가 없습니다. "
                "가까운 곳이라면 도착 전에 관리기관에 전화하거나, 지도 앱의 최근 리뷰·공지도 참고가 됩니다.",
                'notice:이 사이트의 정보는 지자체가 공공데이터포털에 등록한 <strong>사실 정보</strong>를 그대로 정리한 것입니다. 현장 안내판과 다르면 현장이 우선입니다.',
            ]),
            ("정보가 틀렸을 때", [
                "목록과 현장이 다르면 <a href=\"../contact.html\">문의·정보 수정 요청</a>으로 알려주세요. 주차장 이름, 주소, 현장 안내판 사진을 함께 보내주시면 확인에 도움이 됩니다. "
                "다만 원본 자료는 지자체가 관리하므로, 요금이나 운영시간 변경은 해당 지자체 주차관리 부서에 알리는 것이 가장 빠릅니다.",
            ]),
        ],
        meta,
        [("노상·노외·부설의 차이", "public-parking-types.html"),
         ("야간·주말 무료 주차장 찾는 법", "night-weekend-free.html"),
         ("사이트 소개·데이터 출처", "../about.html")],
        keywords="공영주차장 이용,무료주차장 주의,견인,주차 단속,주차장 확인",
    )

    # 안내 허브
    cards = "".join('<li><a href="%s"><span>%s</span><span>보기</span></a></li>' % (u, esc(t)) for t, u in [
        ("노상·노외·부설, 무엇이 다른가요", "guide/public-parking-types.html"),
        ("야간·주말 무료 주차장 찾는 법", "guide/night-weekend-free.html"),
        ("주차 전에 확인할 다섯 가지", "guide/check-before-park.html"),
    ])
    body = """<div class="wrap">
  {crumb}
  <header class="page-head">
    <h1>이용 안내</h1>
    <p>무료 공영주차장을 찾고 이용할 때 알아두면 좋은 내용을 정리했습니다.</p>
    <p class="meta">기준 {ref} · {build}</p>
  </header>
  {ad}
  <div class="prose">
    <p class="prose-lead">무료 주차장을 찾는 일은 '무료인 곳'을 아는 것에서 끝나지 않습니다. 오늘 문을 여는지, 밤에 들어갈 수 있는지, 어디까지 세워도 되는지를 함께 봐야 합니다. 아래 글에서 확인 순서를 익혀두면 헛걸음이 줄어듭니다.</p>
    <ul class="sg-list">{cards}</ul>
    <h2>빠르게 찾는 순서</h2>
    <ol class="steps">
      <li><strong>지역을 고릅니다.</strong> 메인 페이지에서 시·도와 시·군·구를 선택합니다.</li>
      <li><strong>필터를 켭니다.</strong> 24시간·야간·주말·노상·노외 중 필요한 조건만 남깁니다.</li>
      <li><strong>지도로 확인합니다.</strong> 네이버지도나 카카오맵으로 입구와 주변 도로를 봅니다.</li>
      <li><strong>현장 안내를 봅니다.</strong> 요금·운영시간은 바뀔 수 있으므로 입구 안내판이 가장 정확합니다.</li>
    </ol>
  </div>
  {ad2}
</div>""".format(crumb=breadcrumb([("홈", "index.html"), ("이용 안내", None)]),
           ref=esc(meta["reference_month"]), build=BUILD_DATE, ad=ad_slot("top"), cards=cards, ad2=ad_slot("bottom"))
    jsonld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "이용 안내",
              "url": url_for("guide.html"), "inLanguage": "ko",
              "description": "무료 공영주차장을 찾고 이용하는 방법과 주의할 점"}
    html = head("무료 공영주차장 이용 안내 — 찾는 법과 주의할 점",
                "무료 공영주차장을 찾는 방법, 운영요일·운영시간 읽는 법, 주차 전에 확인할 점을 정리했습니다.",
                "guide.html", 0, jsonld=jsonld)
    html += body + foot(0, meta)
    write("guide.html", html)


# ================================================================ 고정 페이지
def fixed_page(path, title, desc, h1, lead, html_body, meta, depth=0, keywords="", schema_type="WebPage"):
    body = ['<div class="wrap">', breadcrumb([("홈", "index.html"), (h1, None)], depth),
            '<header class="page-head"><h1>%s</h1><p>%s</p><p class="meta">기준 %s · 최종 수정 %s</p></header>'
            % (esc(h1), esc(lead), esc(meta["reference_month"]), BUILD_DATE),
            ad_slot("top"), '<div class="prose">', html_body, '</div>', ad_slot("bottom"), '</div>']
    jsonld = {"@context": "https://schema.org", "@type": schema_type, "name": h1, "description": desc,
              "url": url_for(path), "inLanguage": "ko",
              "publisher": {"@type": "Organization", "name": SITE_NAME}}
    html = head(title, desc, path, depth, jsonld=jsonld, keywords=keywords)
    html += "\n".join(body) + foot(depth, meta)
    write(path, html)


def build_about(meta):
    c = meta["counts"]
    d = c["dropped"]
    body = """
<p class="prose-lead"><strong>{site}</strong>는 전국 지자체가 공공데이터포털에 공개한 주차장 자료에서 <strong>요금이 무료인 공영주차장</strong>만 골라 시·군·구별로 정리한 안내 사이트입니다. 회원가입도, 앱 설치도 필요 없습니다.</p>

<h2>무엇을 담았나요</h2>
<p>공공데이터포털의 「전국주차장정보표준데이터」는 전국 지방자치단체가 주차장법과 표준데이터 규격에 따라 등록한 자료입니다. 수집일({collected}) 기준으로 모두 {source}행이었고, 이 가운데</p>
<ul>
  <li>주차장구분이 <strong>공영</strong>이고</li>
  <li>요금정보가 <strong>무료</strong>인</li>
</ul>
<p>주차장 <strong>{kept}곳</strong>을 골라 담았습니다. 주차면은 모두 {spaces}면입니다. 같은 주차장이 전남·광주 통합 전후 표기로 두 번 들어온 경우 등 중복 {dup}건은 최신 기준일자 자료를 남기고 제외했습니다.</p>
<p>요금정보가 '혼합'·'유료+무료'인 주차장 가운데 비고에 무료 운영 시간이 적힌 <strong>{partial}곳</strong>은 따로 모아 지역 페이지 아래 “일부 시간만 무료인 곳”에 원문 비고와 함께 표시합니다. 이 곳들은 하루 중 일부 시간이나 일부 구역만 무료이므로 본 목록과 섞지 않았습니다.</p>

<h2>숫자로 보기</h2>
<div class="table-wrap"><table>
<thead><tr><th>항목</th><th>값</th><th>설명</th></tr></thead>
<tbody>
<tr><td>무료 공영주차장</td><td><strong>{kept}곳</strong></td><td>사이트에 수록한 주차장</td></tr>
<tr><td>주차면 합계</td><td>{spaces}면</td><td>자료에 적힌 주차구획수 합계</td></tr>
<tr><td>24시간 개방 등록</td><td>{open24}곳</td><td>평일·토·공휴일 00:00~23:59 등록</td></tr>
<tr><td>야간 개방(22시 이후)</td><td>{night}곳</td><td>하루라도 22시 이후까지 운영</td></tr>
<tr><td>노외 / 노상 / 부설</td><td>{off} / {on} / {bu}곳</td><td>주차장 유형</td></tr>
<tr><td>시·도 / 시·군·구</td><td>{sido} / {sigungu}</td><td>지역 구분</td></tr>
<tr><td>원본 행 수</td><td>{source}행</td><td>표준데이터 전체(민영·유료 포함)</td></tr>
</tbody></table></div>

<h2>어떻게 만들었나요</h2>
<ol class="steps">
  <li><strong>공개 자료를 그대로 받았습니다.</strong> 로그인이나 인증키 없이 내려받을 수 있는 표준데이터 전체({source}행)를 받아 원본을 압축 보관했습니다.</li>
  <li><strong>무료 공영만 남겼습니다.</strong> 민영 {private}행, 유료·혼합 {badfee}행은 제외했습니다. 임의로 값을 채우거나 추정하지 않았습니다.</li>
  <li><strong>주소에서 지역을 나눴습니다.</strong> 주소 접두어가 깨진 행은 기관명으로 보정했고, 전남광주통합특별시로 등록된 자료는 자치구는 광주, 시·군은 전남으로 나눠 안내합니다.</li>
  <li><strong>중복을 정리했습니다.</strong> 관리번호·이름·주소가 같은 행은 하나만 남겼습니다. 같은 주소에 다른 관리번호로 등록된 별개 주차장은 그대로 두었습니다.</li>
  <li><strong>운영시간을 해석했습니다.</strong> 00:00~23:59는 '24시간', 22시 이후 종료는 '야간 개방', 운영요일에 토요일·공휴일이 있으면 '주말·공휴일'로 표시했습니다.</li>
</ol>
<p>수집·정제·생성 스크립트는 저장소의 <code>scripts/collect.py</code>, <code>build.py</code>에 있습니다. 정제된 목록은 <a href="data/parking.csv">CSV로 내려받을 수 있습니다</a>.</p>

<h2>알아두실 점</h2>
<ul>
  <li><strong>기준일자가 지역마다 다릅니다.</strong> 원본의 데이터기준일자는 {ref_from}부터 {ref_to}까지 분포합니다. 지자체가 마지막으로 등록한 시점이 다르기 때문입니다.</li>
  <li><strong>24시간 표시는 등록값입니다.</strong> 담당자가 일괄로 00:00~23:59를 입력한 경우가 있어 실제 출입문 폐쇄 시간과 다를 수 있습니다.</li>
  <li><strong>목록에 없다고 무료 주차장이 없는 것은 아닙니다.</strong> 아직 등록되지 않은 공영주차장, 민영·사설 무료 주차장, 건물 부설 개방 주차장은 빠져 있습니다.</li>
  <li><strong>현장이 우선입니다.</strong> 요금·운영시간이 현장 안내판과 다르면 현장 안내를 따르세요. 원본 자료 수정은 해당 지자체가 합니다.</li>
</ul>

<h2>광고와 편집</h2>
<p>사이트 운영 비용을 위해 Google AdSense 광고를 게재할 수 있습니다. 광고는 콘텐츠와 구분해 표시하며, 광고주가 목록의 순서나 내용에 관여하지 않습니다. 수록 여부는 무료·공영이라는 기준으로만 정해집니다.</p>

<h2>문의</h2>
<p>자료 오류 제보, 링크 오류, 기타 문의는 <a href="mailto:{mail}">{mail}</a>로 보내주세요. 주차장 이름과 주소를 함께 적어주시면 확인이 빠릅니다.</p>
""".format(site=SITE_NAME, collected=esc(meta["collected_at"]), source=comma(c["source_rows"]),
           kept=comma(c["kept_free_public"]), spaces=comma(c["total_spaces"]), dup=comma(c["duplicates_removed"]),
           partial=comma(c["partial_free"]), open24=comma(c["open24"]), night=comma(c["night"]),
           off=comma(c["by_type"]["노외"]), on=comma(c["by_type"]["노상"]), bu=comma(c["by_type"]["부설"]),
           sido=c["sido"], sigungu=c["sigungu"], private=comma(d.get("private", 0)), badfee=comma(d.get("bad_fee", 0)),
           ref_from=esc(meta["reference_date_range"][0]), ref_to=esc(meta["reference_date_range"][1]), mail=CONTACT_EMAIL)
    fixed_page("about.html", "사이트 소개 — 무료주차찾기 데이터 출처와 기준",
               "전국 무료 공영주차장 %s곳을 어떻게 수집·정제했는지, 데이터 출처와 기준일, 한계를 밝힙니다." % comma(c["kept_free_public"]),
               "사이트 소개",
               "공공데이터포털 전국주차장정보표준데이터에서 무료 공영주차장만 골라 정리했습니다.",
               body, meta, keywords="무료주차찾기,공공데이터,전국주차장정보표준데이터,데이터 출처", schema_type="AboutPage")


def build_contact(meta):
    body = """
<p class="prose-lead">사이트 내용에 대한 문의, 자료 오류 제보, 링크 오류 신고를 받습니다. 아래 메일로 보내주시면 확인 후 답변드립니다.</p>
<h2>문의 메일</h2>
<p style="font-size:18px;font-weight:700"><a href="mailto:{mail}?subject=%5B%EB%AC%B4%EB%A3%8C%EC%A3%BC%EC%B0%A8%EC%B0%BE%EA%B8%B0%5D%20%EB%AC%B8%EC%9D%98">{mail}</a></p>
<p>답변은 보통 2~3일 안에 드립니다. 운영이 개인 규모라 모든 메일에 답을 드리지 못할 수 있는 점 양해 부탁드립니다.</p>

<h2>이런 내용을 보내주세요</h2>
<div class="table-wrap"><table>
<thead><tr><th>문의 유형</th><th>함께 보내주실 정보</th></tr></thead>
<tbody>
<tr><td>자료 오류(요금·운영시간·주소)</td><td>주차장 이름, 주소, 현재 현장 안내 내용(가능하면 안내판 사진)</td></tr>
<tr><td>폐쇄·철거된 주차장</td><td>주차장 이름, 확인한 날짜, 현장 상황</td></tr>
<tr><td>링크 오류</td><td>오류가 나는 페이지 주소와 눌렀던 링크</td></tr>
<tr><td>제안·기타</td><td>자유롭게 적어주세요.</td></tr>
</tbody></table></div>

<h2>자료 수정에 대해</h2>
<p>이 사이트는 지자체가 공공데이터포털에 등록한 자료를 그대로 정리합니다. 원본 자료의 수정 권한은 해당 지자체에 있습니다. 요금이나 운영시간이 바뀌었다면 지자체 주차관리 부서에 알리는 것이 가장 빠르게 반영되는 방법입니다. 저희에게 알려주시면 목록에서 해당 내용을 확인하고 안내 문구를 보완하겠습니다.</p>
<p>개인정보(주민등록번호, 카드번호 등)는 보내지 마세요. 문의 처리에 필요하지 않습니다.</p>
""".format(mail=CONTACT_EMAIL)
    fixed_page("contact.html", "문의 — 무료주차찾기",
               "무료주차찾기 사이트 문의, 자료 오류 제보, 링크 오류 신고 안내.",
               "문의", "자료 오류 제보와 사이트 문의를 받습니다.", body, meta, keywords="무료주차찾기 문의,정보 수정", schema_type="ContactPage")


def build_privacy(meta):
    body = """
<p class="prose-lead">이 사이트는 회원가입과 로그인이 없으며, 이용자의 이름·전화번호·이메일 같은 개인정보를 직접 수집하지 않습니다. 아래는 사이트 운영에 필요한 범위의 안내입니다.</p>

<h2>1. 직접 수집하는 개인정보</h2>
<p>없습니다. 게시판·회원 기능이 없고, 문의는 이메일로만 받습니다. 이메일 문의 시 발신자의 메일 주소와 본문은 답변 목적으로만 사용하며, 문의 처리 후 보관이 필요하지 않으면 삭제합니다.</p>

<h2>2. 자동으로 생성되는 정보</h2>
<p>사이트는 GitHub Pages로 호스팅됩니다. 페이지를 열 때 호스팅 사업자인 GitHub가 접속 IP, 브라우저 정보, 접속 시각 같은 서버 로그를 생성할 수 있습니다. 이는 서비스 제공과 보안을 위한 것으로, 운영자가 개별 이용자를 식별하는 데 사용하지 않습니다. 자세한 내용은 <a href="https://docs.github.com/ko/site-policy/privacy-policies/github-general-privacy-statement" target="_blank" rel="noopener nofollow">GitHub 개인정보처리방침</a>을 참고하세요.</p>

<h2>3. 쿠키와 광고</h2>
<p>이 사이트 자체는 쿠키를 설정하지 않습니다. 다만 사이트 운영 비용을 위해 Google AdSense 광고를 게재할 수 있으며, 광고가 게재될 경우 Google과 제3자 광고 사업자가 쿠키를 사용해 광고를 표시할 수 있습니다.</p>
<ul>
  <li>Google은 광고 제공을 위해 이 사이트 및 다른 사이트 방문 기록을 사용할 수 있습니다.</li>
  <li>맞춤 광고를 원하지 않으시면 <a href="https://adssettings.google.com" target="_blank" rel="noopener nofollow">Google 광고 설정</a>에서 맞춤 광고를 끌 수 있습니다.</li>
  <li>제3자 광고 사업자의 쿠키 사용에 대한 자세한 내용은 <a href="https://policies.google.com/technologies/ads?hl=ko" target="_blank" rel="noopener nofollow">Google 광고 기술 정책</a>을 참고하세요.</li>
</ul>
<p>현재 광고가 게재되지 않는 기간에는 광고용 쿠키도 설정되지 않습니다.</p>

<h2>4. 위치 정보</h2>
<p>지역 페이지의 “내 위치에서 가까운 순” 기능은 브라우저의 위치 기능을 이용하며, 위치는 이용자의 기기 안에서 거리 계산에만 쓰이고 서버로 전송되거나 저장되지 않습니다. 위치 권한을 허용하지 않아도 다른 기능은 모두 이용할 수 있습니다.</p>

<h2>5. 외부 링크</h2>
<p>지도 보기 링크는 네이버지도·카카오맵으로 연결됩니다. 해당 서비스에서의 개인정보 처리에는 각 사업자의 방침이 적용됩니다.</p>

<h2>6. 아동의 개인정보</h2>
<p>이 사이트는 아동을 대상으로 하지 않으며, 아동의 개인정보를 의도적으로 수집하지 않습니다.</p>

<h2>7. 문의</h2>
<p>개인정보와 관련한 문의는 <a href="mailto:{mail}">{mail}</a>로 보내주세요.</p>
<p>시행일: 2026년 11월 29일</p>
""".format(mail=CONTACT_EMAIL)
    fixed_page("privacy.html", "개인정보처리방침 — 무료주차찾기",
               "무료주차찾기 개인정보처리방침. 수집 항목, 쿠키·광고, 위치 정보 처리 안내.",
               "개인정보처리방침", "회원가입 없이 개인정보를 직접 수집하지 않습니다.", body, meta,
               keywords="개인정보처리방침,쿠키,광고", schema_type="WebPage")


def build_404(meta):
    body = """
<div class="wrap" style="padding:40px 0 60px">
  <header class="page-head"><h1>페이지를 찾을 수 없습니다</h1>
  <p>주소가 바뀌었거나 삭제된 페이지입니다. 아래에서 다시 찾아보세요.</p></header>
  <p><a class="btn primary" href="index.html">메인으로</a> <a class="btn" href="regions.html">지역별 목록</a></p>
  <div class="prose" style="margin-top:24px">
    <h2>자주 찾는 페이지</h2>
    <ul>
      <li><a href="regions.html">전국 시·도·시·군·구 무료 공영주차장 목록</a></li>
      <li><a href="guide.html">무료 공영주차장 이용 안내</a></li>
      <li><a href="about.html">사이트 소개·데이터 출처</a></li>
    </ul>
  </div>
</div>"""
    html = head("페이지를 찾을 수 없습니다 — %s" % SITE_NAME, "요청한 페이지를 찾을 수 없습니다.", "404.html", 0)
    html = html.replace('<meta name="robots" content="index,follow">', '<meta name="robots" content="noindex,follow">')
    html += body + foot(0, meta)
    write("404.html", html)


# ================================================================ 검색 색인·기타 파일
def build_search_index(lots):
    rows = []
    for x in lots:
        flags = (1 if x["open24"] else 0) | (2 if x["night"] else 0) | (4 if x["weekend"] else 0) | (8 if x["no_enforce"] else 0)
        rows.append([x["name"], x["addr"], x["sido"], x["sigungu"],
                     region_slug(x["sido"], x["sigungu"]), x["type"], x["spaces"],
                     x.get("lat"), x.get("lng"), flags])
    payload = {"generated": BUILD_DATE, "count": len(rows), "lots": rows}
    with open(os.path.join(STATIC, "search-index.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    return len(rows)


def build_sitemap(paths):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, prio, freq in paths:
        loc = url_for(path) if path else SITE_URL + "/"
        lines.append("  <url><loc>%s</loc><lastmod>%s</lastmod><changefreq>%s</changefreq><priority>%.1f</priority></url>"
                     % (loc, BUILD_DATE, freq, prio))
    lines.append("</urlset>")
    write("sitemap.xml", "\n".join(lines) + "\n")


def build_misc(meta, page_count, lot_count):
    write("robots.txt", "User-agent: *\nAllow: /\n\nSitemap: %s/sitemap.xml\n" % SITE_URL)
    write("ads.txt", (
        "# Google AdSense — 승인 후 아래 줄의 주석을 풀고 pub ID 를 실제 값으로 바꾸세요.\n"
        "# google.com, pub-0000000000000000, DIRECT, f08c47fec0942fa0\n"))
    write(".nojekyll", "")
    write("README.md", """# 무료주차찾기 (free-parking)

전국 무료 공영주차장 안내 정적 사이트입니다. 공공데이터포털 「전국주차장정보표준데이터」에서
공영·무료 주차장만 골라 시·도 / 시·군·구별 페이지로 정리했습니다.

- 사이트 주소(예정): {site_url}
- 수록: 무료 공영주차장 {lots}곳 / {pages}개 페이지
- 기준: {ref} · 수집 {collected}

## 구조

```
index.html               메인(전국 검색·지역 선택)
regions.html             전체 시·군·구 목록
regions/{{slug}}.html     시·도 허브 17장 + 시·군·구 {sg}장 (상단 전체 지도 포함)
guide.html, guide/*.html 이용 안내 글
about / contact / privacy / 404.html
static/style.css, app.js, search-index.json
static/map.js, map.css   지역 페이지 전체 지도(Leaflet·OSM)
static/leaflet/          Leaflet 1.9.4 로컬 벤더링(CSS·JS·이미지, 외부 CDN 불필요)
data/parking.json|csv    정제 데이터 (CSV 내려받기 제공)
data/regions.json        지역 집계
data/raw/*.json.gz       공공데이터 원본(압축)
scripts/collect.py       수집·정제
scripts/check_links.py   링크·canonical·sitemap 검사
scripts/check_subpath.py 서브경로(/parking/) 배포 검수
scripts/check_map.py     지역 전체 지도 기능 검수(로컬·라이브)
scripts/screenshot.py    미리보기 스크린샷
```

## 다시 만들기

```bash
python3 scripts/collect.py     # 공공데이터 다시 받아 data/ 갱신 (--from-raw 로 원본 재사용)
python3 build.py               # HTML 전체 생성
python3 scripts/check_links.py # 링크·구조 검사 (오류 0건이어야 함)
python3 scripts/check_subpath.py  # /parking/ 서브경로 렌더링 검수
python3 scripts/check_map.py   # 지역 전체 지도·핀·말풍선·검색 연동 검수
```

## 배포

1. GitHub에 `itdy2025/parking` 저장소를 만듭니다.
2. 이 폴더 내용을 그대로 올립니다(`.nojekyll` 포함).
3. Settings → Pages 에서 Branch `main` / root 를 선택합니다.
4. `{site_url}/` 접속 확인 후, Search Console·AdSense 에 사이트를 등록합니다.

AdSense 승인 후 `ads.txt` 의 주석을 풀어 pub ID 를 채우고, `build.py` 의 `ADSENSE_CLIENT` 를 설정해
다시 생성하면 각 페이지 상·중·하단 광고 자리에 광고 단위 코드가 들어갑니다.

## 데이터 출처

- 공공데이터포털 「전국주차장정보표준데이터」 {page}
- 지방자치단체 제공 · 이용허락범위: 출처 표시
- 사실 정보만 정리했으며 화면 문구·디자인은 옮기지 않았습니다.
""".format(site_url=SITE_URL, lots=comma(lot_count), pages=comma(page_count),
           ref=esc(meta["reference_month"]), collected=esc(meta["collected_at"]),
           sg=meta["counts"]["sigungu"], page=meta["page_url"]))


def write(path, content):
    full = os.path.join(ROOT, path)
    os.makedirs(os.path.dirname(full) or ROOT, exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(content)


# ================================================================ 실행
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="다시 만들 시·군·구 슬러그")
    args = ap.parse_args()

    meta, lots, partial, regions = load()
    by_region = group_by_region(lots, regions)
    os.makedirs(OUT_REGIONS, exist_ok=True)
    os.makedirs(OUT_GUIDE, exist_ok=True)

    if args.only:
        targets = set(args.only)
        built = 0
        for s in regions:
            for g in s["sigungu"]:
                if g["slug"] not in targets:
                    continue
                info = by_region[g["slug"]]
                pv = nxt = None
                idx = s["sigungu"].index(g)
                if idx > 0:
                    p0 = s["sigungu"][idx - 1]
                    pv = {"slug": p0["slug"], "label": p0["name"]}
                if idx + 1 < len(s["sigungu"]):
                    p1 = s["sigungu"][idx + 1]
                    nxt = {"slug": p1["slug"], "label": p1["name"]}
                parts = [x for x in partial if x["sido"] == s["sido"] and x["sigungu"] == g["name"]]
                build_region(s, g, info["lots"], parts, meta, pv, nxt)
                built += 1
        print("지역 페이지만 %d장 다시 생성" % built)
        return 0

    total = build_index(meta, lots, partial, regions)
    build_regions_page(meta, regions)

    # 시·도 허브
    for i, s in enumerate(regions):
        s_lots = [x for x in lots if x["sido"] == s["sido"]]
        prev_reg = regions[i - 1] if i > 0 else None
        next_reg = regions[i + 1] if i + 1 < len(regions) else None
        build_sido(s, s_lots, meta, prev_reg, next_reg)

    # 시·군·구 상세
    region_pages = 0
    for s in regions:
        for idx, g in enumerate(s["sigungu"]):
            info = by_region[g["slug"]]
            pv = nxt = None
            if idx > 0:
                p0 = s["sigungu"][idx - 1]
                pv = {"slug": p0["slug"], "label": p0["name"]}
            if idx + 1 < len(s["sigungu"]):
                p1 = s["sigungu"][idx + 1]
                nxt = {"slug": p1["slug"], "label": p1["name"]}
            parts = [x for x in partial if x["sido"] == s["sido"] and x["sigungu"] == g["name"]]
            build_region(s, g, info["lots"], parts, meta, pv, nxt)
            region_pages += 1

    build_guides(meta)
    build_about(meta)
    build_contact(meta)
    build_privacy(meta)
    build_404(meta)
    build_search_index(lots)

    paths = [("", 1.0, "daily"), ("regions.html", 0.9, "weekly"), ("guide.html", 0.7, "monthly")]
    for s in regions:
        paths.append(("regions/%s.html" % s["slug"], 0.8, "weekly"))
    for s in regions:
        for g in s["sigungu"]:
            paths.append(("regions/%s.html" % g["slug"], 0.7, "weekly"))
    for p in ("guide/public-parking-types.html", "guide/night-weekend-free.html", "guide/check-before-park.html"):
        paths.append((p, 0.6, "monthly"))
    for p in ("about.html", "contact.html", "privacy.html"):
        paths.append((p, 0.3, "yearly"))
    build_sitemap(paths)
    build_misc(meta, len(paths) + 1, len(lots))

    print("완료: 무료 공영주차장 %s곳 · 지역 페이지 %d장 · 전체 URL %d개"
          % (comma(total), region_pages + len(regions), len(paths) + 1))
    print("  메인/지역/안내 페이지와 sitemap.xml, robots.txt, ads.txt, .nojekyll 생성")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

