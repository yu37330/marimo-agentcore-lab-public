import React,{useState,useEffect} from "react";

export const iterationMethods={profile:"利用可能なデータの確認",production_summary:"対象日の生産予実集計",production_research:"生産未達 Auto Research",recovery:"未達回復の仮定計算",quality:"品質 p管理図",cycle:"サイクルタイム比較",sensor:"センサー PCA残差"};
const measurementMethods=["profile","quality","cycle","sensor"], productionMethods=["profile","production_summary","production_research","recovery"];
const short=x=>x?.slice(0,8)??"—";
export function iterationState(events){
  let state={status:"idle",proposal:null,review:null,previous:null};
  for(const event of events){
    const a=event.action;
    if(event.proposal)state={...state,status:"pending",proposal:event,review:null};
    else if(a.kind==="review_proposal")state={...state,status:a.decision==="approve"?"approved":"rejected",review:event};
    else if(a.kind==="iteration_start")state={...state,status:"running"};
    else if(a.kind==="iteration_finish")state={...state,status:a.status,previous:a.status==="succeeded"?event:state.previous};
  }
  return state;
}
function HypothesisSelect({hypotheses,value,onChange,disabled}){
  return <label className="inv-label">関連する仮説<select aria-label="計画の対象仮説" value={value??""} disabled={disabled} onChange={e=>onChange(e.target.value||null)}><option value="">探索・仮説なし</option>{hypotheses.map(h=><option key={h.event_id} value={h.event_id}>#{h.revision} {h.action.statement.slice(0,80)}</option>)}</select></label>
}
export function PlanSummary({proposal}){
  const a=proposal.analysis;
  const rationale=proposal.rationale.replace(/起点：自由探索証拠 ([0-9a-f-]{36})（SHA-256 ([a-f0-9]{64})）。/g,(_,id,digest)=>"起点：自由探索証拠 "+short(id)+"（SHA-256 "+short(digest)+"…）。");
  return <div className="iteration-plan">
    <b>{iterationMethods[a.method]}</b>
    <p>{a.question}</p>
    <small>{a.equipment?"設備 "+a.equipment:["quality","cycle","sensor"].includes(a.method)?"全設備":""}{a.dimension?"集計軸 "+({equipment:"設備",product:"品番",lane:"レーン"}[a.dimension]):""}{a.recovery_pct!==null?" · 仮定回復率 "+a.recovery_pct+"%":""}</small>
    <p className="muted">{rationale}</p>
    {rationale!==proposal.rationale&&<details><summary>証拠ID・ハッシュの全文</summary><p className="muted">{proposal.rationale}</p></details>}
    <small>計画版 {short(proposal.plan_sha256)} · 元データ {short(proposal.data_sha256)} · 前版 Notebook {short(proposal.parent_notebook_id)}</small>
  </div>
}
function ReviewPlan({event,state,methods,hypotheses,disabled,available,dispatch,run}){
  const p=event.proposal;
  const [draft,setDraft]=useState(p.analysis),[editing,setEditing]=useState(false),[reason,setReason]=useState("");
  const change=(k,v)=>setDraft(old=>({...old,[k]:v}));
  const review=decision=>dispatch({kind:"review_proposal",proposal_id:event.event_id,plan_sha256:p.plan_sha256,decision,reason});
  const revise=e=>{
    e.preventDefault();
    const a={...draft,equipment:null,dimension:null,recovery_pct:null};
    if(["quality","cycle","sensor"].includes(a.method))a.equipment=draft.equipment||null;
    if(["production_summary","production_research","recovery"].includes(a.method))a.dimension=draft.dimension||"equipment";
    if(a.method==="recovery")a.recovery_pct=Number(draft.recovery_pct??50);
    dispatch({kind:"revise_proposal",proposal_id:event.event_id,analysis:a,reason});
  }
  return <>
    <PlanSummary proposal={p}/>
    <p className="inv-meta">{state.status==="approved"?"承認済み・未実行":"承認待ち"} · 提案 #{event.revision}</p>
    {state.status==="approved"&&<p className="muted">承認 #{state.review.revision}：{state.review.action.reason}</p>}
    {editing?<form onSubmit={revise}>
      <label className="inv-label">分析したいこと<textarea aria-label="修正する分析内容" required maxLength={2000} value={draft.question} disabled={disabled} onChange={e=>change("question",e.target.value)}/></label>
      <HypothesisSelect hypotheses={hypotheses} value={draft.hypothesis_id} disabled={disabled} onChange={v=>change("hypothesis_id",v)}/>
      <label className="inv-label">手法<select aria-label="修正する分析手法" disabled={disabled} value={draft.method} onChange={e=>change("method",e.target.value)}>{methods.map(m=><option key={m} value={m}>{iterationMethods[m]}</option>)}</select></label>
      {["quality","cycle","sensor"].includes(draft.method)&&<label className="inv-label">設備<select aria-label="修正する対象設備" value={draft.equipment??""} disabled={disabled} onChange={e=>change("equipment",e.target.value||null)}><option value="">全設備</option>{["A","B","C","D"].map(g=><option key={g}>{g}</option>)}</select></label>}
      {["production_summary","production_research","recovery"].includes(draft.method)&&<label className="inv-label">集計軸<select aria-label="修正する集計軸" value={draft.dimension??"equipment"} disabled={disabled} onChange={e=>change("dimension",e.target.value)}>{Object.entries({equipment:"設備別",product:"品番別",lane:"レーン別"}).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>}
      {draft.method==="recovery"&&<label className="inv-label">仮定回復率（%）<input type="number" min="0" max="100" step="1" required value={draft.recovery_pct??50} disabled={disabled} onChange={e=>change("recovery_pct",e.target.value)}/></label>}
      <label className="inv-label">修正理由<textarea aria-label="計画の修正理由" required maxLength={2000} value={reason} disabled={disabled} onChange={e=>setReason(e.target.value)}/></label>
      <button disabled={disabled||!reason.trim()||!draft.question.trim()}>修正案を保存（再承認）</button>
      <button type="button" disabled={disabled} onClick={()=>{setEditing(false);setReason("")}}>修正を取り消す</button>
    </form>:<>
      <label className="inv-label">確認・却下の理由<textarea aria-label="分析計画の確認理由" maxLength={2000} value={reason} disabled={disabled} onChange={e=>setReason(e.target.value)}/></label>
      <div className="iteration-buttons">
        {state.status==="pending"&&<button disabled={disabled||!reason.trim()} onClick={()=>review("approve")}>この計画を承認</button>}
        <button disabled={disabled} onClick={()=>{setEditing(true);setReason("")}}>分析条件を修正</button>
        <button disabled={disabled||!reason.trim()} onClick={()=>review("reject")}>計画を却下</button>
      </div>
      {state.status==="approved"&&<><button className="iteration-primary" disabled={disabled||!available} onClick={()=>run(event.event_id,state.review.event_id)}>承認済みNotebookを実行</button>{!available&&<p className="muted">Notebook生成は有効化済みのLinux/WSL環境が必要です。</p>}</>}
    </>}
  </>
}
function ProposeForm({hypotheses,explorations,disabled,dispatch,previous,questionDraft}){
  const [question,setQuestion]=useState(questionDraft?.text??""),[hypothesis,setHypothesis]=useState(null);
  useEffect(()=>{if(questionDraft?.text)setQuestion(questionDraft.text)},[questionDraft?.id]);
  const [source,setSource]=useState("");
  function chooseSource(id){
    setSource(id);
    const event=explorations.find(e=>e.event_id===id);
    if(!event)return;
    const a=event.action,equipment=a.spec.filters?.equipment;
    const target=equipment?"設備"+equipment:"全設備";
    const dimension={product:"品番",lane:"レーン",equipment:"設備"}[a.spec.x]??"設備";
    setQuestion(a.table==="production"?dimension+"別に対象日の生産未達を深掘りして":target+"の"+({quality:"不良率",cycles:"サイクルタイム",sensors:"センサー"}[a.table])+"を過去基準と比較して");
    setHypothesis(a.hypothesis_id??null);
  }
  return <form onSubmit={e=>{e.preventDefault();dispatch(source?{kind:"propose_from_exploration",evidence_id:source,question,hypothesis_id:hypothesis}:{kind:"propose",question,hypothesis_id:hypothesis})}}>
    {explorations.length>0&&<label className="inv-label">起点となる探索証拠<select aria-label="追加検証の起点" value={source} disabled={disabled} onChange={e=>chooseSource(e.target.value)}><option value="">指定しない</option>{explorations.map(e=><option key={e.event_id} value={e.event_id}>#{e.revision} {e.evidence.summary}</option>)}</select></label>}
    {source&&<p className="muted">探索条件と数値は証拠に保存済み。追加検証は登録済み手法の比較期間・条件で行います。提案を確認・修正してから承認してください。</p>}
    {previous&&<p className="muted">前の検証結果 #{previous.revision} を起点に続けます。対象を変えたり、別の方法を提案できます。</p>}
    <label className="inv-label">次に分析したいこと<textarea required aria-label="共同分析の依頼" value={question} maxLength={2000} disabled={disabled} placeholder="例：設備Aの不良率を比較して" onChange={e=>setQuestion(e.target.value)}/></label>
    <HypothesisSelect hypotheses={hypotheses} value={hypothesis} onChange={setHypothesis} disabled={disabled}/>
    <button disabled={disabled||!question.trim()}>AIに分析計画を提案してもらう</button>
  </form>
}
export default function IterativeAnalysis({detail,disabled,dispatch,run,questionDraft}){
  const state=iterationState(detail.events);
  const hypotheses=detail.events.filter(e=>e.action.kind==="hypothesis");
  const methods=detail.investigation.dataset.kind==="measurements"?measurementMethods:productionMethods;
  return <div className="inv-block iteration-loop"><h3>HITL 反復分析</h3>
    <p className="muted">固定モックが計画を提案 → 利用者が修正・承認 → marimoで検証 → 記録を残して次の分析へ。承認前にNotebookは実行しません。</p>
    {state.status==="running"?<p role="status">Notebook実行の開始記録があります。履歴を再読込してください。処理が中断した場合も自動再実行しません。</p>:
      ["pending","approved"].includes(state.status)?<ReviewPlan key={state.proposal.event_id+state.status} event={state.proposal} state={state} methods={methods} hypotheses={hypotheses} disabled={disabled} available={detail.iteration_export_available} dispatch={dispatch} run={run}/>:
      <><p className="muted">{state.status==="rejected"?"前の計画は却下されました。":state.status==="failed"?"前の実行は失敗しました。新しい計画を作成してください。":state.status==="succeeded"?"前のNotebookは保存済みです。":""}</p><ProposeForm key={detail.revision} hypotheses={hypotheses} explorations={detail.events.filter(e=>e.action.kind==="attach_exploration"&&e.evidence)} disabled={disabled} dispatch={dispatch} previous={state.previous} questionDraft={questionDraft}/></>}
  </div>
}
export function NotebookPreview({notebook,artifactOrigin}){
  const [open,setOpen]=useState(false);
  const url=new URL(notebook.dashboard_path,artifactOrigin??location.origin);
  const separate=url.origin!==location.origin;
  return <div className="iteration-notebook"><b>検証済みNotebook版 {short(notebook.notebook_id)}</b>
    <small>前版 {short(notebook.parent_notebook_id)} · source {short(notebook.source_sha256)} · plan {short(notebook.plan_sha256)}</small>
    <button type="button" onClick={()=>setOpen(v=>!v)}>{open?"Notebook画面を閉じる":"Notebookのダッシュボードを表示"}</button>
    {open&&<iframe title={"検証Notebook "+short(notebook.notebook_id)} src={url.href} sandbox={separate?"allow-scripts allow-same-origin allow-downloads":"allow-scripts allow-downloads"} referrerPolicy="no-referrer"/>}
  </div>
}
