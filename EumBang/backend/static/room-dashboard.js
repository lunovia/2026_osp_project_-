(() => {
  'use strict';
  const feedback=message=>{const box=document.querySelector('.dash-feedback');if(box){box.hidden=!message;box.textContent=message;if(message)box.scrollIntoView({block:'nearest'});}};
  async function post(url,body){const response=await fetch(url+'?format=json',{method:'POST',body,credentials:'same-origin'});const data=await response.json();if(!response.ok)throw new Error(data.error||'저장하지 못했어요.');return data;}
  document.querySelectorAll('[data-ajax-form]').forEach(form=>form.addEventListener('submit',async event=>{
    event.preventDefault();if(form.dataset.busy==='1')return;
    if(form.dataset.confirm&&!confirm(form.dataset.confirm))return;
    feedback('');const button=form.querySelector('button[type=submit]');form.dataset.busy='1';button.disabled=true;
    try{const data=await post(form.action,new FormData(form));location.href=form.dataset.redirect||data.redirect||location.pathname;}
    catch(error){feedback(error.message);form.dataset.busy='';button.disabled=false;}
  }));
  const payload=document.getElementById('dashboard-data');if(!payload)return;
  const data=JSON.parse(payload.textContent),form=document.getElementById('compareForm');
  const selection=()=>[...form.querySelectorAll('input[name=id]:checked')];
  form.addEventListener('change',event=>{if(selection().length>3){event.target.checked=false;feedback('한 번에 3개까지 비교할 수 있어요.');}else feedback('');document.getElementById('compareCount').textContent=selection().length;document.getElementById('compareButton').disabled=selection().length<2;});
  form.addEventListener('submit',event=>{if(selection().length<2||selection().length>3){event.preventDefault();feedback('비교할 방을 2~3개 선택해 주세요.');}});
  document.querySelectorAll('[data-unsave]').forEach(button=>button.onclick=async()=>{
    if(button.disabled)return;button.disabled=true;const body=new FormData();body.set('csrf_token',data.csrf_token);body.set('saved','0');
    try{await post('/favorites/'+button.dataset.unsave,body);location.reload();}catch(error){feedback(error.message);button.disabled=false;}
  });
  let legacy=[];try{const raw=JSON.parse(localStorage.getItem('eumbang_room_favorites:'+data.user)||'[]');if(Array.isArray(raw))legacy=[...new Set(raw.filter(id=>typeof id==='string'&&/^[a-f0-9]{32}$/.test(id)))].slice(0,100);}catch(_){}
  const button=document.getElementById('importFavorites');button.hidden=!legacy.length;
  button.onclick=async()=>{button.disabled=true;const body=new FormData();body.set('csrf_token',data.csrf_token);legacy.forEach(id=>body.append('room_id',id));try{await post('/favorites/import',body);location.reload();}catch(error){feedback(error.message);button.disabled=false;}};
})();
