/* ============================================================
   무료주차찾기 — 메인 검색 / 지역 필터 / 운영 상태 계산
   모든 계산은 브라우저 안에서만 이루어집니다.
   ============================================================ */
(function () {
  "use strict";

  var WEEK = ["일", "월", "화", "수", "목", "금", "토"];
  var DAY_LABEL = { weekday: "평일", sat: "토요일", holiday: "공휴일" };
  var HAS_MAP = !!document.getElementById("map");   // 지역 페이지에 전체 지도가 있는지

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function num(v) { return Number(v || 0).toLocaleString("ko-KR"); }

  /* ---------------- 한국 시간 ---------------- */
  function kstNow() {
    var parts = new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Seoul", hour12: false,
      weekday: "short", hour: "2-digit", minute: "2-digit"
    }).formatToParts(new Date());
    var get = function (t) { for (var i = 0; i < parts.length; i++) if (parts[i].type === t) return parts[i].value; return ""; };
    var wd = get("weekday");
    var days = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
    var h = parseInt(get("hour"), 10) % 24;
    var m = parseInt(get("minute"), 10);
    return { dow: days[wd] || 0, minutes: h * 60 + m, label: WEEK[days[wd] || 0] };
  }

  function parseSlot(text) {
    if (!text) return null;
    var p = text.split("-");
    if (p.length !== 2 || !p[0] || !p[1]) return null;
    var a = p[0].split(":"), b = p[1].split(":");
    if (a.length !== 2 || b.length !== 2) return null;
    return { open: (+a[0]) * 60 + (+a[1]), close: (+b[0]) * 60 + (+b[1]), openText: p[0], closeText: p[1] };
  }

  function statusFor(days, hoursStr, now) {
    // days: ["평일","토요일","공휴일"] / hoursStr: "00:00-23:59|00:00-23:59|00:00-23:59"
    var key = now.dow === 0 ? "holiday" : (now.dow === 6 ? "sat" : "weekday");
    var need = key === "holiday" ? "공휴일" : (key === "sat" ? "토요일" : "평일");
    var list = days || [];
    if (list.indexOf(need) === -1) {
      return { cls: "closed", text: now.dow === 0 ? "일요일 미운영" : "오늘 미운영", title: need + " 운영 없음" };
    }
    var idx = key === "weekday" ? 0 : (key === "sat" ? 1 : 2);
    var slot = parseSlot((hoursStr || "").split("|")[idx]);
    if (!slot) return { cls: "", text: "운영시간 확인", title: "등록된 운영시간 없음" };
    if (slot.open === slot.close) return { cls: "", text: "운영시간 확인", title: "운영시간이 00:00~00:00으로 등록됨" };
    var overnight = slot.close <= slot.open;
    var openNow = overnight
      ? (now.minutes >= slot.open || now.minutes < slot.close)
      : (now.minutes >= slot.open && now.minutes < slot.close);
    if (slot.open === 0 && slot.close >= 23 * 60 + 59) {
      return { cls: "open", text: "24시간 개방", title: "지자체 등록 기준 24시간" };
    }
    if (openNow) return { cls: "open", text: "지금 운영 중", title: now.label + "요일 " + slot.openText + "–" + slot.closeText };
    if (now.minutes < slot.open) return { cls: "before", text: slot.openText + " 오픈", title: now.label + "요일 " + slot.openText + "–" + slot.closeText };
    return { cls: "closed", text: "오늘 운영 종료", title: now.label + "요일 " + slot.openText + "–" + slot.closeText };
  }

  function paintStatus(root, now) {
    $$(".status-slot", root || document).forEach(function (el) {
      if (el.dataset.done) return;
      var st = statusFor((el.dataset.days || "").split(","), el.dataset.h || "", now);
      el.textContent = st.text;
      el.className = "status " + st.cls;
      if (st.title) el.title = st.title;
      el.dataset.done = "1";
    });
  }

  /* ---------------- 공통 카드 렌더 ---------------- */
  function hoursText(slot) {
    if (!slot || slot.length !== 2) return "";
    var o = slot[0], c = slot[1];
    if (!o || !c || o === c) return "";
    if ((o === "00:00" || o === "00:01") && (c === "23:59" || c === "24:00")) return "24시간";
    return o + "–" + c;
  }

  function lotBadges(l) {
    var b = ['<span class="badge mint">무료</span>'];
    if (l.o) b.push('<span class="badge mint">24시간</span>');
    else if (l.ni) b.push('<span class="badge amber">야간 개방</span>');
    if (l.t) b.push('<span class="badge">' + esc(l.t) + "</span>");
    if (l.ne) b.push('<span class="badge gray">단속 미시행</span>');
    if (l.g) b.push('<span class="badge gray">장애인 구역</span>');
    return b.join("");
  }

  function lotCard(l, slug, distance) {
    var q = encodeURIComponent(l.n + " " + l.a);
    var hoursRows = ["weekday", "sat", "holiday"].map(function (k) {
      var t = hoursText(l.w && l.w[k]);
      return '<div><dt>' + DAY_LABEL[k] + '</dt><dd class="' + (t ? "" : "off") + '">' + esc(t || "미운영") + "</dd></div>";
    }).join("");
    var tel = "";
    if (l.p && /^[0-9\-() ]{7,}$/.test(l.p)) {
      tel = '<a class="btn tel" href="tel:' + esc(l.p.replace(/[^0-9+]/g, "")) + '">전화 ' + esc(l.p) + "</a>";
    }
    var dist = distance ? '<span>내 위치에서 <b>' + distance + "</b></span>" : "";
    return '<article class="lot" id="lot-' + l.i + '" data-id="' + l.i + '">' +
      '<div class="lot-top"><div><h3>' + esc(l.n) + '</h3><div class="badges">' + lotBadges(l) + "</div></div>" +
      '<span class="status status-slot" data-days="' + esc((l.d || []).join(",")) + '" data-h="' +
      esc(["weekday", "sat", "holiday"].map(function (k) { var s = l.w && l.w[k]; return s ? s[0] + "-" + s[1] : ""; }).join("|")) +
      '">운영시간 확인</span></div>' +
      '<p class="addr">' + esc(l.a) + "</p>" +
      '<div class="lot-meta"><span>주차면 <b>' + (l.s ? num(l.s) + "면" : "미기재") + "</b></span>" +
      (l.m ? "<span>관리 " + esc(l.m) + "</span>" : "") +
      "<span>" + (l.ne ? "단속 미시행" : (l.e ? "단속 " + esc(l.e) : "단속 정보 없음")) + "</span>" + dist + "</div>" +
      '<dl class="hours">' + hoursRows + "</dl>" +
      '<div class="lot-actions"><a class="btn primary" target="_blank" rel="noopener nofollow" href="https://map.naver.com/p/search/' + q + '">네이버지도</a>' +
      '<a class="btn" target="_blank" rel="noopener nofollow" href="https://map.kakao.com/link/search/' + q + '">카카오맵</a>' +
      (HAS_MAP && l.y && l.x ? '<button class="btn ghost map-jump" type="button" data-id="' + esc(l.i) + '">지도에서 보기</button>' : "") +
      tel + "</div></article>";
  }

  function distanceKm(a, b) {
    var R = 6371, dLat = (b.lat - a.lat) * Math.PI / 180, dLng = (b.lng - a.lng) * Math.PI / 180;
    var la1 = a.lat * Math.PI / 180, la2 = b.lat * Math.PI / 180;
    var h = Math.sin(dLat / 2) * Math.sin(dLat / 2) + Math.cos(la1) * Math.cos(la2) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.sqrt(h));
  }

  /* ================================================================
     지역 페이지
     ================================================================ */
  function initRegion() {
    var holder = document.getElementById("region-data");
    var listEl = $("#lot-list");
    if (!holder || !listEl) return;
    var data;
    try { data = JSON.parse(holder.textContent); } catch (e) { return; }
    var lots = data.lots || [];
    var state = { q: "", filters: {}, sort: "size", page: 1, size: 40, coords: null };
    var now = kstNow();

    var moreBtn = $("#region-more"), emptyEl = $("#region-empty"),
        countEl = $("#region-count"), shownEl = $("#region-shown"),
        qEl = $("#region-q"), sortEl = $("#region-sort");

    function matches(l) {
      var f = state.filters;
      if (f["24"] && !l.o) return false;
      if (f.night && !l.ni) return false;
      if (f.weekend && !(l.d || []).some(function (d) { return d === "토요일" || d === "공휴일"; })) return false;
      if (f.road && l.t !== "노상") return false;
      if (f.off && l.t !== "노외") return false;
      if (f.etc && l.t !== "부설") return false;
      if (state.q) {
        var q = state.q.toLowerCase();
        if ((l.n + " " + l.a + " " + l.m).toLowerCase().indexOf(q) === -1) return false;
      }
      return true;
    }

    function filtered() {
      var arr = lots.filter(matches);
      if (state.sort === "name") {
        arr.sort(function (a, b) { return a.n.localeCompare(b.n, "ko"); });
      } else if (state.sort === "near" && state.coords) {
        arr.forEach(function (l) {
          l._d = (l.y && l.x) ? distanceKm(state.coords, { lat: l.y, lng: l.x }) : Infinity;
        });
        arr.sort(function (a, b) { return a._d - b._d; });
      } else {
        arr.sort(function (a, b) { return (b.s - a.s) || a.n.localeCompare(b.n, "ko"); });
      }
      return arr;
    }

    function render() {
      var arr = filtered();
      var show = arr.slice(0, state.page * state.size);
      listEl.innerHTML = show.map(function (l) {
        var d = (state.sort === "near" && l._d != null && isFinite(l._d))
          ? (l._d < 1 ? Math.round(l._d * 1000) + "m" : l._d.toFixed(1) + "km") : "";
        return lotCard(l, data.slug, d);
      }).join("");
      paintStatus(listEl, now);
      if (shownEl) shownEl.textContent = arr.length ? "전체 " + num(arr.length) + "곳 중 " + num(show.length) + "곳 표시" : "0곳";
      if (emptyEl) emptyEl.hidden = arr.length !== 0;
      if (moreBtn) moreBtn.hidden = show.length >= arr.length;
      // 전체 지도 핀을 검색어·필터 결과와 맞춘다 (static/map.js)
      if (window.__regionMapSync) window.__regionMapSync(arr, state.q);
    }

    if (qEl) {
      var t = null;
      qEl.addEventListener("input", function () {
        clearTimeout(t);
        t = setTimeout(function () {
          state.q = qEl.value.trim();
          state.page = 1;
          render();
        }, 140);
      });
      var params = new URLSearchParams(location.search);
      var pre = params.get("q");
      if (pre) {
        qEl.value = pre;
        state.q = pre.trim();
      }
    }
    if (sortEl) {
      sortEl.addEventListener("change", function () {
        state.sort = sortEl.value;
        if (state.sort === "near" && !state.coords && navigator.geolocation) {
          navigator.geolocation.getCurrentPosition(function (pos) {
            state.coords = { lat: pos.coords.latitude, lng: pos.coords.longitude };
            state.page = 1;
            render();
          }, function () {
            sortEl.value = "size";
            state.sort = "size";
            alert("위치를 사용할 수 없어 주차면 많은 순으로 보여드립니다. 브라우저의 위치 권한을 확인해 주세요.");
            render();
          }, { timeout: 8000, maximumAge: 300000 });
        }
        state.page = 1;
        render();
      });
    }
    $$("#region-filters .chip").forEach(function (chip) {
      chip.addEventListener("click", function () {
        var key = chip.dataset.filter;
        state.filters[key] = !state.filters[key];
        chip.setAttribute("aria-pressed", state.filters[key] ? "true" : "false");
        state.page = 1;
        render();
      });
    });
    if (moreBtn) {
      moreBtn.addEventListener("click", function () {
        state.page += 1;
        render();
      });
    }
    render();
  }

  /* ================================================================
     메인 페이지 — 전국 검색
     ================================================================ */
  function initIndex() {
    var form = $("#search-form");
    if (!form) return;
    var sidoEl = $("#sido"), sgEl = $("#sigungu"), qEl = $("#q");
    var tree = window.__REGION_TREE__ || {};
    var results = $("#search-results"), listEl = $("#search-list"), countEl = $("#search-count"),
        titleEl = $("#search-title"), moreEl = $("#search-more"), emptyEl = $("#search-empty");

    var state = { q: "", sido: "", sigunguSlug: "", filter: "all", page: 1, size: 24, idx: null, loading: false, pending: false };

    function fillSigungu() {
      var sido = sidoEl.value;
      sgEl.innerHTML = "";
      if (!sido) {
        sgEl.innerHTML = '<option value="">시·도를 먼저 선택</option>';
        sgEl.disabled = true;
        return;
      }
      var rows = tree[sido] || [];
      sgEl.disabled = false;
      sgEl.innerHTML = '<option value="">전체 ' + esc(sido) + '</option>' +
        rows.map(function (r) { return '<option value="' + esc(r[1]) + '">' + esc(r[0]) + " (" + num(r[2]) + "곳)</option>"; }).join("");
    }

    function loadIndex(cb) {
      if (state.idx) { cb(); return; }
      if (state.loading) { state.pending = true; return; }
      state.loading = true;
      if (countEl) countEl.textContent = "전국 자료를 불러오는 중…";
      fetch("static/search-index.json")
        .then(function (r) { return r.json(); })
        .then(function (d) { state.idx = d.lots || []; state.loading = false; if (state.pending) { state.pending = false; } cb(); })
        .catch(function () {
          state.loading = false;
          if (countEl) countEl.textContent = "검색 자료를 불러오지 못했습니다. 지역별 목록을 이용해 주세요.";
        });
    }

    function passesFlags(row) {
      var flags = row[9] || 0;
      var t = state.filter;
      if (t === "all") return true;
      if (t === "24") return !!(flags & 1);
      if (t === "night") return !!(flags & 2);
      if (t === "weekend") return !!(flags & 4);
      if (t === "road") return row[5] === "노상";
      if (t === "off") return row[5] === "노외";
      return true;
    }

    function run() {
      loadIndex(function () {
        if (!state.idx) return;
        var q = state.q.toLowerCase();
        var out = state.idx.filter(function (row) {
          if (state.sido && row[2] !== state.sido) return false;
          if (state.sigunguSlug && row[4] !== state.sigunguSlug) return false;
          if (!passesFlags(row)) return false;
          if (q && (row[0] + " " + row[1] + " " + row[3]).toLowerCase().indexOf(q) === -1) return false;
          return true;
        });
        out.sort(function (a, b) { return (b[6] - a[6]) || a[0].localeCompare(b[0], "ko"); });
        state.out = out;
        state.page = 1;
        paint();
      });
    }

    function paint() {
      var out = state.out || [];
      var show = out.slice(0, state.page * state.size);
      results.hidden = false;
      if (titleEl) {
        var who = state.sido ? (state.sigunguSlug ? "" : state.sido) : "전국";
        titleEl.textContent = (state.q ? "'" + state.q + "' " : "") + (who ? who + " " : "") + "검색 결과";
      }
      if (countEl) countEl.innerHTML = "총 <b>" + num(out.length) + "</b>곳";
      listEl.innerHTML = show.map(function (row) {
        var flags = row[9] || 0;
        var b = [];
        if (flags & 1) b.push('<span class="badge mint">24시간</span>');
        else if (flags & 2) b.push('<span class="badge amber">야간 개방</span>');
        b.push('<span class="badge">' + esc(row[5]) + "</span>");
        if (flags & 8) b.push('<span class="badge gray">단속 미시행</span>');
        return '<article class="lot">' +
          '<div class="lot-top"><div><h3>' + esc(row[0]) + '</h3><div class="badges">' + b.join("") + "</div></div></div>" +
          '<p class="addr">' + esc(row[1]) + "</p>" +
          '<div class="lot-meta"><span>' + esc(row[2]) + " " + esc(row[3]) + "</span><span>주차면 <b>" + (row[6] ? num(row[6]) + "면" : "미기재") + "</b></span></div>" +
          '<div class="lot-actions"><a class="btn primary" href="regions/' + esc(row[4]) + '.html?q=' + encodeURIComponent(row[0]) + '#lot-list">목록에서 보기</a>' +
          '<a class="btn" target="_blank" rel="noopener nofollow" href="https://map.naver.com/p/search/' + encodeURIComponent(row[0] + " " + row[1]) + '">네이버지도</a></div></article>';
      }).join("");
      if (emptyEl) emptyEl.hidden = out.length !== 0;
      if (moreEl) moreEl.hidden = show.length >= out.length;
      results.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    if (sidoEl) {
      sidoEl.addEventListener("change", function () {
        fillSigungu();
        state.sido = sidoEl.value;
        state.sigunguSlug = "";
        if (!state.sido) return;
        if (!state.q && !anyFilter()) {
          // 시·도만 골랐을 때는 지역 페이지로 바로 보낸다.
          var slug = { "서울": "seoul", "부산": "busan", "대구": "daegu", "인천": "incheon", "광주": "gwangju", "대전": "daejeon", "울산": "ulsan", "세종": "sejong", "경기": "gyeonggi", "강원": "gangwon", "충북": "chungbuk", "충남": "chungnam", "전북": "jeonbuk", "전남": "jeonnam", "경북": "gyeongbuk", "경남": "gyeongnam", "제주": "jeju" }[state.sido];
          if (slug) location.href = "regions/" + slug + ".html";
        }
      });
    }
    if (sgEl) {
      sgEl.addEventListener("change", function () {
        state.sigunguSlug = sgEl.value;
        if (state.sigunguSlug) location.href = "regions/" + state.sigunguSlug + ".html";
      });
    }
    if (qEl) {
      var t = null;
      qEl.addEventListener("input", function () {
        clearTimeout(t);
        t = setTimeout(function () {
          state.q = qEl.value.trim();
          if (state.q.length >= 1) run();
        }, 260);
      });
    }
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      state.q = qEl.value.trim();
      state.sido = sidoEl.value;
      run();
    });
    function anyFilter() { return state.filter !== "all"; }
    $$("#quick-filters .chip").forEach(function (chip) {
      chip.addEventListener("click", function () {
        $$("#quick-filters .chip").forEach(function (c) { c.setAttribute("aria-pressed", "false"); });
        chip.setAttribute("aria-pressed", "true");
        state.filter = chip.dataset.filter;
        run();
      });
    });
    if (moreEl) {
      moreEl.addEventListener("click", function () { state.page += 1; paint(); });
    }
    fillSigungu();
  }

  document.addEventListener("DOMContentLoaded", function () {
    paintStatus(document, kstNow());
    initRegion();
    initIndex();
  });
})();
