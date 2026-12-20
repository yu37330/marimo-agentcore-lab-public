"""決定論的な自動探索ポリシー。LLMや因果推定を使用しない。"""
from collections import defaultdict
try:
    from .mock_simulator import DIMENSIONS, describe
except ImportError:
    from mock_simulator import DIMENSIONS, describe

LABELS={"equipment":"設備","product":"品番","lane":"レーン"}

def explore(rows: list[dict], preferred: str = "equipment") -> dict:
    if preferred not in DIMENSIONS:
        raise ValueError("Unsupported dimension")
    baseline=describe(rows,preferred)
    total=baseline["recoverable_gap"]
    trace=[{"step":1,"action":"profile","question":"データの概要は？",
            "evidence":f"{len(rows)}行、計画{baseline['planned']}個、実績{baseline['actual']}個、正の未達{total}個"}]
    candidates=[]
    for dim in DIMENSIONS:
        groups=describe(rows,dim)["breakdown"]
        top=groups[0]
        # 少数のカテゴリーへの集中は必ずしも原因ではない。
        eligible=len(groups)>1 and total>0
        candidates.append({"dimension":dim,"label":LABELS[dim],"group_count":len(groups),
            "top_group":top["group"],"gap":top["positive_gap"],
            "share_pct":round(100*top["positive_gap"]/total,2) if total else 0,
            "eligible":eligible})
    trace.append({"step":2,"action":"scan","question":"どの集計軸に未達が集中している？",
                  "evidence":" / ".join(f"{c['label']} {c['top_group']}: {c['share_pct']}%" for c in candidates)})
    ranked=sorted([c for c in candidates if c["eligible"]],
                  key=lambda c:(-c["gap"],c["dimension"]!=preferred,c["dimension"]))
    focus=None
    drill=[]
    if ranked:
        focus=ranked[0]
        subset=[r for r in rows if r[focus["dimension"]]==focus["top_group"]]
        trace.append({"step":3,"action":"focus","question":"どこを深掘りする？",
                      "evidence":f"{focus['label']} {focus['top_group']}、正の未達{focus['gap']}個。最大集中率による探索上の選択。"})
        for dim in DIMENSIONS:
            if dim==focus["dimension"]:
                continue
            groups=defaultdict(lambda:{"plan":0,"actual":0,"gap":0,"rows":0})
            for row in subset:
                g=groups[row[dim]]
                g["plan"]+=row["plan"]; g["actual"]+=row["actual"]
                g["gap"]+=max(0,row["plan"]-row["actual"]); g["rows"]+=1
            for key,v in sorted(groups.items(),key=lambda kv:(-kv[1]["gap"],kv[0]))[:5]:
                drill.append({"dimension":dim,"label":LABELS[dim],"group":key,**v})
        trace.append({"step":4,"action":"drill_down","question":"選択したグループの内訳は？",
                      "evidence":" / ".join(f"{r['label']} {r['group']}: {r['gap']}個" for r in drill if r["gap"]>0) or "正の未達なし"})
        next_action="設備停止・投入実績・品質データと照合し、現場で候補を検証する。"
    else:
        trace.append({"step":3,"action":"stop","question":"追加探索が必要か？",
                      "evidence":"正の未達がない、または複数グループの比較ができないため停止。"})
        next_action="入力範囲や追加データの有無を確認する。"
    trace.append({"step":len(trace)+1,"action":"recommend_check","question":"次に何を確認する？","evidence":next_action})
    return {"model":"mock-exploration-v1","mock_only":True,"planned":baseline["planned"],
            "actual":baseline["actual"],"attainment_pct":baseline["attainment_pct"],
            "recoverable_gap":total,"filtered_rows":len(rows),"breakdown":candidates,
            "focus":focus,"drill_down":drill,"trace":trace,"next_action":next_action,
            "limitation":"集中率はカテゴリー数・構成の影響を受ける探索指標。因果関係や統計的異常を確定しない。"}
