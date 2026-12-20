"""合成データでモック実験を実行し、実際のStudio成果物を生成する。"""
import argparse
import asyncio
from pathlib import Path
from uuid import uuid4
from agentcore.exporter import run_analysis
from shared.contracts import RunRequest
from shared.storage import Store

async def main(output: Path):
    output=output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite: {output}")
    result=await run_analysis(
        RunRequest(analysis_id=uuid4(),prompt="設備別に生産未達の50%を回復するシミュレーション"),
        store=Store(root=output),
    )
    assert result.plan.kind=="simulation"
    assert result.plan.mock_recovery_pct==50
    print(result.model_dump_json(),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    asyncio.run(main(parser.parse_args().output))
