"""合成評価を実行して監査可能な入力、判定、集計を新規フォルダに保存する。"""
import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path
from examples.detector_benchmark import make_cases,benchmark,canonical,CONFIG
from agentcore.exporter import PROJECT,export_views
from agentcore.input_signature import bind_source
from agentcore.quality import verify_static_report
from shared.contracts import AnalysisPlan

HELPERS=("mock_simulator.py","anomaly_engine.py","cusum_detector.py","detector_catalog.py","detector_benchmark.py")

def run(output: Path, *, studio=False):
    output=output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    cases=make_cases()
    data=canonical(cases)
    config=canonical(CONFIG)
    report,predictions=benchmark(cases,CONFIG)
    (output/"cases.json").write_bytes(data)
    (output/"benchmark_config.json").write_bytes(config)
    (output/"predictions.json").write_bytes(canonical(predictions))
    (output/"metrics.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    helper_blobs=[]
    for name in HELPERS:
        blob=(PROJECT/"examples"/name).read_bytes()
        (output/name).write_bytes(blob)
        helper_blobs.append(blob)
    source=(PROJECT/"examples"/"benchmark_notebook.py").read_text(encoding="utf-8")
    (output/"analysis.py").write_text(bind_source(source,data,config,b"\x00".join(helper_blobs)),encoding="utf-8",newline="\n")
    shutil.copy2(PROJECT/"pyproject.toml",output/"pyproject.toml")
    shutil.copy2(PROJECT/"uv.lock",output/"uv.lock")
    if studio:
        # benchmark is a separate synthetic workbench, not a production project run.
        export_views(output,AnalysisPlan(kind="research"),static_title="Detector Evaluation Lab")
        verify_static_report(output,report)
    manifest={"model":report["model"],"synthetic_only":True,"studio_verified":studio,
        "inputs_sha256":sha256(data).hexdigest(),"config_sha256":sha256(config).hexdigest(),
        "predictions_sha256":sha256((output/"predictions.json").read_bytes()).hexdigest(),
        "helpers_sha256":{name:sha256(blob).hexdigest() for name,blob in zip(HELPERS,helper_blobs)}}
    (output/"manifest.json").write_bytes(canonical(manifest))
    return report

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--studio",action="store_true")
    args=parser.parse_args()
    report=run(args.output,studio=args.studio)
    print(json.dumps({k:report[k] for k in ("case_count","selection_candidate","calibration","heldout","counts")},ensure_ascii=False),flush=True)
