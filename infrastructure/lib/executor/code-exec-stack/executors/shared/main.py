import hashlib
import subprocess
import tempfile
import json
import sys
import os
import boto3
from flask import Flask, request
from helpers import *

app = Flask(__name__)

lambda_name = os.environ["LAMBDA_FUNCTION_NAME"]
lambda_client = boto3.client("lambda")


@app.route("/")
def test_route():
    return "Hello, World!"


@app.route("/execute", methods=["POST"])
def execute_code():
    try:
        payload = json.loads(request.data.decode("utf-8"))
        code = payload.get("userCode", "")
        question_id = payload.get("questionID", "")

        question = get_question_by_id(question_id)
        results = run_code_against_tests(code, question.testCases, question.testAnswers)
        
        new_payload = payload.copy()
        new_payload.pop("userCode", None)
        new_payload["executedCodeHash"] = hashlib.sha256(code.encode()).hexdigest()
        new_payload["results"] = results
        response = lambda_client.invoke(
            FunctionName=lambda_name,
            InvocationType="RequestResponse",
            Payload=json.dumps(new_payload).encode(),
        )
        result_response = json.loads(response["Payload"].read())
        if response.get("FunctionError") or result_response.get("statusCode", 500) >= 400:
            raise RuntimeError("Results manager rejected execution output")
        return "Executed", 200
    except Exception as e:
        print(f"Error: {e}")
        return f"Internal Server Error {e}", 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=80)
