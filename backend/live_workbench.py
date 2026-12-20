"""明示opt-inのローカル専用liveセッション管理。任意コードの隔離環境ではない。"""
from dataclasses import dataclass
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
from threading import RLock
import time
from typing import Literal
from uuid import UUID,uuid4
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel,ConfigDict,Field
from agentcore.exporter import studio
from examples.measurement_fixture import fixture_bytes
from examples.lens_revision_engine import focus_for_request
from scripts.lens_revision_lab import prepare,Pair,apply_revision,CONNECT
from scripts.import_lens_revision import import_revision
from shared.contracts import RunRecord
from shared.template_library import require_local

TTL_SECONDS=600
logger=logging.getLogger(__name__)
ACTIVE=("ready","edited")

class LiveConflict(ValueError):
    pass

class LiveStart(BaseModel):
    model_config=ConfigDict(extra="forbid")
    parent_analysis_id: UUID

class LiveApply(BaseModel):
    model_config=ConfigDict(extra="forbid")
    chat_note: str | None=Field(default=None,max_length=100)

class LiveView(BaseModel):
    session_id: UUID
    project_id: UUID
    parent_analysis_id: UUID
    status: Literal["ready","edited","saved","closed","expired","failed"]
    expires_at: datetime
    editor_url: str | None=None
    focus: str | None=None
    saved_analysis_id: UUID | None=None

@dataclass
class Session:
    id: UUID
    pid: UUID
    parent: UUID
    root: Path
    work: Path
    token_file: Path
    process: subprocess.Popen
    url: str
    deadline: datetime
    status: str="ready"
    focus: str | None=None
    saved: RunRecord | None=None

def now():
    return datetime.now(timezone.utc)

def child_env():
    # 実モデルやAWSの環境変数は引き継がない。OSユーザー/ファイル権限は分離されない。
    allowed={"HOME","PATH","LANG","LC_ALL","LC_CTYPE","TZ","TMPDIR","UV_CACHE_DIR",
             "UV_PYTHON_INSTALL_DIR","XDG_CACHE_HOME","MARIMO_STUDIO_CACHE_DIR"}
    return {k:v for k,v in os.environ.items() if k in allowed}

def terminate_owned(process):
    if process.poll() is not None:
        return
    # 起動時の専用プロセスグループだけを停止する。
    try:
        os.killpg(process.pid,signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        process.wait(timeout=5)

def launch(work,token_file):
    cli=Path(sys.executable).parent/"marimo"
    timeout=shutil.which("timeout")
    if not timeout or not cli.is_file():
        raise RuntimeError("Linux timeout and locked marimo are required")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    url=f"http://127.0.0.1:{port}"
    process=subprocess.Popen([timeout,"--kill-after=8s",str(TTL_SECONDS),str(cli),"edit",str(work/"analysis.py"),
        "--host","127.0.0.1","--port",str(port),"--headless","--token-password-file",str(token_file),
        "--no-sandbox","--skip-update-check"],cwd=work,env=child_env(),stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,start_new_session=True)
    try:
        with httpx.Client(trust_env=False,timeout=1) as client:
            for _ in range(40):
                if process.poll() is not None:
                    raise RuntimeError("Notebook server exited")
                try:
                    if client.get(url).status_code in (200,302,303,307,401,403):
                        return process,url
                except httpx.RequestError:
                    pass
                time.sleep(.25)
        raise RuntimeError("Notebook server did not become ready")
    except BaseException:
        terminate_owned(process)
        raise

def pair_for(session):
    # 外部入力でURL・path・session IDを指定させない。
    cli=Path(sys.executable).parent/"marimo"
    p=subprocess.run([str(cli),"pair","notebook","list","--url",session.url,"--token-file",str(session.token_file)],
        capture_output=True,text=True,encoding="utf-8",timeout=20,check=True,env=child_env())
    listing=json.loads(p.stdout)
    ids=[s["session_id"] for n in listing["notebooks"] if Path(n["path"]).resolve()==session.work/"analysis.py" for s in n["sessions"]]
    if len(ids)!=1:
        raise LiveConflict("Open exactly one Studio editor tab and wait for the notebook")
    return Pair(session.url,ids[0],session.work,session.token_file)

class LiveManager:
    def __init__(self):
        self.lock=RLock()
        self.current: Session | None=None

    def _stop(self,s):
        terminate_owned(s.process)
        s.token_file.unlink(missing_ok=True)

    def _refresh(self,s):
        if s.status in ACTIVE and (s.process.poll() is not None or now()>=s.deadline):
            self._stop(s)
            if s.status=="ready":s.status="expired"
            # 編集済みreceiptは期限後も同一プロセス内で保存可能。

    def _view(self,s):
        self._refresh(s)
        url=None
        if s.status in ACTIVE and s.process.poll() is None and s.token_file.is_file():
            url=s.url+"/?"+urlencode({"access_token":s.token_file.read_text(encoding="utf-8")})
        return LiveView(session_id=s.id,project_id=s.pid,parent_analysis_id=s.parent,status=s.status,
            expires_at=s.deadline,editor_url=url,focus=s.focus,saved_analysis_id=s.saved.analysis_id if s.saved else None)

    def _get(self,repo,pid,sid):
        require_local(repo)
        s=self.current
        if s is None or s.id!=sid or s.pid!=pid or s.root!=repo.store.root:
            raise FileNotFoundError("Live session not found")
        self._refresh(s)
        return s

    def get(self,repo,pid):
        require_local(repo)
        repo.project(pid)
        with self.lock:
            s=self.current
            return self._view(s) if s and s.pid==pid and s.root==repo.store.root else None

    def start(self,repo,pid,parent_id):
        require_local(repo)
        with self.lock:
            parent=repo.run(pid,parent_id)
            if not parent.result.plan or parent.result.plan.kind!="measurement_research" or parent.result.mode!="demo":
                raise LiveConflict("Choose a synthetic measurement analysis")
            parent_work=repo.store.root/"workspaces"/str(parent_id)
            data=repo.store.read_bytes(f"workspaces/{parent_id}/measurements.json")
            if data!=fixture_bytes() or sha256(data).hexdigest()!=parent.result.data_sha256:
                raise LiveConflict("Unexpected measurement snapshot")
            old=self.current
            if old:
                self._refresh(old)
                if old.status in ACTIVE:
                    if old.pid==pid and old.parent==parent_id and old.root==repo.store.root:
                        return self._view(old)
                    raise LiveConflict("Close or save the existing live session first")
            sid=uuid4()
            folder=repo.store.root/"live-sessions"/str(sid)
            folder.mkdir(parents=True,exist_ok=False,mode=0o700)
            work=prepare(folder/"work",parent_work)
            token_file=folder/"token"
            try:
                studio(work,"view","create","dashboard","--starter","marimo-studio/react:default")
                studio(work,"view","build","dashboard")
                fd=os.open(token_file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"w",encoding="utf-8") as f:f.write(secrets.token_urlsafe(32))
                process,url=launch(work,token_file)
            except BaseException:
                token_file.unlink(missing_ok=True)
                raise
            s=Session(sid,pid,parent_id,repo.store.root,work,token_file,process,url,now()+timedelta(seconds=TTL_SECONDS))
            self.current=s
            return self._view(s)

    def apply(self,repo,pid,sid,note=None):
        with self.lock:
            s=self._get(repo,pid,sid)
            if s.status!="ready":raise LiveConflict("Session is not awaiting an edit")
            if note is not None:focus_for_request(note)
            pair=pair_for(s)
            # 依頼未登録の場合は編集せず、現在のセッションを維持する。
            if note is None:
                ctx=pair.json(CONNECT+'\nprint(json.dumps({"request":context.request},ensure_ascii=False))')
                if not ctx["request"] or ctx["request"]["channel"]!="selection":
                    raise LiveConflict("Select a chart and submit a supported Lens note first")
            try:
                record=apply_revision(pair,chat_note=note)
                s.focus=record["focus"]
                s.status="edited"
                return self._view(s)
            except Exception:
                # 部分的な編集が起きた可能性があるため自動再試行しない。
                s.status="failed"
                self._stop(s)
                raise

    def save(self,repo,pid,sid):
        with self.lock:
            s=self._get(repo,pid,sid)
            if s.status=="saved" and s.saved:return s.saved
            if s.status!="edited":raise LiveConflict("Verify the Lens edit before saving")
            try:
                self._stop(s)
                s.saved=import_revision(repo,pid,s.parent,s.work)
                s.status="saved"
                return s.saved
            except Exception:
                s.status="failed"
                raise

    def close(self,repo,pid,sid):
        with self.lock:
            s=self._get(repo,pid,sid)
            self._stop(s)
            if s.status!="saved":s.status="closed"
            return self._view(s)

    def shutdown(self):
        with self.lock:
            if self.current:
                self._stop(self.current)
                if self.current.status!="saved":self.current.status="closed"
