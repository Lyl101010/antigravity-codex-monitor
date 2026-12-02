import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))


def chromium():
    candidates = [shutil.which(name) for name in ('chromium', 'google-chrome', 'chrome', 'msedge')]
    for base in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
        for name in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'):
            candidates.append(Path(os.environ.get(base, '')) / name)
    return next((str(path) for path in candidates if path and Path(path).is_file()), None)


class ResultParser(HTMLParser):
    result = None

    def handle_starttag(self, tag, attrs):
        if tag == 'body':
            self.result = dict(attrs).get('data-result')


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class MultiTaskTests(unittest.TestCase):
    def test_scoped_server_limits(self):
        # Reuse the monitor suite's isolated home, database and MCP host.
        from test_monitor import MonitorTests
        host = MonitorTests()
        host.setUp()
        self.addCleanup(host.doCleanups)
        self.addCleanup(host.tearDown)
        server = host.load_server()
        with server.routing.connection(True) as db:
            db.executemany("""INSERT INTO jobs
                (id,conversation,prompt,cwd,mode,effort,resume,executor,status,created,started,updated,trace)
                VALUES (?,'room','task','','read-only','low','','dsh','completed',?,?,?,'{}')""",
                [(f'job-{i}', i, i, i) for i in range(1, 53)])
        for result, count in [
            (server.open_codex_monitor(conversation_id='room'), 50),
            (server._route_result(lambda: None, 'room'), 50),
            (server.get_codex_state(conversation_id='room'), 50),
            (server.get_codex_state(conversation_id='room', limit=3), 3),
            (server.get_codex_state(conversation_id='room', all_history=True), 15),
            (server.get_codex_state(conversation_id='room', all_history=True, limit=20), 20),
        ]:
            self.assertEqual(len(result.structuredContent['sessions']), count)

        with server.routing.connection(True) as db:
            db.execute("UPDATE jobs SET conversation='foreign' WHERE started>2")
        page = server.get_codex_state(conversation_id='room', all_history=True, include_conversation_tasks=True).structuredContent
        self.assertEqual(len(page['history_session_ids']), 15)
        self.assertEqual(len(page['sessions']), 17)
        self.assertEqual([s['session_id'] for s in page['sessions'] if s['conversation_id']=='room'], ['job-2','job-1'])
        searched = server.get_codex_state(conversation_id='room', all_history=True, include_conversation_tasks=True,
                                          query='job-48').structuredContent
        self.assertEqual(searched['history_session_ids'], ['job-48'])
        self.assertEqual({s['session_id'] for s in searched['sessions']}, {'job-1','job-2','job-48'})

    @unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
    def test_conversation_cohort_order_and_activity(self):
        script = r"""
const fs = require('node:fs'), assert = require('node:assert/strict');
const source = fs.readFileSync('app.ts', 'utf8');
const contents = source.replace('void boot();', '').replace(/^import \{[\s\S]*?\} from '[^']+';/, '');
const js = require('esbuild').buildSync({stdin:{contents, loader:'ts', resolveDir:process.cwd()},
  bundle:true, format:'esm', treeShaking:false, write:false}).outputFiles[0].text;
const window = {}; window.parent = window;
const {computeMultiTaskCohort,latestTaskActivity} = require('node:vm').runInNewContext(
  js + '\n;({computeMultiTaskCohort,latestTaskActivity})', {window});
function job(id, start, end, conversation_id = 'a') {
  return {session_id:id, conversation_id, dispatch_ids:[id], updated_ms:end ?? start, cwd:'/repo',
    status:end === null ? 'running' : 'completed',
    turns:[{started_ms:start, duration_s:end != null && start != null ? (end-start)/1000 : null, events:[]}]};
}
const ids = (jobs, conv='a') => Array.from(computeMultiTaskCohort(jobs, conv), s=>s.session_id);
for (const count of [1,2,3,8,32,50]) {
  for (const gap of [0,500,300000]) {
    const jobs=Array.from({length:count},(_,i)=>job('task-'+i,i*(10+gap),i*(10+gap)+20));
    const foreign=job('foreign',0,null,'b'), anonymous=job('anonymous',0,null,'');
    assert.deepEqual(ids([foreign,...jobs,anonymous]),jobs.map(s=>s.session_id).reverse());
    assert.deepEqual(ids([...jobs,anonymous],''),['anonymous']);
  }
}
const a=job('a',10,null), b=job('b',10,null), c=job('c',20,null);
const done=job('done',12,35), failed=job('failed',15,33), aborted=job('aborted',15,30);
failed.status='failed'; aborted.status='aborted';
const unknown=job('unverified',null,18); unknown.status='unverified';
const jobs=[c,failed,done,b,unknown,a,aborted];
assert.deepEqual(ids(jobs),['a','b','c','done','failed','aborted','unverified']);
a.updated_ms=1000; b.updated_ms=2000; a.session_id='rollout';
assert.deepEqual(ids(jobs),['rollout','b','c','done','failed','aborted','unverified']);

const task=job('activity',0,null), turn=task.turns[0];
const activity=()=>latestTaskActivity(task).text;
turn.events=[{kind:'commentary',text:'任务已派发，等待 Codex 启动并写入事件流...'}];
assert.equal(latestTaskActivity(task).waiting,true);
turn.events.push({kind:'commentary',text:'## 检查配置\n下一行'});
assert.equal(activity(),'检查配置');
const ev={kind:'command',cmd:'git status',phase:'waiting'};
turn.events.push(ev);
assert.equal(activity(),'$ git status（等待结果）');
Object.assign(ev,{phase:'returned',exit_code:0});
assert.equal(activity(),'已执行：$ git status');
for(const wrapper of [
  String.raw`"C:\Program Files\PowerShell\7\pwsh.exe" -Command 'rg -n "^MAX_PAYLOAD_BYTES" plugin/state_payload.py'`,
  `powershell.exe -NoProfile -Command 'rg -n "^MAX_PAYLOAD_BYTES" plugin/state_payload.py'`,
  `powershell.exe -NoProfile -ExecutionPolicy Bypass -Command 'rg -n "^MAX_PAYLOAD_BYTES" plugin/state_payload.py'`,
  'cmd.exe /c rg -n "^MAX_PAYLOAD_BYTES" plugin/state_payload.py',
  'cmd.exe /d /s /c rg -n "^MAX_PAYLOAD_BYTES" plugin/state_payload.py',
  `bash -lc 'rg -n "^MAX_PAYLOAD_BYTES" plugin/state_payload.py'`,
]) {
  ev.cmd=wrapper;
  assert.equal(activity(),'已执行：$ rg -n "^MAX_PAYLOAD_BYTES" plugin/state_payload.py');
}
for (const shell of ['bash -lc','sh -c','zsh -c','pwsh -c']) {
  ev.cmd=shell+' "git status"';
  assert.equal(activity(),'已执行：$ git status');
}
for (const plain of [`'git status'`, `"git status"`, 'git status']) {
  ev.cmd=plain;
  assert.equal(activity(),'已执行：$ git status');
}
ev.cmd='git status';
Object.assign(ev,{phase:'error',exit_code:7});
assert.equal(activity(),'命令退出 7：$ git status');
turn.events.push({kind:'file_change',changes:[{path:'/repo/a.ts',kind:'add'},{path:'b.ts'}]});
assert.equal(activity(),'新建文件：a.ts 等 2 个文件');
task.status='failed'; assert.equal(activity(),'命令退出 7：$ git status');
task.status='aborted'; assert.equal(activity(),'任务已中止 · 共执行 1 条命令');
task.status='completed'; assert.equal(activity(),'共执行 1 条命令');
turn.final_message='\n### **完成** [检查](https://example.com)\n第二行';
assert.equal(activity(),'完成 检查');
"""
        subprocess.run(['node', '-'], input=script, encoding='utf-8', cwd=ROOT/'ui-src', check=True, timeout=20)

    @unittest.skipUnless(chromium(), 'Chromium browser is unavailable')
    def test_built_sidebar_with_two_executors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            shutil.copyfile(ROOT/'plugin/ui/app.html', path/'panel.html')
            (path/'index.html').write_text(HOST_PAGE, encoding='utf-8')
            server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=directory))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                proc = subprocess.run([
                    chromium(), '--headless', '--disable-gpu', '--disable-background-networking',
                    '--no-first-run', '--no-sandbox', '--no-proxy-server', '--force-prefers-reduced-motion',
                    '--user-data-dir=' + str(path/'profile'), '--virtual-time-budget=30000', '--dump-dom',
                    f'http://127.0.0.1:{server.server_port}/index.html',
                ], capture_output=True, encoding='utf-8', errors='replace', timeout=60, check=True)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
            parser = ResultParser()
            parser.feed(proc.stdout)
            self.assertEqual(parser.result, 'passed', parser.result or proc.stderr[-2000:])


HOST_PAGE = r'''<!doctype html><meta charset="utf-8"><body data-result="starting">
<iframe id="panel" style="width:340px;height:640px;border:0"></iframe><script>
const panel = document.querySelector('iframe'), calls = [];
const baseline = Date.now() - 60000;
function job(id,executor,start) {
  return {session_id:id, dispatch_ids:[id], project:'project', cwd:'/repo', executor, conversation_id:'ag',
    status:'running', updated_ms:start, display_title:'检查工作目录中的全部文件并整理检查结果',
    turns:[{turn_id:id, dispatch_id:id, started_ms:start, executor, status:'running', prompt:'日志 '+id,
      final_message:'',files:[],events:[]}]};
}
const codex=job('pending-codex','codex',baseline), dsh=job('work-dsh','dsh',baseline+1000);
const ct=codex.turns[0], dt=dsh.turns[0];
ct.events=Array.from({length:64},(_,i)=>({kind:'commentary',text:'正在读取项目文件 '+i}));
ct.events.push({kind:'command',phase:'waiting',cmd:'ls',call_id:'command',started_ms:baseline,
  output:'output line\n'.repeat(100),exit_code:null});
const foreign={...job('foreign','dsh',baseline+1),conversation_id:'other'};
const snapshot={sessions:[codex,foreign],conversation_id:'ag',route_executor:'codex',history_version:3,
  executors:{codex:{available:true},dsh:{available:true}}};
const post = obj => panel.contentWindow.postMessage({jsonrpc:'2.0',...obj},location.origin);
let polls=0, lastLimit;
const stops=[];
window.addEventListener('message', e=>{
  if(e.source!==panel.contentWindow || e.data?.id == null) return;
  const {method,params,id}=e.data;
  let result={};
  if(method==='ui/initialize') result={protocolVersion:params.protocolVersion,
    hostInfo:{name:'Test host',version:'1'},hostCapabilities:{serverTools:{}},hostContext:{theme:'light'}};
  if(method==='tools/call') {
    calls.push(params.name);
    if(params.name==='get_codex_state') {polls++; lastLimit=params.arguments.limit;}
    result={content:[],structuredContent:params.name==='get_codex_state'?snapshot:{installed_version:'2.2.5'}};
    if(params.name==='cancel_monitor_dispatch') {
      stops.push(params.arguments);
      result={content:[],structuredContent:{requested:true}};
    }
  }
  post({id,result});
});
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function check(value,why){if(!value) throw Error(why)}
function contrast(el,card){
  const style=node=>panel.contentWindow.getComputedStyle(node);
  const rgb=color=>color.match(/[\d.]+/g).map(Number);
  const bg=rgb(style(card).backgroundColor), wash=rgb(style(el).backgroundColor), alpha=wash[3]??1;
  const blended=bg.map((n,i)=>n*(1-alpha)+wash[i]*alpha);
  const luminance=values=>values.slice(0,3).reduce((sum,n,i)=>{
    const s=n/255;
    return sum+[.2126,.7152,.0722][i]*(s<=.04045?s/12.92:((s+.055)/1.055)**2.4);
  },0);
  const fg=luminance(rgb(style(el).color)), back=luminance(blended);
  return (Math.max(fg,back)+.05)/(Math.min(fg,back)+.05);
}
async function until(condition,label) {
  for(let i=0;i<150;i++){if(condition())return;await pause(10)}
  throw Error('Waiting for '+label);
}
async function run(){
  panel.src='panel.html';
  const doc=()=>panel.contentDocument;
  const q=s=>doc().querySelector(s), qa=s=>Array.from(doc().querySelectorAll(s));
  const card=id=>q('.mt-card[data-sid="'+id+'"]');
  const refresh=async()=>{
    let synced=false;
    const observer=new MutationObserver(()=>{synced=q('#live-text').textContent==='实时同步'});
    observer.observe(q('#live-text'),{childList:true});
    try {
      const before=polls; q('#refresh-btn').click();
      await until(()=>polls>before && synced,'poll response ('+q('#live-text').textContent+')');
    } finally {observer.disconnect()}
  };
  await until(()=>q('#chat-feed .step-out'),'initial Codex log');
  // Bind the host conversation, as when opening the embedded monitor.
  post({method:'ui/notifications/tool-result',params:{content:[],structuredContent:snapshot}});
  await until(()=>doc().documentElement.dataset.route==='codex','initial route'); await pause(50);
  check(q('#multi-task-deck').hidden && !q('.chat-pane').classList.contains('is-multitask'),'single mode');
  check(q('.compact-switcher').offsetHeight>0,'single task picker');
  const scroll=q('#chat-scroll'), feed=q('#chat-feed'), first=feed.firstElementChild;
  const out=q('.step-out');
  scroll.scrollTop=170; out.scrollTop=48;
  check(scroll.scrollTop===170 && out.scrollTop===48,'initial reading position');
  snapshot.sessions=[dsh,foreign,codex]; await refresh();
  check(!q('#multi-task-deck').hidden && q('.chat-pane').classList.contains('is-multitask'),'multi mode');
  check(qa('.mt-card').length===2 && qa('.mt-card')[0]===card(codex.session_id),'order and scope');
  check(q('#multi-deck-summary').textContent==='2 运行中' && qa('.mt-progress .is-waiting').length===2,'both meters');
  check(card(dsh.session_id).querySelector('.is-waiting.mt-activity').textContent.includes('等待 DSH'),'honest waiting');
  const reading=()=>check(feed.firstElementChild===first && scroll.scrollTop===170 && out.scrollTop===48 &&
    card(codex.session_id).getAttribute('aria-pressed')==='true',['Codex node, selection and scroll',feed.firstElementChild===first,scroll.scrollTop,out.scrollTop,card(codex.session_id).getAttribute('aria-pressed')].join(' '));
  reading();
  check(lastLimit===50 && q('#mt-expand-btn').hidden,'current limit and two-card controls');
  const deckTop=q('#multi-task-deck').getBoundingClientRect().top;
  scroll.scrollTop=400; check(q('#multi-task-deck').getBoundingClientRect().top===deckTop,'deck pinned'); scroll.scrollTop=170;
  check(q('.compact-switcher').offsetHeight===0,'collapsed compact switcher');
  q('#mt-history-btn').click();
  check(q('#task-picker').open && q('.task-options').offsetHeight>0,'history opens');
  check(q('.task-options').getBoundingClientRect().top>=q('.mt-deck-head').getBoundingClientRect().bottom-1,'history placement');
  q('#mt-history-btn').click(); check(!q('#task-picker').open,'history closes');
  dt.events.push({kind:'commentary',text:'DSH 正在分析'}); await refresh();
  check(card(dsh.session_id).textContent.includes('DSH 正在分析'),'live DSH activity'); reading();
  for(const [status,label] of [['completed','已完成'],['failed','执行失败'],['aborted','已中止']]){
    dt.status=dsh.status=status; dt.duration_s=3; dt.final_message='## **本轮结果**\n详情';
    await refresh();
    check(card(dsh.session_id).querySelector('.mt-status').textContent.includes(label),'DSH '+status);
    check(card(codex.session_id).querySelector('.mt-status').textContent.includes('运行中'),'Codex still running');
    check(q('.side-item[data-sid="work-dsh"] .status-dot.'+(status==='completed'?'done':status)),'sidebar '+status);
    reading();
  }
  ct.events.push({kind:'commentary',text:'Codex 新活动'}); await refresh();
  check(feed.firstElementChild!==first && scroll.scrollTop===170 && q('.step-out').scrollTop===48,'changed log keeps both scroll positions');
  scroll.scrollTop=250; codex.session_id='real-rollout'; await refresh();
  check(card('real-rollout').getAttribute('aria-pressed')==='true' && scroll.scrollTop===250,'selected rollout migration');
  card(dsh.session_id).click();
  check(feed.textContent.includes('日志 work-dsh') && card(codex.session_id).dataset.status==='running','inspect DSH');
  check(q('#mixed-route').textContent.includes('下次派发给 Codex'),'inspection route label');
  card(codex.session_id).click(); check(scroll.scrollTop===250 && q('.step-out').scrollTop===48,'restore Codex scroll');
  check(doc().documentElement.dataset.route==='codex' && !calls.includes('set_monitor_executor'),'route untouched');

  const peer=job('second-codex','codex',baseline+1000);
  snapshot.sessions=[peer,codex]; await refresh();
  check(new Set(qa('.mt-disambig').map(el=>el.textContent)).size===2,'same-executor suffixes');
  check(qa('.mt-disambig').every(el=>el.offsetWidth>0 && el.offsetWidth>=el.scrollWidth),'visible short IDs');
  snapshot.sessions=[codex,dsh];
  for (const route of ['codex','dsh']) {
    snapshot.route_executor=route; await refresh();
    for (const theme of ['light','dark']) {
      if(doc().documentElement.dataset.theme!==theme) q('#theme-btn').click();
      await pause(200);
      for(const [executor,accent] of Object.entries(theme==='light'?{codex:'#b5532f',dsh:'#2563eb'}:{codex:'#d9784f',dsh:'#4d8bff'})){
        const el=q('.mt-card[data-executor="'+executor+'"]'), css=panel.contentWindow.getComputedStyle(el);
        check(css.getPropertyValue('--provider').trim()===accent,route+' '+theme+' '+executor+' accent');
        check(el.offsetHeight===54 && el.scrollWidth<=el.clientWidth,'compact card geometry');
        for(const label of el.querySelectorAll('.mt-exec,.mt-status,.mt-view-tag,.mt-title,.mt-activity')){
          const labelStyle=panel.contentWindow.getComputedStyle(label), ratio=contrast(label,el);
          check(ratio>=4.5,[theme,route,executor,label.className,ratio,labelStyle.color,labelStyle.backgroundColor,css.backgroundColor].join(' '));
        }
      }
    }
  }
  panel.style.width='960px'; await pause(30);
  const cards=qa('.mt-card').map(el=>el.getBoundingClientRect());
  check(cards[0].top===cards[1].top && cards[0].right<cards[1].left,'wide two-column deck');
  const scope=q('.sidebar [data-history-scope]');
  scope.value='all'; scope.dispatchEvent(new Event('change'));
  snapshot.sessions.push(foreign); snapshot.history_session_ids=[foreign.session_id]; await refresh();
  check(!q('.side-item[data-sid="work-dsh"]') && card(dsh.session_id),'cards survive a disjoint history page');
  check(q('.side-item[data-sid="foreign"]') && !card('foreign'),'all-history scope only changes history');
  ct.status=codex.status='completed'; ct.duration_s=30; await refresh();
  check(qa('.mt-card').length===2,'completed wave');
  card(codex.session_id).click();
  for(const detail of qa('#chat-feed details')) detail.open=true;
  scroll.scrollTop=250; q('.step-out').scrollTop=48;
  check(scroll.scrollTop===250 && q('.step-out').scrollTop===48,'reading completed log');
  const solo=job('later','codex',baseline+90000); snapshot.sessions.unshift(solo); await refresh();
  const selected=()=>q('.mt-card.is-selected')?.dataset.sid;
  check(lastLimit===15 && !card('foreign'),'history limit and isolation');
  check(qa('.mt-card').length===3 && qa('.mt-card')[0]===card('later') && q('#mt-expand-btn').hidden,'three including sequential');
  check(selected()===codex.session_id && scroll.scrollTop===250 && q('.step-out').scrollTop===48,'completed log stays selected');
  panel.style.width='340px';
  delete snapshot.history_session_ids;
  scope.value='current'; scope.dispatchEvent(new Event('change'));
  const expand=q('#mt-expand-btn'), deck=q('#multi-task-deck'), list=q('#multi-deck-list');
  for(let i=3;i<32;i++){
    const old=job('older-'+i,'codex',baseline-i*300000);
    old.status=old.turns[0].status='completed'; old.turns[0].duration_s=1;
    snapshot.sessions.unshift(old);
    if([3,7,31].includes(i)){
      await refresh();
      check(qa('.mt-card').length===i+1 && !expand.hidden && !card('foreign'),'complete deck '+(i+1));
    }
  }
  check(card('later')===list.firstElementChild && card('older-31')===list.lastElementChild,'large deck order');
  check(q('#multi-deck-summary').textContent==='共 32 笔 · 1 运行中 · 30 已完成 · 1 已中止','status summary');
  check(list.clientHeight<=214 && list.scrollHeight>list.clientHeight,'collapsed scrolling list');
  expand.click();
  check(deck.classList.contains('is-deck-expanded') && expand.getAttribute('aria-expanded')==='true' &&
    expand.textContent==='收起' && list.clientHeight>212,'expand');
  await refresh();
  check(deck.classList.contains('is-deck-expanded'),'expanded across polls');
  expand.click();
  check(!deck.classList.contains('is-deck-expanded') && expand.getAttribute('aria-expanded')==='false' &&
    expand.textContent==='展开全部' && list.clientHeight<=214,'collapse');

  const menu=q('#conversation-menu'), stop=q('[data-menu-stop]'), del=q('[data-menu-delete]');
  const menuFor=(id,container)=>q('#'+container+' [data-more-session="'+id+'"]').click();
  const left=job('left','codex',baseline), right=job('right','dsh',baseline+1000);
  for(const row of [left,right]){
    const t=row.turns[0];
    row.dispatch_ids=['old-'+row.session_id,'live-'+row.session_id];
    t.dispatch_id=row.dispatch_ids[1]; t.cancel_token=crypto.randomUUID().replaceAll('-','');
  }
  snapshot.sessions=[left,right]; panel.style.width='960px'; await refresh();
  card('left').click();
  menuFor('right','side-list');
  check(!menu.hidden && !stop.disabled && !del.disabled && stop.textContent.includes('立即终止本单'),'wide DSH menu');
  stop.click(); await until(()=>stops.length===1 && menu.hidden,'send DSH stop');
  check(stops[0].dispatch_id==='live-right' && stops[0].run_token===right.turns[0].cancel_token &&
    stops[0].conversation_id==='ag' && !stops[0].all_history && selected()==='left','stop the row, keep reading');

  menuFor('left','side-list');
  const nextRunToken=crypto.randomUUID().replaceAll('-','');
  left.turns[0].cancel_token=nextRunToken;
  await refresh();
  check(stop.disabled && !del.disabled,'stale menu cannot target a replacement run');
  stop.click(); check(stops.length===1,'no stale stop');
  menu.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  right.status=right.turns[0].status='completed'; await refresh();
  menuFor('right','side-list'); check(stop.disabled && !del.disabled,'finished row allows delete only');
  menu.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  panel.style.width='340px'; await pause(40); q('#mt-history-btn').click();
  menuFor('left','task-options');
  check(!stop.disabled && !menu.hidden,'compact Codex menu');
  stop.click(); await until(()=>stops.length===2 && menu.hidden,'send Codex stop');
  check(stops[1].dispatch_id==='live-left' && stops[1].run_token===nextRunToken,'stop correct Codex turn');
  check(!calls.includes('delete_monitor_chat') && !calls.includes('set_monitor_executor'),'no delete or reroute');

}
run().then(()=>document.body.dataset.result='passed',error=>document.body.dataset.result=String(error.stack));
</script>'''
