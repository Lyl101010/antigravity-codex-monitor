"""Exercise the panel-only approval flow against the actual built UI."""
from pathlib import Path
import unittest

from test_audit_panel import PAGE, chromium, exercise_panel


@unittest.skipUnless(chromium(),"requires Chromium")
class ApprovalUi(unittest.TestCase):
    def test_delegate_take_over_revoke(self):
        self.maxDiff=None
        prefix = PAGE.split("async function run(){",1)[0].replace('  const name=data.params?.name;',r"""
  const name=data.params?.name;
  if(name==='control_dsh_approvals'){
    const a=data.params.arguments.data;
    writes.push(a);
    if(a.action==='grant') grants=[{id:'g1',revision:1,sid:a.sid,status:'active',scope:'session',
        expires:Date.now()+60000,directory:'/reports/'+'long-folder-'.repeat(60),remaining:3,max_bytes:a.max_bytes}];
    if(a.action==='revoke')grants=[];
    if(a.action==='take')pending=[];
    return reply(data.id,{sessions:['session-x'],grants,pending,audit:[{stamp:Date.now(),event:'file',
              detail:'<b>not markup</b>',grant_id:'g1',qid:'q'}]});
  }
""")
        page = prefix+r"""
let writes=[],pending=[],grants=[];
async function run(){
  first.executor=t.executor=state.route_executor='dsh';
  frame.src='panel.html';
  await until(()=>q('#chat-feed .round-pair'),'initial panel');
  const button=s=>'[data-approval="'+s+'"]';
  const hit=async s=>{
    await until(()=>q(s)&&!q(s).disabled&&!q(s).closest('[inert]')&&q(s).getClientRects().length,'missing '+s);
    const el=q(s);
    el.scrollIntoView({block:'center',behavior:'instant'});
    const r=el.getBoundingClientRect();
    check(r.width>0&&r.left>=0&&r.right<=frame.clientWidth+.5&&el.contains(doc().elementFromPoint(r.left+r.width/2,r.top+r.height/2)),
          'blocked '+s+' '+frame.clientWidth+' '+JSON.stringify(r));
    el.click();
  };
  for(const language of ['zh-CN','en'])for(const width of [320,330,331,360,480,481,780,781,1080]){
    frame.style.width=width+'px';frame.style.height=width===320?'365px':'590px';
    state.language=language; push(); await wait(90);
    await until(()=>doc().documentElement.lang===language&&q('#approval-entry span')?.textContent===(language==='en'?'DSH approvals':'DSH 审批'),'language');
    pending=[{qid:'q',attempt:'try',sid:'session-x',deadline:Date.now()+60000,action:'report'}];
    await hit('#more-btn');await hit('#approval-entry');
    await wait(80);check(q('#approval-form'),'opening '+language+' '+width+' '+writes.length+' '+q('#approval-dialog').outerHTML.slice(0,350));
    check(q(button('grant')).disabled,'opt in required');
    await hit(button('take'));
    await until(()=>!q(button('take')),'take over');
    check(writes.at(-1).qid==='q'&&writes.at(-1).attempt==='try','identity');
    await wait(50);check(q('#approval-dialog').open&&q('#approval-operation')?.getClientRects().length,'closed '+language+' '+width+' '+q('#approval-dialog').outerHTML.slice(0,330));
    q('#approval-sid').value='session-x';
    await hit('#approval-operation');
    q('#approval-count').value='3';
    await hit(button('grant'));
    await until(()=>q(button('revoke')),'created');
    check(writes.at(-1).sid==='session-x'&&writes.at(-1).count===3,'scope');
    check(q('#approval-content').scrollWidth<=q('#approval-content').clientWidth+1,'overflow '+width);
    await hit(button('filter'));await until(()=>writes.at(-1).filter_grant==='g1','filter');
    check(!q('#approval-content details b'),'escaped');
    await hit(button('revoke'));
    await until(()=>!q(button('revoke')),'revoked');
    check(writes.at(-1).id==='g1'&&writes.at(-1).revision===1,'revision');
    await hit(button('close'));await wait(35);
    check(!q('#approval-dialog').open,'dialog closed');
  }
}
run().then(()=>document.body.dataset.result='passed',e=>document.body.dataset.result=String(e.stack));
</script>"""
        for theme in ("light","dark"):
            with self.subTest(theme=theme):
                self.assertEqual(exercise_panel(Path(__file__).resolve().parents[1]/'plugin/ui/app.html',
                    page.replace("theme:'light'","theme:'"+theme+"'")), "passed")
