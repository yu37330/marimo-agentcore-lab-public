import React,{useEffect,useState} from "react";

const phases={draft:"計画未作成",planned:"計画の確認待ち",approved:"比較実行の承認済み",rejected:"計画を却下",compared:"比較結果の確認待ち",held:"保留",selected:"模擬試行の選択済み",trial_recorded:"模擬試行を記録済み",evaluated:"効果の確認待ち",reviewed:"振り返り済み"};
const actionLabels={design:"Plan：比較計画",review:"比較計画のレビュー",compare:"Do：仮定計算の比較",choose:"試行条件の選択",trial:"模擬試行の記録",evaluate:"Check：合成観測との比較",reflect:"Act：振り返り"};
const dims={equipment:"設備",product:"品番",lane:"レーン"};
const short=x=>x?.slice(0,8)??"—";
const pct=x=>Number(x).toFixed(2)+"%";
const signed=x=>x>0?"+"+x:String(x);
function stateFor(events){
  let s={};
  for(const e of events){
    const a=e.action;
    if(a.kind==="design")s={plan:e};
    if(a.kind==="review")s.approval=e;
    if(a.kind==="compare")s.comparison=e;
    if(a.kind==="choose")s.decision=e;
    if(a.kind==="trial")s.trial=e;
    if(a.kind==="evaluate")s.outcome=e;
    if(a.kind==="reflect")s.reflection=e;
  }
  return s;
}
function Field({label,value,onChange,disabled,area=false,maxLength=2000}){
  const props={required:true,"aria-label":label,value,disabled,maxLength,onChange:e=>onChange(e.target.value)};
  return <label className="inv-label">{label}{area?<textarea {...props}/>:<input {...props}/>}</label>
}
function PlanForm({previous,disabled,dispatch,onCancel}){
  const [equipment,setEquipment]=useState(previous?.equipment??"");
  const [dimension,setDimension]=useState(previous?.dimension??"equipment");
  const [levels,setLevels]=useState(previous?.recovery_pcts.join(", ")??"25, 50, 75");
  const [target,setTarget]=useState(String(previous?.target_attainment_pct??93));
  const [assumptions,setAssumptions]=useState(previous?.assumptions??"");
  const values=levels.split(/[,、]/).map(x=>x.trim());
  const numbers=values.map(Number);
  const valid=values.length>=2&&values.length<=5&&values.every(x=>/^\d+$/.test(x))&&numbers.every(x=>x>=1&&x<=100)&&new Set(numbers).size===numbers.length&&/^\d+$/.test(target)&&Number(target)>=1&&Number(target)<=100;
  return <form className="imp-card" onSubmit={e=>{e.preventDefault();if(valid&&assumptions.trim())dispatch({kind:"design",equipment:equipment||null,dimension,recovery_pcts:[...numbers].sort((a,b)=>a-b),target_attainment_pct:Number(target),assumptions})}}>
    <h3>Plan — 比較条件・目標を決める</h3>
    <p className="muted">既存の未達回復モデルのみ。実行可能な具体施策の予測ではありません。目標は比較前に固定します。</p>
    <div className="imp-grid">
      <label className="inv-label">対象設備<select aria-label="改善実験の対象設備" value={equipment} disabled={disabled} onChange={e=>setEquipment(e.target.value)}><option value="">全設備</option>{["A","B","C","D"].map(g=><option key={g}>{g}</option>)}</select></label>
      <label className="inv-label">比較の集計軸<select aria-label="改善実験の集計軸" value={dimension} disabled={disabled} onChange={e=>setDimension(e.target.value)}>{Object.entries(dims).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <Field label="仮定回復率（%・カンマ区切り）" value={levels} onChange={setLevels} disabled={disabled} maxLength={40}/>
      <label className="inv-label">目標達成率（%）<input aria-label="目標達成率" type="number" min="1" max="100" step="1" required value={target} disabled={disabled} onChange={e=>setTarget(e.target.value)}/></label>
    </div>
    <p className="muted">0%は自動で基準として含めます。1〜100の整数を2〜5個指定してください。</p>
    <Field label="施策の前提・評価条件" value={assumptions} onChange={setAssumptions} disabled={disabled} area/>
    <button disabled={disabled||!valid||!assumptions.trim()}>比較計画を保存</button>
    {onCancel&&<button type="button" disabled={disabled} onClick={onCancel}>計画の修正を取り消す</button>}
  </form>
}
function PlanSummary({plan}){
  const d=plan.design;
  return <div className="imp-plan"><b>対象：{d.equipment?"設備 "+d.equipment:"全設備"} / {dims[d.dimension]}別</b>
    <p>仮定回復率：0%, {d.recovery_pcts.map(x=>x+"%").join(", ")} ／ 目標達成率 {d.target_attainment_pct}%</p>
    <p>{d.assumptions}</p><small>計画版 {short(plan.plan_sha256)} · 元データ {short(plan.source_data_sha256)} · recipe {short(plan.recipe_sha256)}</small></div>
}
function ReviewForm({state,phase,disabled,dispatch}){
  const [reason,setReason]=useState("");
  const plan=state.plan;
  return <div className="imp-card"><h3>計画をレビューする</h3><PlanSummary plan={plan.plan}/>
    {phase==="approved"&&<p>承認理由：{state.approval.action.reason}</p>}
    <Field label="比較計画の確認理由" value={reason} onChange={setReason} disabled={disabled} area/>
    <div className="iteration-buttons">
      {phase==="planned"&&<button disabled={disabled||!reason.trim()} onClick={()=>dispatch({kind:"review",plan_id:plan.event_id,plan_sha256:plan.plan.plan_sha256,decision:"approve",reason})}>比較計画を承認</button>}
      <button disabled={disabled||!reason.trim()} onClick={()=>dispatch({kind:"review",plan_id:plan.event_id,plan_sha256:plan.plan.plan_sha256,decision:"reject",reason})}>比較計画を却下</button>
    </div>
    {phase==="approved"&&<button className="iteration-primary" disabled={disabled} onClick={()=>dispatch({kind:"compare",plan_id:plan.event_id,approval_id:state.approval.event_id})}>承認済み条件を比較</button>}
  </div>
}
function ScenarioTable({comparison}){
  const c=comparison;
  return <div className="imp-results"><p className="muted">基準日 {c.baseline_date} · 目標 {c.target_attainment_pct}% · {c.equipment?"設備 "+c.equipment:"全設備"} · 仮定計算</p>
    <div className="imp-bars">{c.scenarios.map(s=><div key={s.recovery_pct} className="imp-bar-row"><span>{s.recovery_pct===0?"基準 0%":s.recovery_pct+"% 回復"}</span><div className="imp-track"><div className={s.recovery_pct===0?"imp-fill base":"imp-fill"} style={{width:Math.min(100,Math.max(0,s.attainment_pct))+"%"}}/><i style={{left:c.target_attainment_pct+"%"}}/></div><b>{pct(s.attainment_pct)}</b></div>)}</div>
    <div className="inv-table"><table><thead><tr><th>仮定回復率</th><th>生産数</th><th>増分</th><th>残る正の未達</th><th>達成率</th><th>目標</th></tr></thead><tbody>{c.scenarios.map(s=><tr key={s.recovery_pct}><td>{s.recovery_pct===0?"基準":s.recovery_pct+"%"}</td><td>{s.projected}</td><td>{signed(s.recovered)}</td><td>{s.remaining_positive_gap}</td><td>{pct(s.attainment_pct)}</td><td>{s.target_met?"条件上達成":"条件上未達"}</td></tr>)}</tbody></table></div>
    <p className="inv-caveat">{c.limitation}</p>
    <details><summary>条件別のグループ内訳</summary>{c.scenarios.map(s=><div key={s.recovery_pct}><h4>{s.recovery_pct}%</h4><div className="inv-table"><table><thead><tr><th>{dims[c.dimension]}</th><th>計画</th><th>基準</th><th>仮定後</th><th>回復</th></tr></thead><tbody>{s.groups.map(g=><tr key={g.group}><td>{g.group}</td><td>{g.planned}</td><td>{g.baseline}</td><td>{g.projected}</td><td>{g.recovered}</td></tr>)}</tbody></table></div></div>)}</details>
  </div>
}
function ChooseForm({event,disabled,dispatch}){
  const [selected,setSelected]=useState(""),[reason,setReason]=useState("");
  return <div className="imp-card"><h3>試行候補を選択</h3><p className="muted">最大値を自動採用しません。制約・費用・実現性は別途確認してください。</p>
    <label className="inv-label">模擬試行の条件<select aria-label="模擬試行の条件" value={selected} disabled={disabled} onChange={e=>setSelected(e.target.value)}><option value="">比較結果から選択</option>{event.comparison.scenarios.filter(s=>s.recovery_pct>0).map(s=><option key={s.recovery_pct} value={s.recovery_pct}>{s.recovery_pct}%回復仮定 · {s.projected}個 · {pct(s.attainment_pct)}</option>)}</select></label>
    <Field label="施策選択・保留の理由" value={reason} onChange={setReason} disabled={disabled} area/>
    <div className="iteration-buttons"><button disabled={disabled||!selected||!reason.trim()} onClick={()=>dispatch({kind:"choose",comparison_id:event.event_id,decision:"trial",recovery_pct:Number(selected),reason})}>模擬試行候補に決定</button><button disabled={disabled||!reason.trim()} onClick={()=>dispatch({kind:"choose",comparison_id:event.event_id,decision:"hold",reason})}>施策選択を保留</button></div>
  </div>
}
function TrialForm({decision,disabled,dispatch}){
  const [owner,setOwner]=useState(""),[note,setNote]=useState(""),[confirmed,setConfirmed]=useState(false);
  return <form className="imp-card" onSubmit={e=>{e.preventDefault();if(confirmed)dispatch({kind:"trial",decision_id:decision.event_id,owner,note,synthetic_only:true})}}>
    <h3>模擬試行を記録</h3><p>選択条件：{decision.action.recovery_pct}%回復仮定</p><p>{decision.action.reason}</p>
    <Field label="模擬試行の担当" value={owner} onChange={setOwner} disabled={disabled} maxLength={120}/>
    <Field label="模擬試行の記録" value={note} onChange={setNote} disabled={disabled} area/>
    <label className="imp-check"><input type="checkbox" checked={confirmed} disabled={disabled} onChange={e=>setConfirmed(e.target.checked)}/>合成データ上の模擬記録であり、実際の設備・業務の変更ではないことを確認</label>
    <button disabled={disabled||!confirmed||!owner.trim()||!note.trim()}>模擬試行を保存</button>
  </form>
}
function EvaluateForm({trial,disabled,dispatch}){
  const [confirmed,setConfirmed]=useState(false);
  return <div className="imp-card"><h3>Check — 改善前後を確認</h3><p>選択した条件から生成していない、別の固定翌日合成データを使用します。実際に改善が発生したことを意味しません。</p>
    <label className="imp-check"><input type="checkbox" checked={confirmed} disabled={disabled} onChange={e=>setConfirmed(e.target.checked)}/>別の合成観測を使った記述比較であることを確認</label>
    <button className="iteration-primary" disabled={disabled||!confirmed} onClick={()=>dispatch({kind:"evaluate",trial_id:trial.event_id,synthetic_only:true})}>翌日合成データで効果確認</button>
  </div>
}
function OutcomeCard({outcome:o}){
  return <div className="imp-results"><div className="imp-kpis">
    {[["基準実績",o.baseline_actual,o.baseline_attainment_pct],["仮定上の到達値",o.projected_actual,o.projected_attainment_pct],["翌日合成観測",o.followup_actual,o.followup_attainment_pct]].map(([label,n,p])=><div key={label}><small>{label}</small><strong>{n}個</strong><span>{pct(p)}</span></div>)}</div>
    <p>計画 {o.planned}個 · 基準日 {o.baseline_date} → 合成観測日 {o.followup_date}</p>
    <div className="imp-outcome-status"><b>{o.target_met?"合成観測：目標達成":"合成観測：目標未達"}</b><p>目標 {o.target_attainment_pct}% ／ 基準から {signed(o.actual_difference)}個（{signed(o.change_pp)}pp）／ 仮定上の到達値との差 {signed(o.difference_from_projection)}個</p></div>
    <div className="inv-table"><table><thead><tr><th>{dims[o.dimension]}</th><th>計画</th><th>基準実績</th><th>合成観測</th><th>差分</th></tr></thead><tbody>{o.groups.map(g=><tr key={g.group}><td>{g.group}</td><td>{g.planned}</td><td>{g.baseline_actual}</td><td>{g.followup_actual}</td><td>{signed(g.difference)}</td></tr>)}</tbody></table></div>
    <p className="inv-caveat">{o.limitation}</p><small>基準 snapshot {short(o.source_data_sha256)} · 合成観測 {short(o.followup_sha256)} · {o.fixture_id}</small>
  </div>
}
function ReflectForm({event,disabled,dispatch}){
  const [decision,setDecision]=useState("revise"),[lesson,setLesson]=useState(""),[next,setNext]=useState("");
  return <form className="imp-card" onSubmit={e=>{e.preventDefault();dispatch({kind:"reflect",outcome_id:event.event_id,decision,lesson,next_check:next})}}>
    <h3>Act — 振り返り・次の改善</h3>
    <label className="inv-label">振り返りの判断<select aria-label="振り返りの判断" value={decision} disabled={disabled} onChange={e=>setDecision(e.target.value)}><option value="revise">改善条件を見直す</option><option value="collect_more_data">追加データを収集する</option>{event.outcome.target_met&&<option value="candidate">標準化の検討候補（合成例のみ）</option>}</select></label>
    <Field label="得られた知見" value={lesson} onChange={setLesson} disabled={disabled} area/>
    <Field label="次に確認すること" value={next} onChange={setNext} disabled={disabled} area/>
    <button disabled={disabled||!lesson.trim()||!next.trim()}>振り返りを保存</button>
  </form>
}
function Journal({events}){
  return <div className="imp-journal"><h3>改善プロセス履歴 <small>{events.length}件</small></h3>{events.map(e=>{
    const a=e.action;const summary=a.kind==="design"?e.plan.design.assumptions:a.kind==="review"?(a.decision==="approve"?"承認：":"却下：")+a.reason:a.kind==="compare"?e.comparison.scenarios.length+"条件を比較":a.kind==="choose"?(a.decision==="trial"?a.recovery_pct+"%回復仮定を選択：":"保留：")+a.reason:a.kind==="trial"?a.owner+" · "+a.note:a.kind==="evaluate"?(e.outcome.target_met?"目標達成":"目標未達")+"（別の合成観測） · "+pct(e.outcome.followup_attainment_pct):a.lesson+" ／ 次： "+a.next_check;
    return <div key={e.event_id} className="inv-event"><small>#{e.revision} · {actionLabels[a.kind]} · {new Date(e.created_at).toLocaleString()}</small><p>{summary}</p>{e.plan&&<details><summary>この計画版</summary><PlanSummary plan={e.plan}/></details>}{e.comparison&&<details><summary>保存済み比較</summary><ScenarioTable comparison={e.comparison}/></details>}{e.outcome&&<details><summary>保存済み効果確認</summary><OutcomeCard outcome={e.outcome}/></details>}{a.kind==="reflect"&&<small>判断：{({revise:"見直し",collect_more_data:"追加データ",candidate:"標準化の検討候補"})[a.decision]}。未承認の知見メモ。</small>}</div>
  })}</div>
}
function ImprovementCase({path,api,busy,disabled,loading}){
  const [detail,setDetail]=useState(null),[pending,setPending]=useState(null),[error,setError]=useState(""),[editing,setEditing]=useState(false);
  useEffect(()=>{let active=true;api(path).then(x=>{if(active)setDetail(x)}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[path]);
  async function send(req){
    setError("");
    try{setDetail(await api(path+"/events",req));setPending(null);setEditing(false)}
    catch(e){setError(e.message)}
  }
  function dispatch(action){
    if(!detail||disabled||pending)return;
    const req={command_id:crypto.randomUUID(),expected_revision:detail.revision,action};
    setPending(req);busy(()=>send(req))
  }
  function refresh(){busy(async()=>{try{const next=await api(path);setDetail(next);setError("");if(pending&&next.events.some(e=>e.command_id===pending.command_id))setPending(null)}catch(e){setError(e.message)}})}
  if(!detail)return <p role="status">{error||"改善記録を取得中…"}</p>;
  const state=stateFor(detail.events),phase=detail.phase,blocked=disabled||Boolean(pending);
  const canPlan=["draft","planned","approved","rejected","compared","held","reviewed"].includes(phase);
  return <div className="improvement-case">
    <div className="imp-card"><h3>改善テーマ</h3><b>{detail.proposal.proposal}</b><p>{detail.proposal.rationale}</p><p>元の対象KPI：{detail.proposal.target_kpi}</p><p>元の効果検証方法：{detail.proposal.evaluation_plan}</p><small>元の分析 {short(detail.source_analysis_id)} · snapshot {short(detail.source_data_sha256)} · {detail.source_date}</small><p className="muted">状態：{phases[phase]}（合成データ） · 改善版 {detail.revision}</p>
      <button disabled={loading} onClick={refresh}>改善履歴を再読込</button>
    </div>
    {!detail.available?<p className="inv-caveat">{detail.unavailable_reason}</p>:<>
      <div className="imp-cycle">{["Plan","Do","Check","Act"].map((x,i)=><div key={x} className={i===(["draft","planned","approved","rejected"].includes(phase)?0:["compared","held","selected","trial_recorded"].includes(phase)?1:phase==="evaluated"?2:3)?"current":""}>{x}</div>)}</div>
      <p className="muted">今回の数値評価KPIは計画達成率です。元の改善案の実際の効果とは区別します。</p>
      {canPlan&&phase!=="draft"&&!editing&&<button type="button" disabled={blocked} onClick={()=>setEditing(true)}>{["planned","approved","compared"].includes(phase)?"比較条件を修正（再承認）":"次の改善サイクルを開始"}</button>}
      {canPlan&&(phase==="draft"||editing)?<PlanForm key={detail.revision} previous={state.plan?.plan.design} disabled={blocked} dispatch={dispatch} onCancel={editing?()=>setEditing(false):null}/>:<>
        {["planned","approved"].includes(phase)&&<ReviewForm key={detail.revision} state={state} phase={phase} disabled={blocked} dispatch={dispatch}/>}
        {state.comparison&&<div className="imp-card"><h3>Do — 条件別の比較結果</h3><ScenarioTable comparison={state.comparison.comparison}/></div>}
        {phase==="compared"&&<ChooseForm event={state.comparison} disabled={blocked} dispatch={dispatch}/>}
        {phase==="selected"&&<TrialForm decision={state.decision} disabled={blocked} dispatch={dispatch}/>}
        {phase==="trial_recorded"&&<EvaluateForm trial={state.trial} disabled={blocked} dispatch={dispatch}/>}
        {state.outcome&&<div className="imp-card"><h3>Check — 改善前後の比較</h3><OutcomeCard outcome={state.outcome.outcome}/></div>}
        {phase==="evaluated"&&<ReflectForm event={state.outcome} disabled={blocked} dispatch={dispatch}/>}
        {phase==="reviewed"&&<div className="imp-card"><h3>Act — 改善の知見（ドラフト）</h3><p>{state.reflection.action.lesson}</p><p>次：{state.reflection.action.next_check}</p><small>本番の標準化・承認・知識ベースへの自動登録は行いません。</small></div>}
      </>}
      {error&&<p role="alert">{error}</p>}
      {pending&&<div className="imp-card"><p>送信結果を確認してください。自動再送はしません。</p><div className="iteration-buttons"><button disabled={loading} onClick={()=>busy(()=>send(pending))}>同じ改善依頼を再確認・送信</button><button disabled={loading} onClick={()=>{if(window.confirm("未確定入力を解除しますか？保存済みの履歴は残ります。"))setPending(null)}}>未確定入力を解除</button></div></div>}
      <Journal events={detail.events}/>
    </>}
  </div>
}
export default function ImprovementStudio({projectId,investigation,proposals,selectedId,onSelect,api,busy,disabled,loading}){
  return <div className="improvement-studio">
    <div className="inv-heading"><h2>Improvement Studio</h2><p className="muted">根拠のある改善案から、計画・比較・模擬試行・効果確認・振り返りを記録。合成データ専用です。</p></div>
    {!proposals.length?<p>共同分析で「改善案を登録」し、検証根拠を関連付けてください。</p>:<>
      <label className="inv-label">調査内の改善案<select aria-label="改善スタジオの改善案" disabled={loading} value={selectedId??""} onChange={e=>onSelect(e.target.value||null)}><option value="">改善案を選択</option>{proposals.map(e=><option key={e.event_id} value={e.event_id}>#{e.revision} {e.action.proposal.slice(0,100)}</option>)}</select></label>
      {selectedId&&<ImprovementCase key={selectedId} path={"/"+projectId+"/investigations/"+investigation.investigation_id+"/improvements/"+selectedId} api={api} busy={busy} disabled={disabled} loading={loading}/>}
    </>}
  </div>
}
