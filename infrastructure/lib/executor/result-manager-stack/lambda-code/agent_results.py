"""Forward verified executor summaries into the MCP agent API."""
import hashlib
import hmac
import json
import math
import os
import time
import urllib.request


def ingest_agent_result(event):
    secret = os.environ["EXECUTION_INGEST_KEY"]
    endpoint = os.environ["AGENT_API_URL"].rstrip("/")
    envelope = event["agentExecution"]
    binding = envelope["binding"]
    expected = hmac.new(secret.encode(), json.dumps(binding, sort_keys=True, separators=(",", ":")).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, envelope.get("signature", "")):
        raise ValueError("Invalid agent submission signature")
    if binding["expiresAt"] < time.time():
        raise ValueError("Expired agent submission")
    for claim, field in [("userId", "userID"), ("assessmentId", "assessmentID"),
                         ("questionId", "questionID"), ("language", "userSelectedLanguage")]:
        if binding[claim] != event.get(field):
            raise ValueError("Executor identity does not match the signed submission")
    if binding["codeHash"] != event.get("executedCodeHash"):
        raise ValueError("Executed code does not match the signed submission")
    results = event.get("results", [])
    if not isinstance(results, list) or not results:
        raise ValueError("Executor did not return test results")
    def metric(name):
        values = [float(r.get(name, 0)) for r in results]
        if any(not math.isfinite(v) or v < 0 for v in values):
            raise ValueError("Invalid execution metric")
        return sum(values) / len(values)
    passed = sum(r.get("passed") is True for r in results)
    payload = {key: binding[key] for key in ("userId", "assessmentId", "questionId", "submissionId")}
    payload.update(passed=passed, total=len(results), executionTime=metric("exec_time"), memoryKb=metric("mem_kb"),
                   status="success" if passed == len(results) else "fail",
                   output="\n\n".join(f'Test {i + 1}: {"passed" if r.get("passed") else "failed"}\n{r.get("result", "")}' for i, r in enumerate(results))[:12000])
    request = urllib.request.Request(endpoint + "/internal/execution-results", method="POST",
        data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", "X-Execution-Key": secret})
    with urllib.request.urlopen(request, timeout=15) as response:
        if response.status != 200:
            raise RuntimeError("Agent result ingestion failed")
    return {"statusCode": 200, "body": "Agent execution result recorded"}
