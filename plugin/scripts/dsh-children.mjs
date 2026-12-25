// An attempt owns only catalog events created after the dispatch starts.
// Never turn an arbitrary Session ID or a previously resumed sibling into a target.
import { randomUUID } from 'node:crypto';
import { renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const valid = /^[\w][\w.:-]{0,127}$/;
const scrub = s => /sk-[\w-]{8,}|(?:password|api[_-]?key|token|密码|密钥|authorization)\s*[:=：]\s*\S+|bearer\s+\S+|-----BEGIN [A-Z ]*PRIVATE KEY-----/i.test(s) ? '[redacted]' : s;
const parts = m => (Array.isArray(m?.content) ? m.content : [])
  .filter(b => b.type === 'text' && typeof b.text === 'string').map(b => b.text);

export function childMessages(events, parent) {
  const rows = new Map();
  let first = true;
  for (const {type,data,time,surfaceOp} of events) {
    if (surfaceOp?.op === 'replace') continue;
    const m = type === 'assistant/message' ? data?.message : type === 'user/message' ? data : null;
    if (!m?.id || rows.has(m.id)) continue;
    const source = m.source || {};
    const text = parts(m);
    let role;
    if (type === 'assistant/message') role = 'assistant';
    else {
      const fromParent = source.kind === 'agent-message' && source.senderSessionId === parent;
      if (!fromParent && source.kind !== 'user') continue;
      role = first ? 'task' : fromParent ? 'agent' : 'user';
      first = false;
      if (fromParent && /^Agent .+ sent a message: $/.test(text[0])) text.shift();
      if (text.at(-1)?.startsWith('Your final answer is delivered automatically if your parent is still online.')) text.pop();
    }
    const body = text.join('\n').trim();
    if (body) rows.set(m.id,{mid:m.id,role,body:scrub(body),stamp:time});
  }
  return [...rows.values()];
}

export function watchChildren(ctx,dir,attempt,root) {
  const start = root.session?.seq, nodes = new Map(), abort = new AbortController();
  const subs = ctx.get('subagents');
  let stopped = false;
  function active(node) {
    const agent = ctx.get('agents')?.get(node.sid);
    return !stopped && node.mode === 'continuable' && agent && agent.session === node.session &&
      node.state === 'running' && subs?.rootOf?.(agent) === root && typeof subs.prompt === 'function';
  }
  function publish(node) {
    const {session, path, ...data} = node;
    try {
      if (session) data.messages = childMessages(session.snapshotEvents(session.inheritedEventCount || 0),node.parent);
      const tmp = path+'.tmp';
      writeFileSync(tmp, JSON.stringify({attempt, root:root.id, ...data}), {mode:0o600});
      renameSync(tmp,path);
    } catch { /* The parent must remain available if one projection cannot be written. */ }
  }
  function bind(node, session) {
    const h = session?.header;
    if (!h || h.id !== node.sid || h.origin !== 'subagent' || h.parentSession !== node.parent ||
        h.cwd !== root.session.header.cwd || h.createdAt !== node.created ||
        node.mode === 'external' || (node.session && node.session !== session)) return false;
    node.session = session;
    return true;
  }
  function event(session, e) {
    if (stopped) return;
    try {
      if (session === root.session) {
        if (e.seq < start || e.type !== 'subagent/catalog') return;
      } else {
        const node = nodes.get(session.id);
        if (!node || !bind(node,session) || e.seq < session.inheritedEventCount) return;
        if (e.type === 'turn/start') {
          node.state = 'running';
          node.turn = String(e.seq);
          node.token = active(node) ? randomUUID() : '';
        } else if (e.type === 'turn/end') {
          const reason = e.data?.reason?.kind;
          node.state = reason === 'completed' ? 'completed' : reason === 'aborted' ? 'interrupted' : 'failed';
          node.token = '';
        } else if (!['assistant/message','user/message','subagent/catalog'].includes(e.type)) return;
        node.activity = e.time;
        publish(node);
      }
      if (e.type !== 'subagent/catalog') return;
      const {childId:sid,childCreatedAt:created,name,label,mode} = e.data;
      if (!valid.test(sid) || !Number.isSafeInteger(created) || sid === root.id || nodes.has(sid)) return;
      const node = {sid,parent:session.id,created,name:scrub(name || label || sid),mode:mode || 'unknown',
        state:mode === 'external' ? 'external' : 'unavailable',activity:e.time,token:'',turn:'',
        path:join(dir,'branch-'+randomUUID()+'.json')};
      nodes.set(sid,node);
      const child = ctx.get('agents')?.get(sid)?.session;
      if (bind(node,child)) {
        node.state = 'idle';
        for (const item of child.snapshotEvents(child.inheritedEventCount || 0)) event(child,item);
      }
      publish(node);
    } catch { /* Invalid branches neither join the root nor block valid siblings. */ }
  }
  const off = ctx.on?.('session/event', event);
  async function deliver(rec) {
    const node = nodes.get(rec.sid);
    if (!node || !rec.token || node.token !== rec.token || node.turn !== rec.turn || !active(node) ||
        !['steer','followup'].includes(rec.mode)) return {state:'failed', reason:'expired'};
    try {
      // Trusted local host call after the separate user confirmation bound to
      // this child + attempt + live turn. A parent steer never enters here.
      const result = await subs.prompt({childSessionId:rec.sid, requestId:rec.id,
        delivery:rec.mode === 'followup' ? 'queue' : 'steer',
        content:[{type:'text',text:rec.message}]}, abort.signal);
      return result?.messageId ? {state:'accepted',native:result.messageId} : {state:'unknown'};
    } catch (err) {
      const code = String(err?.code || '');
      if (/^(subagent\/(unauthorized|not-resumable|delivery-unavailable)|gateway\/bad-request)$/.test(code))
        return {state:'failed',reason:code};
      return {state:'unknown'};
    }
  }
  return {deliver,close() {
    stopped = true;
    abort.abort();
    off?.();
    for (const node of nodes.values()) {
      node.token = '';
      if (node.state === 'running') node.state = 'interrupted';
      publish(node);
    }
  }};
}
