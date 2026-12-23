import {test} from "node:test";
import assert from "node:assert/strict";
import {buildThreadGraph} from "../src/threadGraph.js";
const run=(id,parent=null,digest="same")=>({analysis_id:id,parent_analysis_id:parent,created_at:id,prompt:id,result:{data_sha256:digest,plan:{kind:"analysis"}}});
const build=(runs,active)=>buildThreadGraph(runs,active,()=>"分析");
test("saved branches and selected node, no data mutation",()=>{
  const runs=[run("c","a"),run("b","a"),run("a"),run("d","b")];
  const before=JSON.stringify(runs);
  const graph=build(runs,"b");
  assert.deepEqual(graph.edges.map(e=>[e.source,e.target]),[["a","b"],["a","c"],["b","d"]]);
  assert.equal(graph.nodes.find(n=>n.id==="d").position.x,528);
  assert.notEqual(graph.nodes.find(n=>n.id==="b").position.y,graph.nodes.find(n=>n.id==="c").position.y);
  assert.deepEqual(graph.nodes.filter(n=>n.selected).map(n=>n.id),["b"]);
  assert.equal(JSON.stringify(runs),before);
});
test("missing parent and snapshot mismatch do not invent edges",()=>{
  const graph=build([run("a"),run("b","a","different"),run("c","absent"),run("d","d")]);
  assert.equal(graph.edges.length,0);
  assert.equal(graph.warnings.length,3);
});
test("cycle, duplicate and empty graph are safe",()=>{
  const graph=build([run("a","b"),run("b","a"),run("a")]);
  assert.equal(graph.nodes.length,2);
  assert.equal(graph.edges.length,0);
  assert.equal(graph.warnings.length,3);
  assert.deepEqual(build([]),{nodes:[],edges:[],warnings:[]});
});
