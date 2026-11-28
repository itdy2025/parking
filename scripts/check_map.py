#!/usr/bin/env python3
"""
무료주차찾기 — 전체 지도 기능 검수

    python3 scripts/check_map.py                        # 로컬(/parking/ 서브경로) 검사
    python3 scripts/check_map.py --url https://itdy2025.github.io/parking   # 라이브 검사
    python3 scripts/check_map.py --shots downloads/parking_map_live        # 스크린샷 접두어

확인 항목
  · 지도 스크립트 초기화(__mapReady)와 OSM 타일 로딩(오류 0건)
  · 지역 전체 핀 수 = 좌표가 있는 무료 공영주차장 수, 범례 개수 일치
  · 핀 클릭 → 말풍선(이름·주차면·운영시간·네이버/카카오/자세히)
  · 말풍선 [자세히] → 목록 카드 활성화, 카드 [지도에서 보기] → 말풍선 열림
  · 검색어 입력 시 핀·목록 실시간 동기화
  · 섬 지역(대부도) 분리 단추와 전체 보기 단추, OpenStreetMap 출처 표기

playwright(chromium) 필요. 시스템 라이브러리가 없는 환경에서는
  PARKING_CHROME=/path/to/chrome-headless-shell PARKING_LD_LIBRARY_PATH=/path/to/libs
"""
import argparse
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
PORT = 8791
SUBDIR = "parking"
COPY = ["index.html", "regions.html", "guide.html", "guide", "regions", "about.html", "contact.html",
        "privacy.html", "404.html", "robots.txt", "sitemap.xml", "ads.txt", ".nojekyll", "static", "data"]
REGION = "regions/gyeonggi-ansan-danwon-gu.html"


def launch(p):
    exe = os.environ.get("PARKING_CHROME")
    env = dict(os.environ)
    if os.environ.get("PARKING_LD_LIBRARY_PATH"):
        env["LD_LIBRARY_PATH"] = os.environ["PARKING_LD_LIBRARY_PATH"]
    if exe:
        return p.chromium.launch(executable_path=exe, env=env, args=["--no-sandbox"])
    return p.chromium.launch(args=["--no-sandbox"])


def wait_server(url, tries=40):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=1)
            return True
        except Exception:  # noqa: BLE001
            time.sleep(0.25)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="검사할 사이트 루트 URL (없으면 로컬 /parking/ 서브경로)")
    ap.add_argument("--region", default=REGION, help="검사할 지역 페이지 경로 (기본: 단원구)")
    ap.add_argument("--shots", default=os.path.join(WORKSPACE, "downloads", "parking_map_check"),
                    help="스크린샷 파일 접두어")
    args = ap.parse_args()

    srv = tmp = None
    if args.url:
        base = args.url.rstrip("/")
    else:
        tmp = tempfile.mkdtemp(prefix="parking-map-")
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

    shots = os.path.abspath(args.shots)
    os.makedirs(os.path.dirname(shots), exist_ok=True)
    page_url = base + "/" + args.region.lstrip("/")
    try:
        if not args.url and not wait_server(base + "/index.html"):
            print("로컬 서버가 뜨지 않았습니다")
            return 1

        with sync_playwright() as p:
            browser = launch(p)
            c = browser.new_context(viewport={"width": 1280, "height": 1000},
                                    device_scale_factor=1, locale="ko-KR",
                                    timezone_id="Asia/Seoul")
            pg = c.new_page()
            failed = []
            pg.on("requestfailed", lambda r: failed.append(r.url))
            resp = pg.goto(page_url, wait_until="load")
            ok("지역 페이지 응답 200", resp and resp.status == 200, str(resp.status if resp else None))
            pg.wait_for_function("window.__mapReady === true", timeout=15000)
            pg.wait_for_function("window.__tiles && window.__tiles.done > 0", timeout=25000)
            pg.wait_for_timeout(1200)

            info = pg.evaluate("""() => {
              const data = JSON.parse(document.getElementById('region-data').textContent);
              const mapped = data.lots.filter(l => l.y && l.x);
              let on = 0, off = 0;
              Object.keys(window.__mapMarkers).forEach(function (k) {
                if (window.__map.hasLayer(window.__mapMarkers[k])) on++; else off++;
              });
              return {
                region: data.label, lots: data.lots.length, mapped: mapped.length,
                pins: Object.keys(window.__mapMarkers).length, on: on, off: off,
                open24: mapped.filter(l => l.o).length,
                tiles: window.__tiles,
                zoom: window.__map.getZoom(), center: window.__map.getCenter(),
                attribution: (document.querySelector('.leaflet-control-attribution') || {}).textContent || '',
                mapVisible: (document.getElementById('map-visible') || {}).textContent,
                farBtn: (document.getElementById('map-fit-far') || {}).textContent || '',
                allBtn: (document.getElementById('map-fit-all') || {}).textContent || '',
                mapFoot: (document.querySelector('.map-foot') || {}).textContent || ''
              };
            }""")
            ok("지도 초기화", info["pins"] > 0, "%s · 핀 %d개" % (info["region"], info["pins"]))
            ok("좌표 있는 주차장 전부 핀 표시", info["pins"] == info["mapped"] and info["off"] == 0,
               "핀 %d / 좌표 %d (지도 밖 %d)" % (info["pins"], info["mapped"], info["off"]))
            ok("OSM 타일 로딩(오류 0건)", info["tiles"]["done"] > 0 and info["tiles"]["err"] == 0,
               "done=%d err=%d" % (info["tiles"]["done"], info["tiles"]["err"]))
            ok("지도 표시 핀 수 표기", str(info["mapVisible"]).replace(",", "") == str(info["on"]),
               "표시중 %s / 실제 %d" % (info["mapVisible"], info["on"]))
            ok("OSM 출처 표기", "OpenStreetMap" in info["attribution"] and "OpenStreetMap" in info["mapFoot"],
               info["attribution"].strip()[:40])
            ok("실패한 요청 없음", not failed, str(failed[:3]))

            legend = pg.inner_text(".map-legend")
            ok("범례 24시간 개수 일치", ("%d" % info["open24"]) in legend.replace(",", ""),
               legend.replace("\n", " | ")[:90])
            ok("섬 지역 분리 단추(단원구=대부 3곳)",
               info["farBtn"] == "대부 3곳" or "danwon" not in args.region, info["farBtn"])
            ok("전체 보기 단추", info["allBtn"] == "전체 보기", info["allBtn"])

            first_shot = shots + "_danwon.png"
            pg.eval_on_selector("#map-panel", "el => el.scrollIntoView({block: 'start'})")
            pg.wait_for_timeout(500)
            pg.screenshot(path=first_shot)

            # --- 핀 클릭 → 말풍선 (화면 안에 있는 핀 · 주차면이 가장 큰 곳)
            target = pg.evaluate("""() => {
              const d = JSON.parse(document.getElementById('region-data').textContent);
              const mapped = d.lots.filter(l => l.y && l.x).sort((a, b) => (b.s || 0) - (a.s || 0));
              return mapped.find(l => l.n === '단원구청부설주차장') || mapped[0];
            }""")
            pin_sel = 'div.pin-wrap[title^="%s"]' % target["n"].replace('"', '\\"')
            pg.wait_for_selector(pin_sel, timeout=8000)
            try:
                pg.click(pin_sel, timeout=6000)
            except Exception:
                # 핀이 밀집한 큰 지역은 해당 핀을 화면 가운데로 당긴 뒤 다시 누른다.
                pg.evaluate("(p) => window.__map.setView([p[0], p[1]], 16)", [target["y"], target["x"]])
                pg.wait_for_timeout(1000)
                pg.click(pin_sel, timeout=8000)
            pg.wait_for_selector(".leaflet-popup-content", timeout=8000)
            pg.wait_for_timeout(700)
            pop = pg.inner_text(".leaflet-popup-content")
            ok("말풍선: 이름·주차면·운영시간", target["n"] in pop and "주차면" in pop and "운영시간" in pop,
               pop.replace("\n", " / ")[:70])
            ok("말풍선: 배지·길찾기·자세히",
               "무료" in pop and target["t"] in pop and "네이버지도" in pop
               and "카카오맵" in pop and "자세히" in pop)
            popup_shot = shots + "_popup.png"
            pg.screenshot(path=popup_shot)

            # --- 말풍선 [자세히] → 카드
            pg.click(".leaflet-popup-content a[data-jump]")
            pg.wait_for_timeout(1200)
            active = pg.eval_on_selector_all("#lot-list .lot.is-active", "els => els.map(e => e.id)")
            ok("[자세히] → 목록 카드 활성", active == ["lot-%s" % target["i"]], str(active))

            # --- 카드 [지도에서 보기] → 말풍선
            pg.evaluate("window.scrollTo(0, 0)")
            pg.wait_for_timeout(400)
            pg.click("#lot-list .lot .map-jump")
            pg.wait_for_timeout(1200)
            ok("카드 [지도에서 보기] → 말풍선 열림",
               pg.eval_on_selector_all(".leaflet-popup", "els => els.filter(e => e.offsetParent !== null).length") > 0)

            # --- 검색어 → 핀·목록 동기화
            pg.evaluate("window.__map.closePopup()")
            pg.fill("#region-q", target["n"])
            pg.wait_for_timeout(900)
            sync = pg.evaluate("""() => {
              let on = [];
              Object.keys(window.__mapMarkers).forEach(function (k) {
                if (window.__map.hasLayer(window.__mapMarkers[k])) on.push(k);
              });
              return {on: on.length, cards: document.querySelectorAll('#lot-list .lot').length,
                      visible: document.getElementById('map-visible').textContent,
                      shown: document.getElementById('region-shown').textContent};
            }""")
            ok("검색어 → 핀 실시간 동기화", sync["on"] == sync["cards"] and sync["on"] > 0 and
               str(sync["visible"]).replace(",", "") == str(sync["on"]),
               "핀 %d · 카드 %d · %s" % (sync["on"], sync["cards"], sync["shown"]))
            pg.fill("#region-q", "")
            pg.wait_for_timeout(900)

            # --- 섬 지역 단추: 대부도만 보기 → 중심이 서쪽으로 (분리 묶음이 있을 때만)
            if info["farBtn"]:
                pg.click("#map-fit-far")
                pg.wait_for_timeout(1400)
                center = pg.evaluate("window.__map.getCenter()")
                ok("멀리 떨어진 묶음만 보기", center["lng"] < 126.7 or "danwon" not in args.region,
                   "중심 %.4f, %.4f" % (center["lat"], center["lng"]))
                try:
                    pg.click('div.pin-wrap[title^="대부도노외주차장(1)"]', timeout=8000)
                    pg.wait_for_selector(".leaflet-popup-content", timeout=6000)
                    ok("대부도 핀 말풍선", "대부도노외주차장(1)" in pg.inner_text(".leaflet-popup-content"))
                    pg.evaluate("window.__map.closePopup()")
                except Exception as exc:  # noqa: BLE001
                    ok("대부도 핀 말풍선", "danwon" not in args.region, str(exc)[:80])
                pg.click("#map-fit-all")
                pg.wait_for_timeout(1200)
                center2 = pg.evaluate("window.__map.getCenter()")
                ok("전체 보기(대부도 포함)", center2["lng"] > 126.7 or "danwon" not in args.region,
                   "중심 %.4f, %.4f" % (center2["lat"], center2["lng"]))

            # --- 모바일
            c.close()
            c = browser.new_context(viewport={"width": 390, "height": 844},
                                    device_scale_factor=1, locale="ko-KR", timezone_id="Asia/Seoul")
            pg = c.new_page()
            pg.goto(page_url, wait_until="load")
            pg.wait_for_function("window.__mapReady === true", timeout=15000)
            pg.wait_for_timeout(1500)
            overflow = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            ok("모바일 가로 스크롤 없음(지도 포함)", overflow <= 2, "overflow=%dpx" % overflow)
            height = pg.eval_on_selector("#map", "el => Math.round(el.getBoundingClientRect().height)")
            ok("모바일 지도 높이", height >= 280, "%dpx" % height)
            pg.screenshot(path=shots + "_mobile.png")
            c.close()
            browser.close()
    finally:
        if srv:
            srv.terminate()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

    print("검사 항목 %d개 · 대상 %s" % (len(checks), page_url))
    for name, good, detail in checks:
        print("  %s %s%s" % ("✓" if good else "✗", name, (" — " + detail) if detail else ""))
    print("결과: %s" % ("모두 통과" if not problems else "문제 %d건" % len(problems)))
    for p_ in problems:
        print("  [문제] " + p_)
    print("스크린샷: %s_danwon.png, %s_popup.png, %s_mobile.png" % (shots, shots, shots))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
