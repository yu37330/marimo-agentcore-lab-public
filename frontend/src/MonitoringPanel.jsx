import React, {useEffect,useState} from "react";

const dimensions={equipment:"設備別",product:"品番別",lane:"レーン別"};
const states={running:"実行中・要確認",no_candidate:"候補なし",data_insufficient:"判定不能あり",alert:"異常候補あり",failed:"実行失敗"};
const findingLabels={candidate:"異常候補",within_rule:"条件非該当",not_evaluable:"判定不能"};
const fmt=(x)=>x===null||x===undefined?"—":Number(x).toFixed(2);
async function request(path,body){
  const res=await fetch("/api/monitoring"+path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  if(!res.ok)throw Error("監視APIの処理に失敗 ("+res.status+")");
  return res.json();
}
export default function MonitoringPanel({onImport,importAvailable=false,projectTitle}){
  const [catalog,setCatalog]=useState(null),[records,setRecords]=useState([]),[active,setActive]=useState(null);
  const [detector,setDetector]=useState("daily-shortfall-mad-v1"),[day,setDay]=useState(""),[dimension,setDimension]=useState("equipment");
  const [render,setRender]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(""),[view,setView]=useState("dashboard");
  useEffect(()=>{
    let cancelled=false;
    Promise.all([request("/catalog"),request("/checks")]).then(([c,h])=>{
      if(cancelled)return;
      setCatalog(c);setDay(c.dates[c.dates.length-1]??"");setRecords(h);setActive(h[0]??null);
    }).catch(e=>{if(!cancelled)setError(e.message);});
    return ()=>{cancelled=true;};
  },[]);
  const spec=catalog?.detectors.find(d=>d.id===detector);
  async function submit(e){
    e.preventDefault();setBusy(true);setError("");
    try{
      const result=await request("/checks",{as_of:day,dimension,detector_id:detector,render_on_alert:render});
      setActive(result);setView("dashboard");setRecords(await request("/checks"));
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function reload(){
    setBusy(true);setError("");
    try{const h=await request("/checks");setRecords(h);setActive(h.find(r=>r.check_id===active?.check_id)??h[0]??null);}
    catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const report=active?.report, artifact=active?.result?.artifacts?.[view];
  const separate=artifact&&new URL(artifact,location.href).origin!==location.origin;
  return <main className="monitor-layout">
    <aside><h2>異常監視カタログ</h2><p className="muted">ローカル合成データ・一回実行。実際の定期起動や通知はありません。</p>
      <form onSubmit={submit} className="monitor-form">
        <label htmlFor="detector">検知ルール</label>
        <select id="detector" value={detector} disabled={busy||!catalog} onChange={e=>setDetector(e.target.value)}>
          {(catalog?.detectors??[]).map(d=><option key={d.id} value={d.id}>{d.title}</option>)}
        </select>
        <p className="muted">{spec?.description}</p>
        <label htmlFor="monitor-date">対象日</label><select id="monitor-date" value={day} disabled={busy||!catalog} onChange={e=>setDay(e.target.value)}>
          {(catalog?.dates??[]).map(d=><option key={d} value={d}>{d}</option>)}</select>
        <label htmlFor="monitor-dimension">集計軸</label><select id="monitor-dimension" value={dimension} disabled={busy} onChange={e=>setDimension(e.target.value)}>
          {Object.entries(dimensions).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select>
        <label className="monitor-toggle"><input type="checkbox" checked={render} disabled={busy} onChange={e=>setRender(e.target.checked)}/>異常候補時にStudio成果物も生成（Linux/WSL）</label>
        <button disabled={busy||!day}>{busy?"処理中…":"監視を1回実行"}</button>
      </form>
      {error&&<p role="alert">{error}</p>}
      <div className="history"><h3>監視履歴 <small>{records.length}件</small></h3>
        <button disabled={busy} onClick={reload}>履歴を更新</button>
        {records.map(r=><button key={r.check_id} disabled={busy} className={"history-item "+(active?.check_id===r.check_id?"chosen":"")}
          onClick={()=>{setActive(r);setView("dashboard");}}><b>{r.request.as_of} · {states[r.status]}</b><small>{dimensions[r.request.dimension]} / {catalog?.detectors.find(d=>d.id===r.request.detector_id)?.title??r.request.detector_id}</small><small>候補 {r.report?.candidate_count??"—"}件 · LLM {r.llm_calls}回</small></button>)}
      </div>
    </aside>
    <article className="monitor-content">
      {!active?<div className="empty">左のカタログから監視を実行してください。</div>:<>
        <div className="monitor-heading"><div><small>{active.request.as_of} · {dimensions[active.request.dimension]}</small><h2>{report?.detector_title??"監視結果"}</h2></div><span className={"monitor-status status-"+active.status}>{states[active.status]}</span></div>
        {active.error&&<p role="alert">{active.error}</p>}
        <div className="monitor-kpis">
          <div><small>異常候補</small><strong>{report?.candidate_count??"—"}</strong></div><div><small>判定不能</small><strong>{report?.not_evaluable_count??"—"}</strong></div>
          <div><small>自動調査</small><strong>{active.investigated?"実行":"未起動"}</strong></div><div><small>LLM呼出し</small><strong>{active.llm_calls}回</strong></div>
        </div>
        {active.status==="alert"&&onImport&&<div className="monitor-note">
          <b>この異常候補を分析ワークスペースで調査</b>
          <p>監視時のデータ・検知ルールを固定し、分析系譜の起点として登録します。{projectTitle?" 対象："+projectTitle:" 先に分析プロジェクトを選択してください。"}</p>
          <button type="button" disabled={busy||!importAvailable} onClick={async()=>{setBusy(true);setError("");try{await onImport(active.check_id)}catch(e){setError(e.message)}finally{setBusy(false)}}}>この監視結果から分析を開始</button>
          {!importAvailable&&<small>既存プロジェクトとLinux/WSLのStudio生成環境が必要です。</small>}
        </div>}
        {report&&<>
          <p className="monitor-note">{report.next_action}</p>
          <div className="monitor-table"><table><thead><tr><th>グループ</th><th>判定</th><th>未達率%</th><th>過去中央値%</th><th>スコア</th><th>判定根拠</th></tr></thead><tbody>
            {report.breakdown.map(r=><tr key={r.group}><td>{r.group}</td><td>{findingLabels[r.status]}</td><td>{fmt(r.rate_pct)}</td><td>{fmt(r.median_pct)}</td><td>{fmt(r.score)}</td><td>{r.reason}</td></tr>)}
          </tbody></table></div>
          <h3>自動調査の記録</h3><ol>{report.trace.map((s,i)=><li key={i}>{s.evidence}</li>)}</ol>
          {report.drill_down.length>0&&<><h3>候補 {report.focus.group} の深掘り</h3><div className="monitor-table"><table><thead><tr><th>集計軸</th><th>グループ</th><th>計画</th><th>実績</th><th>正の未達</th></tr></thead><tbody>{report.drill_down.map((r,i)=><tr key={i}><td>{r.label}</td><td>{r.group}</td><td>{r.plan}</td><td>{r.actual}</td><td>{r.positive_gap}</td></tr>)}</tbody></table></div></>}
          <p className="muted">{report.limitation}</p>
        </>}
        {artifact&&<><nav>{Object.entries({dashboard:"分析画面",report:"PDFレポート",slides:"スライド"}).map(([k,label])=><button key={k} className={view===k?"active":""} onClick={()=>setView(k)}>{label}</button>)}</nav>
          <iframe key={artifact} src={artifact} title="監視成果物" sandbox={separate?"allow-scripts allow-same-origin allow-downloads":"allow-scripts allow-downloads"} referrerPolicy="no-referrer"/></>}
        <small className="monitor-id">実行ID {active.check_id} / データSHA-256 {active.data_sha256}</small>
      </>}
    </article>
  </main>;
}
