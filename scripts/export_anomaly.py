"""合成時系列から一回の異常検知・Studio出力を行う。スケジューラは起動しない。"""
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
        raise FileExistsError(output)
    result=await run_analysis(
        RunRequest(analysis_id=uuid4(),prompt="設備別に日次異常検知して深掘り"),
        store=Store(root=output),
    )
    assert result.plan.kind=="anomaly"
    print(result.model_dump_json(),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    asyncio.run(main(parser.parse_args().output))
