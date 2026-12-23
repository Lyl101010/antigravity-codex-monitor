/** Native approvals for one attempt. Delegation is only available for the
 * action object created inside this scoped tool, never from a tool name,
 * transcript, shell command or model-supplied reason. */
import { randomUUID, createHash } from 'node:crypto';
import { readFile, unlink } from 'node:fs/promises';
import { join, isAbsolute, relative, sep } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { bridgeQuestion, publish } from './dsh-questions.mjs';

const reportName = 'create_text_report';
const hint = 'Read-only dispatch. After user authorization, re-dispatch with mode="write" to promote.';
const enabled = new WeakMap();

export function withdrawApprovals(agent) {
  enabled.get(agent)?.abort();
}

export function approvalPolicy(ctx, agent) {
  const service = ctx.get('approval');
  return service?.overrideOf?.(agent.session) ?? service?.config?.policy ?? 'unknown';
}

export function listenApprovals(ctx, agent, options) {
  if (enabled.has(agent)) throw Error('DSH approval listener already installed');
  const { dir, attempt, signal, current } = options;
  const session = agent.session;
  const controller = new AbortController();
  const withdrawal = new AbortController();
  const stops = [];
  const live = () => !!dir && !!attempt && !signal?.aborted && !controller.signal.aborted && current();
  const sandbox = () => ctx.get('sandboxPolicy')?.overrideOf(session) ?? ctx.get('sandboxPolicy')?.defaultMode;
  const readonly = () => options.readonly || sandbox() === 'read-only';
  const abortSignal = (other) => AbortSignal.any(
    [controller.signal, withdrawal.signal, signal, other, AbortSignal.timeout(300000)].filter(Boolean));
  const reports = new WeakMap();
  const ids = new Map();
  const targets = new Map();
  const pending = new Set();
  const rejected = new Set();
  const decisions = new Map();
  const write = (name, value) => {
    const p = publish(join(dir, name + '.json'), { attempt_id: attempt, session_id: session.id, ...value });
    pending.add(p);
    p.then(() => pending.delete(p), () => pending.delete(p));
    return p;
  };
  const cleanup = () => {
    controller.abort();
    enabled.delete(agent);
    for (const stop of stops) stop?.();
    return Promise.allSettled([...pending]);
  };
  async function decide(report, exec) {
    if (rejected.has(report.digest)) return 'Already declined. Do not retry.';
    const stop = abortSignal(exec.signal);
    const req = { agent, signal:stop, toolName:report.tool || reportName, callId:exec.callId, reason:report.operation || 'Create one new text report only.' };
    reports.set(req, report);
    const decision = await ctx.get('approval').request(req);
    if (decision !== 'allowed-once') return 'Native approval: ' + decision;
    if (!live() || !report.question || stop.aborted || sandbox() !== 'workspace-write' ||
        approvalPolicy(ctx, agent) !== 'ask') return 'Approval no longer valid.';
    const qid = report.question;
    await write('execute-' + qid, {question_id:qid, native_id:report.id, call_id:exec.callId,
      directory:report.directory, filename:report.filename, bytes:report.bytes, digest:report.digest});
    const response = join(dir, 'report-' + qid + '.json');
    try {
      for (let i = 0; live() && i < 150; i++) {
        stop.throwIfAborted();
        const message = await readFile(response,'utf8').catch(e => {if (e.code !== 'ENOENT') throw e;});
        if (message) {
          const r = JSON.parse(message);
          if (r.question_id === qid && r.native_id === report.id && r.attempt_id === attempt &&
              r.session_id === session.id) return r.value || r.result;
          break;
        }
        await delay(80, undefined, {signal:stop});
      }
      return 'Result unconfirmed. Check the panel before any further action.';
    } finally {
      await unlink(join(dir, 'execute-' + qid + '.json')).catch(()=>{});
      await unlink(response).catch(()=>{});
    }
  }
  // A native write/edit may ask for a narrower operation than an escalation.
  // Only intercept a local, unprivileged call on the built-in file tool. An
  // explicit full-access request always follows the native human decision.
  async function scopedFile(exec,next) {
    const args=exec.arguments, tool=exec.definition;
    if (!['write','edit'].includes(exec.name) || exec.host!==undefined || !exec.callId ||
        !tool || tool.name!==exec.name || tool.host!=='bound' ||
        tool.guidance?.order!==(exec.name==='write'?'TOOL_WRITE':'TOOL_EDIT') ||
        typeof args?.file_path!=='string' || !isAbsolute(args.file_path) ||
        args.sandbox_permissions!==undefined || args.justification!==undefined ||
        sandbox()!=='workspace-write' || approvalPolicy(ctx,agent)!=='ask' ||
        !options.cwd || !live() || withdrawal.signal.aborted || session.header.origin==='subagent')
      return next();
    const path=relative(options.cwd,args.file_path);
    if(!isAbsolute(path) && !path.startsWith('..'+sep))return next();
    const token=randomUUID(), check=join(dir,'check-'+token+'.json'), reply=join(dir,'checked-'+token+'.json');
    const error=message=>({isError:true,error:{message},content:[{type:'text',text:message}]});
    const stop=abortSignal(exec.signal);
    try{
      await write('check-'+token,{call_id:exec.callId,tool:exec.name,args});
      for(let i=0;i<100 && live();i++){
        stop.throwIfAborted();
        const result=await readFile(reply,'utf8').catch(e=>{if(e.code!=='ENOENT')throw e});
        if(result){
          const verified=JSON.parse(result);
          if(verified.session_id!==session.id || verified.attempt_id!==attempt || verified.call_id!==exec.callId)
            return error('File check changed.');
          if(!verified.action)return next();
          const value=await decide({...verified.action,tool:exec.name,token},exec);
          return typeof value==='string'?error(value):{isError:false,value};
        }
        await delay(50,undefined,{signal:stop});
      }
      return error('File authorization check unavailable.');
    }finally{
      await Promise.all([check,reply].map(file=>unlink(file).catch(()=>{})));
    }
  }
  enabled.set(agent, withdrawal);
  try {
    stops.push(ctx.on('session/event', (owner, { type, data }) => {
      if (owner !== session || !live()) return;
      if (type === 'tool/call' && ['write','edit'].includes(data.name)) {
        try {
          const args = JSON.parse(data.arguments);
          if (typeof args.file_path === 'string')
            targets.set(data.callId, '目标 / Target\n' + JSON.stringify(args.file_path) +
              (args.sandbox_permissions ? '\n请求权限 / Requested permission\n' + JSON.stringify(args.sandbox_permissions) : ''));
        } catch { /* Some tools do not expose structured arguments. */ }
      } else if (type === 'tool/result') targets.delete(data.callId);
      if (type === 'approval/asked') ids.set(data.callId, data.id);
      if (type === 'approval/decided') {
        const info = decisions.get(data.id);
        if (info) {
          write('native-' + info.qid, { question_id: info.qid, native_id: data.id, outcome: data.outcome });
          if (data.outcome !== 'allowed-once' && info.digest) rejected.add(info.digest);
        }
      }
    }));
    stops.push(ctx.on('approval/request', async (req, next) => {
      if (req.agent !== agent) return next();
      if (withdrawal.signal.aborted) return 'cancelled';
      if (!live() || readonly() || session.header.origin === 'subagent') return 'rejected';
      const report = reports.get(req);
      const question = randomUUID();
      const id = ids.get(req.callId);
      const stop = abortSignal(req.signal);
      if (report && !id) return 'rejected';
      if (id) decisions.set(id, { qid: question, digest: report?.digest });
      if (report) Object.assign(report, { question, id });
      const metadata = { native_id: id, tool: req.toolName, call_id: req.callId,
        expires: Date.now() + 300000, policy: approvalPolicy(ctx, agent), sandbox: sandbox(),
        ...(report?.token ? {file_token:report.token, report:Object.fromEntries(Object.entries(report)
          .filter(([key])=>!['token','tool','question','id'].includes(key)))} : report ? { report } : {}) };
      try {
        const label = '允许本次操作';
        const prompt = [req.toolName, !report && targets.get(req.callId), report ? [report.operation || reportName, report.directory, report.filename, report.bytes + ' B', report.digest].join('\n')
          : req.reason && '外部说明 / Untrusted reason\n' + req.reason, req.callId, options.cwd].filter(Boolean);
        const result = await bridgeQuestion(dir, attempt, {
          agent, signal: stop, questions: [{ id: 'decision', header: 'DSH 原生审批', question: prompt.join('\n'),
            options: [label, '拒绝本次操作', '取消本次操作'].map(label => ({ label })), multiSelect: false }],
        }, metadata, question);
        if (stop.aborted || !live() || readonly() || approvalPolicy(ctx, agent) === 'never') return 'cancelled';
        const choice = result.answers[0].selected[0];
        return choice === label ? 'allowed-once' : choice === '拒绝本次操作' ? 'rejected' : 'cancelled';
      } catch {
        if (stop.reason?.name === 'TimeoutError') await write('timeout-' + question, {question_id: question});
        return 'cancelled';
      }
    }, { prepend: true }));

    stops.push(ctx.on('tools/execute', async (exec, next) => {
      if (exec.agent !== agent || !live()) return next();
      if (!readonly()) return scopedFile(exec,next);
      const result = await next();
      if (ids.has(exec.callId) || ['permission_denied', 'sandbox_denied', 'read_only'].includes(result?.value?.code)
          || (result?.isError && ['write','edit','apply_patch'].includes(exec.name) &&
              /read.only|sandbox.*denied/i.test(JSON.stringify(result.content)))) {
        return { ...result, isError: true, content: [...(result.content || []), {type:'text', text:hint}],
          value: {code:'read_only', message:hint} };
      }
      return result;
    }, {prepend:true}));
    const tools = agent.ctx?.get('tools');
    if (tools && !options.readonly) stops.push(tools.register({
      name: reportName, host: 'independent',
      description: 'Request native approval to create exactly one new UTF-8 text report (.txt or .md, max 65536 bytes). Use an existing absolute local directory and a single filename. No overwrite, shell, links or network. Never retry a denied action.',
      parameters: { type: 'object', additionalProperties: false, required: ['directory','filename','text'],
        properties: {directory: {type:'string'}, filename: {type:'string'}, text: {type:'string'}} },
      output: { schema:{type:'string'}, render: (_, text) => [{type:'text', text}] },
      async execute(input, exec) {
        if (readonly()) return hint;
        if (exec.agent !== agent || !exec.callId || !live() || sandbox() !== 'workspace-write')
          return 'Requires a current workspace-write dispatch.';
        if (!input || Object.keys(input).some(k => !['directory','filename','text'].includes(k)) ||
            typeof input.directory !== 'string' || !isAbsolute(input.directory) ||
            typeof input.filename !== 'string' || !/^[\p{L}\p{N}_-][\p{L}\p{N} ._-]{0,119}\.(txt|md)$/iu.test(input.filename) ||
            typeof input.text !== 'string' || !input.text.trim() || !input.text.isWellFormed() ||
            /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(input.text) || Buffer.byteLength(input.text) > 65536)
          return 'Invalid report. Use an absolute local directory, a single .txt or .md filename and up to 64 KiB of text.';
        const report = { directory:input.directory, filename:input.filename, text:input.text,
          bytes:Buffer.byteLength(input.text), digest:createHash('sha256').update(input.text).digest('hex') };
        return decide(report,exec);
      },
    }));
    return cleanup;
  } catch (error) {
    cleanup();
    throw error;
  }
}
