"""日次計画未達率の上方異常候補検知。合成データ用の未校正ルール。"""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median
try:
    from .mock_simulator import DIMENSIONS, load_history_rows, describe
except ImportError:
    from mock_simulator import DIMENSIONS, load_history_rows, describe

LABELS = {"equipment":"設備", "product":"品番", "lane":"レーン"}
LOOKBACK_DAYS = 14
MIN_HISTORY = 7
MAD_FACTOR = 1.4826
SCALE_FLOOR_PP = 2.0
SCORE_LIMIT = 3.5
DELTA_LIMIT_PP = 5.0

def detect(data: bytes, dimension: str = "equipment", as_of: str | None = None, *, include_drilldown: bool = True) -> dict:
    if dimension not in DIMENSIONS:
        raise ValueError("Unsupported dimension")
    rows = load_history_rows(data)
    dated = "date" in rows[0]
    if as_of is not None:
        if not dated:
            raise ValueError("as_of requires dated observations")
        if date.fromisoformat(as_of).isoformat() != as_of:
            raise ValueError("Use ISO date for as_of")
        rows = [r for r in rows if r["date"] <= as_of]
        if not rows or not any(r["date"] == as_of for r in rows):
            raise ValueError("No observations for as_of")
    latest = max(r["date"] for r in rows) if dated else None
    current = [r for r in rows if r.get("date") == latest]
    baseline_start = (date.fromisoformat(latest)-timedelta(days=LOOKBACK_DAYS)).isoformat() if dated else None
    # 欠測日はゼロとみなさない。最新日と過去の比較窓だけを使用する。
    window = [r for r in rows if not dated or r["date"] >= baseline_start]
    daily = defaultdict(lambda: [0,0])
    for row in window:
        key = (row[dimension],row.get("date"))
        daily[key][0] += row["plan"]
        daily[key][1] += row["actual"]
    groups = sorted({k[0] for k in daily})
    if len(groups)>200:
        raise ValueError("Demo group limit exceeded (200)")
    by_group = defaultdict(list)
    for (group,day),(planned,actual) in daily.items():
        rate = 100*(planned-actual)/planned if planned>0 else None
        by_group[group].append({"date":day,"plan":planned,"actual":actual,"rate":rate})

    findings=[]
    for group in groups:
        points=sorted(by_group[group],key=lambda p:p["date"] or "")
        today=next((p for p in points if p["date"]==latest),None)
        history=[p["rate"] for p in points if p["date"]!=latest and p["rate"] is not None]
        record={"group":group,"status":"not_evaluable","reason":"","history_count":len(history),
                "plan":today["plan"] if today else None,"actual":today["actual"] if today else None,
                "rate_pct":round(today["rate"],4) if today and today["rate"] is not None else None,
                "median_pct":None,"mad_pp":None,"scale_pp":None,"threshold_pct":None,
                "delta_pp":None,"score":None}
        if not dated:
            record["reason"]="日付付きの過去実績がありません"
        elif today is None:
            record["reason"]="当日の実績レコードなし"
        elif today["rate"] is None:
            record["reason"]="当日の計画数がゼロ"
        elif len(history)<MIN_HISTORY:
            record["reason"]=f"有効な過去日数が不足（{len(history)}/{MIN_HISTORY}）"
        else:
            center=median(history)
            mad=median(abs(value-center) for value in history)
            scale=max(MAD_FACTOR*mad,SCALE_FLOOR_PP)
            delta=today["rate"]-center
            score=delta/scale
            threshold=center+max(SCORE_LIMIT*scale,DELTA_LIMIT_PP)
            hit=delta>=DELTA_LIMIT_PP and score>=SCORE_LIMIT
            record.update(status="candidate" if hit else "within_rule",
                          reason="未達率が過去基準と検知条件を超過" if hit else "今回の検知条件に該当しない",
                          median_pct=round(center,4),mad_pp=round(mad,4),scale_pp=round(scale,4),
                          threshold_pct=round(threshold,4),delta_pp=round(delta,4),score=round(score,4))
        findings.append(record)
    findings.sort(key=lambda r:(0 if r["status"]=="candidate" else 1 if r["status"]=="not_evaluable" else 2,
                                 -(r["score"] if r["score"] is not None else float("-inf")),r["group"]))
    candidates=[r for r in findings if r["status"]=="candidate"]
    focus=candidates[0] if candidates else None
    drill=[]
    if focus and include_drilldown:
        subset=[r for r in current if r[dimension]==focus["group"]]
        for dim in DIMENSIONS:
            if dim==dimension:
                continue
            for item in describe(subset,dim)["breakdown"][:5]:
                drill.append({"dimension":dim,"label":LABELS[dim],"group":item["group"],
                              "plan":item["plan"],"actual":item["actual"],"positive_gap":item["positive_gap"]})
    trend=[]
    # グラフは候補優先の最大8グループ。判定一覧は全グループを保持する。
    if dated:
        for item in findings[:8]:
            for point in sorted(by_group[item["group"]],key=lambda p:p["date"]):
                trend.append({"group":item["group"],"date":point["date"],
                              "rate_pct":round(point["rate"],4) if point["rate"] is not None else None})
    planned=sum(r["plan"] for r in current)
    actual=sum(r["actual"] for r in current)
    trace=[
        {"step":"profile","evidence":f"当日{len(current)}行、比較窓{LOOKBACK_DAYS}暦日（当日除外）"},
        {"step":"detect","evidence":f"{len(candidates)}件の異常候補、{sum(r['status']=='not_evaluable' for r in findings)}件の判定不能"},
        {"step":"drill_down","evidence":f"{LABELS[dimension]} {focus['group']} を深掘り" if focus else "異常候補がないため深掘り停止"},
    ]
    return {
        "model":"daily-shortfall-mad-v1","synthetic_only":True,"dimension":dimension,
        "dimension_label":LABELS[dimension],"as_of":latest,"baseline_start":baseline_start,
        "planned":planned,"actual":actual,
        "attainment_pct":round(100*actual/planned,2) if planned else None,"filtered_rows":len(current),
        "policy":{"lookback_days":LOOKBACK_DAYS,"min_history_days":MIN_HISTORY,"mad_factor":MAD_FACTOR,
                  "scale_floor_pp":SCALE_FLOOR_PP,"score_limit":SCORE_LIMIT,"delta_limit_pp":DELTA_LIMIT_PP},
        "candidate_count":len(candidates),"not_evaluable_count":sum(r["status"]=="not_evaluable" for r in findings),
        "within_rule_count":sum(r["status"]=="within_rule" for r in findings),
        "breakdown":findings,"focus":focus,"drill_down":drill,"trend":trend,"trace":trace,
        "next_action":"停止・投入・品種構成・品質・計画変更を照合し、現場で仮説を検証する。" if focus else
                      "判定不能のデータ範囲を確認する。" if any(r["status"]=="not_evaluable" for r in findings) else
                      "今回の条件で異常候補はない。次の観測を待つ。",
        "limitation":"合成データでの未校正の検知ルール。曜日・品種構成・負荷変化は未補正。正常の保証、因果推定、故障予知ではない。",
    }
