from copy import deepcopy
from hashlib import sha256
import json
import pytest
from examples.alert_lifecycle import AlertState,advance
from examples.hybrid_detector import HYBRID_GATE,HYBRID_OR,combine,scan_hybrid
from examples.policy_benchmark import make_policy_cases,benchmark,SEEDS,SCENARIOS,METHODS,CONFIG,OLD_SEEDS,replay
from examples.detector_benchmark import canonical,make_cases,day_at,WARMUP
from examples.detector_catalog import CATALOG,DEFAULT_DETECTOR
from examples.mock_simulator import load_history_rows
from scripts.benchmark_alert_policy import run

def make_report(status,delta=None):
    return {"as_of":"2026-01-01","dimension":"equipment","breakdown":[{"group":"A","status":status,"delta_pp":delta}]}

def decision(mad,cusum,delta,policy=HYBRID_GATE):
    return combine(make_report(mad),make_report(cusum,delta),policy)["breakdown"][0]

def test_gate_and_fallback():
    assert decision("within_rule","candidate",1.0)["status"]=="within_rule"
    assert decision("within_rule","candidate",1.0)["cusum_gate_suppressed"]
    assert decision("within_rule","candidate",1.0,HYBRID_OR)["status"]=="candidate"
    assert decision("within_rule","candidate",2.5)["status"]=="candidate"
    assert decision("candidate","candidate",1.0)["status"]=="candidate"
    partial=decision("candidate","not_evaluable",None)
    assert partial["status"]=="candidate" and partial["route"]=="mad_only"
    partial=decision("within_rule","not_evaluable",None)
    assert partial["status"]=="within_rule" and not partial["recovery_allowed"]
    assert decision("not_evaluable","candidate",3)["route"]=="cusum_only"
    assert decision("not_evaluable","not_evaluable",None)["status"]=="not_evaluable"
    assert decision("within_rule","within_rule",1)["recovery_allowed"]

def test_mismatched_observation_rejected():
    with pytest.raises(ValueError,match="Incompatible"):
        combine(make_report("candidate"),{**make_report("candidate"),"as_of":"2026-01-02"},HYBRID_GATE)

def test_hybrid_is_experimental_not_in_monitor_catalog():
    assert HYBRID_OR not in CATALOG and HYBRID_GATE not in CATALOG

def test_lifecycle_recovery_requires_two_complete_consecutive_days():
    state=AlertState()
    events=[]
    inputs=[("candidate",True),("candidate",True),("within_rule",True),
            ("not_evaluable",False),("within_rule",True),("within_rule",False),
            ("within_rule",True),("within_rule",True),("candidate",True)]
    for i,(status,allowed) in enumerate(inputs):
        state,event=advance(state,day_at(i),status,recovery_allowed=allowed)
        events.append(event)
    assert [r["event"] for r in events]==["opened","ongoing","recovery_pending","unknown_open",
        "recovery_pending","unknown_open","recovery_pending","recovered","opened"]
    assert sum(r["notification_candidate"] for r in events)==2
    assert events[7]["episode_id"]==1 and not events[7]["active"]
    assert events[8]["episode_id"]==2 and events[8]["active"]
    assert state.episode_seq==2

def test_lifecycle_rejects_duplicate_or_skipped_days():
    s,_=advance(AlertState(),"2026-01-01","candidate")
    for day in ("2026-01-01","2026-01-03"):
        with pytest.raises(ValueError,match="exactly one"):
            advance(s,day,"within_rule")

def test_fresh_cases_and_original_registry():
    c=make_policy_cases()
    assert len(c)==40 and len(make_cases())==35
    assert canonical(c)==canonical(make_policy_cases())
    assert not set(SEEDS["selection"]+SEEDS["heldout"])&set(OLD_SEEDS["selection"]+OLD_SEEDS["heldout"])
    recovery=next(r for r in c if r["scenario"]=="recovery")
    positives=[x for x in recovery["truth"] if x["positive"]]
    assert len(positives)==5 and {x["group"] for x in positives}=={"A"}

def test_replay_observations_are_causal():
    case=next(c for c in make_policy_cases() if c["scenario"]=="missing_shift")
    seen=[]
    def scanner(data,dimension,method):
        assert b"positive" not in data and b"scenario" not in data
        rows=load_history_rows(data)
        day=max(r["date"] for r in rows)
        seen.append(day)
        return {"as_of":day,"dimension":dimension,"breakdown":[{"group":g,"status":"within_rule","delta_pp":0}
            for g in ("A","B") if any(r["equipment"]==g and r["date"]==day for r in rows)]}
    p=replay(case,scanner=scanner)
    assert seen==[day for day in sorted({r["date"] for r in case["truth"]}) for _ in range(3)]
    assert len(p)==14*2*5 and sum(r["status"]=="not_evaluable" for r in p)==10
    assert not any(r["notification_candidate"] for r in p)

@pytest.fixture(scope="module")
def evaluated():
    cases=make_policy_cases()
    report,predictions=benchmark(cases)
    return cases,report,predictions

def test_benchmark_counts_and_results(evaluated):
    cases,report,predictions=evaluated
    assert len(predictions)==5600 and report["case_count"]==40
    assert report["selection_cases"]==16 and report["heldout_cases"]==24
    assert report["selection_candidate"]==min(report["calibration"],key=lambda r:r["loss"])["method"]=="Hybrid Gate"
    gate=next(r for r in report["heldout"] if r["method"]=="Hybrid Gate")
    assert gate["recall_pct"]==65.33 and gate["loss"]==158
    events=next(r for r in report["lifecycle"] if r["method"]=="Hybrid Gate")
    assert events["open_events"]==19 and events["ongoing_candidates"]==81 and events["false_opens"]==1
    assert events["notification_episode_recall_pct"]==100 and events["fallback_days"]==24
    for r in report["counts"]:
        assert sum(r[k] for k in ("tp","fp","tn","fn","unknown_positive","unknown_negative"))==(16 if r["split"]=="selection" else 24)*28

def test_holdout_labels_cannot_change_selection(evaluated):
    cases,report,_=evaluated
    altered=deepcopy(cases)
    for case in altered:
        if case["split"]=="heldout":
            for row in case["truth"]:
                row["positive"]=False
    new,_=benchmark(altered)
    assert new["calibration"]==report["calibration"]
    assert new["selected_detector_id"]==report["selected_detector_id"]
    assert new["heldout"]!=report["heldout"]

def test_output_hashes_and_non_overwrite(tmp_path,evaluated):
    _,report,_=evaluated
    root=tmp_path/"alert-policy"
    assert run(root)==report
    manifest=json.loads((root/"manifest.json").read_bytes())
    assert not manifest["studio_verified"] and not manifest["operational_policy_changed"]
    for name,digest in manifest["files_sha256"].items():
        assert sha256((root/name).read_bytes()).hexdigest()==digest
    assert len(json.loads((root/"predictions.json").read_bytes()))==5600
    with pytest.raises(FileExistsError):
        run(root)
