"""自動探索モックから公式スターターで実物を生成する。"""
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
    result=await run_analysis(RunRequest(analysis_id=uuid4(),prompt="生産未達を自動探索して深掘り"),store=Store(root=output))
    assert result.plan.kind=="exploration"
    print(result.model_dump_json(),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    asyncio.run(main(p.parse_args().output))
