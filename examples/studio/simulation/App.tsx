/// <reference path="./marimo-studio.d.ts" />
import { useMarimoValue } from "./lib/use-marimo-value.ts";

type Row = { group:string; plan:number; actual:number; recovered:number; projected:number; remaining_positive_gap:number };
type Report = {model:string; mock_only:boolean; dimension:string; recovery_pct:number; planned:number; actual:number; baseline_attainment_pct:number; recoverable_gap:number; recovered:number; projected:number; projected_attainment_pct:number; remaining_positive_gap:number; breakdown:Row[] };
const fmt = (v:number) => v.toLocaleString("ja-JP");
const pc = (v:number) => v.toFixed(1)+"%";
const dimensionNames: Record<string,string>={equipment:"設備",product:"品番",lane:"レーン"};
export const App = () => {
  const {hostRef,value:report,error}=useMarimoValue<Report>("report");
  const max = Math.max(1, ...((report?.breakdown??[]).map(r=>Math.max(r.plan,r.projected))));
  return <main className="page">
    <span ref={hostRef} hidden mo-value="report"/>
    <header className="hero"><div><p className="eyebrow">FACTORY AI STUDIO / SIMULATION LAB</p><h1>生産改善の What-if 実験</h1><p>観測した生産未達を一定割合回復する仮想モデル</p></div><span className="tag">MOCK / 合成データ</span></header>
    <div className="notice"><b>実工程の予測ではありません。</b> 設備停止・歩留まり・工程間依存はモデル化せず、各行の正の未達だけを回復させる仮定です。将来は検証済みシミュレーターに差し替えます。</div>
    {error&&<p role="alert">{error.message}</p>}
    {!report?<div className="panel">計算結果を読み込み中…</div>:<>
      <section className="panel controls"><div><p className="eyebrow">01 / SCENARIO</p><h2>生産未達の回復率</h2><p>事前計算済みの条件を選んで比較できます。</p></div><div><div className="recovery" data-testid="recovery">{report.recovery_pct}%</div><marimo-cell name="cell-3"/></div></section>
      <section className="kpis">
        <div className="kpi"><small>現状の生産数</small><strong data-testid="baseline">{fmt(report.actual)}<em> 個</em></strong><small>達成率 {pc(report.baseline_attainment_pct)}</small></div>
        <div className="kpi good"><small>改善後の仮想生産数</small><strong data-testid="projected">{fmt(report.projected)}<em> 個</em></strong><small data-testid="attainment">達成率 {pc(report.projected_attainment_pct)}</small></div>
        <div className="kpi good"><small>回復する生産数</small><strong data-testid="recovered">+{fmt(report.recovered)}<em> 個</em></strong><small>各行で四捨五入</small></div>
        <div className="kpi"><small>残る正の未達数</small><strong data-testid="remaining">{fmt(report.remaining_positive_gap)}<em> 個</em></strong><small>回復対象 {fmt(report.recoverable_gap)} 個</small></div>
      </section>
      <section className="panel"><div className="section-head"><div><p className="eyebrow">02 / COMPARISON</p><h2>{dimensionNames[report.dimension]}別　現状と改善後</h2></div><div className="legend"><span><i className="base"/>現状</span><span><i className="after"/>改善後</span></div></div>
      {report.breakdown.map(row=><div className="comparison" key={row.group}><b>{row.group}</b><div><div className="barline"><div className="track"><i className="base" style={{width:100*row.actual/max+"%"}}/></div><span>{fmt(row.actual)}</span></div><div className="barline"><div className="track"><i className="after" style={{width:100*row.projected/max+"%"}}/></div><span>{fmt(row.projected)}</span></div></div><div className="delta">+{fmt(row.recovered)}</div></div>)}
      </section>
      <section className="panel"><p className="eyebrow">03 / DETAIL</p><h2>計算明細</h2><div className="scroll"><table><thead><tr><th>グループ</th><th>計画</th><th>現状</th><th>回復</th><th>改善後</th><th>残る未達</th></tr></thead><tbody>{report.breakdown.map(row=><tr key={row.group}><td>{row.group}</td><td>{fmt(row.plan)}</td><td>{fmt(row.actual)}</td><td>+{fmt(row.recovered)}</td><td>{fmt(row.projected)}</td><td>{fmt(row.remaining_positive_gap)}</td></tr>)}</tbody></table></div></section>
    </>}
    <footer>marimo / Studio Prepared export · {report?.model??"mock engine"} · 表示中にPythonやLLMは起動しません</footer>
  </main>;
};
