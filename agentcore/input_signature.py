"""外部データと分析条件をNotebookのセル内容に紐付ける。"""
from hashlib import sha256

MARKER = "expected_input = None  # FACTORY_INPUT_SIGNATURE"

def signature(data: bytes, plan: bytes, helper: bytes = b"") -> str:
    return sha256(data+b"\x00"+plan+b"\x00"+helper).hexdigest()

def bind_source(source: str, data: bytes, plan: bytes, helper: bytes = b"") -> str:
    if source.count(MARKER) != 1:
        raise ValueError("Notebook input signature marker missing or duplicated")
    return source.replace(MARKER, f"expected_input = {signature(data,plan,helper)!r}  # FACTORY_INPUT_SIGNATURE", 1)
