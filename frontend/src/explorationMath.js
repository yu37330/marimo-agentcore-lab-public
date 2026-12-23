// Graphic Walkerの探索UXを参考にした独自の小さな集計エンジン。
// 検証済みの単一テーブルだけを扱う。外部接続・任意SQL・コード実行はない。
export const AGG_LABELS={sum:"合計",mean:"平均",min:"最小",max:"最大",p95:"95パーセンタイル",ratio:"加重比率",count:"有効件数"};
const finite=v=>typeof v==="number"&&Number.isFinite(v);
export const dimensionsOf=fields=>fields.filter(f=>f.analyticType==="dimension");
export const rawMeasures=fields=>fields.filter(f=>f.semanticType==="quantitative");
export function metricsOf(table,fields){
  const additive=table==="production"||table==="quality";
  const metrics=rawMeasures(fields).map(f=>({...f,aggregations:additive?["sum","mean","min","max","count"]:["mean","min","max","p95","count"]}));
  if(table==="production")metrics.push({fid:"attainment",name:"計画達成率（%）",aggregations:["ratio"],numerator:"actual",denominator:"plan"});
  if(table==="quality")metrics.push({fid:"defect_rate",name:"不良率（%）",aggregations:["ratio"],numerator:"defective",denominator:"inspected"});
  return metrics;
}
const compare=(a,b)=>String(a).localeCompare(String(b),"ja",{numeric:true});
export function filterOptions(rows,fid){
  return [...new Set(rows.map(row=>row[fid]).filter(v=>typeof v==="string"))].sort(compare);
}
export function filteredRows(rows,filters,fields){
  const allowed=new Set(dimensionsOf(fields).map(f=>f.fid));
  const conditions=Object.entries(filters).filter(([fid,v])=>allowed.has(fid)&&typeof v==="string"&&v!=="");
  return rows.filter(row=>conditions.every(([fid,value])=>row[fid]===value));
}
export function aggregate(rows,metric,agg){
  if(!metric||!metric.aggregations.includes(agg))throw Error("Unsupported aggregation");
  if(agg==="ratio"){
    // 行単位の比率の単純平均ではなく、分母・分子を同じ有効行で合計する。
    const valid=rows.filter(r=>finite(r[metric.numerator])&&finite(r[metric.denominator]));
    const numerator=valid.reduce((n,r)=>n+r[metric.numerator],0);
    const denominator=valid.reduce((n,r)=>n+r[metric.denominator],0);
    return {value:denominator>0?100*numerator/denominator:null,valid:valid.length,total:rows.length};
  }
  const values=rows.map(r=>r[metric.fid]).filter(finite);
  const total=rows.length, valid=values.length;
  if(agg==="count")return {value:valid,total,valid};
  if(!valid)return {value:null,total,valid};
  const sum=()=>values.reduce((a,b)=>a+b,0);
  let value;
  if(agg==="sum")value=sum();
  else if(agg==="mean")value=sum()/valid;
  else if(agg==="min")value=Math.min(...values);
  else if(agg==="max")value=Math.max(...values);
  else if(agg==="p95"){
    const sorted=[...values].sort((a,b)=>a-b);
    const rank=(valid-1)*.95, low=Math.floor(rank), high=Math.ceil(rank);
    value=sorted[low]+(sorted[high]-sorted[low])*(rank-low);
  }
  return {value,total,valid};
}
export function grouped(rows,fields,table,{x,y,agg,split="",filters={}}){
  const dims=dimensionsOf(fields);
  if(!dims.some(f=>f.fid===x)||split&&(split===x||!dims.some(f=>f.fid===split)))throw Error("Invalid grouping");
  const metric=metricsOf(table,fields).find(f=>f.fid===y);
  if(!metric||!metric.aggregations.includes(agg))throw Error("Invalid measure");
  const selected=filteredRows(rows,filters,fields);
  const groups=new Map();
  for(const row of selected){
    const label=String(row[x]??"未設定"),series=split?String(row[split]??"未設定"):"全体";
    const key=JSON.stringify([label,series]);
    if(!groups.has(key))groups.set(key,{label,series,rows:[]});
    groups.get(key).rows.push(row);
  }
  const values=[...groups.values()].map(g=>({label:g.label,series:g.series,...aggregate(g.rows,metric,agg)}));
  values.sort((a,b)=>compare(a.label,b.label)||compare(a.series,b.series));
  return {kind:"grouped",selected: selected.length,values,metric:metric.name,overall:aggregate(selected,metric,agg)};
}
export function scatter(rows,fields,{x,y,split="",filters={}}){
  const measures=rawMeasures(fields),dims=dimensionsOf(fields);
  if(!measures.some(f=>f.fid===x)||!measures.some(f=>f.fid===y)||x===y)throw Error("Invalid scatter measures");
  if(split&&!dims.some(f=>f.fid===split))throw Error("Invalid scatter color");
  const selected=filteredRows(rows,filters,fields);
  const values=selected.filter(r=>finite(r[x])&&finite(r[y])).map(r=>({x:r[x],y:r[y],series:split?String(r[split]??"未設定"):"全体"}));
  return {kind:"scatter",selected:selected.length,values,missing:selected.length-values.length};
}
export function defaultSpec(table,fields,kind="bar"){
  const measures=rawMeasures(fields),dims=dimensionsOf(fields);
  if(kind==="scatter")return {kind,x:measures[0]?.fid??"",y:measures[1]?.fid??"",split:"equipment",agg:"",filters:{}};
  const preferred={production:"actual",quality:"defect_rate",cycles:"duration_s",sensors:"temperature_c"}[table];
  const metric=metricsOf(table,fields).find(f=>f.fid===preferred)??metricsOf(table,fields)[0];
  return {kind,x:dims.find(f=>f.fid==="equipment")?.fid??dims[0]?.fid??"",y:metric?.fid??"",
    agg:metric?.aggregations[0]??"",split:"",filters:{}};
}
