"""説明用の決定論的な合成履歴。実際の工場データではない。"""
import csv
import io
from datetime import date, timedelta
from examples.mock_simulator import load_rows

AS_OF = date(2026, 12, 19)
HISTORY_DAYS = 14
BASE_RATE = {"A":5, "B":8, "C":7, "D":8}
OFFSETS = (-1, 0, 1, -1, 1, 0, 0)

def make_history(sample: bytes) -> bytes:
    rows = load_rows(sample)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=["date","equipment","product","lane","plan","actual"], lineterminator="\n")
    writer.writeheader()
    for offset in range(HISTORY_DAYS, 0, -1):
        day = (AS_OF - timedelta(days=offset)).isoformat()
        for row in rows:
            rate = BASE_RATE.get(row["equipment"], 7) + OFFSETS[(HISTORY_DAYS-offset)%len(OFFSETS)]
            gap = (row["plan"]*rate+50)//100
            writer.writerow({"date":day, **{**row,"actual":row["plan"]-gap}})
    # 最終日は既存PoCの8行と完全に同じ数量にする。
    for row in rows:
        writer.writerow({"date":AS_OF.isoformat(), **row})
    return stream.getvalue().encode("utf-8")

def prefix_at(data: bytes, day: str) -> bytes:
    from examples.mock_simulator import load_history_rows
    rows=load_history_rows(data)
    if "date" not in rows[0] or not any(r["date"]==day for r in rows):
        raise ValueError("No dated synthetic observations")
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=["date","equipment","product","lane","plan","actual"],lineterminator="\n")
    writer.writeheader()
    writer.writerows(r for r in rows if r["date"]<=day)
    return stream.getvalue().encode("utf-8")

def extended_history(sample: bytes, followup: bytes) -> bytes:
    from examples.mock_simulator import load_history_rows
    base=make_history(sample)
    rows=load_history_rows(base)
    after=load_history_rows(followup)
    dates={r["date"] for r in after}
    keys=lambda rr: sorted((r["equipment"],r["product"],r["lane"],r["plan"]) for r in rr)
    if len(dates)!=1 or date.fromisoformat(next(iter(dates)))!=AS_OF+timedelta(days=1) or keys(after)!=keys([r for r in rows if r["date"]==AS_OF.isoformat()]):
        raise ValueError("Invalid fixed follow-up fixture")
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=["date","equipment","product","lane","plan","actual"],lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows+after)
    return stream.getvalue().encode("utf-8")

def known_dated_history(data: bytes, root) -> bool:
    from examples.mock_simulator import load_history_rows
    try:
        rows=load_history_rows(data)
        day=max(r["date"] for r in rows)
        sample=(root/"examples/sample.csv").read_bytes()
        followup=(root/"examples/improvement_followup.csv").read_bytes()
        return data==prefix_at(extended_history(sample,followup),day)
    except (ValueError,KeyError,FileNotFoundError):
        return False
