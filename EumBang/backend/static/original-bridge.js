/* Data and submit bindings for source HTML. No replacement layout or CSS. */
(() => {
  'use strict';
  const C=JSON.parse(document.getElementById('original-backend-data').textContent);
  const q=(s,r=document)=>r.querySelector(s), all=(s,r=document)=>Array.from(r.querySelectorAll(s));
  const text=(s,value,r=document)=>{const e=q(s,r);if(e)e.textContent=value??'';};
  const node=(tag,cls,value)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(value!=null)e.textContent=value;return e;};
  const image=name=>'/rooms/photos/'+encodeURIComponent(name);
  const photo=(e,name)=>{e.style.backgroundImage=name?`url("${image(name)}")`:'none';};
  const money=r=>`월세 ${r.monthly_rent/10000} / 보증금 ${r.deposit/10000}`;
  const loc=r=>r.address+(r.walk_minutes!=null?` · 정문 도보 ${r.walk_minutes}분`:'');
  const size=r=>(r.size!=null?r.size+'평':'크기 미입력')+' · '+(r.floor!=null?r.floor+'층':'층 미입력');
  const detail=id=>'/frontend/files/detail.html?id='+encodeURIComponent(id);
  const reviews=id=>'/frontend/ieumbang-Mary%27sPart/ReviewList.html'+(id?'?room_id='+encodeURIComponent(id):'');
  const refit=()=>{if(window.ieumFit)window.ieumFit();};
  const message=msg=>{alert(msg);};
  async function submit(url,form) {
    const response=await fetch(url+'?format=json',{method:'POST',body:form,credentials:'same-origin'});
    const result=await response.json();
    if(!response.ok)throw new Error(result.error||'저장하지 못했어요.');
    return result;
  }
  const tokens=()=>{const f=new FormData();f.set('csrf_token',C.csrf_token);return f;};
  const save=(key,value)=>localStorage.setItem(key,JSON.stringify(value));
  const read=key=>{try{return JSON.parse(localStorage.getItem(key)||'[]');}catch(_){return [];}};
  function editable(e,label) {
    e.contentEditable='plaintext-only';e.setAttribute('role','textbox');e.setAttribute('aria-label',label);
    e.title=label+' · 눌러서 입력';
    e.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();e.blur();}});
  }
  function tags(r,showCount=false) {
    const wrap=node('div','tags');wrap.append(node('span','tg','살던 학생 소개'));
    const n=(C.handover_counts||{})[r.room_id];
    if(n)wrap.append(node('span','tg pe','물려주기'+(showCount?' '+n:'')));
    return wrap;
  }
  if(C.error){message(C.error);}
  if(C.page==='home'){
    const grid=q('#homeGrid');grid.replaceChildren();
    (C.rooms||[]).slice(0,4).forEach(r=>{
      const card=node('a','card');card.href=detail(r.room_id);
      const ph=node('div','ph pic');photo(ph,r.images[0]);const bd=node('div','bd');
      bd.append(tags(r),node('h4','',r.title),node('span','lo',loc(r)),node('span','pr',money(r)));
      card.append(ph,bd);grid.append(card);
    });
    if(!grid.children.length)grid.append(node('div','dr-empty','아직 등록된 방이 없어요.'));
  }
  if(C.page==='detail'&&C.room){
    const r=C.room;document.title='이음방 · '+r.title;
    text('h1',r.title);text('.ad',loc(r));
    const price=q('.prc');price.replaceChildren(document.createTextNode(`월세 ${r.monthly_rent/10000}만 원 `),node('small','',`/ 보증금 ${r.deposit/10000}만 원`));
    const t=q('.info .tags');t.replaceChildren(node('span','tg','입주 가능 · '+r.available_date));
    if(C.handovers.length)t.append(node('span','tg pe','물려주기 · '+C.handovers.length));
    const kv=all('.info .kv b');kv[0].textContent=size(r);kv[1].textContent=r.maintenance_fee/10000+'만 원';
    kv[2].replaceChildren(document.createTextNode(r.owner_id+' · '),node('span','',r.residence_period?r.residence_period+' 거주':''));
    const facilities=q('.fc');facilities.replaceChildren(...r.facilities.map(f=>node('span','','✓ '+f)));
    text('.ds',r.recommendations.length?r.recommendations.join(' · '):r.address);
    const labels={채광:'light',방음:'noise',수압:'water',보안:'safety'};
    all('#review .bar').forEach(bar=>{const score=r.owner_ratings[labels[q('span',bar).textContent]];text('b',score==null?'—':Number(score).toFixed(1),bar);q('u',bar).style.setProperty('--w',(score??0)*20+'%');});
    text('#review .qt',r.tenant_comment||'아직 소개가 없어요.');
    q('#review .more').onclick=()=>location.href=reviews(r.room_id);
    const gp=all('.b3 .panel')[2];all('.gi',gp).forEach(e=>e.remove());
    const heading=q('h3',gp);heading.tabIndex=0;heading.setAttribute('role','link');heading.title='물려주기 보기 · 등록';
    heading.onclick=()=>location.href=C.handover_register_url||'/handover/?room_id='+r.room_id;
    heading.onkeydown=e=>{if(e.key==='Enter')heading.click();};
    C.handovers.slice(0,3).forEach(item=>{
      const row=node('div','gi'),sq=node('span','sq'),label=node('div','',item.item);
      photo(sq,item.images[0]);label.append(node('small','',item.condition_label+' · '+item.status_label));
      row.append(sq,label,node('em','',item.price?item.price+'원':'무료'));
      row.tabIndex=0;row.setAttribute('role','link');const go=()=>location.href='/handover/'+item.handover_id;
      row.onclick=go;row.onkeydown=e=>{if(e.key==='Enter')go();};gp.append(row);
    });
    if(!C.handovers.length)gp.append(node('div','gi','아직 등록된 물건이 없어요.'));
    q('#goAsk').onclick=()=>location.href='/frontend/files/inquiry.html?id='+r.room_id+'&mode=ask';
    q('#goVisit').onclick=()=>location.href='/frontend/files/inquiry.html?id='+r.room_id+'&mode=visit';
    q('.sq-b').onclick=()=>location.href='/frontend/ieumbang/map.html?view=map&room_id='+r.room_id;
    const files=r.images,main=q('#gm'),gt=q('#gt');let cur=0;
    const draw=()=>{
      photo(main,files[cur]);main.textContent=files.length?'':'등록된 사진이 없어요';gt.replaceChildren();
      for(let i=0;i<4;i++){
        const tile=node('div',i===Math.min(cur,3)?'on':'');
        if(files[i]){
          photo(tile,files[i]);tile.tabIndex=0;tile.setAttribute('role','button');tile.setAttribute('aria-label',`방 사진 ${i+1} 보기`);
          if(i===3&&files.length>4)tile.append(node('small','',`+ ${files.length-3}장`));
          tile.onclick=()=>{cur=i===3&&cur>=3?(cur+1)%files.length:i;draw();};
          tile.onkeydown=e=>{if(e.key==='Enter')tile.click();};
        }gt.append(tile);
      }
    };draw();
    const favorite=q('.hb'),key='eumbang_room_favorites:'+C.user.id;
    const updateFavorite=()=>{const on=read(key).includes(r.room_id);favorite.classList.toggle('on',on);favorite.textContent=on?'♥':'♡';};
    updateFavorite();favorite.addEventListener('click',event=>{event.stopPropagation();const list=read(key);try{save(key,list.includes(r.room_id)?list.filter(x=>x!==r.room_id):list.concat(r.room_id));updateFavorite();}catch(_){message('브라우저에 저장하지 못했어요.');}});
  }
  if(C.page==='post'){
    const sum=q('.sum'),title=q('h3',sum),address=q('.lo',sum),price=q('.pr',sum),kv=all('.kv b',sum),date=q('.tags .pe',sum);
    title.textContent='방 소개 제목';address.textContent='공개용 주소';price.textContent='월세 0 / 보증금 0';
    kv[0].textContent='거주 기간';kv[1].textContent='크기 · 층';kv[2].textContent=C.user.id;
    date.textContent='입주 가능일';
    [[title,'방 소개 제목'],[address,'공개용 주소 · 정문 도보 N분'],[price,'월세 / 보증금 (만원), 관리비는 뒤에 / 관리비 N으로 입력'],
     [kv[0],'거주 기간'],[kv[1],'크기(평) · 층'],[date,'입주 가능일 YYYY-MM-DD']].forEach(([e,label])=>editable(e,label));
    q('#memo').value='';q('#memo').dispatchEvent(new Event('input'));
    let files=[],urls=[];const box=q('.up'),input=q('input',box),add=q('.upb',box),prev=q('#prev');
    all('.th',box).forEach(e=>e.remove());prev.style.backgroundImage='none';
    const sync=()=>{
      urls.forEach(URL.revokeObjectURL);urls=[];all('.th',box).forEach(e=>e.remove());
      files.forEach((file,i)=>{const url=URL.createObjectURL(file);urls.push(url);const tile=node('div','th');tile.style.backgroundImage=`url("${url}")`;
        const remove=node('button','','×');remove.type='button';remove.setAttribute('aria-label',`사진 ${i+1} 삭제`);
        remove.onclick=()=>{files.splice(i,1);sync();};tile.append(remove);box.append(tile);});
      add.style.display=files.length>=Number(box.dataset.up)?'none':'';
      prev.style.backgroundImage=urls.length?`url("${urls[0]}")`:'none';prev.classList.toggle('has',Boolean(urls.length));refit();
    };
    add.onclick=()=>input.click();input.onchange=()=>{
      const chosen=Array.from(input.files);input.value='';
      if(files.length+chosen.length>5||chosen.some(f=>!f.size||f.size>5*1024*1024))return message('사진은 최대 5장, 장당 5MB까지 선택해 주세요.');
      files.push(...chosen);sync();
    };
    const collect=()=>({id:new URLSearchParams(location.search).get('draft')||String(Date.now()),title:title.textContent.trim(),
      loc:address.textContent.trim(),price:price.textContent.trim(),period:kv[0].textContent.trim(),size:kv[1].textContent.trim(),
      available_date:date.textContent.trim(),memo:q('#memo').value,rates:all('.rg input').map(e=>e.value),overall:Number(q('.stars').dataset.v),
      rec:all('.rec .chip.on').map(e=>e.textContent),savedAt:new Date().toISOString()});
    const draftKey='eumbang_room_drafts:'+C.user.id,draftId=new URLSearchParams(location.search).get('draft');
    const draft=read(draftKey).map(window.originalDraft).find(d=>String(d.id)===draftId);
    if(draft){title.textContent=draft.title;address.textContent=draft.loc;price.textContent=draft.price;kv[0].textContent=draft.period||'';kv[1].textContent=draft.size||'';date.textContent=draft.available_date||'';q('#memo').value=draft.memo||'';
      all('.rg input').forEach((e,i)=>{e.value=draft.rates[i];e.dispatchEvent(new Event('input'));});all('.rec .chip').forEach(e=>e.classList.toggle('on',draft.rec.includes(e.textContent)));
      const st=q('.stars');st.dataset.v=draft.overall;if(window.stars)window.stars(st);q('#memo').dispatchEvent(new Event('input'));}
    q('#saveDraft').onclick=()=>{try{const d=collect();save(draftKey,read(draftKey).filter(x=>String(x.id)!==String(d.id)).concat(d));location.href='/frontend/files/drafts.html';}catch(_){message('임시 저장하지 못했어요.');}};
    let busy=false;q('#submitPost').onclick=async()=>{
      if(busy)return;const d=collect(),numbers=d.price.replace(/,/g,'').match(/^월세\s*(\d+)\s*\/\s*보증금\s*(\d+)(?:\s*\/\s*관리비\s*(\d+))?\s*$/);
      if(d.title==='방 소개 제목'||d.loc==='공개용 주소')return message('왼쪽 방 소개 제목과 주소를 눌러 입력해 주세요.');
      if(!/^\d{4}-\d{2}-\d{2}$/.test(d.available_date))return message('왼쪽 입주 가능일을 눌러 YYYY-MM-DD로 입력해 주세요.');
      if(!numbers)return message('가격을 “월세 50 / 보증금 500 / 관리비 5”처럼 입력해 주세요. 관리비는 생략할 수 있고 단위는 만원이에요.');
      if(!files.length)return message('직접 선택한 방 사진을 한 장 이상 추가해 주세요.');
      const form=tokens(),walk=d.loc.match(/·\s*정문\s*도보\s*(\d+)분/),dimensions=d.size.match(/(-?\d+(?:\.\d+)?)평\s*·\s*(-?\d+)층/);
      const values={title:d.title,address:d.loc.replace(/\s*·\s*정문\s*도보\s*\d+분/,''),monthly_rent:numbers[1],deposit:numbers[2],
        maintenance_fee:numbers[3]||'0',room_type:(C.room_types||['원룸']).slice().sort((a,b)=>b.length-a.length).find(t=>d.title.includes(t))||'원룸',available_date:d.available_date,
        residence_period:d.period==='거주 기간'?'':d.period,size:dimensions?dimensions[1]:'',floor:dimensions?dimensions[2]:'',
        walk_minutes:walk?walk[1]:'',tenant_comment:d.memo};
      Object.entries(values).forEach(([k,v])=>form.set(k,v));['light','water','noise','safety'].forEach((key,i)=>form.set('owner_'+key,d.rates[i]));
      form.set('owner_overall_rating',q('.stars').dataset.v);
      d.rec.forEach(v=>form.append('recommendations',v));files.forEach(f=>form.append('pictures',f));
      busy=true;
      try{
        const point=await geocode(values.address);
        if(point){form.set('latitude',point.y);form.set('longitude',point.x);}
        const result=await submit('/rooms/register',form);location.href=detail(result.room_id);
      }catch(e){message(e.message);busy=false;}
    };
  }
  async function geocode(address){
    if(!C.kakao_key)return null;
    return new Promise(resolve=>{
      let settled=false;const done=result=>{if(!settled){settled=true;resolve(result);}};
      const timeout=setTimeout(()=>done(null),5000);
      const search=()=>{try{kakao.maps.load(()=>{new kakao.maps.services.Geocoder().addressSearch(address,(result,status)=>{clearTimeout(timeout);done(status===kakao.maps.services.Status.OK?result[0]:null);});});}catch(_){done(null);}};
      if(window.kakao?.maps?.services){search();return;}
      const script=document.createElement('script');script.src='https://dapi.kakao.com/v2/maps/sdk.js?autoload=false&libraries=services&appkey='+encodeURIComponent(C.kakao_key);script.onload=search;script.onerror=()=>done(null);document.head.append(script);
    });
  }
  if(C.page==='inquiry'&&C.room){
    const r=C.room;text('#sT',r.title);text('#sL',loc(r));text('#sP',money(r));text('#sW',r.owner_id);photo(q('#sPh'),r.images[0]);
    const choices=['채광은 어떤가요?','방음은 괜찮나요?','수압·온수는 잘 나오나요?','관리비는 실제로 얼마나 나오나요?','밤길은 안전한가요?','곰팡이·결로는 없나요?','물려주는 물건은 아직 남아 있나요?','입주 시기를 조정할 수 있나요?'];
    [[q('#qs'),choices,false],[q('#vt'),['오전 (9–12시)','오후 (12–18시)','저녁 (18–21시)'],true]].forEach(([box,items,single])=>items.forEach(t=>{const b=node('button','chip',t);b.onclick=()=>{if(single)all('.chip',box).forEach(x=>x.classList.remove('on'));b.classList.toggle('on');};box.append(b);}));
    const mode=m=>{all('.seg button').forEach(b=>b.classList.toggle('on',b.dataset.m===m));q('#secAsk').hidden=m==='visit';q('#secVisit').hidden=m!=='visit';refit();};
    all('.seg button').forEach(b=>b.onclick=()=>mode(b.dataset.m));mode(new URLSearchParams(location.search).get('mode')||'ask');
    q('#back').onclick=()=>location.href=detail(r.room_id);
    q('#send').onclick=()=>text('#err','문의·방문 요청 서버 기능은 아직 준비 중이에요. 요청이 전송되지 않았어요.');
  }
  if(C.page==='inbox'){
    q('#list').append(node('div','ib-empty','문의·방문 요청 서버 기능은 아직 준비 중이에요.'));
    all('.ib-tabs button').forEach(b=>b.onclick=()=>all('.ib-tabs button').forEach(x=>x.classList.toggle('on',x===b)));
  }
  refit();
})();
