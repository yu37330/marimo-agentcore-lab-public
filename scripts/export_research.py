"""固定の合成データとルールベースのAuto Researchを一回実行。"""
import argparse
from pathlib import Path
from uuid import uuid4
from agentcore.exporter import build_and_publish, PROJECT
from examples.history_fixture import make_history
from shared.contracts import AnalysisPlan,RunRequest
from shared.storage import Store

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    store=Store(root=args.output)
    if store.bucket:
        raise ValueError("Synthetic local export only")
    data=make_history((PROJECT/"examples"/"sample.csv").read_bytes())
    request=RunRequest(analysis_id=uuid4(),prompt="設備別にAuto Researchで分析手法を比較して")
    result=build_and_publish(request,AnalysisPlan(kind="research"),data,store,mode="demo")
    print(result.model_dump_json(),flush=True)

if __name__=="__main__":
    main()
