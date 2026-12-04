"""Checks for a Chinese first run, live English switching and the release ZIP's language contract."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_audit_panel import exercise_panel
from test_multitask_ui import chromium

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))
import followup_hook
import monitor_language as locale
import updates


class LanguageTests(unittest.TestCase):
    def test_global_preference_and_installer_override(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, CODEX_HOME=directory, LANG="en_US.UTF-8"):
            self.assertEqual(locale.preferred_language(), "zh-CN")
            locale.save_language("en")
            with locale.use_language("zh-CN"):
                self.assertEqual(locale.localize("无效的更新版本"), "无效的更新版本")
            self.assertEqual(locale.localize("无效的更新版本"), "Invalid update version")
            with self.assertRaises(ValueError):
                locale.save_language("auto")
            self.assertEqual(locale.preferred_language(), "en")
            receipt = followup_hook.terminal_notice("task", {"status": "completed", "executor": "dsh"}, Path("receipt.json"))
            self.assertIn("Monitor receipt for dispatch task: completed.", receipt["injectSteps"][0]["systemMessage"]["systemMessage"])

    def test_bilingual_release_body(self):
        notes = "## 简体中文\n- 中文摘要\n\n## English\n- English summary"
        self.assertEqual(updates.localized_highlights(notes), {"zh-CN": ["中文摘要"], "en": ["English summary"]})
        self.assertEqual(updates.localized_highlights("- 旧版中文摘要")["en"], [])
        self.assertEqual(updates.localized_highlights("- 中文摘要\n## English\n- English summary"),
                         {"zh-CN": ["中文摘要"], "en": ["English summary"]})

    @unittest.skipUnless(chromium(), "requires Chromium")
    def test_live_switch_and_reopen(self):
        self.assertEqual(exercise_panel(ROOT / "plugin/ui/app.html", PAGE), "passed")


PAGE = r'''<!doctype html><meta charset="utf-8"><body data-result="loading">
<iframe style="width:360px;height:700px;border:0"></iframe><script>
const frame = document.querySelector('iframe');
const doc = () => frame.contentDocument, q = selector => doc().querySelector(selector);
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(fn, label) {
  for(let i=0;i<220;i++){ if(fn()) return; await wait(20); } throw Error(label);
}
const check = (ok, label) => { if (!ok) throw Error(label); };
const raw = '查看日志';
const turn = {turn_id:'round',dispatch_id:'running-task',conversation_id:'chat',executor:'codex',
  status:'running',worker_running:true,started_ms:Date.now(),started_fmt:'10:00',
  prompt:raw,final_message:'',files:[],events:[{kind:'command',cmd:'echo '+raw,output:raw,exit_code:0,ts:'10:00'}]};
const state = {history_version:3,conversation_id:'chat',route_executor:'codex',codex_model_policy:'allow_override',
  executors:{codex:{available:true},dsh:{available:true}},sessions:[{session_id:'native',conversation_id:'chat',
  dispatch_ids:['running-task'],executor:'codex',status:'running',project:'项目',turns:[turn]}]};
let saved='zh-CN', writes=[], offer=false;
const post = data => frame.contentWindow.postMessage({jsonrpc:'2.0',...data}, location.origin);
const push = () => post({method:'ui/notifications/tool-result',params:{content:[],structuredContent:state}});
window.addEventListener('message',({source,data})=>{
  if(source!==frame.contentWindow || data.id==null)return;
  if(data.method==='ui/initialize')return post({id:data.id,result:{protocolVersion:data.params.protocolVersion,
    hostInfo:{name:'language-test',version:'1'},hostContext:{locale:'en-US'},hostCapabilities:{serverTools:{}}}});
  const name=data.params?.name, args=data.params?.arguments;
  const reply=result=>post({id:data.id,result:{content:[],structuredContent:result}});
  if(name==='get_codex_state')return reply({...state,language:saved});
  if(name==='set_monitor_language'){writes.push(name);saved=args.language;return reply({language:saved});}
  if(name==='check_monitor_update')return reply({installed_version:'2.4.0',...(offer?{available_version:'2.5.0',
    localized_highlights:{'zh-CN':['中文摘要'],en:['English summary']}}:{})});
  if(name==='list_codex_models')return reply({models:[]});
  if(name)writes.push(name);
});
async function change(lang){
  if(q('#language-btn').getBoundingClientRect().width)q('#language-btn').click();
  else {q('#more-btn').click();q('[data-target=language-btn]').click();}
  check(q('#language-dialog').open,'language menu did not open');
  const english=doc().documentElement.lang==='en';
  check(q('#language-title').textContent===(english?'Language':'语言'),'language heading');
  check(q('.language-close').getAttribute('aria-label')===(english?'Close':'关闭'),'close button label');
  check(q('.language-options [aria-pressed=true]').dataset.language===doc().documentElement.lang,'selected language');
  const dialog=q('#language-dialog');
  check(dialog.scrollWidth<=dialog.clientWidth&&dialog.getBoundingClientRect().right<=frame.clientWidth,'language picker overflow');
  q('[data-language="'+lang+'"]').click();
  await until(()=>doc().documentElement.lang===lang&&!q('#language-dialog').open,'language switch');
}
async function start(){
  frame.src='panel.html';
  await until(()=>q('textarea[data-editor]'),'running task');
  check(doc().documentElement.lang==='zh-CN'&&q('#choice-title').textContent==='这次任务派给谁？','English host changed first-use default');
  const draft=q('textarea[data-editor]');draft.value='中文草稿 · draft';
  draft.dispatchEvent(new frame.contentWindow.Event('input',{bubbles:true}));
  await change('en');
  check(q('textarea[data-editor]').value==='中文草稿 · draft','draft lost');
  check(q('#choice-title').textContent==='Who should run this task?'&&q('#chat-feed').textContent.includes(raw),'prompt or labels changed incorrectly');
  check(q('[data-pick=dsh]').getAttribute('aria-label')==='Send to DSH','accessible label');
  check(writes.join()==='set_monitor_language','changing language triggered a task action');
  state.pending_choice={dispatch_id:'next',prompt:raw};push();
  await until(()=>q('#first-choice').open,'picker');
  for(const b of q('#first-choice').querySelectorAll('button:not([hidden])')){
    const rect=b.getBoundingClientRect();if(rect.width)check(rect.left>=0&&rect.right<=361,'clipped first-dispatch action');
  }
  check(q('#choice-summary').textContent===raw,'prompt translated');
  q('#first-choice [data-open-language]').click();q('[data-language="en"]').click();
  delete state.pending_choice;push();
  await until(()=>!q('#first-choice').open,'close picker');
  offer=true;q('#more-btn').click();q('#menu-check-update').click();
  await until(()=>q('#release-dialog').open,'release dialog');
  check(q('#release-notes').textContent==='English summary','wrong release notes');
  q('#release-later').click();
  const reloaded=new Promise(resolve=>frame.addEventListener('load',resolve,{once:true}));
  frame.contentWindow.location.reload();
  await reloaded;
  await until(()=>q('textarea[data-editor]')&&doc().documentElement.lang==='en','persist after reload');
  await change('zh-CN');
  check(q('#choice-title').textContent==='这次任务派给谁？','switch back');
  frame.style.width='1000px';
  await until(()=>q('#language-btn').getBoundingClientRect().width>0,'wide language entry');
  await change('en');
  document.body.dataset.result='passed';
}
start().catch(e=>{document.body.dataset.result=e.message;});
</script>'''

