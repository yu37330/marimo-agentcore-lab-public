"""HITLの承認済み条件から実際のmarimo NotebookとPreparedダッシュボードを生成する。"""
import json
import os
import subprocess
import sys
import shutil
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from importlib.metadata import version
from shared.investigation_contracts import NotebookVersion
from shared.iteration_recipe import ROOT,HELPERS,iteration_recipe_digest
from examples.investigation_engine import execute
from agentcore.input_signature import bind_source,signature
from agentcore.quality import prepared_index,report_values

def studio(work,*args):
    # 親プロセスの実モデル/AWS環境やPYTHONPATHを引き継がない。
    # 固定コード用の環境制限であって、OSレベルのサンドボックスではない。
    allowed={"HOME","PATH","LANG","LC_ALL","LC_CTYPE","TZ","TMPDIR","UV_CACHE_DIR",
        "UV_PYTHON_INSTALL_DIR","XDG_CACHE_HOME","MARIMO_STUDIO_CACHE_DIR","DENO_DIR"}
    env={k:v for k,v in os.environ.items() if k in allowed}
    env["UV_OFFLINE"]="1"
    env["DENO_NO_UPDATE_CHECK"]="1"
    timeout=shutil.which("timeout")
    cli=Path(sys.executable).parent/"marimo-studio"
    if not timeout or not cli.is_file():raise ValueError("Local timeout and locked Studio CLI required")
    subprocess.run([timeout,"--kill-after=8s","360s",str(cli),*args,"--target","analysis.py"],
        cwd=work,env=env,check=True,timeout=375)

def render_iteration(repo,case,proposal,notebook_id,ctx,data):
    if os.name=="nt" or repo.store.bucket or os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN"):
        raise ValueError("Iteration export requires local Linux/WSL")
    for package,expected in {"marimo":"0.25.2","marimo-studio":"0.4.2","marimo-lens":"0.2.6","marimo-export":"0.2.2"}.items():
        if version(package)!=expected:raise ValueError("Review official package compatibility before export")
    if ctx!=case.dataset or sha256(data).hexdigest()!=proposal.data_sha256 or iteration_recipe_digest()!=proposal.recipe_sha256:
        raise ValueError("Approved snapshot or recipe changed")
    expected=execute(ctx,data,proposal.analysis)
    report=expected.model_dump(mode="json")
    prefix=f"projects/{case.project_id}/investigation-notebooks/{case.investigation_id}/{notebook_id}"
    if (repo.store.root/prefix).exists() or (repo.store.root/f"artifacts/{notebook_id}").exists():
        raise FileExistsError("Notebook version already exists")
    with TemporaryDirectory(prefix="investigation-notebook-") as tmp:
        work=Path(tmp)
        for name in HELPERS:
            dest=work/name;dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(ROOT/name,dest)
        helper=b"\x00".join((work/name).read_bytes() for name in HELPERS)
        config=json.dumps({"dataset":ctx.model_dump(mode="json"),"analysis":proposal.analysis.model_dump(mode="json"),"helpers":list(HELPERS),
            "plan_sha256":proposal.plan_sha256,"parent_notebook_id":str(proposal.parent_notebook_id) if proposal.parent_notebook_id else None},
            ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
        (work/"snapshot.bin").write_bytes(data);(work/"iteration.json").write_bytes(config)
        source=bind_source((ROOT/"examples/iteration_notebook.py").read_text(encoding="utf-8"),data,config,helper)
        (work/"analysis.py").write_text(source,encoding="utf-8",newline="\n")
        for name in ("pyproject.toml","uv.lock"):shutil.copy2(ROOT/name,work/name)
        # 公式のReact Starterから単一状態のビューを生成する。
        studio(work,"view","create","dashboard","--starter","marimo-studio/react:default")
        app=work/"studio/analysis/dashboard/src/App.tsx"
        text=app.read_text(encoding="utf-8")
        title='const VIEW_TITLE = "Dashboard";'
        if text.count(title)!=1 or '</section>' not in text:raise ValueError("Review changed Studio starter")
        app.write_text(text.replace(title,'const VIEW_TITLE = "共同分析 — 検証結果";',1).replace('</section>','<div hidden><span mo-value="report" /></div></section>',1),encoding="utf-8")
        studio(work,"view","export","dashboard","--output","dist/dashboard","--runtime","zero-python")
        directory=work/"dist/dashboard"
        doc=prepared_index(directory,"dashboard");values=report_values(doc)
        if len(values)!=1 or values[doc["default_state"]]!=report or not (directory/"index.html").is_file():
            raise ValueError("Prepared report differs from independent calculation")
        if iteration_recipe_digest()!=proposal.recipe_sha256:raise ValueError("Recipe changed during export")
        metrics=json.dumps(report,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
        (work/"metrics.json").write_bytes(metrics)
        result=NotebookVersion(notebook_id=notebook_id,parent_notebook_id=proposal.parent_notebook_id,
            data_sha256=ctx.data_sha256,plan_sha256=proposal.plan_sha256,recipe_sha256=proposal.recipe_sha256,
            source_sha256=sha256((work/"analysis.py").read_bytes()).hexdigest(),report_sha256=sha256(metrics).hexdigest(),
            input_signature=signature(data,config,helper),dashboard_path=f"/artifacts/{notebook_id}/dashboard/index.html")
        # 固定ソース・データ・計算条件を非公開prefixへ保存。検証成功後のみ成果物を公開する。
        for name in (*HELPERS,"snapshot.bin","iteration.json","analysis.py","metrics.json","pyproject.toml","uv.lock"):
            repo.store.put(f"{prefix}/{name}",work/name)
        for p in (work/"studio").rglob("*"):
            if p.is_file() and not any(x in ("node_modules",".git") for x in p.parts):
                repo.store.put(f"{prefix}/{p.relative_to(work).as_posix()}",p)
        repo.store.publish(notebook_id,"dashboard",directory)
        repo.store.put_record(f"{prefix}/receipt.json",result.model_dump_json().encode("utf-8"))
        return expected,result
