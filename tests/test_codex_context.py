"""Codex context measurements across live events, history and panel updates."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))

import codex_context
import dashboard_server as dashboard
from test_audit_panel import PAGE, exercise_panel
from test_multitask_ui import chromium


class ContextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "rollout.jsonl"
        self.tick = 0

    def append(self, kind=None, **payload):
        self.tick += 1
        if kind:
            payload["type"] = kind
        data = dict(type="event_msg" if kind else "compacted", timestamp=f"2026-12-12T10:00:{self.tick:02}Z",
                    payload=payload)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(data) + "\n")

    def snapshot(self, **kwargs):
        return dashboard.parse_rollout(str(self.path), **kwargs)[-1].get("codex_context", {})

    def test_uses_last_request_and_preserves_post_compaction_measurement(self):
        self.append("task_started", turn_id="one", model_context_window=258400)
        self.append("token_count", info=dict(last_token_usage=dict(total_tokens=244396),
                                             total_token_usage=dict(total_tokens=3938999)))
        self.assertEqual(self.snapshot()["used"], 244396)
        self.assertEqual(self.snapshot()["window"], 258400)
        self.append(replacement_history=[])
        self.assertNotIn("used", self.snapshot())
        self.append("token_count", info=dict(last_token_usage=dict(total_tokens=34482), model_context_window=258400))
        self.append("item_completed", turn_id="one", item=dict(type="ContextCompaction", id="first"))
        self.append("token_count", info=None)
        for options in ({}, {"summary_only": True}, {"preview": True}):
            context = self.snapshot(**options)
            self.assertEqual((context["compactions"], context["used"]), (1, 34482))
        self.append("item_started", turn_id="one", item=dict(type="ContextCompaction", id="second"))
        self.assertTrue(self.snapshot()["compacting"])
        self.append("item_completed", turn_id="one", item=dict(type="ContextCompaction", id="second"))
        self.assertNotIn("used", self.snapshot())
        self.assertEqual(self.snapshot()["compactions"], 2)
        self.append("token_count", info=dict(last_token_usage=dict(input_tokens=50, output_tokens=2),
                                             model_context_window=200))
        self.assertEqual(self.snapshot()["used"], 52)
        self.assertEqual(self.snapshot()["window"], 200)

    def test_missing_window_and_session_total_do_not_produce_a_percentage(self):
        self.append("task_started", turn_id="one")
        self.append("token_count", info=dict(total_token_usage=dict(total_tokens=500000), model_context_window=100))
        self.assertNotIn("used", self.snapshot())
        for window in (None, 0, -10, True, "100"):
            self.append("token_count", info=dict(last_token_usage=dict(total_tokens=10), model_context_window=window))
            self.assertNotIn("used", self.snapshot())
        self.append("token_count", info=dict(last_token_usage=dict(total_tokens=80), model_context_window=100))
        self.assertEqual(self.snapshot()["used"], 80)
        self.append("task_started", turn_id="two")
        self.assertEqual(self.snapshot(), {})

    def test_merge_keeps_newer_reading_and_current_compaction(self):
        turn = {"codex_context": dict(window=100, used=85, updated_ms=100)}
        trace = {"codex_context": dict(window=100, used=60, updated_ms=80)}
        codex_context.merge_snapshot(turn, trace)
        self.assertEqual(turn["codex_context"]["used"], 85)
        codex_context.compaction(trace, "started", 101, "id")
        codex_context.merge_snapshot(turn, trace)
        self.assertTrue(turn["codex_context"]["compacting"])
        self.assertNotIn("used", turn["codex_context"])


@unittest.skipUnless(chromium(), "requires Chromium")
class ContextPanelTests(unittest.TestCase):
    def test_context_updates_and_disclosure_in_both_languages(self):
        host = PAGE.split("async function run(){", 1)[0]
        self.assertEqual(exercise_panel(ROOT / "plugin/ui/app.html", host + CONTEXT_PAGE), "passed")


CONTEXT_PAGE = r"""async function run(){
  frame.src='panel.html';
  await until(()=>q('#chat-feed .round-pair'),'initial panel');
  const bar=q('#codex-context'), summary=bar.querySelector('summary'), meter=bar.querySelector('meter');
  const value=()=>bar.querySelector('strong').textContent;
  const set=ctx=>{t.codex_context=ctx;push()};
  check(bar.hidden,'missing context');
  for (const width of [300,320,360,420,421,780,781,1200]) {
    frame.style.width=width+'px';
    for (const language of ['zh-CN','en']) {
      const en=language==='en', label=width+' '+language;
      state.language=language;
      doc().documentElement.dataset.theme=en?'dark':'light';
      set({used:102774,window:258400,updated_ms:Date.now()});
      await until(()=>!bar.hidden && value()==='39.8%' && doc().documentElement.lang===language,label);
      check(summary.textContent.includes(en?'Context':'上下文'), 'label '+label);
      const bounds=summary.getBoundingClientRect();
      check(bounds.height>0 && bounds.left>=0 && bounds.right<=width && summary.scrollWidth<=summary.clientWidth+1,
        'summary overflow '+label);
      check(doc().elementFromPoint(bounds.left+bounds.width/2,bounds.top+bounds.height/2)?.closest('summary')===summary,
        'summary covered '+label);
      summary.click();
      check(bar.open && bar.innerText.includes('155,626') && bar.innerText.includes('258,400'),'remaining '+label);
      set({used:700,window:1000});
      await until(()=>bar.dataset.tone==='warn' && value()==='70%', 'warning '+label);
      set({used:850,window:1000});
      await until(()=>bar.dataset.tone==='high' && value()==='85%', 'high '+label);
      check(bar.open && bar.innerText.includes(en?'Consider compacting':'建议压缩'),'hint '+label);
      check(summary.scrollWidth<=summary.clientWidth+1 && bar.scrollWidth<=bar.clientWidth+1,'warning overflow '+label);
      set({compacting:true,window:1000});
      await until(()=>meter.hidden && value()===(en?'Compacting…':'正在压缩…'),'compacting '+label);
      check(!bar.innerText.includes('85%'), 'old reading '+label);
      set({used:200,window:1000,compactions:1});
      await until(()=>!meter.hidden && meter.value===20 && bar.dataset.tone==='normal','refreshed '+label);
      check(bar.innerText.includes(en?'Compacted ×1':'已压缩 1 次'),'compaction count '+label);
      summary.click();
      check(!bar.open,'close '+label);
    }
  }
  set({used:101,window:100});
  await until(()=>meter.value===100,'over capacity');
  set({used:0,window:100});
  await until(()=>value()==='0%' && !bar.hidden,'zero usage');
  t.executor='dsh';push();
  await until(()=>bar.hidden,'DSH cannot inherit Codex window');
  t.executor='codex'; t.tokens={scope:'session',total:90000};set({window:100});
  await wait(100);check(bar.hidden,'cumulative usage as context');
}
run().then(()=>document.body.dataset.result='passed',e=>document.body.dataset.result=String(e.stack));
</script>"""
