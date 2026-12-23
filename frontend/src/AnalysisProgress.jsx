import React,{useEffect,useRef,useState} from "react";

const STORAGE="factory-ai-studio-progress-v1";
const terminal=new Set(["completed","failed","interrupted"]);
const labels={
  accepted:"分析要求を受付・記録",runtime_started:"分析Runtimeを呼び出し",
  snapshot_loaded:"入力データを取得・照合",plan_selected:"分析計画を確定",
  calculated:"分析計算を完了",exported:"Studio成果物の生成を完了",
  verified:"計算結果・成果物の検証を完了",published:"成果物とNotebookを保存",
  runtime_returned:"Runtimeの応答を受信・確認",completed:"分析履歴への登録を完了",
  failed:"分析が失敗しました",interrupted:"実行状態を確認できません（再実行していません）",
};
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
function restored(){
  try{const v=JSON.parse(sessionStorage.getItem(STORAGE));return v&&uuid.test(v.projectId)&&uuid.test(v.jobId)?v:null}catch{return null}
}
function persist(v){
  if(v)sessionStorage.setItem(STORAGE,JSON.stringify(v));
  else sessionStorage.removeItem(STORAGE);
}
const pathFor=j=>"/api/projects/"+j.projectId+"/analysis-jobs/"+j.jobId;
async function readStatus(job,init){
  const response=await fetch(pathFor(job),{cache:"no-store",...init});
  if(!response.ok){
    const e=new Error("分析ジョブ API ("+response.status+")");e.status=response.status;throw e;
  }
  return response.json();
}
export function mergeProgressEvent(snapshot,event){
  const events=[...(snapshot?.events??[]).filter(e=>e.seq!==event.seq),event].sort((a,b)=>a.seq-b.seq);
  const status=terminal.has(event.stage)?event.stage:snapshot?.status??"running";
  return {...snapshot,events,status,analysis_id:status==="completed"?snapshot.job_id:null};
}
export function useAnalysisProgress(){
  const [enabled,setEnabled]=useState(false);
  const [job,setJob]=useState(restored);
  const [snapshot,setSnapshot]=useState(null);
  const [connection,setConnection]=useState("");
  const [retry,setRetry]=useState(0);
  const [starting,setStarting]=useState(false);
  const startGuard=useRef(false);

  useEffect(()=>{
    let alive=true;
    fetch("/api/analysis-progress",{cache:"no-store"}).then(r=>r.ok?r.json():null)
      .then(v=>{if(alive)setEnabled(v?.enabled===true)}).catch(()=>{});
    return ()=>{alive=false};
  },[]);
  useEffect(()=>{
    if(!job)return;
    let alive=true,source=null;
    setConnection("checking");
    readStatus(job).then(v=>{
      if(!alive)return;
      setSnapshot(v);
      if(terminal.has(v.status)){setConnection("");return}
      source=new EventSource(pathFor(job)+"/events");
      source.onopen=()=>{if(alive)setConnection("connected")};
      source.onmessage=e=>{
        if(!alive)return;
        try{
          const data=JSON.parse(e.data);
          if(!Number.isInteger(data.seq)||!Object.hasOwn(labels,data.stage))throw Error("Invalid progress event");
          setSnapshot(old=>mergeProgressEvent(old??{job_id:job.jobId},data));
          if(terminal.has(data.stage)){source.close();setConnection("")}
        }catch{source.close();setConnection("unknown")}
      };
      source.onerror=()=>{if(alive)setConnection("reconnecting")};
    }).catch(e=>{
      if(alive)setConnection(e.status===404?"not_found":e.status===503?"disabled":"unknown");
    });
    return ()=>{alive=false;source?.close()};
  },[job?.projectId,job?.jobId,retry]);

  async function start(projectId,body){
    if(startGuard.current||job&&!terminal.has(snapshot?.status))throw Error("既存ジョブの状態を確認してください");
    startGuard.current=true;
    setStarting(true);
    try{
      const next={projectId,jobId:crypto.randomUUID()};
      // POST前にIDだけ保存する。応答を受け取れなくても同じ実行を観測できる。
      persist(next);
      setSnapshot(null);setConnection("checking");
      try{
        const value=await readStatus(next,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
        setSnapshot(value);setJob(next);
      }catch(e){
        if([403,404,409,422,503].includes(e.status)){
          persist(null);setJob(null);setConnection("");throw e;
        }
        // 受付済みか不明。自動POST・同期APIへのフォールバックを行わない。
        setJob(next);setConnection("unknown");
      }
    }finally{startGuard.current=false;setStarting(false)}
  }
  const done=terminal.has(snapshot?.status);
  const canDismiss=done||["not_found","disabled"].includes(connection);
  function dismiss(){
    if(!canDismiss)return;
    persist(null);setJob(null);setSnapshot(null);setConnection("");
  }
  return {enabled,job,snapshot,connection,starting,locked:starting||Boolean(job&&!done),canDismiss,
    start,dismiss,check:()=>setRetry(v=>v+1)};
}

export default function AnalysisProgress({progress}){
  const {job,snapshot,connection,enabled,starting,canDismiss,dismiss,check}=progress;
  if(!enabled&&!job&&!starting)return null;
  return <div className="analysis-progress" aria-label="分析進捗">
    <h3>分析進捗 <small>ローカルPoC</small></h3>
    {!job&&!starting?<p className="muted">分析を開始すると、実際の処理イベントを表示します。</p>:<>
      {job&&<small>ジョブ {job.jobId.slice(0,8)}</small>}
      <p role="status" className="progress-status">
        {snapshot?.status==="completed"?"完了・履歴に保存済み":
         snapshot?.status==="failed"?"失敗・成功履歴への登録なし":
         snapshot?.status==="interrupted"?"実行状態不明・自動再実行なし":
         connection==="not_found"?"受付記録が見つかりません。再実行していません":
         connection==="disabled"?"進捗機能が無効です。実行状態は未確認です":
         connection==="reconnecting"?"接続を再試行中（分析は再実行しません）":
         connection==="unknown"?"通信状態が不明です。状態を確認してください":
         starting?"受付中":connection==="checking"?"保存済み状態を確認中":"処理中"}
      </p>
      <ol className="progress-events" aria-live="polite">{(snapshot?.events??[]).map(e=>
        <li key={e.seq} className={["failed","interrupted"].includes(e.stage)?"progress-warning":""}>
          <span>{labels[e.stage]??e.stage}</span><small>{new Date(e.at).toLocaleTimeString("ja-JP")}</small>
        </li>)}</ol>
      {!terminal.has(snapshot?.status)&&<p className="muted">表示は観測されたイベントのみです。画面を再読込してもジョブを再作成しません。</p>}
      <div className="examples">
        {!terminal.has(snapshot?.status)&&job&&<button type="button" onClick={check}>状態を再確認</button>}
        {canDismiss&&<button type="button" onClick={dismiss}>{terminal.has(snapshot?.status)?"進捗を閉じる":"追跡を解除（停止ではない）"}</button>}
      </div>
    </>}
  </div>;
}
