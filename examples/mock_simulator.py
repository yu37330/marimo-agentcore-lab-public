"""差し替え可能な合成データ専用の計算エンジン。実工程モデルではない。"""
import csv
import io
from collections import defaultdict
from datetime import date

ENGINE_ID = "mock-shortfall-recovery-v1"
DIMENSIONS = ("equipment", "product", "lane")

def load_history_rows(data: bytes) -> list[dict]:
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    required = {*DIMENSIONS, "plan", "actual"}
    if not required.issubset(reader.fieldnames or []):
        raise ValueError("Missing production columns")
    rows = []
    for raw in reader:
        if len(rows) >= 10_000:
            raise ValueError("Demo row limit exceeded")
        row = {dim: str(raw[dim] or "").strip() for dim in DIMENSIONS}
        row.update(plan=int(raw["plan"]), actual=int(raw["actual"]))
        if any(not row[dim] for dim in DIMENSIONS) or min(row["plan"], row["actual"]) < 0:
            raise ValueError("Invalid production row")
        if "date" in reader.fieldnames:
            day = raw.get("date") or ""
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError("Invalid ISO date")
            row["date"] = day
        rows.append(row)
    if not rows:
        raise ValueError("Empty production snapshot")
    return rows

def load_rows(data: bytes) -> list[dict]:
    # 既存の予実分析・探索・シミュレーターは当日分だけを使用する。
    rows=load_history_rows(data)
    if "date" in rows[0]:
        latest=max(r["date"] for r in rows)
        rows=[{k:v for k,v in r.items() if k!="date"} for r in rows if r["date"]==latest]
    if sum(r["plan"] for r in rows)<=0:
        raise ValueError("Positive total plan is required")
    return rows

def describe(rows: list[dict], dimension: str) -> dict:
    if dimension not in DIMENSIONS:
        raise ValueError("Unsupported grouping")
    grouped = defaultdict(lambda: {"plan": 0, "actual": 0, "positive_gap": 0, "rows": 0})
    for row in rows:
        g = grouped[row[dimension]]
        g["plan"] += row["plan"]
        g["actual"] += row["actual"]
        g["positive_gap"] += max(0, row["plan"]-row["actual"])
        g["rows"] += 1
    breakdown = [{"group": k, **v, "net_gap":v["plan"]-v["actual"]} for k,v in grouped.items()]
    breakdown.sort(key=lambda x:(-x["positive_gap"],x["group"]))
    planned = sum(r["plan"] for r in rows)
    actual = sum(r["actual"] for r in rows)
    return {
        "planned":planned, "actual":actual, "net_gap":planned-actual,
        "recoverable_gap":sum(r["positive_gap"] for r in breakdown),
        "attainment_pct":round(100*actual/planned,2),
        "row_count":len(rows), "group_count":len(breakdown), "breakdown":breakdown,
    }

def levels_for(requested: int) -> list[int]:
    if type(requested) is not int or not 0 <= requested <= 100:
        raise ValueError("Recovery must be an integer from 0 to 100")
    return sorted({0,25,50,75,100,requested})

def simulate(rows: list[dict], dimension: str, recovery_pct: int) -> dict:
    """行別の正の未達だけを一定率回復すると仮定。丸めは整数の四捨五入。"""
    levels_for(recovery_pct)
    baseline = describe(rows, dimension)
    gains = defaultdict(int)
    for row in rows:
        gap = max(0, row["plan"]-row["actual"])
        gains[row[dimension]] += (gap*recovery_pct+50)//100
    breakdown = [
        {"group":g["group"],"plan":g["plan"],"actual":g["actual"],
         "recovered":gains[g["group"]],"projected":g["actual"]+gains[g["group"]],
         "remaining_positive_gap":g["positive_gap"]-gains[g["group"]]}
        for g in baseline["breakdown"]
    ]
    recovered = sum(r["recovered"] for r in breakdown)
    projected = baseline["actual"]+recovered
    return {
        "model":ENGINE_ID, "mock_only":True, "dimension":dimension,
        "recovery_pct":recovery_pct, "planned":baseline["planned"],
        "actual":baseline["actual"], "baseline_attainment_pct":baseline["attainment_pct"],
        "recoverable_gap":baseline["recoverable_gap"],"recovered":recovered,
        "projected":projected,"projected_attainment_pct":round(100*projected/baseline["planned"],2),
        "remaining_positive_gap":baseline["recoverable_gap"]-recovered,
        "breakdown":breakdown,
    }
