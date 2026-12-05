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
    const t=q('.info .tags');t.replaceChildren(node('span','tg',(r.status==='available'?'입주 가능 · '+r.available_date:'모집 마감')));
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
    const allItems=node('a','handover-all-link','모든 물건 보기 ('+C.handovers.length+') ›');allItems.href='/handover/?room_id='+encodeURIComponent(r.room_id);gp.append(allItems);
    if(window.RoomInsights)q('#review').append(window.RoomInsights.summary(C.review_summary,r.room_id));
    q('#goAsk').onclick=()=>location.href='/frontend/files/inquiry.html?id='+r.room_id+'&mode=ask';
    q('#goVisit').onclick=()=>location.href='/frontend/files/inquiry.html?id='+r.room_id+'&mode=visit';
    if(r.owner_id===C.user.id||r.status!=='available'){[q('#goAsk'),q('#goVisit')].forEach(b=>{b.disabled=true;b.title=r.status==='available'?'내가 등록한 방에는 문의할 수 없어요.':'모집이 마감된 방이에요.';});}
    if(r.owner_id===C.user.id){const actions=node('div','row');[['정보 수정','/rooms/'+r.room_id+'/edit'],['내 방 관리','/rooms/mine']].forEach(([label,url])=>{const a=node('a','btn',label);a.href=url;actions.append(a);});q('.info').append(actions);}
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
    const favorite=q('.hb');let saved=Boolean(C.is_favorite);
    const updateFavorite=()=>{favorite.classList.toggle('on',saved);favorite.textContent=saved?'♥':'♡';favorite.setAttribute('aria-pressed',String(saved));favorite.title=saved?'찜 해제':'찜한 방에 추가';};
    updateFavorite();favorite.addEventListener('click',async event=>{event.stopPropagation();if(favorite.disabled)return;favorite.disabled=true;const form=new FormData();form.set('csrf_token',C.dashboard_csrf);form.set('saved',saved?'0':'1');try{const result=await submit('/favorites/'+r.room_id,form);saved=result.saved;updateFavorite();}catch(error){message(error.message);}finally{favorite.disabled=false;}});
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
    [[q('#qs'),C.questions,false],[q('#vt'),C.time_slots,true]].forEach(([box,items,single])=>items.forEach(t=>{const b=node('button','chip',t);b.type='button';b.onclick=()=>{if(single)all('.chip',box).forEach(x=>x.classList.remove('on'));b.classList.toggle('on');};box.append(b);}));
    let kind='ask',busy=false;
    q('#vd').min=C.min_date;q('#vd').max=C.max_date;
    const mode=m=>{kind=m==='visit'?'visit':'ask';all('.seg button').forEach(b=>b.classList.toggle('on',b.dataset.m===kind));q('#secAsk').hidden=kind==='visit';q('#secVisit').hidden=kind!=='visit';text('h1',kind==='visit'?'방문 약속 잡기':'살던 학생에게 문의하기');text('#send',kind==='visit'?'방문 요청 보내기':'문의 보내기');text('#err','');refit();};
    all('.seg button').forEach(b=>b.onclick=()=>mode(b.dataset.m));mode(new URLSearchParams(location.search).get('mode')||'ask');
    q('#back').onclick=()=>location.href=detail(r.room_id);
    q('#send').onclick=async()=>{
      if(busy)return;busy=true;q('#send').disabled=true;text('#err','');
      const f=tokens();f.set('room_id',r.room_id);f.set('type',kind);f.set('request_id',C.request_id);f.set('msg',q('#msg').value);
      all('#qs .chip.on').forEach(b=>f.append('questions',b.textContent));f.set('date',q('#vd').value);f.set('time',q('#vt .chip.on')?.textContent||'');
      try{const result=await submit('/inquiries/',f);location.href=result.redirect;}
      catch(e){text('#err',e.message);busy=false;q('#send').disabled=false;}
    };
  }
  if(C.page==='inbox'){
    let items=C.inquiries||[],tab=new URLSearchParams(location.search).get('tab')==='recv'?'recv':'sent';
    const box=q('#list');q('#note').hidden=true;
    const stamp=value=>{const d=new Date(value);return Number.isNaN(d.getTime())?'':d.toLocaleString('ko-KR',{timeZone:'Asia/Seoul'});};
    async function refreshInbox(){const response=await fetch('/inquiries/?format=json',{credentials:'same-origin',cache:'no-store'});const data=await response.json();if(!response.ok)throw new Error(data.error||'문의함을 다시 불러오지 못했어요.');items=data.inquiries;C.csrf_token=data.csrf_token;drawInbox();}
    function drawInbox(){
      all('.ib-tabs button').forEach(b=>b.classList.toggle('on',b.dataset.t===tab));box.replaceChildren();
      const mine=items.filter(x=>(tab==='sent'?x.sender_id:x.owner_id)===C.user.id);
      if(!mine.length)box.append(node('div','ib-empty',tab==='sent'?'보낸 문의가 없어요. 방 상세에서 문의를 보내 보세요.':'받은 문의가 없어요.'));
      mine.forEach(x=>{
        const card=node('div','ib-item'),head=node('div','h'),label=node('span','tg'+(x.type==='visit'?' pe':''),x.type==='visit'?'방문 요청':'문의');
        const title=node('h3'),link=node('a','',x.room_title);link.href=detail(x.room_id);title.append(link,document.createTextNode(' · '+(tab==='sent'?x.owner_id+' 님에게':x.sender_id+' 님이 보냄')));
        head.append(label,title,node('span','when',stamp(x.created_at)));card.append(head);
        const list=node('ul');(x.type==='visit'?['희망 날짜: '+x.date,'희망 시간대: '+x.time,'방문 상태와 제안 시간은 아래에서 확인해 주세요.']:x.questions).forEach(t=>list.append(node('li','',t)));card.append(list);
        if(x.msg)card.append(node('div','msg',x.msg));
        if(x.reply){const reply=node('div','rep');reply.append(node('b','','답변'),document.createTextNode(' · '+x.owner_id+' · '+stamp(x.replied_at)),node('br'),document.createTextNode(x.reply));card.append(reply);}
        else if(tab==='recv'){
          const form=node('div','rf'),input=node('input'),button=node('button','btn pri','답변 보내기'),error=node('div','err');input.placeholder='답변을 입력해 주세요';input.maxLength=1000;input.setAttribute('aria-label','답변');button.type='button';
          button.onclick=async()=>{if(button.disabled)return;button.disabled=true;error.textContent='';const f=tokens();f.set('reply',input.value);
            try{await submit('/inquiries/'+x.inquiry_id+'/reply',f);await refreshInbox();}
            catch(e){error.textContent=e.message;button.disabled=false;}};
          form.append(input,button);card.append(form,error);
        }else card.append(node('div','msg','아직 답변이 없어요.'));
        if(window.renderVisitControls)window.renderVisitControls(card,x,C.csrf_token,refreshInbox);
        box.append(card);
      });refit();
    }
    all('.ib-tabs button').forEach(b=>b.onclick=()=>{tab=b.dataset.t;drawInbox();});drawInbox();
  }
  refit();
})();
