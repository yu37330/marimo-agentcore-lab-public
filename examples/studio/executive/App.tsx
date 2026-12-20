/// <reference path="./marimo-studio.d.ts" />
import { useMarimoValue } from "./lib/use-marimo-value.ts";

type Row = { equipment: string; plan: number; actual: number; loss: number };
type Report = { planned: number; actual: number; attainment_pct: number; filtered_rows: number; breakdown: Row[] };
const n = (v: number) => v.toLocaleString("ja-JP");
const pct = (v: number) => v.toFixed(1) + "%";

export const App = () => {
  const {hostRef, value: report, error} = useMarimoValue<Report>("report");
  const rows = report?.breakdown ?? [];
  const ranked = [...rows].sort((a,b) => b.loss-a.loss);
  const totalLoss = (report?.planned ?? 0) - (report?.actual ?? 0);
  const selectedLoss = rows.reduce((s,r)=>s+r.loss,0);
  const max = Math.max(1,...rows.map(r=>r.loss));
  const top = ranked[0];
  return <main className="page">
    <span ref={hostRef} hidden mo-value="report" />
    <header className="hero"><div><p className="eyebrow">SMART FACTORY / PRODUCTION REVIEW</p><h1>生産未達の状況をつかむ</h1><p className="subtitle">工場長向け予実レビュー · 合成データ / 設備別</p></div><span className="tag">Prepared export</span></header>
    {error && <p role="alert" className="error">{error.message}</p>}
    {!report ? <p className="loading">Notebookの計算結果を読み込み中…</p> : <>
    <section aria-label="全体KPI" className="kpis">
      <div className="kpi primary"><small>全体の計画達成率</small><strong data-testid="attainment">{pct(report.attainment_pct)}</strong><div className="progress"><i style={{width:Math.min(100,report.attainment_pct)+"%"}}/></div><small>計画100%に対する実績</small></div>
      <div className="kpi"><small>計画数量</small><strong>{n(report.planned)}<em> 個</em></strong><small>全対象データ</small></div>
      <div className="kpi"><small>実績数量</small><strong>{n(report.actual)}<em> 個</em></strong><small>全対象データ</small></div>
      <div className="kpi loss"><small>生産未達数</small><strong>{n(totalLoss)}<em> 個</em></strong><small>計画 − 実績</small></div>
    </section>
    <section className="filter"><div><h2>調査対象を絞り込む</h2><p>1行あたりの未達数を指定。選択後の集計を更新します。</p></div><div className="control"><marimo-cell name="cell-3" /></div></section>
    <section className="analysis">
      <div className="panel ranking"><div className="panel-head"><div><p className="eyebrow">01 / PRIORITY</p><h2>設備別 未達ランキング</h2></div><span className="unit">単位：個</span></div>
        <div className="bars">{ranked.length===0?<p>条件に一致するデータがありません。</p>:ranked.map((r,i)=><div className="bar-row" key={r.equipment}><div className="rank">{String(i+1).padStart(2,"0")}</div><b>設備{r.equipment}</b><div className="track"><i className={i===0?"first":""} style={{width:(100*r.loss/max)+"%"}}/></div><strong>{n(r.loss)}</strong></div>)}</div>
        <div className="legend"><i/> 調査対象の未達数（大きい順）</div>
      </div>
      <div className="panel insight"><p className="eyebrow">02 / OBSERVATION</p><h2>調査の手掛かり</h2><p className="hero-number" data-testid="selected-loss">{n(selectedLoss)}<em> 個</em></p><p className="muted">絞り込み後の未達合計 / 全体 {n(totalLoss)} 個</p><div className="progress subset"><i style={{width:(totalLoss>0?Math.min(100,selectedLoss/totalLoss*100):0)+"%"}}/></div><div className="note">{top?<><b>優先確認：設備{top.equipment}</b><p>抽出対象の未達数は {n(top.loss)} 個（{pct(selectedLoss>0?100*top.loss/selectedLoss:0)}）。稼働実績・投入・歩留まりの内訳を現場データで確認してください。</p></>:<p>抽出対象がありません。</p>}</div><p className="caution">未達数は観測値です。原因や対策効果を断定するものではありません。</p></div>
    </section>
    <section className="panel detail"><div className="panel-head"><div><p className="eyebrow">03 / DETAIL</p><h2>設備別 予実明細</h2></div><span className="unit" data-testid="filtered-rows">{report.filtered_rows} 件の入力行</span></div><div className="scroll"><table><thead><tr><th>設備</th><th>計画</th><th>実績</th><th>未達</th><th>達成率</th></tr></thead><tbody>{ranked.map(r=><tr key={r.equipment}><td>設備{r.equipment}</td><td>{n(r.plan)}</td><td>{n(r.actual)}</td><td className="loss-number">{n(r.loss)}</td><td>{r.plan>0?pct(100*r.actual/r.plan):"—"}</td></tr>)}</tbody></table></div><p className="muted">明細とランキングは絞り込み後の集計です。上段のKPIは全体値を維持します。</p></section>
    </>}
    <footer>marimo Studio · 共通Notebookから生成した別ビュー · Python不要の保存済み状態 0 / 20 / 40 個</footer>
  </main>;
};
