import React,{useEffect,useState} from "react";

const short=x=>x?.slice(0,8)??"—";
const statuses={draft:"レビュー待ち",approved:"参考利用承認済み",rejected:"却下",withdrawn:"承認取消"};
const verdicts={supports:"支持",refutes:"反証",inconclusive:"判定保留"};
const decisions={revise:"見直し",collect_more_data:"追加データ収集",candidate:"標準化の検討候補"};
const makeId=()=>crypto.randomUUID();
const pct=x=>Number(x).toFixed(2)+"%";
const signed=x=>x>0?"+"+x:String(x);
function TextField({label,value,onChange,disabled,area=false,maxLength=2000}){
  const props={required:true,"aria-label":label,value,disabled,maxLength,onChange:e=>onChange(e.target.value)};
  return <label className="inv-label">{label}{area?<textarea {...props}/>:<input {...props}/>}</label>;
}
function ContentForm({initial,disabled,submit,label}){
  const [title,setTitle]=useState(initial?.title??""),[tags,setTags]=useState(initial?.tags?.join(", ")??"未達, 生産計画");
  const [guidance,setGuidance]=useState(initial?.guidance??""),[applicability,setApplicability]=useState(initial?.applicability??"");
  const values=tags.split(/[,、]/).map(x=>x.trim()).filter(Boolean);
  const valid=title.trim()&&values.length>=1&&values.length<=8&&values.every(t=>t.length<=40)&&new Set(values.map(x=>x.normalize("NFKC").toLowerCase())).size===values.length&&guidance.trim()&&applicability.trim();
  return <form className="imp-card" onSubmit={e=>{e.preventDefault();if(valid)submit({title,tags:values,guidance,applicability})}}>
    <TextField label="知識事例のタイトル" value={title} onChange={setTitle} maxLength={120} disabled={disabled}/>
    <TextField label="検索タグ（カンマ区切り）" value={tags} onChange={setTags} maxLength={350} disabled={disabled}/>
    <TextField label="再利用する調査手順・教訓" value={guidance} onChange={setGuidance} area disabled={disabled}/>
    <TextField label="適用条件・再検証事項" value={applicability} onChange={setApplicability} area disabled={disabled}/>
    <p className="muted">編集対象は参考情報のみ。元の仮説・結果・評価は変更しません。</p>
    <button disabled={disabled||!valid}>{label}</button>
  </form>
}
function DraftFromPDCA({projectId,investigation,proposals,api,busy,disabled,onCreated}){
  const [mid,setMid]=useState(""),[pdca,setPdca]=useState(null),[rid,setRid]=useState("");
  const [fetching,setFetching]=useState(false),[error,setError]=useState("");
  useEffect(()=>{
    let alive=true;setPdca(null);setRid("");setError("");
    if(!mid){setFetching(false);return}
    setFetching(true);
    api("/"+projectId+"/investigations/"+investigation.investigation_id+"/improvements/"+mid)
      .then(x=>{if(alive)setPdca(x)}).catch(e=>{if(alive)setError(e.message)}).finally(()=>{if(alive)setFetching(false)});
    return ()=>{alive=false};
  },[projectId,investigation.investigation_id,mid]);
  const reflections=pdca?.events.filter(e=>e.action.kind==="reflect")??[];
  const reflected=reflections.find(e=>e.event_id===rid);
  const outcome=pdca?.events.find(e=>e.event_id===reflected?.action.outcome_id)?.outcome;
  return <details className="imp-card knowledge-create"><summary><b>完了した改善サイクルを知識化</b></summary>
    {!proposals.length?<p>共同分析で改善案を作り、改善スタジオで振り返りまで完了してください。</p>:<>
      <label className="inv-label">元の改善案<select aria-label="知識化する改善案" value={mid} disabled={disabled} onChange={e=>setMid(e.target.value)}><option value="">選択</option>{proposals.map(p=><option key={p.event_id} value={p.event_id}>#{p.revision} {p.action.proposal}</option>)}</select></label>
      {fetching?<p>改善履歴を取得中…</p>:error?<p role="alert">{error}</p>:pdca&&<>
        <label className="inv-label">完了した振り返り<select aria-label="知識化する振り返り" value={rid} disabled={disabled} onChange={e=>setRid(e.target.value)}><option value="">選択</option>{reflections.map(e=><option key={e.event_id} value={e.event_id}>#{e.revision} {e.action.lesson.slice(0,100)}</option>)}</select></label>
        {!reflections.length&&<p>まだ評価・振り返りが完了していません。</p>}
        {reflected&&outcome&&<>
          <div className="knowledge-source"><b>{outcome.target_met?"合成観測：目標達成":"合成観測：目標未達"}</b><p>{reflected.action.lesson}</p><p>次：{reflected.action.next_check}</p><small>{outcome.baseline_actual} → {outcome.followup_actual}個 / 目標 {outcome.target_attainment_pct}%</small></div>
          <ContentForm key={rid} disabled={disabled} label="改善知識ドラフトを登録" initial={{title:(investigation.title+" — 改善事例").slice(0,120),tags:["未達","生産計画"],guidance:reflected.action.next_check,applicability:"同一設備・品番・計画数で再検証する。実際の改善効果は未確認。"}}
            submit={content=>busy(async()=>{const d=await api("/"+projectId+"/investigations/"+investigation.investigation_id+"/improvements/"+mid+"/knowledge",{command_id:makeId(),reflection_id:rid,content});onCreated(d)})}/>
        </>}
      </>}
    </>}
  </details>
}
function SourceFacts({source:s}){
  const o=s.outcome;
  return <div className="knowledge-source">
    <h3>保存された元の改善記録（合成データ）</h3>
    <p><b>課題：</b>{s.investigation_title} · {s.objective}</p>
    <p><b>改善案：</b>{s.proposal.proposal}</p><p><b>元の検証方法：</b>{s.proposal.evaluation_plan}</p>
    <div className="imp-kpis">{[["基準実績",o.baseline_actual,o.baseline_attainment_pct],["仮定上の到達値",o.projected_actual,o.projected_attainment_pct],["別の合成観測",o.followup_actual,o.followup_attainment_pct]].map(([label,n,p])=><div key={label}><small>{label}</small><strong>{n}個</strong><span>{pct(p)}</span></div>)}</div>
    <p><b>{o.target_met?"合成観測：目標達成":"合成観測：目標未達"}</b> · 目標 {o.target_attainment_pct}% · 基準から {signed(o.change_pp)}pp · 仮定値との差 {signed(o.difference_from_projection)}個</p>
    <p className="inv-caveat">{o.limitation}</p>
    <p><b>人間の振り返り（{decisions[s.reflection.decision]}）：</b>{s.reflection.lesson}</p>
    <p><b>次の確認：</b>{s.reflection.next_check}</p>
    <details><summary>元の仮説・証拠・分析手法</summary>
      {s.hypotheses.length===0?<p className="muted">元の改善案の証拠に紐付く仮説はありません。</p>:s.hypotheses.map(h=><div className="knowledge-evidence" key={h.event_id}><b>{h.hypothesis.statement}</b><p>検証：{h.hypothesis.test_plan}</p><p>人間の判断：{h.assessment?verdicts[h.assessment.verdict]+" — "+h.assessment.reason:"未評価"}</p>{h.assessment&&<small>判断の根拠ID：{h.assessment.evidence_ids.join(", ")}</small>}</div>)}
      {s.evidence.map(e=><div className="knowledge-evidence" key={e.event_id}><b>{e.method_id}</b><p>{e.summary}</p><p className="inv-caveat">{e.limitation}</p><p>次：{e.next_check}</p><small>証拠 {e.event_id} / 元分析 {e.source_analysis_id}{e.notebook_id?" / Notebook "+e.notebook_id:""}</small></div>)}
    </details>
    <details><summary>計画と条件比較</summary><p>{s.plan.design.assumptions}</p><p>選択条件：{s.selection.recovery_pct}%回復仮定 · {s.selection.reason}</p>
      <div className="inv-table"><table><thead><tr><th>仮定回復率</th><th>仮定後生産数</th><th>達成率</th></tr></thead><tbody>{s.comparison.scenarios.map(x=><tr key={x.recovery_pct}><td>{x.recovery_pct}%</td><td>{x.projected}</td><td>{pct(x.attainment_pct)}</td></tr>)}</tbody></table></div><p className="inv-caveat">{s.comparison.limitation}</p></details>
    <details><summary>出所・版・データ指紋</summary><p>元プロジェクト：{s.project_id}</p><p>調査：{s.investigation_id}</p><p>改善案：{s.improvement_id}</p><p>振り返り：{s.reflection_id}（#{s.reflection_revision}）</p><p>元データ：{s.dataset.data_sha256}</p><p>合成観測：{o.followup_sha256}</p><p>知識ソース：{s.source_sha256}</p></details>
  </div>
}
function ReviewCase({detail,disabled,submit}){
  const [reason,setReason]=useState(""),[confirmed,setConfirmed]=useState(false);
  const v=detail.current_version;
  return <div className="imp-card"><h3>この版をレビュー</h3><TextField label="知識レビューの理由" area value={reason} onChange={setReason} disabled={disabled}/>
    <label className="imp-check"><input type="checkbox" aria-label="合成知識の限界を確認" checked={confirmed} disabled={disabled} onChange={e=>setConfirmed(e.target.checked)}/>合成事例であり、因果効果・実施承認・テンプレートの実行許可ではないと確認</label>
    <div className="iteration-buttons">{(detail.status==="draft"?[["approve","参考利用を承認"],["reject","知識案を却下"]]:[["withdraw","参考利用の承認を取り消す"]]).map(([decision,label])=><button key={decision} disabled={disabled||!confirmed||!reason.trim()} onClick={()=>submit({kind:"review",version_id:v.version_id,version_sha256:v.version_sha256,decision,reason,synthetic_acknowledged:true})}>{label}</button>)}</div>
  </div>
}
function ReuseCase({detail,investigation,disabled,submit,already}){
  const [reason,setReason]=useState(""),[confirmed,setConfirmed]=useState(false);
  const same=detail.source.investigation_id===investigation.investigation_id;
  const compatible=detail.source.dataset.kind===investigation.dataset.kind;
  if(same||!compatible||already)return <p className="muted">{same?"別の調査を選択すると参照登録できます。":!compatible?"データ種別が異なるため、参考利用登録はできません。":"この版はすでにこの調査に参照登録されています。"}</p>
  return <form className="imp-card" onSubmit={e=>{e.preventDefault();if(confirmed)submit(reason)}}><h3>現在の調査に教訓を引き継ぐ</h3>
    <TextField label="参考利用の目的" area value={reason} onChange={setReason} disabled={disabled}/>
    <label className="imp-check"><input type="checkbox" aria-label="参考利用の条件を確認" checked={confirmed} disabled={disabled} onChange={e=>setConfirmed(e.target.checked)}/>この調査で再検証する。過去事例を現在の検証証拠・改善実績として使わない。</label>
    <button disabled={disabled||!confirmed||!reason.trim()}>この調査に参考事例を登録</button></form>
}
function CaseDetail({detail,projectId,investigation,refs,disabled,change,attach}){
  const [editing,setEditing]=useState(false);
  const v=detail.current_version,c=v.content;
  const own=detail.source.project_id===projectId;
  return <div className="knowledge-case"><div className="imp-card">
    <small>{statuses[detail.status]} · 現行版 {short(v.version_id)} · 合成例 / 参考専用</small>
    <h3>{c.title}</h3><p>{c.tags.join(" / ")}</p><p><b>再利用の手順：</b>{c.guidance}</p><p><b>適用条件：</b>{c.applicability}</p>
    {own&&<button disabled={disabled} onClick={()=>setEditing(x=>!x)}>{editing?"修正を取り消す":"新しい知識版を作る"}</button>}
    {editing&&own&&<ContentForm initial={c} disabled={disabled} label="修正版を保存（再レビュー）" submit={content=>change({kind:"revise",content})}/>}
  </div><SourceFacts source={detail.source}/>
    {own&&!editing&&["draft","approved"].includes(detail.status)&&<ReviewCase key={detail.revision} detail={detail} disabled={disabled} submit={change}/>}
    {detail.status==="approved"&&!editing&&<ReuseCase key={v.version_id} detail={detail} investigation={investigation} disabled={disabled} submit={attach} already={refs.some(x=>x.record.version_id===v.version_id)}/>}
    <details className="imp-card"><summary>版とレビューの履歴</summary>{detail.events.map(e=><div className="knowledge-evidence" key={e.event_id}><small>#{e.revision} · {new Date(e.created_at).toLocaleString()}</small><p>{e.version?"ドラフト版 "+short(e.version.version_id)+" · "+e.version.content.title:({approve:"参考利用承認",reject:"却下",withdraw:"承認取消"})[e.action.decision]+" — "+e.action.reason}</p></div>)}</details>
  </div>
}
function References({refs}){
  return <div className="knowledge-refs">{refs.length===0?<p className="muted">参照登録された改善事例はありません。</p>:refs.map(({record:r,current_approval:current})=><div className="knowledge-evidence" key={r.reference_id}><small>{current?"現行の参考利用承認済み版":"過去の参照・現行承認なし（再利用不可）"} · {short(r.version_id)}</small><b>{r.content.title}</b><p>利用目的：{r.reason}</p><p>教訓：{r.lesson}</p><p>適用条件：{r.content.applicability}</p><p>次の確認：{r.next_check}</p><small>元調査 {short(r.source_investigation_id)} / 元改善 {short(r.source_improvement_id)} / {r.target_met?"合成観測目標達成":"合成観測目標未達"} · 参考専用</small></div>)}</div>
}
export function KnowledgeReferences({projectId,investigationId,api}){
  const [refs,setRefs]=useState([]),[error,setError]=useState("");
  useEffect(()=>{let active=true;api("/"+projectId+"/investigations/"+investigationId+"/knowledge").then(x=>{if(active)setRefs(x)}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[projectId,investigationId]);
  return <details className="inv-block"><summary><b>過去事例への参考リンク（{refs.length}件）</b></summary>{error?<p role="alert">{error}</p>:<References refs={refs}/>}<p className="muted">参考リンクは現在の仮説検証の証拠とは別管理です。</p></details>
}
export default function KnowledgeStudio({projectId,investigation,proposals,api,busy,disabled}){
  const base="/"+projectId+"/knowledge",target="/"+projectId+"/investigations/"+investigation.investigation_id+"/knowledge";
  const [query,setQuery]=useState(""),[scope,setScope]=useState("approved"),[rows,setRows]=useState([]),[selected,setSelected]=useState(null),[refs,setRefs]=useState([]),[error,setError]=useState(""),[ready,setReady]=useState(false);
  async function getRows(q,s){return api(base+"?q="+encodeURIComponent(q)+"&scope="+s)}
  useEffect(()=>{let active=true;Promise.all([getRows("","approved"),api(target)]).then(([list,r])=>{if(active){setRows(list);setRefs(r)}}).catch(e=>{if(active)setError(e.message)}).finally(()=>{if(active)setReady(true)});return()=>{active=false}},[base,target]);
  function search(s=scope,q=query){busy(async()=>{setScope(s);setRows(await getRows(q,s));setSelected(null);setRefs(await api(target));setError("")})}
  function open(kid){busy(async()=>{setSelected(await api(base+"/"+kid))})}
  async function update(d,s=scope,q=query){setSelected(d);setRows(await getRows(q,s))}
  function onCreated(d){setScope("own");setQuery("");setSelected(d);getRows("","own").then(setRows).catch(e=>setError(e.message))}
  function change(action){busy(async()=>{const d=await api(base+"/"+selected.case_id+"/events",{command_id:makeId(),expected_revision:selected.revision,action});await update(d);setRefs(await api(target))})}
  function attach(reason){busy(async()=>{const v=selected.current_version;setRefs(await api(target,{command_id:makeId(),case_id:selected.case_id,version_id:v.version_id,version_sha256:v.version_sha256,reason,synthetic_acknowledged:true}))})}
  return <div className="knowledge-studio"><div className="inv-heading"><h2>改善知識ライブラリ</h2><p className="muted">レビューした改善事例・失敗の教訓を別の調査に参考として引き継ぐ。ローカル合成データ専用。実行権限や業務標準の承認ではありません。</p></div>
    <DraftFromPDCA projectId={projectId} investigation={investigation} proposals={proposals} api={api} busy={busy} disabled={disabled||!ready} onCreated={onCreated}/>
    {error&&<p role="alert">{error}</p>}
    <div className="imp-card"><h3>改善事例を検索</h3><div className="iteration-buttons"><button disabled={disabled||!ready} onClick={()=>search("approved")}>承認済み事例を検索</button><button disabled={disabled||!ready} onClick={()=>search("own")}>このプロジェクトのレビュー管理</button></div>
      <form onSubmit={e=>{e.preventDefault();search()}}><label className="inv-label">キーワード<input aria-label="改善知識の検索語" value={query} maxLength={200} disabled={disabled} placeholder="例：段取り 目標未達" onChange={e=>setQuery(e.target.value)}/></label><button disabled={disabled||!ready}>絞り込み検索</button></form>
      <small>{scope==="approved"?"現在承認済みのローカル共有事例":"このプロジェクトの全レビュー状態"} · {rows.length}件 · キーワード一致</small>
      {rows.map(r=><button className={"history-item "+(selected?.case_id===r.case_id?"chosen":"")} key={r.case_id} disabled={disabled} onClick={()=>open(r.case_id)}><b>{r.title}</b><small>{statuses[r.status]} · {r.target_met?"合成観測目標達成":"合成観測目標未達"} · {r.tags.join(" / ")}</small></button>)}
    </div>
    {selected&&<CaseDetail key={selected.case_id+selected.revision} detail={selected} projectId={projectId} investigation={investigation} refs={refs} disabled={disabled} change={change} attach={attach}/>}
    <div className="imp-card"><h3>この調査が参照する事例</h3><References refs={refs}/></div>
  </div>
}
