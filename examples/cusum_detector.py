"""片側CUSUMの合成データ用検知器。過去基準を固定して累積偏差を評価する。"""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median
try:
    from .mock_simulator import DIMENSIONS, load_history_rows
    from .anomaly_engine import LABELS
except ImportError:
    from mock_simulator import DIMENSIONS, load_history_rows
    from anomaly_engine import LABELS

CUSUM_ID="daily-shortfall-cusum-v1"
BASELINE_DAYS=14
MIN_BASELINE=7
MONITOR_DAYS=7
SCALE_FLOOR_PP=2.0
K=0.5
H=5.0

def grouped_series(rows: list[dict], dimension: str):
    if dimension not in DIMENSIONS:
        raise ValueError("Unsupported dimension")
    daily=defaultdict(lambda: [0,0])
    for row in rows:
        point=daily[(row[dimension],row.get("date"))]
        point[0]+=row["plan"]
        point[1]+=row["actual"]
    by_group=defaultdict(dict)
    for (group,day),(planned,actual) in daily.items():
        by_group[group][day]={"plan":planned,"actual":actual,
            "rate":100*(planned-actual)/planned if planned>0 else None}
    if len(by_group)>200:
        raise ValueError("Demo group limit exceeded (200)")
    return dict(by_group)

def windows(latest: str):
    end=date.fromisoformat(latest)
    monitor_start=end-timedelta(days=MONITOR_DAYS-1)
    baseline_start=monitor_start-timedelta(days=BASELINE_DAYS)
    monitor=[(monitor_start+timedelta(days=i)).isoformat() for i in range(MONITOR_DAYS)]
    return baseline_start.isoformat(),monitor_start.isoformat(),monitor

def eligible(series: dict, latest: str | None) -> bool:
    if latest is None:
        return False
    begin,monitor_start,days=windows(latest)
    history=[p["rate"] for day,p in series.items() if begin<=day<monitor_start and p["rate"] is not None]
    return len(history)>=MIN_BASELINE and all(day in series and series[day]["rate"] is not None for day in days)

def scan_cusum(data: bytes, dimension: str) -> dict:
    rows=load_history_rows(data)
    dated="date" in rows[0]
    latest=max(r["date"] for r in rows) if dated else None
    begin,monitor_start,days=windows(latest) if dated else (None,None,[])
    window=[r for r in rows if not dated or r["date"]>=begin]
    series=grouped_series(window,dimension)
    current=[r for r in window if r.get("date")==latest]
    findings=[]
    for group,points in series.items():
        today=points.get(latest,{})
        rate=today.get("rate")
        hist=[p["rate"] for day,p in points.items() if dated and begin<=day<monitor_start and p["rate"] is not None]
        record={"group":group,"status":"not_evaluable","reason":"","history_count":len(hist),
            "plan":today.get("plan"),"actual":today.get("actual"),"rate_pct":round(rate,4) if rate is not None else None,
            "median_pct":None,"mad_pp":None,"scale_pp":None,"threshold_pct":None,"delta_pp":None,"score":None,
            "first_crossing":None,"monitor_days":sum(day in points and points[day]["rate"] is not None for day in days)}
        if not eligible(points,latest):
            record["reason"]="日付・基準7有効日・監視7暦日の完全観測が不足"
        else:
            center=median(hist)
            mad=median(abs(v-center) for v in hist)
            scale=max(1.4826*mad,SCALE_FLOOR_PP)
            score=0.0
            first=None
            for day in days:
                score=max(0.0,score+(points[day]["rate"]-center)/scale-K)
                if score>=H and first is None:
                    first=day
            hit=score>=H
            record.update(status="candidate" if hit else "within_rule",reason="片側CUSUMが警戒境界以上" if hit else "対象日スコアは境界未満",
                median_pct=round(center,4),mad_pp=round(mad,4),scale_pp=round(scale,4),
                delta_pp=round(rate-center,4),score=round(score,4),first_crossing=first)
        findings.append(record)
    findings.sort(key=lambda r:(0 if r["status"]=="candidate" else 1 if r["status"]=="not_evaluable" else 2,
        -(r["score"] if r["score"] is not None else float("-inf")),r["group"]))
    candidates=[r for r in findings if r["status"]=="candidate"]
    trend=[]
    if dated:
        for item in findings[:8]:
            for day,point in sorted(series[item["group"]].items()):
                trend.append({"group":item["group"],"date":day,
                    "rate_pct":round(point["rate"],4) if point["rate"] is not None else None})
    plan=sum(r["plan"] for r in current); actual=sum(r["actual"] for r in current)
    insufficient=sum(r["status"]=="not_evaluable" for r in findings)
    return {"model":CUSUM_ID,"synthetic_only":True,"dimension":dimension,"dimension_label":LABELS[dimension],
        "as_of":latest,"baseline_start":begin,"monitor_start":monitor_start,"planned":plan,"actual":actual,
        "attainment_pct":round(100*actual/plan,2) if plan else None,"filtered_rows":len(current),
        "policy":{"baseline_days":BASELINE_DAYS,"min_baseline_days":MIN_BASELINE,"monitor_days":MONITOR_DAYS,
                  "scale_floor_pp":SCALE_FLOOR_PP,"reference_k":K,"score_limit":H},
        "candidate_count":len(candidates),"not_evaluable_count":insufficient,
        "within_rule_count":sum(r["status"]=="within_rule" for r in findings),"breakdown":findings,
        "focus":candidates[0] if candidates else None,"drill_down":[],"trend":trend,
        "trace":[{"step":"profile","evidence":f"当日{len(current)}行、基準期間を監視窓の前に固定"},
                 {"step":"detect","evidence":f"CUSUM候補 {len(candidates)}件、判定不能 {insufficient}件"}],
        "next_action":"","limitation":"合成データの未校正CUSUM。単発の大きな悪化でも反応し得る。最初の境界超過日は変化開始日の推定ではない。毎回7日窓で再計算する試作ルール。"}
