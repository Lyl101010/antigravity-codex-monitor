from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import codex_sidebar


class CodexSidebarTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lock = self.root / "section.lock"

    def test_project_uses_nearest_source_root_across_pages(self):
        source = self.root / "source"
        project = source / "nested"
        calls = []

        def rpc(method, params, *, timeout):
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, 3)
            calls.append((method, params))
            if method == "project/list":
                if not params.get("cursor"):
                    return {"data": [{"id": "outer", "roots": [{"path": str(source)}]}], "nextCursor": "page-2"}
                return {"data": [{"id": "nested", "roots": [{"path": str(project)}]}], "nextCursor": None}
            self.assertEqual(method, "thread/metadata/update")
            return {"thread": {"projectId": params["projectId"]}}

        codex_sidebar.organize({"id": "native", "cwd": str(self.root / "worktree")}, project / "src", rpc, self.lock)
        self.assertEqual(calls[-1], ("thread/metadata/update", {"threadId": "native", "projectId": "nested"}))

    def test_concurrent_new_threads_share_one_section_on_an_older_server(self):
        sections, moves = [], []
        ready = threading.Barrier(2)

        def rpc(method, params, *, timeout):
            if method == "project/list":
                ready.wait(timeout=2)
                raise ValueError("Unknown method")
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

        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(codex_sidebar.organize, {"id": sid}, self.root, rpc, self.lock)
                       for sid in ("one", "two")]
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
            def rpc(method, params, *, timeout):
                if method == "project/list":
                    return {"data": projects}
                if method == "threadSection/list":
                    return {"data": [{"id": "monitor", "name": codex_sidebar.SECTION_NAME}]}
                if method == "thread/section/move":
                    self.assertEqual(params["sectionId"], "monitor")
                    chosen.append(None)
                    return {}
                self.assertEqual(method, "thread/metadata/update")
                chosen.append(params["projectId"])
                return {"thread": {"projectId": params["projectId"]}}
            codex_sidebar.organize({"id": "native"}, directory, rpc, self.lock)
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
            codex_sidebar.organize({"id": "native", **field}, self.root, unsupported, self.lock)
        self.assertFalse(calls)
        codex_sidebar.organize({"id": "native"}, self.root, unsupported, self.lock)
        self.assertEqual(calls, ["project/list", "threadSection/list"])
