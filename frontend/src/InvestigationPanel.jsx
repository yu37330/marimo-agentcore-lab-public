import React,{useEffect,useState} from "react";
import IterativeAnalysis,{iterationState,PlanSummary,NotebookPreview} from "./IterativeAnalysis.jsx";
import ImprovementStudio from "./ImprovementStudio.jsx";
import KnowledgeStudio,{KnowledgeReferences} from "./KnowledgeStudio.jsx";

const kinds={note:"現場メモ・質問",hypothesis:"仮説を登録",analyze:"データで検証",attach_run:"保存済み分析を参照",assessment:"仮説を評価",improvement:"改善案を登録",propose:"AIの計画提案",revise_proposal:"計画の修正",review_proposal:"計画の確認",iteration_start:"Notebook実行開始",iteration_finish:"Notebook実行結果",attach_exploration:"自由探索の証拠",propose_from_exploration:"探索から追加検証を提案"};
const methodLabels={profile:"利用可能なデータの確認",production_summary:"対象日の生産予実集計",production_research:"生産未達 Auto Research",recovery:"未達回復の仮定計算",quality:"品質 p管理図",cycle:"サイクルタイム比較",sensor:"センサー PCA残差"};
const verdictLabels={supports:"支持する証拠",refutes:"反証",inconclusive:"判定保留"};
const dimLabels={equipment:"設備別",product:"品番別",lane:"レーン別"};
const short=x=>x?.slice(0,8)??"—";
const emptyDraft=()=>({text:"",statement:"",test_plan:"",question:"",method:"profile",hypothesis_id:"",equipment:"",dimension:"equipment",recovery_pct:50,analysis_id:"",evidence_ids:[],verdict:"inconclusive",reason:"",proposal:"",target_kpi:"",evaluation_plan:"",rationale:""});

function EvidenceCard({event,onOpenRun,onOpenExploration}){
  const e=event.evidence;
  return <div className="inv-evidence">
    <div className="inv-meta">{e.kind==="calculated"?"元データから再計算":"保存済み分析への参照"} · {e.method_id}</div>
    <p>{e.summary}</p>
    {event.action.kind==="attach_exploration"&&<div className="inv-caveat">
      <b>探索条件（サーバー再計算済み）</b>
      <p>{event.action.table} · {event.action.spec.x} × {event.action.spec.y} · {event.action.spec.agg||event.action.spec.kind}</p>
      <small>フィルター：{Object.entries(event.action.spec.filters).filter(([,v])=>v).map(([k,v])=>k+"="+v).join(" / ")||"なし"} · 系列：{event.action.spec.split||"なし"}</small>
      {onOpenExploration&&<div className="examples"><button type="button" onClick={()=>onOpenExploration(event)}>保存した探索条件で開く</button></div>}
    </div>}
    {e.rows.length>0&&<div className="inv-table"><table><thead><tr>{e.columns.map((c,i)=><th key={i}>{c}</th>)}</tr></thead><tbody>{e.rows.map((r,i)=><tr key={i}>{r.map((v,j)=><td key={j}>{v===null?"—":String(v)}</td>)}</tr>)}</tbody></table></div>}
    <p className="inv-caveat">制約：{e.limitation}</p>
    <p className="muted">次の確認：{e.next_check}</p>
    <small>対象日 {e.as_of} · snapshot {short(e.data_sha256)}{e.recipe_sha256?" · recipe "+short(e.recipe_sha256):""}</small>
    <div className="examples"><button type="button" onClick={()=>onOpenRun(e.source_analysis_id)}>関連ダッシュボードを開く</button></div>
    <details><summary>計算根拠・保存値を表示</summary><pre>{JSON.stringify(e.facts,null,2)}</pre></details>
  </div>
}

export function Timeline({events,onOpenRun,onOpenExploration,artifactOrigin,onImprove,disabled}){
  return <div className="inv-timeline"><h3>調査タイムライン <small>{events.length}件</small></h3>
    {!events.length&&<p className="muted">まだ調査記録がありません。現場メモや仮説から始めてください。</p>}
    {events.map(e=>{
      const a=e.action, text=a.kind==="note"?a.text:a.kind==="hypothesis"?a.statement:a.kind==="analyze"||a.kind==="attach_run"||a.kind==="attach_exploration"||a.kind==="propose_from_exploration"?a.question:a.kind==="assessment"?a.reason:a.kind==="improvement"?a.proposal:a.kind==="propose"?a.question:a.kind==="iteration_start"?"承認された条件で実行開始":a.reason;
      const hypo=events.find(h=>h.event_id===a.hypothesis_id);
      return <div className="inv-event" key={e.event_id}>
        <div className="inv-meta">#{e.revision} · {kinds[a.kind]} · {new Date(e.created_at).toLocaleString()} · {e.actor==="system"?"実行システム":"利用者"}</div>
        <p className="inv-user">{text}</p>
        {a.kind==="hypothesis"&&<p className="muted">検証方法：{a.test_plan}</p>}
        {hypo&&<p className="muted">対象仮説：#{hypo.revision} {hypo.action.statement}</p>}
        {a.kind==="assessment"&&<p>利用者の判断：{verdictLabels[a.verdict]} · 根拠 {a.evidence_ids.map(id=>"#"+events.find(x=>x.event_id===id)?.revision).join(", ")}</p>}
        {a.kind==="improvement"&&<div><p>登録時点：提案段階（未実施・未評価）</p><p>対象KPI：{a.target_kpi}</p><p>採用検討の理由：{a.rationale}</p><p>評価方法：{a.evaluation_plan}</p><p className="muted">根拠 {a.evidence_ids.map(id=>"#"+events.find(x=>x.event_id===id)?.revision).join(", ")}</p><button disabled={disabled} onClick={()=>onImprove?.(e.event_id)}>改善スタジオで検討</button></div>}
        {e.proposal&&<details className="timeline-plan-details"><summary>保存済みの分析計画を表示</summary><PlanSummary proposal={e.proposal}/></details>}
        {a.kind==="review_proposal"&&<p>利用者の判断：{a.decision==="approve"?"承認":"却下"} · 計画版 {short(a.plan_sha256)}</p>}
        {e.notebook&&<NotebookPreview notebook={e.notebook} artifactOrigin={artifactOrigin}/>}
        {e.assistant&&<div className="inv-assistant"><small>分析アシスタント（固定モック）</small><p>{e.assistant}</p></div>}
        {e.evidence&&<EvidenceCard event={e} onOpenRun={onOpenRun} onOpenExploration={onOpenExploration}/>}
      </div>
    })}
  </div>
}

export default function InvestigationPanel({projectId,detail,activeRun,api,busy,loading,onOpenRun,handoff,onHandoffDone,onOpenExploration,initialCaseId,questionDraft,onCaseChange,requestedView,onQuestionUsed}){
  const path="/"+projectId+"/investigations";
  const [cases,setCases]=useState([]),[selected,setSelected]=useState(null),[available,setAvailable]=useState(true);
  const [title,setTitle]=useState(handoff?"自由探索からの調査":""),[objective,setObjective]=useState(handoff?"探索で見つけた気付きの追加検証":""),[kpi,setKpi]=useState(handoff?.metricLabel??"");
  useEffect(()=>{
    if(handoff&&!selected){setTitle(v=>v||"自由探索からの調査");setObjective(v=>v||"探索で見つけた気付きの追加検証");setKpi(v=>v||handoff.metricLabel||"対象KPI")}
  },[handoff]);
  const [handoffQuestion,setHandoffQuestion]=useState("自由探索で見つけた傾向を確認し、次の仮説検証につなげたい");
  const [handoffHypothesis,setHandoffHypothesis]=useState("");
  const [kind,setKind]=useState("hypothesis"),[draft,setDraft]=useState(emptyDraft),[pending,setPending]=useState(null);
  const [caseLoading,setCaseLoading]=useState(true);
  const [workspaceView,setWorkspaceView]=useState("investigation"),[improvementId,setImprovementId]=useState(null);
  useEffect(()=>{
    let alive=true;
    api(path).then(rows=>{if(alive){setCases(rows);setAvailable(true)}}).catch(()=>{if(alive)setAvailable(false)}).finally(()=>{if(alive)setCaseLoading(false)});
    return ()=>{alive=false};
  },[path]);
  useEffect(()=>{
    if(initialCaseId?.id)openCase(initialCaseId.id);
  },[initialCaseId]);
  useEffect(()=>{onCaseChange?.(selected)},[selected]);
  useEffect(()=>{if(requestedView){setWorkspaceView(requestedView.view);setImprovementId(null)}},[requestedView?.id]);
  const item=selected?.investigation;
  const events=selected?.events??[];
  const hypotheses=events.filter(e=>e.action.kind==="hypothesis");
  const evidence=events.filter(e=>e.evidence);
  const data=item?.dataset;
  const measurement=data?.kind==="measurements";
  const methods=measurement?["profile","quality","cycle","sensor"]:["profile","production_summary","production_research","recovery"];
  const related=(detail?.runs??[]).filter(r=>r.result?.data_sha256===data?.data_sha256&&r.result?.mode==="demo");
  const change=(key,value)=>setDraft(prev=>({...prev,[key]:value}));
  const running=iterationState(events).status==="running";
  const contextMismatch=Boolean(item&&activeRun&&data?.data_sha256!==activeRun.result?.data_sha256);
  const disabled=loading||Boolean(pending)||running;
  const actionDisabled=disabled||contextMismatch;
  const handoffMatches=Boolean(handoff&&item&&data?.data_sha256===handoff.data_sha256);
  useEffect(()=>setHandoffHypothesis(""),[item?.investigation_id]);
  const sourceArtifact=(detail?.runs??[]).find(r=>r.analysis_id===item?.source_analysis_id)?.result?.artifacts?.dashboard;
  const artifactOrigin=sourceArtifact?new URL(sourceArtifact,location.href).origin:location.origin;
  function newCase(e){
    e.preventDefault();
    const source=handoff?.analysis_id??activeRun?.analysis_id;
    if(!source)return;
    busy(async()=>{
      const created=await api(path,{title,objective,target_kpi:kpi,source_analysis_id:source});
      setCases(await api(path));setSelected(created);setWorkspaceView("investigation");setImprovementId(null);setTitle("");setObjective("");setKpi("");setPending(null);setDraft(emptyDraft());setKind("hypothesis");
    });
  }
  function openCase(id){
    if(pending)return;
    if(!id){setSelected(null);setWorkspaceView("investigation");setImprovementId(null);return}
    busy(async()=>{setSelected(await api(path+"/"+id));setWorkspaceView("investigation");setImprovementId(null);setDraft(emptyDraft());setKind("hypothesis")});
  }
  async function send(req){
    const result=await api(path+"/"+item.investigation_id+(req.action?"/events":"/iterations"),req);
    setSelected(result);setPending(null);setDraft(emptyDraft());
    if(req.action?.kind==="attach_exploration")onHandoffDone?.();
    if(["propose","propose_from_exploration"].includes(req.action?.kind))onQuestionUsed?.();
  }
  function refresh(){
    busy(async()=>{
      const latest=await api(path+"/"+item.investigation_id);
      setSelected(latest);
      if(pending&&latest.events.some(e=>e.command_id===pending.command_id)){if(pending.action?.kind==="attach_exploration")onHandoffDone?.();setPending(null);setDraft(emptyDraft())}
    })
  }
  function dispatch(action){
    if(actionDisabled||!item)return;
    const req={command_id:crypto.randomUUID(),expected_revision:selected.revision,action};
    setPending(req);busy(()=>send(req));
  }
  function runIteration(proposal_id,approval_id){
    if(actionDisabled||!item)return;
    const req={command_id:crypto.randomUUID(),expected_revision:selected.revision,proposal_id,approval_id};
    setPending(req);busy(()=>send(req));
  }
  function submit(e){
    e.preventDefault();
    if(disabled||!item)return;
    let action={kind};
    if(kind==="note")action.text=draft.text;
    if(kind==="hypothesis")Object.assign(action,{statement:draft.statement,test_plan:draft.test_plan});
    if(kind==="analyze"){
      Object.assign(action,{question:draft.question,method:draft.method,hypothesis_id:draft.hypothesis_id||null});
      if(["quality","cycle","sensor"].includes(draft.method))action.equipment=draft.equipment||null;
      if(["production_summary","production_research","recovery"].includes(draft.method))action.dimension=draft.dimension;
      if(draft.method==="recovery")action.recovery_pct=Number(draft.recovery_pct);
    }
    if(kind==="attach_run")Object.assign(action,{analysis_id:draft.analysis_id,question:draft.question,hypothesis_id:draft.hypothesis_id||null});
    if(kind==="assessment")Object.assign(action,{hypothesis_id:draft.hypothesis_id,evidence_ids:draft.evidence_ids,verdict:draft.verdict,reason:draft.reason});
    if(kind==="improvement")Object.assign(action,{proposal:draft.proposal,target_kpi:draft.target_kpi,evaluation_plan:draft.evaluation_plan,evidence_ids:draft.evidence_ids,rationale:draft.rationale});
    dispatch(action);
  }
  const text=(key,label,placeholder,area=true)=><label className="inv-label" key={key}>{label}{area?<textarea required disabled={disabled} aria-label={label} maxLength={2000} value={draft[key]} placeholder={placeholder} onChange={e=>change(key,e.target.value)}/>:<input required disabled={disabled} aria-label={label} maxLength={120} value={draft[key]} placeholder={placeholder} onChange={e=>change(key,e.target.value)}/>}</label>;
  const hypothesisField=required=><label className="inv-label">対象仮説<select aria-label="対象仮説" required={required} disabled={disabled} value={draft.hypothesis_id} onChange={e=>change("hypothesis_id",e.target.value)}><option value="">{required?"選択してください":"仮説なし・探索分析"}</option>{hypotheses.map(e=><option key={e.event_id} value={e.event_id}>#{e.revision} {e.action.statement.slice(0,80)}</option>)}</select></label>;
  const evidenceField=<div className="inv-checks"><b>検証根拠を選択</b>{evidence.length===0&&<p className="muted">先にデータ分析または保存済み分析の参照を登録してください。</p>}{evidence.map(e=><label key={e.event_id}><input type="checkbox" disabled={disabled} checked={draft.evidence_ids.includes(e.event_id)} onChange={x=>change("evidence_ids",x.target.checked?[...draft.evidence_ids,e.event_id]:draft.evidence_ids.filter(id=>id!==e.event_id))}/>#{e.revision} {e.evidence.summary}</label>)}</div>;
  const valid=kind==="assessment"?Boolean(draft.hypothesis_id&&draft.evidence_ids.length):kind==="improvement"?draft.evidence_ids.length>0:true;
  return <article className="investigation-content"><div className="inv-heading"><h2>共同分析・改善ワークスペース</h2><p className="muted">合成データ専用 · 固定分析メニューによるモック支援。入力・結果・人の判断を追記保存します。</p></div>
    {caseLoading?<p>読み込み中…</p>:!available?<p role="alert">ローカル共同分析機能を利用できません。</p>:<>
      <div className="inv-case-selector"><label className="inv-label">保存済みの調査<select aria-label="保存済みの調査" disabled={disabled} value={item?.investigation_id??""} onChange={e=>openCase(e.target.value)}><option value="">新規調査を作成</option>{cases.map(c=><option key={c.investigation_id} value={c.investigation_id}>{c.title}</option>)}</select></label>
        {item&&<button disabled={loading} onClick={refresh}>履歴を再読込</button>}
      </div>
      {handoff&&<div className="inv-block explore-handoff">
        <h3>自由探索から引継ぎ（未保存）</h3>
        <p>{handoff.table} · {handoff.spec.x} × {handoff.spec.y} · {handoff.metricLabel}</p>
        <small>分析 {short(handoff.analysis_id)} · snapshot {short(handoff.data_sha256)}</small>
        <p className="muted">同じスナップショットの調査を選択するか、新規調査を作成してから証拠を登録します。計算値はサーバー側で再計算されます。</p>
        {item&&!handoffMatches&&<p role="alert">この調査の元データとは異なります。別の調査を選択してください。</p>}
        {handoffMatches&&<><label className="inv-label">探索で気付いたこと・確認したいこと
          <textarea aria-label="探索の気付き" value={handoffQuestion} maxLength={2000} disabled={disabled} onChange={e=>setHandoffQuestion(e.target.value)}/></label>
          <label className="inv-label">関連仮説（任意）<select aria-label="探索の対象仮説" value={handoffHypothesis} disabled={disabled} onChange={e=>setHandoffHypothesis(e.target.value)}>
            <option value="">仮説なし</option>{hypotheses.map(h=><option key={h.event_id} value={h.event_id}>{h.action.statement}</option>)}</select></label>
          <button type="button" disabled={disabled||!handoffQuestion.trim()} onClick={()=>{setWorkspaceView("investigation");dispatch({kind:"attach_exploration",analysis_id:handoff.analysis_id,data_sha256:handoff.data_sha256,table:handoff.table,spec:handoff.spec,question:handoffQuestion,hypothesis_id:handoffHypothesis||null})}}>探索結果を証拠として登録</button></>}
        <button type="button" disabled={disabled} onClick={onHandoffDone}>引継ぎを取り消す</button>
      </div>}
      {!item?<form className="inv-create" onSubmit={newCase}>
        <h3>選択したダッシュボードから調査を開始</h3><p className="muted">元の分析：{activeRun?activeRun.prompt+" · "+short(activeRun.analysis_id):"左の分析履歴から選択してください"}</p>
        <label className="inv-label">調査名<input required maxLength={120} aria-label="調査名" value={title} onChange={e=>setTitle(e.target.value)}/></label>
        <label className="inv-label">調査目的<textarea required maxLength={2000} aria-label="調査目的" value={objective} onChange={e=>setObjective(e.target.value)}/></label>
        <label className="inv-label">対象KPI<input required maxLength={120} aria-label="対象KPI" value={kpi} onChange={e=>setKpi(e.target.value)}/></label>
        <button disabled={loading||!activeRun||!title.trim()||!objective.trim()||!kpi.trim()}>共同分析を開始</button>
      </form>:<>
        <div className="inv-source"><div><b>{item.title}</b><p>{item.objective}</p><small>KPI：{item.target_kpi} · 調査 {short(item.investigation_id)} · 版 {selected.revision}</small></div><button disabled={loading} onClick={()=>onOpenRun(item.source_analysis_id)}>元のダッシュボードを開く</button></div>
        {contextMismatch&&<p className="inv-caveat" role="alert">表示中のデータとこの調査の元データが異なります。元のダッシュボードを開くか別の調査を選択してください。調査の更新は停止しています。</p>}
        <div className="inv-subnav"><button disabled={disabled} className={workspaceView==="investigation"?"chosen":""} onClick={()=>setWorkspaceView("investigation")}>調査・反復分析</button><button disabled={disabled} className={workspaceView==="improvement"?"chosen":""} onClick={()=>{setWorkspaceView("improvement");if(!improvementId)setImprovementId(events.filter(e=>e.action.kind==="improvement").at(-1)?.event_id??null)}}>改善スタジオ</button><button disabled={disabled} className={workspaceView==="knowledge"?"chosen":""} onClick={()=>setWorkspaceView("knowledge")}>改善知識</button></div>
        {workspaceView==="knowledge"?<KnowledgeStudio key={item.investigation_id} projectId={projectId} investigation={item} proposals={events.filter(e=>e.action.kind==="improvement")} api={api} busy={busy} disabled={actionDisabled}/>:workspaceView==="improvement"?<ImprovementStudio key={item.investigation_id} projectId={projectId} investigation={item} proposals={events.filter(e=>e.action.kind==="improvement")} selectedId={improvementId} onSelect={setImprovementId} api={api} busy={busy} disabled={actionDisabled} loading={loading}/>:<div className="inv-layout">
          <div className="inv-left inv-next-actions">
            <h3 className="inv-action-heading">次の操作</h3>
            <p className="muted">計画を提案・確認してから検証するか、現場メモや仮説を登録できます。</p>
            <IterativeAnalysis detail={selected} disabled={actionDisabled} dispatch={dispatch} run={runIteration} questionDraft={questionDraft}/>
            <form className="inv-block inv-editor" onSubmit={submit}>
              <h3>仮説・証拠・判断の記録</h3>
              <label className="inv-label">操作<select aria-label="調査操作" disabled={disabled} value={kind} onChange={e=>{setKind(e.target.value);setDraft(emptyDraft())}}>{Object.entries(kinds).slice(0,6).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
              {kind==="note"&&text("text","現場メモ・質問","例：品番構成が変わった可能性")}
              {kind==="hypothesis"&&<>{text("statement","仮説","例：設備Aの品質悪化が未達に関係している")}{text("test_plan","検証方法","例：当日不良率と過去基準を比較")}</>}
              {kind==="analyze"&&<>{text("question","分析したいこと","例：設備Aの不良率を過去と比較して")}{hypothesisField(false)}
                <label className="inv-label">分析メニュー<select aria-label="分析メニュー" disabled={disabled} value={draft.method} onChange={e=>change("method",e.target.value)}>{methods.map(m=><option key={m} value={m}>{methodLabels[m]}</option>)}</select></label>
                {["quality","cycle","sensor"].includes(draft.method)&&<label className="inv-label">設備<select aria-label="対象設備" disabled={disabled} value={draft.equipment} onChange={e=>change("equipment",e.target.value)}><option value="">全設備</option>{["A","B","C","D"].map(g=><option key={g}>{g}</option>)}</select></label>}
                {["production_summary","production_research","recovery"].includes(draft.method)&&<label className="inv-label">集計軸<select aria-label="集計軸" disabled={disabled} value={draft.dimension} onChange={e=>change("dimension",e.target.value)}>{Object.entries(dimLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>}
                {draft.method==="recovery"&&<label className="inv-label">仮定回復率（%）<input type="number" min="0" max="100" step="1" required disabled={disabled} value={draft.recovery_pct} onChange={e=>change("recovery_pct",e.target.value)}/></label>}
                <small>自由文は調査記録として保存します。実行する計算は明示したメニューのみです。</small></>}
              {kind==="attach_run"&&<>{text("question","分析を参照する理由","例：別軸から確認した結果を根拠にする")}{hypothesisField(false)}<label className="inv-label">保存済み分析<select required disabled={disabled} aria-label="参照する分析" value={draft.analysis_id} onChange={e=>change("analysis_id",e.target.value)}><option value="">選択してください</option>{related.map(r=><option key={r.analysis_id} value={r.analysis_id}>{short(r.analysis_id)} · {r.prompt}</option>)}</select></label></>}
              {kind==="assessment"&&<>{hypothesisField(true)}{evidenceField}<label className="inv-label">利用者の判断<select aria-label="仮説評価" disabled={disabled} value={draft.verdict} onChange={e=>change("verdict",e.target.value)}>{Object.entries(verdictLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>{text("reason","判断理由","支持・反証・不足データを区別してください")}</>}
              {kind==="improvement"&&<>{text("proposal","改善案","例：材料ロット別の不良率を確認し検査条件を見直す")}{evidenceField}{text("target_kpi","評価対象KPI","例：不良率（%）",false)}{text("rationale","改善案の根拠","確認できた事実と仮説を区別")}{text("evaluation_plan","効果検証の計画","例：同一品番・条件で改善前後を比較")}</>}
              <button disabled={actionDisabled||!valid}>調査ステップを保存</button>
            </form>
            {pending&&<div className="inv-block"><p className="muted">送信結果が確定していない場合は履歴を再読込してください。自動再送はしません。</p><div className="examples"><button disabled={loading} onClick={()=>busy(()=>send(pending))}>同じ依頼を再確認・送信</button><button disabled={loading} onClick={()=>{if(window.confirm("未確定入力を取り消しますか？保存済みの記録は消えません。"))setPending(null)}}>未確定入力を解除</button></div></div>}
            <details className="inv-context workspace-disclosure">
              <summary>調査の詳細：元データ・仮説（{hypotheses.length}件）・過去事例</summary>
            <div className="inv-block"><h3>利用可能な元データ</h3><p>{data.kind==="measurements"?"品質・サイクル・センサー":"生産実績"} · {data.as_of}</p><small>元の分析 {short(data.source_analysis_id)} / snapshot {short(data.data_sha256)}</small><div className="inv-counts">{Object.entries(data.records).map(([k,v])=><div key={k}><small>{k}</small><b>{v}件</b></div>)}</div><details><summary>フィールド・不足データ</summary><p>{data.fields.join("、")}</p><p className="inv-caveat">未取得：{data.unavailable.join("、")}</p></details></div>
            <div className="inv-block"><h3>仮説の状態</h3>{hypotheses.length===0&&<p className="muted">まだ仮説がありません。</p>}{hypotheses.map(h=>{const last=events.filter(e=>e.action.kind==="assessment"&&e.action.hypothesis_id===h.event_id).at(-1);return <div className="inv-hypothesis" key={h.event_id}><b>#{h.revision} {h.action.statement}</b><small>{last?verdictLabels[last.action.verdict]+"（利用者の判断）":"未検証"}</small><p>{h.action.test_plan}</p></div>})}</div>
            <KnowledgeReferences key={item.investigation_id} projectId={projectId} investigationId={item.investigation_id} api={api}/>
            </details>
          </div>
          <Timeline events={events} onOpenRun={onOpenRun} onOpenExploration={onOpenExploration} artifactOrigin={artifactOrigin} disabled={disabled} onImprove={id=>{setImprovementId(id);setWorkspaceView("improvement")}}/>
        </div>}
      </>}
    </>}
  </article>
}
