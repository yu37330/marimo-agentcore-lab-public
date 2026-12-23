"""調査テーマと追記イベント。承認済みの反復Notebook実行を原子的にclaimする。"""
from uuid import uuid4,uuid5
import logging
import os
import sys
from shared.project_library import ProjectLibrary,now
from shared.investigation_contracts import (
    Investigation,InvestigationCreate,InvestigationDetail,InvestigationEvent,EventRequest,
    Evidence,Note,Hypothesis,Analyze,AttachRun,AttachExploration,ProposeFromExploration,Assessment,Improvement,MAX_EVENTS,
    Propose,ReviseProposal,ReviewProposal,IterationRequest,IterationStart,IterationFinish,canonical_sha256)
from examples.investigation_engine import snapshot_context,execute
from examples.visual_exploration_engine import exploration_evidence
from examples.iteration_planner import propose,validate_method
from shared.iteration_recipe import iteration_recipe_digest
from shared.iteration_state import state_for,new_proposal

log=logging.getLogger(__name__)

class InvestigationConflict(ValueError):pass

def require_local(repo):
    if repo.store.bucket or os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN"):
        raise ValueError("Investigation is local synthetic-only")

def export_available():
    return (sys.platform.startswith("linux") and os.environ.get("FACTORY_ITERATION_EXPORT")=="1"
        and not os.environ.get("ARTIFACT_BUCKET") and not os.environ.get("AGENT_RUNTIME_ARN"))

def request_digest(request):
    return canonical_sha256(request.model_dump(mode="json"))

class InvestigationLibrary:
    def __init__(self,repo:ProjectLibrary):
        require_local(repo)
        self.repo=repo

    def key(self,pid,iid):return f"projects/{pid}/investigations/{iid}.json"
    def prefix(self,pid,iid):return f"projects/{pid}/investigation-events/{iid}/"

    def create(self,pid,request:InvestigationCreate):
        ctx,_=snapshot_context(self.repo,pid,request.source_analysis_id)
        case=Investigation(**request.model_dump(),investigation_id=uuid4(),project_id=pid,created_at=now(),dataset=ctx)
        self.repo._put(self.key(pid,case.investigation_id),case)
        return InvestigationDetail(investigation=case,revision=0,events=[],iteration_export_available=export_available())

    def list(self,pid):
        self.repo.project(pid)
        out=[]
        for k in self.repo.store.list_keys(f"projects/{pid}/investigations/"):
            item=self.repo._get(k,Investigation)
            if item.project_id!=pid or k!=self.key(pid,item.investigation_id):
                raise ValueError("Investigation identity mismatch")
            out.append(item)
        return sorted(out,key=lambda r:(r.created_at,str(r.investigation_id)),reverse=True)

    def detail(self,pid,iid):
        self.repo.project(pid)
        case=self.repo._get(self.key(pid,iid),Investigation)
        if case.project_id!=pid or case.investigation_id!=iid or case.dataset.source_analysis_id!=case.source_analysis_id:
            raise ValueError("Investigation identity mismatch")
        keys=self.repo.store.list_keys(self.prefix(pid,iid))
        if len(keys)>MAX_EVENTS:raise ValueError("Event budget exceeded")
        events=[];commands=set();ids=set()
        for seq,k in enumerate(keys,1):
            e=self.repo._get(k,InvestigationEvent)
            if (k!=self.prefix(pid,iid)+f"{seq:06d}.json" or e.revision!=seq or e.project_id!=pid or
                e.investigation_id!=iid or e.command_id in commands or e.event_id in ids or
                (e.evidence and e.evidence.data_sha256!=case.dataset.data_sha256) or
                (e.proposal and e.proposal.data_sha256!=case.dataset.data_sha256)):
                raise ValueError("Investigation event integrity mismatch")
            commands.add(e.command_id);ids.add(e.event_id);events.append(e)
        state_for(events)
        return InvestigationDetail(investigation=case,revision=len(events),events=events,iteration_export_available=export_available())

    def _is_replay(self,detail,request):
        prior=next((e for e in detail.events if e.command_id==request.command_id),None)
        if prior:
            if prior.request_sha256!=request_digest(request):raise InvestigationConflict("Command ID reused with different content")
            return True
        if detail.revision!=request.expected_revision:
            raise InvestigationConflict("Investigation changed; refresh before adding another step")
        return False

    def _commit(self,detail,action,command_id,digest,*,assistant=None,evidence=None,proposal=None,notebook=None,actor="user"):
        if detail.revision>=MAX_EVENTS:raise InvestigationConflict("Investigation event limit reached")
        case=detail.investigation;pid=case.project_id;iid=case.investigation_id
        e=InvestigationEvent(investigation_id=iid,project_id=pid,event_id=uuid4(),revision=detail.revision+1,
            command_id=command_id,request_sha256=digest,created_at=now(),action=action,actor=actor,
            assistant_mode="deterministic_mock" if assistant else None,assistant=assistant,evidence=evidence,proposal=proposal,notebook=notebook)
        # 先に状態遷移を検証し、不正な新規イベントを永続化しない。
        state_for([*detail.events,e])
        blob=e.model_dump_json().encode("utf-8")
        if len(blob)>256_000:raise InvestigationConflict("Evidence budget exceeded")
        try:
            self.repo.store.put_record(self.prefix(pid,iid)+f"{e.revision:06d}.json",blob)
        except FileExistsError:
            fresh=self.detail(pid,iid)
            winner=next((x for x in fresh.events if x.command_id==command_id),None)
            if winner and winner.request_sha256==digest:return fresh,None
            raise InvestigationConflict("Concurrent edit; refresh before retrying")
        return self.detail(pid,iid),e

    def _source(self,case):
        ctx,data=snapshot_context(self.repo,case.project_id,case.source_analysis_id)
        if ctx!=case.dataset:raise InvestigationConflict("Investigation source changed")
        return ctx,data

    @staticmethod
    def _exploration_rationale(origin,rationale):
        digest=canonical_sha256(origin.evidence.model_dump(mode="json"))
        return (rationale+" 起点：自由探索証拠 "+str(origin.event_id)+"（SHA-256 "+digest+"）。"
                "追加検証は登録済み手法の対象日・比較基準に従う。元グラフの任意フィルターをそのまま再実行する計画ではない。")

    def append(self,pid,iid,request:EventRequest):
        detail=self.detail(pid,iid)
        if self._is_replay(detail,request):return detail
        state=state_for(detail.events)
        if state.status=="running":raise InvestigationConflict("Wait for the claimed iteration; do not start another operation")
        if detail.revision>=MAX_EVENTS:raise InvestigationConflict("Investigation event limit reached")
        case=detail.investigation;action=request.action
        by_id={e.event_id:e for e in detail.events}
        def hypothesis(hid):
            if hid is not None and (hid not in by_id or not isinstance(by_id[hid].action,Hypothesis)):
                raise InvestigationConflict("Hypothesis does not belong to this investigation")
        def evidence_refs(ids):
            if len(set(ids))!=len(ids) or any(i not in by_id or by_id[i].evidence is None for i in ids):
                raise InvestigationConflict("Select unique evidence from this investigation")
        evidence=None;assistant=None;proposal=None
        if isinstance(action,Note):
            assistant="現場メモを保存しました。仮説を登録するか、共同分析で計画を提案できます。自由文から任意のコードは実行しません。"
        elif isinstance(action,Hypothesis):
            assistant="仮説を未検証として登録しました。対応する分析を選択し、支持・反証・判定不能を人が判断してください。"
        elif isinstance(action,AttachExploration):
            if os.environ.get("FACTORY_EXPLORER")!="1" or os.environ.get("AGENT_MODE","demo")!="demo":
                raise InvestigationConflict("Exploration handoff requires local demo opt-in")
            hypothesis(action.hypothesis_id)
            ctx,_=self._source(case)
            linked,raw=snapshot_context(self.repo,pid,action.analysis_id)
            if linked.kind!=ctx.kind or linked.data_sha256!=ctx.data_sha256:
                raise InvestigationConflict("Exploration uses another snapshot")
            evidence=exploration_evidence(linked,raw,action)
            assistant="保存条件からサーバー側で再計算しました。原因は未確定です。次の分析計画を人が確認できます。"
        elif isinstance(action,(Propose,ProposeFromExploration)):
            if state.status in ("pending","approved"):raise InvestigationConflict("Review, revise or reject the current proposal first")
            hypothesis(action.hypothesis_id)
            ctx,_=self._source(case)
            previous=None
            if state.previous:
                previous=by_id[state.previous.action.proposal_id].proposal.analysis
            analysis,rationale=propose(ctx,action.question,action.hypothesis_id,previous)
            validate_method(ctx,analysis)
            if isinstance(action,ProposeFromExploration):
                origin=by_id.get(action.evidence_id)
                if not origin or not isinstance(origin.action,AttachExploration) or not origin.evidence:
                    raise InvestigationConflict("Select exploration evidence in this investigation")
                if origin.evidence.data_sha256!=ctx.data_sha256:
                    raise InvestigationConflict("Exploration snapshot changed")
                rationale=self._exploration_rationale(origin,rationale)
            parent=state.previous.notebook.notebook_id if state.previous else None
            proposal=new_proposal(case,analysis,rationale,parent)
            assistant="分析計画を提案しました。対象・手法・条件を確認してください。承認と実行は別の操作です。"
        elif isinstance(action,ReviseProposal):
            if not state.proposal or state.proposal.event_id!=action.proposal_id or state.status not in ("pending","approved"):
                raise InvestigationConflict("Only the current unexecuted proposal can be revised")
            hypothesis(action.analysis.hypothesis_id)
            ctx,_=self._source(case);validate_method(ctx,action.analysis)
            rationale="利用者による条件修正。再承認が必要です。"
            ancestor=state.proposal
            while isinstance(ancestor.action,ReviseProposal):
                ancestor=by_id[ancestor.action.proposal_id]
            if isinstance(ancestor.action,ProposeFromExploration):
                rationale=self._exploration_rationale(by_id[ancestor.action.evidence_id],rationale)
            proposal=new_proposal(case,action.analysis,rationale,
                state.proposal.proposal.parent_notebook_id,action.proposal_id)
            assistant="修正案を新しい版として保存しました。以前の承認は引き継ぎません。"
        elif isinstance(action,ReviewProposal):
            if (not state.proposal or state.proposal.event_id!=action.proposal_id or
                state.proposal.proposal.plan_sha256!=action.plan_sha256 or state.status not in ("pending","approved") or
                (state.status=="approved" and action.decision!="reject")):
                raise InvestigationConflict("Review must match the current proposal and exact plan version")
            if action.decision=="approve":
                self._source(case)
                if state.proposal.proposal.recipe_sha256!=iteration_recipe_digest():
                    raise InvestigationConflict("Recipe changed; revise and review again")
        elif isinstance(action,(Analyze,AttachRun)):
            hypothesis(action.hypothesis_id)
            ctx,data=self._source(case)
            if isinstance(action,Analyze):
                evidence=execute(ctx,data,action)
            else:
                linked,_=snapshot_context(self.repo,pid,action.analysis_id)
                if linked.kind!=ctx.kind or linked.data_sha256!=ctx.data_sha256:
                    raise InvestigationConflict("Linked analysis uses another snapshot")
                run=self.repo.run(pid,action.analysis_id)
                evidence=Evidence(kind="linked_run",method_id="saved-analysis-reference-v1",source_analysis_id=run.analysis_id,
                    data_sha256=ctx.data_sha256,as_of=ctx.as_of,summary=run.result.summary[:2000],
                    columns=[],rows=[],facts={"plan":run.result.plan.model_dump(mode="json"),"parent_analysis_id":str(run.parent_analysis_id) if run.parent_analysis_id else None},
                    limitation="保存済み実行の参照。共同分析での再計算や仮説の自動判定ではない。",
                    next_check="元の分析画面・Notebookの根拠を確認し、仮説の評価を記録する。")
            assistant=evidence.summary+" 次の確認: "+evidence.next_check
        elif isinstance(action,Assessment):
            hypothesis(action.hypothesis_id);evidence_refs(action.evidence_ids)
            if action.verdict!="inconclusive" and not any(getattr(by_id[i].action,"hypothesis_id",None)==action.hypothesis_id for i in action.evidence_ids):
                raise InvestigationConflict("Associate evidence with the hypothesis before judging it")
        elif isinstance(action,Improvement):
            evidence_refs(action.evidence_ids)
        else:
            raise InvestigationConflict("Unsupported public investigation event")
        return self._commit(detail,action,request.command_id,request_digest(request),assistant=assistant,evidence=evidence,proposal=proposal)[0]

    def iterate(self,pid,iid,request:IterationRequest,renderer):
        # 実行条件はサーバー側で承認済みイベントから復元する。LLMやクライアントのコードは受け取らない。
        detail=self.detail(pid,iid)
        if self._is_replay(detail,request):return detail
        state=state_for(detail.events)
        if state.status!="approved" or state.proposal.event_id!=request.proposal_id or state.review.event_id!=request.approval_id:
            raise InvestigationConflict("Execute the current approved proposal only")
        if detail.revision>MAX_EVENTS-2:raise InvestigationConflict("Reserve two events for execution")
        case=detail.investigation;proposal=state.proposal.proposal
        ctx,data=self._source(case)
        if proposal.recipe_sha256!=iteration_recipe_digest():
            raise InvestigationConflict("Recipe changed; revise and review again")
        validate_method(ctx,proposal.analysis)
        start=IterationStart(kind="iteration_start",proposal_id=request.proposal_id,approval_id=request.approval_id,
            hypothesis_id=proposal.analysis.hypothesis_id)
        claimed,claim=self._commit(detail,start,request.command_id,request_digest(request))
        if claim is None:return claimed  # 同じ依頼の競合再送は実行しない。
        evidence=None;notebook=None
        try:
            evidence,notebook=renderer(self.repo,case,proposal,claim.event_id,ctx,data)
            if (notebook.notebook_id!=claim.event_id or notebook.parent_notebook_id!=proposal.parent_notebook_id or
                notebook.plan_sha256!=proposal.plan_sha256 or notebook.data_sha256!=ctx.data_sha256 or notebook.recipe_sha256!=proposal.recipe_sha256 or
                evidence.kind!="calculated" or evidence.source_analysis_id!=ctx.source_analysis_id or evidence.data_sha256!=ctx.data_sha256 or evidence.as_of!=ctx.as_of or
                notebook.report_sha256!=canonical_sha256(evidence.model_dump(mode="json"))):
                raise ValueError("Notebook result provenance mismatch")
            if iteration_recipe_digest()!=proposal.recipe_sha256:
                raise ValueError("Recipe changed during calculation")
            status="succeeded";reason="承認済み条件でNotebookを実行し、Prepared出力と計算値を照合しました。"
        except Exception as exc:
            log.exception("Local iteration failed (%s)",type(exc).__name__)
            status="failed";reason="Notebook生成または検証に失敗しました。ローカルログを確認し、新しい提案から再開してください。"
            evidence=None;notebook=None
        finish=IterationFinish(kind="iteration_finish",start_id=claim.event_id,proposal_id=request.proposal_id,
            hypothesis_id=proposal.analysis.hypothesis_id,status=status,reason=reason)
        # 開始claimの後は他の追記を拒否する。中断時はclaimを残し、自動再実行しない。
        fresh=self.detail(pid,iid)
        if fresh.revision!=claimed.revision or state_for(fresh.events).status!="running":
            raise InvestigationConflict("Iteration claim changed; not publishing a completion")
        return self._commit(fresh,finish,uuid5(claim.event_id,"iteration-finish"),request_digest(finish),
            evidence=evidence,notebook=notebook,actor="system")[0]
