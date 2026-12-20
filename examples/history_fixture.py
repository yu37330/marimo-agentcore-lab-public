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
