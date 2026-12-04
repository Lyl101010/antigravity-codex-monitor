"""Attempt-scoped DSH question files. Stdout is never a question or receipt channel."""
from monitor_language import localize
import json
import os
from pathlib import Path
import re
from urllib.parse import quote

import routing
from interaction_io import answer_values


def read_record(path):
    try:
        if path.is_symlink() or not path.is_file():
            return {}
        value = json.loads(path.read_bytes())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


class QuestionBridge:
    def __init__(self, directory, job):
        self.dir = Path(directory)
        self.job = job
        self.forms = {}
        self.pending = {}
        self.seen = set()
        self.question_texts = set()

    def poll(self, session, *, exiting=False):
        attempt = self.job.get("attempt_id")
        if not attempt or not session:
            return
        for path in self.dir.glob("req-*.json"):
            qid = path.stem[4:]
            if qid in self.seen or not re.fullmatch(r"[a-f0-9-]{36}", qid):
                continue
            req = read_record(path)
            if (req.get("attempt_id") != attempt or req.get("question_id") != qid or
                    req.get("session_id") != session or not isinstance(req.get("questions"), list)):
                continue
            routing.record_question(self.job["conversation"], self.job["id"], qid, attempt_id=attempt,
                kind="user_input", source="dsh_question", source_event_key="dsh:" + qid,
                reply_route="dsh_bridge", native_session_id=session, is_blocking=True, payload=req)
            self.forms[qid] = req["questions"]
            self.question_texts.update(str(q.get("question") or q.get("title") or "").strip() for q in req["questions"])
            self.seen.add(qid)

        for qid in list(self.forms):
            req_exists = (self.dir / f"req-{qid}.json").exists()
            if qid in self.pending:
                receipt = self.pending[qid]
                ack = self.dir / ("ack-" + quote(receipt["reply_id"], safe="") + ".json")
                if read_record(ack) == receipt:
                    routing.mark_reply_delivered(receipt["reply_id"])
                    del self.pending[qid]
                    del self.forms[qid]
                    continue
            if not req_exists:
                routing.resolve_native_question(self.job["id"], attempt, qid, localize("DSH 已撤回提问"))
                self.pending.pop(qid, None)
                del self.forms[qid]
                continue
            if qid in self.pending or exiting:
                continue
            reply = routing.claim_pending_reply(self.job["id"], attempt, qid)
            if not reply:
                continue
            form = self.forms[qid]
            values = answer_values(form, reply["answers"])
            answers = []
            for question in form:
                key = question["id"]
                labels = {opt["label"] for opt in question.get("options") or []}
                selected = [v for v in values[key] if v in labels]
                custom = [v for v in values[key] if v not in labels]
                answers.append(dict(id=key, selected=selected, **({"custom": custom[0]} if custom else {})))
            receipt = dict(question_id=qid, attempt_id=attempt, session_id=session, reply_id=reply["reply_id"])
            self.pending[qid] = receipt
            tmp = self.dir / f"ans-{qid}.tmp"
            tmp.write_text(json.dumps(dict(receipt, answers=answers), ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.dir / f"ans-{qid}.json")
