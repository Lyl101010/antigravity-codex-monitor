import { syncSelects } from './picker';
type ApprovalCall=(data:Record<string,unknown>)=>Promise<any>;
let epoch=0, owner='', english=false, call:ApprovalCall;
const id=(name:string)=>document.getElementById('approval-'+name)!;
const text=(zh:string,en:string)=>english?en:zh;
const escapeText=(v:unknown)=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]!));
const time=(v:number)=>new Date(v).toLocaleString(english?'en':'zh-CN');
const option=(v:string,label:string)=>'<option value="'+escapeText(v)+'">'+escapeText(label)+'</option>';
const control=(a:string,v:string,i='')=>'<button type="button" data-approval="'+a+'" data-index="'+i+'">'+v+'</button>';
const field=(n:string)=>id(n) as HTMLInputElement;
const scopeName=(v:string)=>({session:text('此会话','Session'),chat:text('此聊天','Chat'),global:text('全部已绑定聊天','All bound chats')}[v]||'');

export function bindApprovals(address:string,en:boolean,request:ApprovalCall){
  if(address!==owner||english!==en)++epoch;
  owner=address;english=en;call=request;
}

// Mount only on the first visit. Keep edits when switching sections, but
// discard the view and ignore old responses when the drawer or chat changes.
export function mountApprovals(panel:HTMLElement){
  if(!owner||panel.childElementCount)return;
  const session=++epoch;
  let filter_sid='', filter_grant='';
  panel.innerHTML='<div id="approval-content"></div><div id="approval-msg" role="status"></div>';
  const content=id('content'),msg=id('msg');
  const active=()=>content.isConnected&&!!content.closest('dialog[open]')&&epoch===session;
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
    const notices=pending.map((p:any,i:number)=>'<section>'+text('正在等待反重力审批','Waiting for Antigravity to decide')+
      '<p>'+text('会话：','Session: ')+escapeText(p.sid)+'\n'+text('答复截止时间：','Reply due: ')+time(p.deadline)+'</p><p>'+escapeText(p.action)+'</p>'+
      control('take',text('本人接管','Take over'),String(i))+'</section>').join('');
    const states:Record<string,string>={active:text('已开启委托','Delegation active'),paused:text('已暂停委托','Delegation paused'),blocked:text('仅限本人审批','Only you can approve')};
    const operations:Record<string,string>={
      create_text_report:text('新建报告','New report')+' (.txt / .md)',
      create:text('新建文件','Create file'), edit:text('编辑匹配文本','Edit matching text'),
      replace:text('覆盖整个文件','Replace entire file'),
    };
    const box=(name:string)=>field(name==='create_text_report'?'operation':name);
    const selected=()=>Object.keys(operations).filter(k=>box(k).checked);
    const list=grants.map((g:any,i:number)=>'<section><b>'+scopeName(g.scope)+text('：',': ')+
      (g.status==='active'&&(g.expires<=Date.now()||!g.remaining)?text('授权已失效','Grant expired'):states[g.status])+'</b>'+
      '<p>'+(g.sid?text('会话：','Session: ')+escapeText(g.sid):'')+'</p><p>'+(g.directory?text('允许的目录：','Allowed folder: ')+escapeText(g.directory):'')+'</p>'+
      (g.directory?'<p>'+text('允许的操作：','Allowed actions: ')+escapeText((g.operations||['create_text_report']).map((k:string)=>operations[k]).join(text('、',', ')))+
       (g.extensions?.length?'\n'+text('文件类型：','File types: ')+escapeText(g.extensions.join(', ')):'')+'</p>':'')+
      (g.directory?'<p>'+text('单个文件上限：','Limit per file: ')+g.max_bytes+text(' 字节\n剩余审批次数：',' bytes\nRemaining decisions: ')+g.remaining+
        text('\n授权到期时间：','\nExpires: ')+time(g.expires)+'</p>':'')+
      '<div class="approval-row">'+(g.status==='active'?control('pause',text('暂停','Pause'),String(i)):'')+
      control('revoke',text('撤销','Revoke'),String(i))+control('filter',text('查看审计','View audit'),String(i))+'</div></section>').join('');
    const limit=(key:string,label:string,max:number,value:number)=>'<label>'+label+
      '<input type="number" min="1" required step="1" id="approval-'+key+'" max="'+max+'" value="'+value+'"></label>';
    const translations:Record<string,string>={'agent allow':'反重力允许','agent deny':'反重力拒绝','user allow':'用户允许','user deny':'用户拒绝',
      'user cancel':'用户取消',consume:'使用许可',manual:'转人工',native:'原生决定',file:'写入结果',request:'审批请求',revoke:'撤销',active:'开启委托',pause:'暂停',blocked:'仅限本人审批'};
    const events=audit.map((a:any)=>'<details><summary>'+escapeText(!english&&translations[a.event]||a.event)+
      text('（',' (')+time(a.stamp)+text('）',')')+'</summary><p>'+escapeText(a.sid)+'<br>'+
      escapeText(a.detail)+'</p><small>'+[a.grant_id&&text('授权编号：','Grant ID: ')+escapeText(a.grant_id),
        a.qid&&text('审批编号：','Request ID: ')+escapeText(a.qid)].filter(Boolean).join('<br>')+'</small></details>').join('');
    content.innerHTML='<p>'+text('默认由你审批。委托仅适用于工作区可写模式下指定目录内的单个 UTF-8 文件。删除文件、命令、联网和完全访问仍需本人审批。','You decide by default. Delegate a single UTF-8 file in the selected folder with workspace-write. File deletion, commands, network and full access still require you.')+'</p>'+
      notices+list+'<form id="approval-form"><label>'+text('范围','Scope')+'<select id="approval-scope">'+
      ['session','chat','global'].map(v=>option(v,scopeName(v))).join('')+'</select></label>'+
      '<label id="approval-session-label">'+text('DSH 会话','DSH session')+'<select id="approval-sid">'+option('',text('选择会话','Choose a session'))+choices+'</select></label>'+
      '<fieldset><legend>'+text('允许反重力代答','Delegate decisions')+'</legend>'+
      Object.entries(operations).map(([k,label])=>'<label><input type="checkbox" id="approval-'+
        (k==='create_text_report'?'operation':k)+'"> '+label+'</label>').join('')+
      '<label id="approval-types" hidden>'+text('普通写入与编辑的扩展名','Extensions for write and edit')+
      '<input id="approval-extensions" type="text" value=".txt, .md" maxlength="240" required></label></fieldset>'+
      '<div class="approval-limits">'+limit('size',text('字节上限','Bytes'),65536,65536)+limit('count',text('次数','Uses'),100,1)+limit('minutes',text('分钟','Minutes'),1440,60)+'</div>'+
      '<div class="approval-row">'+control('grant',text('选择目录并确认','Select folder and confirm'))+control('block',text('仅限本人审批','Human only'))+'</div></form>'+
      '<h3>'+text('审批记录','Audit')+'</h3><label>'+text('按会话筛选','Filter by session')+
      '<select id="approval-filter">'+option('',text('所有会话','All sessions'))+choices+'</select></label>'+
      '<div class="approval-row">'+(filter_grant?control('reset',text('清除授权筛选','All grants')):'')+
      control('inspect',text('刷新','Refresh'))+'</div>'+events;
    field('filter').value=filter_sid;
    syncSelects(content);
    field('filter').onchange=()=>{filter_sid=field('filter').value;void update()};
    const validate=()=>{
      const sessionScope=field('scope').value==='session';
      id('session-label').hidden=!sessionScope;
      const missing=sessionScope&&!field('sid').value;
      const files=selected().some(k=>k!=='create_text_report');
      id('types').hidden=!files;
      field('extensions').disabled=!files;
      (content.querySelector('[data-approval=grant]') as HTMLButtonElement).disabled=missing||!selected().length;
      (content.querySelector('[data-approval=block]') as HTMLButtonElement).disabled=missing;
    };
    id('form').onchange=validate;validate();
    id('form').onsubmit=e=>e.preventDefault();
    content.onclick=e=>{
      const b=(e.target as Element).closest<HTMLButtonElement>('button[data-approval]');
      if(!b||!active()||b.disabled)return;
      const key=b.dataset.approval, i=Number(b.dataset.index);
      if(key==='grant'||key==='block'){
        if(key==='grant'&&!(id('form') as HTMLFormElement).reportValidity())return;
        void update(key,{scope:field('scope').value,sid:field('sid').value,
          operations:selected(),extensions:field('extensions').value.toLowerCase().split(/[,，\s]+/).filter(Boolean),
          max_bytes:Number(field('size').value),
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
