type ApprovalCall=(data:Record<string,unknown>)=>Promise<any>;
let epoch=0, owner='', english=false, call:ApprovalCall;
const id=(name:string)=>document.getElementById('approval-'+name)!;
const dialog=()=>id('dialog') as HTMLDialogElement;
const text=(zh:string,en:string)=>english?en:zh;
const escapeText=(v:unknown)=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]!));
const time=(v:number)=>new Date(v).toLocaleString(english?'en':'zh-CN');
const option=(v:string,label:string)=>'<option value="'+escapeText(v)+'">'+escapeText(label)+'</option>';
const title=()=>text('DSH 审批','DSH approvals');
const control=(a:string,v:string,i='')=>'<button type="button" data-approval="'+a+'" data-index="'+i+'">'+v+'</button>';
const field=(n:string)=>id(n) as HTMLInputElement;
const scopeName=(v:string)=>({session:text('此会话','Session'),chat:text('此聊天','Chat'),global:text('全部已绑定聊天','All bound chats')}[v]||'');

export function bindApprovals(address:string,en:boolean,request:ApprovalCall){
  if(!id('entry'))return;
  if(address!==owner||english!==en){
    ++epoch;
    if(dialog().open)dialog().close();
    owner=address;english=en;
  }
  call=request;
  id('entry').hidden=!owner;
  id('entry').querySelector('span')!.textContent=title();
}

export function openApprovals(){
  if(!owner)return;
  const sheet=dialog();
  const session=++epoch;
  let filter_sid='', filter_grant='';
  const active=()=>sheet.open&&epoch===session;
  sheet.innerHTML='<header><strong id="approval-title">'+title()+'</strong>'+control('close',text('关闭','Close'))+'</header>'+
    '<main id="approval-content"></main><div id="approval-msg" role="status"></div>';
  sheet.querySelector('header button')!.addEventListener('click',()=>sheet.close());
  sheet.onclose=()=>{
    if(!sheet.open&&epoch===session){++epoch;sheet.innerHTML='';document.getElementById('more-btn')?.focus()}
  };
  sheet.showModal();
  const content=id('content'),msg=id('msg');
  let busy=false;
  async function update(action='inspect',data:Record<string,unknown>={}){
    if(!active()||busy)return;
    busy=true;
    content.inert=true;
    msg.textContent=text('正在处理…','Working…');
    try{
      const result=await call({action,...data,filter_sid,filter_grant});
      if(!active())return;
      msg.textContent='';
      draw(result);
    }catch(error){
      if(active())msg.textContent=error instanceof Error?error.message:text('请求失败','Request failed');
    }finally{
      busy=false;
      if(active())content.inert=false;
    }
  }
  function draw(result:any){
    const {grants,sessions,audit,pending}=result;
    const choices=sessions.map((sid:string)=>option(sid,sid)).join('');
    const notices=pending.map((p:any,i:number)=>'<section>'+text('等待反重力答复','Delegated decision pending')+
      '<p>'+escapeText(p.sid)+' · '+time(p.deadline)+'</p><p>'+escapeText(p.action)+'</p>'+
      control('take',text('本人接管','Take over'),String(i))+'</section>').join('');
    const states:Record<string,string>={active:text('有效','Active'),paused:text('暂停','Paused'),blocked:text('仅人审','Human only')};
    const list=grants.map((g:any,i:number)=>'<section><b>'+scopeName(g.scope)+' · '+
      (g.status==='active'&&(g.expires<=Date.now()||!g.remaining)?text('已失效','Expired'):states[g.status])+'</b>'+
      '<p>'+escapeText(g.sid)+'</p><p>'+escapeText(g.directory)+'</p>'+
      (g.directory?'<p>'+g.max_bytes+' B · '+text('剩余 ','Remaining ')+g.remaining+' · '+time(g.expires)+'</p>':'')+
      '<div class="approval-row">'+(g.status==='active'?control('pause',text('暂停','Pause'),String(i)):'')+
      control('revoke',text('撤销','Revoke'),String(i))+control('filter',text('查看审计','View audit'),String(i))+'</div></section>').join('');
    const limit=(key:string,label:string,max:number,value:number)=>'<label>'+label+
      '<input type="number" min="1" required step="1" id="approval-'+key+'" max="'+max+'" value="'+value+'"></label>';
    const translations:Record<string,string>={'agent allow':'反重力允许','agent deny':'反重力拒绝','user allow':'用户允许','user deny':'用户拒绝',
      'user cancel':'用户取消',consume:'使用许可',manual:'转人工',native:'原生决定',file:'写入结果',request:'审批请求',revoke:'撤销',active:'开启委托',pause:'暂停',blocked:'仅人审'};
    const events=audit.map((a:any)=>'<details><summary>'+time(a.stamp)+' · '+
      escapeText(!english&&translations[a.event]||a.event)+'</summary><p>'+escapeText(a.sid)+'<br>'+
      escapeText(a.detail)+'</p><small>'+escapeText([a.grant_id,a.qid].filter(Boolean).join(' · '))+'</small></details>').join('');
    content.innerHTML='<p>'+text('默认由你审批。委托只允许在选定目录新建单个文本报告，不允许覆盖、删除、运行命令或联网。仅支持工作区可写模式。','You decide by default. Only a new text report in the selected folder may be delegated. No overwrite, deletion, commands or network. Requires workspace-write.')+'</p>'+
      notices+list+'<form id="approval-form"><label>'+text('范围','Scope')+'<select id="approval-scope">'+
      ['session','chat','global'].map(v=>option(v,scopeName(v))).join('')+'</select></label>'+
      '<label id="approval-session-label">'+text('DSH 会话','DSH session')+'<select id="approval-sid">'+option('',text('选择会话','Choose a session'))+choices+'</select></label>'+
      '<label><input type="checkbox" id="approval-operation"> '+text('允许反重力代答新建报告审批','Delegate report decisions')+' (.txt / .md)</label>'+
      '<div class="approval-limits">'+limit('size',text('字节上限','Bytes'),65536,65536)+limit('count',text('次数','Uses'),100,1)+limit('minutes',text('分钟','Minutes'),1440,60)+'</div>'+
      '<div class="approval-row">'+control('grant',text('选择目录并确认','Select folder and confirm'))+control('block',text('仅限本人审批','Human only'))+'</div></form>'+
      '<h3>'+text('审批记录','Audit')+'</h3><label>'+text('按会话筛选','Filter by session')+
      '<select id="approval-filter">'+option('',text('所有会话','All sessions'))+choices+'</select></label>'+
      '<div class="approval-row">'+(filter_grant?control('reset',text('清除授权筛选','All grants')):'')+
      control('inspect',text('刷新','Refresh'))+'</div>'+events;
    field('filter').value=filter_sid;
    field('filter').onchange=()=>{filter_sid=field('filter').value;void update()};
    const validate=()=>{
      const sessionScope=field('scope').value==='session';
      id('session-label').hidden=!sessionScope;
      const missing=sessionScope&&!field('sid').value;
      (content.querySelector('[data-approval=grant]') as HTMLButtonElement).disabled=missing||!field('operation').checked;
      (content.querySelector('[data-approval=block]') as HTMLButtonElement).disabled=missing;
    };
    id('form').onchange=validate;validate();
    id('form').onsubmit=e=>e.preventDefault();
    content.onclick=e=>{
      const b=(e.target as Element).closest('button');
      if(!b||!active()||b.disabled)return;
      const key=b.dataset.approval, i=Number(b.dataset.index);
      if(key==='grant'||key==='block'){
        if(key==='grant'&&!(id('form') as HTMLFormElement).reportValidity())return;
        void update(key,{scope:field('scope').value,sid:field('sid').value,
          operation:field('operation').checked?'create_text_report':'',max_bytes:Number(field('size').value),
          count:Number(field('count').value),minutes:Number(field('minutes').value)});
      }else if(key==='pause'||key==='revoke')void update(key,{id:grants[i].id,revision:grants[i].revision});
      else if(key==='take')void update(key,{qid:pending[i].qid,attempt:pending[i].attempt});
      else if(key==='filter'||key==='reset'){
        filter_grant=key==='reset'?'':grants[i].id;
        filter_sid='';
        void update().then(()=>{if(active())id('filter').scrollIntoView({block:'center'})});
      }else if(key==='inspect')void update();
    };
  }
  void update();
}
