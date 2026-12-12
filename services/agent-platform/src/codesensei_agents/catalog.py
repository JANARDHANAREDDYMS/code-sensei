"""Question lookup with explicit public-field projection."""
import json
import os
from pathlib import Path


def public_question(item):
    return {key: item.get(key) for key in ("questionId", "title", "description", "topics", "difficulty", "starterCode")}


class LocalCatalog:
    def __init__(self, path):
        self.questions = {str(q["questionId"]): q for q in json.loads(Path(path).read_text())}

    def get(self, question_id):
        return public_question(self.questions[question_id])

    def search(self, topic, difficulty, exclude):
        return [public_question(q) for q in self.questions.values()
                if topic in q["topics"] and difficulty == q["difficulty"] and q["questionId"] not in exclude][:20]


class AWSCatalog:
    def __init__(self):
        import boto3
        self.table = boto3.resource("dynamodb").Table(os.getenv("QUESTION_TABLE", "QuestionBankTable"))
        self.lambda_client = boto3.client("lambda")

    def get(self, question_id):
        item = self.table.get_item(Key={"questionId": question_id}).get("Item")
        if not item:
            raise ValueError("Question not found")
        return public_question(item)

    def search(self, topic, difficulty, exclude):
        response = self.lambda_client.invoke(FunctionName=os.environ["OPENSEARCH_LAMBDA_ARN"],
            InvocationType="RequestResponse", Payload=json.dumps({"queryData": {"topic": topic, "difficulty": difficulty}}).encode())
        result = json.loads(response["Payload"].read())
        if response.get("FunctionError") or result.get("statusCode") != 200:
            raise RuntimeError("Question search failed")
        body = result["body"]
        if isinstance(body, str):
            body = json.loads(body)
        ids = [str(q) for q in body.get("questionIds", []) if str(q) not in exclude][:20]
        questions = [self.get(qid) for qid in ids]
        return [q for q in questions if topic in q["topics"] and difficulty == q["difficulty"]]


def configured_catalog():
    path = os.getenv("CODESENSEI_QUESTIONS_PATH")
    return LocalCatalog(path) if path else AWSCatalog()
