from scripts.reference_catalog import CATALOGS,load_catalogs,search

def test_planning_catalog_routes_and_advisory_status():
    rows=load_catalogs()
    selected=search(rows,"生産計画",limit=100)
    # 既存の参考例も検索対象に残す。今回の30件を独立して検証する。
    added={r["id"] for r in rows if "-planning-" in r["id"]}
    assert len(added)==30
    assert added<={r["id"] for r in selected}
    assert "ref-studio-optimization" in {r["id"] for r in selected}
    selected=[r for r in selected if r["id"] in added]
    by_id={r["id"]:r for r in selected}
    assert {r["catalog"] for r in selected}==set(CATALOGS)
    assert all(r["execution_allowed"] is False for r in selected)
    assert all(r["status"]=="proposal" for r in selected if r["catalog"] in ("analysis","visualization","templates"))
    for suffix in ("resource-gantt","plan-actual","order-tracking","capacity","inventory","scenario","delivery-risk"):
        assert "tpl-planning-"+suffix in by_id
    assert "ref-planning-plotly-timeline" in {r["id"] for r in search(rows,"ガントチャート","references",100)}
    assert "ref-planning-svar-gantt" in by_id
    assert "PRO" in by_id["ref-planning-svar-gantt"]["license"]["name"]
    assert "Enterprise/Cloud" in by_id["ref-planning-frepple-editor"]["source_scope"]
    assert "Enterprise/Cloud" in by_id["ref-planning-frepple-editor"]["license"]["note"]
    assert "ana-planning-scenario-risk" in {r["id"] for r in search(rows,"モンテカルロ","analysis",100)}

def test_planning_catalog_reference_ids_and_guidance():
    rows=load_catalogs()
    by_id={r["id"]:r for r in rows}
    selected=search(rows,"生産計画",limit=100)
    for entry in selected:
        for ref_id in entry.get("references",[]):
            assert by_id[ref_id]["catalog"]=="references"
            assert by_id[ref_id]["compatibility"]=="not_tested"
    skill=by_id["skill-factory-planning-visualization"]
    assert skill["status"]=="local_guidance"
    assert "catalogs/planning.md" in skill["paths"]
