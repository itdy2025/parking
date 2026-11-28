#!/usr/bin/env python3
"""
미리보기 스크린샷 생성

    python3 -m http.server 8765          # 프로젝트 폴더에서 먼저 실행 (또는 check_subpath.py 사용)
    python3 scripts/screenshot.py        # downloads/ 에 PNG 저장

playwright(chromium) 로 실제 렌더링해 저장한다.
이 환경처럼 시스템 라이브러리가 없으면 PARKING_CHROME / PARKING_LD_LIBRARY_PATH 로 대체 실행 파일을 지정한다.
"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("PREVIEW_BASE", "http://127.0.0.1:8765")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))), "downloads")

SHOTS = [
    ("parking_preview_desktop.png", "/index.html", (1280, 900), 900, None),
    ("parking_preview_mobile.png", "/index.html", (390, 844), 900, None),
    ("parking_preview_region.png", "/regions/gyeonggi-ansan-sangrok-gu.html", (1280, 1000), 900, None),
    ("parking_preview_region_list.png", "/regions/gyeonggi-ansan-sangrok-gu.html", (1280, 1000), 900, "#lot-list"),
    ("parking_preview_mobile_region.png", "/regions/gyeonggi-ansan-sangrok-gu.html", (390, 1200), 900, None),
    ("parking_preview_sido.png", "/regions/gyeonggi.html", (1280, 1000), 900, None),
    ("parking_preview_guide.png", "/guide/night-weekend-free.html", (1280, 1000), 600, None),
    ("parking_preview_about.png", "/about.html", (1280, 1000), 600, None),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    exe = os.environ.get("PARKING_CHROME")
    env = dict(os.environ)
    if os.environ.get("PARKING_LD_LIBRARY_PATH"):
        env["LD_LIBRARY_PATH"] = os.environ["PARKING_LD_LIBRARY_PATH"]
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe, env=env, args=["--no-sandbox"]) if exe \
            else p.chromium.launch(args=["--no-sandbox"])
        for name, path, vp, wait, scroll in SHOTS:
            ctx = browser.new_context(viewport={"width": vp[0], "height": vp[1]},
                                      device_scale_factor=1, locale="ko-KR", timezone_id="Asia/Seoul")
            page = ctx.new_page()
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(wait)
            if scroll:
                page.add_style_tag(content="html{scroll-behavior:auto !important}")
                page.eval_on_selector(scroll, "el => el.scrollIntoView({block: 'start'})")
                page.wait_for_timeout(400)
            dest = os.path.join(OUT, name)
            page.screenshot(path=dest)
            print("saved", dest)
            ctx.close()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
