/* Uses the original inbox cards; all decisions are authorized by the server. */
window.renderVisitControls = (card, record, csrf, refresh) => {
  const plan=record.visit;if(!plan)return;
  const node=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;};
  const box=node('section','visit-box'),label=node('span','visit-label '+plan.status,plan.label);
  box.append(label,node('p','visit-time',plan.date+' · '+plan.time));
  const actions=plan.actions||[];let date,start,duration;
  if(actions.includes('confirm')||actions.includes('propose')){
    const tools=node('div','visit-tools');
    const field=(text,input)=>{const label=node('label','',text);label.append(input);tools.append(label);};
    date=node('input');date.type='date';date.value=plan.date;date.required=true;field('방문 날짜',date);
    start=node('input');start.type='time';start.step='1800';start.min='09:00';start.max='20:30';start.value=plan.start_time;start.required=true;field('시작 시간',start);
    duration=node('select');[30,60].forEach(value=>{const option=node('option','',value+'분');option.value=value;duration.append(option);});duration.value=String(plan.duration_minutes||30);field('방문 시간',duration);
    box.append(tools);
  }
  const controls=node('div','visit-actions'),error=node('div','err');error.setAttribute('role','alert');
  const names={confirm:'이 일정으로 확정',propose:'다른 일정 제안',accept:'제안 일정 수락',reject:'요청 거절',cancel:'방문 취소'};
  actions.forEach(action=>{
    const button=node('button','btn '+(['confirm','accept'].includes(action)?'pri':''),names[action]);button.type='button';
    button.onclick=async()=>{
      if(button.disabled)return;
      if(['reject','cancel'].includes(action)&&!confirm(action==='cancel'?'방문 요청을 취소할까요?':'방문 요청을 거절할까요?'))return;
      controls.querySelectorAll('button').forEach(b=>b.disabled=true);error.textContent='';
      const form=new FormData();form.set('csrf_token',csrf);form.set('action',action);
      form.set('revision',plan.revision||'');
      if(date){form.set('date',date.value);form.set('start_time',start.value);form.set('duration_minutes',duration.value);}
      try{const response=await fetch('/inquiries/'+record.inquiry_id+'/visit?format=json',{method:'POST',body:form,credentials:'same-origin'});const data=await response.json();if(!response.ok)throw new Error(data.error||'일정을 저장하지 못했어요.');await refresh();}
      catch(e){error.textContent=e.message;controls.querySelectorAll('button').forEach(b=>b.disabled=false);}
    };controls.append(button);
  });
  box.append(controls,error);card.append(box);
};
