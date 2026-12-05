/* Server data in the unchanged map.html components and original interactions. */
(() => {
  'use strict';
  const C=JSON.parse(document.getElementById('original-backend-data').textContent);
  const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>Array.from(r.querySelectorAll(s));
  const list=$('.rooms'),records=C.rooms||[];let selected=null,visible=[],bounds=null,touched=false,sort=0;
  const state={rent:true,walk:true,share:true,dep:null,type:null,fac:null};
  const saved=new Set(C.favorite_ids||[]);let savedOnly=false;
  const q0=new URLSearchParams(location.search);$('#q').value=q0.get('q')||'';
  if(q0.get('view')==='map')document.body.dataset.view='map';
  function fit(){const pg=$('.page'),hh=window.ieumHeaderH?window.ieumHeaderH():61,s=Math.min((innerHeight-hh)/(964-61),innerWidth/1313,1.5);pg.style.width=innerWidth/s+'px';pg.style.height=(innerHeight-hh)/s+61+'px';pg.style.top=hh-61*s+'px';pg.style.transform=`scale(${s})`;}
  addEventListener('resize',fit);fit();
  const photo=name=>'/rooms/photos/'+encodeURIComponent(name);
  const make=(tag,cls,value)=>{const e=document.createElement(tag);e.className=cls||'';if(value!=null)e.textContent=value;return e;};
  const detail=id=>'/frontend/files/detail.html?id='+encodeURIComponent(id);
  function toast(msg){$('#toast').textContent=msg;$('#toast').classList.add('show');setTimeout(()=>$('#toast').classList.remove('show'),1800);}
  const cards=new Map();list.replaceChildren();
  const savedToggle=make('button','map-saved-toggle','♡ 찜한 방만 보기');savedToggle.type='button';savedToggle.setAttribute('aria-pressed','false');
  savedToggle.onclick=()=>{savedOnly=!savedOnly;savedToggle.setAttribute('aria-pressed',String(savedOnly));savedToggle.textContent=savedOnly?'♥ 찜한 방 보는 중':'♡ 찜한 방만 보기';apply();};$('#chips').after(savedToggle);
  records.forEach((r,i)=>{
    const count=C.handover_counts[r.room_id]||0,card=make('li','room');card.dataset.id=r.room_id;card.dataset.order=i;
    card.dataset.rent=r.monthly_rent/10000;card.dataset.dep=r.deposit/10000;card.dataset.walk=r.walk_minutes??'';card.dataset.type=r.room_type;card.dataset.fac=r.facilities.join(' ');card.dataset.share=count;
    card.innerHTML='<div class="thumb"></div><div class="info"><div class="tags"><span class="tag g">살던 학생 소개</span></div><h3></h3><p></p><p></p><strong></strong></div>';
    const thumb=$('.thumb',card);thumb.style.backgroundImage=r.images[0]?`url("${photo(r.images[0])}")`:'none';
    if(count)$('.tags',card).append(make('span','tag o','물려주기 '+count));
    $('h3',card).textContent=r.title;$('h3',card).style.cursor='pointer';$('h3',card).title='자세히 보기';$('h3',card).tabIndex=0;
    $('h3',card).onclick=e=>{e.stopPropagation();location.href=detail(r.room_id);};$('h3',card).onkeydown=e=>{if(e.key==='Enter')location.href=detail(r.room_id);};
    const p=$$('p',card);p[0].textContent=[r.address,r.size!=null?r.size+'평':'',r.floor!=null?r.floor+'층':'',r.walk_minutes!=null?'정문 도보 '+r.walk_minutes+'분':''].filter(Boolean).join(' · ');
    p[1].textContent=r.facilities.join('·')+' · '+r.available_date+' 입주';$('strong',card).textContent='월세 '+r.monthly_rent/10000+' / 보증금 '+r.deposit/10000;
    const summary=C.review_summaries?.[r.room_id];$('.info',card).append(make('span','room-review-line',summary?.count?(summary.average==null?'별점 미입력':'★ '+summary.average)+' · 입주 후기 '+summary.count+'개':'아직 입주 후기가 없어요'));
    card.onclick=()=>select(r);card.ondblclick=()=>location.href=detail(r.room_id);list.append(card);cards.set(r.room_id,card);
  });
  function select(r){
    selected=r;cards.forEach((card,id)=>card.classList.toggle('is-selected',id===r?.room_id));
    $$('.room .room-insights').forEach(e=>e.remove());
    if(r&&window.RoomInsights){const insight=window.RoomInsights.summary(C.review_summaries?.[r.room_id],r.room_id,true);insight.onclick=e=>e.stopPropagation();$('.info',cards.get(r.room_id)).append(insight);}
    $('#find-popup').style.display=r?'':'none';if(!r)return;
    $('#pop-title').textContent=r.title;$('#pop-sub').textContent=r.walk_minutes!=null?'정문까지 도보 '+r.walk_minutes+'분 · 등록자 입력값':'상세 정보 보기';
    $('.panel-map .sub').textContent=r.title+'('+r.address+') 주변을 보고 있어요';$('.night p').textContent=r.tenant_comment||'아직 소개가 없어요.';$('.night span').textContent='— '+r.owner_id;
    if(window.OriginalMap?.selectionChanged)window.OriginalMap.selectionChanged(r);
  }
  function apply(){
    const query=$('#q').value.trim().toLowerCase();
    visible=records.filter(r=>{
      if(savedOnly&&!saved.has(r.room_id))return false;
      if(query&&![r.title,r.address,r.room_type,...r.facilities].join(' ').toLowerCase().includes(query))return false;
      if(touched&&((state.rent&&(r.monthly_rent<400000||r.monthly_rent>600000))||(state.walk&&(r.walk_minutes==null||r.walk_minutes>15))||(!state.share&&C.handover_counts[r.room_id])||(state.dep!=null&&r.deposit>state.dep*10000)||(state.type&&r.room_type!==state.type)||(state.fac&&!r.facilities.includes(state.fac))))return false;
      return !bounds||(Number.isFinite(r.latitude)&&Number.isFinite(r.longitude)&&r.latitude>=bounds.south&&r.latitude<=bounds.north&&r.longitude>=bounds.west&&r.longitude<=bounds.east);
    });
    visible.sort((a,b)=>sort===1?a.monthly_rent-b.monthly_rent:sort===2?(a.walk_minutes??Infinity)-(b.walk_minutes??Infinity):records.indexOf(a)-records.indexOf(b));
    cards.forEach((card,id)=>card.classList.toggle('is-off',!visible.some(r=>r.room_id===id)));visible.forEach(r=>list.append(cards.get(r.room_id)));
    $('#count').textContent=visible.length;$('#empty').hidden=Boolean(visible.length);$('#empty').textContent=savedOnly?'현재 조건에 맞는 찜한 방이 없어요. 방 상세에서 하트를 눌러 저장해 보세요.':'조건에 맞는 방이 없어요. 필터를 바꿔 보세요.';
    if(!visible.includes(selected))select(visible.find(r=>r.room_id===q0.get('room_id'))||visible[0]||null);
    if(window.OriginalMap?.resultsChanged)window.OriginalMap.resultsChanged();return visible;
  }
  let menu=null;const close=()=>{if(menu)menu.remove();menu=null;};
  const options={dep:[['전체',null],['500 이하',500],['1000 이하',1000]],type:[['전체',null],...Array.from(new Set(records.map(r=>r.room_type))).map(t=>[t,t])],fac:[['전체',null],...Array.from(new Set(records.flatMap(r=>r.facilities))).map(t=>[t,t])]};
  $$('#chips .chip').forEach(chip=>chip.addEventListener('click',event=>{
    event.stopPropagation();const key=chip.dataset.f;
    if(!options[key]){state[key]=!state[key];chip.classList.toggle('on',state[key]);touched=true;apply();close();return;}
    const same=menu?.dataset.f===key;close();if(same)return;menu=make('ul','menu');menu.dataset.f=key;
    options[key].forEach(([label,value])=>{const item=make('li',state[key]===value?'cur':'',label);item.onclick=e=>{e.stopPropagation();state[key]=value;chip.classList.toggle('on',value!==null);chip.replaceChildren(document.createTextNode(value===null?chip.dataset.base+' ':label+' '),make('small','','▾'));touched=true;close();apply();};menu.append(item);});
    menu.style.left=chip.offsetLeft+'px';menu.style.top=chip.offsetTop+chip.offsetHeight+4+'px';$('#chips').append(menu);
  }));document.addEventListener('click',close);
  $('#sort-btn').onclick=function(){sort=(sort+1)%3;this.replaceChildren(document.createTextNode(['최신순','낮은 가격순','정문 가까운순'][sort]+' '),make('small','','▾'));apply();};
  $('#q').oninput=()=>{bounds=null;apply();};$('#find-popup').onclick=()=>{if(selected)location.href=detail(selected.room_id);};
  // Keep the source schematic background but remove sample listings/places and
  // unverified safety routes. A real map uses actual stored coordinates only.
  $$('.map-inner .price,.map-inner .pin,.map-inner .route').forEach(e=>e.remove());
  $$('.cats li em').forEach(e=>e.textContent='—');$$('.near dl').forEach(e=>e.remove());$('#pop-text').textContent='방을 선택하면 실제 주변 장소를 확인할 수 있어요.';
  const safety=$('.cats li[data-cat="안"]');safety.classList.remove('on');$('em',safety).textContent='자료 준비 중';safety.title='검증된 안전 경로 데이터가 아직 없어요';
  $$('.cats li').forEach(li=>li.onclick=()=>{if(li===safety)return toast('검증된 안전 경로 데이터가 아직 없어요.');li.classList.toggle('on');if(window.OriginalMap?.nearbyChanged)window.OriginalMap.nearbyChanged();});
  $$('.seg button').forEach((b,i)=>b.onclick=()=>{$$('.seg button').forEach((x,j)=>x.classList.toggle('on',i===j));if(window.OriginalMap?.nearbyChanged)window.OriginalMap.nearbyChanged();});
  $('#research').onclick=()=>{if(window.OriginalMap?.searchArea)window.OriginalMap.searchArea();else toast('지도를 연결하면 현재 영역을 검색할 수 있어요.');};
  window.OriginalMap={get rooms(){return visible;},get selected(){return selected;},select,toast,searchBounds:b=>{bounds=b;apply();toast('이 지역에서 다시 검색했어요 · '+visible.length+'개');}};
  apply();
})();
