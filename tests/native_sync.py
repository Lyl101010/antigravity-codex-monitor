"""Real DSH web / resident SDK with a local Messages fixture. No notification tools."""
import json
import subprocess
import sys
import threading
import time
import uuid
from contextlib import ExitStack
from http.server import ThreadingHTTPServer

from native_schedulers import auto, call, main, native, routing, stop, PLUGIN
from test_multitask_ui import chromium


def browser(stack, dashboard, root, labels):
    if not chromium():
        print("No Chromium, web rendering not verified")
        return None
    seen = {}
    class Panel(dashboard.DashboardHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            if self.path.startswith('/api/state'):
                return super().do_GET()
            if self.path.startswith('/visible/'):
                i = int(self.path.split('/')[-1])
                if 0 < i < len(labels):
                    seen.setdefault(i,routing.now_ms())
            if self.path != '/':
                return self.update_json({})
            html = (PLUGIN/'ui/app.html').read_bytes()
            script = """
            <script>
              const labels=LABELS;
              const seen=new Set();
              new MutationObserver(()=>{
                const text=[...document.querySelectorAll('.dsh-external')].map(el=>el.innerText);
                labels.forEach((label,i)=>{
                  if (i&&!seen.has(i)&&text.filter(row=>row.includes(label)).length===1){
                    seen.add(i);fetch('/visible/'+i);
                  }
                });
              }).observe(document.body,{childList:true,subtree:true});
            </script>""".replace("LABELS",json.dumps(labels))
            body=html.replace(b'</body>',script.encode()+b'</body>')
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_POST(self):
            self.send_error(405)
    service = stack.enter_context(ThreadingHTTPServer(('127.0.0.1',0),Panel))
    threading.Thread(target=service.serve_forever,daemon=True).start()
    stack.callback(service.shutdown)
    proc=subprocess.Popen([chromium(),'--headless','--disable-gpu','--window-size=1280,900','--no-first-run','--no-sandbox',
                           '--disable-background-networking','--no-proxy-server','--user-data-dir='+str(root/'browser'),
                           f'http://127.0.0.1:{service.server_port}/'],
                          stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    stack.callback(stop,proc)
    return seen


def scenario(ready, queues, requests, cwd):
    with ExitStack() as stack:
        check(ready,queues,requests,cwd,stack)


def check(ready,queues,requests,cwd,stack):
    role,preset=sys.argv[2:4]
    proc, host = ready(role)
    assert host['sessionSync'] == 2
    owner = 'local-chat'
    rid = 'monitor-' + uuid.uuid4().hex
    req = dict(action='run', request=rid, session='', monitorResume=False, agent=preset,
               effort='low', cwd=str(cwd), sandbox='read-only', permission='read-only',
               prompt='local fixture', noSubagents=True)
    info = auto.prepare(dict(conversation=owner, id=uuid.uuid4().hex), req, host if role=='desktop' else None)
    assert info['instance'] == host['instance']
    when = int(time.time()) + 14
    count = int(sys.argv[4]) if len(sys.argv)>4 else 2
    rule = time.strftime('DTSTART:%Y%m%dT%H%M%SZ', time.gmtime(when)) + '\nRRULE:FREQ=MINUTELY;INTERVAL=1;COUNT=' + str(count)
    labels = [f'{role} marker {i} 🔔 end' for i in range(count+1)]
    queues[role] += [call('schedule_create', dict(title='silent', prompt='secret scheduler envelope',
                                                rrule=rule, target='this_session'),preset),*labels]
    turns = list(native.desktop_rows(dict(req, host=info),timeout=30))
    assert turns[-1].get('ok'), [x.get('message') for x in turns if x['type']=='error']
    sessions = auto.panel(owner)['sessions']
    assert len(sessions) == 1 and len(sessions[0]['plans']) == 1, sessions
    sid = sessions[0]['sid']
    did = 'monitor-sync'
    trace = dict(session_id=sid,workdir=str(cwd),dsh_request=rid,dsh_delivery='finished',
                 final_message=labels[0],model='fixture')
    with routing.connection(True) as db:
        db.execute("""INSERT INTO jobs(id,conversation,prompt,cwd,mode,effort,resume,executor,status,
            created,started,updated,trace,native_session_id) VALUES(?,?,'fixture',?,'read-only','low','','dsh',
            'completed',1,2,3,?,?)""",(did,owner,str(cwd),json.dumps(trace),sid))
    from test_monitor import MonitorTests
    from importlib import reload
    import dashboard_server
    # The shared DSH fixture imports this module before entering its temporary home.
    reload(dashboard_server)
    assert dashboard_server.CODEX_HOME == cwd.parent / 'codex'
    server = MonitorTests()
    server.dashboard = dashboard_server
    mcp = server.load_server()
    seen = browser(stack, dashboard_server, cwd.parent,labels)
    fingerprint = ''
    path = auto.root() / 'live' / (sid+'.json')
    def wait(condition,seconds):
        deadline=time.monotonic()+seconds
        last=None
        while time.monotonic()<deadline:
            try:
                last=json.loads(path.read_text('utf8'))
                if condition(last):
                    return last
            except (OSError,ValueError):
                pass
            time.sleep(.05)
        raise RuntimeError((last, len(requests[role])))
    print('host',role,preset,'protocol',host['sessionSync'],'first due',when)
    for i in range(count+1):
        snap=wait(lambda s: len(s['turns'])>=i+1 and s['turns'][i]['status']=='completed', 81 if i else 8)
        turn=snap['turns'][i]
        print(i,turn,'rev',snap['revision'][:10],'published',snap['updated'],'read',int(time.time()*1000))
        assert turn['reply']==labels[i] and turn['host']==role
        assert turn['request']==('' if i else rid) and turn['source']==('schedule' if i else 'user')
        assert 'secret scheduler envelope' not in json.dumps(snap)
        state=mcp.get_codex_state(conversation_id=owner,last_fingerprint=fingerprint).structuredContent
        assert state.get('changed'), state.keys()
        fingerprint=state['fingerprint']
        status=mcp.get_dispatch_status(did,owner).structuredContent
        assert status['final_message']==labels[0] and status['status']=='completed'
        if i:
            external=state['sessions'][0]['turns'][0]['dsh_external']
            assert [x['reply'] for x in external]==labels[1:i+1]
            assert status['dsh_latest_turn']['reply']==labels[i]
            print('MCP read',routing.now_ms())
            if seen is not None:
                wait(lambda _: i in seen,10)
                print('Chromium rendered',seen[i], 'latency',seen[i]-turn['updated'],'ms')
                assert 0<=seen[i]-turn['updated']<=6000
    with auto.ledger() as db:
        assert db.execute("SELECT count(*) FROM notices").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM runs WHERE state='completed'").fetchone()[0]==count
    assert sum(map(len,requests.values()))==count+2
    stop(proc)
    path.unlink()
    # Simulate an upgrade with neither the old preview nor the new filtered
    # history index. Only the original native session and binding remain.
    (auto.root()/'projections.sqlite').unlink()
    _, restored=ready('desktop',host['instance'])
    rebuilt=wait(lambda s: len(s['turns'])==count+1,12)
    assert [t['reply'] for t in rebuilt['turns']]==labels and sum(map(len,requests.values()))==count+2
    print('PASS', role, preset, 'no alerts, no extra model calls on cold replay', restored['sessionSync'])


if __name__ == '__main__':
    main(scenario)
