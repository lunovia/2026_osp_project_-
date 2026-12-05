/* Kakao transport in the original map containers, labels and overlays. */
(() => {
  const api=window.OriginalMap;if(!api)return;
  const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>Array.from(r.querySelectorAll(s));
  const fail=()=>{document.body.classList.remove('kakao-on');$('#pop-sub').textContent='지도 연결을 확인해 주세요. 방 제목을 누르면 상세 페이지로 이동해요.';$('#pop-text').textContent='지도 연결 후 실제 주변 장소를 확인할 수 있어요.';};
  if(!window.KAKAO_MAP_KEY){fail();return;}
  const script=document.createElement('script');script.src='https://dapi.kakao.com/v2/maps/sdk.js?appkey='+encodeURIComponent(window.KAKAO_MAP_KEY)+'&autoload=false&libraries=services,clusterer';script.onerror=fail;
  script.onload=()=>{try{window.kakao.maps.load(init);}catch(_){fail();}};document.head.append(script);
  function init(){
    try{
      const M=kakao.maps,center=new M.LatLng(37.5596,126.9468),valid=r=>r&&Number.isFinite(r.latitude)&&Number.isFinite(r.longitude),ll=r=>new M.LatLng(r.latitude,r.longitude);
      // The source CSS hides canvases until kakao-on is set. Make them visible
      // BEFORE constructing Maps, otherwise the SDK measures a zero-size box.
      document.body.classList.add('kakao-on');
      function create(selector){const box=$(selector),canvas=document.createElement('div');canvas.className='kakao-canvas';box.prepend(canvas);const map=new M.Map(canvas,{center,level:4});const zoom=$$('.zoom button',box);zoom[0].onclick=()=>map.setLevel(map.getLevel()-1);zoom[1].onclick=()=>map.setLevel(map.getLevel()+1);return map;}
      const find=create('.map-find'),near=create('.map-neighbor'),places=new M.services.Places();let overlays=[],markers=[],marker,circle,generation=0,pendingFit=null;
      const clusterer=typeof M.MarkerClusterer==='function'?new M.MarkerClusterer({map:find,averageCenter:true,minLevel:6,minClusterSize:2,gridSize:70,
        styles:[{width:'46px',height:'46px',lineHeight:'46px',textAlign:'center',background:'#1f6552',color:'#fff',borderRadius:'50%',fontWeight:'800',boxShadow:'0 3px 10px #0003'}]}):null;
      function fitResults(){
        const canvas=$('.kakao-canvas',$('.map-find'));
        if(!pendingFit||!canvas.getClientRects().length||!canvas.clientWidth||!canvas.clientHeight)return;
        const {points,bounds}=pendingFit;pendingFit=null;
        if(points.length>1)find.setBounds(bounds);else if(points.length)find.setCenter(ll(points[0]));
      }
      function draw(shouldFit=true){
        overlays.forEach(o=>o.setMap(null));overlays=[];const bounds=new M.LatLngBounds(),points=api.rooms.filter(valid);
        if(clusterer)clusterer.clear();
        const grouped=clusterer&&find.getLevel()>=6,roomMarkers=[];
        points.forEach(r=>{bounds.extend(ll(r));
          if(grouped){const pin=new M.Marker({position:ll(r),title:r.title});M.event.addListener(pin,'click',()=>api.select(r));roomMarkers.push(pin);return;}
          const wrap=document.createElement('div');wrap.className='kk-wrap';const price=document.createElement('span');price.className='price'+(api.selected?.room_id===r.room_id?' big':'');price.style.left='0';price.style.top='0';price.textContent=r.monthly_rent/10000+' / '+r.deposit/10000;price.onclick=()=>api.select(r);wrap.append(price);const o=new M.CustomOverlay({map:find,position:ll(r),content:wrap,xAnchor:0,yAnchor:0});overlays.push(o);});
        if(grouped)clusterer.addMarkers(roomMarkers);
        if(shouldFit){pendingFit={points,bounds};fitResults();}
      }
      function nearby(){
        const version=++generation,r=api.selected;markers.forEach(m=>m.setMap(null));markers=[];if(circle)circle.setMap(null);if(marker)marker.setMap(null);$$('.near dl').forEach(e=>e.remove());
        if(!valid(r)){ $('#pop-text').textContent='선택한 방에 지도 위치가 등록되지 않았어요.';return; }
        near.setCenter(ll(r));marker=new M.Marker({map:near,position:ll(r)});const radius=$('.seg button.on')===$$('.seg button')[0]?400:800;
        circle=new M.Circle({map:near,center:ll(r),radius,strokeWeight:1,strokeColor:'#5f6f67',strokeStyle:'dash',fillColor:'#788c80',fillOpacity:.15});
        $('#pop-text').textContent='반경 '+radius+'m 참고 범위 · 실제 도보 경로 아님';
        const cats={'편':'CS2','세':'세탁소','마':'MT1','약':'PM9','버':'SW8','카':'CE7'};
        $$('.cats li[data-cat]').filter(e=>e.dataset.cat!=='안').forEach(row=>{
          const symbol=row.dataset.cat;if(!row.classList.contains('on')){$('em',row).textContent='숨김';return;}
          const callback=(data,status,pagination)=>{
            if(version!==generation)return;const okay=status===M.services.Status.OK;$('em',row).textContent=okay?data.length+(pagination?.hasNextPage?'+':'')+'곳':status===M.services.Status.ZERO_RESULT?'0곳':'연결 오류';if(!okay)return;
            data.forEach((p,i)=>{const position=new M.LatLng(Number(p.y),Number(p.x)),wrap=document.createElement('div'),pin=document.createElement('b');wrap.className='kk-wrap';pin.className='pin';pin.style.cssText='left:0;top:0;background:'+$('i',row).style.background;pin.textContent=symbol;pin.onclick=()=>{$('#pop-text').textContent=p.place_name+' · '+p.distance+'m (직선 거리)';};wrap.append(pin);markers.push(new M.CustomOverlay({map:near,position,content:wrap,xAnchor:0,yAnchor:0}));
              if(i<2&&$$('.near dl').length<4){const dl=document.createElement('dl'),dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=p.place_name;dd.textContent=p.distance+'m';dl.append(dt,dd);dl.onclick=()=>{$('#pop-text').textContent=p.place_name+' · '+p.distance+'m (직선 거리)';};$('.near').append(dl);}
            });
          };
          const options={location:ll(r),radius,sort:M.services.SortBy.DISTANCE,size:5};if(symbol==='세')places.keywordSearch(cats[symbol],callback,options);else places.categorySearch(cats[symbol],callback,options);
        });
      }
      api.resultsChanged=draw;api.selectionChanged=()=>{draw(false);nearby();};api.nearbyChanged=nearby;
      if(M.event?.addListener)M.event.addListener(find,'zoom_changed',()=>draw(false));
      api.searchArea=()=>{const b=find.getBounds(),sw=b.getSouthWest(),ne=b.getNorthEast();api.searchBounds({south:sw.getLat(),north:ne.getLat(),west:sw.getLng(),east:ne.getLng()});};
      let layoutFrame=null;
      function relayout(){
        layoutFrame=null;
        [[find,'.map-find'],[near,'.map-neighbor']].forEach(([map,selector])=>{
          const canvas=$('.kakao-canvas',$(selector));
          // The other tab may still be display:none. Measure it only after the
          // original common.js switches views and the browser applies layout.
          if(!canvas.getClientRects().length||!canvas.clientWidth||!canvas.clientHeight)return;
          const center=map.getCenter();map.relayout();map.setCenter(center);
          if(map===find)fitResults();
        });
      }
      function scheduleLayout(){if(layoutFrame===null)layoutFrame=requestAnimationFrame(relayout);}
      addEventListener('resize',scheduleLayout);addEventListener('load',scheduleLayout);
      new MutationObserver(scheduleLayout).observe(document.body,{attributes:true,attributeFilter:['data-view']});
      if(window.ResizeObserver){const observer=new ResizeObserver(scheduleLayout);observer.observe($('.map-find'));observer.observe($('.map-neighbor'));}
      if(document.fonts?.ready)document.fonts.ready.then(scheduleLayout);
      draw();nearby();scheduleLayout();
    }catch(_){fail();}
  }
})();
