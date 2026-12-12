import boto3
import pytest
from botocore.stub import Stubber
from codesensei_agents.store import DynamoStore, Conflict


def test_dynamodb_create_uses_condition_and_consistent_read():
    resource = boto3.resource("dynamodb", region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test")
    store = DynamoStore.__new__(DynamoStore)
    store.table = resource.Table("AgentStateTable")
    with Stubber(resource.meta.client) as stub:
        stub.add_response("put_item", {}, {
            "TableName": "AgentStateTable", "Item": {"pk": "key", "version": 1, "document": '{"value": 1, "version": 1}'},
            "ConditionExpression": "attribute_not_exists(pk)"})
        assert store.put("key", {"value": 1}, 0)["version"] == 1
        stub.add_response("get_item", {"Item": {"document": {"S": '{"value": 1, "version": 1}'}}},
                          {"TableName": "AgentStateTable", "Key": {"pk": "key"}, "ConsistentRead": True})
        assert store.get("key")["value"] == 1
        stub.assert_no_pending_responses()


def test_dynamodb_stale_write_maps_to_conflict():
    resource = boto3.resource("dynamodb", region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test")
    store = DynamoStore.__new__(DynamoStore)
    store.table = resource.Table("AgentStateTable")
    with Stubber(resource.meta.client) as stub:
        stub.add_client_error("put_item", "ConditionalCheckFailedException", expected_params={
            "TableName": "AgentStateTable", "Item": {"pk": "key", "version": 3, "document": '{"version": 3}'},
            "ConditionExpression": "#v = :expected", "ExpressionAttributeNames": {"#v": "version"},
            "ExpressionAttributeValues": {":expected": 2}})
        with pytest.raises(Conflict):
            store.put("key", {}, 2)
        stub.assert_no_pending_responses()
