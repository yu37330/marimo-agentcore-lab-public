"""公開用成果物と非公開ソースを別prefixで管理する。"""
import mimetypes
import os
from tempfile import NamedTemporaryFile
from pathlib import Path, PurePosixPath
from uuid import UUID

PUBLIC_VIEWS = frozenset({"dashboard", "report", "slides"})
ROOT = Path(os.environ.get("LOCAL_ARTIFACT_ROOT", ".local")).resolve()

def safe_key(analysis_id: UUID, view: str, path: str) -> str:
    parts = path.split("/")
    if view not in PUBLIC_VIEWS or not path or any(
        p in ("", ".", "..") or "\\" in p or ":" in p or "\x00" in p for p in parts
    ):
        raise ValueError("Invalid artifact path")
    return f"artifacts/{analysis_id}/{view}/{PurePosixPath(path)}"

def mime_type(path: str) -> str:
    suffix = Path(path).suffix.lower()
    return {".js": "text/javascript", ".mjs": "text/javascript",
            ".wasm": "application/wasm", ".json": "application/json"}.get(
        suffix, mimetypes.guess_type(path)[0] or "application/octet-stream"
    )

class Store:
    def __init__(self, bucket=None, root=None, client=None):
        self.bucket = bucket or os.environ.get("ARTIFACT_BUCKET")
        self.root = Path(root or ROOT).resolve()
        if self.bucket:
            import boto3
            self.client = client or boto3.client("s3")

    def put(self, key: str, file: Path):
        if self.bucket:
            self.client.upload_file(str(file), self.bucket, key,
                ExtraArgs={"ContentType": mime_type(key)})
        else:
            dst = self.root / key
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(file.read_bytes())

    def get(self, key: str):
        if self.bucket:
            from botocore.exceptions import ClientError
            try:
                obj = self.client.get_object(Bucket=self.bucket, Key=key)
            except ClientError as exc:
                if exc.response["Error"]["Code"] in {"NoSuchKey", "404", "NotFound"}:
                    raise FileNotFoundError(key) from exc
                raise
            return obj["Body"], obj.get("ContentType") or mime_type(key)
        path = self.root / key
        return path.open("rb"), mime_type(key)

    def read_bytes(self, key: str, max_bytes: int = 16 * 1024 * 1024) -> bytes:
        body, _ = self.get(key)
        try:
            data = body.read(max_bytes + 1)
        finally:
            body.close()
        if len(data) > max_bytes:
            raise ValueError("Object exceeds read budget")
        return data

    def put_record(self, key: str, data: bytes):
        # Record files are immutable. The key is constructed from server-side UUIDs.
        if self.bucket:
            from botocore.exceptions import ClientError
            try:
                self.client.put_object(Bucket=self.bucket, Key=key, Body=data,
                    ContentType="application/json", IfNoneMatch="*")
            except ClientError as exc:
                if exc.response["Error"]["Code"] in {"PreconditionFailed", "412"}:
                    raise FileExistsError(key) from exc
                raise
        else:
            dst = self.root / key
            dst.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
                temp = Path(tmp.name)
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            try:
                os.link(temp, dst)
            finally:
                temp.unlink(missing_ok=True)

    def list_keys(self, prefix: str) -> list[str]:
        # Each catalog is a flat collection of immutable JSON records.
        if self.bucket:
            pages = self.client.get_paginator("list_objects_v2").paginate(
                Bucket=self.bucket, Prefix=prefix, Delimiter="/")
            return sorted(obj["Key"] for page in pages for obj in page.get("Contents", [])
                          if obj["Key"].endswith(".json"))
        path = self.root / prefix
        return sorted(p.relative_to(self.root).as_posix() for p in path.glob("*.json") if p.is_file())

    def publish(self, analysis_id: UUID, view: str, directory: Path):
        for file in sorted(directory.rglob("*")):
            if file.is_file():
                self.put(safe_key(analysis_id, view, file.relative_to(directory).as_posix()), file)
