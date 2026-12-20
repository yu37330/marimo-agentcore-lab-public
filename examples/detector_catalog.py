"""固定バージョンの検知ポリシーのカタログ。検知と調査を分離する。"""
from copy import deepcopy
from dataclasses import dataclass, asdict
from datetime import date, timedelta
try:
    from .anomaly_engine import detect, LABELS
    from .cusum_detector import CUSUM_ID, scan_cusum
    from .mock_simulator import DIMENSIONS, load_history_rows, describe
except ImportError:
    from anomaly_engine import detect, LABELS
    from cusum_detector import CUSUM_ID, scan_cusum
    from mock_simulator import DIMENSIONS, load_history_rows, describe

DEFAULT_DETECTOR="daily-shortfall-mad-v1"
PERSISTENT_DETECTOR="daily-shortfall-consecutive-v1"
RULE_TEXT="過去14暦日の中央値・MAD（最低7有効日、スケール下限2 pp）。スコア3.5以上かつ悪化5 pp以上。対象日を基準に含めない。"

@dataclass(frozen=True)
class DetectorSpec:
    id: str
    title: str
    description: str
    method: str
    confirmation_days: int
    skill: str = "factory-anomaly"
    synthetic_only: bool = True

CATALOG={
    DEFAULT_DETECTOR:DetectorSpec(DEFAULT_DETECTOR,"日次の急激な未達悪化",RULE_TEXT,"median_mad",1),
    PERSISTENT_DETECTOR:DetectorSpec(PERSISTENT_DETECTOR,"3日連続の異常候補",
        RULE_TEXT+" 同じグループが3暦日連続で日次ルールに該当したときだけ候補とする。","consecutive_mad",3),
    CUSUM_ID:DetectorSpec(CUSUM_ID,"累積偏差（CUSUM）",
        "監視7暦日、その前の14暦日（最低7有効日）で中央値・MADを固定。スケール下限2 pp、片側累積 S=max(0,S+z-0.5)、対象日S>=5で候補。監視窓は完全観測が必要。","cusum",1)
}

def catalog():
    return [asdict(item) for item in CATALOG.values()]

def scan_detector(data: bytes, dimension: str, detector_id: str=DEFAULT_DETECTOR) -> dict:
    spec=CATALOG.get(detector_id)
    if spec is None:
        raise ValueError("Unknown detector")
    report=scan_cusum(data,dimension) if detector_id==CUSUM_ID else detect(data,dimension,include_drilldown=False)
    if spec.confirmation_days==3:
        # 3日間は各観測日より過去のデータだけで独立して判定する。
        # 過去の異常が次の日の基準に入るため、持続的なシフトの感度は未校正。
        today=report["as_of"]
        prior=[]
        if today:
            available={r["date"] for r in load_history_rows(data)}
            for offset in (2,1):
                day=(date.fromisoformat(today)-timedelta(days=offset)).isoformat()
                previous=detect(data,dimension,as_of=day,include_drilldown=False) if day in available else None
                prior.append({r["group"]:r["status"] for r in previous["breakdown"]} if previous else {})
        else:
            prior=[{},{}]
        for row in report["breakdown"]:
            statuses=[p.get(row["group"],"not_evaluable") for p in prior]+[row["status"]]
            row["confirmation_days"]=sum(s=="candidate" for s in statuses)
            row["confirmation_statuses"]=" / ".join(statuses)
            if "not_evaluable" in statuses:
                row.update(status="not_evaluable",reason="3日連続の判定に必要な有効観測・履歴が不足")
            elif all(s=="candidate" for s in statuses):
                row.update(status="candidate",reason="同じグループが3暦日連続で日次ルールに該当")
            else:
                row.update(status="within_rule",reason="3日連続の検知条件に非該当")
        report["breakdown"].sort(key=lambda r:(0 if r["status"]=="candidate" else 1 if r["status"]=="not_evaluable" else 2,
            -(r["score"] if r["score"] is not None else float("-inf")),r["group"]))
        candidates=[r for r in report["breakdown"] if r["status"]=="candidate"]
        report["candidate_count"]=len(candidates)
        report["not_evaluable_count"]=sum(r["status"]=="not_evaluable" for r in report["breakdown"])
        report["within_rule_count"]=sum(r["status"]=="within_rule" for r in report["breakdown"])
        report["focus"]=candidates[0] if candidates else None
        report["trace"]=[report["trace"][0],{"step":"detect","evidence":
            f"3日連続の条件該当 {len(candidates)}件、判定不能 {report['not_evaluable_count']}件"}]
        report["model"]=PERSISTENT_DETECTOR
        report["policy"]["confirmation_days"]=3
        report["limitation"]+=" 連続条件は日次基準を再利用するため、長期シフトへの追従や検出感度は未検証。"
    else:
        report["trace"]=report["trace"][:2]
    report["detector_id"]=spec.id
    report["detector_title"]=spec.title
    report["rule_text"]=spec.description
    report["drill_down"]=[]
    report["investigation_status"]="pending" if report["focus"] else "skipped"
    report["next_action"]=("優先候補を自動調査する。" if report["focus"] else
        "判定不能のデータ範囲を確認する。" if report["not_evaluable_count"] else
        "今回のルールでは候補なし。次の観測を待つ。")
    return report

def investigate(data: bytes, report: dict) -> dict:
    """ゲート通過時だけ呼び出す、決定論的な調査モック。"""
    if not report.get("focus") or report["candidate_count"]<=0:
        raise ValueError("Investigation requires an anomaly candidate")
    result=deepcopy(report)
    focus=result["focus"]
    dimension=result["dimension"]
    current=[r for r in load_history_rows(data)
             if r.get("date")==result["as_of"] and r[dimension]==focus["group"]]
    if not current:
        raise ValueError("Focus observation missing")
    drill=[]
    for dim in DIMENSIONS:
        if dim==dimension:
            continue
        for item in describe(current,dim)["breakdown"][:5]:
            drill.append({"dimension":dim,"label":LABELS[dim],"group":item["group"],
                          "plan":item["plan"],"actual":item["actual"],"positive_gap":item["positive_gap"]})
    result["drill_down"]=drill
    result["investigation_status"]="mock_completed"
    result["trace"].append({"step":"drill_down","evidence":f"{LABELS[dimension]} {focus['group']} を別の集計軸で調査"})
    result["next_action"]="停止・投入・品種構成・品質・計画変更を照合し、現場で仮説を検証する。"
    return result

def evaluate(data: bytes, dimension: str, detector_id: str=DEFAULT_DETECTOR) -> dict:
    report=scan_detector(data,dimension,detector_id)
    return investigate(data,report) if report["candidate_count"] else report
