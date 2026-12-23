// 保存済みRunの親子関係だけを描画し、分析やデータ取得は実行しない。
export function buildThreadGraph(runs, activeId, labelPlan) {
  const records = new Map();
  const warnings = [];
  for (const run of runs) {
    if (!run?.analysis_id || records.has(run.analysis_id)) {
      warnings.push("duplicate-or-missing-id");
      continue;
    }
    records.set(run.analysis_id, run);
  }
  const ordered = [...records.values()].sort((a,b) =>
    String(a.created_at ?? "").localeCompare(String(b.created_at ?? "")) ||
    a.analysis_id.localeCompare(b.analysis_id));
  const children = new Map([...records.keys()].map(id => [id, []]));
  const pending = new Map();
  for (const run of ordered) {
    const id = run.analysis_id;
    const replay=run.origin?.kind==="replay";
    const parentId = run.parent_analysis_id || (replay?run.origin.source_id:null);
    const parent = records.get(parentId);
    const digest = run.result?.data_sha256;
    const parentDigest = parent?.result?.data_sha256;
    if (!parentId) pending.set(id, 0);
    else if (!parent || parentId === id || (replay ? (!digest||!parentDigest||run.origin.source_data_sha256!==parentDigest||digest===parentDigest||!!run.parent_analysis_id) : (digest && parentDigest && digest !== parentDigest))) {
      warnings.push("invalid-parent:" + id);
      pending.set(id, 0);
    } else {
      children.get(parentId).push(id);
      pending.set(id, 1);
    }
  }
  // 深さ優先で再帰せず、循環があっても停止する。
  const queue = ordered.filter(r => pending.get(r.analysis_id) === 0).map(r => r.analysis_id);
  const depth = new Map(queue.map(id => [id, 0]));
  const edges = [];
  for (let i=0; i<queue.length; i++) {
    const id = queue[i];
    for (const child of children.get(id)) {
      depth.set(child, depth.get(id)+1);
      const replay=records.get(child).origin?.kind==="replay";
      edges.push({id:id+":"+child,source:id,target:child,type:"smoothstep",selectable:false,
        ...(replay?{label:"別データ",style:{strokeDasharray:"5 4",stroke:"#167e80"}}:{})});
      pending.set(child, 0);
      queue.push(child);
    }
  }
  // 循環・不整合のある系譜は新しい関係を推測せず、独立した警告ノードにする。
  for (const run of ordered) {
    if (!depth.has(run.analysis_id)) {
      warnings.push("unresolved-lineage:" + run.analysis_id);
      depth.set(run.analysis_id, 0);
    }
  }
  const positions = new Map();
  const nodes = ordered.map(run => {
    const id = run.analysis_id;
    const column = depth.get(id);
    const row = positions.get(column) ?? 0;
    positions.set(column, row+1);
    const chosen = id === activeId;
    const label = (run.origin?.kind==="monitor"?"監視起点 · ":run.origin?.kind==="replay"?"再実行 · ":"")+labelPlan(run.result?.plan);
    const prompt = String(run.prompt ?? "");
    return {
      id, position:{x:column*264,y:row*105},
      data:{label:label+"\n"+prompt.slice(0,36)+(prompt.length>36?"…":"")+"\n"+id.slice(0,8)},
      ariaLabel:label+" "+prompt+" "+id.slice(0,8),
      draggable:false, connectable:false, deletable:false, selected:chosen,
      sourcePosition:"right", targetPosition:"left",
      style:{width:226,minHeight:76,fontSize:12,textAlign:"left",whiteSpace:"pre-line",overflowWrap:"anywhere",border:chosen?"2px solid #168082":"1px solid #b8c9d8",background:chosen?"#e7f3f1":"#f5f8fb",color:"#172a3b"},
    };
  });
  return {nodes, edges, warnings};
}
