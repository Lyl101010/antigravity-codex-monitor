"""Grant renewal, ceilings, protected file operations and live workspace proofs."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import unittest
from unittest.mock import patch
import uuid

import test_issue99
from native_approvals import registered_workspace, accept_event, answer_event
import dsh_approvals as a
import dsh_receipts
import report_writer
import routing


class FileDelegation(unittest.TestCase):
    setUp = test_issue99.Approvals.setUp
    ask = test_issue99.Approvals.ask
    propose = test_issue99.Approvals.propose
    row = test_issue99.Approvals.row
    file_call = test_issue99.Approvals.file_call

    def grant(self, **kwargs):
        data = dict(action="grant",scope="session",sid="session-A",operations=['create_text_report'],
                    count='unlimited',max_bytes='unlimited',hours=24,extensions=['.csv'])
        data.update(kwargs)
        with patch.object(a,'select_directory',return_value=str(self.root)) as picker,patch.object(dsh_receipts,'confirm'):
            result = a.control("room",data)['grants'][0]
            if data['operations']==['delete']:
                picker.assert_not_called()
                self.assertFalse(result['directory'])
            return result

    def test_deadlines_use_the_first_valid_expiry(self):
        stamp = routing.now_ms()
        one = stamp+3600000
        self.assertEqual(a.expiry(dict(hours=1),stamp),one)
        self.assertEqual(a.expiry(dict(hours=48,expires_at=one),stamp),one)
        local = datetime.fromtimestamp(one/1000).isoformat(timespec="minutes")
        self.assertEqual(a.expiry(dict(expires_at=one,local_time=local),stamp),one)
        for data in [{},dict(hours=0),dict(hours=True),dict(minutes=-1),dict(expires_at=stamp),
                     dict(hours=24,expires_at=stamp-1),dict(expires_at=one,local_time="2026-03-08T02:30")]:
            with self.assertRaises(ValueError):
                a.expiry(data,stamp)

    def test_stale_window_pause_edit_and_revoke(self):
        g=self.grant()
        self.ask()
        vote=accept_event("room")
        answer_event(vote,"allow")
        new=self.grant(action='edit',id=g['id'],revision=g['revision'],count=101,hours=48)
        a.consider(self.qid)
        self.assertIsNone(self.row()['choice'])
        self.assertIsNone(self.row()['nonce'])
        self.assertNotEqual(g['id'],new['id'])
        self.assertEqual(new['remaining'],101)
        with self.assertRaises(ValueError):
            self.grant(action='edit',id=g['id'],revision=g['revision'])
        paused=a.control('room',dict(action='pause',id=new['id'],revision=new['revision']))['grants'][0]
        resumed=self.grant(action='edit',id=paused['id'],revision=paused['revision'])
        self.assertEqual(resumed['status'],'active')
        with routing.connection(True) as db:
            db.execute("UPDATE dsh_grants SET remaining=0,expires=1 WHERE id=?",(resumed['id'],))
        self.assertIsNone(self.ask()['nonce'])
        renewed=self.grant(action='edit',id=resumed['id'],revision=resumed['revision'])
        self.assertEqual(renewed['remaining'],-1)
        a.control('room',dict(action='revoke',id=renewed['id'],revision=renewed['revision']))
        with self.assertRaises(ValueError):
            self.grant(action='edit',id=renewed['id'],revision=renewed['revision'])

    def test_full_access_requires_independent_request_ceiling_and_actual_permission(self):
        def offer(*, controlled=True, permission='danger-full-access', policy='never'):
            with routing.connection(True) as db:
                db.execute("UPDATE jobs SET trace=?",(json.dumps(dict(dsh_permission=permission,dsh_approval_policy=policy)),))
            self.qid=str(uuid.uuid4())
            report=dict(directory=str(self.root),filename='report.txt',text='abc',bytes=3,
                        digest=hashlib.sha256(b'abc').hexdigest())
            native=dict(native_id=self.qid,tool='create_text_report',call_id=self.qid,controlled=controlled,
                        policy=policy,sandbox='danger-full-access',report=report,expires=routing.now_ms()+300000)
            req=dict(question_id=self.qid,attempt_id='try',session_id='session-A',approval=True,native=native,
                     questions=[dict(id='decision',question='Create?',options=[dict(label=x) for x in a.LABELS.values()])])
            a.register(self.job,req)
            return self.row()['nonce']
        with patch.dict(os.environ,ANTIGRAVITY_MONITOR_WRITE_SANDBOX='full-access'):
            self.grant()
            self.assertIsNone(offer())
            self.grant(ceiling='danger-full-access')
            self.assertIsNone(offer(controlled=False))
            self.assertIsNone(offer(permission='workspace-write'))
            self.assertIsNone(offer(permission='read-only'))
            self.assertIsNone(offer(policy='unknown'))
            self.assertTrue(offer())
            with routing.connection(True) as db:
                db.execute("UPDATE jobs SET trace=json_set(trace,'$.owner_revision',2)")
            a.consider(self.qid)
            self.assertIsNone(self.row()['nonce'])
        with patch.dict(os.environ,ANTIGRAVITY_MONITOR_WRITE_SANDBOX='workspace-write'):
            self.assertIsNone(offer())

    def test_native_withdrawal_before_commit(self):
        self.grant()
        self.ask()
        self.propose()
        a.native_decision(self.qid,'allowed-once')
        states=iter([True,False])
        result=a.consume(self.qid,self.report,self.request,current_request=lambda:next(states))
        self.assertIn('unconfirmed',result)
        self.assertFalse(list(self.root.iterdir()))
        self.assertNotIn("Created",a.consume(self.qid,self.report,self.request))

    def test_audit_failure_before_and_after_publication(self):
        for at in ("consume", "committed"):
            self.grant()
            self.ask(name=at+".md", text="audit test")
            self.propose()
            a.native_decision(self.qid, "allowed-once")
            with routing.connection(True) as db:
                db.execute(f"CREATE TRIGGER block_audit BEFORE INSERT ON dsh_audit WHEN NEW.event='{at}' "
                           "BEGIN SELECT RAISE(ABORT,'audit unavailable'); END")
            with self.assertRaises(sqlite3.DatabaseError):
                a.consume(self.qid, self.report, self.request)
            with routing.connection(True) as db:
                db.execute("DROP TRIGGER block_audit")
            path = self.root / (at+".md")
            if at == "consume":
                self.assertFalse(path.exists())
                self.assertFalse(self.row()["consumed"])
            else:
                self.assertEqual(path.read_text(encoding="utf8"), "audit test")
                self.assertTrue(self.row()["consumed"])
                self.assertEqual(self.row()["result"], "unknown")
                self.assertIn("No write authorized", a.consume(self.qid, self.report, self.request))
                self.assertEqual(self.row()["result"], "unknown")

    def test_101st_vote_and_large_text(self):
        self.grant()
        for n in range(101):
            row=self.ask(name='report-%d.md'%n,text='界' * (70000 if n==100 else 1))
            self.assertTrue(row['nonce'])
            vote=dict(nonce=row['nonce'],decision='allow',reason='scoped')
            with routing.connection(True) as db:
                db.execute("UPDATE dsh_decisions SET event_id=? WHERE qid=?",(self.qid,self.qid))
                db.execute("INSERT INTO event_confirmations VALUES(?,?)",(self.qid,'job'))
                db.execute("INSERT INTO dsh_proposals VALUES(?,?,?)",(self.qid,a.vote_key(vote),routing.now_ms()))
            with patch.object(a,'host_answer',return_value=vote):
                a.consider(self.qid)
            self.assertEqual(self.row()['actor'],'agent')
        self.assertEqual(a.approval_status()['remaining'],-1)
        a.native_decision(self.qid,'allowed-once')
        self.assertIn("Created",a.consume(self.qid,self.report,self.request))
        self.assertEqual((self.root/'report-100.md').read_text(encoding='utf8'),'界'*70000)

    def test_large_edits_short_write_and_identity(self):
        self.grant(operations=['create','replace','edit'])
        text='大'*90000
        path=self.root/'metrics.csv'
        for tool,args in [('write',dict(content=text)),('edit',dict(old_string='大',new_string='🌿',replace_all=True)),
                          ('write',dict(content='Z'*100000))]:
            plan=self.file_call(tool,**args)
            report_writer.apply_file(plan,report_writer.describe_file(plan))
            self.assertEqual(path.read_text(encoding='utf8'),plan['text'])
        plan=self.file_call(content='new')
        with patch.object(report_writer.os,'fsync',side_effect=OSError('disk full')),self.assertRaises(OSError):
            report_writer.apply_file(plan,report_writer.describe_file(plan))
        self.assertEqual(path.read_bytes(),b'Z'*100000)
        self.assertEqual(list(self.root.iterdir()),[path])
        path.rename(self.root/'old.csv')
        path.write_bytes(b'Z'*100000)
        with self.assertRaises(ValueError):
            report_writer.apply_file(plan,report_writer.describe_file(plan))
        self.assertEqual(path.read_bytes(),b'Z'*100000)

    def test_protected_paths_and_hardlinks(self):
        for folder in [self.home,self.cwd,self.home/'.dsh'/'a',self.home/'.gemini'/'antigravity',
                       self.home/'codex'/'nested',self.root/'.git'/'objects',Path(a.__file__).resolve().parent]:
            folder.mkdir(parents=True,exist_ok=True)
            with self.assertRaises(ValueError):
                report_writer.identity(str(folder))
        with patch.dict(os.environ,DSH_HOME=str(self.root/'custom'/'runtime')):
            with self.assertRaises(ValueError):
                report_writer.identity(str(self.root))
        self.grant(operations=['create','edit','replace'])
        with self.assertRaises(ValueError):
            self.file_call(filename='credentials.json',content='a')
        path=self.root/'metrics.csv'
        path.write_text('original')
        os.link(path,self.root/'second.csv')
        with self.assertRaises(ValueError):
            self.file_call(content='changed')
        self.assertEqual(path.read_text(),'original')
        if os.name!='nt':
            (self.root/'alias').symlink_to(self.cwd,target_is_directory=True)
            with self.assertRaises(ValueError):
                report_writer.identity(str(self.root/'alias'))

    def test_locked_file_and_publication_failure_leave_original_intact(self):
        self.grant(operations=['replace'])
        path=self.root/'metrics.csv'
        path.write_bytes(b'untouched')
        plan=self.file_call(content='replacement')
        expected=report_writer.describe_file(plan)
        with report_writer.anchored(self.root,expected['root_id']) as opener:
            with os.fdopen(opener(path.name,True,False),'rb') as held:
                if os.name!='nt':
                    import fcntl
                    fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaises(OSError):
                    report_writer.apply_file(plan,expected)
        original=report_writer.move_handle
        def interrupt(opener,folder,handle,source,target):
            if source.endswith('.part'):
                raise OSError('temporary publication failure')
            return original(opener,folder,handle,source,target)
        with patch.object(report_writer,'move_handle',side_effect=interrupt),self.assertRaises(OSError):
            report_writer.apply_file(plan,expected)
        self.assertEqual(path.read_bytes(),b'untouched')
        self.assertEqual(list(self.root.iterdir()),[path])

    def test_unsupported_and_unregistered_operations(self):
        self.grant(operations=['delete'])
        (self.root/'metrics.csv').write_text('keep')
        for extra in ({},dict(recursive=True),dict(justification='yes'),dict(sandbox_permissions='danger-full-access')):
            with self.assertRaises(ValueError):
                self.file_call('delete_dispatch_file',**extra)
        for action in ['network','shell','delete_directory']:
            with self.assertRaises(ValueError):
                self.grant(operations=[action])
        self.assertEqual((self.root/'metrics.csv').read_text(),'keep')

    def delete_offer(self):
        self.grant(operations=['delete'])
        plan=self.file_call('delete_dispatch_file')
        self.qid=str(uuid.uuid4())
        meta=report_writer.describe_file(plan)
        native=dict(native_id=self.qid,call_id=plan['call_id'],policy='ask',sandbox='workspace-write',
                    tool=plan['tool'],report=meta,expires=routing.now_ms()+300000)
        req=dict(question_id=self.qid,session_id='session-A',attempt_id='try',native=native,approval=True,
                 questions=[dict(id='decision',question='Delete?',options=[dict(label=x) for x in a.LABELS.values()])])
        a.register(self.job,req,plan)
        self.assertTrue(self.row()['nonce'])
        self.propose()
        a.native_decision(self.qid,'allowed-once')
        self.request=dict(call_id=plan['call_id'],native_id=self.qid,**meta)
        return plan

    def remove_restore(self, kind):
        target=self.root/'metrics.csv'
        target.write_bytes(b'original')
        plan=self.delete_offer()
        self.assertEqual(plan['workspace']['kind'],kind)
        self.assertIn("Verified",a.consume(self.qid,plan,self.request))
        self.assertFalse(target.exists())
        self.assertNotIn("Verified",a.consume(self.qid,plan,self.request))
        with patch.object(dsh_receipts,'confirm'):
            target.write_bytes(b'new')
            with self.assertRaises(FileExistsError):
                a.control('room',dict(action='restore',qid=self.qid))
            self.assertEqual(target.read_bytes(),b'new')
            target.unlink()
            with self.assertRaises(ValueError):
                a.control('other',dict(action='restore',qid=self.qid))
            a.control('room',dict(action='restore',qid=self.qid))
            self.assertEqual(target.read_bytes(),b'original')
            with self.assertRaises(ValueError):
                a.control('room',dict(action='restore',qid=self.qid))

    def test_temporary_deletion_restore(self):
        self.root=registered_workspace('job')
        self.remove_restore('temporary')

    def test_binary_deletion_uses_registration_for_mixed_grants(self):
        registered=registered_workspace('job')
        self.grant(operations=['create','delete'],extensions=['.bin'])
        self.root=registered/'output'
        self.root.mkdir()
        target=self.root/'result.bin'
        original=b'\0\xff'*200000
        target.write_bytes(original)
        self.assertIsNone(self.file_call(filename=target.name,content='update'))
        plan=self.file_call('delete_dispatch_file',target.name)
        self.assertEqual(plan['workspace']['root'],str(registered))
        self.assertEqual(plan['bytes'],len(original))
        self.assertNotIn('before',plan)
        desc=report_writer.describe_file(plan)
        report_writer.apply_file(plan,desc)
        self.assertFalse(target.exists())
        report_writer.restore(desc)
        self.assertEqual(target.read_bytes(),original)

    def test_workspace_registration_change_before_delete(self):
        self.root=registered_workspace('job')
        path=self.root/'metrics.csv'
        path.write_text('stay')
        plan=self.delete_offer()
        with routing.connection(True) as db:
            db.execute('UPDATE workspace_runs SET generation=NULL')
        self.assertNotIn("Verified",a.consume(self.qid,plan,self.request))
        self.assertEqual(path.read_text(),'stay')

    def test_two_worktrees_and_source(self):
        def git(*args):
            subprocess.run(['git','-C',str(self.cwd),*args],check=True,capture_output=True)
        git('init')
        (self.cwd/'metrics.csv').write_text('base')
        git('add','metrics.csv')
        git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-m','initial')
        with routing.connection(True) as db:
            db.execute("""INSERT INTO jobs(id,conversation,executor,mode,status,attempt_id,cwd,native_session_id,
                       prompt,effort,resume,created,started,updated)
                       VALUES ('peer','room','dsh','write','running','peer',?,'session-B','test','high','',2,2,2)""",
                       (str(self.cwd),))
        peer=registered_workspace('peer',self.cwd)
        self.root=registered_workspace('job',self.cwd)
        self.remove_restore('independent')
        for folder in [peer,self.cwd]:
            self.assertEqual((folder/'metrics.csv').read_text(),'base')

    def test_fixed_worktree(self):
        def git(*args):
            subprocess.run(['git','-C',str(self.cwd),*args],check=True,capture_output=True)
        git('init')
        git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','--allow-empty','-m','initial')
        self.root=registered_workspace('job',self.cwd)
        self.remove_restore('worktree')

    def test_interrupted_delete_reconciles_without_replaying(self):
        self.root=registered_workspace('job')
        path=self.root/'metrics.csv'
        path.write_text('before')
        plan=self.delete_offer()
        with patch.object(report_writer,'verify',side_effect=RuntimeError),self.assertRaises(RuntimeError):
            a.consume(self.qid,plan,self.request)
        self.assertFalse(path.exists())
        self.assertEqual(a.approval_status()['unknown'],1)
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET status='aborted'")
        view=a.control('room',dict(action='inspect'))
        self.assertFalse(view['recoveries'][0]['unknown'])
        self.assertNotIn('Verified',a.consume(self.qid,plan,self.request))
        self.assertFalse(path.exists())
