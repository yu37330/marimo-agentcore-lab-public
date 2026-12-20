"""ローカル合成評価。既存の監視設定や通知先を変更しない。"""
import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path
from examples.policy_benchmark import make_policy_cases,benchmark,CONFIG
from examples.detector_benchmark import canonical
from agentcore.exporter import PROJECT,export_views
from agentcore.input_signature import bind_source
from agentcore.quality import verify_static_report
from shared.contracts import AnalysisPlan

HELPERS=("mock_simulator.py","anomaly_engine.py","cusum_detector.py","detector_catalog.py",
         "detector_benchmark.py","hybrid_detector.py","alert_lifecycle.py","policy_benchmark.py")

def run(output: Path, *, studio=False):
    output=output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    cases=make_policy_cases()
    data=canonical(cases)
    config=canonical(CONFIG)
    report,predictions=benchmark(cases,CONFIG)
    files={"cases.json":data,"benchmark_config.json":config,"predictions.json":canonical(predictions),
           "metrics.json":json.dumps(report,ensure_ascii=False,indent=2).encode("utf-8")}
    for name,blob in files.items():
        (output/name).write_bytes(blob)
    blobs=[]
    for name in HELPERS:
        blob=(PROJECT/"examples"/name).read_bytes()
        (output/name).write_bytes(blob)
        blobs.append(blob)
    source=(PROJECT/"examples"/"policy_notebook.py").read_text(encoding="utf-8")
    (output/"analysis.py").write_text(bind_source(source,data,config,b"\x00".join(blobs)),encoding="utf-8",newline="\n")
    for name in ("pyproject.toml","uv.lock"):
        shutil.copy2(PROJECT/name,output/name)
    if studio:
        export_views(output,AnalysisPlan(kind="research"),static_title="Alert Policy Lab")
        verify_static_report(output,report)
    manifest={"model":report["model"],"synthetic_only":True,"studio_verified":studio,"operational_policy_changed":False,
        "files_sha256":{name:sha256(blob).hexdigest() for name,blob in files.items()},
        "helpers_sha256":{name:sha256(blob).hexdigest() for name,blob in zip(HELPERS,blobs)},
        "notebook_sha256":sha256((output/"analysis.py").read_bytes()).hexdigest()}
    (output/"manifest.json").write_bytes(canonical(manifest))
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--studio",action="store_true")
    args=p.parse_args()
    result=run(args.output,studio=args.studio)
    print(json.dumps({k:result[k] for k in ("case_count","selection_candidate","calibration","heldout","lifecycle")},ensure_ascii=False),flush=True)
