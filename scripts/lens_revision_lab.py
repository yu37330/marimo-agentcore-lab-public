"""公式Lens/Pairで固定の追加分析を実行するローカル検証ラボ。
保存済み任意コードは実行しない。LLM・AWS・外部公開は使わない。
"""
import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from textwrap import dedent
from urllib.parse import urlsplit

from agentcore.exporter import PROJECT, export_views
from agentcore.input_signature import bind_source
from agentcore.quality import verify_static_report
from examples.measurement_fixture import fixture_bytes
from examples.measurement_engine import research_measurements
from examples.lens_revision_engine import focus_for_request, revise_report
from shared.contracts import AnalysisPlan

HELPERS=("measurement_contracts.py","measurement_engine.py","lens_revision_engine.py")
FOCUS_MARKER="focus_equipment = None  # FACTORY_LENS_FOCUS"
def local_only():
    if os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN"):
        raise ValueError("Lens revision lab is local synthetic-only")

def source_for(work,focus=None):
    src=(PROJECT/"examples"/"lens_workbench.py").read_text(encoding="utf-8")
    if src.count(FOCUS_MARKER)!=1:
        raise ValueError("Unexpected template")
    if focus is not None:
        if focus not in ("A","B","C","D"):
            raise ValueError("Unsupported focus")
        src=src.replace(FOCUS_MARKER,f"focus_equipment = {focus!r}  # FACTORY_LENS_FOCUS")
    data=(work/"measurements.json").read_bytes()
    plan=(work/"plan.json").read_bytes()
    blobs=[(work/name).read_bytes() for name in HELPERS]
    return bind_source(src,data,plan,b"\x00".join(blobs))

def prepare(output, parent_workspace=None):
    local_only()
    output=output.resolve()
    data=fixture_bytes()
    if parent_workspace is not None:
        # 以前の合成プロジェクトからデータだけを再利用。保存済みsourceは信用しない。
        if (parent_workspace/"measurements.json").read_bytes()!=data:
            raise ValueError("Only the fixed synthetic fixture is supported")
    output.mkdir(parents=True,exist_ok=False)
    (output/"measurements.json").write_bytes(data)
    (output/"plan.json").write_text(AnalysisPlan(kind="measurement_research").model_dump_json(),encoding="utf-8")
    for name in HELPERS:
        shutil.copy2(PROJECT/"examples"/name,output/name)
    for name in ("pyproject.toml","uv.lock"):
        shutil.copy2(PROJECT/name,output/name)
    (output/"analysis.py").write_text(source_for(output),encoding="utf-8",newline="\n")
    (output/"origin.json").write_text(json.dumps({"data_sha256":sha256(data).hexdigest(),"synthetic_only":True,
        "parent_workspace":parent_workspace.name if parent_workspace else None}),encoding="utf-8")
    return output

def verify_input(work):
    local_only()
    if (work/"measurements.json").read_bytes()!=fixture_bytes():
        raise ValueError("Unexpected synthetic snapshot")
    for name in HELPERS:
        if (work/name).read_bytes()!=(PROJECT/"examples"/name).read_bytes():
            raise ValueError("Helper changed")
    expected=AnalysisPlan(kind="measurement_research")
    # 新しい任意フィールドを持たない旧版の正当な計画も読み込める。
    if AnalysisPlan.model_validate_json((work/"plan.json").read_bytes())!=expected:
        raise ValueError("Unexpected plan")
    origin=json.loads((work/"origin.json").read_text(encoding="utf-8"))
    if origin["data_sha256"]!=sha256(fixture_bytes()).hexdigest() or origin["synthetic_only"] is not True:
        raise ValueError("Unexpected origin")

def cell_body(source):
    """テンプレートの対象セルを抽出する。marimoのreturnはセル本体には含めない。"""
    tree=ast.parse(source)
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and "focus_equipment = " in (ast.get_source_segment(source,n) or "")]
    if len(nodes)!=1 or not isinstance(nodes[0].body[-1],ast.Return):
        raise ValueError("Unexpected focus cell")
    lines=source.splitlines()
    node=nodes[0]
    return dedent("\n".join(lines[node.body[0].lineno-1:node.body[-1].lineno-1])).strip()

def same_code(a,b):
    return ast.dump(ast.parse(a),include_attributes=False)==ast.dump(ast.parse(b),include_attributes=False)

class Pair:
    def __init__(self,url,session,work,token_file):
        verify_input(work)
        address=urlsplit(url)
        if address.scheme!="http" or address.hostname not in ("127.0.0.1","localhost","::1") or address.username or address.password or address.query or address.fragment:
            raise ValueError("Dedicated authenticated loopback server required")
        if not token_file.is_file():
            raise ValueError("Token file required")
        cli=str(Path(sys.executable).parent/"marimo")
        self.work=work.resolve()
        auth=["--token-file",str(token_file.resolve())]
        def command(args,code=None):
            proc=subprocess.run([cli,"pair",*args,"--url",url,*auth],input=code,text=True,encoding="utf-8",capture_output=True,timeout=60)
            if proc.returncode and not proc.stdout.strip().startswith("{"):
                raise RuntimeError("Pair CLI failed: "+proc.stderr[-1000:])
            return json.loads(proc.stdout)
        listing=command(["notebook","list"])
        matches=[nb for nb in listing["notebooks"] if Path(nb["path"]).resolve()==self.work/"analysis.py" and any(s["session_id"]==session for s in nb["sessions"])]
        if len(matches)!=1:
            raise ValueError("Incorrect notebook session")
        self.command=command
        self.session=session
    def execute(self,code):
        value=self.command(["execute","--session",self.session,"--code-file","-"],code)
        if not value.get("success"):
            raise RuntimeError("Pair command failed: "+str(value.get("stderr",""))[-1000:])
        return value["stdout"]
    def json(self,code):
        return json.loads(self.execute(code).strip().splitlines()[-1])

CONNECT="""import json
import marimo._code_mode as cm
from marimo._core.document import code_hash
import marimo_lens
ctx=cm.get_context()
mounted=marimo_lens.agent.connect(ctx)
context=mounted.context()
"""
def read_request(pair, *, chat_note=None):
    pair.execute("import marimo._code_mode as cm\nhelp(cm)")
    if chat_note is not None:
        focus_for_request(chat_note)
        pair.execute(CONNECT+f"mounted.open_request({chat_note!r})")
    # selectionの時は選択されたproducerだけを確認する。
    return pair.json(CONNECT+"""
request=context.request
selection=context.current
refs=request["cells"] if request else []
if selection is not None and request and request["channel"]!="chat":
    refs=selection["cells"]
cells=[{"id":r["id"],"code":ctx.cells[r["id"]].code,"status":ctx.cells[r["id"]].status,
        "code_hash":str(code_hash(ctx.cells[r["id"]].code)),"captured_hash":r.get("codeHash")} for r in refs]
if request and request["channel"]=="chat" and not cells:
    cells=[{"id":c.id,"code":c.code,"status":c.status,"code_hash":str(code_hash(c.code)),"captured_hash":None} for c in ctx.cells if "FACTORY_LENS_FOCUS" in c.code]
print(json.dumps({"identity":mounted.identity,"revision":context.revision,"request":request,
    "selection":selection,"cells":cells},ensure_ascii=False))
""")

def apply_revision(pair,*,chat_note=None):
    if (pair.work/"revision.json").exists():
        raise FileExistsError("Revision already completed")
    state=read_request(pair,chat_note=chat_note)
    request=state["request"]
    selection=state["selection"]
    if not request:
        raise ValueError("No open Lens request")
    if request["channel"]=="chat":
        if chat_note is None:
            raise ValueError("Explicit chat note required")
        note=chat_note
    elif request["channel"]=="selection":
        if selection is None or selection["id"]!=request["id"]:
            raise ValueError("No matching selected target")
        note=selection.get("note")
    else:
        raise ValueError("Unsupported request channel")
    focus=focus_for_request(note)
    matches=[c for c in state["cells"] if same_code(c["code"],cell_body(source_for(pair.work)))]
    if len(matches)!=1:
        raise ValueError("Selection does not identify the trusted quality comparison cell")
    cell=matches[0]
    if request["channel"]=="selection" and not cell["captured_hash"]:
        raise ValueError("Selection has no captured code hash")
    if cell["status"]!="idle" or (cell["captured_hash"] and cell["captured_hash"]!=cell["code_hash"]):
        raise ValueError("Selection or cell is stale")
    new=cell_body(source_for(pair.work,focus))
    # 実際のセルを読み直し、期待した本体以外は編集しない。
    pair.execute(CONNECT+f"""
assert mounted.identity=={state['identity']!r} and context.revision=={state['revision']!r}
assert context.request["id"]=={request['id']!r}
async with cm.get_context() as edit_ctx:
    cell=edit_ctx.cells[{cell['id']!r}]
    assert cell.code=={cell['code']!r} and cell.status=="idle"
    edit_ctx.edit_cell(cell.id,{new!r})
    edit_ctx.run_cell(cell.id)
""")
    # 検証は実行が完了した次の呼び出しで行う。
    observed=pair.json(CONNECT+f"""
cell=ctx.cells[{cell['id']!r}]
assert cell.status=="idle" and not cell.errors
assert focus_equipment=={focus!r}
print(json.dumps({{"report":report,"chart_title":quality_chart.layout.title.text,"cell":cell.id,"code":cell.code}},ensure_ascii=False))
""")
    expected=revise_report(research_measurements(fixture_bytes()),focus)
    if observed["report"]!=expected or not same_code(observed["code"],new):
        raise ValueError("Live revision verification failed")
    if not observed["chart_title"].startswith(f"設備{focus}"):
        raise ValueError("Incorrect live chart focus")
    # 実際のLensを解決。見た目ではなく実測値・コードの検証に限定する。
    receipt=pair.json(CONNECT+f"""
assert mounted.identity=={state['identity']!r}
assert context.revision=={state['revision']!r} and context.request["id"]=={request['id']!r}
cell=ctx.cells[{cell['id']!r}]
assert cell.status=="idle" and not cell.errors
diagnostics=mounted.check()
assert not any(x["severity"]=="warning" and (x["cellId"]==cell.id or x["requestId"]=={request['id']!r} or (x["cellId"] is None and x["requestId"] is None)) for x in diagnostics),diagnostics
mounted.reveal(cell.id,duration_ms=4000,label="品質の時系列",message="保存済みの同じ測定データで追加分析しました。")
resolved=mounted.resolve({request['id']!r},expected_revision=context.revision,summary="設備{focus}の不良率推移と管理限界を表示し、元データ・計算値・セル実行を確認しました。")
print(json.dumps({{"resolved":resolved,"diagnostics":diagnostics}},ensure_ascii=False))
""")
    record={"focus":focus,"note":note,"request_id":request["id"],"channel":request["channel"],
        "selection_id":selection["id"] if selection is not None and request["channel"]!="chat" else None,
        "lens_identity":state["identity"],"request_revision":state["revision"],"cell_id":cell["id"],
        "data_sha256":sha256(fixture_bytes()).hexdigest(),"live_verified":True,"receipt":receipt,"report":expected}
    with (pair.work/"revision.json").open("x",encoding="utf-8") as f:
        json.dump(record,f,ensure_ascii=False,indent=2)
    return record

def export_revision(work,output):
    verify_input(work)
    record=json.loads((work/"revision.json").read_text(encoding="utf-8"))
    focus=focus_for_request(record["note"])
    expected=revise_report(research_measurements(fixture_bytes()),focus)
    if not record["live_verified"] or record["focus"]!=focus or record["report"]!=expected or record["data_sha256"]!=sha256(fixture_bytes()).hexdigest():
        raise ValueError("Revision record mismatch")
    output=output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    for name in (*HELPERS,"measurements.json","plan.json","pyproject.toml","uv.lock","origin.json","revision.json"):
        shutil.copy2(work/name,output/name)
    # 検証済みの固定編集内容からPrepared用の信頼済みNotebookを組み立てる。
    # liveの任意コードやLens widgetは再実行しない。
    (output/"analysis.py").write_text(source_for(output,focus),encoding="utf-8",newline="\n")
    export_views(output,AnalysisPlan(kind="measurement_research"),static_title="Lens Quality Revision")
    verify_static_report(output,expected)
    (output/"manifest.json").write_text(json.dumps({"live_verified":True,"studio_verified":True,
        "data_sha256":record["data_sha256"],"source_sha256":sha256((output/"analysis.py").read_bytes()).hexdigest(),
        "revision_sha256":sha256((output/"revision.json").read_bytes()).hexdigest()}),encoding="utf-8")
    return expected

def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("prepare");a.add_argument("--output",type=Path,required=True);a.add_argument("--parent-workspace",type=Path)
    b=sub.add_parser("apply");b.add_argument("--work",type=Path,required=True);b.add_argument("--url",required=True)
    b.add_argument("--session",required=True);b.add_argument("--token-file",type=Path,required=True);b.add_argument("--chat-note")
    c=sub.add_parser("export");c.add_argument("--work",type=Path,required=True);c.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    if args.command=="prepare":
        print(prepare(args.output,args.parent_workspace))
    elif args.command=="apply":
        print(json.dumps(apply_revision(Pair(args.url,args.session,args.work,args.token_file),chat_note=args.chat_note),ensure_ascii=False))
    else:
        print(json.dumps(export_revision(args.work,args.output),ensure_ascii=False))
if __name__=="__main__":
    main()
