"""Line-oriented child output and native question answer envelopes."""
from monitor_language import localize
import queue
import threading


def stdout_queue(stream):
    messages = queue.Queue()

    def read():
        try:
            for line in stream:
                messages.put(line)
        finally:
            messages.put(None)

    threading.Thread(target=read, daemon=True).start()
    return messages


def _answer_list(value):
    if isinstance(value, dict):
        value = value.get("answers")
    return [value] if isinstance(value, str) else value


def answer_items(questions, answers):
    """Project stored answers for display, including older unkeyed single-question forms."""
    result = []
    for index, question in enumerate(questions, 1):
        key = str(question.get("id") or index)
        if isinstance(answers, dict):
            value = answers.get(key)
            if key not in answers and not question.get("id") and len(questions) == len(answers) == 1:
                value = next(iter(answers.values()))
        elif len(questions) == 1:
            value = answers
        else:
            continue
        values = _answer_list(value)
        if not isinstance(values, list):
            continue
        values = [v for v in values if isinstance(v, str) and v.strip()]
        if values:
            title = question.get("question") or question.get("title") or question.get("header")
            result.append({"question": title if isinstance(title, str) else "", "values": values})
    return result


def answer_values(questions, answers):
    """Accept a keyed form, or a flat list for one question. Preserve multiple choices."""
    if isinstance(answers, list) and len(questions) == 1:
        answers = {questions[0]["id"]: answers}
    if not isinstance(answers, dict) or set(answers) != {q["id"] for q in questions}:
        raise ValueError(localize("答案必须与这条请求中的题目 ID 对应"))
    result = {}
    for q in questions:
        value = _answer_list(answers[q["id"]])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(localize("每题的答案应为文字数组"))
        result[q["id"]] = value
    return result


APPROVAL_OPTIONS = {"允许本次操作": "accept", "拒绝本次操作": "decline"}


def approval_decision(values):
    choice = values.get("decision")
    if len(values) != 1 or not choice or len(choice) != 1:
        raise ValueError(localize("请选择一项原生审批决定"))
    english_options = {"Allow this action": "accept", "Decline this action": "decline"}
    decision = APPROVAL_OPTIONS.get(choice[0], english_options.get(choice[0], choice[0]))
    if decision not in APPROVAL_OPTIONS.values():
        raise ValueError(localize("请选择允许本次操作或拒绝本次操作"))
    return decision
