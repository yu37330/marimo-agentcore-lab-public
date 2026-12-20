"""データ理解→分析手法選択→仮説比較→条件付き調査の決定論的オーケストレーター。"""
import csv
import io
from datetime import date,timedelta
from statistics import median
try:
    from .mock_simulator import DIMENSIONS,load_history_rows,load_rows
    from .anomaly_engine import LOOKBACK_DAYS,MIN_HISTORY,LABELS
    from .cusum_detector import CUSUM_ID,grouped_series,eligible as cusum_eligible
    from .detector_catalog import CATALOG,DEFAULT_DETECTOR,PERSISTENT_DETECTOR,scan_detector,investigate
    from .exploration_engine import explore
except ImportError:
    from mock_simulator import DIMENSIONS,load_history_rows,load_rows
    from anomaly_engine import LOOKBACK_DAYS,MIN_HISTORY,LABELS
    from cusum_detector import CUSUM_ID,grouped_series,eligible as cusum_eligible
    from detector_catalog import CATALOG,DEFAULT_DETECTOR,PERSISTENT_DETECTOR,scan_detector,investigate
    from exploration_engine import explore

RESEARCH_ID="factory-research-v1"
METHOD_ORDER=(DEFAULT_DETECTOR,CUSUM_ID,PERSISTENT_DETECTOR)
HYPOTHESES={
    DEFAULT_DETECTOR:"当日未達率が過去の通常範囲から悪化",
    CUSUM_ID:"監視窓内で正の標準化偏差が累積",
    PERSISTENT_DETECTOR:"日次ルールが3暦日連続で成立",
}

def _daily_eligible(points,day):
    if day is None or day not in points or points[day]["rate"] is None:
        return False
    start=(date.fromisoformat(day)-timedelta(days=LOOKBACK_DAYS)).isoformat()
    return sum(start<=d<day and p["rate"] is not None for d,p in points.items())>=MIN_HISTORY

def eligibility(points,latest):
    days=[(date.fromisoformat(latest)-timedelta(days=i)).isoformat() for i in (2,1,0)] if latest else []
    return {DEFAULT_DETECTOR:_daily_eligible(points,latest),
            CUSUM_ID:cusum_eligible(points,latest),
            PERSISTENT_DETECTOR:bool(days) and all(_daily_eligible(points,d) for d in days)}

def profile_data(data: bytes,dimension: str) -> tuple[dict,list[dict],dict]:
    # 対応する固定スキーマだけを検証する。未対応列は分析対象に含めない。
    rows=load_history_rows(data)
    dated="date" in rows[0]
    dates=sorted({r["date"] for r in rows}) if dated else []
    latest=dates[-1] if dated else None
    current=[r for r in rows if r.get("date")==latest]
    start=dates[0] if dates else None
    days=(date.fromisoformat(latest)-date.fromisoformat(start)).days+1 if dated else 0
    series=grouped_series(rows,dimension)
    valid={key:eligibility(points,latest) for key,points in series.items()}
    profile={"rows":len(rows),"observed_days":len(dates),"missing_calendar_days":days-len(dates),
        "start_date":start,"end_date":latest,"dated":dated,"current_rows":len(current),
        "zero_plan_rows":sum(r["plan"]==0 for r in rows),"current_plan":sum(r["plan"] for r in current),
        "current_actual":sum(r["actual"] for r in current),"groups":len(series),
        "plan_min":min(r["plan"] for r in rows),"plan_median":median(r["plan"] for r in rows),
        "plan_max":max(r["plan"] for r in rows),
        "current_groups":len({r[dimension] for r in current}),
        "current_axis_groups":sum(len({r[dim] for r in current}) for dim in DIMENSIONS),
        "actual_min":min(r["actual"] for r in rows),"actual_median":median(r["actual"] for r in rows),
        "actual_max":max(r["actual"] for r in rows)}
    header=next(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    types={**{d:"category" for d in DIMENSIONS},"plan":"integer","actual":"integer","date":"date"}
    columns=[{"column":name,"type":types.get(name,"unsupported"),"status":"validated" if name in types else "not_analyzed"} for name in header]
    return profile,columns,valid

def research(data: bytes,dimension: str="equipment") -> dict:
    profile,columns,valid=profile_data(data,dimension)
    current_plan=profile["current_plan"]
    method_rows=[]
    scans={}
    trace=[{"step":"profile","decision":"データ理解","evidence":f"{profile['rows']}行、観測日{profile['observed_days']}日、集計軸{LABELS[dimension]}"}]
    for method in METHOD_ORDER:
        count=sum(flags[method] for flags in valid.values())
        entry={"method":method,"title":CATALOG[method].title,"hypothesis":HYPOTHESES[method],
            "eligible_groups":count,"evaluated_groups":0,"candidates":0,"candidate_groups":"—","status":"skipped","reason":""}
        if count:
            result=scan_detector(data,dimension,method)
            scans[method]=result
            groups=[r["group"] for r in result["breakdown"] if r["status"]=="candidate"]
            evaluated=result["candidate_count"]+result["within_rule_count"]
            entry.update(evaluated_groups=evaluated,candidates=len(groups),
                candidate_groups=", ".join(groups) or "—",status="executed",
                reason=f"候補{len(groups)}件、判定不能{result['not_evaluable_count']}件")
        else:
            entry["reason"]="日付・比較期間・有効観測の条件を満たすグループなし"
        method_rows.append(entry)
        trace.append({"step":"method","decision":entry["title"],"evidence":entry["reason"]})
    # 優先順位は事前固定。スコアの単位が違うため、方法間の直接比較や多数決はしない。
    chosen=next((method for method in METHOD_ORDER if method in scans and scans[method]["candidate_count"]>0),None)
    drill=[]; focus=None; comparison=[]; cross=None
    all_groups=sorted({r["group"] for v in scans.values() for r in v["breakdown"]})
    mappings={m:{r["group"]:r for r in result["breakdown"]} for m,result in scans.items()}
    evidence=[]
    for method,result in scans.items():
        for r in result["breakdown"]:
            evidence.append({"method":method,"group":r["group"],"status":r["status"],
                "rate_pct":r["rate_pct"],"baseline_pct":r["median_pct"],
                "score":r["score"],"score_type":"CUSUM" if method==CUSUM_ID else "daily_standardized",
                "history_count":r["history_count"],"reason":r["reason"]})
    for group in all_groups:
        item={"group":group}
        for method,key in [(DEFAULT_DETECTOR,"mad"),(CUSUM_ID,"cusum"),(PERSISTENT_DETECTOR,"consecutive")]:
            finding=mappings.get(method,{}).get(group,{})
            item[key]=finding.get("status","not_run")
        comparison.append(item)
    if chosen:
        report=investigate(data,scans[chosen])
        focus={"dimension":dimension,"label":LABELS[dimension],"group":report["focus"]["group"],"method":chosen,
               "basis":"固定優先順位の候補内で最大スコア","score":report["focus"]["score"]}
        drill=report["drill_down"]
        decision="anomaly_investigated"
        trace.append({"step":"investigate","decision":"追加調査","evidence":f"{focus['label']} {focus['group']} を {CATALOG[chosen].title} の候補から選択"})
        next_action=report["next_action"]
    elif not scans and current_plan>0:
        # 時系列検定ができない場合のみ、当日未達集中度の記述分析へ切り替える。
        cross=explore(load_rows(data),dimension)
        if cross["focus"]:
            f=cross["focus"]
            focus={"dimension":f["dimension"],"label":f["label"],"group":f["top_group"],"method":"gap-concentration-v1",
                   "basis":"当日未達の集中度。異常検知ではない","score":None}
            drill=[{"dimension":r["dimension"],"label":r["label"],"group":r["group"],"plan":r["plan"],
                    "actual":r["actual"],"positive_gap":r["gap"]} for r in cross["drill_down"]]
        decision="descriptive_fallback"
        trace.append({"step":"fallback","decision":"当日断面の記述分析","evidence":"時系列手法を選択できないため未達集中度を確認（異常判定はしない）"})
        next_action="日付付きの有効な過去実績を取得し、時系列検知を再評価する。"
    else:
        decision="no_temporal_candidate" if scans else "insufficient_data"
        trace.append({"step":"stop","decision":"調査停止","evidence":"実行したルールに候補なし" if scans else "判定可能なデータが不足"})
        next_action="追加データと判定不能範囲を確認する。候補なしは正常保証ではない。"
    method_rows.append({"method":"gap-concentration-v1","title":"当日未達の集中度","hypothesis":"未達が一部グループへ集中",
        "eligible_groups":profile["current_axis_groups"] if current_plan>0 else 0,"evaluated_groups":profile["current_axis_groups"] if cross else 0,
        "candidates":0,"candidate_groups":"—","status":"executed" if cross else "skipped",
        "reason":"時系列不可時の記述分析（異常候補数ではない）" if cross else "時系列検知または計画数不足により不要"})
    unavailable=[{"method":"歩留まり分析","reason":"総処理数・良品数の入力契約が未整備"},
                 {"method":"サイクルタイム・多変量異常","reason":"設備イベント時刻・連続センサー値の入力契約が未整備"}]
    return {"model":RESEARCH_ID,"synthetic_only":True,"dimension":dimension,"dimension_label":LABELS[dimension],
        "as_of":profile["end_date"],"planned":current_plan,"actual":profile["current_actual"],
        "attainment_pct":round(100*profile["current_actual"]/current_plan,2) if current_plan else None,
        "filtered_rows":profile["current_rows"],"decision":decision,"method_count":len(scans)+(1 if cross else 0),
        "temporal_methods":len(scans),"profile":profile,"columns":columns,"methods":method_rows,
        "comparison":comparison,"evidence":evidence,"focus":focus,"drill_down":drill,"trace":trace,"unavailable":unavailable,
        "next_action":next_action,"limitation":"決定論的な探索モック。各手法の根拠は同じ実績で相互依存し、独立した証明ではない。未校正の閾値、製品構成・曜日未補正。物理原因や異常の正解ラベルはない。"}
