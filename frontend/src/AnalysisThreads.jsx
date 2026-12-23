import React, {lazy,Suspense,useMemo,useState} from "react";
import {buildThreadGraph} from "./threadGraph.js";

const ThreadCanvas=lazy(()=>import("./ThreadCanvas.jsx"));

// 一覧表示と同じRunを選択するだけ。追加分析には既存の明示的な実行操作を使う。
export default function AnalysisThreads({runs,activeRun,labelPlan,onChoose,disabled,initialOpen=false}) {
  const [open,setOpen] = useState(initialOpen);
  const graph = useMemo(
    ()=>open && runs.length<=300 ? buildThreadGraph(runs,activeRun?.analysis_id,labelPlan) : null,
    [open,runs,activeRun?.analysis_id,labelPlan]
  );
  const select = id => {
    if (disabled) return;
    const run = runs.find(r=>r.analysis_id===id);
    if (run && run.analysis_id!==activeRun?.analysis_id) onChoose(run);
  };
  return <div className="analysis-threads">
    <button type="button" className="thread-toggle" aria-expanded={open} onClick={()=>setOpen(v=>!v)}>
      {open?"分析の系譜を閉じる":"分析の系譜を表示"} ({runs.length}件)
    </button>
    {open&&<>
      <p className="muted">ノードで保存済み結果を開きます。実線は同じデータでの追加分析、破線は別データでの再実行です。</p>
      {graph?.warnings.length>0&&<p role="status" className="thread-warning">一部の親子関係を確認できません。該当する線は表示していません。</p>}
      {runs.length===0?<p className="muted">まだ分析履歴がありません。</p>:!graph?<p className="muted">300件を超えるため、下の実行履歴一覧をご利用ください。</p>:
        <div className="thread-canvas" aria-label="分析系譜グラフ">
          <Suspense fallback={<p role="status">分析系譜を読み込み中…</p>}>
            <ThreadCanvas key={graph.nodes.length+":"+graph.edges.length} nodes={graph.nodes} edges={graph.edges} onSelect={select}/>
          </Suspense>
        </div>}
    </>}
  </div>;
}
