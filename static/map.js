/* ============================================================
   무료주차찾기 — 지역 페이지 전체 지도
   Leaflet 1.9.4(로컬 벤더링) + OpenStreetMap 타일.
   지역 페이지의 #region-data 를 그대로 읽어 핀을 만들고,
   검색·필터·정렬 결과(app.js render)와 핀을 실시간으로 맞춘다.
   ============================================================ */
(function () {
  "use strict";

  var holder = document.getElementById("region-data");
  var mapEl = document.getElementById("map");
  if (!holder || !mapEl || typeof L === "undefined") return;

  var data;
  try { data = JSON.parse(holder.textContent); } catch (e) { return; }
  if (!data || !data.lots) return;

  var lots = data.lots.filter(function (l) { return l.y && l.x; });
  if (!lots.length) return;

  var BY_ID = {};
  lots.forEach(function (l) { BY_ID[String(l.i)] = l; });

  /* ---------------- 공통 유틸 ---------------- */
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function num(v) {
    try { return Number(v || 0).toLocaleString("ko-KR"); } catch (e) { return String(v || 0); }
  }
  function searchUrl(host, lot) {
    return host + encodeURIComponent((lot.n || "") + " " + (lot.a || ""));
  }
  function hoursText(lot) {
    if (lot.o) return "24시간";
    var h = lot.w && lot.w.weekday;
    if (h && h[0] && h[1] && h[0] !== h[1]) {
      if ((h[0] === "00:00" || h[0] === "00:01") && (h[1] === "23:59" || h[1] === "24:00")) return "24시간";
      return h[0] + "–" + h[1];
    }
    return "운영시간 확인";
  }

  /* ---------------- 지도 ---------------- */
  var map = L.map("map", {
    zoomControl: true,
    scrollWheelZoom: false,   // 페이지 스크롤을 방해하지 않도록 휠 확대는 끔
    zoomSnap: 0.25,           // 화면에 핀이 꽉 차도록 소수 단계 확대 허용
    zoomDelta: 0.5,
    attributionControl: true
  });
  if (map.zoomControl) map.zoomControl.setPosition("topright");

  var tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'
  }).addTo(map);

  /* ---------------- 말풍선 ---------------- */
  function popupHtml(lot) {
    var badges = '<span class="badge mint">무료</span>';
    if (lot.o) badges += '<span class="badge mint">24시간</span>';
    if (lot.t) badges += '<span class="badge">' + esc(lot.t) + "</span>";
    if (lot.ne) badges += '<span class="badge gray">단속 미시행</span>';
    return '' +
      '<div class="pp">' +
        '<p class="pp-name">' + esc(lot.n) + "</p>" +
        '<div class="pp-badges">' + badges + "</div>" +
        '<p class="pp-addr">' + esc(lot.a) + "</p>" +
        '<dl class="pp-facts">' +
          "<div><dt>주차면</dt><dd>" + (lot.s ? num(lot.s) + "면" : "미기재") + "</dd></div>" +
          "<div><dt>운영시간</dt><dd>" + esc(hoursText(lot)) + "</dd></div>" +
        "</dl>" +
        '<div class="pp-actions">' +
          '<a class="btn primary" target="_blank" rel="noopener nofollow" href="' + esc(searchUrl("https://map.naver.com/p/search/", lot)) + '">네이버지도</a>' +
          '<a class="btn" target="_blank" rel="noopener nofollow" href="' + esc(searchUrl("https://map.kakao.com/link/search/", lot)) + '">카카오맵</a>' +
          '<a class="btn ghost" href="#lot-' + esc(lot.i) + '" data-jump="' + esc(lot.i) + '">자세히</a>' +
        "</div>" +
      "</div>";
  }

  /* ---------------- 핀 ---------------- */
  var markers = {};
  var lotsWithPin = [];

  lots.forEach(function (lot) {
    var icon = L.divIcon({
      className: "pin-wrap",
      html: '<span class="pin-dot ' + (lot.o ? "pin-24" : "pin-day") + '">' + (lot.o ? "24" : "P") + "</span>",
      iconSize: [24, 24],
      iconAnchor: [12, 12],
      popupAnchor: [0, -13]
    });
    var m = L.marker([lot.y, lot.x], {
      icon: icon,
      title: lot.n + (lot.s ? " (" + num(lot.s) + "면)" : ""),
      riseOnHover: true,
      keyboard: true,
      alt: lot.n
    });
    m.bindPopup(popupHtml(lot), { maxWidth: 292, minWidth: 272, closeButton: true, autoPanPadding: [26, 26] });
    m.on("click", function () { setActive(lot.i); });
    m.on("popupopen", function () { setActive(lot.i); });
    m.on("popupclose", function () { if (String(activeId) === String(lot.i)) setActive(null); });
    m.addTo(map);
    markers[String(lot.i)] = m;
    lotsWithPin.push(lot);
  });

  /* ---------------- 활성 표시(핀 ↔ 카드) ---------------- */
  var activeId = null;

  function setActive(id) {
    activeId = id;
    Object.keys(markers).forEach(function (k) {
      var el = markers[k].getElement && markers[k].getElement();
      var dot = el && el.querySelector(".pin-dot");
      if (dot) dot.classList.toggle("active", String(k) === String(id));
    });
    var prev = document.querySelectorAll("#lot-list .lot.is-active");
    Array.prototype.forEach.call(prev, function (el) { el.classList.remove("is-active"); });
    if (id != null) {
      var card = document.getElementById("lot-" + id);
      if (card) card.classList.add("is-active");
    }
  }

  /* ---------------- 멀리 떨어진 묶음(섬 등) ---------------- */
  function median(arr) {
    var a = arr.slice().sort(function (x, y) { return x - y; });
    var m = Math.floor(a.length / 2);
    return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
  }
  function distKm(lat1, lng1, lat2, lng2) {
    var R = 6371;
    var dLat = (lat2 - lat1) * Math.PI / 180, dLng = (lng2 - lng1) * Math.PI / 180;
    var la1 = lat1 * Math.PI / 180, la2 = lat2 * Math.PI / 180;
    var h = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(la1) * Math.cos(la2) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.sqrt(h));
  }

  var farLots = [];
  (function findFarLots() {
    if (lotsWithPin.length < 4) return;
    var cLat = median(lotsWithPin.map(function (l) { return l.y; }));
    var cLng = median(lotsWithPin.map(function (l) { return l.x; }));
    var ds = lotsWithPin.map(function (l) { return distKm(cLat, cLng, l.y, l.x); });
    var d50 = median(ds);
    var threshold = Math.max(8, d50 * 5);   // 중심에서 8km 이상 + 통상 범위의 5배를 넘으면 별도 묶음
    var cand = lotsWithPin.filter(function (l, i) { return ds[i] > threshold; });
    // 멀리 떨어진 곳이 소수(섬 등)일 때만 따로 묶는다. 지역 전체가 넓게 퍼진 경우는 전체를 보여준다.
    var cap = Math.max(3, Math.min(12, Math.round(lotsWithPin.length * 0.15)));
    if (!cand.length || cand.length > cap) return;
    farLots = cand;
  })();

  function farLabel() {
    if (!farLots.length) return "";
    var heads = farLots.map(function (l) { return (l.n || "").replace(/\s+/g, "").slice(0, 2); });
    var same = heads[0] && heads.every(function (h) { return h === heads[0]; });
    return (same ? heads[0] : "멀리 있는") + " " + farLots.length + "곳";
  }

  var farIds = farLots.map(function (l) { return String(l.i); });

  function visibleLots() {
    return lotsWithPin.filter(function (l) { return map.hasLayer(markers[String(l.i)]); });
  }
  function fitTo(list, animate) {
    if (!list.length) return;
    if (list.length === 1) {
      map.setView([list[0].y, list[0].x], 16, { animate: !!animate });
      return;
    }
    var bounds = L.latLngBounds(list.map(function (l) { return [l.y, l.x]; }));
    map.fitBounds(bounds, { padding: [34, 34], maxZoom: 16, animate: !!animate });
  }
  function fitNear(animate) {
    var v = visibleLots();
    var base = v.filter(function (l) { return farIds.indexOf(String(l.i)) < 0; });
    fitTo(base.length ? base : (v.length ? v : lotsWithPin), animate);
  }

  /* ---------------- 지도 단추 ---------------- */
  var btns = document.getElementById("map-btns");
  if (btns) {
    btns.innerHTML = "";
    if (farLots.length) {
      var bFar = document.createElement("button");
      bFar.type = "button";
      bFar.className = "map-fit";
      bFar.id = "map-fit-far";
      bFar.title = farLabel() + "만 보기";
      bFar.textContent = farLabel();
      bFar.addEventListener("click", function () {
        var v = visibleLots().filter(function (l) { return farIds.indexOf(String(l.i)) >= 0; });
        fitTo(v.length ? v : farLots, true);
      });
      btns.appendChild(bFar);
    }
    var bAll = document.createElement("button");
    bAll.type = "button";
    bAll.className = "map-fit";
    bAll.id = "map-fit-all";
    bAll.title = "현재 목록의 주차장 전체 보기";
    bAll.textContent = "전체 보기";
    bAll.addEventListener("click", function () {
      var v = visibleLots();
      fitTo(v.length ? v : lotsWithPin, true);
    });
    btns.appendChild(bAll);
  }

  var noteEl = document.getElementById("map-note");
  if (noteEl && farLots.length) {
    noteEl.textContent = farLots.length + "곳은 지도 바깥으로 멀리 떨어져 있어 기본 화면에 담지 않았습니다. 위의 「" +
      farLabel() + "」·「전체 보기」 단추로 함께 볼 수 있어요.";
  }

  /* ---------------- 말풍선 [자세히] → 목록 카드 ---------------- */
  function focusCard(id) {
    var card = document.getElementById("lot-" + id);
    if (!card) return false;
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    setActive(id);
    return true;
  }
  function jumpToCard(id) {
    if (focusCard(id)) return;
    var q = document.getElementById("region-q");
    var lot = BY_ID[String(id)];
    if (!q || !lot) {
      var list = document.getElementById("lot-list");
      if (list) list.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    // 아직 목록에 그려지지 않은 카드라면 주차장 이름으로 검색해 카드를 만든다.
    q.value = lot.n;
    q.dispatchEvent(new Event("input", { bubbles: true }));
    setTimeout(function () {
      if (!focusCard(id)) {
        var list = document.getElementById("lot-list");
        if (list) list.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    }, 280);
  }

  map.on("popupopen", function (e) {
    var node = e.popup.getElement();
    if (!node) return;
    var jump = node.querySelector("[data-jump]");
    if (jump) {
      jump.addEventListener("click", function (ev) {
        ev.preventDefault();
        jumpToCard(jump.getAttribute("data-jump"));
      });
    }
  });

  /* ---------------- 목록 카드 [지도에서 보기] → 핀 ---------------- */
  document.addEventListener("click", function (ev) {
    var btn = ev.target && ev.target.closest ? ev.target.closest(".map-jump") : null;
    if (!btn) return;
    ev.preventDefault();
    var id = btn.getAttribute("data-id");
    var m = markers[String(id)];
    if (!m) return;
    if (!map.hasLayer(m)) m.addTo(map);
    var panel = document.getElementById("map-panel");
    if (panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
    map.setView(m.getLatLng(), Math.max(map.getZoom(), 15), { animate: true });
    m.openPopup();
    setActive(id);
  });

  /* ---------------- app.js 필터·검색과 핀 동기화 ---------------- */
  var visEl = document.getElementById("map-visible");
  var lastQ = "";

  window.__regionMapSync = function (arr, q) {
    var ids = {};
    (arr || []).forEach(function (l) { ids[String(l.i)] = true; });
    var shown = 0;
    lotsWithPin.forEach(function (l) {
      var id = String(l.i);
      var m = markers[id];
      if (!m) return;
      var hit = !!ids[id];
      if (hit && !map.hasLayer(m)) m.addTo(map);
      if (!hit && map.hasLayer(m)) map.removeLayer(m);
      if (hit) shown++;
    });
    if (visEl) visEl.textContent = shown;
    if (shown === 0) {
      map.closePopup();
      setActive(null);
    }

    var query = q || "";
    if (query !== lastQ) {
      if (query) {
        var hits = visibleLots();
        if (hits.length) fitTo(hits, true);
      } else {
        fitNear(true);
      }
      lastQ = query;
    } else if (activeId != null && !ids[String(activeId)]) {
      map.closePopup();
    }
  };

  /* ---------------- 첫 화면 ---------------- */
  fitNear(false);

  // 스크린샷·검증용 상태 노출
  var tileState = { done: 0, total: 0, err: 0 };
  window.__tiles = tileState;
  tiles.on("loading", function () { tileState.total++; });
  tiles.on("tileload", function () { tileState.done++; });
  tiles.on("tileerror", function () { tileState.err++; });
  window.__map = map;
  window.__mapMarkers = markers;
  window.__mapReady = true;
})();
