"""許可された合成スナップショットの投影とサーバー側の探索再計算。"""
from hashlib import sha256
from pathlib import Path
import math
import re
from typing import Literal
from examples.history_fixture import make_history,known_dated_history
from examples.mock_simulator import load_history_rows
from examples.measurement_contracts import MeasurementBundle
from examples.measurement_fixture import fixture_bytes
from shared.investigation_contracts import Evidence,canonical_sha256

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 512_000
MAX_ROWS = 2000
Table = Literal["production", "quality", "cycles", "sensors"]

def fields(*definitions):
    return [{"fid": key, "name": label, "semanticType": semantic,
             "analyticType": "measure" if semantic == "quantitative" else "dimension"}
            for key, label, semantic in definitions]


EQUIPMENT = ("equipment", "設備", "nominal")
DAY = ("day", "測定日", "temporal")
SAMPLE_ID = ("sample_id", "サンプルID（日・設備内）", "nominal")
PRODUCTION_FIELDS = fields(EQUIPMENT, ("product", "品番", "nominal"), ("lane", "レーン", "nominal"),
                          ("plan", "計画数量（個）", "quantitative"), ("actual", "実績数量（個）", "quantitative"),
                          ("net_gap", "計画−実績（個）", "quantitative"),
                          ("positive_gap", "正の未達（個）", "quantitative"))
MEASUREMENT_FIELDS = {
    "quality": fields(DAY, EQUIPMENT, ("inspected", "検査数（個）", "quantitative"),
                      ("defective", "不良数（個）", "quantitative")),
    "cycles": fields(DAY, EQUIPMENT, SAMPLE_ID, ("duration_s", "サイクル時間（秒）", "quantitative")),
    "sensors": fields(DAY, EQUIPMENT, SAMPLE_ID, ("temperature_c", "温度（℃）", "quantitative"),
                      ("vibration_mm_s", "振動（mm/s）", "quantitative"),
                      ("current_a", "電流（A）", "quantitative")),
}


def project_table(data: bytes, table: Table):
    if len(data)>MAX_BYTES:
        raise ValueError("Snapshot byte budget exceeded")
    measured=table!="production"
    # データ契約だけでは実データでない証明にならない。既知fixtureとの完全照合も必須。
    if measured:
        if data != fixture_bytes():
            raise ValueError("Unknown measurement fixture")
        bundle = MeasurementBundle.model_validate_json(data)
        rows = [r.model_dump(mode="json") for r in getattr(bundle, table)]
        descriptors = MEASUREMENT_FIELDS[table]
        scope = "設備・日別集計" if table == "quality" else "日・設備・サンプル単位"
    else:
        sample = (ROOT / "examples" / "sample.csv").read_bytes()
        known = {sample.replace(b"\r\n", b"\n"), make_history(sample)}
        if data.replace(b"\r\n", b"\n") not in known and not known_dated_history(data,ROOT):
            raise ValueError("Unknown production fixture")
        rows = load_history_rows(data)
        for row in rows:
            row["net_gap"] = row["plan"] - row["actual"]
            row["positive_gap"] = max(0, row["net_gap"])
        dated = "date" in rows[0]
        descriptors = (fields(("date", "生産日", "temporal")) if dated else []) + PRODUCTION_FIELDS
        scope = "保存済み全日・全行（既存ダッシュボードの最新日集計とは異なる）" if dated else "日付なし・保存済み全行"
    if not rows or len(rows) > MAX_ROWS:
        raise ValueError("Row budget exceeded or empty snapshot")
    # 既知列の投影だけ。Notebook、任意パス、未許可列は公開しない。
    rows = [{f["fid"]: row[f["fid"]] for f in descriptors} for row in rows]
    return rows, descriptors, scope


# ブラウザの集計仕様を独立したPython実装で検証する。表示値やコードは受け取らない。
AGG_LABELS={"sum":"合計","mean":"平均","min":"最小","max":"最大","p95":"95パーセンタイル","ratio":"加重比率","count":"有効件数"}
TABLE_LABELS={"production":"生産実績","quality":"品質","cycles":"サイクルタイム","sensors":"センサー"}

def finite(v):
    return type(v) in (int,float) and math.isfinite(v)

def metrics(table, descriptors):
    additive=table in ("production","quality")
    result={f["fid"]:{**f,"aggregations":("sum","mean","min","max","count") if additive else ("mean","min","max","p95","count")}
            for f in descriptors if f["semanticType"]=="quantitative"}
    if table=="production":
        result["attainment"]={"name":"計画達成率（%）","aggregations":("ratio",),"numerator":"actual","denominator":"plan"}
    elif table=="quality":
        result["defect_rate"]={"name":"不良率（%）","aggregations":("ratio",),"numerator":"defective","denominator":"inspected"}
    return result

def aggregate(rows,fid,metric,agg):
    if agg=="ratio":
        valid=[r for r in rows if finite(r[metric["numerator"]]) and finite(r[metric["denominator"]])]
        num=sum(r[metric["numerator"]] for r in valid)
        den=sum(r[metric["denominator"]] for r in valid)
        return {"value":100*num/den if den>0 else None,"valid":len(valid),"total":len(rows)}
    values=[r[fid] for r in rows if finite(r[fid])]
    count=len(values)
    if agg=="count":value=count
    elif not count:value=None
    elif agg=="sum":value=sum(values)
    elif agg=="mean":value=sum(values)/count
    elif agg=="min":value=min(values)
    elif agg=="max":value=max(values)
    elif agg=="p95":
        values.sort()
        rank=(count-1)*.95
        lo,hi=math.floor(rank),math.ceil(rank)
        value=values[lo]+(values[hi]-values[lo])*(rank-lo)
    else:raise ValueError("Unsupported aggregation")
    return {"value":value,"valid":count,"total":len(rows)}

def natural_key(value):
    # 固定合成fixtureのASCII日付・設備・品番・IDに対する自然順。
    return tuple((0,int(p)) if p.isdigit() else (1,p) for p in re.split(r"(\d+)",value))

def calculate(data,table,spec):
    rows,descriptors,scope=project_table(data,table)
    dims={f["fid"]:f["name"] for f in descriptors if f["analyticType"]=="dimension"}
    raw={f["fid"]:f["name"] for f in descriptors if f["semanticType"]=="quantitative"}
    measures=metrics(table,descriptors)
    if spec.split and spec.split not in dims:
        raise ValueError("Invalid series")
    # 空文字は「すべて」。存在しない列や値を黙って無視しない。
    for key,val in spec.filters.items():
        if key not in dims or (val and not any(r[key]==val for r in rows)):
            raise ValueError("Invalid filter")
    selected=[r for r in rows if all(not v or r[k]==v for k,v in spec.filters.items())]
    if not selected:raise ValueError("No selected observations to attach")
    if spec.kind=="scatter":
        if spec.x not in raw or spec.y not in raw or spec.x==spec.y or spec.agg:
            raise ValueError("Invalid scatter specification")
        values=[{"x":r[spec.x],"y":r[spec.y],"series":str(r[spec.split]) if spec.split else "全体"}
                for r in selected if finite(r[spec.x]) and finite(r[spec.y])]
        if not values:raise ValueError("No valid paired observations")
        result={"kind":"scatter","selected":len(selected),"values":values,"missing":len(selected)-len(values)}
        labels={"x":raw[spec.x],"y":raw[spec.y]}
    else:
        if spec.x not in dims or spec.split==spec.x or spec.y not in measures:
            raise ValueError("Invalid grouped specification")
        metric=measures[spec.y]
        if spec.agg not in metric["aggregations"]:
            raise ValueError("Invalid aggregation")
        groups={}
        for row in selected:
            key=(str(row[spec.x]),str(row[spec.split]) if spec.split else "全体")
            groups.setdefault(key,[]).append(row)
        values=[{"label":label,"series":series,**aggregate(group,spec.y,metric,spec.agg)}
                for (label,series),group in sorted(groups.items(),key=lambda pair:(natural_key(pair[0][0]),natural_key(pair[0][1])))]
        result={"kind":"grouped","selected":len(selected),"values":values,"metric":metric["name"],"overall":aggregate(selected,spec.y,metric,spec.agg)}
        labels={"x":dims[spec.x],"y":AGG_LABELS[spec.agg]+"："+metric["name"]}
    return result,labels,scope,len(rows)

def exploration_evidence(ctx,data,action):
    if action.data_sha256!=ctx.data_sha256 or sha256(data).hexdigest()!=ctx.data_sha256:
        raise ValueError("Exploration snapshot digest mismatch")
    if (ctx.kind=="production")!=(action.table=="production"):
        raise ValueError("Exploration table does not match source dataset")
    result,labels,scope,total=calculate(data,action.table,action.spec)
    if result["kind"]=="scatter":
        columns=[labels["x"],labels["y"],"系列"]
        rows=[[r["x"],r["y"],r["series"]] for r in result["values"]]
        conclusion=f"有効点{len(rows)}件、欠測除外{result['missing']}件"
    else:
        columns=[labels["x"],"系列",labels["y"],"有効行","全行"]
        rows=[[r["label"],r["series"],r["value"],r["valid"],r["total"]] for r in result["values"]]
        val=result["overall"]["value"]
        conclusion="全対象集計="+("判定不能" if val is None else f"{val:.6g}")
    summary=f"{TABLE_LABELS[action.table]}の自由探索を再計算：対象{result['selected']}/{total}行、{conclusion}。"
    facts={"schema":"factory-exploration-evidence-v1","table":action.table,"spec":action.spec.model_dump(mode="json"),
           "result":result,"labels":labels,"scope":scope,"source_row_count":total,"preview_rows":min(50,len(rows)),
           "result_sha256":canonical_sha256(result)}
    # 元の全結果はfactsに保存し、タイムラインの表だけ50行に制限。
    return Evidence(kind="calculated",method_id="visual-exploration-recompute-v1",
        recipe_sha256=sha256(Path(__file__).read_text(encoding="utf-8").encode()).hexdigest(),
        source_analysis_id=action.analysis_id,data_sha256=ctx.data_sha256,as_of=ctx.as_of,
        summary=summary,columns=columns,rows=rows[:50],facts=facts,
        limitation="合成データの記述的探索。表は先頭50行まで（全計算値は計算根拠に保存）。対象日は元データの基準日で、絞り込み期間は保存条件を参照。因果・統計的有意性は未検証。",
        next_check="探索の気付きを仮説として登録し、対象日・対象設備・比較基準を確認したうえで承認付きNotebookで追加検証する。")
