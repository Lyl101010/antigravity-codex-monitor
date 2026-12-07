"""Wake the owning Antigravity conversation on a committed Monitor transition."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shlex
import socket
import sqlite3
import sys
import time

from dispatch_log import locked
import followup_hook
import routing
import run_models


def watched(db, dispatch):
    if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE name='event_watches'").fetchone():
        return False
    return db.execute("SELECT 1 FROM event_watches WHERE dispatch=?", (dispatch,)).fetchone() is not None


def enabled():
    return os.environ.get("ANTIGRAVITY_MONITOR_FOLLOWUP_MODE", "timer") == "event"


def host_state(conversation):
    """The App and CLI have separate host stores. Fail closed on missing/ambiguous state."""
    results = []
    for brain in run_models.brain_roots():
        directory = brain / conversation
        source = brain.parent / "conversation_summaries.db"
        if (directory.name != conversation or directory.resolve() != brain.resolve() / conversation
                or not directory.is_dir() or not source.is_file()):
            continue
        try:
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=.5)) as db:
                row = db.execute("SELECT status FROM conversation_summaries WHERE conversation_id=?",
                                 (conversation,)).fetchone()
        except sqlite3.Error:
            continue
        if row:
            results.append((row[0], directory))
    return results[0] if len(results) == 1 else (None, None)


def install_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS event_watches (
        dispatch TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE, owner TEXT NOT NULL,
        dirty INTEGER NOT NULL DEFAULT 1, delivered TEXT NOT NULL DEFAULT '')""")
    db.execute("CREATE INDEX IF NOT EXISTS event_owner ON event_watches(owner,dirty)")
    db.execute("""CREATE TABLE IF NOT EXISTS event_listeners (
        owner TEXT PRIMARY KEY, port INTEGER NOT NULL, pid INTEGER NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS event_job_change AFTER UPDATE OF status,interaction_revision ON jobs
        WHEN NEW.status!=OLD.status OR NEW.interaction_revision!=OLD.interaction_revision
        BEGIN UPDATE event_watches SET dirty=1 WHERE dispatch=NEW.id; END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS event_child AFTER INSERT ON jobs WHEN NEW.parent_dispatch_id!=''
        BEGIN INSERT OR IGNORE INTO event_watches(dispatch,owner)
        SELECT NEW.id,owner FROM event_watches WHERE dispatch=NEW.parent_dispatch_id AND owner=NEW.conversation; END""")


def register(conversation, dispatch):
    with routing.connection(True) as db:
        install_schema(db)
        # Include a fast panel continuation created between dispatch submission and registration.
        db.execute("""WITH RECURSIVE chain(id) AS (
            SELECT id FROM jobs WHERE conversation=? AND id=?
            UNION SELECT j.id FROM jobs j JOIN chain c ON j.parent_dispatch_id=c.id WHERE j.conversation=?)
            INSERT OR IGNORE INTO event_watches(dispatch,owner) SELECT id,? FROM chain""",
                   (conversation, dispatch, conversation, conversation))
        row = db.execute("SELECT pid FROM event_listeners WHERE owner=?", (conversation,)).fetchone()
    return bool(row and routing.worker_alive(row[0]))


def pending_ports(db):
    """Collect endpoints under the writer lock, then signal only after a successful commit."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='event_listeners'").fetchone():
        return ()
    rows = db.execute("""SELECT owner,port,pid FROM event_listeners l WHERE
        EXISTS (SELECT 1 FROM event_watches w WHERE w.owner=l.owner AND dirty=1)
        OR NOT EXISTS (SELECT 1 FROM event_watches w WHERE w.owner=l.owner)""").fetchall()
    ports = []
    for owner, port, pid in rows:
        if routing.worker_alive(pid):
            ports.append(port)
        else:
            db.execute("DELETE FROM event_listeners WHERE owner=? AND pid=?", (owner, pid))
    return ports


def signal(ports):
    if ports:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                for port in ports:
                    sock.sendto(b'1', ("127.0.0.1", port))
        except OSError:
            # Rows are durable. A missed datagram is recovered by the local receiver.
            pass


def fallback(conversation):
    tasks = []
    with routing.connection() as db:
        if db is not None and db.execute("SELECT 1 FROM sqlite_master WHERE name='event_watches'").fetchone():
            for row in db.execute("""SELECT dispatch FROM event_watches JOIN jobs ON id=dispatch
                    WHERE owner=? AND (dirty=1 OR status IN ('pending','running'))""", (conversation,)):
                tasks.append(dict(dispatch_id=row[0], receipt=followup_hook.receipt_filename(row[0])))
    return {"followup": "timer_fallback", "reason": "host status unavailable", "dispatches": tasks}


def command(conversation):
    args = [sys.executable, str(Path(__file__).resolve()), conversation, "--home", str(routing.database().parent)]
    if os.environ.get("DSH_HOME"):
        args.extend(("--dsh-home", os.environ["DSH_HOME"]))
    if os.name == "nt":
        return "& " + " ".join("'" + part.replace("'", "''") + "'" for part in args)
    return shlex.join(args)


def candidates(db, conversation, *, consume=False, artifacts=None):
    import dispatch_status
    events = []
    rows = db.execute("SELECT dispatch,delivered FROM event_watches WHERE owner=? AND dirty=1 ORDER BY rowid",
                      (conversation,)).fetchall()
    for dispatch, previous in rows:
        receipt = dispatch_status.summary(conversation, dispatch, db=db, reconcile=False)
        status = receipt["interaction_state"]
        questions = [q["question_id"] for q in receipt["pending_questions"]]
        actionable = bool(questions) or status in followup_hook.TERMINAL
        if status in followup_hook.TERMINAL and db.execute(
                "SELECT 1 FROM jobs WHERE parent_dispatch_id=? AND conversation=? LIMIT 1",
                (dispatch, conversation)).fetchone() and previous:
            actionable = False
        question_versions = {q["question_id"]: q["revision"] for q in receipt["pending_questions"]}
        token = json.dumps([receipt["attempt_id"], status, question_versions], sort_keys=True)
        changed = token != previous
        if questions and previous:
            old_attempt, old_status, old_questions = json.loads(previous)
            if old_attempt == receipt["attempt_id"] and old_status == status and isinstance(old_questions, dict):
                changed = any(old_questions.get(qid) != rev for qid, rev in question_versions.items())
        if actionable and changed:
            events.append(dict(dispatch_id=dispatch, state=status, receipt=followup_hook.receipt_filename(dispatch)))
            if consume:
                followup_hook.save_receipt(artifacts, dispatch, receipt, db=db)
                followup_hook.register_directory(db, conversation, artifacts)
                db.execute("UPDATE jobs SET panel_notified=1 WHERE id=? AND origin='panel' AND panel_notified=0", (dispatch,))
                for qid in questions:
                    db.execute("""UPDATE question_notifications SET state='notified',channel='event',notified_ms=?
                        WHERE conversation_id=? AND dispatch_id=? AND question_id=? AND state='pending'""",
                               (routing.now_ms(), conversation, dispatch, qid))
        if consume:
            db.execute("UPDATE event_watches SET dirty=0,delivered=? WHERE dispatch=?",
                       (token if actionable else previous, dispatch))
    return events


def receive(conversation, sock):
    # Keep the listener registered across the initial snapshot and idle check.
    # A writer committing in either gap leaves a durable dirty row and a datagram.
    while True:
        with routing.connection() as db:
            if not db.execute("SELECT 1 FROM event_watches WHERE owner=? LIMIT 1", (conversation,)).fetchone():
                return {"followup": "stopped"}
            dirty = db.execute("SELECT 1 FROM event_watches WHERE owner=? AND dirty=1 LIMIT 1",
                               (conversation,)).fetchone()
            ready = candidates(db, conversation) if dirty else []
        idle_since = None
        while ready:
            status, artifacts = host_state(conversation)
            if not status:
                return fallback(conversation)
            if status == "CASCADE_RUN_STATUS_IDLE":
                if idle_since is None:
                    idle_since = time.monotonic()
                if time.monotonic() - idle_since >= .75:
                    with routing.connection(True) as db:
                        if host_state(conversation)[0] == "CASCADE_RUN_STATUS_IDLE":
                            notices = candidates(db, conversation, consume=True, artifacts=artifacts)
                            if notices:
                                result = dict(followup="event", events=notices)
                                # Flush before committing acknowledgement, as in the native hook.
                                print(json.dumps(result), flush=True)
                                return None
                            break
            else:
                idle_since = None
            time.sleep(.15)
        if dirty:
            with routing.connection(True) as db:
                # Recheck under lock before clearing rows that have no actionable change.
                if candidates(db, conversation):
                    continue
                db.execute("UPDATE event_watches SET dirty=0 WHERE owner=? AND dirty=1", (conversation,))
        try:
            sock.recv(1)
        except socket.timeout:
            # Recover a worker lost before its final write as well as a lost post-commit signal.
            routing.reap_interrupted(conversation)


def wait(conversation):
    routing.identity(conversation)
    if not host_state(conversation)[0]:
        return fallback(conversation)
    key = hashlib.sha256(conversation.encode()).hexdigest()[:32]
    with locked(routing.database().parent / (".monitor-event-" + key + ".lock"), wait=False):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1", 0))
            sock.settimeout(60)
            with routing.connection(True) as db:
                db.execute("INSERT OR REPLACE INTO event_listeners VALUES (?,?,?)",
                           (conversation, sock.getsockname()[1], os.getpid()))
            try:
                return receive(conversation, sock)
            finally:
                with routing.connection(True) as db:
                    db.execute("DELETE FROM event_listeners WHERE owner=? AND pid=?", (conversation, os.getpid()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("conversation")
    parser.add_argument("--home", required=True)
    parser.add_argument("--dsh-home")
    args = parser.parse_args()
    os.environ["CODEX_HOME"] = args.home
    if args.dsh_home:
        os.environ["DSH_HOME"] = args.dsh_home
    try:
        outcome = wait(args.conversation)
    except OSError as exc:
        import errno
        outcome = ({"followup": "already_listening"} if exc.errno in (errno.EACCES, errno.EAGAIN)
                   else {"followup": "timer_fallback", "reason": str(exc)})
    except (ValueError, sqlite3.Error) as exc:
        outcome = {"followup": "timer_fallback", "reason": str(exc)}
    if outcome:
        print(json.dumps(outcome), flush=True)

