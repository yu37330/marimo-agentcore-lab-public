"""既存調査の改善案へ独立した不変PDCAイベントを追加。実データや業務更新は禁止。"""
from uuid import uuid4
from shared.project_library import now
from shared.investigation_contracts import Improvement,canonical_sha256
from shared.investigation_library import InvestigationLibrary,InvestigationConflict,require_local
from examples.investigation_engine import snapshot_context
from examples.improvement_engine import plan_for,compare,evaluate,verify_input,scope
from shared.improvement_contracts import (
    Design,Review,Compare,Choose,Trial,Evaluate,Reflect,ImprovementDetail,ImprovementEvent,MAX_EVENTS)
from shared.improvement_state import state_for

class ImprovementLibrary:
    def __init__(self,repo):
        require_local(repo);self.repo=repo

    def prefix(self,pid,iid,mid):
        return f"projects/{pid}/improvement-events/{iid}/{mid}/"

    def source(self,pid,iid,mid):
        detail=InvestigationLibrary(self.repo).detail(pid,iid)
        item=next((e for e in detail.events if e.event_id==mid and isinstance(e.action,Improvement)),None)
        if not item:raise FileNotFoundError("Improvement proposal not found")
        by_id={e.event_id:e for e in detail.events}
        if (len(set(item.action.evidence_ids))!=len(item.action.evidence_ids) or
            any(i not in by_id or not by_id[i].evidence or by_id[i].revision>=item.revision for i in item.action.evidence_ids)):
            raise ValueError("Improvement evidence reference mismatch")
        return detail.investigation,item

    def detail(self,pid,iid,mid):
        case,item=self.source(pid,iid,mid)
        digest=canonical_sha256(item.action.model_dump(mode="json"))
        keys=self.repo.store.list_keys(self.prefix(pid,iid,mid))
        if len(keys)>MAX_EVENTS:raise ValueError("Improvement event limit exceeded")
        events=[];ids=set();commands=set()
        for rev,key in enumerate(keys,1):
            e=self.repo._get(key,ImprovementEvent)
            if (key!=self.prefix(pid,iid,mid)+f"{rev:06d}.json" or e.project_id!=pid or e.investigation_id!=iid or e.improvement_id!=mid
                or e.revision!=rev or e.event_id in ids or e.command_id in commands or e.source_data_sha256!=case.dataset.data_sha256
                or e.source_proposal_sha256!=digest):
                raise ValueError("Improvement journal integrity mismatch")
            events.append(e);ids.add(e.event_id);commands.add(e.command_id)
        state=state_for(events)
        available=case.dataset.kind=="production" and case.dataset.as_of=="2026-12-19"
        if events and not available:raise ValueError("Unsupported dataset has improvement events")
        return ImprovementDetail(project_id=pid,investigation_id=iid,improvement_id=mid,proposal=item.action,
            source_analysis_id=case.source_analysis_id,source_data_sha256=case.dataset.data_sha256,source_date=case.dataset.as_of,
            available=available,unavailable_reason=None if available else "このデータ種別・対象日には対応する固定の改善効果モデルと翌日比較用観測がありません。改善案は保存できますが、効果を推定しません。",
            revision=len(events),phase=state.phase,events=events)

    def append(self,pid,iid,mid,request):
        detail=self.detail(pid,iid,mid)
        if not detail.available:raise InvestigationConflict(detail.unavailable_reason)
        digest=canonical_sha256(request.model_dump(mode="json"))
        def replay(d):
            prior=next((e for e in d.events if e.command_id==request.command_id),None)
            if prior and prior.request_sha256!=digest:raise InvestigationConflict("Command ID reused with different content")
            return prior is not None
        if replay(detail):return detail
        if request.expected_revision!=detail.revision:raise InvestigationConflict("Improvement changed; refresh before retrying")
        if detail.revision>=MAX_EVENTS:raise InvestigationConflict("Improvement event limit reached")
        case,item=self.source(pid,iid,mid)
        state=state_for(detail.events);a=request.action
        # 検証計算のときだけ元データを読み、固定スナップショットと照合する。
        def source_data():
            ctx,data=snapshot_context(self.repo,pid,case.source_analysis_id)
            if ctx!=case.dataset:raise InvestigationConflict("Improvement source changed")
            return ctx,data
        plan=None;comparison=None;outcome=None
        source_proposal_sha=canonical_sha256(item.action.model_dump(mode="json"))
        if isinstance(a,Design):
            _,data=source_data();scope(data,a)
            plan=plan_for(a,case.dataset.data_sha256,source_proposal_sha,state.plan.event_id if state.plan else None)
        elif isinstance(a,Review):
            if a.decision=="approve":
                if not state.plan or a.plan_id!=state.plan.event_id or a.plan_sha256!=state.plan.plan.plan_sha256:
                    raise InvestigationConflict("Review must match the current plan")
                ctx,data=source_data();verify_input(ctx,data,state.plan.plan)
        elif isinstance(a,Compare):
            if state.phase!="approved" or a.plan_id!=state.plan.event_id or a.approval_id!=state.approval.event_id:
                raise InvestigationConflict("Compare the current approved plan only")
            ctx,data=source_data();comparison=compare(ctx,data,state.plan.plan)
        elif isinstance(a,Evaluate):
            if state.phase!="trial_recorded" or a.trial_id!=state.trial.event_id:
                raise InvestigationConflict("Record the selected demo trial first")
            ctx,data=source_data()
            outcome=evaluate(ctx,data,state.plan.plan,state.comparison.comparison,state.decision.action.recovery_pct)
        e=ImprovementEvent(project_id=pid,investigation_id=iid,improvement_id=mid,event_id=uuid4(),command_id=request.command_id,
            revision=detail.revision+1,request_sha256=digest,source_data_sha256=case.dataset.data_sha256,
            source_proposal_sha256=source_proposal_sha,created_at=now(),action=a,plan=plan,comparison=comparison,outcome=outcome)
        state_for([*detail.events,e])
        blob=e.model_dump_json().encode("utf-8")
        if len(blob)>256_000:raise InvestigationConflict("Improvement record too large")
        # 固定計算は副作用なし。競合しても結果を上書きしない。
        try:self.repo.store.put_record(self.prefix(pid,iid,mid)+f"{e.revision:06d}.json",blob)
        except FileExistsError:
            fresh=self.detail(pid,iid,mid)
            if replay(fresh):return fresh
            raise InvestigationConflict("Concurrent edit; refresh before retrying")
        return self.detail(pid,iid,mid)
