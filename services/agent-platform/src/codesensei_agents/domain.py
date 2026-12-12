"""Agent tool policies independent of transport and model providers."""
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from .store import state_key, Conflict

MAX_HINTS = 12
MAX_CODE = 12000
MAX_RESULT = 4000


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def audit(role, action, **fields):
    # Content, raw prompts, code, and tokens are deliberately excluded.
    import logging
    logging.getLogger("codesensei.agents").info(json.dumps({"time": timestamp(), "agent": role, "action": action, **fields}))


def fingerprint(prompt):
    return hashlib.sha256(prompt.encode()).hexdigest()


def validate_hint(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 1800 or len(text.split()) > 120:
        raise ValueError("Hint must be nonempty and at most 120 words / 1800 characters")
    if re.search(r"```|\bdef\s+\w+\s*\(|\bfunction\s+\w*\s*\(|\bclass\s+\w+\s*[:{]|=>|#include", text):
        raise ValueError("Implementation-shaped hint rejected")
    return text.strip()


class BoundTools:
    """One trusted host binds identity/session; tool arguments cannot override them."""
    def __init__(self, store, catalog, user_id, assessment_id, question_id=None):
        if not user_id or not assessment_id:
            raise ValueError("Missing trusted session binding")
        self.store, self.catalog = store, catalog
        self.user_id, self.assessment_id, self.question_id = user_id, assessment_id, question_id
        self.key = state_key(user_id, assessment_id)

    def session(self):
        value = self.store.get(self.key)
        if not value or value["userId"] != self.user_id or value["assessmentId"] != self.assessment_id:
            raise PermissionError("Assessment not found for this candidate")
        return value

    def current(self):
        session = self.session()
        if session.get("status") == "complete" or not self.question_id or session.get("currentQuestionId") != self.question_id:
            raise PermissionError("Question is not the active question for this assessment")
        return session, session["questionState"][self.question_id]

    def get_assessment_context(self):
        session = self.session()
        return {"topics": session["topics"], "difficulties": session["difficulties"],
                "goals": session.get("goals", "")[:2000], "served": session["served"][-100:],
                "revision": session["version"],
                "recentPerformance": [{"questionId": q, "result": s.get("result", {})}
                                      for q, s in list(session["questionState"].items())[-10:]]}

    def get_performance_summary(self):
        # Updated from verified execution ingestion; isolated by candidate key.
        return self.store.get(json.dumps(["performance", self.user_id])) or {"topics": {}}

    def search_questions(self, topic: str, difficulty: str):
        session = self.session()
        if topic not in session["topics"] or difficulty not in session["difficulties"]:
            raise ValueError("Choice outside assessment configuration")
        return self.catalog.search(topic, difficulty, session["served"])

    def get_question(self, question_id: str):
        session = self.session()
        question = self.catalog.get(question_id)
        if not set(question["topics"]).intersection(session["topics"]) or question["difficulty"] not in session["difficulties"]:
            raise PermissionError("Question outside assessment configuration")
        return question

    def get_hint_context(self):
        _, state = self.current()
        question = self.catalog.get(self.question_id)
        return {"question": {k: question[k] for k in ("questionId", "title", "description", "topics", "difficulty")},
                "code": state.get("code", "")[:MAX_CODE], "result": state.get("result", {}),
                "hints": [{"level": h["level"], "text": h["text"]} for h in state["hints"]],
                "level": min(state["level"] + 1, 3), "revision": state["revision"]}

    def record_hint(self, text: str, request_id: str, prompt_hash: str, revision: int):
        text = validate_hint(text)
        session, state = self.current()
        existing = next((h for h in state["hints"] if h["requestId"] == request_id), None)
        if existing:
            if existing["promptHash"] != prompt_hash:
                raise ValueError("Request identifier reused with a different prompt")
            return existing
        if state["revision"] != revision:
            raise Conflict("Question changed while generating a hint")
        if len(state["hints"]) >= MAX_HINTS:
            raise ValueError("Hint budget exhausted for this question")
        level = min(state["level"] + 1, 3)
        hint = {"text": text, "level": level, "requestId": request_id, "promptHash": prompt_hash, "time": timestamp()}
        state["hints"].append(hint)
        state["level"], state["revision"] = level, revision + 1
        # Hint and its transition commit in the same conditional document write.
        self.store.put(self.key, session, session["version"])
        audit("hint", "hint_committed", requestId=request_id, level=level)
        return hint


def create_session(store, user_id, assessment_id, topics, difficulties, goals="", question_limit=30):
    if not topics or not difficulties or any(d not in {"easy", "medium", "hard"} for d in difficulties):
        raise ValueError("Select topics and valid difficulties")
    return store.put(state_key(user_id, assessment_id), {
        "userId": user_id, "assessmentId": assessment_id, "topics": topics,
        "difficulties": difficulties, "goals": goals, "served": [], "currentQuestionId": None,
        "questionState": {}, "questionLimit": question_limit, "status": "ongoing", "createdAt": timestamp()}, 0)


def assign_question(tools, question, expected_version=None):
    session = tools.session()
    if expected_version is not None and session["version"] != expected_version:
        raise Conflict("Assessment changed while selecting a question")
    if session.get("status") == "complete":
        raise Conflict("Assessment is already complete")
    qid = question["questionId"]
    if qid in session["served"]:
        raise Conflict("Question already served")
    active = session["questionState"].get(session.get("currentQuestionId"), {})
    if active.get("submissionId") and not active.get("result"):
        raise Conflict("Wait for the pending execution before changing questions")
    if len(session["served"]) >= session.get("questionLimit", 30):
        raise ValueError("Assessment question budget exhausted")
    session["served"].append(qid)
    session["currentQuestionId"] = qid
    session["questionState"][qid] = {"hints": [], "level": 0, "revision": 0}
    tools.store.put(tools.key, session, session["version"])


def save_submission(tools, code, request_id=None, language="python"):
    session, state = tools.current()
    if len(code) > MAX_CODE:
        raise ValueError("Code exceeds the submission limit")
    digest = hashlib.sha256(f"{language}:{code}".encode()).hexdigest()
    if request_id and state.get("submissionRequestId") == request_id:
        if state.get("submissionDigest") != digest:
            raise ValueError("Submission request identifier reused with different code")
        return state["submissionId"]
    state["submissionRequestId"] = request_id
    state["submissionDigest"] = digest
    state["submittedAt"] = int(time.time())
    state["queued"] = False
    state["language"] = language
    state["code"] = code[:MAX_CODE]
    # A new submission invalidates the previous result and in-flight hint context.
    state.pop("result", None)
    state.pop("executionOutput", None)
    state["revision"] += 1
    state["submissionId"] = hashlib.sha256(
        f'{tools.key}:{tools.question_id}:{state["revision"]}:{code}'.encode()).hexdigest()
    tools.store.put(tools.key, session, session["version"])
    return state["submissionId"]


def save_result(tools, submission_id, result):
    session, state = tools.current()
    if state.get("submissionId") != submission_id:
        raise Conflict("Result does not match the latest submission")
    # Never propagate tests, expected answers, raw exceptions, or arbitrary result fields.
    safe = {k: result[k] for k in ("passed", "total", "executionTime", "memoryKb", "status") if k in result}
    if "result" not in state:
        state["result"] = safe
        state["executionOutput"] = result.get("output", "")[:12000]
        state["revision"] += 1
        tools.store.put(tools.key, session, session["version"])
    else:
        # Standard queues can redeliver a job. Preserve the first accepted result.
        safe = state["result"]
    # Update bounded cross-session topic summaries using conditional writes.
    key = json.dumps(["performance", tools.user_id])
    for _ in range(5):
        summary = tools.store.get(key) or {"topics": {}, "seen": []}
        if submission_id in summary["seen"]:
            return
        for topic in tools.catalog.get(tools.question_id)["topics"]:
            entry = summary["topics"].setdefault(topic, {"attempts": 0, "passed": 0, "total": 0})
            entry["attempts"] += 1
            entry["passed"] += int(safe.get("passed", 0))
            entry["total"] += int(safe.get("total", 0))
        summary["seen"] = (summary["seen"] + [submission_id])[-100:]
        try:
            tools.store.put(key, summary, summary.get("version", 0))
            return
        except Conflict:
            continue
    raise Conflict("Performance summary update conflicted; retry ingestion")


def complete_session(tools):
    session = tools.session()
    if session.get("status") == "complete":
        return {"status": "complete"}
    current = session["questionState"].get(session.get("currentQuestionId"), {})
    if current.get("submissionId") and not current.get("result"):
        raise Conflict("Wait for the pending execution before finishing")
    session["status"] = "complete"
    session["completedAt"] = timestamp()
    tools.store.put(tools.key, session, session["version"])
    return {"status": "complete"}
