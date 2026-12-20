import React,{useEffect,useState} from "react";

const labels={ready:"編集待ち",edited:"編集検証済み",saved:"保存済み",closed:"終了",expired:"期限切れ",failed:"要確認"};
export default function LiveWorkbench({projectId,activeRun,api,busy,loading,onRun}){
  const [live,setLive]=useState(null),[available,setAvailable]=useState(false),[note,setNote]=useState("設備Aの不良率推移を表示して");
  const path="/"+projectId+"/live";
  useEffect(()=>{
    let alive=true;
    setLive(null);setAvailable(false);
    api(path).then(x=>{if(alive){setAvailable(true);setLive(x)}}).catch(()=>{});
    return ()=>{alive=false};
  },[projectId]);
  if(!available)return null;
  const active=live&&["ready","edited"].includes(live.status);
  const related=live?.parent_analysis_id===activeRun?.analysis_id;
  function action(name,body={}){
    busy(async()=>{setLive(await api(path+"/"+live.session_id+"/"+name,body))});
  }
  return <div className="history live-panel">
    <h3>Live分析・編集</h3>
    <p className="muted">合成データの専用Notebook。10分上限・別タブで編集。現在は固定の品質推移指示のみ。</p>
    <button disabled={loading||!activeRun||active} onClick={()=>busy(async()=>{setLive(await api(path,{parent_analysis_id:activeRun.analysis_id}))})}>Live Notebookを準備</button>
    {live&&<div className="template-entry"><b>{labels[live.status]} · 親 {live.parent_analysis_id.slice(0,8)}</b>
      <small>期限 {new Date(live.expires_at).toLocaleTimeString()}</small>
      {!related&&active&&<p className="muted">現在選択中の履歴とは別の分析を編集中です。</p>}
      {live.editor_url&&active&&<a className="live-link" href={live.editor_url} target="_blank" rel="noopener noreferrer">Studioを別タブで開く</a>}
      {live.status==="ready"&&<><p className="muted">Studioで品質グラフをLens選択し、例「設備Aの不良率推移を表示して」と入力・Done。その後ここで適用。</p>
        <button disabled={loading} onClick={()=>action("apply")}>Lensの依頼を適用</button>
        <label className="field-label" htmlFor="live-note">または固定チャット指示</label>
        <select id="live-note" disabled={loading} value={note} onChange={e=>setNote(e.target.value)}>
          {["A","B","C","D"].map(g=><option key={g}>設備{g}の不良率推移を表示して</option>)}
        </select>
        <button disabled={loading} onClick={()=>action("apply",{chat_note:note})}>チャット指示を適用</button>
      </>}
      {live.status==="edited"&&<><p>設備{live.focus}の推移を検証済みです。</p>
        <button disabled={loading} onClick={()=>busy(async()=>{const run=await api(path+"/"+live.session_id+"/save",{});setLive(await api(path));await onRun(run)})}>修正版を履歴へ保存</button>
      </>}
      <div className="examples"><button type="button" disabled={loading} onClick={()=>busy(async()=>setLive(await api(path)))}>状態を更新</button>
        {active&&<button type="button" disabled={loading} onClick={()=>{if(live.status==="edited"&&!window.confirm("未保存の修正版を残さず終了しますか？"))return;action("close")}}>Liveを終了</button>}
      </div>
    </div>}
  </div>
}
