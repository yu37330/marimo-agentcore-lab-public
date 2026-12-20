"""合成データ用の決定論的な提案。自由文はコードではなく、承認前の分析条件候補。"""
import re
import unicodedata
from shared.investigation_contracts import Analyze,DatasetContext

def propose(ctx:DatasetContext,question:str,hypothesis_id=None,previous:Analyze|None=None):
    q=unicodedata.normalize("NFKC",question).casefold()
    base={"kind":"analyze","question":question,"hypothesis_id":hypothesis_id}
    # 未取得の事実を推測して分析したことにしない。
    unavailable=("手直し","復旧","材料ロット","納期","工程イベント","停止時間","投入遅れ","rework","downtime")
    if any(x in q for x in unavailable):
        return Analyze(**base,method="profile"),"必要データの不足を先に確認する提案。取得していない原因は推定しない。"
    if ctx.kind=="measurements":
        match=re.search(r"(?:設備|equipment)\s*([a-d])\b",q,re.ASCII)
        focus=match.group(1).upper() if match else None
        if any(x in q for x in ("全設備","すべての設備","all equipment")):focus=None
        elif focus is None and previous and previous.method in ("quality","cycle","sensor"):focus=previous.equipment
        if any(x in q for x in ("不良","品質","歩留まり","quality","defect")):method="quality"
        elif any(x in q for x in ("サイクル","cycle")):method="cycle"
        elif any(x in q for x in ("センサー","振動","電流","温度","pca","sensor")):method="sensor"
        elif match and previous and previous.method in ("quality","cycle","sensor"):method=previous.method
        else:return Analyze(**base,method="profile"),"対応手法を特定できないためデータ確認を提案。手法と対象設備を変更できる。"
        return Analyze(**base,method=method,equipment=focus),"測定データの登録済み手法から候補を選択。対象設備と比較基準を人が確認する。"
    dimension="product" if any(x in q for x in ("品番","product")) else "lane" if any(x in q for x in ("レーン","lane")) else "equipment" if any(x in q for x in ("設備","equipment")) else previous.dimension if previous and previous.dimension else "equipment"
    if any(x in q for x in ("回復","what-if","シミュレーション","recovery")):
        match=re.search(r"(?<![\d.+-])(\d{1,3})\s*%",q)
        if not match or int(match.group(1))>100:return Analyze(**base,method="profile"),"仮定回復率0〜100%を明示する必要がある。条件を修正してから承認する。"
        return Analyze(**base,method="recovery",dimension=dimension,recovery_pct=int(match.group(1))),"正の未達の仮定回復のみ。実工程の施策効果ではない。"
    if any(x in q for x in ("異常","深掘り","自動探索","research","anomaly")):
        return Analyze(**base,method="production_research",dimension=dimension),"既存の固定Auto Researchで候補を比較する提案。"
    if any(x in q for x in ("未達","予実","実績","集計","設備","品番","レーン","summary","product","lane")):
        return Analyze(**base,method="production_summary",dimension=dimension),"対象日の予実を指定軸で集計する提案。"
    return Analyze(**base,method="profile"),"対応する分析条件が未確定のため、利用可能データの確認を提案。"

def validate_method(ctx,analysis):
    if analysis.method=="profile":return
    if (ctx.kind=="measurements")!=(analysis.method in ("quality","cycle","sensor")):
        raise ValueError("Analysis method is not available for this dataset")
