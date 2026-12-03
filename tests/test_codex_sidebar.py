from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import codex_sidebar
import codex_app_server


class CodexSidebarTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lock = self.root / "section.lock"
        self.job = {"cwd": str(self.root / "worktree"), "mode": "read-only", "codex_speed": "inherit", "resume": ""}

    def test_project_uses_nearest_source_root_across_pages(self):
        source = self.root / "source"
        project = source / "nested"
        calls = []

        def rpc(method, params, *, timeout=None):
            calls.append((method, params))
            if method == "project/list":
                self.assertGreater(timeout, 0)
                self.assertLessEqual(timeout, 3)
                if not params.get("cursor"):
                    return {"data": [{"id": "outer", "roots": [{"path": str(source)}]}], "nextCursor": "page-2"}
                return {"data": [{"id": "nested", "roots": [{"path": str(project)}]}], "nextCursor": None}
            self.assertEqual(method, "thread/start")
            return {"thread": {"projectId": params["projectId"]}}

        thread = codex_app_server.open_thread(dict(self.job, project_cwd=project / "src"), None, rpc, True)
        codex_sidebar.group_unassigned(thread, rpc, self.lock)
        self.assertEqual([m for m, _ in calls], ["project/list", "project/list", "thread/start"])
        self.assertEqual(calls[-1][1], {"cwd": self.job["cwd"], "ephemeral": False, "sandbox": "read-only", "projectId": "nested"})

    def test_concurrent_new_threads_share_one_section_on_an_older_server(self):
        sections, moves = [], []
        ready = threading.Barrier(2)

        def rpc(method, params, *, timeout):
            if method == "threadSection/list":
                return {"data": list(sections)}
            if method == "threadSection/create":
                time.sleep(.04)
                section = {"name": params["name"], "id": "section-" + str(len(sections))}
                sections.append(section)
                return {"section": section}
            self.assertEqual(method, "thread/section/move")
            moves.append((params["threadId"], params["sectionId"]))
            return {}

        def group(sid):
            ready.wait(timeout=2)
            codex_sidebar.group_unassigned({"id": sid}, rpc, self.lock)

        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(group, sid) for sid in ("one", "two")]
            for future in futures:
                future.result()
        self.assertEqual(sections, [{"id": "section-0", "name": codex_sidebar.SECTION_NAME}])
        self.assertCountEqual(moves, [("one", "section-0"), ("two", "section-0")])

    def test_shared_additional_roots_do_not_steal_the_primary_project(self):
        a, b = self.root / "project-a", self.root / "project-b"
        nested = a / "nested"
        projects = [
            {"id": "b", "roots": [{"path": str(b)}, {"path": str(a)}]},
            {"id": "a", "roots": [{"path": str(a)}, {"path": str(b)}]},
        ]
        def match(directory):
            chosen = []
            def rpc(method, params, *, timeout=None):
                if method == "project/list":
                    return {"data": projects}
                if method == "thread/start":
                    if "projectId" in params:
                        chosen.append(params["projectId"])
                    return {"thread": {"id": "native", "projectId": params.get("projectId")}}
                if method == "threadSection/list":
                    return {"data": [{"id": "monitor", "name": codex_sidebar.SECTION_NAME}]}
                self.assertEqual(method, "thread/section/move")
                self.assertEqual(params["sectionId"], "monitor")
                chosen.append(None)
                return {}
            thread = codex_app_server.open_thread(dict(self.job, project_cwd=directory), None, rpc, True)
            codex_sidebar.group_unassigned(thread, rpc, self.lock)
            choice, = chosen
            return choice

        self.assertEqual(match(a / "src"), "a")
        self.assertEqual(match(b), "b")
        projects[0]["roots"].append({"path": str(nested)})
        self.assertEqual(match(nested / "src"), "b")
        projects.append({"id": "another", "roots": [{"path": str(a)}]})
        self.assertIsNone(match(a))

    def test_keeps_existing_organization_and_tolerates_unsupported_servers(self):
        calls = []

        def unsupported(method, params, *, timeout):
            calls.append(method)
            raise ValueError("Unknown method")

        for field in ({"section": {"id": "mine"}}, {"projectId": "mine"}):
            codex_sidebar.group_unassigned({"id": "native", **field}, unsupported, self.lock)
        self.assertFalse(calls)
        self.assertIsNone(codex_sidebar.project_for_start(self.root, unsupported))
        codex_sidebar.group_unassigned({"id": "native"}, unsupported, self.lock)
        self.assertEqual(calls, ["project/list", "threadSection/list"])

    def test_only_unambiguous_project_rejections_retry_start(self):
        cases = [
            (codex_app_server.RpcError("thread/start", {"code": -32600, "message": text}), True)
            for text in ("thread/start.projectId requires experimentalApi capability", "project not found: myproject")
        ]
        cases.extend([(TimeoutError("lost acknowledgement"), False),
                      (codex_app_server.RpcError("thread/start", {"code": -32603, "message": "storage error"}), False)])
        for failure, retry in cases:
            with self.subTest(failure=str(failure)):
                starts = []

                def rpc(method, params, **kwargs):
                    if method == "project/list":
                        return {"data": [{"id": "myproject", "roots": [{"path": str(self.root)}]}]}
                    self.assertEqual(method, "thread/start")
                    starts.append(params.copy())
                    if len(starts) == 1:
                        raise failure
                    return {"thread": {"id": "native"}}

                if retry:
                    self.assertEqual(codex_app_server.open_thread(self.job, None, rpc, True), {"id": "native"})
                    self.assertEqual([p.get("projectId") for p in starts], ["myproject", None])
                else:
                    with self.assertRaises(type(failure)):
                        codex_app_server.open_thread(self.job, None, rpc, True)
                    self.assertEqual(len(starts), 1)
