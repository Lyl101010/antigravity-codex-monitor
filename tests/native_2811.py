"""Real DSH 0.3.0-rc.4 with isolated homes, native schedules and a loopback model."""
import json
import sys
import time
import uuid
from native_schedulers import auto, native, call, main, stop


def wait(check, seconds=25):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if check():
            return
        time.sleep(.2)
    raise AssertionError(f"Timed out at {check.__code__.co_firstlineno}")


def scenario(ready, queues, requests, cwd):
    mode, first, preset = sys.argv[2:5]
    second = 'desktop' if first == 'sdk' else 'sdk'
    proc, host = ready(first)
    owner = 'chat-a'
    state = lambda: auto.panel(owner)['sessions'][0]

    def run(descriptor, sid='', sandbox='read-only', **extra):
        req = dict(action='run', request=uuid.uuid4().hex, session=sid, monitorResume=bool(sid),
                   agent=preset, effort='low', cwd=str(cwd), sandbox=sandbox, permission=sandbox,
                   prompt='local fixture', noSubagents=True)
        req.update(extra)
        chosen = auto.prepare(dict(conversation=owner, id=uuid.uuid4().hex), req,
                              descriptor if descriptor['role'] == 'desktop' else None)
        assert chosen['instance'] == descriptor['instance']
        turns = list(native.desktop_rows(dict(req, host=chosen), timeout=30))
        assert turns[-1].get('ok'), turns[-4:]
        return [x['result'] for x in turns if x['type'] == 'tool_result']

    def schedule(target, at, count=1):
        rule = time.strftime('DTSTART:%Y%m%dT%H%M%SZ', time.gmtime(at))
        return dict(title='fixture '+target, prompt='scheduled '+target,
                    rrule=rule+f'\nRRULE:FREQ=MINUTELY;COUNT={count}', target=target)

    when = int(time.time()) + (12 if mode == 'targets' else 28)
    args = schedule('this_session', when)
    if mode == 'targets':
        for target in ['new', 'new_once']:
            queues[first].append(call('schedule_create', schedule(target, when, 2), preset))
        print('creation', run(host))
        assert len(state()['plans']) == 2
        path = (auto.root() / 'sdk-schedules' if first == 'sdk' else auto.root().parent / 'storages') / 'schedule.json'

        def history():
            return {x['record']['title']: [r['targetSessionId'] for r in x['deliveryHistory']['records']]
                    for x in json.loads(path.read_bytes())['tables']['tasks'].values()}

        wait(lambda: all(history().values()), 30)
        print('first occurrence', history())
        wait(lambda: all(len(x) == 2 for x in history().values()), 85)
        h = history()
        print('second occurrence', h)
        assert len(set(h['fixture new'])) == 2 and len(set(h['fixture new_once'])) == 1
        wait(lambda: len(requests[first]) >= 7)
        assert len(auto.panel(owner)['sessions']) == 1 and not auto.panel(owner)['notices']
        return
    for bad in [dict(rrule='FREQ=DAILY'), dict(extra='no'), dict(rrule='DTSTART:2026-12-23T00:06:58Z\nRRULE:FREQ=DAILY')]:
        queues[first].append(call('schedule_create', dict(args, **bad), preset))
    queues[first].append(call('schedule_create', args, preset))
    results = run(host)
    print('tool results', [s[:180] for s in results])
    assert len(results) == 4 and all('invalid_rule' in r or 'extra' in r for r in results[:3])
    assert 'scheduledAt' in results[-1] and len(state()['plans']) == 1 and not state()['pending']
    for i, term in enumerate(['DTSTART', 'extra', 'DTSTART', 'scheduledAt']):
        assert term in str(requests[first][i+1]['messages'][-1])
    print('PASS corrected without leaving a lock')
    sid, plan = state()['sid'], state()['plans'][0]
    if mode == 'transfer':
        other, dst = ready(second)
        stop(proc)
        wait(lambda: state()['host'] == second)
        assert state()['plans'][0]['due'] == plan['due']
        print('PASS transfer', first, second, 'same occurrence', plan['due'])
        queues[second].append(call('schedule_view', {'id':plan['id']}, preset))
        assert plan['id'] in run(dst, sid, sandbox='workspace-write')[0]
        assert state()['sid'] == sid
        _, restarted = ready(first, host['instance'])
        assert restarted['instance'] != host['instance']
        before = sum(map(len, requests.values()))
        wait(lambda: state()['plans'][0]['execution'] == 'completed', 42)
        time.sleep(2)
        with auto.ledger() as db:
            rows = [tuple(x) for x in db.execute('SELECT plan,slot,state FROM runs')]
        assert rows == [(plan['id'], when*1000, 'completed')], rows
        assert sum(map(len, requests.values())) == before + 1
        assert state()['host'] == second
        print('PASS original host restart, one native execution', rows)
    else:
        for op in ['pause', 'resume', 'delete']:
            req = dict(host=host,action='automationEdit',owner=owner,sid=sid,task=plan['id'],
                       operation=op,modified=state()['plans'][0]['modified'])
            assert list(native.desktop_rows(req,timeout=12))[-1]['ok']
        assert state()['plans'] == []
        print('PASS pause, resume, delete')


if __name__ == '__main__':
    main(scenario)
