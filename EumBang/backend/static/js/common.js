/* 이음방 공통 (Flask 버전): 상단 메뉴 표시 + 화면 맞춤
 * 원본: frontend/ieumbang/common.js
 * 바뀐 점
 *  - 메뉴 HTML은 templates/base.html이 서버에서 그려 주므로 여기서 만들지 않는다.
 *  - 로그인 이름·로그아웃은 Flask 세션(/logout)을 쓰므로 가짜 로그인(Auth) 코드를 뺐다.
 *  - 백엔드 기본 화면(.ieum-basic)은 메뉴 높이만큼 아래에서 시작하게 맞춘다.
 * 사용법: base.html이 <body data-active="home|find|post|map|review|share" data-dw="1280">를 넣어 준다.
 *   디자인 화면은 {% block page %} 안에 <div class="ieum-page">…</div> 를 쓰면 창 크기에 맞춰 꽉 찬다.
 *   내용이 길어 스크롤이 필요한 디자인 화면은 <div class="ieum-scroll">…</div> 를 쓴다. (후기 화면)
 *   (지도 페이지처럼 body[data-view] 가 있으면 방 찾기/동네 지도 메뉴는 페이지 이동 없이 화면만 전환)
 */
(function () {
  'use strict';
  var body = document.body;
  var HD = 61;                       // 상단 메뉴 디자인 높이(px)
  var hasView = body.hasAttribute('data-view');           // 지도 페이지
  function activeKey() { return hasView ? (body.getAttribute('data-view') === 'map' ? 'map' : 'find') : (body.getAttribute('data-active') || ''); }

  var wrap = document.querySelector('.ieum-hd-wrap');
  if (wrap) {
    var links = [].slice.call(wrap.querySelectorAll('nav a'));
    function mark() { var k = activeKey(); links.forEach(function (a) { a.classList.toggle('on', a.dataset.k === k); }); }
    mark();
    if (hasView) {
      new MutationObserver(mark).observe(body, { attributes: true, attributeFilter: ['data-view'] });
      links.forEach(function (a) {
        if (a.dataset.k !== 'find' && a.dataset.k !== 'map') return;
        a.addEventListener('click', function (e) { e.preventDefault(); body.setAttribute('data-view', a.dataset.k); });
      });
    }
  }

  /* 상단 메뉴 크기: 창 가로 길이에만 맞춰 모든 페이지에서 같게 */
  function hdScale() { return Math.min(Math.max(window.innerWidth / 1366, 0.85), 1.4); }
  function compactHeader() { return window.innerWidth <= 1000; }
  window.ieumHeaderH = function () { return wrap ? (compactHeader() ? wrap.offsetHeight : HD * hdScale()) : 0; };
  function fitHeader() {
    if (!wrap) return;
    var hs = compactHeader() ? 1 : hdScale();
    wrap.style.width = (window.innerWidth / hs) + 'px';
    wrap.style.transform = 'scale(' + hs + ')';
  }

  /* ---------- 화면 맞춤 (메뉴 아래 영역) ---------- */
  var page = document.querySelector('.ieum-page');
  var basic = document.querySelector('.ieum-basic, .ieum-scroll');   // 스크롤 화면: 메뉴 높이만큼 아래에서 시작
  var DW = parseFloat(body.getAttribute('data-dw')) || 1280;
  var MAX = 1.6;
  function fit() {
    fitHeader();
    var hh = window.ieumHeaderH();
    if (basic) basic.style.top = hh + 'px';
    if (!page) return;
    var availH = window.innerHeight - hh;
    page.style.transform = 'none';
    page.style.top = hh + 'px';
    page.style.width = DW + 'px';
    page.style.height = 'auto';
    var H = page.offsetHeight;
    var s = Math.min(window.innerWidth / DW, availH / H, MAX);
    page.style.width = (window.innerWidth / s) + 'px';
    page.style.height = (availH / s) + 'px';
    page.style.transform = 'scale(' + s + ')';
  }
  window.addEventListener('resize', function () { fitHeader(); fit(); if (window.ieumOnResize) window.ieumOnResize(); });
  window.addEventListener('load', fit);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
  fit();
  window.ieumFit = fit;
})();
