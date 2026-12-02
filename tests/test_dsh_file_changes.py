"""DSH receipts, canonical file outcomes, and their projection into the monitor."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN))
from dispatch_worker import project_event


class DshFileChangesTests(unittest.TestCase):
    def setUp(self):
        self.trace = {"events": [], "session_id": "session-test", "workdir": str(PLUGIN)}

    def event(self, kind, **fields):
        return project_event(self.trace, dict(type=kind, **fields), 1000)

    def test_older_headless_receipts_and_failed_or_truncated_calls(self):
        def run(tool, args, output, **fields):
            self.event("tool_call", callId="test", tool=tool, input=args, **fields)
            self.event("tool_result", callId="test", result=output)
            return self.trace["events"][-1]["changes"]
        args = {"file_path": "one", "content": "first\n"}
        created = "<path>one</path>\n<type>file</type>\n<content>\nCreated file\n</content>"
        self.assertEqual(run("write", args, created), [{"path": "one", "kind": "add", "diff": "@@ -0,0 +1 @@\n+first"}])
        self.assertEqual(run("write", args, created, truncated=True)[0]["diff"], "")
        self.assertEqual(run("write", args, created.replace("Created", "Updated"))[0], {"path":"one","kind":"update","diff":""})
        self.assertEqual(run("apply_patch", {}, "Patch stopped after 1 of 2 operations.\nCompleted:\nA one\nFailed:\n- two"),
                         [{"path": "one", "kind": "write", "diff": ""}])
        self.event("tool_call", callId="fail", tool="write", input=args)
        self.event("tool_result", callId="fail", result="denied", status="error")
        self.assertEqual(self.trace["events"][-1]["phase"], "error")
        self.assertEqual(len(self.trace["files"]), 4)

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_canonical_outcomes_precede_receipts_and_preserve_only_published_files(self):
        script = """
import { pathToFileURL } from 'node:url';
const { apply } = await import(pathToFileURL(process.argv[1]));
const hooks = {};
apply({on: (name, listener) => { hooks[name] = listener; }});
const agent = { id: 'session-test', session: { header: {} } };
const token = Symbol('patch');
const exec = {name:'apply_patch', agent, token};
for (const [path, kind] of [['new.txt','createIfAbsent'], ['existing.txt','replaceIfVersion']]) {
  const intent = {kind};
  const returned = await hooks['fs/write-intent']({displayPath:path},exec,async () => intent);
  if (returned !== intent) throw new Error('filesystem policy changed');
}
function send(callId, name, value, overrides={}) {
  hooks['tools/result']({callId, name, agent, token, ...overrides}, {isError:false, value});
}
send('patch', 'apply_patch', {operations:[
  {kind:'add',path:'new.txt',status:'completed',changes:[{path:'new.txt',before:null,after:'created\\n'}]},
  {kind:'update',status:'completed',changes:[{path:'updated.txt',before:'old\\n',after:'new\\n'}]},
  {kind:'move',status:'completed',changes:[
    {path:'to.txt',before:'existing\\n',after:'move\\n'}, {path:'from.txt',before:'old',after:null}]},
  {kind:'move',status:'failed',changes:[{path:'published.txt',before:'x',after:'y'}]},
  {kind:'add',path:'existing.txt',status:'completed',changes:[{path:'existing.txt',before:null,after:'replacement'}]},
  {kind:'add',path:'ambiguous.txt',status:'completed',changes:[{path:'ambiguous.txt',before:null,after:'replacement'}]},
  {kind:'update',status:'skipped'}, {kind:'add',status:'unknown'}
]});
send('overwrite', 'write', {path:'new.txt', operation:'update', before:'small\\n', after:'observed\\n'});
send('large', 'write', {path:'large', operation:'update', before:'x'.repeat(100_000), after:'y'});
send('unknown-basis', 'write', {path:'unknown', operation:'update', before:null, after:'new'});
send('child', 'write', {path:'hidden', operation:'create', before:null, after:'hidden'},
  {agent:{id:'sub', session:{header:{origin:'subagent'}}}});
"""
        result = subprocess.run(["node", "--input-type=module", "-e", script, str(PLUGIN / "scripts/dsh-file-changes.mjs")],
                                check=True, capture_output=True, text=True, encoding="utf-8")
        outcomes = list(map(json.loads, result.stdout.splitlines()))
        self.assertEqual([r["callId"] for r in outcomes], ["patch", "overwrite", "large", "unknown-basis"])
        self.assertNotIn("before", outcomes[2]["changes"][0])
        for row in outcomes:
            self.event("tool_call", callId=row["callId"], tool="apply_patch" if row["callId"] == "patch" else "write",
                       input={"file_path": "misleading"}, truncated=True)
        # Results can interleave between different simultaneous calls.
        for row in reversed(outcomes):
            project_event(self.trace, row, 2000)
        self.event("monitor_file_changes", callId="patch", sessionId="another-session", changes=[])
        for row in outcomes:
            self.event("tool_result", callId=row["callId"], status="completed", result="ok")
        patches = [e["changes"] for e in self.trace["events"] if e["kind"] == "file_change"]
        self.assertEqual([(c["path"], c["kind"]) for c in patches[0]],
                         [("new.txt","add"), ("updated.txt","update"), ("to.txt","update"), ("from.txt","delete"),
                          ("published.txt","update"), ("existing.txt","update"), ("ambiguous.txt","write")])
        self.assertEqual([c["diff"] for c in patches[0][-2:]], ["", ""])
        self.assertIn("+created", patches[0][0]["diff"])
        self.assertIn("-old", patches[0][1]["diff"])
        self.assertIn("-small\n+observed", patches[1][0]["diff"])
        self.assertEqual([p[0]["diff"] for p in patches[2:]], ["", ""])
        self.assertFalse(self.trace["pending_files"])


if __name__ == "__main__":
    unittest.main()
