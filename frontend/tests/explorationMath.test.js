import {test} from "node:test";
import assert from "node:assert/strict";
import {aggregate,grouped,scatter,metricsOf,defaultSpec} from "../src/explorationMath.js";
const d=fid=>({fid,name:fid,semanticType:"nominal",analyticType:"dimension"});
const m=fid=>({fid,name:fid,semanticType:"quantitative",analyticType:"measure"});
test("weighted production and quality rates, not averages of ratios",()=>{
  const fields=[d("equipment"),m("plan"),m("actual")],rows=[{equipment:"A",plan:100,actual:90},{equipment:"A",plan:10,actual:1},{equipment:"B",plan:0,actual:0}];
  const r=grouped(rows,fields,"production",{x:"equipment",y:"attainment",agg:"ratio"});
  assert.equal(r.values[0].value,100*91/110);
  assert.equal(r.values[1].value,null);
  assert.equal(r.overall.value,100*91/110);
  const q=[d("equipment"),m("inspected"),m("defective")];
  assert.equal(grouped([{equipment:"A",inspected:100,defective:10},{equipment:"A",inspected:1,defective:1}],q,"quality",{x:"equipment",y:"defect_rate",agg:"ratio"}).overall.value,100*11/101);
});
test("filters, split, additive gaps and immutability",()=>{
  const fields=[d("equipment"),d("date"),m("net_gap")];
  const rows=[{equipment:"A",date:"2026-12-19",net_gap:5},{equipment:"B",date:"2026-12-19",net_gap:-2},{equipment:"A",date:"2026-12-18",net_gap:4}];
  const before=JSON.stringify(rows);
  const r=grouped(rows,fields,"production",{x:"equipment",y:"net_gap",agg:"sum",split:"date",filters:{date:"2026-12-19"}});
  assert.equal(r.selected,2);
  assert.deepEqual(r.values.map(v=>v.value),[5,-2]);
  assert.equal(r.overall.value,3);
  assert.equal(JSON.stringify(rows),before);
  assert.equal(grouped(rows,fields,"production",{x:"equipment",y:"net_gap",agg:"sum",filters:{equipment:"C"}}).overall.value,null);
});
test("sensor/cycle stats use only finite values, no additive sum",()=>{
  const fields=[d("equipment"),m("duration_s")], metric=metricsOf("cycles",fields)[0];
  const rows=[{duration_s:1},{duration_s:3},{duration_s:null},{duration_s:5}];
  assert.equal(aggregate(rows,metric,"mean").value,3);
  assert.equal(aggregate(rows,metric,"count").value,3);
  assert.equal(aggregate(rows,metric,"p95").value,4.8);
  assert.equal(aggregate([{duration_s:null}],metric,"mean").value,null);
  assert.throws(()=>aggregate(rows,metric,"sum"));
  assert.equal(defaultSpec("cycles",fields).agg,"mean");
});
test("scatter filters paired observations and excludes missing",()=>{
  const fields=[d("equipment"),m("temperature_c"),m("current_a")];
  const rows=[{equipment:"A",temperature_c:10,current_a:1},{equipment:"A",temperature_c:null,current_a:2},{equipment:"B",temperature_c:20,current_a:3}];
  const r=scatter(rows,fields,{x:"temperature_c",y:"current_a",split:"equipment",filters:{equipment:"A"}});
  assert.equal(r.selected,2); assert.equal(r.missing,1);
  assert.deepEqual(r.values,[{x:10,y:1,series:"A"}]);
  assert.throws(()=>scatter(rows,fields,{x:"temperature_c",y:"temperature_c"}));
});
