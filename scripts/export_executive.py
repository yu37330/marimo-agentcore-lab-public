"""共通Notebookに工場長向けの別ビューを追加し、Prepared出力する。"""
import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from agentcore.exporter import studio
from agentcore.input_signature import bind_source

ROOT = Path(__file__).resolve().parents[1]

def export_executive(output: Path) -> None:
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite: {output}")
    with TemporaryDirectory(prefix="marimo-executive-") as tmp:
        work = Path(tmp)
        for filename in ("pyproject.toml", "uv.lock"):
            shutil.copy2(ROOT / filename, work / filename)
        for filename in ("analysis.py", "sample.csv"):
            shutil.copy2(ROOT / "examples" / filename, work / filename)
        (work / "plan.json").write_text('{"dimension":"equipment"}', encoding="utf-8")
        source = (work / "analysis.py").read_text(encoding="utf-8")
        (work / "analysis.py").write_text(bind_source(source,(work / "sample.csv").read_bytes(),(work / "plan.json").read_bytes()),encoding="utf-8")
        studio(work, "view", "create", "executive", "--starter", "marimo-studio/react:default")
        view = work / "studio" / "analysis" / "executive"
        for filename in ("App.tsx", "style.css"):
            shutil.copy2(ROOT / "examples" / "studio" / "executive" / filename, view / "src" / filename)
        (view / "states.yaml").write_text(
            "schema: marimo-export.states.v1\ndefault_state: matrix-000000\nmatrix:\n  threshold: [0, 20, 40]\n", encoding="utf-8"
        )
        studio(work, "view", "export", "executive", "--output", str(output), "--runtime", "zero-python")
        assert (output / "index.html").is_file()
    print(f"Prepared executive view: {output}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    export_executive(parser.parse_args().output)
