"""新しいseedを固定したハイブリッド候補・アラート状態の比較評価。"""
from collections import defaultdict
from datetime import date
from statistics import median
try:
    from .detector_benchmark import (make_cases, _validate_cases, csv_snapshot, summarize, ratio,
        METHODS as BASE_METHODS, SHORT as BASE_SHORT, SEEDS as OLD_SEEDS, SCENARIOS as BASE_SCENARIOS,
        SCENARIO_LABELS as BASE_LABELS, CONFIG as BASE_CONFIG, EVAL_DAYS)
    from .detector_catalog import DEFAULT_DETECTOR, scan_detector
    from .cusum_detector import CUSUM_ID
    from .hybrid_detector import HYBRID_OR,HYBRID_GATE,GATE_PP,combine
    from .alert_lifecycle import AlertState,advance,RECOVERY_DAYS
except ImportError:
    from detector_benchmark import (make_cases, _validate_cases, csv_snapshot, summarize, ratio,
        METHODS as BASE_METHODS, SHORT as BASE_SHORT, SEEDS as OLD_SEEDS, SCENARIOS as BASE_SCENARIOS,
        SCENARIO_LABELS as BASE_LABELS, CONFIG as BASE_CONFIG, EVAL_DAYS)
    from detector_catalog import DEFAULT_DETECTOR, scan_detector
    from cusum_detector import CUSUM_ID
    from hybrid_detector import HYBRID_OR,HYBRID_GATE,GATE_PP,combine
    from alert_lifecycle import AlertState,advance,RECOVERY_DAYS

POLICY_BENCHMARK_ID="hybrid-lifecycle-benchmark-v1"
SEEDS={"selection":(211,223),"heldout":(307,311,313)}
SCENARIOS=(*BASE_SCENARIOS,"recovery")
LABELS={**BASE_LABELS,"recovery":"悪化後の回復"}
METHODS=(*BASE_METHODS,HYBRID_OR,HYBRID_GATE)
SHORT={**BASE_SHORT,HYBRID_OR:"Hybrid OR",HYBRID_GATE:"Hybrid Gate"}
CONFIG={"schema":POLICY_BENCHMARK_ID,"methods":list(METHODS),"weights":BASE_CONFIG["weights"].copy(),
    "gate_pp":GATE_PP,"recovery_days":RECOVERY_DAYS,
    "selection_seeds":list(SEEDS["selection"]),"heldout_seeds":list(SEEDS["heldout"]),
    "scenarios":list(SCENARIOS)}

def make_policy_cases():
    if set(SEEDS["selection"]+SEEDS["heldout"]) & set(OLD_SEEDS["selection"]+OLD_SEEDS["heldout"]):
        raise ValueError("Prior evaluation seeds cannot be reused")
    return make_cases(seeds=SEEDS,scenarios=SCENARIOS)

def replay(case, *, scanner=None):
    """検知器へは対象日以前のCSVだけ渡す。状態機械にもラベルは渡さない。"""
    scanner=scanner or scan_detector
    states={}
    result=[]
    for day in sorted({r["date"] for r in case["truth"]}):
        base={}
        if any(row["date"]==day for row in case["rows"]):
            data=csv_snapshot(case["rows"],day)
            base={m:scanner(data,"equipment",m) for m in BASE_METHODS}
            if any(r["as_of"]!=day for r in base.values()):
                raise ValueError("Unexpected observation date")
            for m in (HYBRID_OR,HYBRID_GATE):
                base[m]=combine(base[DEFAULT_DETECTOR],base[CUSUM_ID],m)
        findings={m:{r["group"]:r for r in base.get(m,{}).get("breakdown",[])} for m in METHODS}
        for label in (r for r in case["truth"] if r["date"]==day):
            group=label["group"]
            for method in METHODS:
                row=findings[method].get(group,{})
                status=row.get("status","not_evaluable")
                route=row.get("route","single" if status!="not_evaluable" else "none")
                recover=row.get("recovery_allowed",status=="within_rule")
                key=method,group
                state,transition=advance(states.get(key,AlertState()),day,status,recovery_allowed=recover)
                states[key]=state
                result.append({"case_id":case["case_id"],"split":case["split"],"scenario":case["scenario"],
                    "method":method,"date":day,"group":group,"positive":label["positive"],"status":status,
                    "route":route,"mad_status":row.get("mad_status"),"cusum_status":row.get("cusum_status"),
                    "cusum_delta_pp":row.get("cusum_delta_pp"),"cusum_gate_suppressed":row.get("cusum_gate_suppressed",False),
                    "recovery_allowed":recover,**transition})
    return result

def lifecycle_metrics(rows):
    tracks=defaultdict(list)
    for r in rows:
        tracks[(r["case_id"],r["group"])].append(r)
    total=0
    delays=[]
    for values in tracks.values():
        ordered=sorted(values,key=lambda r:r["date"])
        # この生成器では各ケース・設備に1つまでの連続陽性エピソード。
        positives=[r for r in ordered if r["positive"]]
        if positives:
            total+=1
            first=next((r for r in positives if r["event"]=="opened"),None)
            if first:
                delays.append((date.fromisoformat(first["date"])-date.fromisoformat(positives[0]["date"])).days)
    opens=sum(r["event"]=="opened" for r in rows)
    return {"open_events":opens,
        "false_opens":sum(r["event"]=="opened" and not r["positive"] for r in rows),
        "ongoing_candidates":sum(r["event"]=="ongoing" for r in rows),
        "recoveries":sum(r["event"]=="recovered" for r in rows),
        "premature_recoveries":sum(r["event"]=="recovered" and r["positive"] for r in rows),
        "open_at_end":sum(sorted(values,key=lambda r:r["date"])[-1]["active"] for values in tracks.values()),
        "unknown_open_days":sum(r["event"]=="unknown_open" for r in rows),
        "notification_episode_recall_pct":ratio(len(delays),total),
        "notification_delay_days":median(delays) if delays else None,
        "fallback_days":sum(r["route"] in ("mad_only","cusum_only") for r in rows),
        "gated_cusum_days":sum(r["cusum_gate_suppressed"] for r in rows)}

def benchmark(cases,config=None):
    config=CONFIG if config is None else config
    if config!=CONFIG:
        raise ValueError("Use registered hybrid protocol")
    _validate_cases(cases,seeds=SEEDS,scenarios=SCENARIOS)
    predictions=[]
    scores={}
    event_scores={}
    # 選定を完了してから未使用seedを評価する。選定目的は日次損失。
    for split in ("selection","heldout"):
        all_rows=[r for c in cases if c["split"]==split for r in replay(c)]
        predictions.extend(all_rows)
        for m in METHODS:
            rows=[r for r in all_rows if r["method"]==m]
            scores[split,m]=summarize(rows,config["weights"])
            event_scores[split,m]=lifecycle_metrics(rows)
        if split=="selection":
            selected=min(METHODS,key=lambda m:(scores[split,m]["loss"],METHODS.index(m)))
    metric_keys=("coverage_pct","precision_pct","recall_pct","fpr_pct","episode_recall_pct","median_delay_days","loss")
    def metrics(split):
        return [{"method":SHORT[m],**{k:scores[split,m][k] for k in metric_keys}} for m in METHODS]
    counts=[{"split":split,"method":SHORT[m],**{k:scores[split,m][k] for k in
        ("tp","fp","tn","fn","unknown_positive","unknown_negative")}} for split in ("selection","heldout") for m in METHODS]
    heldout=[r for r in predictions if r["split"]=="heldout"]
    scenarios=[]
    for scenario in SCENARIOS:
        for m in METHODS:
            subset=[r for r in heldout if r["scenario"]==scenario and r["method"]==m]
            s=summarize(subset,config["weights"])
            e=lifecycle_metrics(subset)
            scenarios.append({"scenario":LABELS[scenario],"method":SHORT[m],"recall_pct":s["recall_pct"],
                "false_positive":s["fp"],"unknown":s["unknown_positive"]+s["unknown_negative"],
                "loss":s["loss"],"open_events":e["open_events"],"false_opens":e["false_opens"],
                "premature_recoveries":e["premature_recoveries"],"fallback_days":e["fallback_days"]})
    # 事前固定した回復シナリオとseedを例示。選定結果に依存させない。
    example_id=f"heldout-{SEEDS['heldout'][0]}-recovery"
    timeline=[{"date":r["date"],"label":r["positive"],"MAD":r["mad_status"],"CUSUM":r["cusum_status"],
        "decision":r["status"],"event":r["event"],"active":r["active"],"route":r["route"]}
        for r in heldout if r["case_id"]==example_id and r["group"]=="A" and r["method"]==HYBRID_GATE]
    return {"model":POLICY_BENCHMARK_ID,"synthetic_only":True,"case_count":len(cases),
        "selection_cases":sum(c["split"]=="selection" for c in cases),
        "heldout_cases":sum(c["split"]=="heldout" for c in cases),"eval_days_per_case":EVAL_DAYS,
        "selection_candidate":SHORT[selected],"selected_detector_id":selected,
        "selection_loss":scores["selection",selected]["loss"],"heldout_loss":scores["heldout",selected]["loss"],
        "calibration":metrics("selection"),"heldout":metrics("heldout"),"counts":counts,
        "lifecycle":[{"method":SHORT[m],**event_scores["heldout",m]} for m in METHODS],
        "scenarios":scenarios,"timeline":timeline,"timeline_case":example_id,
        "weights":config["weights"],"gate_pp":GATE_PP,"recovery_days":RECOVERY_DAYS,
        "interpretation":"既存3手法と候補2手法を新しいseedで比較。選定用の仮定損失で候補を固定し、未使用seedで評価した。実際の監視設定は未変更。",
        "limitations":"同一生成器の合成データ。通知候補は初回openのみ、実際の通知ではない。復旧はルール上の解除で実工程の正常保証ではない。一部検知器で判定できない場合は解除を保留する。日次判定と通知エピソード評価は別指標。"},predictions
