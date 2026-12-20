from copy import deepcopy
from pathlib import Path
from hashlib import sha256
import json
import pytest
from examples.detector_benchmark import (
    make_cases,benchmark,canonical,CONFIG,METHODS,SEEDS,SCENARIOS,
    replay_case,summarize,day_at,WARMUP,EVAL_DAYS, GROUPS, BENCHMARK_ID,
)
from examples.mock_simulator import load_history_rows
from scripts.benchmark_detectors import run

@pytest.fixture(scope="module")
def evaluated():
    cases=make_cases()
    report,predictions=benchmark(cases)
    return cases,report,predictions

def test_cases_reproducible_and_disjoint():
    cases=make_cases()
    assert canonical(cases)==canonical(make_cases())
    assert len(cases)==35
    assert not set(SEEDS["selection"]) & set(SEEDS["heldout"])
    assert len({c["case_id"] for c in cases})==len(cases)
    for c in cases:
        assert len(c["truth"])==EVAL_DAYS*len(GROUPS)
        assert min(t["date"] for t in c["truth"])==day_at(WARMUP)
    missing=next(c for c in cases if c["scenario"]=="missing_shift")
    assert any(t["positive"] and not any(r["date"]==t["date"] and r["equipment"]==t["group"] for r in missing["rows"]) for t in missing["truth"])

def test_replay_does_not_expose_labels_or_future():
    c=next(c for c in make_cases() if c["scenario"]=="missing_shift")
    seen=[]
    def scanner(data,dimension,detector):
        assert b"positive" not in data and b"scenario" not in data
        rows=load_history_rows(data)
        day=max(r["date"] for r in rows)
        seen.append(day)
        assert all(r["date"]<=day for r in rows)
        return {"as_of":day,"breakdown":[{"group":g,"status":"within_rule"} for g in GROUPS if any(r["equipment"]==g and r["date"]==day for r in rows)]}
    p=replay_case(c,METHODS[0],scanner=scanner)
    assert seen==sorted({t["date"] for t in c["truth"]})
    assert len(p)==28
    assert sum(r["status"]=="not_evaluable" and r["positive"] for r in p)==2

def test_summarize_includes_unknowns_and_delay():
    rows=[]
    for i,(positive,status) in enumerate([
        (False,"within_rule"),(True,"not_evaluable"),(True,"within_rule"),
        (True,"candidate"),(False,"candidate"),(False,"not_evaluable"),
    ]):
        rows.append({"case_id":"sample","group":"A","date":day_at(i),"positive":positive,"status":status})
    s=summarize(rows,CONFIG["weights"])
    assert [s[k] for k in ("tp","fp","tn","fn","unknown_positive","unknown_negative")]==[1,1,1,1,1,1]
    assert s["recall_pct"]==33.33 and s["fpr_pct"]==50 and s["coverage_pct"]==66.67
    assert s["episodes_detected"]==1 and s["median_delay_days"]==2 and s["loss"]==8
    assert summarize([],CONFIG["weights"])["recall_pct"] is None

def test_benchmark_totals_and_selection(evaluated):
    cases,report,predictions=evaluated
    assert len(predictions)==35*28*3
    assert report["case_count"]==35 and report["selection_cases"]==14 and report["heldout_cases"]==21
    assert report["selection_candidate"]==min(report["calibration"],key=lambda r:r["loss"])["method"]
    for r in report["counts"]:
        assert sum(r[k] for k in ("tp","fp","tn","fn","unknown_positive","unknown_negative"))==(14 if r["split"]=="selection" else 21)*28
    assert report["selection_candidate"]=="CUSUM"
    assert next(r for r in report["heldout"] if r["method"]=="CUSUM")["recall_pct"]==43.7

def test_heldout_labels_cannot_change_selection(evaluated):
    cases,report,_=evaluated
    changed=deepcopy(cases)
    for c in changed:
        if c["split"]=="heldout":
            for row in c["truth"]:row["positive"]=False
    new,_=benchmark(changed)
    assert new["calibration"]==report["calibration"]
    assert new["selected_detector_id"]==report["selected_detector_id"]
    assert new["heldout"]!=report["heldout"]

def test_invalid_registry_and_config_rejected():
    with pytest.raises(ValueError,match="registry"):
        benchmark(make_cases()[:-1])
    with pytest.raises(ValueError,match="protocol"):
        benchmark(make_cases(),{**CONFIG,"weights":{"fp":0}})

def test_local_output_and_no_overwrite(tmp_path,evaluated):
    _,report,_=evaluated
    output=tmp_path/"benchmark"
    assert run(output)==report
    manifest=json.loads((output/"manifest.json").read_text(encoding="utf-8"))
    assert manifest["model"]==BENCHMARK_ID and not manifest["studio_verified"]
    for field,filename in [("inputs_sha256","cases.json"),("config_sha256","benchmark_config.json"),("predictions_sha256","predictions.json")]:
        assert manifest[field]==sha256((output/filename).read_bytes()).hexdigest()
    assert len(json.loads((output/"predictions.json").read_bytes()))==2940
    with pytest.raises(FileExistsError):run(output)
