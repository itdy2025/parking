# 무료주차찾기 (free-parking)

전국 무료 공영주차장 안내 정적 사이트입니다. 공공데이터포털 「전국주차장정보표준데이터」에서
공영·무료 주차장만 골라 시·도 / 시·군·구별 페이지로 정리했습니다.

- 사이트 주소(예정): https://itdy2025.github.io/parking
- 수록: 무료 공영주차장 12,457곳 / 230개 페이지
- 기준: 2026년 11월 · 수집 2026-11-29 00:39 KST

## 구조

```
index.html               메인(전국 검색·지역 선택)
regions.html             전체 시·군·구 목록
regions/{slug}.html     시·도 허브 17장 + 시·군·구 203장 (상단 전체 지도 포함)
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
4. `https://itdy2025.github.io/parking/` 접속 확인 후, Search Console·AdSense 에 사이트를 등록합니다.

AdSense 승인 후 `ads.txt` 의 주석을 풀어 pub ID 를 채우고, `build.py` 의 `ADSENSE_CLIENT` 를 설정해
다시 생성하면 각 페이지 상·중·하단 광고 자리에 광고 단위 코드가 들어갑니다.

## 데이터 출처

- 공공데이터포털 「전국주차장정보표준데이터」 https://www.data.go.kr/data/15012896/standard.do
- 지방자치단체 제공 · 이용허락범위: 출처 표시
- 사실 정보만 정리했으며 화면 문구·디자인은 옮기지 않았습니다.
