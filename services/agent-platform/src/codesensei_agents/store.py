"""Durable documents with optimistic concurrency; SQLite locally, DynamoDB on AWS."""
import json
import os
import sqlite3
from pathlib import Path
from typing import Protocol
from contextlib import contextmanager


class Conflict(RuntimeError):
    pass


class Store(Protocol):
    def get(self, key: str) -> dict | None: ...
    def put(self, key: str, value: dict, expected: int) -> dict: ...


def document_at_version(value, expected):
    document = {**value, "version": expected + 1}
    if len(json.dumps(document).encode()) > 320 * 1024:
        raise ValueError("Assessment state budget exhausted")
    return document


class SQLiteStore:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS documents (key TEXT PRIMARY KEY, version INTEGER NOT NULL, data TEXT NOT NULL)")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, key):
        with self.connect() as db:
            row = db.execute("SELECT data FROM documents WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key, value, expected):
        document = document_at_version(value, expected)
        with self.connect() as db:
            if expected == 0:
                try:
                    db.execute("INSERT INTO documents VALUES (?, ?, ?)", (key, 1, json.dumps(document)))
                except sqlite3.IntegrityError as exc:
                    raise Conflict("Document already exists") from exc
            else:
                result = db.execute("UPDATE documents SET version=?, data=? WHERE key=? AND version=?",
                                    (expected + 1, json.dumps(document), key, expected))
                if result.rowcount != 1:
                    raise Conflict("Concurrent update; retry with current state")
        return document


class DynamoStore:
    def __init__(self, table_name):
        import boto3
        self.table = boto3.resource("dynamodb").Table(table_name)

    def get(self, key):
        item = self.table.get_item(Key={"pk": key}, ConsistentRead=True).get("Item")
        return json.loads(item["document"]) if item else None

    def put(self, key, value, expected):
        from botocore.exceptions import ClientError
        document = document_at_version(value, expected)
        args = {"Item": {"pk": key, "version": expected + 1, "document": json.dumps(document)}}
        if expected:
            args.update(ConditionExpression="#v = :expected", ExpressionAttributeNames={"#v": "version"},
                        ExpressionAttributeValues={":expected": expected})
        else:
            args["ConditionExpression"] = "attribute_not_exists(pk)"
        try:
            self.table.put_item(**args)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise Conflict("Concurrent update; retry with current state") from exc
            raise
        return document


def configured_store():
    backend = os.getenv("CODESENSEI_STORE", "sqlite")
    if backend == "dynamodb":
        return DynamoStore(os.environ["AGENT_STATE_TABLE"])
    if backend != "sqlite":
        raise ValueError("CODESENSEI_STORE must be sqlite or dynamodb")
    return SQLiteStore(os.getenv("CODESENSEI_SQLITE_PATH", ".local/agents.sqlite3"))


def state_key(user_id, assessment_id):
    # JSON encoding avoids ambiguous keys when identifiers contain delimiters.
    return json.dumps(["assessment", user_id, assessment_id], separators=(",", ":"))
