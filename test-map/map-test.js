/* 무료주차찾기 — 전체 지도 테스트 시제품
   Leaflet + OpenStreetMap 타일, 단원구 무료 공영주차장 전체 핀 표시 */
(function () {
  "use strict";

  var map = L.map("map", {
    zoomControl: true,
    scrollWheelZoom: false,   // 페이지 스크롤을 방해하지 않도록 휠 확대는 끔
    zoomSnap: 0.25,           // 화면에 핀이 꽉 차도록 소수 단계 확대 허용
    zoomDelta: 0.5,
    attributionControl: true
  });
  map.zoomControl.setPosition("topright");

  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'
  }).addTo(map);

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function popupHtml(lot) {
    var badges = '<span class="badge mint">무료</span>';
    if (lot.open24) badges += '<span class="badge mint">24시간</span>';
    badges += '<span class="badge">' + esc(lot.type) + "</span>";
    return '' +
      '<div class="pp">' +
        '<p class="pp-name">' + esc(lot.name) + "</p>" +
        '<div class="pp-badges">' + badges + "</div>" +
        '<p class="pp-addr">' + esc(lot.addr) + "</p>" +
        '<dl class="pp-facts">' +
          "<div><dt>주차면</dt><dd>" + lot.spaces.toLocaleString("ko-KR") + "면</dd></div>" +
          "<div><dt>운영시간</dt><dd>" + esc(lot.hours) + "</dd></div>" +
        "</dl>" +
        '<div class="pp-actions">' +
          '<a class="btn primary" target="_blank" rel="noopener nofollow" href="' + lot.naver + '">네이버지도</a>' +
          '<a class="btn" target="_blank" rel="noopener nofollow" href="' + lot.kakao + '">카카오맵</a>' +
          '<a class="btn ghost" href="#lot-' + lot.id + '" data-jump="' + lot.id + '">자세히</a>' +
        "</div>" +
      "</div>";
  }

  var markers = {};
  var list = [];

  LOTS.forEach(function (lot) {
    var icon = L.divIcon({
      className: "pin-wrap",
      html: '<span class="pin-dot ' + (lot.open24 ? "pin-24" : "pin-day") + '">' +
            (lot.open24 ? "24" : "P") + "</span>",
      iconSize: [24, 24],
      iconAnchor: [12, 12],
      popupAnchor: [0, -13]
    });
    var m = L.marker([lot.lat, lot.lng], {
      icon: icon,
      title: lot.name + " (" + lot.spaces + "면)",
      riseOnHover: true,
      keyboard: true,
      alt: lot.name
    });
    m.bindPopup(popupHtml(lot), { maxWidth: 290, minWidth: 272, closeButton: true, autoPanPadding: [26, 26] });
    m.on("click", function () { setActive(lot.id); });
    m.on("popupopen", function () { setActive(lot.id); });
    m.on("popupclose", function () { setActive(null); });
    m.addTo(map);
    markers[lot.id] = m;
  });

  function setActive(id) {
    Object.keys(markers).forEach(function (k) {
      var dot = markers[k].getElement() && markers[k].getElement().querySelector(".pin-dot");
      if (dot) dot.classList.toggle("active", String(k) === String(id));
    });
    document.querySelectorAll(".lot.is-active").forEach(function (el) { el.classList.remove("is-active"); });
    if (id != null) {
      var card = document.getElementById("lot-" + id);
      if (card) card.classList.add("is-active");
    }
  }

  function fitBoundsOf(subset, animate) {
    var b = L.latLngBounds(subset.map(function (l) { return [l.lat, l.lng]; }));
    map.fitBounds(b, { padding: [34, 34], animate: !!animate });
  }

  // 대부도(섬) 주차장은 시내에서 20km 넘게 떨어져 있어, 기본 화면은 시내 핀만
  // 크게 보여주고 대부도는 버튼으로 따로 본다. (전체 핀은 '단원구 전체')
  var MAIN = LOTS.filter(function (l) { return l.lng > 126.7; });
  var ISLAND = LOTS.filter(function (l) { return l.lng <= 126.7; });

  function fitMain(animate) { fitBoundsOf(MAIN.length ? MAIN : LOTS, animate); }
  function fitAll(animate) { fitBoundsOf(LOTS, animate); }
  function fitIsland(animate) { if (ISLAND.length) fitBoundsOf(ISLAND, animate); }
  fitMain(false);

  var btnIsland = document.getElementById("map-fit-island");
  if (btnIsland) btnIsland.addEventListener("click", function () { fitIsland(true); });
  var btnAll = document.getElementById("map-fit-all");
  if (btnAll) btnAll.addEventListener("click", function () { fitAll(true); });

  // 말풍선의 [자세히] → 목록 카드로 이동
  map.on("popupopen", function (e) {
    var node = e.popup.getElement();
    if (!node) return;
    var jump = node.querySelector("[data-jump]");
    if (!jump) return;
    jump.addEventListener("click", function (ev) {
      ev.preventDefault();
      var card = document.getElementById("lot-" + jump.getAttribute("data-jump"));
      if (!card) return;
      card.scrollIntoView({ behavior: "smooth", block: "center" });
      setActive(jump.getAttribute("data-jump"));
    });
  });

  // 목록의 [지도에서 보기] → 해당 핀 말풍선 열기
  document.querySelectorAll(".map-jump").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var id = btn.getAttribute("data-id");
      var m = markers[id];
      if (!m) return;
      document.getElementById("map-panel").scrollIntoView({ behavior: "smooth", block: "start" });
      map.setView(m.getLatLng(), Math.max(map.getZoom(), 15), { animate: true });
      m.openPopup();
    });
  });

  // 간단 검색 필터 (목록 + 지도 핀 동시에)
  var q = document.getElementById("region-q");
  var shown = document.getElementById("region-shown");
  var visCount = document.getElementById("map-visible");
  var cards = Array.prototype.slice.call(document.querySelectorAll("#lot-list .lot"));

  function applyFilter() {
    var kw = (q.value || "").trim().toLowerCase();
    var n = 0;
    cards.forEach(function (card) {
      var text = card.textContent.toLowerCase();
      var hit = !kw || text.indexOf(kw) >= 0;
      card.style.display = hit ? "" : "none";
      if (hit) n++;
    });
    var pinned = 0;
    LOTS.forEach(function (lot) {
      var hit = !kw || (lot.name + " " + lot.addr).toLowerCase().indexOf(kw) >= 0;
      var m = markers[lot.id];
      if (hit && !map.hasLayer(m)) m.addTo(map);
      if (!hit && map.hasLayer(m)) map.removeLayer(m);
      if (hit) pinned++;
    });
    if (shown) shown.textContent = kw ? "검색 결과 " + n + "곳" : "전체 " + n + "곳 표시";
    if (visCount) visCount.textContent = pinned;
  }
  if (q) {
    var t;
    q.addEventListener("input", function () { clearTimeout(t); t = setTimeout(applyFilter, 120); });
  }

  // 정렬 (주차면 / 이름)
  var sort = document.getElementById("region-sort");
  var listEl = document.getElementById("lot-list");
  if (sort) {
    sort.addEventListener("change", function () {
      var mode = sort.value;
      cards.sort(function (a, b) {
        if (mode === "name") return a.querySelector("h3").textContent.localeCompare(b.querySelector("h3").textContent, "ko");
        var sa = parseInt((a.querySelector(".lot-meta b") || {}).textContent || "0", 10) || 0;
        var sb = parseInt((b.querySelector(".lot-meta b") || {}).textContent || "0", 10) || 0;
        return sb - sa;
      });
      cards.forEach(function (c) { listEl.appendChild(c); });
    });
  }

  // 타일 로딩 완료 표시 (스크린샷 대기용)
  var tilesDone = 0, tilesErr = 0, tilesTotal = 0;
  map.eachLayer(function (layer) {
    if (layer instanceof L.TileLayer) {
      layer.on("loading", function () { tilesTotal++; });
      layer.on("tileload", function () { tilesDone++; window.__tiles = { done: tilesDone, total: tilesTotal, err: tilesErr }; });
      layer.on("tileerror", function () { tilesErr++; window.__tiles = { done: tilesDone, total: tilesTotal, err: tilesErr }; });
    }
  });
  window.__map = map;
  window.__LOTS = LOTS;
  window.__mapReady = true;
})();
