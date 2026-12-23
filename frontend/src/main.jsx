import React, {lazy, Suspense, useEffect, useRef, useState} from "react";
import {createRoot} from "react-dom/client";
import "./style.css";
import MonitoringPanel from "./MonitoringPanel.jsx";
import TemplatePanel from "./TemplatePanel.jsx";
import LiveWorkbench from "./LiveWorkbench.jsx";
import InvestigationPanel from "./InvestigationPanel.jsx";
import AnalysisThreads from "./AnalysisThreads.jsx";
import AnalysisProgress, {useAnalysisProgress} from "./AnalysisProgress.jsx";

const ExplorationPanel=lazy(()=>import("./ExplorationPanel.jsx"));
const tabs = {dashboard:"分析画面",report:"レポート",slides:"スライド"};
const dimensions = {equipment:"設備別",product:"品番別",lane:"レーン別"};
const labelPlan = plan => plan?.quality_focus ? "品質推移 設備"+plan.quality_focus : plan?.kind==="measurement_research" ? "測定データ Auto Research" : plan?.kind==="research" ? "Auto Research" : plan?.kind==="anomaly" ? "日次異常検知" : plan?.kind==="exploration" ? "自動探索（モック）" : plan?.kind==="simulation" ? "モック実験 "+plan.mock_recovery_pct+"%" : dimensions[plan?.dimension]??"分析";
async function api(path, body) {
  const response = await fetch("/api/projects"+path, body === undefined ? {} : {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
  });
  if (!response.ok) {
    if(path.includes("/live")||path.includes("/investigations")||path.includes("/knowledge")){
      const detail=await response.json().catch(()=>null);
      if(typeof detail?.detail==="string")throw Error(detail.detail+" ("+response.status+")");
    }
    throw Error("処理に失敗しました ("+response.status+")");
  }
  return response.json();
}
function App() {
  const [screen,setScreen]=useState("analysis");
  const [analysisToolsOpen,setAnalysisToolsOpen]=useState(true);
  const [investigationToolsOpen,setInvestigationToolsOpen]=useState(false);
  const [explorationEnabled,setExplorationEnabled]=useState(false);
  const [handoff,setHandoff]=useState(null);
  const [exploreRestore,setExploreRestore]=useState(null);
  const [projects,setProjects] = useState([]);
  const [detail,setDetail] = useState(null);
  const [activeRun,setActiveRun] = useState(null);
  const [title,setTitle] = useState("");
  const [prompt,setPrompt] = useState("設備別に生産未達を分析して");
  const [bookmarkTitle,setBookmarkTitle] = useState("");
  const [view,setView] = useState("dashboard");
  const [syncLoading,setLoading] = useState(false);
  const progress=useAnalysisProgress();
  const loading=syncLoading||progress.locked;
  // 実行中・完了通知・通信状態不明のジョブを折り畳みで見失わないようにする。
  const progressVisible=Boolean(progress.job)||progress.starting;
  const toolsVisible=progressVisible||(screen==="analysis"?analysisToolsOpen:investigationToolsOpen);
  function toggleTools(){
    if(screen==="analysis")setAnalysisToolsOpen(v=>!v);
    else setInvestigationToolsOpen(v=>!v);
  }
  const restoredJob=useRef(null);
  const [error,setError] = useState("");

  useEffect(()=>{ api("").then(setProjects).catch(e=>setError(e.message)); },[]);
  useEffect(()=>{
    let alive=true;
    fetch("/api/visual-exploration",{cache:"no-store"}).then(r=>r.ok?r.json():null)
      .then(v=>{if(alive)setExplorationEnabled(v?.enabled===true)}).catch(()=>{});
    return ()=>{alive=false};
  },[]);
  const projectId=detail?.project.project_id;
  const result=activeRun?.result;
  const canExplore=explorationEnabled&&result?.mode==="demo"&&Boolean(result?.data_sha256);
  const exploring=view==="exploration"&&canExplore;
  const measurement=result?.plan?.kind==="measurement_research";
  const url=result?.artifacts[view];
  const separate=url && new URL(url,location.href).origin!==location.origin;

  async function busy(action) {
    setLoading(true);setError("");
    try {await action();} catch(e){setError(e.message);} finally {setLoading(false);}
  }
  async function load(id, selectedId) {
    const next=await api("/"+id);
    applyDetail(next,selectedId);
  }
  function applyDetail(next,selectedId) {
    setHandoff(old=>old?.projectId===next.project.project_id?old:null);
    setExploreRestore(null);
    setDetail(next);
    setActiveRun(next.runs.find(r=>r.analysis_id===selectedId)??next.runs[0]??null);
    setView("dashboard");
    setBookmarkTitle("");
  }
  useEffect(()=>{
    const job=progress.job;
    if(!job){restoredJob.current=null;return}
    const completed=progress.snapshot?.job_id===job.jobId&&progress.snapshot?.status==="completed";
    const key=job.jobId+(completed?":completed":":open");
    if(restoredJob.current===key)return;
    if(!completed&&projectId===job.projectId){restoredJob.current=key;return}
    let alive=true;
    setLoading(true);
    api("/"+job.projectId).then(next=>{
      if(alive){
        applyDetail(next,completed?job.jobId:undefined);
        restoredJob.current=key;
      }
    }).catch(e=>{if(alive)setError(e.message)}).finally(()=>{if(alive)setLoading(false)});
    return ()=>{alive=false;setLoading(false)};
  },[progress.job?.jobId,progress.snapshot?.status]);

  async function executeProject(body) {
    if(progress.enabled){
      // 新しい非同期経路。失敗・切断時も同期APIへ自動フォールバックしない。
      await progress.start(projectId,body);
    }else{
      const run=await api("/"+projectId+"/runs",body);
      await load(projectId,run.analysis_id);
    }
  }
  function create(e) {
    e.preventDefault();
    busy(async()=>{const project=await api("",{title});setProjects(await api(""));await load(project.project_id);setTitle("");});
  }
  function submit(e) {
    e.preventDefault();
    if(!projectId)return;
    busy(async()=>{
      await executeProject({prompt,parent_analysis_id:activeRun?.analysis_id??null});
      setPrompt("");
    });
  }
  function startDataset(dataset) {
    if(!projectId)return;
    busy(async()=>{
      const body=dataset==="measurements"?{prompt:"測定データのAuto Research",dataset:"measurements"}:{prompt:"設備別にAuto Researchで分析手法を比較して"};
      await executeProject(body);
      setPrompt("");
    });
  }
  function rerunMeasurements() {
    if(!projectId||!measurement)return;
    busy(async()=>{
      await executeProject({prompt:"測定データを再分析",parent_analysis_id:activeRun.analysis_id});
    });
  }
  function save(e) {
    e.preventDefault();
    if(!projectId||!activeRun||view==="exploration")return;
    busy(async()=>{
      await api("/"+projectId+"/bookmarks",{title:bookmarkTitle,analysis_id:activeRun.analysis_id,view});
      const updated=await api("/"+projectId);setDetail(updated);setBookmarkTitle("");
    });
  }
  function chooseRun(run, nextView="dashboard") {
    setExploreRestore(null);
    setActiveRun(run);setView(nextView);setBookmarkTitle("");
  }
  function handoffExploration(next){
    if(next.projectId!==projectId||next.analysis_id!==activeRun?.analysis_id)return;
    if(handoff&&!window.confirm("未保存の探索引継ぎを置き換えますか？"))return;
    setHandoff(next);setScreen("investigation");
  }
  function openExploration(event){
    const a=event.action;
    const run=detail?.runs.find(r=>r.analysis_id===a.analysis_id&&r.result?.data_sha256===a.data_sha256);
    if(!explorationEnabled||!run){setError("保存済み探索の元データを確認できません");return;}
    chooseRun(run,"exploration");
    setExploreRestore({table:a.table,spec:a.spec,data_sha256:a.data_sha256});
    setScreen("analysis");
  }
  const parentLabel=activeRun ? labelPlan(activeRun.result.plan) : "";
  return <><header><b>FACTORY AI STUDIO</b><span>合成データ PoC</span><div className="screen-switch" aria-label="ワークスペース"><button className={screen==="analysis"?"active":""} disabled={loading} onClick={()=>setScreen("analysis")}>分析</button><button className={screen==="investigation"?"active":""} disabled={loading||!projectId} onClick={()=>setScreen("investigation")}>共同分析</button><button className={screen==="monitor"?"active":""} disabled={loading} onClick={()=>setScreen("monitor")}>異常監視</button>{screen!=="monitor"&&<button type="button" className="workspace-tools-toggle" aria-controls="analysis-tools" aria-expanded={toolsVisible} disabled={progressVisible} onClick={toggleTools}>{toolsVisible?"分析ツールを閉じる":"分析ツールを開く"}</button>}</div></header>
    {screen==="monitor"?<MonitoringPanel/>:<main className={"workspace-shell "+(toolsVisible?"with-assistant":"without-assistant")}><aside className="workspace-library" aria-label="分析ライブラリ">
      <div className="workspace-panel-heading"><h2>分析ライブラリ</h2><small>履歴・保存</small></div>
      <label className="field-label" htmlFor="project-select">保存済みプロジェクト</label>
      <select id="project-select" disabled={loading} value={projectId??""} onChange={e=>{
        const id=e.target.value;
        if(id)busy(()=>load(id));else{setDetail(null);setActiveRun(null);setHandoff(null);setExploreRestore(null);}
      }}><option value="">プロジェクトを選択</option>{projects.map(p=><option key={p.project_id} value={p.project_id}>{p.title}</option>)}</select>
      <form className="create-form" onSubmit={create}><input aria-label="新規プロジェクト名" value={title} maxLength={120} placeholder="新規プロジェクト名" onChange={e=>setTitle(e.target.value)}/><button disabled={loading||!title.trim()}>作成</button></form>
      {error&&<p className="workspace-error" role="alert">{error}</p>}
      {detail&&<>
        <div className="workspace-project"><b>{detail.project.title}</b><small>{activeRun?"選択中："+parentLabel:"初回分析を開始してください"}</small></div>
        <AnalysisThreads key={"threads-"+projectId} runs={detail.runs} activeRun={activeRun} labelPlan={labelPlan} onChoose={chooseRun} disabled={loading}/>
        <div className="history"><h3>実行履歴 <small>{detail.runs.length}件</small></h3>
          {detail.runs.map(run=><button key={run.analysis_id} type="button" disabled={loading} className={"history-item "+(activeRun?.analysis_id===run.analysis_id?"chosen":"")} onClick={()=>chooseRun(run)}><b>{labelPlan(run.result.plan)} · {run.prompt}</b><small>{run.analysis_id.slice(0,8)} {run.parent_analysis_id?"← "+run.parent_analysis_id.slice(0,8):"· 初回分析"}{run.lineage?.source==="lens_import"?" · Lens修正版":run.lineage?.source==="template"?" · テンプレート版 "+run.lineage.template_id.slice(0,8):""}</small></button>)}
        </div>
        <div className="history"><h3>保存した画面 <small>{detail.bookmarks.length}件</small></h3>
          {detail.bookmarks.map(mark=><button key={mark.bookmark_id} disabled={loading} className="history-item" onClick={()=>{const run=detail.runs.find(r=>r.analysis_id===mark.analysis_id);if(run)chooseRun(run,mark.view);}}><b>{mark.title}</b><small>{tabs[mark.view]} · {mark.analysis_id.slice(0,8)}</small></button>)}
        </div>
      </>}
      {!detail&&<p className="workspace-hint">プロジェクトを選択すると、分析履歴・保存した画面がここに表示されます。</p>}
    </aside>{screen==="investigation"&&projectId?<InvestigationPanel key={"investigation-"+projectId} projectId={projectId} detail={detail} activeRun={activeRun} api={api} busy={busy} loading={loading} onOpenRun={id=>{const run=detail.runs.find(r=>r.analysis_id===id);if(run){chooseRun(run);setScreen("analysis")}}}
      handoff={handoff?.projectId===projectId?handoff:null} onHandoffDone={()=>setHandoff(null)} onOpenExploration={explorationEnabled?openExploration:null}/>:<article className="workspace-result">
      <nav className="workspace-result-tabs" aria-label="成果物">{Object.entries(tabs).map(([key,label])=><button key={key} disabled={!result} className={view===key?"active":""} onClick={()=>setView(key)}>{label}</button>)}{canExplore&&<button type="button" className={exploring?"active":""} onClick={()=>setView("exploration")}>自由探索</button>}</nav>
      {result&&<div className="workspace-result-header"><div className="result-bar"><div><b>{labelPlan(result.plan)}</b><small>{result.summary}</small><small>分析 {activeRun.analysis_id.slice(0,8)} · {result.mode==="demo"?"合成データ / demo":result.mode}</small></div></div>
        <div className="workspace-result-actions"><button type="button" className="workspace-primary" disabled={loading} onClick={()=>setScreen("investigation")}>この分析から共同分析</button>
        {!exploring&&<form onSubmit={save}><input aria-label="保存名" placeholder="画面の保存名" value={bookmarkTitle} maxLength={120} onChange={e=>setBookmarkTitle(e.target.value)}/><button disabled={loading||!bookmarkTitle.trim()}>保存</button></form>}</div></div>}
      {exploring?<Suspense fallback={<div role="status" className="empty">自由探索を準備しています…</div>}><ExplorationPanel key={activeRun.analysis_id} projectId={projectId} run={activeRun} onHandoff={handoffExploration} restore={exploreRestore}/></Suspense>:url?<iframe key={url} src={url} title={tabs[view]} sandbox={separate?"allow-scripts allow-same-origin allow-downloads":"allow-scripts allow-downloads"} referrerPolicy="no-referrer"/>:<div className="empty workspace-empty"><h2>{detail?"分析を始めましょう":"分析プロジェクトを選択"}</h2><p>{detail?"分析アシスタントで質問するか、新しいデータで分析を開始してください。":"左の分析ライブラリからプロジェクトを作成・選択してください。"}</p>{detail&&!toolsVisible&&<button type="button" onClick={toggleTools}>分析ツールを開く</button>}</div>}
    </article>}
    <aside className="workspace-assistant" id="analysis-tools" aria-label="分析アシスタント" hidden={!toolsVisible}>
      <div className="workspace-panel-heading"><h2>分析アシスタント</h2><small>固定モック・合成データ</small></div>
      <p className="muted">分析したいことを入力してください。実行は明示操作で開始します。</p>
      {detail?<>
        <p className="muted">{activeRun?"選択中の分析と同じデータで追加検証します。":"初回の分析を実行してください。"}</p>
        {measurement?<div><p className="muted">品質・サイクル・センサー用の固定分析です。同じ測定スナップショットを再利用します。</p><button disabled={loading} onClick={rerunMeasurements}>{result.plan.quality_focus?"全測定データを再分析":"測定データを再分析"}</button></div>:<form onSubmit={submit}><textarea aria-label="分析指示" maxLength={2000} value={prompt} onChange={e=>setPrompt(e.target.value)}/><button disabled={loading||!prompt.trim()}>{loading?"処理中…":activeRun?"この分析から追加分析":"分析する"}</button></form>}
        {activeRun&&<div className="parent-label">分岐元：{parentLabel} · {activeRun.analysis_id.slice(0,8)}</div>}
      <AnalysisProgress progress={progress}/>
        {!measurement&&<details className="workspace-disclosure"><summary>分析メニュー・入力例</summary><div className="examples"><button type="button" disabled={loading} onClick={()=>setPrompt("設備別にAuto Researchで分析手法を比較して")}>Auto Research</button><button type="button" disabled={loading} onClick={()=>setPrompt("設備別に日次異常検知して深掘り")}>異常検知</button><button type="button" disabled={loading} onClick={()=>setPrompt("生産未達を自動探索して深掘り")}>自動探索</button><button type="button" disabled={loading} onClick={()=>setPrompt("設備別に生産未達の50%を回復するシミュレーション")}>モック改善実験</button><button type="button" disabled={loading} onClick={()=>setPrompt("品番別に未達を30%回復するシミュレーション")}>品番別30%</button><button type="button" disabled={loading} onClick={()=>setPrompt("設備別の予実分析に戻して")}>予実分析</button></div></details>}
        <details className="workspace-disclosure" open={!activeRun}>
          <summary>新しいデータで分析</summary>
          <p className="muted">新規の合成データを使って別の分析を開始します。</p>
        <div className="examples"><button type="button" disabled={loading} onClick={()=>startDataset("measurements")}>測定データ Auto Research（新規）</button><button type="button" disabled={loading} onClick={()=>startDataset("production")}>生産実績 Auto Research（新規）</button></div>
        </details>
        {measurement&&<details className="workspace-disclosure"><summary>Live編集・テンプレート管理</summary>
        {measurement&&<LiveWorkbench key={"live-"+projectId} projectId={projectId} activeRun={activeRun} api={api} busy={busy} loading={loading} onRun={run=>load(projectId,run.analysis_id)}/>}
        {measurement&&<TemplatePanel key={"templates-"+projectId} projectId={projectId} activeRun={activeRun} api={api} busy={busy} loading={loading} onRun={run=>load(projectId,run.analysis_id)}/>}
        </details>}
      </>:<><AnalysisProgress progress={progress}/><p className="workspace-hint">左のプロジェクトを選択・作成すると分析を始められます。</p></>}
      <p className="muted">保存済み画面の閲覧時はAgentCoreを呼び出しません。追加分析時だけ実行します。</p>
    </aside>
    </main>}</>;
}
createRoot(document.getElementById("root")).render(<App/>);
