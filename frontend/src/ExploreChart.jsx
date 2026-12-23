import React from "react";

const colors=["#167e80","#386ba1","#b86b2b","#8358a0","#3b8750","#9c4657","#64748b","#9a7a23"];
const W=800,H=340,L=70,R=26,T=26,B=74;
const PW=W-L-R,PH=H-T-B;
const num=v=>v==null?"—":new Intl.NumberFormat("ja-JP",{maximumFractionDigits:2}).format(v);
function scale(min,max,start,end){
  if(min===max){const padding=Math.max(1,Math.abs(min)*.05);min-=padding;max+=padding;}
  const value=x=>start+(x-min)/(max-min)*(end-start);
  return {value,ticks:Array.from({length:5},(_,i)=>min+(max-min)*i/4)};
}
function Grid({sy}){
  return <>{sy.ticks.map((tick,i)=><g key={i}><line x1={L} y1={sy.value(tick)} x2={W-R} y2={sy.value(tick)} stroke="#dce4ee"/><text x={L-8} y={sy.value(tick)+4} textAnchor="end" fontSize="11" fill="#486174">{num(tick)}</text></g>)}</>;
}
export default function ExploreChart({result,spec,xLabel,yLabel}){
  const points=result.values;
  if(!points.length)return <p className="explore-notice">条件に一致するデータがありません。</p>;
  const scatter=result.kind==="scatter";
  const series=[...new Set(points.map(p=>p.series))];
  const labels=scatter?[]:[...new Set(points.map(p=>p.label))];
  const visible=scatter?points:points.filter(p=>p.value!==null);
  if(!visible.length)return <p className="explore-notice">有効な測定値・分母がありません。</p>;
  if(series.length>8||labels.length>32||(!scatter&&points.length>96))return <p className="explore-notice">系列または集計区分が多いため、グラフは非表示です。フィルターで絞るか、下の数値表をご確認ください。</p>;
  const color=s=>colors[series.indexOf(s)%colors.length];
  const ys=visible.map(p=>scatter?p.y:p.value);
  const bar=spec.kind==="bar";
  const sy=scale(Math.min(...ys,...(bar?[0]:[])),Math.max(...ys,...(bar?[0]:[])),H-B,T);
  const step=labels.length?PW/labels.length:1;
  const at=i=>L+(i+.5)*step;
  const sx=scatter?scale(Math.min(...points.map(p=>p.x)),Math.max(...points.map(p=>p.x)),L,W-R):null;
  const lookup=new Map(points.map(p=>[JSON.stringify([p.label,p.series]),p]));
  return <div className="explore-chart">
    <div className="explore-legend">{series.map(s=><span key={s}><i style={{background:color(s)}}/>{s}</span>)}</div>
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={xLabel+" と "+yLabel+" の"+(scatter?"散布図":bar?"棒グラフ":"折れ線グラフ")} className="explore-svg">
      <title>{xLabel} × {yLabel}</title>
      <Grid sy={sy}/>
      <line x1={L} y1={T} x2={L} y2={H-B} stroke="#7891a4"/>
      <line x1={L} y1={H-B} x2={W-R} y2={H-B} stroke="#7891a4"/>
      {scatter?<>{sx.ticks.map((tick,i)=><g key={i}><line x1={sx.value(tick)} x2={sx.value(tick)} y1={T} y2={H-B} stroke="#e6edf3"/><text x={sx.value(tick)} y={H-B+17} fontSize="11" textAnchor="middle" fill="#486174">{num(tick)}</text></g>)}{points.map((p,i)=><circle key={i} cx={sx.value(p.x)} cy={sy.value(p.y)} r={3.5} fill={color(p.series)} opacity=".68"><title>{p.series}: {num(p.x)}, {num(p.y)}</title></circle>)}</>:
       <>{labels.map((label,i)=><text key={label} x={at(i)} y={H-B+14} transform={labels.length>8?`rotate(-35 ${at(i)} ${H-B+14})`:undefined} textAnchor={labels.length>8?"end":"middle"} fontSize="10" fill="#486174">{label.length>15?label.slice(0,14)+"…":label}<title>{label}</title></text>)}
        {bar?<>{visible.map((p,i)=>{
          const width=step*.8/series.length, x=at(labels.indexOf(p.label))-step*.4+series.indexOf(p.series)*width;
          const zero=sy.value(0),y=sy.value(p.value);
          return <rect key={i} x={x} y={Math.min(zero,y)} width={Math.max(.8,width-1)} height={Math.abs(zero-y)} fill={color(p.series)}><title>{p.label} / {p.series}: {num(p.value)}</title></rect>;
        })}</>:series.map(s=>{
          // 欠測区間をつながない。存在する値だけを折れ線・点にする。
          let path="",previous=false;
          const plotted=[];
          labels.forEach((label,i)=>{
            const p=lookup.get(JSON.stringify([label,s]));
            if(!p||p.value===null){previous=false;return}
            const x=at(i),y=sy.value(p.value);
            path+=(previous?" L":" M")+x+" "+y;previous=true;
            plotted.push(<circle key={label} cx={x} cy={y} r="3.5" fill={color(s)}><title>{label} / {s}: {num(p.value)}</title></circle>);
          });
          return <g key={s}><path d={path.trim()} fill="none" stroke={color(s)} strokeWidth="2"/>{plotted}</g>;
        })}</>}
      <text x={(L+W-R)/2} y={H-5} textAnchor="middle" fontSize="12" fill="#172a3b">{xLabel}</text>
      <text x="12" y={T-10} fontSize="11" fill="#172a3b">{yLabel}</text>
    </svg>
  </div>;
}
