#!/usr/bin/env python3
"""
무료주차찾기 — 링크·구조 검사

    python3 scripts/check_links.py

모든 HTML의 상대 링크(href/src)를 파일 기준으로 풀어 실제 파일이 있는지 확인하고,
같은 문서 안의 #앵커가 실제 id 로 존재하는지, canonical·og:url 이 페이지 주소와 맞는지,
sitemap.xml 의 URL 이 실제 파일을 가리키는지, JSON-LD 가 파싱되는지, h1 이 하나인지 검사한다.
서브경로 배포(GitHub Pages 프로젝트 페이지)를 가정해 루트 절대경로(/...)는 오류로 본다.
"""
import json
import os
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlparse, unquote, parse_qs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_URL = "https://itdy2025.github.io/parking"
SKIP_SCHEMES = ("http://", "https://", "mailto:", "tel:", "data:", "javascript:", "#")
# 서치콘솔 소유권 확인 파일처럼 화면이 아닌 HTML 파일은 페이지 구조 검사에서 뺍니다.
SKIP_PAGES = ("google09f9a10e651d2a2d.html",)


class Collector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs = []
        self.ids = set()
        self.h1 = 0
        self.title = ""
        self.in_title = False
        self.metas = {}
        self.links = {}
        self.canonical = None
        self.og_url = None
        self.ld = []
        self._in_ld = False
        self._ld_buf = []
        self.scripts = []
        self._in_script = False
        self._script_src = None
        self._buf = []
        self.has_viewport = False
        self.lang = None

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "html":
            self.lang = d.get("lang")
        if d.get("id"):
            self.ids.add(d["id"])
            if " " in d["id"]:
                self.ids.add(d["id"].split()[0])
        for a in ("href", "src"):
            if d.get(a):
                val = d[a]
                self.refs.append((a, val))
                if tag == "link" and d.get("rel") == "canonical":
                    self.canonical = val
                if tag == "a" and d.get("target") == "_blank":
                    pass
        if tag == "a" and d.get("name"):
            self.ids.add(d["name"])
        if tag == "h1":
            self.h1 += 1
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            key = d.get("name") or d.get("property")
            if key:
                self.metas[key] = d.get("content", "")
            if d.get("name") == "viewport":
                self.has_viewport = True
            if d.get("property") == "og:url":
                self.og_url = d.get("content")
        if tag == "script":
            self._in_script = True
            self._script_src = d.get("src")
            self._buf = []
            if d.get("type") == "application/ld+json":
                self._in_ld = True
                self._ld_buf = []

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "script":
            if self._in_ld:
                self.ld.append("".join(self._ld_buf))
                self._in_ld = False
            if self._script_src:
                self.scripts.append(self._script_src)
            self._in_script = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data.strip()
        if self._in_ld:
            self._ld_buf.append(data)


def collect(path):
    with open(path, encoding="utf-8") as f:
        html = f.read()
    c = Collector()
    c.feed(html)
    return c, html


def html_files():
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "data", "scripts", "static", "node_modules")]
        for f in files:
            if f.endswith(".html") and f not in SKIP_PAGES:
                out.append(os.path.join(base, f))
    return sorted(out)


def resolve(base_page, ref):
    """문서 기준 상대 경로를 실제 파일 경로로."""
    ref = ref.split("#")[0].split("?")[0]
    if not ref:
        return base_page
    target = os.path.normpath(os.path.join(os.path.dirname(base_page), unquote(ref)))
    if ref.endswith("/"):
        target = os.path.join(target, "index.html")
    return target


def main():
    pages = html_files()
    parsed = {p: collect(p)[0] for p in pages}
    errors, warnings, checks = [], [], 0

    for page in pages:
        rel_page = os.path.relpath(page, ROOT).replace(os.sep, "/")
        c = parsed[page]
        if c.lang != "ko":
            errors.append("%s: <html lang> 이 ko 가 아님 (%r)" % (rel_page, c.lang))
        if not c.title:
            errors.append("%s: <title> 없음" % rel_page)
        if not c.has_viewport:
            errors.append("%s: viewport 메타 없음" % rel_page)
        if not c.metas.get("description"):
            errors.append("%s: meta description 없음" % rel_page)
        if c.h1 != 1:
            errors.append("%s: h1 이 %d개 (1개여야 함)" % (rel_page, c.h1))
        for i, raw in enumerate(c.ld):
            try:
                json.loads(raw)
            except Exception as e:  # noqa: BLE001
                errors.append("%s: JSON-LD %d번째 파싱 실패 (%s)" % (rel_page, i + 1, e))

        # canonical / og:url
        expect = SITE_URL + "/" + rel_page
        if rel_page == "index.html":
            expect = SITE_URL + "/"
        if "404.html" in rel_page:
            pass  # 404 는 canonical 없이 둔다
        else:
            if not c.canonical:
                errors.append("%s: canonical 없음" % rel_page)
            elif c.canonical != expect:
                errors.append("%s: canonical 불일치\n    기대 %s\n    실제 %s" % (rel_page, expect, c.canonical))
            if c.og_url and c.og_url != c.canonical:
                errors.append("%s: og:url 과 canonical 불일치 (%s / %s)" % (rel_page, c.og_url, c.canonical))

        for attr, ref in c.refs:
            checks += 1
            if ref.startswith("#"):
                anchor = unquote(ref[1:])
                if anchor and anchor not in c.ids:
                    errors.append("%s: 같은 문서에 #%s 없음 (%s)" % (rel_page, anchor, attr))
                continue
            if ref.startswith(SKIP_SCHEMES):
                if ref.startswith(SITE_URL):
                    u = urlparse(ref)
                    path = u.path[len(urlparse(SITE_URL).path):].lstrip("/") or "index.html"
                    target = os.path.join(ROOT, unquote(path))
                    checks += 1
                    if not os.path.exists(target):
                        errors.append("%s: 사이트 절대 URL 이 없는 파일 %s" % (rel_page, ref))
                elif ref.startswith("http") and "itdy2025.github.io/parking" in ref:
                    errors.append("%s: 잘못된 사이트 URL %s" % (rel_page, ref))
                continue
            if ref.startswith("/"):
                errors.append("%s: 루트 절대경로 사용 %s (서브경로 배포에서 깨짐)" % (rel_page, ref))
                continue
            target = resolve(page, ref)
            if not os.path.exists(target):
                errors.append("%s: 없는 파일 %s → %s" % (rel_page, ref, os.path.relpath(target, ROOT)))
                continue
            # 앵커가 있으면 대상 문서에 id 존재 확인
            if "#" in ref and target in parsed:
                anchor = unquote(ref.split("#", 1)[1])
                if anchor and anchor not in parsed[target].ids:
                    errors.append("%s: %s 안에 #%s 없음" % (rel_page, os.path.basename(target), anchor))

    # sitemap
    sm_path = os.path.join(ROOT, "sitemap.xml")
    if not os.path.exists(sm_path):
        errors.append("sitemap.xml 없음")
    else:
        sm = open(sm_path, encoding="utf-8").read()
        locs = re.findall(r"<loc>([^<]+)</loc>", sm)
        if len(locs) != len(set(locs)):
            errors.append("sitemap.xml: 중복 URL 있음")
        for loc in locs:
            checks += 1
            if not loc.startswith(SITE_URL):
                errors.append("sitemap.xml: 사이트 밖 URL %s" % loc)
                continue
            path = loc[len(SITE_URL):].lstrip("/") or "index.html"
            if not os.path.exists(os.path.join(ROOT, path)):
                errors.append("sitemap.xml: 없는 파일 %s" % loc)
        # sitemap 에 빠진 HTML 페이지
        listed = set(loc[len(SITE_URL):].lstrip("/") or "index.html" for loc in locs)
        for page in pages:
            rel = os.path.relpath(page, ROOT).replace(os.sep, "/")
            if rel in ("404.html",):
                continue
            if rel not in listed:
                warnings.append("sitemap.xml 에 없음: %s" % rel)

    # robots / ads / nojekyll
    for f in ("robots.txt", "ads.txt", ".nojekyll"):
        if not os.path.exists(os.path.join(ROOT, f)):
            errors.append("%s 없음" % f)
    robots = open(os.path.join(ROOT, "robots.txt"), encoding="utf-8").read() if os.path.exists(os.path.join(ROOT, "robots.txt")) else ""
    if "Sitemap:" not in robots:
        errors.append("robots.txt 에 Sitemap 줄 없음")

    print("검사한 페이지 %d장 · 링크/URL %d개" % (len(pages), checks))
    for w in warnings[:40]:
        print("  [주의] " + w)
    if warnings[40:]:
        print("  [주의] 그 외 %d건" % (len(warnings) - 40))
    for e in errors[:60]:
        print("  [오류] " + e)
    if errors[60:]:
        print("  [오류] 그 외 %d건" % (len(errors) - 60))
    print("결과: 오류 %d건, 주의 %d건" % (len(errors), len(warnings)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
