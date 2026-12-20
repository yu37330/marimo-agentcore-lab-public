"""固定スキルカタログによる測定データのAuto Researchモック。"""
from datetime import timedelta
from statistics import median
from math import sqrt
import numpy as np
try:
    from .measurement_contracts import MeasurementBundle
except ImportError:
    from measurement_contracts import MeasurementBundle

MODEL="measurement-research-v1"
FEATURES=("temperature_c","vibration_mm_s","current_a")
CATALOG=(
    {"id":"quality-p-chart-v1","title":"品質 p管理図","source":"quality","unit":"不良率 %","skill":"factory-measurements",
     "rule":"過去14暦日の加重不良率、7有効日以上、期待不良/良品数各5以上。上側3σの近似管理限界。"},
    {"id":"cycle-tail-v1","title":"サイクルタイム分位点","source":"cycles","unit":"秒","skill":"factory-measurements",
     "rule":"過去40サンプル・7日以上、当日8件以上。過去P95超過割合40%以上かつ中央値10%以上悪化。"},
    {"id":"sensor-pca-spe-v1","title":"PCA 残差異常","source":"sensors","unit":"標準化残差二乗和","skill":"factory-measurements",
     "rule":"過去40完全サンプル・7日以上、当日8完全件以上、両期間完全率80%以上。標準化PCA2成分の残差SPE、過去P99または0.05の大きい方を超える割合40%以上。"},
)

def number(x):
    return round(float(x),6) if x is not None else None

def basic(group,method,past,current):
    return {"method":method,"equipment":group,"status":"not_evaluable","reason":"","baseline_count":len(past),
        "current_count":len(current),"valid_baseline":len(past),"valid_current":len(current),
        "baseline_value":None,"current_value":None,"limit":None,"tail_pct":None}

def quality_result(group,past,current):
    r=basic(group,CATALOG[0]["id"],past,current)
    past=[p for p in past if p.inspected>0]
    current=[p for p in current if p.inspected>0]
    r.update(valid_baseline=len(past),valid_current=len(current))
    n=sum(p.inspected for p in past)
    today_n=sum(p.inspected for p in current)
    r.update(baseline_inspected=n,current_inspected=today_n,current_defective=sum(p.defective for p in current))
    if len({p.day for p in past})<7 or not today_n or not n:
        r["reason"]="過去有効日または当日検査数が不足"
        return r
    center=sum(p.defective for p in past)/n
    rate=r["current_defective"]/today_n
    r.update(baseline_value=number(100*center),current_value=number(100*rate))
    if min(today_n*center,today_n*(1-center))<5:
        r["reason"]="二項分布の正規近似に必要な期待度数が不足"
        return r
    limit=min(1,center+3*sqrt(center*(1-center)/today_n))
    hit=rate>limit
    r.update(status="candidate" if hit else "within_rule",limit=number(100*limit),
        reason="当日不良率が上側管理限界を超過" if hit else "今回の管理限界に非該当")
    return r

def cycle_result(group,past,current):
    r=basic(group,CATALOG[1]["id"],past,current)
    if len(past)<40 or len({p.day for p in past})<7 or len(current)<8:
        r["reason"]="比較日数またはサイクルサンプル不足"
        return r
    a=np.asarray([p.duration_s for p in past],dtype=float)
    b=np.asarray([p.duration_s for p in current],dtype=float)
    center=float(np.median(a)); now=float(np.median(b))
    limit=float(np.quantile(a,.95))
    tail=float(np.mean(b>limit))
    hit=tail>=.4 and now>=1.1*center
    r.update(status="candidate" if hit else "within_rule",baseline_value=number(center),
        current_value=number(now),limit=number(limit),tail_pct=number(100*tail),
        reason="上側分位点の超過割合と中央値の悪化が条件に該当" if hit else "今回の分位点ルールに非該当")
    return r

def complete(rows):
    return [r for r in rows if all(getattr(r,f) is not None for f in FEATURES)]

def matrix(rows):
    return np.asarray([[getattr(r,f) for f in FEATURES] for r in rows],dtype=float)

def sensor_result(group,past,current):
    r=basic(group,CATALOG[2]["id"],past,current)
    a_rows,b_rows=complete(past),complete(current)
    r.update(valid_baseline=len(a_rows),valid_current=len(b_rows),residual_feature=None,residual_contribution_pct=None)
    if len(a_rows)<40 or len({p.day for p in a_rows})<7 or len(b_rows)<8 or len(a_rows)<.8*len(past) or len(b_rows)<.8*len(current):
        r["reason"]="完全観測・比較日数・サンプル数が不足"
        return r
    a,b=matrix(a_rows),matrix(b_rows)
    center=a.mean(axis=0); scale=a.std(axis=0,ddof=1)
    if np.any(scale<=1e-9):
        r["reason"]="基準期間に定数特徴量がある"
        return r
    z=(a-center)/scale; y=(b-center)/scale
    eigenvalues,vectors=np.linalg.eigh(np.cov(z,rowvar=False))
    if eigenvalues[1]<=1e-9:
        r["reason"]="2成分を推定できる基準データのランクが不足"
        return r
    basis=vectors[:,-2:]
    projector=basis@basis.T
    # 過去だけで標準化・PCA・閾値を推定。当日は投影のみ。
    residual=z-z@projector
    actual_residual=y-y@projector
    baseline_spe=np.sum(residual**2,axis=1)
    current_spe=np.sum(actual_residual**2,axis=1)
    limit=max(float(np.quantile(baseline_spe,.99)),.05)
    tail=float(np.mean(current_spe>limit))
    hit=tail>=.4
    contribution=np.mean(actual_residual**2,axis=0)
    top=int(np.argmax(contribution))
    r.update(status="candidate" if hit else "within_rule",baseline_value=number(np.median(baseline_spe)),
        current_value=number(np.median(current_spe)),limit=number(limit),tail_pct=number(100*tail),
        residual_feature=FEATURES[top] if contribution.sum()>0 else None,
        residual_contribution_pct=number(100*contribution[top]/contribution.sum()) if contribution.sum()>0 else None,
        reason="PCA残差の超過割合が条件に該当" if hit else "今回のPCA残差ルールに非該当")
    return r

FUNCTIONS={"quality":quality_result,"cycles":cycle_result,"sensors":sensor_result}

def research_measurements(data: bytes) -> dict:
    bundle=MeasurementBundle.model_validate_json(data)
    start=bundle.as_of-timedelta(days=14)
    evidence=[];methods=[];profile=[];trace=[];investigations=[];quality_trend=[]
    for spec in CATALOG:
        source=spec["source"]
        rows=getattr(bundle,source)
        method=spec["id"]
        findings=[]
        for group in bundle.equipment:
            past=[r for r in rows if r.equipment==group and start<=r.day<bundle.as_of]
            current=[r for r in rows if r.equipment==group and r.day==bundle.as_of]
            finding=FUNCTIONS[source](group,past,current)
            findings.append(finding)
            # 過去期間の管理限界は当日の判定に用いる基準を遡及投影したもの。
            # 過去日にリアルタイムで検知したという意味ではない。
            if source=="quality" and finding["baseline_value"] is not None:
                valid=[p for p in past if p.inspected>0]
                center=sum(p.defective for p in valid)/sum(p.inspected for p in valid)
                for p in sorted([*past,*current],key=lambda p:p.day):
                    bound=min(1,center+3*sqrt(center*(1-center)/p.inspected)) if p.inspected>0 and min(p.inspected*center,p.inspected*(1-center))>=5 else None
                    quality_trend.append({"equipment":group,"day":p.day.isoformat(),"defect_pct":number(100*p.defective/p.inspected) if p.inspected else None,
                        "baseline_pct":number(100*center),"ucl_pct":number(100*bound) if bound is not None else None,
                        "period":"target" if p.day==bundle.as_of else "baseline"})
        evidence.extend(findings)
        evaluable=sum(f["status"]!="not_evaluable" for f in findings)
        hits=[f for f in findings if f["status"]=="candidate"]
        profile.append({"source":source,"records":len(rows),
            "baseline_days":len({r.day for r in rows if start<=r.day<bundle.as_of}),
            "current_records":sum(r.day==bundle.as_of for r in rows),
            "complete_sensor_records":len(complete(rows)) if source=="sensors" else None})
        methods.append({"method":method,"title":spec["title"],"status":"executed" if evaluable else "skipped",
            "eligible_groups":evaluable,"candidate_count":len(hits),"not_evaluable_count":len(findings)-evaluable,
            "rule":spec["rule"]})
        trace.append({"step":"select","method":method,
            "evidence":f"判定可能 {evaluable}/{len(findings)}設備、候補 {len(hits)}件" if evaluable else "適用条件を満たす設備なし"})
        for hit in hits:
            if source=="quality":
                finding=f"不良 {hit['current_defective']}/{hit['current_inspected']} 件。過去の加重不良率と比較。"
                action="品番・不良モード・材料ロット・検査条件を追加確認"
            elif source=="cycles":
                finding=f"過去P95超過 {hit['tail_pct']:.1f}%、当日中央値 {hit['current_value']:.3f}秒。"
                action="品番構成・段取り・設備停止・作業条件を追加確認"
            else:
                finding=f"SPE閾値超過 {hit['tail_pct']:.1f}%、最大残差寄与 {hit['residual_feature']}。"
                action="校正・負荷条件・センサー同期・設備状態を追加確認"
            investigations.append({"method":method,"equipment":hit["equipment"],"finding":finding,"next_action":action})
    return {"model":MODEL,"synthetic_only":True,"as_of":bundle.as_of.isoformat(),"baseline_start":start.isoformat(),
        "equipment_count":len(bundle.equipment),"method_count":sum(m["status"]=="executed" for m in methods),
        "candidate_count":len(investigations),"not_evaluable_count":sum(r["status"]=="not_evaluable" for r in evidence),
        "profile":profile,"methods":methods,"breakdown":evidence,"quality_trend":quality_trend,"investigations":investigations,"trace":trace,
        "decision":"investigate_candidates" if investigations else "no_candidates_or_insufficient",
        "limitation":"合成データの未校正ルール。候補は手法×設備の件数（同一設備は重複可）。検査の独立性・定常性、品番構成、センサー同期は要検証。PCA残差は相関構造からの逸脱であり、寄与は原因を証明しない。"}
