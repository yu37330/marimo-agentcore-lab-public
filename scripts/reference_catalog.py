"""外部参考資料・設計資産をローカルで検索する。実行やネットワークアクセスはしない。"""
import argparse
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
CATALOGS=("references","analysis","visualization","templates","skills")
PRIORITY={"S":0,"A":1,"B":2}
STATUSES={"reference_only","local_synthetic_tested","local_mock","experimental","proposal","local_guidance","official_guidance"}
COMMON={"id","title","status","priority","tags","description","requires","limitations","execution_allowed"}

def normalize(value):
    return unicodedata.normalize("NFKC",value).casefold()

def load_catalogs(root=ROOT):
    rows=[]
    seen=set()
    for catalog in CATALOGS:
        data=json.loads((root/"catalogs"/catalog/"index.json").read_text(encoding="utf-8"))
        if data["schema_version"]!=1 or data["catalog"]!=catalog or not isinstance(data["entries"],list):
            raise ValueError("Invalid catalog document")
        for entry in data["entries"]:
            if not COMMON<=entry.keys() or not re.fullmatch(r"[a-z][a-z0-9-]+",entry["id"]) or entry["id"] in seen:
                raise ValueError("Missing fields or duplicate/invalid ID")
            if entry["status"] not in STATUSES or entry["priority"] not in PRIORITY or entry["execution_allowed"] is not False:
                raise ValueError("Catalog entries are advisory only")
            if not isinstance(entry["tags"],list) or not all(isinstance(t,str) and t for t in entry["tags"]):
                raise ValueError("Invalid tags")
            if catalog=="references":
                if entry["status"]!="reference_only" or entry["compatibility"]!="not_tested":
                    raise ValueError("Unverified external reference cannot be promoted by this catalog")
                for key in ("url","evidence_url"):
                    url=urlsplit(entry[key])
                    if url.scheme!="https" or not url.hostname or url.username or url.password:
                        raise ValueError("Invalid reference URL")
                if not entry["source_scope"] or not entry["checked_on"] or not entry["license"]["status"]:
                    raise ValueError("Missing reference provenance")
            else:
                for path in entry["paths"]:
                    target=(root/path).resolve()
                    if not target.is_relative_to(root.resolve()) or not target.is_file():
                        raise ValueError(f"Missing or out-of-tree internal reference: {path}")
            seen.add(entry["id"])
            rows.append({**entry,"catalog":catalog})
    ids={r["id"] for r in rows if r["catalog"]=="references"}
    for row in rows:
        if not set(row.get("references",[]))<=ids:
            raise ValueError("Unknown reference ID")
    return rows

def search(rows,query,catalog="all",limit=15):
    terms=normalize(query).split()
    if not terms or not 1<=limit<=100:
        raise ValueError("Nonempty query and limit 1..100 required")
    matches=[]
    for r in rows:
        if catalog!="all" and r["catalog"]!=catalog:
            continue
        haystack=normalize(" ".join([r["id"],r["title"],*r["tags"],r["description"],r.get("application","")]))
        if all(t in haystack for t in terms):
            matches.append(r)
    return sorted(matches,key=lambda r:(PRIORITY[r["priority"]],r["catalog"],r["id"]))[:limit]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("validate")
    p=sub.add_parser("search")
    p.add_argument("--query",required=True)
    p.add_argument("--catalog",choices=("all",*CATALOGS),default="all")
    p.add_argument("--limit",type=int,default=15)
    p=sub.add_parser("show")
    p.add_argument("id")
    args=parser.parse_args()
    rows=load_catalogs()
    if args.command=="validate":
        output={"schema_version":1,"execution_allowed":False,"counts":{k:sum(r["catalog"]==k for r in rows) for k in CATALOGS}}
    elif args.command=="search":
        output=[{k:r[k] for k in ("id","catalog","title","priority","status","description","execution_allowed")} for r in search(rows,args.query,args.catalog,args.limit)]
    else:
        output=next((r for r in rows if r["id"]==args.id),None)
        if output is None:parser.error("Unknown catalog ID")
    print(json.dumps(output,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
