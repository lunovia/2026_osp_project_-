/* Small review summary shared by the team's existing room and map cards. */
window.RoomInsights = (() => {
  const labels={light:'채광',noise:'방음',safety:'보안 · 밤길',accuracy:'설명과 일치'};
  const node=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls;if(text!=null)e.textContent=text;return e;};
  function summary(data,roomId,compact=false){
    const s=data||{count:0,average:null,ratings:{},tags:[]},box=node('section','room-insights'+(compact?' compact':''));
    box.setAttribute('aria-label','입주 후기 요약');
    const heading=node('div','insight-heading'),title=node('b','','후기로 보는 생활');
    heading.append(title,node('span','',!s.count?'아직 입주 후기가 없어요':(s.average==null?'별점 미입력':'★ '+s.average)+' · 입주 후기 '+s.count+'개'));box.append(heading);
    if(s.count){
      const scores=node('div','insight-scores');
      Object.entries(labels).forEach(([key,label])=>{const score=s.ratings?.[key];scores.append(node('span','',label+' '+(score?.average??'—')));});box.append(scores);
      const tags=node('div','insight-tags');(s.tags||[]).slice(0,compact?3:8).forEach(t=>tags.append(node('span','',t.label+' · '+t.count)));box.append(tags);
      box.append(node('small','','작성자의 경험을 모은 평가예요.'));
    }
    const link=node('a','insight-link',s.count?'이 방 후기 보기 ›':'첫 후기 남기기 ›');link.href='/reviews/'+(s.count?'?room_id=':'register?room_id=')+encodeURIComponent(roomId);box.append(link);
    return box;
  }
  return {summary};
})();
