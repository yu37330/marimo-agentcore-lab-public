import React,{useState,useEffect} from "react";

export default function TemplatePanel({projectId,activeRun,api,busy,loading,onRun}){
  const [entries,setEntries]=useState([]),[title,setTitle]=useState(""),[prior,setPrior]=useState(""),[notice,setNotice]=useState("");
  const path="/"+projectId+"/templates";
  const focus=activeRun?.result?.plan?.quality_focus;
  useEffect(()=>{
    let alive=true;setEntries([]);setNotice("");setPrior("");setTitle("");
    api(path).then(x=>{if(alive)setEntries(x)}).catch(()=>{if(alive)setNotice("テンプレート管理はローカル検証環境のみ利用可能です。")});
    return ()=>{alive=false};
  },[projectId]);
  async function refresh(){setEntries(await api(path))}
  function register(e){
    e.preventDefault();
    busy(async()=>{await api(path,{title,source_analysis_id:activeRun.analysis_id,supersedes:prior||null});await refresh();setTitle("");setPrior("");});
  }
  function approve(entry){
    // この確認はローカルPoCのレビュー記録であり、ユーザー認証ではない。
    if(!window.confirm("この固定レシピを確認し、再利用を承認しますか？"))return;
    busy(async()=>{await api(path+"/"+entry.version.template_id+"/approve",{reviewed:true,note:"ローカルレビューで再利用を承認"});await refresh();});
  }
  return <div className="history template-panel"><h3>分析テンプレート <small>{entries.length}件</small></h3>
    <p className="muted">検証済みの品質推移レシピを版ごとに保存。承認済み・互換性のある版だけ再実行できます。</p>
    {notice&&<p className="muted">{notice}</p>}
    {focus&&activeRun.lineage&&<form onSubmit={register}>
      <input aria-label="テンプレート名" placeholder="テンプレート名" maxLength={120} value={title} onChange={e=>setTitle(e.target.value)}/>
      <label className="field-label" htmlFor="template-prior">置き換える版（任意）</label>
      <select id="template-prior" value={prior} disabled={loading} onChange={e=>{setPrior(e.target.value);const old=entries.find(x=>x.version.template_id===e.target.value);if(old)setTitle(old.version.title)}}>
        <option value="">新規テンプレート</option>{entries.map(e=><option key={e.version.template_id} value={e.version.template_id}>{e.version.title} · {e.version.template_id.slice(0,8)}</option>)}
      </select>
      <button disabled={loading||!title.trim()}>承認待ちで登録</button>
    </form>}
    {entries.map(e=><div key={e.version.template_id} className="template-entry">
      <b>{e.version.title} · 設備{e.version.focus}</b>
      <small>版 {e.version.template_id.slice(0,8)}{e.version.supersedes?" ← "+e.version.supersedes.slice(0,8):""} / {!e.compatible?"再レビュー必要":e.approval?"承認済み":"承認待ち"}</small>
      <div className="examples">{!e.approval&&e.compatible&&<button type="button" disabled={loading} onClick={()=>approve(e)}>承認</button>}
        <button type="button" disabled={loading||!e.approval||!e.compatible||!activeRun} onClick={()=>busy(async()=>{const run=await api(path+"/"+e.version.template_id+"/runs",{parent_analysis_id:activeRun.analysis_id});await onRun(run);})}>選択中データで再実行</button>
      </div>
    </div>)}
  </div>
}
