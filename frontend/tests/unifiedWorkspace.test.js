import {test} from "node:test";
import assert from "node:assert/strict";
import {visualIntent} from "../src/visualIntent.js";
import {buildThreadGraph} from "../src/threadGraph.js";
const f=(fid,dimension=false)=>({fid,name:fid,semanticType:dimension?"nominal":"quantitative",analyticType:dimension?"dimension":"measure"});
const snapshot={table:"production",fields:[f("equipment",true),f("product",true),f("date",true),f("plan"),f("actual"),f("positive_gap")]};
const spec={kind:"bar",x:"equipment",y:"actual",agg:"sum",split:"",filters:{}};
test("bounded visual intent changes only explicit fields",()=>{
  assert.deepEqual(visualIntent("品番別の計画達成率を折れ線で表示して",snapshot,spec),{...spec,kind:"line",x:"product",y:"attainment",agg:"ratio"});
  assert.equal(visualIntent("設備Aだけ表示して",snapshot,spec).filters.equipment,"A");
  assert.deepEqual(spec.filters,{});
  assert.throws(()=>visualIntent("原因は何か調べて",snapshot,spec));
  assert.throws(()=>visualIntent("計画と実績を表示して",snapshot,spec));
  assert.throws(()=>visualIntent("不良率を表示して",snapshot,spec));
});
test("new-snapshot replay edges are separate from same-snapshot lineage",()=>{
  const root={analysis_id:"a",created_at:"1",result:{data_sha256:"old"}};
  const follow={analysis_id:"b",created_at:"2",parent_analysis_id:"a",result:{data_sha256:"old"}};
  const replay={analysis_id:"c",created_at:"3",origin:{kind:"replay",source_id:"a",source_data_sha256:"old"},result:{data_sha256:"new"}};
  const monitor={analysis_id:"d",created_at:"4",origin:{kind:"monitor",source_id:"check"},result:{data_sha256:"old"}};
  const g=buildThreadGraph([root,follow,replay,monitor],"c",()=>"分析");
  assert.equal(g.edges.length,2);
  assert.equal(g.edges.find(e=>e.target==="b").label,undefined);
  assert.equal(g.edges.find(e=>e.target==="c").label,"別データ");
  assert.match(g.nodes.find(n=>n.id==="d").data.label,/監視起点/);
  const invalid={...replay,origin:{...replay.origin,source_data_sha256:"unknown"}};
  assert.equal(buildThreadGraph([root,invalid],null,()=>"_").edges.length,0);
});
