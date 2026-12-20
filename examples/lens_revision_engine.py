"""選択された設備の詳細表示を作る。元の測定値・判定ルールは変更しない。"""
from copy import deepcopy

EQUIPMENT=("A","B","C","D")
REQUESTS={f"設備{g}の不良率推移を表示して":g for g in EQUIPMENT}

def focus_for_request(note):
    if note not in REQUESTS:
        raise ValueError("Unsupported fixed revision request")
    return REQUESTS[note]

def revise_report(base, focus=None):
    if focus is not None and focus not in EQUIPMENT:
        raise ValueError("Unknown equipment")
    quality=[r for r in base["breakdown"] if r["method"]=="quality-p-chart-v1"]
    if focus is not None and not any(r["equipment"]==focus for r in quality):
        raise ValueError("Focus absent in snapshot")
    findings=[deepcopy(r) for r in quality if focus is None or r["equipment"]==focus]
    trend=[deepcopy(r) for r in base["quality_trend"] if focus is not None and r["equipment"]==focus]
    return {"model":"measurement-lens-revision-v1","synthetic_only":True,"as_of":base["as_of"],
            "focus":focus,"candidate_count":base["candidate_count"],"not_evaluable_count":base["not_evaluable_count"],
            "breakdown":findings,"quality_trend":trend,
            "limitation":"合成データ。過去グラフは対象日に推定した基準の遡及表示。原因推定ではない。"}
