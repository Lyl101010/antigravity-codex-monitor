"""Child isolation, rejection, recovery, host projection and panel regressions."""
import json
from http.client import HTTPConnection
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_audit_panel import PAGE, chromium, exercise_panel

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN))
import codex_children
import dispatch_children as children
import dashboard_server
import dsh_bridge
import dsh_receipts
import routing


class ChildRecords(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ,CODEX_HOME=str(self.root), DSH_HOME=str(self.root/"dsh"))
        env.start()
        self.addCleanup(env.stop)
        self.job = dict(id="first",attempt_id="one",conversation="chat")
        with routing.connection(True) as db:
            db.execute("""INSERT INTO jobs(id,conversation,executor,prompt,cwd,mode,effort,resume,status,
                created,started,updated,attempt_id,native_session_id) VALUES('first','chat','dsh','test',?,
                'read-only','low','','running',1,1,1,'one','root')""", (str(self.root),))
        self.branch = dict(sid="a",parent="root",created=5,name="same",state="running",activity=3,
            token="live-A",turn="2",mode="continuable",messages=[dict(mid="m",role="task",body="task-a",stamp=1)])
        self.args = dict(sid="a",attempt="one",token="live-A",request="r1",mode="steer",message="to A")

    def test_codex_child_starts_before_spawn_receipt(self):
        from types import SimpleNamespace
        from uuid import uuid4
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET executor='codex'")
        requests = []
        def call(method, args):
            requests.append((method, args))
            return len(requests)
        turn = SimpleNamespace(job=dict(self.job, cwd=str(self.root)), thread="root", turn="current",
                               end=None, call=call)
        tracker = codex_children.CodexChildren(turn)
        def event(method, sid, **params):
            tracker.observe(dict(method=method, params=dict(threadId=sid, **params)))
        def spawn(sid):
            event("item/completed", "root", turnId="current", item=dict(
                id="create-"+sid, senderThreadId="root", type="collabAgentToolCall", tool="spawnAgent",
                status="completed", receiverThreadIds=[sid], prompt="child-task"))
            self.assertEqual(requests[-1], ("thread/read", dict(threadId=sid, includeTurns=True)))
        def snapshot(sid, parent="root", status="inProgress"):
            task = dict(id="task", type="userMessage", content=[dict(text="child-task")])
            other = dict(id="previous", rootTurnId="other", status="completed",
                         items=[dict(type="agentMessage", id="old", text="foreign")])
            active = dict(id="turn-"+sid, rootTurnId="current", status=status, items=[task])
            thread = dict(id=sid, parentThreadId=parent, cwd=str(self.root), threadSource="subagent",
                          canAcceptDirectInput=True, turns=[other, active])
            tracker.observe(dict(id=len(requests), result=dict(thread=thread)))

        for early in (True, False):
            sid = str(uuid4())
            active = dict(id="turn-"+sid, rootTurnId="current", status="inProgress")
            if early:
                event("turn/started", sid, turn=active)
            spawn(sid)
            self.assertNotIn(sid, [c["sid"] for c in children.read("chat", "first")["children"]])
            snapshot(sid)
            child = children.read("chat", "first", panel=True)["children"][-1]
            self.assertEqual((child["state"], child["task"]), ("running", "child-task"))
            self.assertTrue(child["token"])
            event("item/completed", sid, turnId=active["id"],
                  item=dict(id="task", type="userMessage", content=[dict(text="child-task")]))
            event("turn/completed", sid, turn=dict(active, status="completed"))
            event("turn/started", sid, turn=active)
            page = children.read("chat", "first", sid=sid, attempt="one", panel=True)
            self.assertEqual(page["children"][-1]["state"], "completed")
            self.assertNotIn("token", page["children"][-1])
            self.assertEqual([m["body"] for m in page["messages"]], ["child-task"])

        alien = str(uuid4())
        spawn(alien)
        snapshot(alien, parent="foreign")
        self.assertEqual(len(children.read("chat", "first")["children"]), 2)

    def test_history_retention_and_cleanup(self):
        add = lambda **kw:children.record(self.job,"root",dict(self.branch,**kw))
        self.assertFalse(add(parent="ghost"))
        self.assertTrue(add())
        self.assertTrue(add())
        self.assertFalse(add(created=8))
        self.assertTrue(add(sid="b",parent="a",messages=[dict(mid=str(i),role="assistant",body=str(i),stamp=i)
            for i in range(90)]+[dict(mid="redact",role="assistant",body="password=private",stamp=100)]))
        with self.assertRaises(ValueError):
            children.read("different","first")
        with self.assertRaises(ValueError):
            children.read("chat","first",sid="b",attempt="other")
        data = children.read("chat","first",sid="a",attempt="one")
        self.assertEqual(len(data["messages"]),1)
        self.assertNotIn("token",json.dumps(data))
        self.assertEqual(data["children"][1]["parent"],"a")
        cursor = None
        body = []
        while True:
            page = children.read("chat","first",sid="b",attempt="one",before=cursor)
            body = [i["body"] for i in page["messages"]] + body
            if not (cursor:=page.get("before")):
                break
        self.assertEqual(body,[str(i) for i in range(90)]+["[redacted]"])
        local = subprocess.check_output([sys.executable,str(PLUGIN/"dispatch_children.py"),"chat","first",
                                         "--attempt","one","--sid","a"],encoding="utf8")
        self.assertEqual(json.loads(local),data)
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET attempt_id='two' WHERE id='first'")
        self.assertFalse(add())
        self.assertNotIn("token", children.read("chat","first",panel=True)["children"][0])
        with routing.connection(True) as db:
            db.execute("DELETE FROM jobs WHERE id='first'")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM child_messages").fetchone()[0],0)

    def test_target_scope_and_failed_receipt(self):
        children.record(self.job,"root",self.branch)
        submit = lambda **kw:children.send("chat","first",**{**self.args,**kw})
        with patch.object(dsh_receipts,"confirm",side_effect=ValueError("denied")):
            for kw in (dict(token="invalid"),dict(attempt="two"),dict(message="token=hidden"),{}):
                with self.assertRaises(ValueError):
                    submit(**kw)
        self.assertIsNone(children.claim(self.job))
        with patch.object(dsh_receipts,"confirm") as confirm:
            self.assertEqual(submit(),submit())
            self.assertEqual(confirm.call_count,1)
            with self.assertRaises(ValueError):
                submit(sid="b")
            with self.assertRaises(ValueError):
                submit(message="different")
        bridge = dsh_bridge.SteerBridge(self.root,self.job)
        (self.root/"branch-1.json").write_text(json.dumps(dict(self.branch,attempt="one",root="root")))
        trace = {"events":[]}
        bridge.poll("root",trace)
        key, = bridge.child_pending
        record = json.loads((self.root/f"child-in-{key}.json").read_text())
        path = self.root/f"child-out-{key}.json"
        path.write_text(json.dumps(dict(record,sid="b",state="accepted",native="ignored")))
        bridge.poll("root",trace)
        self.assertTrue(bridge.child_pending)
        path.write_text(json.dumps(dict(record,state="failed",reason="subagent/delivery-unavailable")))
        bridge.poll("root",trace)
        self.assertFalse(bridge.child_pending)
        self.assertFalse(trace["events"])
        self.assertEqual(submit()["state"],"failed")
        self.assertFalse(list(self.root.glob("steer-*.json")))

    def test_lost_ack_no_replay_and_no_continuation(self):
        children.record(self.job,"root",self.branch)
        with patch.object(dsh_receipts,"confirm"):
            children.send("chat","first",**self.args)
            children.send("chat","first",**dict(self.args,request="r2",mode="followup"))
        prompt=children.claim(self.job)
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET status='completed' WHERE id='first'")
        children.ack(prompt,"accepted",native="late")
        data = children.read("chat","first",sid="a",attempt="one")
        self.assertEqual([r["state"] for r in data["receipts"]],["failed","unknown"])
        self.assertIsNone(children.claim(self.job))
        with routing.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0],1)
            self.assertFalse(db.execute("SELECT * FROM dispatch_steers").fetchone())

    def test_dsh_sources_and_filters(self):
        script = r"""
import assert from 'node:assert/strict';
const {childMessages} = await import(process.argv[1]);
const msg = (id,kind,senderSessionId) => ({type:'user/message',time:1,data:{id,
  source:{kind,senderSessionId},content:[{type:'text',text:id},{type:'image',url:'ignore'}]}});
const rows = [msg('wrong','agent-message','sibling'),msg('ignore','subagent-settled','root'),
  msg('task','agent-message','root'),msg('task','agent-message','root'),msg('relay','agent-message','root'),
  msg('human','user'),msg('private','schedule'),
  {type:'assistant/message',time:3,data:{message:{id:'a',content:[{type:'thinking',text:'ignore'},{type:'text',text:'reply'}]}}}];
assert.deepEqual(childMessages(rows,'root').map(x=>[x.role,x.body]),
  [['task','task'],['agent','relay'],['user','human'],['assistant','reply']]);
assert.equal(childMessages([msg('old','user')],'root')[0].role,'task');
"""
        subprocess.run(["node","--input-type=module","-e",script,(PLUGIN/"scripts/dsh-children.mjs").as_uri()],
                       timeout=15,check=True)

    def test_web_binding_and_stale_target(self):
        children.record(self.job,"root",self.branch)
        class Quiet(dashboard_server.DashboardHandler):
            def log_message(self,*args):
                pass
        with dashboard_server.ThreadingHTTPServer(("127.0.0.1",0),Quiet) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                def post(owner,action,token,data):
                    conn=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                    conn.request("POST","/api/dispatch/subagents",json.dumps(dict(conversation_id=owner,
                        dispatch_id="first",chat_token=token,action=action,data=data)),
                        {"Origin":f"http://127.0.0.1:{server.server_port}","Content-Type":"application/json",
                         "X-Monitor-Action":"subagents"})
                    response=conn.getresponse()
                    result=json.load(response)
                    conn.close()
                    return response.status,result
                token=routing.session_routes.web_token("chat")
                self.assertEqual(post("chat","read","bad",{})[0],400)
                self.assertEqual(post("other","read",token,{})[0],400)
                status,data=post("chat","read",token,{})
                self.assertEqual(status,200)
                self.assertEqual(data["children"][0]["token"],"live-A")
                def cancelled(_):
                    with routing.connection(True) as db:
                        db.execute("UPDATE jobs SET cancel_requested=1 WHERE id='first'")
                with patch.object(dsh_receipts,"confirm",side_effect=cancelled):
                    self.assertEqual(post("chat","send",token,self.args)[0],400)
                self.assertIsNone(children.claim(self.job))
            finally:
                server.shutdown()

    def test_cold_nested_old_task_and_foreign_or_inherited_events(self):
        script = r"""
import assert from 'node:assert/strict';
const {readChildren} = await import(process.argv[1]);
const anchor='monitor-'+'1'.repeat(32);
const catalog=id=>({type:'subagent/catalog',time:2,
  data:{childId:id,childCreatedAt:2,name:'same',mode:'continuable'}});
const user=(id,rpcId)=>({type:'user/message',time:3,data:{id,source:{kind:'user',rpcId},
    content:[{type:'text',text:id}]}});
const root={header:{id:'root',cwd:'/project'},events:[catalog('past'),user('first',anchor),catalog('a'),
  catalog('broken'),catalog('sibling'),catalog('other-project'),{type:'turn/end'},user('second','later'),catalog('later')]};
const ctx={get:()=>({observeSession:async id=>{
  if(id==='broken')throw Error('damaged');
  return {header:{id,parentSession:id==='nested'?'a':'root',origin:'subagent',createdAt:2,
      cwd:id==='other-project'?'/unsafe':'/project'},inheritedEventCount:2,
      events:[user('inherited'),catalog('inherited-child'),user('own-'+id),...(id==='a'?[catalog('nested')]:[]),
        {...user('future'),time:7}]};
}})};
const branches=await readChildren(ctx,root,anchor,5);
assert.deepEqual(branches.map(b=>b.sid),['a','nested','broken','sibling','other-project']);
assert.equal(branches[1].parent,'a');
assert.deepEqual(branches.map(b=>b.messages.map(m=>m.body)),[['own-a'],['own-nested'],[],['own-sibling'],[]]);
await assert.rejects(readChildren(ctx,root,'monitor-'+'2'.repeat(32),5));
"""
        subprocess.run(["node","--input-type=module","-e",script,(PLUGIN/"scripts/dsh-children.mjs").as_uri()],
                       timeout=15,check=True)


@unittest.skipUnless(chromium(),"requires Chromium")
class ChildUi(unittest.TestCase):
    def test_child_tabs_target_and_drafts(self):
        prefix = PAGE.split("async function run(){",1)[0].replace("  const name=data.params?.name;",r"""
  const name=data.params?.name,a=data.params?.arguments;
  if(name==='monitor_subagents'){
    const b=a.data;
    if(a.action==='send'){
      if(delayed){
        writes.push(b);
        finish=ok=>{
          if(!ok)return reply(data.id,{error:'declined'});
          const receipt={id:b.request,sid:b.sid,attempt:b.attempt,mode:b.mode,state:'accepted'};
          receipts=[receipt];reply(data.id,{receipt});
        };
        return;
      }
      writes.push(b); receipts=[{id:b.request,sid:b.sid,attempt:b.attempt,mode:b.mode,state:'accepted'}];
      return reply(data.id,{receipt:receipts[0]});
    }
    return reply(data.id,{dispatch:'first',selected:b.sid,children:branches,
      messages:b.sid?[{mid:b.before?'early':'latest',body:(b.before?'early ':'latest ')+b.sid+'\n'+('history\n').repeat(40),role:'task',stamp:1}]:[],
      before:b.before?null:5,receipts:receipts.filter(r=>r.sid===b.sid)});
  }
""")
        page = prefix+r"""
const writes=[];
let receipts=[],delayed=false,finish;
const branches=['a','b'].map(sid=>({sid,name:'<img> same '+sid,attempt:'one',root:'root',parent:'root',
    mode:'continuable',token:'token-'+sid,state:'running',activity:1,delivery:['steer','followup'],task:'long '.repeat(60)}));
async function run(){
  t.child_count=2;
  frame.src='panel.html';await until(()=>q('[data-children]'),'panel');
  for(const lang of ['zh-CN','en'])for(const width of [320,360,480,481,780,781,1080]){
    state.language=lang;frame.style.width=width+'px';push();
    const btn='.branch-tabs button:last-child';
    await until(()=>q(btn)?.textContent===(lang==='en'?'Subagents':'子代理'),'translated tab');
    q(btn).click();
    await until(()=>q('.branch-compose textarea'),'child editor');
    q('[data-child="0"]').click();
    await until(()=>q('.branch-target')?.textContent.includes('same a'),'first target');
    const fill=(value)=>{const el=q('.branch-compose textarea');el.value=value;el.dispatchEvent(new Event('input'))};
    fill('draft-A');
    const split=q('.branch-split'), h=q('.branch-list').offsetHeight;
    split.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown'}));
    check(q('.branch-list').offsetHeight>=h,'resize');
    const history=q('.branch-history');
    history.scrollTop=90;
    history.dispatchEvent(new Event('scroll'));
    q('[data-child="0"]').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown'}));
    // Clearing the stream can dispatch a scroll before the new target replies.
    history.dispatchEvent(new Event('scroll'));
    await until(()=>q('.branch-history')?.textContent.includes('latest b'),'keyboard child');
    check(!q('.branch-list img')&&!q('.branch-compose textarea').value,'no markup or crossed draft');
    q('[data-older]').click();
    await until(()=>q('.branch-history')?.textContent.includes('early b'),'history page');
    fill('send-B');
    const select=q('.branch-compose select');select.value='followup';select.dispatchEvent(new Event('change'));
    const send=q('.branch-compose button'), count=writes.length;
    send.scrollIntoView({block:'center',behavior:'instant'});
    const box=send.getBoundingClientRect();
    check(box.width>0&&box.left>=0&&box.right<=width+.5&&send.contains(doc().elementFromPoint(
        box.left+box.width/2,box.top+box.height/2)),'blocked at '+width);
    send.click();send.click();
    await until(()=>writes.length>count&&!q('.branch-compose textarea').value,'single send');
    check(writes.length===count+1&&writes[count].sid==='b'&&writes[count].token==='token-b'&&
      writes[count].mode==='followup'&&writes[count].message==='send-B','target mismatch');
    q('[data-child="0"]').click();
    await until(()=>q('.branch-compose textarea')?.value==='draft-A','draft restored');
    check(q('.branch-history').scrollTop===90,'restored independent scroll offset');
    delayed=true;
    const editor=()=>q('.branch-compose textarea');
    const choose=async (i,name)=>{
      q('[data-child="'+i+'"]').click();
      await until(()=>q('.branch-target').textContent.includes('same '+name)&&editor(),'switch '+name);
    };
    for(const accepted of [false,true]){
      finish=null;
      const sent=writes.length;
      q('.branch-compose button').click();
      await until(()=>finish&&editor().readOnly,'awaiting reply');
      await choose(1,'b');fill('separate draft');
      await choose(0,'a');
      check(editor().readOnly&&editor().value==='draft-A','pending editor');
      finish(accepted);
      await until(()=>!editor().readOnly,'receipt returned');
      check(editor().value===(accepted?'':'draft-A'),'stale editor after delayed response '+lang+' '+width);
      check(q('.branch-compose button').disabled===accepted&&writes.length===sent+1,'send availability');
      await choose(1,'b');
      check(editor().value==='separate draft','other draft overwritten');
      fill('');
      await choose(0,'a');
    }
    delayed=false;
    q('.branch-tabs button').click();
    check(q('.branch-pane').hidden,'parent restored');
  }
}
run().then(()=>document.body.dataset.result='passed',e=>document.body.dataset.result=String(e.stack));
</script>"""
        self.assertEqual(exercise_panel(PLUGIN/"ui/app.html",page),"passed")
