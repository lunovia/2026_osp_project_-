/* HTTP adapter for the unchanged frontend Auth interface; no local passwords. */
(() => {
  const data = JSON.parse(document.getElementById('original-backend-data').textContent);
  let user = data.user.id ? data.user : null;
  async function call(action, values = {}) {
    try {
      const url=action==='send-code'?'/signup/send-code':action==='verify-code'?'/signup/verify-code':'/frontend-api/auth/'+action;
      const response = await fetch(url, {method:'POST',
        body:new URLSearchParams({...values, csrf_token:data.auth_csrf}), credentials:'same-origin'});
      const result = await response.json();
      if (result.csrf_token) data.auth_csrf = result.csrf_token;
      if (result.ok && result.user) user = result.user;
      return result;
    } catch (_) { return {ok:false,error:'서버에 연결하지 못했어요. 다시 시도해 주세요.'}; }
  }
  window.Auth = {
    session: () => user,
    login: (id,pw) => call('login',{id,pw}),
    signup: d => call('signup',{id:d.id,pw:d.pw,pw_confirm:d.pw2,nickname:d.nick,email:d.email,phone:d.tel||'',agree:d.agree?'on':'',
                               purpose:({buy:'find',sell:'offer'})[d.purpose] || d.purpose}),
    logout: async () => { const result = await call('logout'); if(result.ok) user=null; return result; },
    sendCode: email => call('send-code',{email}),
    verifyCode: (email,code) => call('verify-code',{email,code})
  };
  // Read older room drafts without overwriting or discarding the stored record.
  window.originalDraft = d => {
    const f=d.fields||{},v=(key,fallback='')=>Array.isArray(f[key])?f[key][0]:fallback;
    return {...d,title:d.title||v('title'),loc:d.loc||v('address'),
      price:d.price||('월세 '+v('monthly_rent','0')+' / 보증금 '+v('deposit','0')),
      period:d.period||v('residence_period'),size:d.size||(v('size')?v('size')+'평 · '+v('floor')+'층':''),
      available_date:d.available_date||v('available_date'),memo:d.memo||v('tenant_comment'),
      rates:d.rates||['light','water','noise','safety'].map(k=>v('owner_'+k,'4')),
      rec:d.rec||f.recommendations||[],overall:d.overall??4};
  };
  // Capture logout before the original common.js navigates, so clearing the
  // server session completes before another authenticated page can load.
  document.addEventListener('click',async event => {
    if (!event.target.closest('#ieum-logout,#logout')) return;
    event.preventDefault(); event.stopImmediatePropagation();
    const result = await Auth.logout();
    if (result.ok) location.href='/frontend/ieumbang/login.html'; else alert(result.error);
  },true);
})();
