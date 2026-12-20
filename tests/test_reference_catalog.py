from pathlib import Path
import json
import shutil
import pytest
from scripts.reference_catalog import ROOT,CATALOGS,load_catalogs,search

def test_catalog_has_references_and_advisory_only():
    rows=load_catalogs()
    assert {r["catalog"] for r in rows}==set(CATALOGS)
    assert len(rows)==len({r["id"] for r in rows})
    assert all(r["execution_allowed"] is False for r in rows)
    assert all(r["compatibility"]=="not_tested" for r in rows if r["catalog"]=="references")
    assert {"ref-exasol-process","ref-case-dnb","ref-studio-occupancy","ref-case-acto"}<={r["id"] for r in rows}
    assert not any("pending" in r["id"] for r in rows)

def test_search_scopes_and_priority():
    rows=load_catalogs()
    found=search(rows,"遅延","references")
    assert "ref-exasol-process" in {r["id"] for r in found}
    assert all(r["catalog"]=="references" for r in found)
    assert found[0]["priority"]=="S"
    assert search(rows,"PCA","analysis")[0]["id"]=="ana-pca"
    assert search(rows,"graph impossible term")==[]
    with pytest.raises(ValueError):search(rows," ")

def test_invalid_external_promotion_rejected(tmp_path):
    # 元のカタログは変更しない。外部参照の実行許可を拒否する。
    shutil.copytree(ROOT/"catalogs",tmp_path/"catalogs")
    p=tmp_path/"catalogs/references/index.json"
    data=json.loads(p.read_text(encoding="utf-8"))
    data["entries"][0]["execution_allowed"]=True
    p.write_text(json.dumps(data),encoding="utf-8")
    with pytest.raises(ValueError,match="advisory"):load_catalogs(tmp_path)
