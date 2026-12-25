"""Codex child threads. Creation is always anchored by a native spawn receipt."""
from pathlib import Path
import json
import sqlite3
import time
import uuid

import dispatch_children as store
import rollout_compat
import routing
import session_routes

_ERRORS = (KeyError, AttributeError, TypeError, ValueError, IndexError, OSError, sqlite3.Error)
_INTERNAL = ("<subagent_notification>", "<environment_context>", "<user_instructions>", "<permissions instructions>",
             "<system-reminder>", "<app-context>", "# AGENTS.md instructions")


def _input(node, item, text, stamp):
    if not text or text.lstrip().startswith(_INTERNAL):
        return
    if node.get("task") is None:
        if text.strip() != node["prompt"].strip():
            return
        node["task"] = item["id"]
        role = "task"
    elif text in node.get("inputs", ()):
        node["inputs"].remove(text)
        role = "user"
    else:
        # Agent-originated followups are not user prompts.
        role = "agent"
    node["messages"].append(dict(mid=item["id"], role=role, body=text, stamp=stamp))


def _node(parent, sid, mode, item):
    return dict(sid=sid, parent=parent, mode=mode, created=item["id"], name=sid, state="idle",
                activity=routing.now_ms(), messages=[], turn="", token="", prompt=item.get("prompt") or "", inputs=[])


class CodexChildren:
    """The app-server's parent event, child thread and active turn must all agree."""

    def __init__(self, owner):
        self.owner = owner
        self.nodes = {}
        self.lookups = {}
        self.sent = {}

    def _spawn(self, parent, item):
        if (item.get("type") != "collabAgentToolCall" or item.get("tool") != "spawnAgent"
                or item.get("senderThreadId") != parent or item.get("status") != "completed"):
            return
        for sid in item["receiverThreadIds"]:
            if sid == self.owner.thread or sid in self.nodes or not session_routes.UUID.fullmatch(sid):
                continue
            node = self.nodes[sid] = _node(parent, sid, "app-server", item)
            self.lookups[self.owner.call("thread/read", dict(threadId=sid,includeTurns=False))] = node

    def _save(self, node):
        if node.get("verified"):
            store.record(self.owner.job, self.owner.thread, node)
            node["messages"].clear()

    def _response(self, msg):
        node = self.lookups.pop(msg.get("id"), None)
        if node:
            thread = msg.get("result", {}).get("thread") or {}
            if (thread.get("id") == node["sid"] and thread.get("parentThreadId") == node["parent"]
                    and thread.get("threadSource") == "subagent"
                    and Path(thread["cwd"]).samefile(self.owner.job["cwd"])):
                node.update(verified=True, name=thread.get("agentNickname") or node["sid"],
                            interactive=thread.get("canAcceptDirectInput") is True)
                if node["state"] == "running" and node["interactive"]:
                    node["token"] = uuid.uuid4().hex
                self._save(node)
            return
        entry = self.sent.pop(msg.get("id"), None)
        if entry:
            prompt, _ = entry
            if msg.get("result", {}).get("turnId") == prompt["turn"]:
                store.ack(prompt, "accepted", native=prompt["turn"])
            else:
                store.ack(prompt, "failed" if "error" in msg else "unknown", reason="turn")

    def observe(self, msg):
        try:
            if "method" not in msg:
                return self._response(msg)
            if "id" in msg:
                return  # Child approval requests never run through the root.
            p = msg.get("params", {})
            sid, method = p.get("threadId"), msg["method"]
            if sid == self.owner.thread:
                if method == "item/completed" and p.get("turnId") == self.owner.turn:
                    self._spawn(sid, p["item"])
                return
            node = self.nodes.get(sid)
            if not node:
                return
            turn = p.get("turn") or {}
            now = routing.now_ms()
            if method == "turn/started" and turn["rootTurnId"] == self.owner.turn and turn["status"] == "inProgress":
                node.update(turn=routing.identity(turn["id"]), state="running",
                            token=uuid.uuid4().hex if node.get("interactive") else "")
            elif method == "turn/completed" and node["turn"] == turn.get("id"):
                node.update(state=turn["status"] if turn["status"] in ("completed","interrupted") else "failed",
                            token="")
            elif method == "item/completed" and node["turn"] and p.get("turnId") == node["turn"]:
                item = p["item"]
                if item["type"] == "agentMessage":
                    node["messages"].append(dict(mid=item["id"], role="assistant",body=item["text"],stamp=now))
                elif item["type"] == "userMessage":
                    _input(node,item,rollout_compat.message_text(item),now)
                elif node.get("verified"):
                    self._spawn(sid,item)
            else:
                return
            node["activity"] = now
            self._save(node)
        except _ERRORS:
            # A malformed or unreadable child cannot break the root session.
            return

    def poll(self):
        for rid, (prompt, deadline) in list(self.sent.items()):
            if deadline <= time.monotonic():
                store.ack(prompt, "unknown")
                del self.sent[rid]
        if not self.nodes or self.owner.end:
            return
        prompt = store.claim(self.owner.job)
        if not prompt:
            return
        node = self.nodes.get(prompt["sid"])
        if (not node or not node.get("interactive") or not node.get("verified") or prompt["mode"] != "steer"
                or node["token"] != prompt["token"] or node["turn"] != prompt["turn"] or not node["turn"]):
            store.ack(prompt, "failed", reason="expired")
            return
        node["inputs"].append(prompt["message"])
        rid = self.owner.call("turn/steer",dict(threadId=node["sid"], expectedTurnId=node["turn"],
                    input=[dict(type="text",text=prompt["message"],text_elements=[])]))
        self.sent[rid] = (prompt, time.monotonic()+20)


class ExecChildren:
    """Exec lacks an independent child input channel. Only project verified logs."""

    def __init__(self, job):
        self.job = job
        self.root = ""
        self.pending = {}
        self.seen = set()

    def capture(self, root, item, root_turn=""):
        if (item.get("type") not in ("collab_tool_call","CollabAgentToolCall") or item.get("tool") != "spawn_agent"
                or item.get("sender_thread_id") != root or item.get("status") != "completed"):
            return
        for sid in item.get("receiver_thread_ids", []):
            if isinstance(sid,str) and session_routes.UUID.fullmatch(sid) and sid not in self.seen and sid != root:
                self.root = self.root or root
                self.seen.add(sid)
                self.pending[sid] = (_node(root, sid, "exec", item), root_turn)

    def finish(self):
        while self.pending:
            sid, (node, root_turn) = self.pending.popitem()
            try:
                paths = list(session_routes._files(sid))
                if len(paths) != 1:
                    continue
                with paths[0][1].open("rb") as log:
                    first = json.loads(log.readline(4 << 20))
                    meta = first["payload"]
                    if (first["type"] != "session_meta" or meta["id"] != sid
                            or meta["parent_thread_id"] != node["parent"]
                            or meta["source"]["subagent"]["thread_spawn"]["parent_thread_id"] != node["parent"]
                            or not Path(meta["cwd"]).samefile(self.job["cwd"])):
                        continue
                    node["name"] = meta.get("agent_nickname") or sid
                    for line in log:
                        row = json.loads(line)
                        if row["type"] != "event_msg":
                            continue
                        p = row["payload"]
                        if p["type"] == "task_started":
                            if root_turn and root_turn != p.get("root_turn_id"):
                                node["turn"] = ""
                                continue
                            root_turn = p.get("root_turn_id")
                            node.update(turn=p["turn_id"],state="interrupted")
                        elif not node["turn"] or p.get("turn_id") != node["turn"]:
                            continue
                        elif p["type"] == "task_complete":
                            node["state"] = "completed"
                        elif p["type"] == "item_completed" and p["thread_id"] == sid:
                            item = p["item"]
                            now = p.get("completed_at_ms") or routing.now_ms()
                            node["activity"] = now
                            if item["type"] == "UserMessage":
                                _input(node,item,rollout_compat.message_text(item),now)
                            elif item["type"] == "AgentMessage":
                                node["messages"].append(dict(mid=item["id"],role="assistant",
                                    body=rollout_compat.message_text(item),stamp=now))
                            elif item["type"] == "CollabAgentToolCall":
                                self.capture(sid,item,root_turn)
                store.record(self.job, self.root, node)
            except _ERRORS:
                continue
