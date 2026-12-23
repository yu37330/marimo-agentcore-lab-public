"""承認対象の固定レシピ。実行時に同じコード・依存版であることを確認。"""
from hashlib import sha256
from pathlib import Path
from examples.investigation_engine import FILES,recipe_digest
ROOT=Path(__file__).resolve().parents[1]
HELPERS=tuple(sorted(set(FILES+("shared/contracts.py","shared/__init__.py"))))
RECIPE_FILES=HELPERS+("examples/iteration_planner.py","examples/iteration_notebook.py",
    "shared/iteration_recipe.py","shared/iteration_state.py","shared/investigation_library.py","examples/visual_exploration_engine.py","agentcore/iteration_exporter.py",
    "agentcore/input_signature.py","agentcore/exporter.py","agentcore/quality.py","pyproject.toml","uv.lock")

def iteration_recipe_digest():
    h=sha256(b"investigation-notebook-v1\0"+recipe_digest().encode())
    for name in RECIPE_FILES:
        h.update(name.encode()+b"\0"+(ROOT/name).read_text(encoding="utf-8").encode()+b"\0")
    return h.hexdigest()
