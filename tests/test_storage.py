from uuid import uuid4
import pytest
from shared.storage import Store, safe_key, mime_type

@pytest.mark.parametrize("path",["../secret", "a/../../b", "/index.html", "a\\b", "a//b", "a:b"])
def test_reject_path(path):
    with pytest.raises(ValueError):
        safe_key(uuid4(), "dashboard", path)

def test_reject_private_workspace():
    with pytest.raises(ValueError):
        safe_key(uuid4(), "notebook", "analysis.py")

def test_roundtrip(tmp_path):
    file=tmp_path/"index.html"
    file.write_text("<h1>example</h1>", encoding="utf-8")
    store=Store(root=tmp_path/"storage")
    key=safe_key(uuid4(),"dashboard","index.html")
    store.put(key,file)
    body, content_type=store.get(key)
    with body:
        assert body.read()==file.read_bytes()
    assert content_type=="text/html"
    assert mime_type("a.js")=="text/javascript"
