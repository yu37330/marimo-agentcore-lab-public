"""認証済みの既存liveセッションへ固定の読み取りコマンドを送る。
任意コードは受け付けない。対象Notebookは合成データの専用workspaceに限定する。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

PROBE = """import json
import marimo._code_mode as cm
import marimo_lens
import marimo_studio
help(cm)
"""
READ = """import json
import marimo._code_mode as cm
import marimo_lens
import marimo_studio
mounted=marimo_lens.agent.connect(cm.get_context())
context=mounted.context()
print(json.dumps({"exploration":report,"lens_identity":mounted.identity,"lens_revision":context.revision},ensure_ascii=False))
"""

def pair(url: str, session: str, expected_path: Path, token_file: Path | None=None) -> dict:
    address=urlsplit(url)
    if address.scheme!="http" or address.hostname not in ("localhost","127.0.0.1","::1") or address.username or address.password or address.query or address.fragment:
        raise ValueError("Use a dedicated loopback dev server")
    executable=Path(sys.executable).parent/"marimo"
    auth=["--token-file",str(token_file)] if token_file else []
    listing=subprocess.run([str(executable),"pair","notebook","list","--url",url,*auth],check=True,capture_output=True,text=True,encoding="utf-8",timeout=20)
    matches=[nb for nb in json.loads(listing.stdout)["notebooks"]
             if Path(nb["path"]).resolve()==expected_path.resolve()
             and any(s["session_id"]==session for s in nb["sessions"])]
    if len(matches)!=1:
        raise ValueError("The selected session does not match the expected synthetic notebook")
    prefix=[str(executable),"pair","execute","--url",url,"--session",session,*auth]
    def execute(code):
        proc=subprocess.run(prefix+["--code-file","-"],input=code,text=True,encoding="utf-8",capture_output=True,timeout=45,check=True)
        payload=json.loads(proc.stdout)
        if not payload.get("success"):
            raise RuntimeError("Pair command failed: "+str(payload.get("stderr",""))[:500])
        return payload
    execute(PROBE)
    result=execute(READ)
    stdout=result["stdout"]
    if not isinstance(stdout,str):
        raise RuntimeError("Review installed pair result format")
    return json.loads(stdout.strip().splitlines()[-1])

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--url",required=True)
    p.add_argument("--session",required=True)
    p.add_argument("--expected-path",type=Path,required=True)
    p.add_argument("--token-file",type=Path)
    a=p.parse_args()
    print(json.dumps(pair(a.url,a.session,a.expected_path,a.token_file),ensure_ascii=False,indent=2))
