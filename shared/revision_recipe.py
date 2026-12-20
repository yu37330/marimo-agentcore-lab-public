"""再利用レシピの版をソースと依存関係の内容から識別する。"""
from hashlib import sha256
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
RECIPE_FILES=("examples/lens_workbench.py","examples/lens_revision_engine.py",
    "examples/measurement_contracts.py","examples/measurement_engine.py",
    "agentcore/exporter.py","agentcore/input_signature.py","agentcore/quality.py",
    "shared/revision_recipe.py","shared/contracts.py","examples/measurement_fixture.py","pyproject.toml","uv.lock")

def recipe_digest():
    h=sha256()
    h.update(b"quality-focus-recipe-v1\x00")
    for name in RECIPE_FILES:
        # GitのWindows/Linux改行変換は同じソース版として扱う。
        h.update(name.encode()+b"\x00"+(ROOT/name).read_text(encoding="utf-8").encode()+b"\x00")
    return h.hexdigest()
