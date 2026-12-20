from io import BytesIO
from unittest.mock import Mock
import pytest
from botocore.exceptions import ClientError
from shared.storage import Store

def test_s3_project_record_contract():
    client = Mock()
    store = Store(bucket="synthetic-test", client=client)
    key = "projects/index/example.json"
    data = b'{"title":"A"}'
    store.put_record(key, data)
    client.put_object.assert_called_once_with(
        Bucket="synthetic-test", Key=key, Body=data,
        ContentType="application/json", IfNoneMatch="*"
    )
    client.get_object.return_value = {"Body":BytesIO(data),"ContentType":"application/json"}
    assert store.read_bytes(key) == data
    assert client.get_object.return_value["Body"].closed
    client.get_paginator.return_value.paginate.return_value = [
        {"Contents":[{"Key":"projects/index/b.json"}]},
        {"Contents":[{"Key":"projects/index/a.json"},{"Key":"projects/index/tmp"}]},
    ]
    assert store.list_keys("projects/index/") == ["projects/index/a.json","projects/index/b.json"]
    client.get_paginator.assert_called_once_with("list_objects_v2")
    client.get_paginator.return_value.paginate.assert_called_once_with(
        Bucket="synthetic-test", Prefix="projects/index/", Delimiter="/"
    )

def test_s3_conflict_does_not_overwrite():
    client = Mock()
    client.put_object.side_effect = ClientError({"Error":{"Code":"PreconditionFailed"}}, "PutObject")
    store = Store(bucket="synthetic-test", client=client)
    with pytest.raises(FileExistsError):
        store.put_record("projects/index/existing.json",b"{}")

def test_read_budget(tmp_path):
    store=Store(root=tmp_path)
    source=tmp_path/"source"
    source.write_bytes(b"abc")
    store.put("private/data",source)
    with pytest.raises(ValueError,match="budget"):
        store.read_bytes("private/data",max_bytes=2)
