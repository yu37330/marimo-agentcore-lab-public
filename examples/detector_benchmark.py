"""合成データに対する時系列検知器の評価。ラベルは評価側だけで使用する。"""
import csv
import io
import json
import random
from collections import defaultdict
from datetime import date, timedelta
from statistics import median
try:
    from .detector_catalog import CATALOG, DEFAULT_DETECTOR, PERSISTENT_DETECTOR, scan_detector
    from .cusum_detector import CUSUM_ID
except ImportError:
    from detector_catalog import CATALOG, DEFAULT_DETECTOR, PERSISTENT_DETECTOR, scan_detector
    from cusum_detector import CUSUM_ID

BENCHMARK_ID = "shortfall-benchmark-v1"
METHODS = (DEFAULT_DETECTOR, CUSUM_ID, PERSISTENT_DETECTOR)
SHORT = {DEFAULT_DETECTOR:"MAD", CUSUM_ID:"CUSUM", PERSISTENT_DETECTOR:"3-day"}
SEEDS = {"selection": (11,23), "heldout": (101,103,107)}
SCENARIOS = ("normal","spike","step","mild_step","gradual","missing_shift","volume_change")
SCENARIO_LABELS = {"normal":"基準状態","spike":"単発悪化","step":"継続悪化","mild_step":"小幅の継続悪化",
                   "gradual":"緩やかな悪化","missing_shift":"悪化と欠測","volume_change":"生産量のみ変動"}
FIELDS = ("date","equipment","product","lane","plan","actual")
GROUPS = ("A","B")
WARMUP = 28
EVAL_DAYS = 14
ONSET = 3
START = date(2026,1,1)
# 選定用の仮定コスト。実工場の費用ではない。
CONFIG = {"schema":BENCHMARK_ID,"methods":list(METHODS),
          "weights":{"fp":1,"fn":3,"unknown_positive":3,"unknown_negative":1},
          "selection_split":"selection","validation_split":"heldout"}

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def day_at(i):
    return (START+timedelta(days=i)).isoformat()

def injected(scenario, t):
    if t < ONSET:
        return 0
    if scenario=="spike":
        return 18 if t==ONSET else 0
    if scenario in ("step","missing_shift"):
        return 8
    if scenario=="mild_step":
        return 3
    if scenario=="gradual":
        return min(10,t-ONSET+1)
    if scenario=="recovery":
        return 8 if t<ONSET+5 else 0
    return 0

def make_cases(*, seeds=SEEDS, scenarios=SCENARIOS):
    """同じseedの各シナリオは同じ乱数列。holdoutは選定用と分ける。"""
    cases=[]
    for split,seed_values in seeds.items():
        for seed in seed_values:
            for scenario in scenarios:
                rng=random.Random(seed)
                rows=[]; truth=[]
                for i in range(WARMUP+EVAL_DAYS):
                    t=i-WARMUP
                    day=day_at(i)
                    for group in GROUPS:
                        noise=rng.choice((-2,-1,0,0,0,1,2))
                        planned=400+rng.choice((-40,0,40))
                        shift=injected(scenario,t) if group=="A" else 0
                        # 生産量変動だけの対照例。未達率は同じ生成分布。
                        if scenario=="volume_change" and t>=ONSET and group=="A":
                            planned*=3
                        base=5 if group=="A" else 8
                        gap=(planned*(base+noise+shift)+50)//100
                        if t>=0:
                            truth.append({"date":day,"group":group,"positive":shift>0})
                        # 欠測はラベルを消さない。判定不能として評価する。
                        if scenario=="missing_shift" and group=="A" and t in (4,7):
                            continue
                        rows.append({"date":day,"equipment":group,"product":"P01" if group=="A" else "P02",
                                     "lane":"L1","plan":planned,"actual":planned-gap})
                cases.append({"case_id":f"{split}-{seed}-{scenario}","split":split,"seed":seed,
                              "scenario":scenario,"rows":rows,"truth":truth})
    return cases

def csv_snapshot(rows, day):
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=FIELDS,lineterminator="\n")
    writer.writeheader()
    writer.writerows(r for r in rows if r["date"]<=day)
    return stream.getvalue().encode("utf-8")

def replay_case(case, detector, *, scanner=None):
    """各観測日より後のデータ・正解ラベルを検知器に渡さない。"""
    scanner=scanner or scan_detector
    predictions=[]
    truth=case["truth"]
    for day in sorted({r["date"] for r in truth}):
        if any(row["date"]==day for row in case["rows"]):
            result=scanner(csv_snapshot(case["rows"],day),"equipment",detector)
            if result["as_of"]!=day:
                raise ValueError("Detector returned unexpected observation date")
            status={r["group"]:r["status"] for r in result["breakdown"]}
        else:
            status={}
        for label in (r for r in truth if r["date"]==day):
            observed=status.get(label["group"],"not_evaluable")
            if observed not in ("candidate","within_rule","not_evaluable"):
                raise ValueError("Unsupported detector status")
            predictions.append({"case_id":case["case_id"],"split":case["split"],"scenario":case["scenario"],
                "method":detector,**label,"status":observed})
    return predictions

def ratio(a,b):
    return round(100*a/b,2) if b else None

def summarize(predictions, weights):
    counts={"tp":0,"fp":0,"tn":0,"fn":0,"unknown_positive":0,"unknown_negative":0}
    episodes=defaultdict(list)
    for row in predictions:
        positive=row["positive"]; status=row["status"]
        if status=="not_evaluable":
            key="unknown_positive" if positive else "unknown_negative"
        elif status=="candidate":
            key="tp" if positive else "fp"
        else:
            key="fn" if positive else "tn"
        counts[key]+=1
        # 今回のfixtureは1ケース・グループにつき最大1連続エピソード。
        if positive:
            episodes[(row["case_id"],row["group"])].append(row)
    delays=[]
    for values in episodes.values():
        ordered=sorted(values,key=lambda r:r["date"])
        first=next((r for r in ordered if r["status"]=="candidate"),None)
        if first:
            delays.append((date.fromisoformat(first["date"])-date.fromisoformat(ordered[0]["date"])).days)
    tp,fp,tn,fn=(counts[k] for k in ("tp","fp","tn","fn"))
    up,un=counts["unknown_positive"],counts["unknown_negative"]
    total=sum(counts.values())
    return {**counts,"observations":total,"coverage_pct":ratio(tp+fp+tn+fn,total),
        "precision_pct":ratio(tp,tp+fp),"recall_pct":ratio(tp,tp+fn+up),
        "fpr_pct":ratio(fp,fp+tn),"episodes":len(episodes),"episodes_detected":len(delays),
        "episode_recall_pct":ratio(len(delays),len(episodes)),
        "median_delay_days":median(delays) if delays else None,
        "loss":sum(counts[k]*v for k,v in weights.items())}

def _validate_cases(cases, *, seeds=SEEDS, scenarios=SCENARIOS):
    expected={(split,seed,scenario) for split,seed_values in seeds.items() for seed in seed_values for scenario in scenarios}
    received={(c["split"],c["seed"],c["scenario"]) for c in cases}
    if len(cases)!=len(expected) or received!=expected or len({c["case_id"] for c in cases})!=len(cases):
        raise ValueError("Unexpected benchmark case registry")
    expected_labels={(day_at(i),g) for i in range(WARMUP,WARMUP+EVAL_DAYS) for g in GROUPS}
    for case in cases:
        labels=case["truth"]
        if len(labels)!=len(expected_labels) or {(r["date"],r["group"]) for r in labels}!=expected_labels:
            raise ValueError("Missing or duplicate evaluation labels")
        for row in labels:
            if type(row["positive"]) is not bool:
                raise ValueError("Invalid truth label")

def benchmark(cases, config=None):
    config=CONFIG if config is None else config
    if config!=CONFIG:
        raise ValueError("Use registered benchmark protocol")
    _validate_cases(cases)
    predictions=[]
    # 選定はholdoutの計算前に完了。閾値や優先順位を自動変更しない。
    scores={}
    for split in ("selection","heldout"):
        for method in METHODS:
            rows=[r for c in cases if c["split"]==split for r in replay_case(c,method)]
            predictions.extend(rows)
            scores[(split,method)]=summarize(rows,config["weights"])
        if split=="selection":
            selected=min(METHODS,key=lambda m:(scores[("selection",m)]["loss"],METHODS.index(m)))
    def metrics(split):
        return [{"method":SHORT[m],**{k:scores[(split,m)][k] for k in
            ("coverage_pct","precision_pct","recall_pct","fpr_pct","episode_recall_pct","median_delay_days","loss")}}
            for m in METHODS]
    counts=[{"split":split,"method":SHORT[m],**{k:scores[(split,m)][k] for k in
        ("tp","fp","tn","fn","unknown_positive","unknown_negative")}}
        for split in ("selection","heldout") for m in METHODS]
    scenarios=[]
    for scenario in SCENARIOS:
        for method in METHODS:
            s=summarize([p for p in predictions if p["split"]=="heldout" and p["scenario"]==scenario and p["method"]==method],config["weights"])
            scenarios.append({"scenario":SCENARIO_LABELS[scenario],"method":SHORT[method],
                "recall_pct":s["recall_pct"],"false_positive":s["fp"],
                "unknown":s["unknown_positive"]+s["unknown_negative"],
                "episodes_detected":f"{s['episodes_detected']}/{s['episodes']}",
                "median_delay_days":s["median_delay_days"]})
    report={"model":BENCHMARK_ID,"synthetic_only":True,"case_count":len(cases),
        "selection_cases":sum(c["split"]=="selection" for c in cases),
        "heldout_cases":sum(c["split"]=="heldout" for c in cases),
        "eval_days_per_case":EVAL_DAYS,"selection_candidate":SHORT[selected],"selected_detector_id":selected,
        "selection_loss":scores[("selection",selected)]["loss"],
        "heldout_loss":scores[("heldout",selected)]["loss"],
        "calibration":metrics("selection"),"heldout":metrics("heldout"),"counts":counts,
        "scenarios":scenarios,
        "weights":config["weights"],
        "interpretation":"選定用seedで仮定損失を最小にした既存検知器を、未使用seedで確認。閾値・監視設定は未変更。",
        "limitations":"全て合成シナリオ。同一seed内は共通ノイズで、各日も独立標本ではない。未使用seedも同じ生成器。本番性能・優位性の証明ではない。遅れは検知できたエピソードのみ。"}
    return report,predictions
