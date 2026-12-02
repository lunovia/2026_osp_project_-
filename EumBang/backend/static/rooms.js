/* Server-rendered room data only. No localStorage accounts or demonstration listings. */
(() => {
  'use strict';
  const form = document.querySelector('[data-room-form]');
  if (form) {
    const input = form.elements.pictures;
    const previews = form.querySelector('[data-photo-previews]');
    const status = document.querySelector('#photo-status');
    let urls = [];
    function renderPhotos() {
      urls.forEach(url => URL.revokeObjectURL(url));
      urls = [];
      previews.replaceChildren();
      const files = Array.from(input.files);
      const invalid = files.length > 10 || files.some(file => !file.size || file.size > 5 * 1024 * 1024);
      input.setCustomValidity(invalid ? '사진은 1~10장, 장당 5MB 이하로 선택해 주세요.' : '');
      status.textContent = invalid ? input.validationMessage : `${files.length}장 선택됨 · 첫 번째 사진이 대표 사진이에요.`;
      files.forEach((file, index) => {
        const box = document.createElement('div');
        box.className = 'room-preview';
        const image = document.createElement('img');
        image.src = URL.createObjectURL(file);
        urls.push(image.src);
        image.alt = `선택한 사진 ${index + 1}`;
        box.append(image);
        // Selection remains a real multipart FileList, including after removal.
        if (typeof DataTransfer === 'function') {
          const remove = document.createElement('button');
          remove.type = 'button';
          remove.textContent = '×';
          remove.setAttribute('aria-label', `사진 ${index + 1} 삭제`);
          remove.addEventListener('click', () => {
            const remaining = new DataTransfer();
            files.forEach((item, i) => { if (i !== index) remaining.items.add(item); });
            input.files = remaining.files;
            renderPhotos();
          });
          box.append(remove);
        }
        previews.append(box);
      });
    }
    input.addEventListener('change', renderPhotos);
    window.addEventListener('pagehide', () => urls.forEach(url => URL.revokeObjectURL(url)));
  }

  const mainPhoto = document.querySelector('[data-gallery-main]');
  const thumbnails = document.querySelectorAll('[data-gallery-photo]');
  thumbnails.forEach(button => button.addEventListener('click', () => {
    const image = button.querySelector('img');
    mainPhoto.src = image.src;
    mainPhoto.alt = image.alt;
    thumbnails.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
  }));

  const element = document.querySelector('[data-room-map]');
  if (!element || !element.dataset.key) return;
  const status = document.querySelector('[data-map-status]');
  const fail = () => { status.textContent = '지도를 불러오지 못했어요. 방 목록과 좌표 입력은 계속 이용할 수 있어요.'; };
  function initMap() {
    try {
      const maps = window.kakao.maps;
      const points = JSON.parse(document.querySelector('#room-map-data').textContent);
      const center = new maps.LatLng(37.5596, 126.9468);
      const map = new maps.Map(element, {center, level: 4});
      map.addControl(new maps.ZoomControl(), maps.ControlPosition.RIGHT);
      if (typeof ResizeObserver === 'function') {
        new ResizeObserver(() => { const position = map.getCenter(); map.relayout(); map.setCenter(position); }).observe(element);
      }
      if (element.dataset.mode === 'pick') {
        const latitude = form.elements.latitude;
        const longitude = form.elements.longitude;
        let marker;
        function moveToInputs() {
          if (latitude.value === '' || longitude.value === '' || !latitude.validity.valid || !longitude.validity.valid) {
            if (marker) marker.setMap(null);
            return;
          }
          const position = new maps.LatLng(Number(latitude.value), Number(longitude.value));
          if (!marker) marker = new maps.Marker({position});
          marker.setMap(map);
          marker.setPosition(position);
          map.setCenter(position);
        }
        latitude.addEventListener('change', moveToInputs);
        longitude.addEventListener('change', moveToInputs);
        maps.event.addListener(map, 'click', event => {
          latitude.value = event.latLng.getLat().toFixed(6);
          longitude.value = event.latLng.getLng().toFixed(6);
          moveToInputs();
          status.textContent = '공개용 위치를 선택했어요. 정확한 호수 위치는 피해주세요.';
        });
        moveToInputs();
        status.textContent = '지도를 눌러 건물 근처의 공개용 위치를 선택해 주세요.';
      } else {
        const bounds = new maps.LatLngBounds();
        points.forEach(point => {
          const position = new maps.LatLng(point.latitude, point.longitude);
          bounds.extend(position);
          const link = document.createElement('a');
          link.className = 'room-map-price';
          link.href = element.dataset.detailUrl.replace('__ROOM__', encodeURIComponent(point.room_id));
          link.textContent = `${point.monthly_rent / 10000} / ${point.deposit / 10000}`;
          link.title = point.title;
          link.setAttribute('aria-label', `${point.title} · 월세 ${point.monthly_rent / 10000}만원`);
          new maps.CustomOverlay({map, position, content: link, yAnchor: 1});
        });
        if (points.length === 1) map.setCenter(new maps.LatLng(points[0].latitude, points[0].longitude));
        else if (points.length > 1) map.setBounds(bounds);
        status.textContent = points.length ? `공개용 위치 ${points.length}곳 · 월세 / 보증금 (만원)` : '현재 검색 결과에 지도 위치가 등록된 방이 없어요.';
      }
    } catch (_) { fail(); }
  }
  const sdk = document.createElement('script');
  sdk.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(element.dataset.key)}&autoload=false`;
  sdk.onerror = fail;
  sdk.onload = () => {
    try { window.kakao.maps.load(initMap); } catch (_) { fail(); }
  };
  document.head.append(sdk);
})();
