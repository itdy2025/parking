#!/usr/bin/env python3
"""
무료주차찾기 — 서브경로 배포 검수 (GitHub Pages 프로젝트 페이지 흉내)

    python3 scripts/check_subpath.py

사이트를 임시 폴더의 `parking/` 하위에 그대로 복사해 로컬 서버로 띄우고
`http://127.0.0.1:<port>/parking/` 에서 실제로 렌더링해 확인한다.

  · CSS·JS 가 상대경로로 정상 로드되는지 (스타일 적용 여부, 실패 요청 0건)
  · 메인 → 시·도 → 시·군·구 이동이 서브경로에서 동작하는지
  · 지역 페이지 필터·검색·정렬·'더 보기'가 동작하는지
  · 운영 상태 배지가 계산되는지
  · 메인 전국 검색이 동작하는지
그리고 데스크톱·모바일 스크린샷을 downloads/ 에 남긴다.

playwright(chromium) 필요:  pip install playwright && playwright install chromium
이 환경처럼 시스템 라이브러리가 없으면 환경변수로 대체 실행 파일을 지정할 수 있다.
  PARKING_CHROME=/path/to/chrome  PARKING_LD_LIBRARY_PATH=/path/to/libs
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
WORKSPACE = os.path.dirname(os.path.dirname(PROJECT))
OUT = os.path.join(WORKSPACE, "downloads")
PORT = 8782
SUBDIR = "parking"
COPY = ["index.html", "regions.html", "guide.html", "guide", "regions", "about.html", "contact.html",
        "privacy.html", "404.html", "robots.txt", "sitemap.xml", "ads.txt", ".nojekyll", "static", "data"]


def wait_server(url, tries=40):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=1)
            return True
        except Exception:  # noqa: BLE001
            time.sleep(0.25)
    return False


def launch(p):
    exe = os.environ.get("PARKING_CHROME")
    env = dict(os.environ)
    if os.environ.get("PARKING_LD_LIBRARY_PATH"):
        env["LD_LIBRARY_PATH"] = os.environ["PARKING_LD_LIBRARY_PATH"]
    kwargs = {"chromium": None}
    if exe:
        return p.chromium.launch(executable_path=exe, env=env, args=["--no-sandbox"])
    return p.chromium.launch(args=["--no-sandbox"])


def main():
    tmp = tempfile.mkdtemp(prefix="parking-subpath-")
    root = os.path.join(tmp, SUBDIR)
    os.makedirs(root)
    for name in COPY:
        src = os.path.join(PROJECT, name)
        dst = os.path.join(root, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)

    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "--bind", "127.0.0.1"],
                           cwd=tmp, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d/%s" % (PORT, SUBDIR)
    checks, problems = [], []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        if not cond:
            problems.append("%s %s" % (name, detail))

    try:
        if not wait_server(base + "/index.html"):
            print("로컬 서버가 뜨지 않았습니다")
            return 1
        os.makedirs(OUT, exist_ok=True)

        with sync_playwright() as p:
            browser = launch(p)

            def ctx(width, height):
                return browser.new_context(viewport={"width": width, "height": height},
                                           device_scale_factor=1, locale="ko-KR",
                                           timezone_id="Asia/Seoul")

            # ---------- 메인 (데스크톱)
            c = ctx(1280, 900)
            pg = c.new_page()
            failed = []
            pg.on("requestfailed", lambda r: failed.append(r.url))
            resp = pg.goto(base + "/index.html", wait_until="networkidle")
            ok("메인 응답 200", resp.status == 200)
            pg.wait_for_timeout(600)
            bg = pg.evaluate("getComputedStyle(document.body).backgroundColor")
            ok("CSS 적용(body 배경)", bg not in ("rgba(0, 0, 0, 0)", "rgb(255, 255, 255)", "transparent"), bg)
            ok("실패한 요청 없음", not failed, str(failed[:3]))
            h1 = pg.inner_text("h1")
            ok("메인 H1 표시", "무료 공영주차장" in h1, h1[:40])
            sido_count = pg.eval_on_selector("#sido", "el => el.options.length")
            ok("시·도 선택지", sido_count == 18, str(sido_count))
            pg.screenshot(path=os.path.join(OUT, "parking_preview_desktop.png"))

            # 메인 전국 검색
            pg.fill("#q", "안산")
            pg.wait_for_timeout(1800)
            cnt = pg.inner_text("#search-count")
            m = re.search(r"총\s*([\d,]+)곳", cnt)
            ok("메인 전국 검색 결과", bool(m) and int(m.group(1).replace(",", "")) > 0, cnt)
            cards = pg.eval_on_selector_all("#search-list .lot", "els => els.length")
            ok("검색 카드 렌더", cards > 0, str(cards))

            # 시·도 선택 → 이동 (검색어를 비운 뒤)
            pg.fill("#q", "")
            pg.wait_for_timeout(300)
            pg.select_option("#sido", "경기")
            pg.wait_for_timeout(1200)
            ok("시·도 선택 시 지역 페이지 이동", "/regions/gyeonggi.html" in pg.url, pg.url)
            c.close()

            # ---------- 지역 페이지
            c = ctx(1280, 1000)
            pg = c.new_page()
            resp = pg.goto(base + "/regions/gyeonggi-ansan-sangrok-gu.html", wait_until="networkidle")
            ok("지역 페이지 응답 200", resp.status == 200)
            pg.wait_for_timeout(800)
            total = pg.inner_text("#region-count").strip()
            shown = pg.inner_text("#region-shown")
            ok("지역 목록 렌더", "곳" in shown, shown)
            badges = pg.eval_on_selector_all(".status.open, .status.before, .status.closed", "els => els.length")
            ok("운영 상태 배지 계산", badges > 0, str(badges))
            first_names = pg.eval_on_selector_all(".lot h3", "els => els.map(e => e.textContent)")

            # 필터: 노상
            pg.click('#region-filters .chip[data-filter="road"]')
            pg.wait_for_timeout(500)
            after = pg.eval_on_selector_all(".lot .badges", "els => els.filter(e => e.textContent.includes('노상')).length")
            all_cards = pg.eval_on_selector_all(".lot", "els => els.length")
            ok("노상 필터 적용", all_cards > 0 and after == all_cards, "%d/%d" % (after, all_cards))
            pg.click('#region-filters .chip[data-filter="road"]')
            pg.wait_for_timeout(400)

            # 검색
            pg.fill("#region-q", first_names[0][:4])
            pg.wait_for_timeout(600)
            ok("지역 내 검색", pg.eval_on_selector_all(".lot", "els => els.length") > 0,
               pg.inner_text("#region-shown"))

            # 더 보기
            pg.fill("#region-q", "")
            pg.wait_for_timeout(600)
            if pg.eval_on_selector("#region-more", "el => !el.hidden"):
                before = pg.eval_on_selector_all(".lot", "els => els.length")
                pg.click("#region-more")
                pg.wait_for_timeout(400)
                after_n = pg.eval_on_selector_all(".lot", "els => els.length")
                ok("더 보기", after_n > before, "%d → %d" % (before, after_n))

            pg.evaluate("window.scrollTo(0, 0)")
            pg.wait_for_timeout(300)
            pg.screenshot(path=os.path.join(OUT, "parking_preview_region.png"))
            pg.evaluate("window.scrollTo(0, 0)")
            pg.wait_for_timeout(200)
            c.close()

            # ---------- 모바일
            c = ctx(390, 844)
            pg = c.new_page()
            pg.goto(base + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(700)
            overflow = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            ok("모바일 가로 스크롤 없음(메인)", overflow <= 2, "overflow=%dpx" % overflow)
            pg.screenshot(path=os.path.join(OUT, "parking_preview_mobile.png"))

            pg.goto(base + "/regions/gyeonggi-ansan-sangrok-gu.html", wait_until="networkidle")
            pg.wait_for_timeout(700)
            overflow = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            ok("모바일 가로 스크롤 없음(지역)", overflow <= 2, "overflow=%dpx" % overflow)
            pg.screenshot(path=os.path.join(OUT, "parking_preview_mobile_region.png"))

            # 가이드·소개 페이지
            for path in ("/guide.html", "/guide/night-weekend-free.html", "/about.html", "/contact.html", "/privacy.html"):
                r = pg.goto(base + path, wait_until="networkidle")
                ok("페이지 응답 200 %s" % path, r.status == 200)
            c.close()

            # 큰 지역 페이지(제주시) 로딩 시간
            c = ctx(390, 844)
            pg = c.new_page()
            t0 = time.time()
            pg.goto(base + "/regions/jeju-jeju.html", wait_until="domcontentloaded")
            pg.wait_for_timeout(1200)
            dt = time.time() - t0
            ok("제주시 페이지 렌더", pg.eval_on_selector_all(".lot", "els => els.length") > 0, "%.1fs" % dt)
            c.close()
            browser.close()
    finally:
        srv.terminate()

    print("검사 항목 %d개" % len(checks))
    for name, good, detail in checks:
        print("  %s %s%s" % ("✓" if good else "✗", name, (" — " + detail) if detail else ""))
    print("결과: %s" % ("모두 통과" if not problems else "문제 %d건" % len(problems)))
    for p_ in problems:
        print("  [문제] " + p_)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
