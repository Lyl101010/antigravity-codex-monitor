import { language } from './language';

type Branch = {sid:string; attempt:string; root:string; parent:string; name:string; task:string; state:string;
  activity:number; mode:string; token?:string; delivery?:string[]};
type Receipt = {id:string; sid:string; attempt:string; state:string; mode:string; reason?:string};
type Message = {mid:string;role:string;body:string;stamp:number};
type Page = {dispatch:string;children:Branch[];messages:Message[];before?:number;receipts?:Receipt[];selected?:string};
type Request = (owner:string,dispatch:string,action:string,data:Record<string,unknown>)=>Promise<any>;
type Draft = {text:string;mode:string;request?:string;error?:string;busy?:boolean;top?:number};
const mounted = new WeakSet<HTMLElement>();
const drafts = new Map<string,Draft>();
const heights = new Map<string,number>();
const targets = new Map<string,{attempt:string;sid:string}>();
const expanded = new Set<string>();
const text = (zh:string,en:string) => language==='en'?en:zh;
const labels:Record<string,[string,string]> = {
  running:['运行中','Running'],idle:['空闲','Idle'],completed:['已完成','Completed'],failed:['失败','Failed'],
  interrupted:['已中断','Interrupted'],unavailable:['不可用','Unavailable'],external:['外部','External'],
  unknown:['结果未知，请核对原生记录','Unknown. Check the native session.'],task:['委派任务','Task'],
  assistant:['子代理','Subagent'],agent:['来自代理','From agent'],user:['用户输入','User input'],
  steer:['当前回合','Current turn'],followup:['下一回合','Next turn'],pending:['等待投递','Pending'],
  claimed:['等待确认','Awaiting receipt'],accepted:['收件箱已接收','Inbox accepted'],
  expired:['目标已退出或授权失效','Offline or expired'],closed:['连接已关闭','Connection closed'],
  'subagent/unauthorized':['无权限','Not authorized'],'subagent/delivery-unavailable':['当前无可用容量','At capacity'],
  'subagent/not-resumable':['无法续接','Not resumable'],turn:['该回合不可用','Turn unavailable']
};
function label(key:string) {return labels[key]?text(...labels[key]):key;}
function keyOf(b:{sid:string;attempt:string}) {return JSON.stringify([b.attempt,b.sid]);}
function remember(key:string, value?:string) {
  // Persist only the selected identity, never private message text or prompt grants.
  try {
    if(value!==undefined) sessionStorage.setItem(key,value);
    return sessionStorage.getItem(key);
  } catch {return null;}
}

export function bindChildren(feed:HTMLElement, esc:(value:unknown)=>string, request:Request) {
  feed.querySelectorAll<HTMLElement>('section[data-children]').forEach(section=>{
    if (mounted.has(section)) return;
    mounted.add(section);
    const dispatch = section.dataset.children!, owner = section.dataset.owner!;
    const scope = 'branches:'+JSON.stringify([owner,dispatch]);
    let selected = targets.get(scope);
    if (!selected) {
      try {
        const prior = JSON.parse(remember(scope)||'null');
        if(typeof prior?.sid==='string'&&typeof prior.attempt==='string') selected=prior;
      } catch {}
    }
    const tabs = [text('派单会话','Dispatch'),text('子代理','Subagents')];
    section.innerHTML = `<nav class="branch-tabs"><button type="button" aria-pressed="true">${tabs[0]}</button>
      <button type="button" aria-pressed="false">${tabs[1]}</button></nav>
      <div class="branch-pane" hidden>
        <div class="branch-list"></div>
        <div class="branch-split" tabindex="0" role="separator" aria-orientation="horizontal"
             aria-label="${text('调整列表高度','Resize subagent list')}" aria-valuemin="74" aria-valuemax="360"></div>
        <div class="branch-target"></div>
        <div class="branch-history" tabindex="0"></div>
        <div class="branch-compose"></div>
        <div class="branch-receipt" role="status"></div>
        <div class="branch-error" role="alert"></div>
      </div>`;
    const get = (cls:string) => section.querySelector<HTMLElement>('.branch-'+cls)!;
    const [main, children] = section.querySelectorAll<HTMLButtonElement>('nav button');
    const pane=get('pane'), list=get('list'), history=get('history'), compose=get('compose'), split=get('split');
    let generation=0, timer:number|undefined, previous='', target:Branch|undefined, entries:Message[] = [];
    let cursor:number|undefined;
    const alive=()=>section.isConnected&&!pane.hidden;
    const size=(px:number)=>{
      const height=Math.round(Math.min(360,Math.max(74,px)));
      heights.set(scope,height);list.style.height=height+'px';split.setAttribute('aria-valuenow',String(height));
    };
    size(heights.get(scope)||120);
    split.onpointerdown=event=>{
      const start=event.clientY, initial=list.offsetHeight;
      split.setPointerCapture(event.pointerId);
      split.onpointermove=e=>size(initial+e.clientY-start);
    };
    split.onlostpointercapture=()=>{split.onpointermove=null;};
    split.onkeydown=e=>{
      if(['ArrowDown','ArrowUp'].includes(e.key)){
        e.preventDefault();size(list.offsetHeight+(e.key==='ArrowDown'?18:-18));
      }
    };
    const draftFor=(child:Branch)=>{
      const id=scope+keyOf(child);
      if(!drafts.has(id))drafts.set(id,{text:'',mode:'steer'});
      return drafts.get(id)!;
    };
    function editor(child:Branch) {
      const draft=draftFor(child);
      const modes=child.delivery||[];
      const key=JSON.stringify([keyOf(child),child.token,modes]);
      if (compose.dataset.key!==key) {
        compose.dataset.key=key;
        if(!child.token||!modes.length) {
          compose.textContent=child.mode==='exec'?text('Codex exec 仅支持查看','Codex exec is read-only'):
            text('只读 · 目标当前不接受输入','Read-only · Input unavailable');
          return;
        }
        if(!modes.includes(draft.mode))draft.mode=modes[0];
        compose.innerHTML=`<textarea rows="2" maxlength="4000" placeholder="${text('给子代理的消息','Message to subagent')}" aria-label="${text('给子代理的消息','Message to subagent')}"></textarea>
          <div><select aria-label="${text('投递方式','Delivery')}">${modes.map(mode=>
            `<option value="${esc(mode)}">${esc(label(mode))}</option>`).join('')}</select>
          <button type="button">${text('发送给子代理','Send to subagent')}</button></div>`;
        const input=compose.querySelector('textarea')!, select=compose.querySelector('select')!, button=compose.querySelector('button')!;
        input.value=draft.text;select.value=draft.mode;
        input.oninput=()=>{draft.text=input.value;draft.request=undefined;draft.error='';button.disabled=!draft.text.trim();};
        select.onchange=()=>{draft.mode=select.value;draft.request=undefined;};
        button.onclick=async()=>{
          if(!alive()||!button.isConnected||draft.busy||!draft.text.trim()||child.token!==target?.token||
              keyOf(child)!==keyOf(target)||!modes.includes(draft.mode))return;
          draft.busy=true;draft.error='';
          draft.request ||= crypto.randomUUID();
          const args={sid:child.sid,attempt:child.attempt,token:child.token,request:draft.request,
            mode:draft.mode,message:draft.text};
          editor(child);
          try {
            const result=await request(owner,dispatch,'send',args);
            const r:Receipt=result?.receipt;
            if(result?.error)throw Error(result.error);
            if(!r||r.id!==args.request||r.sid!==child.sid||r.attempt!==child.attempt||r.mode!==args.mode)
              throw Error(label('unknown'));
            // The original textarea can already be detached after a tab switch.
            if(draft.request===args.request){draft.text='';draft.request=undefined;}
          } catch (e) {draft.error=String(e);}
          finally {
            draft.busy=false;
            if(alive()&&target&&keyOf(target)===keyOf(child)) {
              editor(target);void refresh();
            }
          }
        };
      }
      const input=compose.querySelector('textarea');
      if(!input)return;
      if(input.value!==draft.text)input.value=draft.text;
      input.readOnly=!!draft.busy;
      compose.querySelector('button')!.disabled=!!draft.busy||!draft.text.trim();
      compose.querySelector('select')!.disabled=!!draft.busy;
    }
    function choose(b:Branch) {
      if(selected&&keyOf(selected)===keyOf(b))return;
      // Clearing an overflowing list may emit a scroll before the new RPC
      // returns. Detach the old handler before the browser resets scrollTop.
      if(target&&history.clientHeight)draftFor(target).top=history.scrollTop;
      history.onscroll=null;
      selected={sid:b.sid,attempt:b.attempt};
      targets.set(scope,selected);remember(scope,JSON.stringify(selected));
      target=undefined;entries=[];cursor=undefined;
      history.replaceChildren();compose.replaceChildren();delete compose.dataset.key;
      get('target').textContent=b.name;get('receipt').textContent='';get('error').textContent='';
      void refresh();
    }
    function showList(branches:Branch[]) {
      const signature=JSON.stringify(branches);
      if(signature===previous)return;
      previous=signature;
      const focused=list.contains(document.activeElement);
      const position=list.scrollTop;
      list.innerHTML=branches.map((b,i)=>`<button type="button" data-child="${i}" title="${esc(b.sid)}"
        aria-pressed="${!!selected&&keyOf(b)===keyOf(selected)}"><strong>${b.parent!==b.root?'↳ ':''}${esc(b.name)}</strong>
        <span>${esc(label(b.state))}</span><small>${esc(b.task||b.sid)}</small></button>`).join('');
      const controls=list.querySelectorAll('button');
      controls.forEach((button,i)=>{
        button.onclick=()=>{previous='';choose(branches[i]);};
        button.onkeydown=event=>{
          if(!['ArrowUp','ArrowDown'].includes(event.key))return;
          event.preventDefault();
          const next=controls[i+(event.key==='ArrowUp'?-1:1)];
          if(next){next.focus();next.click();}
        };
      });
      list.scrollTop=position;
      if(focused)list.querySelector<HTMLButtonElement>('[aria-pressed=true]')?.focus();
    }
    async function refresh(older=false) {
      if(!alive())return;
      const id=++generation;
      window.clearTimeout(timer);
      const args={...selected,...(older&&cursor?{before:cursor}:{})};
      try {
        const response=await request(owner,dispatch,'read',args);
        if(!alive()||id!==generation)return;
        if(response?.error)throw Error(response.error);
        const page:Page=response;
        if(page.dispatch!==dispatch||!page.children?.length)throw Error(text('暂无子代理记录','No subagent history'));
        const current=page.children.find(b=>selected&&keyOf(b)===keyOf(selected));
        if(!current){
          if(!selected){choose(page.children[0]);return;}
          selected=undefined;targets.delete(scope);remember(scope,'null');previous='';
          showList(page.children);
          throw Error(text('原目标已失效，请重新选择','Target expired. Select a subagent.'));
        }
        if(page.selected!==current.sid)throw Error(label('unknown'));
        target=current;
        const draft=draftFor(current);
        showList(page.children);
        const title=get('target');
        title.textContent=`${current.name} · ${current.sid} · ${text('最近活动','Last active')} ${new Date(current.activity).toLocaleString(language)}`;
        const added=older?[...page.messages,...entries]:[...entries,...page.messages];
        if(!entries.length||older)cursor=page.before;
        const merged=[...new Map(added.map(m=>[m.mid,m])).values()];
        if(older||!entries.length||merged.length!==entries.length) {
          const top=history.scrollTop, height=history.scrollHeight;
          const atEnd=height-history.clientHeight-top<18;
          const first=!entries.length;
          entries=merged;
          history.innerHTML=(cursor?`<button type="button" data-older>${text('查看更早消息','Earlier messages')}</button>`:'')+
            entries.map(m=>`<div><small>${esc(label(m.role))} · ${new Date(m.stamp).toLocaleTimeString(language)}</small><p>${esc(m.body)}</p></div>`).join('');
          const earlier=history.querySelector('button');
          if(earlier)earlier.onclick=()=>{earlier.disabled=true;void refresh(true);};
          history.scrollTop=older?top+history.scrollHeight-height:first?draft.top??history.scrollHeight:atEnd?history.scrollHeight:top;
          history.onscroll=()=>{if(alive()&&history.clientHeight)draft.top=history.scrollTop;};
        }
        editor(current);
        const receipt=get('receipt');
        receipt.textContent=(page.receipts||[]).slice(0,3).map(r=>
          [label(r.mode),label(r.state),r.reason&&label(r.reason)].filter(Boolean).join(' · ')).join('\n');
        get('error').textContent=draft.error||'';
      } catch(e) {
        if(!alive()||id!==generation)return;
        get('error').textContent=String(e);
        const earlier=history.querySelector('button');
        if(earlier)earlier.disabled=false;
        target=undefined;
        compose.replaceChildren();delete compose.dataset.key;
      } finally {
        if(alive()&&id===generation)timer=window.setTimeout(()=>void refresh(),1600);
      }
    }
    function show(open:boolean) {
      pane.hidden=!open;
      children.setAttribute('aria-pressed',String(open));main.setAttribute('aria-pressed',String(!open));
      if(open){expanded.add(scope);void refresh();}
      else{expanded.delete(scope);generation++;window.clearTimeout(timer);}
    }
    main.onclick=()=>show(false);
    children.onclick=()=>show(true);
    if(expanded.has(scope))show(true);
  });
}
