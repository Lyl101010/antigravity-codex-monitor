import json
import threading
import unittest
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode
from urllib.request import urlopen


class PanelRegressions(unittest.TestCase):
    def setUp(self):
        from test_monitor import MonitorTests
        self.host = MonitorTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.addCleanup(self.host.tearDown)
        self.server = self.host.load_server()

    def job(self, job_id, conversation, prompt, stamp, **trace):
        with self.server.routing.connection(True) as db:
            db.execute("""INSERT INTO jobs
                (id,conversation,prompt,cwd,mode,effort,resume,executor,status,created,started,updated,trace)
                VALUES (?,?,?,'','read-only','low','','dsh','completed',?,?,?,?)""",
                       (job_id, conversation, prompt, stamp, stamp, stamp, json.dumps(trace)))

    @contextmanager
    def web(self):
        class Quiet(self.host.dashboard.DashboardHandler):
            def log_message(self, *args):
                pass
        with ThreadingHTTPServer(('127.0.0.1', 0), Quiet) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            def get(path, **params):
                with urlopen(f'http://127.0.0.1:{http.server_port}/api/{path}?' + urlencode(params), timeout=10) as response:
                    return json.load(response)
            try:
                yield get
            finally:
                http.shutdown()
                thread.join()

    def test_full_text_pages_keep_unicode_and_match_the_current_turn(self):
        prompt = '请检查🙂。' * 1200
        reply = '答复🙂\n' * 37_000 + '最终结论'
        self.job('report', 'room', prompt, 3, final_message=reply)
        self.job('other', 'room', '另一笔任务', 2, events=[{'kind':'commentary','text':'日志内容。' * 800}] * 70)
        state = self.server.get_codex_state(conversation_id='room').structuredContent
        turn = next(s for s in state['sessions'] if s['session_id'] == 'report')['turns'][0]
        with self.web() as get:
            for field, expected in [('prompt', prompt), ('final_message', reply)]:
                self.assertLess(len(turn[field]), len(expected))
                args = dict(session_id='report', turn_id='report', field=field, revision=turn[field + '_revision'],
                            dispatch_id='report', start=0)
                self.assertTrue(self.server.get_monitor_text(**args, conversation_id='foreign').isError)
                self.assertTrue(self.server.get_monitor_text(**{**args, 'dispatch_id':'other'}, conversation_id='room').isError)
                self.assertTrue(self.server.get_monitor_text(**{**args, 'revision':'stale'}, conversation_id='room').isError)
                parts = []
                while True:
                    page = self.server.get_monitor_text(**args, conversation_id='room').structuredContent
                    self.assertEqual(page, get('text', **args))
                    self.assertLessEqual(self.server._payload_size(page), self.server.MAX_PAYLOAD_BYTES)
                    parts.append(page['text'])
                    if page['next'] is None:
                        break
                    self.assertGreater(page['next'], args['start'])
                    args['start'] = page['next']
                self.assertEqual(''.join(parts), expected)
                if field == 'final_message':
                    self.assertGreater(len(parts), 1)

    def test_web_search_preserves_cards_before_the_first_manual_selection(self):
        self.job('a1', 'current', 'current one', 4)
        second = 'current-dispatch-for-history-filter-only'
        self.job(second, 'current', 'current two', 3)
        self.job('b1', 'old', 'unique older hit', 2)
        self.job('b2', 'old', 'another task', 1)
        with self.web() as get:
            self.assertEqual(get('state')['conversation_id'], 'current')
            for query, expected in [('unique older hit', ['b1']), ('no matching task', [])]:
                data = get('state', query=query)
                self.assertEqual(data['conversation_id'], 'current')
                self.assertEqual(data['history_session_ids'], expected)
                self.assertEqual({s['session_id'] for s in data['sessions'] if s['conversation_id'] == 'current'}, {'a1', second})
            selected = get('state', query=second, conversation_id='old')
            self.assertEqual(selected['history_session_ids'], [second])
            self.assertEqual({s['session_id'] for s in selected['sessions'] if s['conversation_id'] == 'old'}, {'b1','b2'})
