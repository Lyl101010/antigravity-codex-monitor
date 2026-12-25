"""Exercise real repositories with both worker routes. No user workspaces or accounts."""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from threading import Event
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

import test_defaults_and_inplace as fixtures
import dispatch_worker
import dispatch_workspace as ws
import routing


class ParallelWrites(unittest.TestCase):
    job = fixtures.DefaultsAndInPlaceTests.job
    plan = fixtures.DefaultsAndInPlaceTests.plan

    def setUp(self):
        fixtures.DefaultsAndInPlaceTests.setUp(self)
        profile = patch.dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root),
                             DSH_HOME=str(self.root / "dsh"))
        profile.start()
        self.addCleanup(profile.stop)
        routing.save_global_defaults(default_executor="codex", workspace_mode="auto")

    def send(self, did, executor, request, *, chat="room", cwd=None):
        routing.choose(chat, executor)
        return routing.prepare(chat, did, "edit", str(self.repo if cwd is None else cwd), workspace_mode=request)

    def stop(self, did):
        dispatch_worker.save(self.job(did), {}, "aborted")

    def test_matrix_both_executor_orders(self):
        original, isolated = "in-place", "worktree"
        cases = [
            ((original,), original, "codex", isolated, isolated),
            ((original,), "auto", "codex", isolated, isolated),
            ((original,), isolated, "codex", isolated, isolated),
            ((isolated,), isolated, "dsh", isolated, "independent"),
            ((isolated,), isolated, "codex", isolated, "independent"),
            ((original,), "auto", "dsh", original, original),
            ((original,isolated), original, "codex", isolated, "independent"),
            ((original,isolated), "auto", "codex", isolated, "independent"),
            ((original,isolated), isolated, "dsh", isolated, "independent"),
            ((original,isolated), "auto", "dsh", "auto", "independent"),
            ((original,isolated), "auto", "codex", original, original),
        ]
        for flip in (False, True):
            first, second = ("codex","dsh") if flip else ("dsh","codex")
            for n, (prior, policy, executor, request, expected) in enumerate(cases):
                chat = f"room-{int(flip)}-{n}"
                with self.subTest(flip=flip, case=n):
                    for i, mode in enumerate(prior):
                        self.send(chat+"-prior-"+str(i), first if i == 0 else second, mode, chat=chat)
                    routing.save_workspace_mode(chat, policy)
                    selected = executor if not flip else ("codex" if executor == "dsh" else "dsh")
                    receipt = self.send(chat, selected, request, chat=chat)
                    plan = self.plan(chat)
                    self.assertEqual(receipt["executor"], selected)
                    self.assertEqual(receipt["workspace"]["requested"], request)
                    self.assertEqual(receipt["workspace"]["actual"], original if expected == original else isolated)
                    self.assertEqual(bool(plan.parallel_source), expected == "independent")
                    self.assertEqual(len(receipt["workspace"]["shared_with"]), int(expected == original))
                    self.assertEqual(plan.committed_only, original in prior and expected != original)
                    with routing.connection(True) as db:
                        for did in [chat,*[chat+"-prior-"+str(i) for i in range(len(prior))]]:
                            row = db.execute("SELECT * FROM jobs WHERE id=?", (did,)).fetchone()
                            frozen = ws.WorkspacePlan.from_record(json.loads(row["trace"])["workspace_plan"])
                            self.assertEqual(routing.claim_job_resources(db, row, frozen), frozen)
                    for did in [chat,*[chat+"-prior-"+str(i) for i in range(len(prior))]]:
                        self.stop(did)

    def test_saved_in_place_shares_same_chat_without_per_job_override(self):
        child = self.repo / "sub"
        child.mkdir()
        routing.save_workspace_mode("room", "in-place")
        self.send("first", "dsh", None)
        second = self.send("second", "codex", None, cwd=child)["workspace"]
        self.assertIsNone(second["requested"])
        self.assertEqual(second["actual"], "in-place")
        self.assertEqual(second["shared_with"], ["first"])
        self.assertEqual(self.plan("second").directory, child)
        with routing.connection(True) as db:
            for did in ("first", "second"):
                job = db.execute("SELECT * FROM jobs WHERE id=?", (did,)).fetchone()
                plan = ws.WorkspacePlan.from_record(json.loads(job["trace"])["workspace_plan"])
                self.assertEqual(routing.claim_job_resources(db, job, plan), plan)
        self.assertEqual(self.send("auto", "dsh", "auto")["workspace"]["actual"], "worktree")
        routing.save_workspace_mode("other", "in-place")
        with self.assertRaises(routing.ResourceConflictError):
            self.send("foreign", "dsh", None, chat="other")

    def test_parallel_continuation_keeps_the_writer_and_checks_its_session(self):
        routing.save_workspace_mode('room','in-place')
        for first,second in [('codex','dsh'),('dsh','codex')]:
            self.send(first,first,None)
            self.send(second+'-busy',second,None)
            fixtures.DefaultsAndInPlaceTests.finish(self,first)
            did = first+'-reply'
            result = routing.continue_dispatch('room',first,did,'continue')
            self.assertEqual(result['workspace']['shared_with'],[second+'-busy'])
            self.assertEqual(self.plan(did).directory,self.repo)
            with routing.connection(True) as db:
                self.assertEqual(routing.claim_job_resources(db,self.job(did),self.plan(did)),self.plan(did))
            with self.assertRaises(routing.ResourceConflictError):
                routing.continue_dispatch('room',first,first+'-duplicate','same session')
            self.stop(did)
            self.stop(second+'-busy')

    def test_auto_writer_does_not_gain_permission_to_share_on_resume(self):
        self.send('auto-first','codex','auto')
        self.send('explicit','dsh','in-place')
        fixtures.DefaultsAndInPlaceTests.finish(self,'auto-first')
        with self.assertRaises(routing.ResourceConflictError):
            routing.continue_dispatch('room','auto-first','resume','continue')

    def test_one_off_in_place_uses_same_session_on_direct_resume(self):
        self.send('original','codex','in-place')
        self.send('writer','dsh','in-place')
        fixtures.DefaultsAndInPlaceTests.finish(self,'original')
        routing.choose('room','codex')
        reply = routing.prepare('room','reply','edit',str(self.repo),resume='native-original')
        self.assertEqual(reply['workspace']['shared_with'],['writer'])
        self.assertTrue(self.plan('reply').explicit_in_place)

    def test_three_writers_and_auto_snapshot_is_pinned(self):
        child = self.repo / "sub"
        child.mkdir()
        self.send("a", "dsh", None)
        self.send("b", "codex", "in-place", cwd=child)
        self.assertEqual(len(self.send("c","dsh","in-place")["workspace"]["shared_with"]), 2)
        self.stop("b")
        isolated = [self.send(name, executor, "auto") for name,executor in
                    (("tree","dsh"),("one","codex"),("two","dsh"))]
        self.assertEqual(len({item["workspace"]["directory"] for item in isolated}),3)
        before = ws.git(self.repo,"rev-parse","HEAD").stdout.decode().strip()
        (self.repo / "hello.txt").write_text("later",encoding="utf8")
        ws.git(self.repo,"commit","-am","later")
        for item in isolated:
            did = item["dispatch_id"]
            self.assertEqual(item["workspace"]["revision"],before)
            directory = ws.working_directory(self.job(did),plan=self.plan(did))
            self.assertEqual((directory/"hello.txt").read_text(),"hi\n")
            self.stop(did)
        with routing.connection() as db:
            self.assertEqual({r[0] for r in db.execute("SELECT dispatch_id FROM resource_leases")},{"a","c"})
        self.stop("a")
        self.stop("c")

    def test_source_waits_for_live_snapshot_and_can_reuse_slot(self):
        snapshot = self.send("worktree", "dsh", "worktree")
        later = self.send("direct", "codex", "in-place")
        self.assertEqual(later["workspace"]["waiting_for"], ["worktree"])
        copying, proceed, editing = Event(), Event(), Event()
        fn = ws.snapshot_patch
        def copy(*args, **kwargs):
            copying.set()
            self.assertTrue(proceed.wait(15))
            return fn(*args, **kwargs)

        def write(job,*args):
            if job["id"] == "direct":
                editing.set()
                (self.repo/"hello.txt").write_text("changed")
            else:
                self.assertEqual((Path(job["cwd"])/"hello.txt").read_text(),"hi\n")
            return "completed"

        with patch.object(dispatch_worker,"run_dsh",side_effect=write), \
                patch.object(dispatch_worker,"run_codex",side_effect=write), \
                patch.object(ws,"snapshot_patch",side_effect=copy), ThreadPoolExecutor(2) as pool:
            first=pool.submit(dispatch_worker.main,"worktree")
            self.assertTrue(copying.wait(15))
            second=pool.submit(dispatch_worker.main,"direct")
            self.assertFalse(editing.wait(.4))
            proceed.set()
            first.result()
            second.result()
        for did in ("worktree","direct"):
            row = self.job(did)
            self.assertEqual(row["status"],"completed",row["trace"])
        self.assertTrue(editing.is_set())
        reused = self.send("later","dsh","worktree")
        self.assertEqual(reused["workspace"]["directory"],snapshot["workspace"]["directory"])

    def activate(self, did):
        plan, created, job = self.plan(did), [], self.job(did)
        path = ws.working_directory(job, plan=plan, created=created)
        with routing.connection(True) as db:
            ws.finish_preparation(db, job, plan, created)
        return path

    def test_registered_workspaces_attempt_and_directory_identity(self):
        with patch("dsh_receipts.confirm"):
            routing.save_workspace_mode("room", "auto", external=True)
            routing.save_workspace_mode("blank", "auto", external=True)
        for did, mode, chat, cwd in (("main","in-place","room",self.repo), ("fixed","worktree","room",self.repo),
                                    ("extra","worktree","room",self.repo), ("scratch","worktree","blank","")):
            self.send(did,"dsh",mode,chat=chat,cwd=cwd)
        for did,kind in (("main",None),("fixed","worktree"),("extra","independent"),("scratch","temporary")):
            row = self.job(did)
            root = self.activate(did)
            path = root / "shared.txt"
            path.write_text(did)
            with routing.connection() as db:
                check=ws.deletion_workspace(db,row,path)
                self.assertEqual(check and check["kind"],kind)
                self.assertIsNone(ws.deletion_workspace(db,row,self.repo/"shared.txt"))
                self.assertIsNone(ws.deletion_workspace(db,dict(row,attempt_id="old"),path))
                self.assertIsNone(ws.deletion_workspace(db,row,root/".git"/"secret"))
                if kind:
                    self.assertTrue(root.is_relative_to(ws.external_root()))
                    self.assertIsNone(ws.deletion_workspace(db,self.job("main"),path))
        temp = root.with_name("replaced")
        root.rename(temp)
        root.mkdir()
        path.write_text("forged")
        with routing.connection() as db:
            self.assertIsNone(ws.deletion_workspace(db,self.job("scratch"),path))
        fixed=self.job("fixed")
        self.stop("fixed")
        with routing.connection() as db:
            self.assertIsNone(ws.deletion_workspace(db,fixed,Path(fixed["workspace_checkout"])/"shared.txt"))

    def test_migration_keeps_old_session_and_dirty_original(self):
        self.send("old", "dsh", "worktree")
        old = self.activate("old")
        (old/"hello.txt").write_text("staged and changed")
        ws.git(old,"add","hello.txt")
        (old/"hello.txt").write_text("current")
        (old/"new").write_text("new")
        dispatch_worker.save(self.job("old"),dict(workdir=str(old),session_id="old-native"),"completed")
        with patch("dsh_receipts.confirm",side_effect=ValueError("declined")):
            with self.assertRaisesRegex(ValueError,"declined"):
                routing.save_workspace_mode("room","auto",external=True,migrate="old")
        self.assertFalse(routing.context_state("room")["workspace_location"]["enabled"])
        with patch("dsh_receipts.confirm"):
            routing.save_workspace_mode("room", "auto", external=True, migrate="old")
        (self.repo/"hello.txt").write_text("other pending source edit")
        self.send("fresh","codex","worktree",cwd="")
        new = self.activate("fresh")
        self.assertNotEqual(new, old)
        for directory in (new,old):
            self.assertEqual((directory/"hello.txt").read_text(),"current")
            self.assertEqual((directory/"new").read_text(),"new")
        self.assertEqual(ws.git(old,"show",":hello.txt").stdout,b"staged and changed")
        self.assertEqual(json.loads(self.job("old")["trace"])["workdir"],str(old))

    def copy_source(self):
        self.send("old", "dsh", "worktree")
        old = self.activate("old")
        (old / "hello.txt").write_text("first snapshot")
        dispatch_worker.save(self.job("old"), dict(workdir=str(old), session_id="old-native"), "completed")
        return old, ws.checkout_path(ws.external_root(), "room", self.repo)

    def copy_again(self):
        with patch("dsh_receipts.confirm") as confirm:
            routing.save_workspace_mode("room", "auto", external=True, migrate="old")
        return confirm.call_args.args[0]

    def test_interrupted_first_external_checkout_uses_a_new_slot(self):
        with patch("dsh_receipts.confirm"):
            routing.save_workspace_mode("room","auto",external=True)
        self.send("lost","codex","worktree")
        plan=self.plan("lost")
        orphan=ws.working_directory(self.job("lost"),plan=plan,created=[])
        (orphan/"keep").write_text("user edits")
        dispatch_worker.save(self.job("lost"),dict(workspace_plan=plan.record()),"aborted")
        with self.assertRaises(ValueError):
            self.send("direct","codex","worktree",cwd=orphan)
        self.send("next","dsh","worktree")
        fresh=self.activate("next")
        self.assertNotEqual(orphan,fresh)
        self.assertFalse((fresh/"keep").exists())
        self.stop("next")
        with routing.connection(True) as db:
            routing.start_job(db,"lost","codex",retry=True)
        retry=self.activate("lost")
        self.assertNotIn(retry,[orphan,fresh])
        self.stop("lost")
        self.send("again","codex","worktree")
        self.assertEqual(self.activate("again"),fresh)
        self.assertEqual((orphan/"keep").read_text(),"user edits")

    def test_sqlite_failure_does_not_publish_a_checkout(self):
        old, orphan = self.copy_source()
        with routing.connection(True) as db:
            db.execute("""CREATE TRIGGER refuse_register BEFORE INSERT ON workspace_registry
                BEGIN SELECT RAISE(ABORT,'registration failed'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "registration failed"):
            self.copy_again()
        with routing.connection(True) as db:
            db.execute("DROP TRIGGER refuse_register")
            self.assertFalse(ws.external_enabled(db,"room"))
            self.assertTrue(ws.workspace_location(db,"room")["candidates"][0]["retry"])
        (orphan / "keep").write_text("do not discard")
        (old / "hello.txt").write_text("updated in source")
        with patch("dsh_receipts.confirm"):
            routing.save_workspace_mode("room","auto",external=True)
        with self.assertRaises(ValueError):
            ws.existing_speed_directory("room", orphan)
        for name, executor, cwd in [("codex-new","codex",self.repo), ("dsh-new","dsh",self.repo),
                                    ("direct","codex",orphan)]:
            with self.assertRaises(ValueError):
                self.send(name, executor, "worktree", cwd=cwd)
            self.assertIsNone(self.job(name))
        with patch("dsh_receipts.confirm", side_effect=ValueError("declined")), self.assertRaisesRegex(ValueError, "declined"):
            routing.save_workspace_mode("room","auto",external=True,migrate="old")
        self.assertIn(str(orphan), self.copy_again())
        self.send("fresh","codex","worktree")
        new = self.activate("fresh")
        self.assertNotIn(new, (old, orphan))
        self.assertEqual((new/"hello.txt").read_text(),"updated in source")
        self.assertFalse((new/"keep").exists())
        self.assertEqual((orphan/"keep").read_text(),"do not discard")
        self.assertEqual((orphan/"hello.txt").read_text(),"first snapshot")
        self.stop("fresh")
        self.assertEqual(ws.existing_speed_directory("room", self.repo, dict(
            dispatch_id="pending", mode="write", requested_workspace_mode="worktree", cwd=str(self.repo))), new)
        self.send("next","dsh","worktree")
        self.assertEqual(self.activate("next"), new)
        self.assertEqual(self.job("old")["workspace_checkout"], str(old))
        with self.assertRaises(ValueError):
            self.copy_again()

    def test_process_exit_after_move_allows_recopy_without_adoption(self):
        old, orphan = self.copy_source()
        # Leave both databases to recover by closing OS handles, not Python cleanup.
        code = """
import os, routing, dispatch_workspace, dsh_receipts
dsh_receipts.confirm = lambda *a, **kw: None
dispatch_workspace._register = lambda *a: os._exit(42)
routing.save_workspace_mode('room','auto',external=True,migrate='old')
"""
        env = dict(os.environ, PYTHONPATH=str(Path(ws.__file__).parent))
        proc = subprocess.run([sys.executable, "-B", "-c", code], cwd=self.root, env=env, timeout=45)
        self.assertEqual(proc.returncode,42)
        self.assertTrue(orphan.is_dir())
        with routing.connection() as db:
            self.assertTrue(db.execute("SELECT pending FROM workspace_copies").fetchone()[0])
            with self.assertRaises(ValueError):
                ws.check_external(db, orphan)
        (old/"hello.txt").write_text("after restart")
        self.copy_again()
        self.send("retry","codex","worktree")
        self.assertEqual((self.activate("retry")/"hello.txt").read_text(),"after restart")
        self.assertEqual((orphan/"hello.txt").read_text(),"first snapshot")

    def test_unregistered_checkout_from_previous_build_is_not_adopted(self):
        old, orphan = self.copy_source()
        orphan.parent.mkdir(parents=True)
        ws.create_checkout(old,orphan)
        (orphan/"only-in-copy").write_text("user edits")
        self.copy_again()
        self.send("fresh","dsh","worktree")
        new = self.activate("fresh")
        self.assertNotEqual(new, orphan)
        self.assertTrue((orphan/"only-in-copy").is_file())
        self.assertFalse((new/"only-in-copy").exists())

    def test_snapshot_rejects_late_uncoordinated_writer(self):
        self.send("snapshot","dsh","worktree")
        frozen = self.plan("snapshot")
        with routing.connection(True) as db:
            db.execute("""INSERT INTO jobs(id,conversation,prompt,cwd,mode,effort,resume,
                     executor,status,created,updated,started,attempt_id,trace)
                     VALUES('old','room','legacy',?,'write','low','','codex','running',1,1,1,'legacy',?)""",
                     (str(self.repo), json.dumps(dict(workdir=str(self.repo)))))
        with self.assertRaises(routing.ResourceConflictError) as blocked, routing.connection(True) as db:
            routing.claim_job_resources(db,self.job("snapshot"),frozen)
        self.assertEqual(blocked.exception.conflicts[0]["reason"],"unverified_snapshot")
        self.assertFalse(frozen.target.exists())

    def test_active_writer_rejects_empty_and_sparse_snapshots(self):
        empty = self.root/"empty"
        empty.mkdir()
        ws.git(empty,"init","-q")
        self.send("empty","codex","in-place",cwd=empty)
        with self.assertRaises(ValueError):
            self.send("new-empty","dsh","worktree",cwd=empty)
        self.assertIsNone(self.job("new-empty"))
        ws.git(self.repo,"sparse-checkout","init","--cone")
        self.send("sparse","dsh","in-place")
        with self.assertRaises(ValueError):
            self.send("new-sparse","codex","worktree")
        self.assertIsNone(self.job("new-sparse"))

    def test_fixed_exception_requires_local_confirmation_once(self):
        routing.save_workspace_mode("room","worktree")
        pending = self.send("first","codex","in-place")
        self.assertTrue(pending["workspace_confirmation"])
        with patch("dsh_receipts.confirm",side_effect=ValueError("declined")):
            with self.assertRaisesRegex(ValueError,"declined"):
                routing.choose("room","codex","first",panel_workspace="in-place")
        self.assertFalse(self.spawn.called)
        with patch("dsh_receipts.confirm") as confirm:
            for replay in (False,True):
                info = routing.choose("room","codex","first",panel_workspace="in-place")
                self.assertEqual(info["replayed"],replay)
                self.assertEqual(info["workspace"]["actual"],"in-place")
            confirm.assert_called_once()
        self.assertEqual(routing.context_state("room")["workspace_mode"],"worktree")
