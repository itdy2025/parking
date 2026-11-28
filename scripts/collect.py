#!/usr/bin/env python3
"""
무료주차찾기 — 전국 무료 공영주차장 데이터 수집·정제

출처: 공공데이터포털 「전국주차장정보표준데이터」(지방자치단체 제공, 목록키 15012896)
  - 데이터 페이지 : https://www.data.go.kr/data/15012896/standard.do
  - 항목 정의     : https://www.data.go.kr/download/columList.json?pk=15012896&ext=CSV
  - 실제 행 자료  : https://www.data.go.kr/download/standard.json?publicDataPk=15012896
  로그인·인증키 없이 내려받을 수 있는 공개 자료다.
  (화면의 CSV 내려받기 버튼도 같은 standard.json 을 페이지 단위로 받아 브라우저에서 CSV 로 만든다.
   perPage=10000 으로 2회 호출해 19,012행 전체를 받는다.)

수집·정제 기준
  · 주차장구분 = 공영            (민영 943행 제외)
  · 요금정보   = 무료            (유료 5,332행 제외)  → "완전 무료" 목록
  · 요금정보   = 혼합/유료+무료  (695행) → 비고에 무료 시간이 적힌 곳만 "부분 무료"로 따로 보관
  · 같은 주차장이 전남/광주 통합 전후 표기로 두 번 들어온 경우 관리번호+이름+주소로 중복 제거(최신 기준일자 우선)

산출물
  data/parking.json      정제본(사이트가 읽는 파일)
  data/parking.csv       같은 내용의 CSV (사이트에서 내려받기 제공)
  data/regions.json      시·도 / 시·군·구 집계
  data/meta.json         출처·수집 시각·건수·제외 내역
  data/raw/*.json.gz     원본 응답(압축 보관)

사용법
  python3 scripts/collect.py              # 내려받아 정제 (약 1~2분)
  python3 scripts/collect.py --from-raw   # 이미 받은 원본으로 정제만
"""
import argparse
import gzip
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
RAW = os.path.join(DATA, "raw")
KST = timezone(timedelta(hours=9))

PK = "15012896"
BASE = "https://www.data.go.kr"
COL_URL = BASE + "/download/columList.json?pk=%s&ext=CSV" % PK
STD_URL = BASE + "/download/standard.json"
PAGE_URL = BASE + "/data/%s/standard.do" % PK
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Referer": PAGE_URL,
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "ko-KR,ko;q=0.9",
}

# ---------------------------------------------------------------- 시·도
# 2026년 기준 17개 시·도. 전남광주통합특별시로 등록된 자료는
# 자치구(구)는 광주광역시, 시·군은 전라남도로 나누어 안내한다.
SIDO = [
    ("서울", "서울특별시", "seoul"),
    ("부산", "부산광역시", "busan"),
    ("대구", "대구광역시", "daegu"),
    ("인천", "인천광역시", "incheon"),
    ("광주", "광주광역시", "gwangju"),
    ("대전", "대전광역시", "daejeon"),
    ("울산", "울산광역시", "ulsan"),
    ("세종", "세종특별자치시", "sejong"),
    ("경기", "경기도", "gyeonggi"),
    ("강원", "강원특별자치도", "gangwon"),
    ("충북", "충청북도", "chungbuk"),
    ("충남", "충청남도", "chungnam"),
    ("전북", "전북특별자치도", "jeonbuk"),
    ("전남", "전라남도", "jeonnam"),
    ("경북", "경상북도", "gyeongbuk"),
    ("경남", "경상남도", "gyeongnam"),
    ("제주", "제주특별자치도", "jeju"),
]
SIDO_BY_PREFIX = {
    "서울특별시": "서울", "서울": "서울",
    "부산광역시": "부산",
    "대구광역시": "대구",
    "인천광역시": "인천",
    "광주광역시": "광주",
    "대전광역시": "대전",
    "울산광역시": "울산",
    "세종특별자치시": "세종", "세종시": "세종",
    "경기도": "경기",
    "강원특별자치도": "강원", "강원도": "강원",
    "충청북도": "충북",
    "충청남도": "충남",
    "전북특별자치도": "전북", "전라북도": "전북",
    "전라남도": "전남",
    "경상북도": "경북",
    "경상남도": "경남",
    "제주특별자치도": "제주", "제주도": "제주",
    "전남광주통합특별시": "통합",   # 아래에서 구/시·군으로 갈라 광주·전남으로 배정
}
SIDO_FULL = {short: full for short, full, _ in SIDO}
SIDO_SLUG = {short: slug for short, _, slug in SIDO}
SIDO_ORDER = [short for short, _, _ in SIDO]

METRO = {"서울", "부산", "대구", "인천", "광주", "대전", "울산"}

# ---------------------------------------------------------------- 로마자 슬러그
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
    """시·군·구 이름 → 슬러그.  시/군/구 접미사는 짧게 살린다."""
    if token.endswith("시") and len(token) > 1:
        return romanize(token[:-1])
    if token.endswith("군") and len(token) > 1:
        return romanize(token[:-1]) + "-gun"
    if token.endswith("구") and len(token) > 1:
        return romanize(token[:-1]) + "-gu"
    return romanize(token)


# ---------------------------------------------------------------- 수집
def http_json(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
            return json.loads(raw.decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + i * 3)
    raise RuntimeError("요청 실패 %s: %s" % (url, last))


def save_raw(name, obj):
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, name + ".json.gz")
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    return path


def load_raw(name):
    with gzip.open(os.path.join(RAW, name + ".json.gz"), "rt", encoding="utf-8") as f:
        return json.load(f)


def fetch_all():
    meta = http_json(COL_URL)
    cols = meta["tableVO"]["colNmList"]
    total = meta["totalCount"]
    print("항목 %d개 · 전체 %d행" % (len(cols), total))
    rows = []
    page = 1
    while True:
        q = [("colNmList", c) for c in cols]
        q += [("totalCount", str(total)), ("svcTableNm", meta["tableVO"]["svcTableNm"]),
              ("perPage", "10000"), ("page", str(page))]
        url = STD_URL + "?publicDataPk=" + PK + "&" + urllib.parse.urlencode(q)
        chunk = http_json(url)
        if not chunk:
            break
        rows.extend(chunk)
        print("  페이지 %d: %d행 (누적 %d)" % (page, len(chunk), len(rows)))
        if len(rows) >= total:
            break
        page += 1
    save_raw("columlist", meta)
    save_raw("standard", rows)
    return meta, rows


# ---------------------------------------------------------------- 정제 유틸
def clean(s):
    if s is None:
        return ""
    s = str(s).replace("\u3000", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def clean_name(s):
    s = clean(s)
    # 끝에 붙은 구분용 괄호·기호만 정리한다(내용은 그대로 둔다).
    s = re.sub(r"[\s,;·]+$", "", s)
    return s


def parse_addr(row):
    """주소에서 (시·도, 시·군·구, 주소) 를 뽑는다. 잘못된 접두어는 기관명으로 보정."""
    road = clean(row.get("RDNMADR"))
    jibun = clean(row.get("LNMADR"))
    addr = road or jibun
    inst = clean(row.get("INSTT_NM")) or clean(row.get("INSTITUTION_NM"))
    sido = sigungu = None
    tokens = addr.split()
    if tokens:
        key = SIDO_BY_PREFIX.get(tokens[0])
        if key:
            sido = key
            rest = tokens[1:]
        else:
            # 주소 첫 토큰이 깨진 경우(예: "경상남동", "강원특별자치도강릉시") 기관명 사용
            it = inst.split()
            k2 = SIDO_BY_PREFIX.get(it[0]) if it else None
            if k2:
                sido = k2
                rest = it[1:] + tokens[1:]
            else:
                return None
    else:
        it = inst.split()
        k2 = SIDO_BY_PREFIX.get(it[0]) if it else None
        if not k2:
            return None
        sido, rest = k2, it[1:]

    if not rest:
        return None
    first = rest[0]
    if first.endswith("구"):
        sigungu = first
        if sido == "통합":
            sido = "광주"
    elif first.endswith("시") or first.endswith("군"):
        sigungu = first
        if len(rest) > 1 and rest[1].endswith("구") and first.endswith("시"):
            sigungu = first + " " + rest[1]
        if sido == "통합":
            sido = "전남"
    elif sido == "세종":
        sigungu = "세종시"
    else:
        # 도 단위인데 시·군·구가 아닌 경우(드묾) → 기관명 두 번째 토큰 사용
        it = inst.split()
        if len(it) > 1 and (it[1].endswith("시") or it[1].endswith("군") or it[1].endswith("구")):
            sigungu = it[1]
        else:
            return None

    if not sido or not sigungu:
        return None
    full = SIDO_FULL.get(sido, sido)
    shown = addr if addr.startswith(full.split("시")[0][:2]) else " ".join([full] + rest)
    # 표시용 주소: 원문을 살리되 접두어만 표준 시·도 명칭으로 바꾼다.
    shown = " ".join([full] + rest)
    return {"sido": sido, "sigungu": sigungu, "addr": shown, "road": road, "jibun": jibun}


def parse_hours(row):
    def slot(o, c):
        o, c = clean(o), clean(c)
        if not o or not c:
            return None
        if c == "24:00":
            c = "23:59"
        return [o, c]
    days = [d for d in clean(row.get("OPER_DAY")).split("+") if d]
    return {
        "weekday": slot(row.get("WEEKDAY_OPER_OPEN_HHMM"), row.get("WEEKDAY_OPER_COLSE_HHMM")),
        "sat": slot(row.get("SAT_OPER_OPER_OPEN_HHMM"), row.get("SAT_OPER_CLOSE_HHMM")),
        "holiday": slot(row.get("HOLIDAY_OPER_OPEN_HHMM"), row.get("HOLIDAY_CLOSE_OPEN_HHMM")),
        "days": days,
    }


def is_24h(hours):
    wd = hours["weekday"]
    if not wd:
        return False
    o, c = wd
    return o in ("00:00", "00:01") and c in ("23:59", "24:00") and len(hours["days"]) == 3


def closes_late(hours):
    """22시 이후까지 문을 여는 곳(야간 개방)."""
    for key in ("weekday", "sat", "holiday"):
        s = hours[key]
        if not s:
            continue
        o, c = s
        if o in ("00:00", "00:01") or c in ("23:59", "24:00"):
            return True
        try:
            if int(c[:2]) * 60 + int(c[3:]) >= 22 * 60:
                return True
        except ValueError:
            continue
    return False


FREE_NOTE = re.compile(r"(무료|개방)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-raw", action="store_true", help="저장된 원본만 사용")
    args = ap.parse_args()

    os.makedirs(DATA, exist_ok=True)
    if args.from_raw and os.path.exists(os.path.join(RAW, "standard.json.gz")):
        meta = load_raw("columlist")
        rows = load_raw("standard")
    else:
        meta, rows = fetch_all()

    counts = {"source_rows": len(rows)}
    by_fee = {}
    for r in rows:
        by_fee[clean(r.get("PARKINGCHRGE_INFO"))] = by_fee.get(clean(r.get("PARKINGCHRGE_INFO")), 0) + 1
    counts["by_fee"] = by_fee

    kept, mixed, dropped = [], [], {"no_region": 0, "bad_fee": 0, "no_name": 0, "private": 0}
    seen = {}
    for r in rows:
        fee = clean(r.get("PARKINGCHRGE_INFO"))
        if clean(r.get("PRKPLCE_SE")) != "공영":
            dropped["private"] += 1
            continue
        if fee not in ("무료", "혼합", "유료+무료"):
            dropped["bad_fee"] += 1
            continue
        name = clean_name(r.get("PRKPLCE_NM"))
        if not name:
            dropped["no_name"] += 1
            continue
        loc = parse_addr(r)
        if not loc:
            dropped["no_region"] += 1
            continue
        hours = parse_hours(r)
        phone = clean(r.get("PHONE_NUMBER"))
        digits = re.sub(r"\D", "", phone)
        if not digits or len(set(digits)) <= 1 or phone.count("0") >= max(6, len(digits) * 0.6):
            phone = ""   # 02-000-0000 같은 자리표시자 제거
        rec = {
            "no": clean(r.get("PRKPLCE_NO")),
            "name": name,
            "sido": loc["sido"],
            "sigungu": loc["sigungu"],
            "addr": loc["addr"],
            "road_addr": loc["road"],
            "type": clean(r.get("PRKPLCE_TYPE")) or "기타",
            "spaces": int(clean(r.get("PRKCMPRT")).replace(",", "") or 0),
            "days": hours["days"],
            "hours": {"weekday": hours["weekday"], "sat": hours["sat"], "holiday": hours["holiday"],
                      "days": hours["days"]},
            "phone": phone,
            "inst": clean(r.get("INSTITUTION_NM")) or clean(r.get("INSTT_NM")),
            "enforce": clean(r.get("ENFORCE_SE")),
            "disabled": 1 if clean(r.get("PWDBS_PPK_ZONE_YN")).upper() in ("Y", "1", "TRUE") else 0,
            "basic_time": clean(r.get("BASIC_TIME")),
            "basic_charge": clean(r.get("BASIC_CHARGE")),
            "day_ticket": clean(r.get("DAY_CMMTKT")),
            "month_ticket": clean(r.get("MONTH_CMMTKT")),
            "note": clean(r.get("SPCMNT")),
            "ref_date": clean(r.get("REFERENCE_DATE")),
            "src": clean(r.get("INSTT_NM")),
        }
        try:
            lat, lng = float(r.get("LATITUDE")), float(r.get("LONGITUDE"))
            if 33.0 < lat < 39.0 and 124.0 < lng < 132.0:
                rec["lat"], rec["lng"] = round(lat, 6), round(lng, 6)
        except (TypeError, ValueError):
            pass

        if fee == "무료":
            key = (rec["no"], rec["name"], rec["addr"].split(" ", 1)[-1])
            prev = seen.get(key)
            if prev is not None:
                # 같은 주차장이 두 번 들어온 경우 → 기준일자·좌표·전화가 나은 쪽을 남긴다.
                old = kept[prev]
                better = (rec["ref_date"], "lat" in rec, bool(rec["phone"])) > \
                         (old["ref_date"], "lat" in old, bool(old["phone"]))
                if better:
                    kept[prev] = rec
                counts["duplicates_removed"] = counts.get("duplicates_removed", 0) + 1
                continue
            seen[key] = len(kept)
            kept.append(rec)
        else:
            if FREE_NOTE.search(rec.get("note", "")):
                mixed.append(rec)

    # 주차면·이름 기준 정렬용 키
    for i, rec in enumerate(kept):
        rec["id"] = i + 1
    kept.sort(key=lambda x: (SIDO_ORDER.index(x["sido"]), x["sigungu"], x["name"]))

    def enrich(rec, fee):
        h = rec["hours"]
        rec["fee"] = fee
        rec["open24"] = is_24h(h)
        rec["night"] = closes_late(h)
        rec["weekend"] = bool({"토요일", "공휴일"} & set(rec["days"]))
        rec["no_enforce"] = rec["enforce"] == "미시행"

    for rec in kept:
        enrich(rec, "무료")
    mixed.sort(key=lambda x: (SIDO_ORDER.index(x["sido"]), x["sigungu"], x["name"]))
    for rec in mixed:
        enrich(rec, "부분")

    # ------------------------------------------------------------ 지역 집계
    regions = []
    for sido in SIDO_ORDER:
        lots = [r for r in kept if r["sido"] == sido]
        if not lots:
            continue
        groups = {}
        for r in lots:
            groups.setdefault(r["sigungu"], []).append(r)
        sg_list = []
        for sg, items in groups.items():
            slug_tail = "-".join(token_slug(t) for t in sg.split())
            sg_list.append({
                "name": sg,
                "slug": SIDO_SLUG[sido] + "-" + slug_tail,
                "count": len(items),
                "spaces": sum(i["spaces"] for i in items),
                "open24": sum(1 for i in items if i["open24"]),
            })
        sg_list.sort(key=lambda x: (-x["count"], x["name"]))
        regions.append({
            "sido": sido,
            "full": SIDO_FULL[sido],
            "slug": SIDO_SLUG[sido],
            "count": len(lots),
            "spaces": sum(i["spaces"] for i in lots),
            "open24": sum(1 for i in lots if i["open24"]),
            "sigungu": sg_list,
        })

    # 슬러그 충돌 확인
    slugs = [g["slug"] for s in regions for g in s["sigungu"]]
    dup = {s for s in slugs if slugs.count(s) > 1}
    if dup:
        raise SystemExit("지역 슬러그 충돌: %s" % sorted(dup))

    total_spaces = sum(r["spaces"] for r in kept)
    refs = sorted(r["ref_date"] for r in kept if r["ref_date"])
    meta_out = {
        "name": "전국주차장정보표준데이터 (공영·무료)",
        "provider": "행정안전부 공공데이터포털 · 지방자치단체 제공",
        "dataset_id": PK,
        "page_url": PAGE_URL,
        "data_api": STD_URL + "?publicDataPk=" + PK,
        "license": "공공데이터포털 이용허락범위(출처 표시)",
        "collected_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "reference_month": "2026년 11월",
        "reference_date_range": [refs[0], refs[-1]] if refs else [],
        "counts": {
            "source_rows": counts["source_rows"],
            "kept_free_public": len(kept),
            "partial_free": len(mixed),
            "duplicates_removed": counts.get("duplicates_removed", 0),
            "dropped": dropped,
            "by_fee": by_fee,
            "total_spaces": total_spaces,
            "open24": sum(1 for r in kept if r["open24"]),
            "night": sum(1 for r in kept if r["night"]),
            "weekend": sum(1 for r in kept if r["weekend"]),
            "no_enforce": sum(1 for r in kept if r["no_enforce"]),
            "by_type": {t: sum(1 for r in kept if r["type"] == t) for t in ("노외", "노상", "부설")},
            "sido": len(regions),
            "sigungu": sum(len(s["sigungu"]) for s in regions),
        },
        "files": {"json": "data/parking.json", "csv": "data/parking.csv",
                  "regions": "data/regions.json", "raw": "data/raw/standard.json.gz"},
        "note": "공공데이터포털 표준데이터에 등록된 사실 정보만 정리했습니다. "
                "요금·운영시간은 지자체가 입력한 기준일자 시점 값이라 현장과 다를 수 있습니다.",
    }

    with open(os.path.join(DATA, "parking.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta_out, "lots": kept, "partial": mixed}, f, ensure_ascii=False)
    with open(os.path.join(DATA, "regions.json"), "w", encoding="utf-8") as f:
        json.dump(regions, f, ensure_ascii=False)
    with open(os.path.join(DATA, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta_out, f, ensure_ascii=False, indent=1)

    # CSV (사이트 내려받기용)
    import csv
    cols = ["id", "sido", "sigungu", "name", "type", "spaces", "addr", "road_addr",
            "phone", "inst", "days", "weekday_open", "weekday_close", "sat_open", "sat_close",
            "holiday_open", "holiday_close", "enforce", "disabled", "fee", "note", "ref_date", "no"]
    with open(os.path.join(DATA, "parking.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in kept:
            h = r["hours"]
            w.writerow([
                r["id"], r["sido"], r["sigungu"], r["name"], r["type"], r["spaces"], r["addr"],
                r["road_addr"], r["phone"], r["inst"], "+".join(r["days"]),
                (h["weekday"] or ["", ""])[0], (h["weekday"] or ["", ""])[1],
                (h["sat"] or ["", ""])[0], (h["sat"] or ["", ""])[1],
                (h["holiday"] or ["", ""])[0], (h["holiday"] or ["", ""])[1],
                r["enforce"], "Y" if r["disabled"] else "", r["fee"], r["note"], r["ref_date"], r["no"],
            ])

    c = meta_out["counts"]
    print("수집 %d행 → 무료 공영 %d곳 (중복 %d 제외), 부분 무료 %d곳"
          % (c["source_rows"], c["kept_free_public"], c["duplicates_removed"], c["partial_free"]))
    print("제외:", dropped)
    print("시·도 %d / 시·군·구 %d / 주차면 %d면" % (c["sido"], c["sigungu"], c["total_spaces"]))
    print("24시간 %d · 야간 %d · 주말 %d · 단속미시행 %d" % (c["open24"], c["night"], c["weekend"], c["no_enforce"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
