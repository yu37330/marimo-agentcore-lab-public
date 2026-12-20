from copy import deepcopy
import json
from pathlib import Path
import pytest
from examples.measurement_fixture import fixture_bytes
from examples.measurement_engine import research_measurements
from examples.lens_revision_engine import focus_for_request,revise_report
from scripts.lens_revision_lab import prepare,verify_input,source_for,cell_body,same_code

def test_focus_preserves_evidence():
    original=research_measurements(fixture_bytes())
    before=deepcopy(original)
    report=revise_report(original,focus_for_request("設備Aの不良率推移を表示して"))
    assert original==before
    assert report["focus"]=="A" and len(report["quality_trend"])==15
    assert len(report["breakdown"])==1
    assert report["breakdown"][0]["current_defective"]==53
    assert report["candidate_count"]==original["candidate_count"]

def test_only_fixed_requests():
    for note in ("設備Zの不良率推移を表示して","設備Aの不良率推移を表示して; print(1)",""):
        with pytest.raises(ValueError):
            focus_for_request(note)

def test_workspace_verified_and_no_overwrite(tmp_path):
    work=prepare(tmp_path/"live")
    verify_input(work)
    assert (work/"measurements.json").read_bytes()==fixture_bytes()
    old=cell_body(source_for(work))
    new=cell_body(source_for(work,"A"))
    assert not same_code(old,new)
    assert same_code(old.replace("focus_equipment = None","focus_equipment = 'A'"),new)
    with pytest.raises(FileExistsError):prepare(work)
    (work/"measurement_engine.py").write_text("modified",encoding="utf-8")
    with pytest.raises(ValueError,match="Helper changed"):verify_input(work)

def test_unrelated_parent_rejected(tmp_path):
    parent=tmp_path/"parent";parent.mkdir()
    (parent/"measurements.json").write_bytes(b"not fixture")
    with pytest.raises(ValueError,match="fixed synthetic"):prepare(tmp_path/"work",parent)
    assert not (tmp_path/"work").exists()


def test_stale_selection_is_not_edited(tmp_path,monkeypatch):
    import scripts.lens_revision_lab as lab
    work=prepare(tmp_path/"work")
    class Pair:
        def __init__(self):self.work=work
        def execute(self,*args):raise AssertionError("Must not edit")
    state={"identity":"test","revision":3,"request":{"id":"selection-a","channel":"selection"},
        "selection":{"id":"selection-a","note":"設備Aの不良率推移を表示して"},
        "cells":[{"id":"vblA","code":cell_body(source_for(work)),"status":"idle","code_hash":"current","captured_hash":"old"}]}
    monkeypatch.setattr(lab,"read_request",lambda *a,**k:state)
    with pytest.raises(ValueError,match="stale"):lab.apply_revision(Pair())
    state["cells"][0]["captured_hash"]=None
    with pytest.raises(ValueError,match="captured code hash"):lab.apply_revision(Pair())
    state["selection"]["id"]="other"
    with pytest.raises(ValueError,match="matching selected target"):lab.apply_revision(Pair())
    assert not (work/"revision.json").exists()
