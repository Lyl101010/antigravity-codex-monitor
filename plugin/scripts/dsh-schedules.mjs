// DSH 0.3 schedule adapter. A native ID remains stable across a domain transfer.
// Only the owning runtime mutates its own native domain, always using its FIFO.
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { readFileSync, statSync, realpathSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { createConnection } from 'node:net';
import { createInterface } from 'node:readline';
import { setTimeout as delay } from 'node:timers/promises';
import { home, activate, validate, binding } from './dsh-session.mjs';

const hash = data => createHash('sha256').update(JSON.stringify(data)).digest('hex');
const targets = ['this_session','new_once','new'];
const inputCodes = new Set(['invalid_rule','invalid_prompt','invalid_time_zone','not_future',
  'frequency_too_high','invalid_selector','subagent_session','invalid_arguments','invalid_parameters']);
const fingerprint = t => hash([t.title,t.prompt,t.rrule]);
const belongs = (t,sid) => t.involvedSessionIds?.includes(sid) ?? (t.target?.sessionId===sid);
const targetFor = (kind,s) => kind==='this_session' ? {kind:'session',sessionId:s.sid} :
  {kind,create:{cwd:JSON.parse(s.cwd).dir,agentPreset:s.preset}};
const clean = value => String(value ?? '').split(/[\r\n]/,1)[0].slice(0,320)
  .replace(/(?:[A-Za-z]:[\\/]|\/(?:home|Users)\/|file:|https?:)\S+/gi,'[path]')
  .replace(/(?:sk-|bearer\s+|token[\s:=]+|password[\s:=]+|api[_-]?key[\s:=]+)\S+/gi,'[redacted]');
function reason(e) {
  const raw=e?.value?.code ? e.value : e?.error || e?.value || e;
  const code=/^[a-z_]{2,40}$/.test(raw?.code) ? raw.code : 'outcome_unknown';
  const detail=clean(raw?.message || e?.content?.[0]?.text);
  return {code,message:detail || 'No verifiable native result.'};
}
function model(t) {
  const {createdAt,involvedSessionIds,executionActive,deliveryFloorEndsAt,lastDelivery,...fields}=t;
  return {...fields,scheduledAtLocal:t.scheduledAtLocal||t.scheduledAt,
    ...(lastDelivery?{lastDelivery:{scheduledAt:lastDelivery.scheduledAt,deliveredAt:lastDelivery.deliveredAt,
      targetSessionId:lastDelivery.targetSessionId}}:{})};
}
function safeRead(path) {
  if(realpathSync(path)!==resolve(path))throw Error('Invalid scheduler path');
  return JSON.parse(readFileSync(path,'utf8'));
}
const folder = host => host==='desktop'?resolve(home,'../storages'):join(home,'sdk-schedules');
function storage(host) {
  const path=folder(host);
  if(!existsSync(path))return '';
  if(realpathSync(path)!==path)throw Error('Scheduler storage redirected');
  const s=statSync(path,{bigint:true});
  return hash([path,String(s.dev),String(s.ino)]);
}
function offline(host) {
  const file=join(folder(host),'schedule.json');
  const data=safeRead(file);
  if(data.unit?.name!=='schedule'||![1,2].includes(data.unit?.version) || !data.tables?.tasks)throw Error('Unverified native task domain');
  return data.tables.tasks;
}
function alive(pid) {
  if(!Number.isSafeInteger(pid)||pid<1)return false;
  try{process.kill(pid,0);return true}catch(e){return e.code!=='ESRCH'}
}

// The peer proves possession of its private descriptor key before receiving
// the request. Never fall back to a second write on disconnect.
async function forward(host,request) {
  const file=join(home,host==='desktop'?'bridge.json':'sdk-bridge.json');
  const info=safeRead(file);
  if(info.role!==host || info.automation!==2 || info.instance!==request.destination ||
     !/^[a-f0-9]{64}$/.test(info.key) || !Number.isInteger(info.port) ||
     (process.platform!=='win32' && (statSync(file).mode&0o077)))throw Error('Reconnect the owning scheduler.');
  const sign = data=>createHmac('sha256',Buffer.from(info.key,'hex')).update(data).digest('hex');
  const nonce=randomBytes(16).toString('hex');
  const socket=createConnection({port:info.port,host:'127.0.0.1'});
  socket.setTimeout(12000,()=>socket.destroy(Error('Scheduler timeout')));
  const lines=createInterface({input:socket,crlfDelay:Infinity});
  try{
    socket.write(nonce+'\n');
    let verified=false;
    for await(const line of lines){
      if(!verified){
        if(line.length!==64||!timingSafeEqual(Buffer.from(line),Buffer.from(sign('host:'+nonce))))
          throw Error('Scheduler identity mismatch');
        const body=JSON.stringify({...request,action:'schedulePeer'});
        socket.write(sign(nonce+body)+body+'\n');
        verified=true;
        continue;
      }
      const result=JSON.parse(line);
      if(result.type==='result')return result.data;
      if(result.type==='error')throw Error(clean(result.message));
    }
    throw Error('Schedule outcome unknown. Check schedule_list before retrying.');
  }finally{lines.close();socket.destroy()}
}

export function schedules({ctx,role,instance,one,many,write,atomic,session,issue,paused,open,owned,answer,decline}) {
  const schedule=ctx.get('schedule');
  const creating=new Set(), moving=new Set();
  const host=h=>one('SELECT * FROM scheduler_hosts WHERE host=?',h);
  const target=id=>one('SELECT * FROM plan_targets WHERE id=?',id);
  const changing=sid=>one("SELECT 1 FROM handoffs WHERE sid=? AND phase='copying'",sid);
  const mine=s=>s && !paused() && host(role)?.instance===instance && !changing(s.sid);
  const primary=s=>mine(s) && s.host===role && session(s.sid)?.generation===instance;
  const canEdit=(s,t)=>mine(s) && t.host===role && (target(t.id)?.kind!=='this_session' || primary(s));
  const current=(sid,id)=>one("SELECT * FROM plans WHERE sid=? AND id=? AND status!='deleted'",sid,id);
  const checkKind=(sid,t,kind,reserved)=>{
    if(!t?.id || !t.updatedAt || !belongs(t,sid))return false;
    if(kind==='this_session')return t.target?.kind==='session' && t.target.sessionId===sid;
    return t.target?.kind===kind || (kind==='new_once' && !!reserved &&
      t.target?.kind==='session' && t.target.sessionId===reserved);
  };
  function save(sid,t,kind,transfer=false) {
    const known=target(t.id);
    kind??=known?.kind||'this_session';
    if(!checkKind(sid,t,kind,known?.reserved))throw Error('DSH target changed');
    const p=one('SELECT * FROM plans WHERE id=?',t.id);
    if(p && (p.sid!==sid || (!transfer && p.host!==role)))throw Error('Schedule ownership changed');
    write("INSERT INTO plans VALUES(?,?,?,?,?,?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET "+
      "host=excluded.host,title=excluded.title,prompt=excluded.prompt,rule=excluded.rule,status=excluded.status,"+
      "due=excluded.due,modified=excluded.modified,last=excluded.last,issue=NULL",
      t.id,sid,role,t.title,t.prompt,t.rrule||'',t.status,t.scheduledAt||'',t.updatedAt,JSON.stringify(t.lastDelivery||null));
    write("INSERT INTO plan_targets VALUES(?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,"+
      "reserved=excluded.reserved,revision=revision+1",t.id,kind,t.target.sessionId||'',role);
    write("UPDATE replicas SET state='retired' WHERE plan=? AND generation<>? AND state='current'",t.id,instance);
    write("INSERT OR REPLACE INTO replicas VALUES(?,?,?,?,'current',?)",t.id,role,t.id,instance,t.updatedAt);
  }
  function unresolved(row) {
    return one('SELECT * FROM creations WHERE key=? AND sid=? AND host=? AND task IS NULL',row.key,row.sid,role);
  }
  function finish(row,t,kind,code='',detail='') {
    atomic(()=>{
      if(!primary(session(row.sid)) || !unresolved(row))throw Error('Schedule creation changed');
      if(t)save(row.sid,t,kind);
      write('UPDATE creations SET task=? WHERE key=? AND sid=? AND host=? AND task IS NULL',t?.id||'',row.key,row.sid,role);
      write('UPDATE creation_evidence SET phase=?,native=?,checked=?,code=?,detail=? WHERE key=?',
        t?'linked':'closed',t?.id||'',Date.now(),code,detail,row.key);
      issue(row.sid,null);
    });
  }
  async function candidates(row,evidence) {
    if(!Array.isArray(JSON.parse(row.before_ids)))throw Error('Missing creation snapshot');
    const before=new Set(JSON.parse(row.before_ids));
    const all=await schedule.catalog();
    const seen=new Set(all.map(t=>t.id));
    if([...before].some(id=>!seen.has(id)))throw Error('Schedule history incomplete');
    if(evidence?.storage && evidence.storage!==storage(role))throw Error('Original schedule storage unavailable');
    return all.filter(t=>belongs(t,row.sid) && !before.has(t.id) && !one('SELECT 1 FROM plans WHERE id=?',t.id));
  }
  async function recover(row,manual) {
    const sid=row.sid;
    if(creating.has(sid)||row.host!==role||!primary(session(sid)))return;
    const ev=one('SELECT * FROM creation_evidence WHERE key=?',row.key);
    if(ev?.instance===instance && ev.phase==='writing')return;
    const kind=ev?.target||'this_session';
    const matches=await candidates(row,ev);
    const t=matches[0];
    if(matches.length>1 || (t && (!checkKind(sid,t,kind) || fingerprint(t)!==row.fingerprint ||
        (ev?.native && ev.native!==t.id) || (t.createdAt && Date.parse(t.createdAt)<row.created-1000))))
      throw Error('Ambiguous schedule creation. Check the original host.');
    if(!t && ev?.native)throw Error('Native schedule not available');
    const result={task:t?.id||'',modified:t?.updatedAt||'',status:t?.status||'',title:t?.title||''};
    if(manual){
      if(!manual.confirm)return result;
      if(manual.task!==result.task||manual.modified!==result.modified)throw Error('Schedule changed during review');
    }else{
      // An exception from an operation that may still be completing never
      // clears a live writer. A previous process must actually have exited.
      if(ev && !ev.native && ev.instance===instance && !inputCodes.has(ev.code))return;
      if(!t){
        if(!storage(role) || !row.fingerprint || (await candidates(row,ev)).length)return;
        if(!ev && !existsSync(join(folder(role),'schedule.json')) &&
           statSync(folder(role)).birthtimeMs>row.created)return;
      }else if(!ev?.native && (!t.createdAt || !t.involvedSessionIds?.includes(sid) ||
        Math.abs(Date.parse(t.createdAt)-row.created)>30000))return;
    }
    if(t){
      const check=await schedule.view({id:t.id});
      if(check.updatedAt!==t.updatedAt||fingerprint(check)!==row.fingerprint)throw Error('Schedule changed during recovery');
    }
    if(creating.has(sid))return;
    finish(row,t,kind,ev?.code,ev?.detail);
    return result;
  }
  async function reconcile(sid) {
    for(const row of many('SELECT * FROM creations WHERE host=? AND sid=? AND task IS NULL',role,sid)){
      try{await recover(row)}catch{issue(sid,'schedule creation needs review')}
    }
  }
  async function review(req) {
    const s=session(req.sid);
    const row=s && s.owner===req.owner && unresolved(req);
    if(!row)throw Error('Refresh schedule review');
    const result=await recover(row,req);
    if(!result)throw Error('Schedule review unavailable');
    return result;
  }
  async function create(s,args,key,invoke) {
    const sid=s.sid;
    const prior=one('SELECT c.*,e.code,e.detail FROM creations c LEFT JOIN creation_evidence e USING(key) WHERE key=? AND sid=?',key,sid);
    if(prior){
      if(prior.task===null)return decline('Creation pending. Check schedule_list and review this attempt.');
      if(!prior.task)return decline((prior.code||'closed')+': '+(prior.detail||'No task created.')+' Correct the input in a new call.');
      return answer({id:prior.task,code:'already_created',message:'Already created. Use schedule_view.'});
    }
    if(!primary(s)||creating.has(sid))return decline('Another schedule creation or transfer is in progress.');
    creating.add(sid);
    const row={key,sid,host:role,fingerprint:fingerprint(args)};
    try{
      row.before_ids=JSON.stringify((await schedule.catalog()).filter(t=>belongs(t,sid)).map(t=>t.id));
      const ok=atomic(()=>{
        if(!primary(s)||one('SELECT 1 FROM creations WHERE sid=? AND task IS NULL',sid))return false;
        write('INSERT INTO creations VALUES(?,?,?,?,NULL,?,?)',key,sid,role,row.before_ids,Date.now(),row.fingerprint);
        write("INSERT INTO creation_evidence VALUES(?,?,?,?,'writing',NULL,NULL,?,NULL)",key,instance,storage(role),args.target,Date.now());
        return true;
      });
      if(!ok)return decline('Review the pending creation before creating another schedule.');
      let result,problem;
      try{
        result=await invoke();
        if(result?.isError || !result?.value?.id)throw result;
        const t=result.value;
        if(JSON.parse(row.before_ids).includes(t.id) || one('SELECT 1 FROM plans WHERE id=?',t.id))
          throw Error('Returned a previous schedule ID');
        write("UPDATE creation_evidence SET native=?,phase='reading' WHERE key=? AND instance=?",t.id,key,instance);
        const read=await schedule.view({id:t.id});
        if(read.id!==t.id || (t.updatedAt && t.updatedAt!==read.updatedAt) || !checkKind(sid,read,args.target))
          throw Error('Schedule read-back changed');
        finish(row,read,args.target);
        return result;
      }catch(error){problem=reason(error)}
      const {code,message}=problem;
      write("UPDATE creation_evidence SET phase='unknown',code=?,detail=?,checked=? WHERE key=? AND instance=?",
        code,message,Date.now(),key,instance);
      if(inputCodes.has(code)){
        try{
          if(!(await candidates(row)).length){
            finish(row,null,args.target,code,message);
            return answer({code,message:message+' Correct the invalid fields and retry with a new call.'});
          }
        }catch{} // A second failure must not replace the native reason.
      }
      issue(sid,'schedule creation needs review');
      return decline(code+': '+message+' Creation unconfirmed. Check schedule_list and review the original host before retrying.');
    }finally{creating.delete(sid)}
  }

  function active(sid,t){
    const known=target(t.id);
    if(t.target.kind==='session' && t.target.sessionId===sid)return 'this_session';
    if(t.target.kind==='session' && known?.reserved===t.target.sessionId && known.kind==='new_once')return 'new_once';
    if(['new_once','new'].includes(t.target.kind))return t.target.kind;
  }
  function observe(sid,t){
    const kind=active(sid,t);
    if(!kind || !checkKind(sid,t,kind)){
      write("UPDATE plans SET status='unverified',issue='target changed' WHERE id=? AND host=?",t.id,role);
      return;
    }
    save(sid,t,kind);
  }
  async function listed(sid,args,bound){
    const rows=bound?many("SELECT p.*,t.kind AS target,t.reserved FROM plans p LEFT JOIN plan_targets t ON p.id=t.id "+
      "WHERE p.sid=? AND p.status NOT IN ('deleted','unverified') ORDER BY p.status='active' DESC,p.due",sid)
      .map(p=>({id:p.id,title:p.title,kind:'rrule',rrule:p.rule,prompt:p.prompt,status:p.status,updatedAt:p.modified,
        scheduledAt:p.due,scheduledAtLocal:p.due,target:p.target==='new'?{kind:'new'}:
          {kind:p.target==='new_once'?'new_once':'session',sessionId:p.reserved||sid}})):
      (await schedule.catalog()).filter(t=>t.target?.sessionId===sid && !one('SELECT 1 FROM plans WHERE id=?',t.id)).map(model);
    const matches=rows.filter(t=>args.active===undefined||(t.status==='active')===args.active);
    const offset=args.offset??0,limit=args.limit??10;
    if(!Number.isInteger(offset)||offset<0||!Number.isInteger(limit)||limit<1||limit>100)
      return answer({code:'invalid_rule',message:'Use a nonnegative offset and a limit between 1 and 100.'});
    const items=matches.slice(offset,offset+limit);
    return answer({items,total:matches.length,shown:items.length,offset,limit});
  }
  async function editTask(s,p,args,key,invoke){
    const task=await schedule.view({id:p.id});
    if(!canEdit(s,p)||!active(s.sid,task)||!belongs(task,s.sid)||task.updatedAt!==args.expectedUpdatedAt)
      return answer({id:p.id,code:'schedule_conflict',message:'Refresh with schedule_view before editing.'});
    if(args.target!==undefined && (!targets.includes(args.target)||!primary(s)||task.executionActive))
      return decline('Select a valid target on the current scheduler after execution completes.');
    const patch={};
    for(const field of ['title','prompt','active'])if(args[field]!==undefined)patch[field]=args[field];
    if(args.rrule!==undefined)patch.timing={kind:'rrule',rrule:args.rrule};
    if(args.target!==undefined)patch.target=targetFor(args.target,s);
    if(!['delete','update'].includes(args.action)||(args.action==='delete')===!!Object.keys(patch).length)
      return decline('invalid_selector: update requires changes. Delete accepts no changes.');
    if(!write("INSERT OR IGNORE INTO plan_edits VALUES(?,?,?,?,'editing',?)",key,s.sid,p.id,task.updatedAt,Date.now()).changes)
      return decline('This edit was already submitted. Refresh schedule_view.');
    let result,confirmed=false;
    try{
      if(invoke)result=await invoke();
      else{
        const edited=await schedule.edit({action:args.action,id:p.id,expectedUpdatedAt:task.updatedAt,
          ...(args.action==='delete'?{}:{patch})},s.sid);
        result=answer(edited.kind?model(edited):edited);
      }
      confirmed=!result?.isError && !result?.value?.code;
      return result;
    }finally{
      const read=await schedule.view({id:p.id});
      if(canEdit(s,p)){
        atomic(()=>{
          if(read?.updatedAt)observe(s.sid,read);
          else if(read?.code==='schedule_not_found' || (confirmed && args.action==='delete'))
            write("UPDATE plans SET status='deleted' WHERE id=? AND host=?",p.id,role);
          write("UPDATE plan_edits SET state=?,updated=? WHERE key=?",confirmed?'confirmed':
            read?.updatedAt===task.updatedAt?'unchanged':'review',Date.now(),key);
        });
      }
    }
  }
  async function edit(req){
    const s=session(req.sid), p=current(req.sid,req.task);
    if(!s||!p||(req.owner && req.owner!==s.owner)||!canEdit(s,p))throw Error('Unknown schedule');
    const args={id:p.id,expectedUpdatedAt:req.modified,action:req.operation==='delete'?'delete':'update'};
    if(req.operation==='update'){
      if(req.prompt)args.prompt=req.prompt;
      if(req.rule)args.rrule=req.rule;
      if(req.target)args.target=req.target;
    }else if(['pause','resume'].includes(req.operation))args.active=req.operation==='resume';
    else if(req.operation!=='delete')throw Error('Invalid edit');
    const result=await editTask(s,p,args,hash([req.sid,args]));
    if(result.isError||result.value?.code)throw Error(result.value?.code||result.error.message);
  }
  async function execute(req,invoke) {
    const {sid,owner,name,args,key}=req;
    const s=session(sid);
    if(!s || s.owner!==owner || !mine(s))return decline('Scheduler unavailable or changing. Check schedule_list.');
    if(name==='schedule_list'||name==='schedule_create')await reconcile(sid);
    if(name==='schedule_list')return listed(sid,args,true);
    const p=args.id && current(sid,args.id);
    if(name!=='schedule_create'&&!p)return decline('Schedule not found in this session');
    const dest=p?.host||s.host;
    if(dest!==role){
      if(!invoke)return decline('Scheduler changed. Check schedule_list before retrying.');
      return forward(dest,{sid,owner,name,args,key,source:instance,destination:host(dest)?.instance});
    }
    if(name==='schedule_create'){
      const unknown=Object.keys(args).find(k=>!['title','prompt','target','rrule'].includes(k));
      if(unknown)return answer({code:'invalid_rule',message:'Unknown parameter '+(/^[a-zA-Z_]{1,40}$/.test(unknown)?unknown:'[field]')+
        '. Only title, prompt, target and rrule are supported.'});
      if(!targets.includes(args.target)||!key)return decline('Specify target this_session, new_once or new.');
      return create(s,args,key,invoke||async function(){
        const task=await schedule.create({title:args.title,prompt:args.prompt,timing:{kind:'rrule',rrule:args.rrule},
          target:targetFor(args.target,s)},sid);
        return answer(model(task));
      });
    }
    if(name==='schedule_view'){
      const result=await schedule.view({id:p.id});
      if(!active(sid,result)||!belongs(result,sid))return decline('Schedule changed. Check schedule_list.');
      return answer(model(result));
    }
    if(name==='schedule_edit')return editTask(s,p,args,key,invoke);
    return decline('Unknown schedule action');
  }
  async function peer(req){
    if(!open() || req.destination!==instance || host(role==='sdk'?'desktop':'sdk')?.instance!==req.source)
      throw Error('Scheduler instance changed');
    return execute(req);
  }

  // Reuse the exact DSH record. The recurrence cursor, delivery floor, history,
  // pending message IDs, DST rules and pause state survive even a late takeover.
  async function takeover(s,agent){
    if(s.host===role||moving.has(s.sid)||paused()||host(role)?.instance!==instance)return;
    const sid=s.sid,old=host(s.host);
    if(old && alive(old.pid))return;
    if(one('SELECT 1 FROM creations WHERE sid=? AND task IS NULL',sid))return;
    const items=many("SELECT p.* FROM plans p LEFT JOIN plan_targets t ON t.id=p.id "+
      "WHERE p.sid=? AND p.host=? AND coalesce(t.kind,'this_session')='this_session' "+
      "AND p.status NOT IN ('deleted','ended')",sid,s.host);
    const plans=items.map(p=>p.id);
    moving.add(sid);
    try{
      if(!agent)agent=await activate(ctx,{session:sid});
      if(agent.session.id!==sid || agent.session.header.origin==='subagent' || agent.status!=='idle')return;
      if(existsSync(join(home,'moving',sid+'.json')))return;
      const file=items.length?offline(s.host):{};
      if(items.length && old?.storage && old.storage!==storage(s.host))throw Error('Original schedule storage changed');
      const tasks=items.map(p=>{
        const raw=file[p.id];
        if(!raw)return {id:p.id,deleted:true};
        if(raw.record.id!==p.id || raw.target?.sessionId!==sid || raw.target.kind!=='session' ||
           !raw.involvedSessionIds?.includes(sid) || !raw.updatedAt || raw.updatedAt<p.modified)
          throw Error('Schedule changed outside Monitor');
        return {id:p.id,raw};
      });
      const same=()=>session(sid)?.host===s.host && session(sid)?.generation===s.generation &&
        host(role)?.instance===instance && !alive(host(s.host)?.pid) && !paused();
      if(!atomic(()=>{
        if(!same()||one("SELECT 1 FROM handoffs WHERE sid=? AND phase='copying' AND destination<>?",sid,role))return false;
        write("INSERT OR REPLACE INTO handoffs VALUES(?,?,?,?,?,'copying',?,NULL,?)",
          sid,s.host,role,s.generation,instance,Date.now(),JSON.stringify(plans));
        return true;
      }))return;
      await schedule.serialize(async()=>{
        const table=(await schedule.getDomain()).table('tasks');
        for(const {id,raw,deleted} of tasks){
          if(!same())throw Error('Scheduler ownership changed');
          const existing=table.get(id);
          if(existing && hash(existing)!==hash(raw)){
            const retired=one("SELECT * FROM replicas WHERE host=? AND plan=? AND state='retired' ORDER BY rowid DESC LIMIT 1",role,id);
            if(!retired||retired.modified!==existing.updatedAt)throw Error('Conflicting native schedule');
          }
          if(deleted){if(existing)await table.delete(id)}
          else if(!existing||hash(existing)!==hash(raw))await table.put(id,raw);
        }
        atomic(()=>{
          if(!same())throw Error('Scheduler ownership changed');
          for(const {id,raw,deleted} of tasks){
            if(deleted)write("UPDATE plans SET status='deleted' WHERE id=? AND sid=?",id,sid);
            else save(sid,schedule.entry(raw),'this_session',true);
          }
          write('UPDATE sessions SET host=?,generation=?,updated=?,issue=NULL WHERE sid=?',role,instance,Date.now(),sid);
          write("UPDATE handoffs SET phase='complete',finished=? WHERE sid=? AND instance=?",Date.now(),sid,instance);
        });
        schedule.emitChanged();
        schedule.runtime.requestDrive();
      });
    }catch(e){issue(sid,'transfer pending: '+clean(e.message))}
    finally{moving.delete(sid)}
  }
  function register(){
    const prev=host(role);
    if(prev && prev.instance!==instance && prev.pid!==process.pid && alive(prev.pid))return false;
    write('INSERT OR REPLACE INTO scheduler_hosts VALUES(?,?,?,?,?)',role,instance,process.pid,Date.now(),storage(role));
    write("UPDATE sessions SET generation=? WHERE host=? AND generation IS NOT ? "+
      "AND NOT EXISTS(SELECT 1 FROM handoffs h WHERE h.sid=sessions.sid AND phase='copying')",instance,role,instance);
    return true;
  }
  async function sync(){
    if(!open() || !schedule?.catalog || paused())return;
    if(!atomic(register))return;
    const tasks=new Map((await schedule.catalog()).map(t=>[t.id,t]));
    if(host(role)?.instance!==instance)return;
    for(const p of many("SELECT * FROM plans WHERE host=? AND status!='deleted'",role)){
      if(changing(p.sid))continue;
      const t=tasks.get(p.id);
      if(!t){
        if(existsSync(join(folder(role),'schedule.json')) && !offline(role)[p.id])
          write("UPDATE plans SET status='deleted' WHERE id=? AND host=? AND modified=?",p.id,role,p.modified);
      }else if(t.target.kind && (!target(p.id)||t.updatedAt!==p.modified||t.status!==p.status||
          !one("SELECT 1 FROM replicas WHERE plan=? AND generation=?",p.id,instance)))
        atomic(()=>observe(p.sid,t));
    }
    for(const row of many('SELECT DISTINCT sid FROM creations WHERE host=? AND task IS NULL LIMIT 32',role))
      await reconcile(row.sid);
    for(const p of many("SELECT r.* FROM replicas r JOIN plans p ON p.id=r.plan WHERE r.host=? "+
        "AND r.state='retired' AND p.host<>? ORDER BY r.rowid DESC",role,role)){
      const t=tasks.get(p.native);
      if(!t || t.updatedAt!==p.modified || t.executionActive)continue;
      await schedule.serialize(async()=>{
        if(!one("SELECT 1 FROM plans WHERE id=? AND host<>?",p.plan,role))return;
        const table=(await schedule.getDomain()).table('tasks');
        if(table.get(p.native)?.updatedAt===p.modified){
          await table.delete(p.native);
          write("UPDATE replicas SET state='removed' WHERE plan=? AND host=? AND state='retired'",p.plan,role);
          schedule.emitChanged();
        }
      });
    }
    for(const s of many("SELECT * FROM sessions WHERE host<>? AND EXISTS(SELECT 1 FROM plans p "+
      "LEFT JOIN plan_targets t ON p.id=t.id WHERE p.sid=sessions.sid AND p.host=sessions.host "+
      "AND p.status IN ('active','paused') AND coalesce(t.kind,'this_session')='this_session')",role)){
      if(!alive(host(s.host)?.pid))await takeover(s);
    }
  }
  function dispose(){
    if(open())write('UPDATE scheduler_hosts SET pid=NULL,heartbeat=0 WHERE host=? AND instance=?',role,instance);
  }
  return {sync,primary,review,listed,edit,execute,peer,takeover,dispose,register};
}
