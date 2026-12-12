"""Authenticated queue dispatch using a signed submission binding."""
import hashlib
import hmac
import json
import os
import time


def dispatch_submission(tools, code, language, request_id):
    from .domain import save_submission
    queue_url = os.environ.get("EXECUTION_QUEUE_URL")
    secret = os.environ.get("EXECUTION_INGEST_KEY")
    if not queue_url or not secret:
        raise RuntimeError("Execution queue and ingestion key must be configured")
    if language not in {"python", "javascript"}:
        raise ValueError("Unsupported execution language")
    submission_id = save_submission(tools, code, request_id=request_id, language=language)
    _, state = tools.current()
    binding = {"userId": tools.user_id, "assessmentId": tools.assessment_id,
        "questionId": tools.question_id, "submissionId": submission_id,
        "codeHash": hashlib.sha256(code.encode()).hexdigest(), "language": language,
        "expiresAt": state["submittedAt"] + 1800}
    signature = hmac.new(secret.encode(), json.dumps(binding, sort_keys=True, separators=(",", ":")).encode(), hashlib.sha256).hexdigest()
    message = {"action": "executeCode", "userID": tools.user_id, "assessmentID": tools.assessment_id,
        "questionID": tools.question_id, "userCode": code, "userSelectedLanguage": language,
        "agentExecution": {"binding": binding, "signature": signature}}
    import boto3
    boto3.client("sqs").send_message(QueueUrl=queue_url, MessageBody=json.dumps(message))
    from .store import Conflict
    for _ in range(3):
        session, current = tools.current()
        if current.get("submissionId") != submission_id:
            break
        current["queued"] = True
        try:
            tools.store.put(tools.key, session, session["version"])
            break
        except Conflict:
            continue
    return {"submissionId": submission_id, "status": "queued"}
