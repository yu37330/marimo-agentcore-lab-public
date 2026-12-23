// 表示設定だけを変更する固定モック。自由なコード生成や統計的結論は行わない。
import {metricsOf} from "./explorationMath.js";

export function visualIntent(text, snapshot, current){
  const q=text.normalize("NFKC").trim();
  if(!q||!snapshot||!current)throw Error("探索データを選択してください");
  const supported=/^(?:(?:設備|品番|レーン|日|日付)別|(?:計画達成率|計画|実績|未達|不良率|サイクルタイム|温度|振動|電流)|(?:棒グラフ|折れ線|散布図)|(?:設備\s*[A-D](?:だけ|のみ))|(?:全設備|フィルター解除|フィルタ解除)|[\s、。・とをでにのへ表示変更比較集計して見たい]+)+$/i;
  if(!supported.test(q))throw Error("この固定モックでは軸・指標・グラフ種別・設備フィルターだけ変更できます。分析の質問は追加検証へ、その他の表示設定は手動で指定してください。");
  const next={...current,filters:{...current.filters}};
  const descriptors=snapshot.fields;
  const names=new Set(descriptors.map(f=>f.fid));
  let changed=false;
  const axes=[["設備別","equipment"],["品番別","product"],["レーン別","lane"],["日別",names.has("day")?"day":"date"],["日付別",names.has("day")?"day":"date"]];
  if(axes.filter(([label])=>q.includes(label)).length>1)throw Error("集計軸は一つずつ指定してください");
  for(const [label,id] of axes)if(q.includes(label)){
    if(!names.has(id))throw Error("選択中のデータに指定の集計軸がありません");
    next.x=id;changed=true;
  }
  if(q.includes("棒グラフ")){next.kind="bar";changed=true}
  if(q.includes("折れ線")){next.kind="line";changed=true}
  if(q.includes("散布図"))throw Error("散布図は2つの数値軸を手動で指定してください");
  if(q.includes("棒グラフ")&&q.includes("折れ線"))throw Error("グラフ種別は一つずつ指定してください");
  const metrics=[["計画達成率","attainment","ratio"],["不良率","defect_rate","ratio"],["サイクルタイム","duration_s","mean"],["温度","temperature_c","mean"],["振動","vibration_mm_s","mean"],["電流","current_a","mean"],["未達","positive_gap","sum"],["計画","plan","sum"],["実績","actual","sum"]];
  const metricText=q.replaceAll("計画達成率","達成率");
  if(metrics.filter(([label])=>label==="計画達成率"?q.includes(label):metricText.includes(label)).length>1)throw Error("指標は一つずつ指定してください");
  for(const [label,id,agg] of metrics)if(q.includes(label)){
    const available=names.has(id)||(id==="attainment"&&names.has("plan")&&names.has("actual"))||(id==="defect_rate"&&names.has("inspected")&&names.has("defective"));
    if(!available)throw Error("選択中のデータに指定の指標がありません");
    next.y=id;next.agg=agg;changed=true;break;
  }
  if(/全設備|フィルター解除|フィルタ解除/.test(q)){next.filters={};changed=true}
  const equip=q.match(/設備\s*([A-D])(?:だけ|のみ)/i);
  if(equip){
    if(!names.has("equipment"))throw Error("設備フィールドがありません");
    next.filters.equipment=equip[1].toUpperCase();changed=true;
  }
  if(!changed)throw Error("変更条件を特定できません。例：設備別の計画達成率を棒グラフで表示して");
  // 散布図から通常集計へ移る場合は必要条件を明示的に確認する。
  if(next.kind==="scatter"||!descriptors.some(f=>f.fid===next.x&&f.analyticType==="dimension"))throw Error("集計軸とグラフ種別を指定してください");
  if(!metricsOf(snapshot.table,descriptors).find(m=>m.fid===next.y)?.aggregations.includes(next.agg))throw Error("集計する指標を明示してください");
  if(next.split===next.x)next.split="";
  return next;
}
