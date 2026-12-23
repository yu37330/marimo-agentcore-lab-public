import React,{useEffect,useState} from "react";

const short=id=>id?.slice(0,8)??"—";
const number=v=>new Intl.NumberFormat("ja-JP",{maximumFractionDigits:2}).format(v);

export function ReplayCard({preview,onRun,loading,comparisonOnly=false}){
  if(!preview)return null;
  if(!preview.available)return <p role="status" className="muted">{preview.reason}</p>;
  return <div className="asset-replay">
    <b>{comparisonOnly?"保存済みの新旧データ比較":"同じ保存プランで新しい合成データを分析"}</b>
    <div className="asset-diff">
      <div><small>{preview.source_as_of}（元データ）</small><strong>{number(preview.before.attainment_pct)}%</strong></div>
      <div><small>{preview.target_as_of}（新データ）</small><strong>{number(preview.after.attainment_pct)}%</strong></div>
      <div><small>差分（再計算）</small><strong>{preview.change_pp>0?"+":""}{number(preview.change_pp)}pt</strong></div>
    </div>
    <small>{comparisonOnly?"保存した両スナップショットの記述比較。因果効果ではありません。":"実行前の入力比較。Notebookの生成結果や改善の因果効果ではありません。"}</small>
    <p className="muted">{preview.limitation}</p>
    <details><summary>設備・品番・レーン別の比較</summary>
      <table><thead><tr><th>集計グループ</th><th>元の実績</th><th>新データ実績</th></tr></thead>
      <tbody>{preview.after.breakdown.map(row=><tr key={row.group}><td>{row.group}</td><td>{preview.before.breakdown.find(r=>r.group===row.group)?.actual??"—"}</td><td>{row.actual}</td></tr>)}</tbody></table>
    </details>
    {!comparisonOnly&&<><button type="button" disabled={loading||!preview.render_available} onClick={onRun}>確認して再実行</button>
    {!preview.render_available&&<small>実Notebook生成はLinux/WSL環境で実行できます。</small>}</>}
  </div>;
}

export default function WorkspaceAssets({projectId,activeRun,detail,api,busy,loading,enabled,view,exploration,investigation,chooseRun,onRestore,onReplay,archived=false}){
  const [entries,setEntries]=useState([]),[query,setQuery]=useState(""),[title,setTitle]=useState(""),[preview,setPreview]=useState(null);
  const base="/"+projectId;
  useEffect(()=>{
    let alive=true;setEntries([]);setPreview(null);
    if(enabled&&projectId)api(base+"/workspace-saves").then(v=>{if(alive)setEntries(v)}).catch(()=>{});
    return ()=>{alive=false};
  },[projectId,enabled]);
  useEffect(()=>setPreview(null),[activeRun?.analysis_id]);
  const matching=Boolean(investigation&&activeRun&&investigation.investigation.dataset.data_sha256===activeRun.result.data_sha256);
  const validExploration=view!=="exploration"||exploration?.analysis_id===activeRun?.analysis_id;
  const matches=value=>String(value??"").toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());
  function save(){
    if(!activeRun||!title.trim()||!validExploration)return;
    const request={title:title.trim(),analysis_id:activeRun.analysis_id,view,
      investigation_id:matching?investigation.investigation.investigation_id:null,
      exploration:view==="exploration"?{table:exploration.table,spec:exploration.spec}:null};
    busy(async()=>{await api(base+"/workspace-saves",request);setEntries(await api(base+"/workspace-saves"));setTitle("")});
  }
  function open(entry){busy(async()=>onRestore(await api(base+"/workspace-saves/"+entry.workspace_id)))}
  function prepare(run){busy(async()=>setPreview(await api(base+"/runs/"+run.analysis_id+"/replay-preview")))}
  function repeat(){
    if(!preview?.available||!preview.render_available)return;
    busy(async()=>{
      const r=await api(base+"/runs/"+preview.source_analysis_id+"/replay",{
        target_data_sha256:preview.target_data_sha256,recipe_sha256:preview.recipe_sha256});
      await onReplay(r,preview);setPreview(null)
    })
  }
  return <section className="workspace-assets" aria-label="マイ分析ライブラリ">
    <h3>マイ分析ライブラリ</h3>
    <p className="muted">保存した分析を閲覧し、元の条件から追加分析できます。</p>
    <input aria-label="分析ライブラリを検索" placeholder="分析名・キーワード" value={query} onChange={e=>setQuery(e.target.value)}/>
    {enabled&&activeRun&&<div className="asset-save">
      <input aria-label="ワークスペース保存名" placeholder="ワークスペース保存名" maxLength={120} value={title} onChange={e=>setTitle(e.target.value)}/>
      <button type="button" disabled={loading||archived||!title.trim()||!validExploration} onClick={save}>現在の分析を保存</button>
      <small>選択中のRun・表示条件{matching?"・調査の現在版":""}を保存</small>
    </div>}
    {enabled&&entries.filter(e=>matches(e.title)).map(e=><div className="asset-entry" key={e.workspace_id}>
      <b>{e.title}</b><small>{e.created_at.slice(0,10)} · Run {short(e.analysis_id)}{e.investigation_id?" · 調査版 "+e.investigation_revision:""}</small>
      <button type="button" disabled={loading} onClick={()=>open(e)}>過去の分析を開く</button>
    </div>)}
    <details className="workspace-disclosure"><summary>保存済みRunから選ぶ（{detail?.runs?.length??0}件）</summary>
      {(detail?.runs??[]).filter(r=>matches(r.prompt)).map(r=><div key={r.analysis_id} className="asset-entry">
        <b>{r.prompt}</b><small>{r.created_at?.slice(0,10)} · {short(r.analysis_id)}{r.origin?.kind==="monitor"?" · 監視起点":r.origin?.kind==="replay"?" · 新データ再実行":""}</small>
        <div className="examples"><button type="button" disabled={loading} onClick={()=>chooseRun(r)}>結果を開く</button>
        {enabled&&<button type="button" disabled={loading} onClick={()=>prepare(r)}>最新合成データで再実行</button>}</div>
      </div>)}
    </details>
    {enabled&&activeRun&&<button type="button" disabled={loading} onClick={()=>prepare(activeRun)}>選択中の分析を最新データで再実行</button>}
    <ReplayCard preview={preview} onRun={repeat} loading={loading}/>
  </section>;
}
