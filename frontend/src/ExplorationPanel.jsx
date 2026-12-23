import React,{useEffect,useMemo,useRef,useState} from "react";
import {visualIntent} from "./visualIntent.js";
import {AGG_LABELS,dimensionsOf,rawMeasures,metricsOf,filterOptions,grouped,scatter,defaultSpec} from "./explorationMath.js";
import ExploreChart from "./ExploreChart.jsx";

const TABLES={production:"生産実績",quality:"品質（設備・日別）",cycles:"サイクルタイム（サンプル別）",sensors:"センサー（同期サンプル別）"};
const NUMBER=new Intl.NumberFormat("ja-JP",{maximumFractionDigits:4});
const fmt=v=>v==null?"判定不能":NUMBER.format(v);
const PAGE=50;

function DropSelect({label,value,options,onChange,blank=false}){
  function drop(e){
    e.preventDefault();
    const id=e.dataTransfer.getData("text/plain");
    if(options.some(f=>f.fid===id))onChange(id);
  }
  return <label className="explore-drop" onDragOver={e=>e.preventDefault()} onDrop={drop}>
    <b>{label}</b>
    <select aria-label={label} value={value} onChange={e=>onChange(e.target.value)}>
      {blank&&<option value="">指定しない</option>}
      {options.map(f=><option key={f.fid} value={f.fid}>{f.name}</option>)}
    </select>
    <small>フィールドをドロップ、または選択</small>
  </label>;
}
function ValuesTable({result,spec,xLabel,yLabel}){
  const [page,setPage]=useState(0);
  const rows=result.values, pages=Math.max(1,Math.ceil(rows.length/PAGE));
  const current=Math.min(page,pages-1);
  return <div className="explore-values">
    <div className="explore-table-scroll"><table>
      <thead><tr>{result.kind==="scatter"?<><th>{xLabel}</th><th>{yLabel}</th><th>系列</th></>:
        <><th>{xLabel}</th><th>系列</th><th>{yLabel}</th><th>有効行 / 全行</th></>}</tr></thead>
      <tbody>{rows.slice(current*PAGE,(current+1)*PAGE).map((r,i)=><tr key={i}>
        {result.kind==="scatter"?<><td>{fmt(r.x)}</td><td>{fmt(r.y)}</td><td>{r.series}</td></>:
         <><td>{r.label}</td><td>{r.series}</td><td>{fmt(r.value)}</td><td>{r.valid} / {r.total}</td></>}
      </tr>)}</tbody>
    </table></div>
    <div className="explore-pagination"><button type="button" disabled={current===0} onClick={()=>setPage(current-1)}>前へ</button>
      <small>{rows.length}件 / {current+1} / {pages}ページ</small>
      <button type="button" disabled={current>=pages-1} onClick={()=>setPage(current+1)}>次へ</button></div>
  </div>;
}

function Explorer({snapshot,onHandoff,initialSpec,onState,visualCommand,onVisualDone}){
  const {data,fields,table}=snapshot;
  const [spec,setSpec]=useState(()=>initialSpec??defaultSpec(table,fields));
  const handled=useRef(null);
  useEffect(()=>{
    onState?.({analysis_id:snapshot.analysis_id,table,spec});
  },[spec,snapshot.analysis_id,table]);
  useEffect(()=>{
    if(!visualCommand||handled.current===visualCommand.id)return;
    handled.current=visualCommand.id;
    try{
      const next=visualIntent(visualCommand.text,snapshot,spec);
      setSpec(next);onVisualDone?.("探索画面の軸・指標・フィルターを変更しました。元のNotebookは変更していません。");
    }catch(e){onVisualDone?.(e.message)}
  },[visualCommand?.id]);
  const dims=dimensionsOf(fields),raw=rawMeasures(fields),metrics=metricsOf(table,fields);
  const isScatter=spec.kind==="scatter", xOptions=isScatter?raw.filter(f=>f.fid!==spec.y):dims;
  const yOptions=isScatter?raw.filter(f=>f.fid!==spec.x):metrics;
  const metric=metrics.find(f=>f.fid===spec.y);
  const result=useMemo(()=>isScatter?scatter(data,fields,spec):grouped(data,fields,table,spec),[data,fields,table,spec,isScatter]);
  const xLabel=fields.find(f=>f.fid===spec.x)?.name??spec.x;
  const yLabel=(isScatter?"":AGG_LABELS[spec.agg]+"：")+(metric?.name??spec.y);
  function changeKind(kind){
    if(kind===spec.kind)return;
    if(kind==="scatter"||isScatter)setSpec({...defaultSpec(table,fields,kind),filters:spec.filters});
    else setSpec(s=>({...s,kind}));
  }
  function changeX(x){setSpec(s=>({...s,x,split:!isScatter&&s.split===x?"":s.split}));}
  function changeY(y){
    setSpec(s=>({...s,y,agg:isScatter?"":metrics.find(f=>f.fid===y)?.aggregations[0]??""}));
  }
  function download(){
    // 既存のRunやデータを変更しない。利用者の明示操作で条件・表示結果だけ保存する。
    const receipt={schema:"factory-visual-exploration-v1",synthetic_only:true,
      project_id:snapshot.project_id,analysis_id:snapshot.analysis_id,data_sha256:snapshot.data_sha256,
      table,scope:snapshot.scope,spec,result};
    const blob=new Blob([JSON.stringify(receipt,null,2)],{type:"application/json"});
    const url=URL.createObjectURL(blob);
    const a=document.createElement("a");
    a.href=url;a.download="exploration-"+snapshot.analysis_id.slice(0,8)+"-"+table+".json";
    document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const chips=[...dims,...(isScatter?raw:metrics)];
  return <>
    <div className="explore-summary">
      <span>対象行 <strong>{result.selected}</strong> / {snapshot.row_count}</span>
      {isScatter?<span>有効点 <strong>{result.values.length}</strong> · 欠測除外 {result.missing}</span>:
       <span>{yLabel}（全対象行） <strong data-testid="explore-overall">{fmt(result.overall.value)}</strong>
       <small> 有効 {result.overall.valid}/{result.overall.total}行</small></span>}
    </div>
    {spec.agg==="ratio"&&<p className="muted">比率は分子合計 ÷ 分母合計 × 100。行単位の比率の平均ではありません。分母ゼロは判定不能です。</p>}
    <ExploreChart result={result} spec={spec} xLabel={xLabel} yLabel={yLabel}/>
    <div className="explore-config">
    <div className="explore-chartswitch" aria-label="グラフの種類">
      {Object.entries({bar:"棒グラフ",line:"折れ線",scatter:"散布図"}).map(([kind,label])=>
       <button type="button" key={kind} className={spec.kind===kind?"active":""} disabled={kind==="scatter"&&raw.length<2}
         aria-pressed={spec.kind===kind} onClick={()=>changeKind(kind)}>{label}</button>)}
      <button type="button" onClick={()=>setSpec(defaultSpec(table,fields))}>探索条件をリセット</button>
    </div>
    <div className="explore-fields">
      <b>フィールド（ドラッグして軸に配置）</b>
      <div className="explore-chips">{chips.map(f=>
        <span className={"explore-chip "+(dims.some(d=>d.fid===f.fid)?"dimension":"measure")} key={f.fid} draggable
          onDragStart={e=>{e.dataTransfer.setData("text/plain",f.fid);e.dataTransfer.effectAllowed="copy"}}>{f.name}</span>)}</div>
    </div>
    <div className="explore-controls">
      <DropSelect label="横軸" value={spec.x} options={xOptions} onChange={changeX}/>
      <DropSelect label="縦軸" value={spec.y} options={yOptions} onChange={changeY}/>
      {!isScatter&&<label className="explore-drop"><b>集計方法</b><select aria-label="集計方法" value={spec.agg}
        onChange={e=>setSpec(s=>({...s,agg:e.target.value}))}>{metric?.aggregations.map(a=><option key={a} value={a}>{AGG_LABELS[a]}</option>)}</select></label>}
      <DropSelect label="系列（色分け）" value={spec.split} options={dims.filter(f=>isScatter||f.fid!==spec.x)}
        blank onChange={split=>setSpec(s=>({...s,split}))}/>
    </div>
    <div className="explore-filters"><b>フィルター</b>
      <div className="explore-controls">{dims.filter(f=>f.fid!=="sample_id").map(f=>
        <label key={f.fid}><small>{f.name}</small><select aria-label={f.name+"フィルター"} value={spec.filters[f.fid]??""}
          onChange={e=>setSpec(s=>({...s,filters:{...s.filters,[f.fid]:e.target.value}}))}>
          <option value="">すべて</option>{filterOptions(data,f.fid).map(v=><option key={v}>{v}</option>)}</select></label>)}</div>
    </div>
    </div>
    <ValuesTable key={JSON.stringify(spec)} result={result} spec={spec} xLabel={xLabel} yLabel={yLabel}/>
    <div className="explore-footer"><button type="button" onClick={download}>探索条件・結果をJSONで保存</button>
      <button type="button" disabled={!result.selected||!result.values.length} onClick={()=>onHandoff?.({
          projectId:snapshot.project_id,analysis_id:snapshot.analysis_id,data_sha256:snapshot.data_sha256,
          table,spec,metricLabel:metric?.name??spec.y
        })}>共同分析に引き継ぐ</button>
      <small>JSONはローカル保存。共同分析への引継ぎは別の明示操作で、サーバーが再計算します。</small></div>
  </>;
}
export default function ExplorationPanel({projectId,run,onHandoff,restore,onState,visualCommand,onVisualDone}){
  const measurement=run.result.plan?.kind==="measurement_research";
  const tables=measurement?["quality","cycles","sensors"]:["production"];
  const [table,setTable]=useState(()=>restore&&tables.includes(restore.table)&&restore.data_sha256===run.result.data_sha256?restore.table:tables[0]);
  const [payload,setPayload]=useState(null);
  const [error,setError]=useState("");
  const [attempt,setAttempt]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    setPayload(null);setError("");onState?.(null);
    const url="/api/projects/"+projectId+"/runs/"+run.analysis_id+"/exploration/"+table;
    fetch(url,{signal:controller.signal,cache:"no-store"}).then(async response=>{
      if(!response.ok){
        const body=await response.json().catch(()=>null);
        throw Error(body?.detail??("データ取得失敗 ("+response.status+")"));
      }
      const value=await response.json();
      if(value.project_id!==projectId||value.analysis_id!==run.analysis_id||value.data_sha256!==run.result.data_sha256||
         value.table!==table||value.synthetic_only!==true||!Array.isArray(value.data)||!Array.isArray(value.fields)||
         value.row_count!==value.data.length||value.data.length>2000)throw Error("保存済みスナップショットとの照合に失敗しました");
      if(!controller.signal.aborted)setPayload(value);
    }).catch(e=>{if(!controller.signal.aborted)setError(e.message)});
    return ()=>controller.abort();
  },[projectId,run.analysis_id,run.result.data_sha256,table,attempt]);
  return <div className="explore-panel" aria-label="自由探索ワークスペース">
    <div className="explore-heading"><h2>自由探索</h2><span>合成データ・読み取り専用</span></div>
    <p className="muted">保存済みの同一スナップショットをブラウザ内で集計します。AIやRuntimeを呼び出さず、元の分析は変更しません。</p>
    <label className="explore-table-select">データの種類 <select aria-label="探索データの種類" value={table}
      onChange={e=>setTable(e.target.value)}>{tables.map(k=><option key={k} value={k}>{TABLES[k]}</option>)}</select></label>
    {measurement&&<p className="muted">品質・サイクル・センサーは粒度が違うため、結合せず個別に分析します。</p>}
    <p className="muted">分析ID {run.analysis_id.slice(0,8)} · データSHA-256 {run.result.data_sha256?.slice(0,12)??"未確認"}</p>
    {error?<><p role="alert">探索を開始できません：{error}</p><button type="button" onClick={()=>setAttempt(x=>x+1)}>再読込</button></>:
     payload?.table===table?<><p className="explore-scope">{payload.scope} · {payload.row_count}行</p>
       <Explorer key={table+payload.data_sha256} snapshot={payload} onHandoff={onHandoff} onState={onState} visualCommand={visualCommand} onVisualDone={onVisualDone}
         initialSpec={restore?.table===table&&restore?.data_sha256===payload.data_sha256?restore.spec:undefined}/></>:<p role="status">保存済みデータを照合しています…</p>}
  </div>;
}
