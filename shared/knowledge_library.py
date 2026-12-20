"""単一ローカル共有スコープの改善知識。過去の教訓を新調査の証拠に混入させない。"""
from threading import RLock
from functools import wraps
from uuid import UUID,uuid4,uuid5
import unicodedata
from shared.project_library import now
from shared.investigation_contracts import Hypothesis,Assessment,canonical_sha256
from shared.investigation_library import InvestigationLibrary,InvestigationConflict,require_local
from shared.improvement_library import ImprovementLibrary
from shared.improvement_contracts import Reflect
from shared.improvement_state import state_for as pdca_state
from examples.investigation_engine import snapshot_context
from shared.knowledge_contracts import (
    KnowledgeSource,EvidenceReference,HypothesisReference,OutcomeSummary,KnowledgeVersion,
    KnowledgeEvent,CaseRoot,KnowledgeDetail,KnowledgeSummary,Revise,Review,
    KnowledgeReference,ReferenceEntry,MAX_EVENTS)

# 承認更新と参照作成の順序を同一BFFプロセス内で保証する。本番の分散トランザクションではない。
_LOCK=RLock()
def locked(fn):
    @wraps(fn)
    def wrapper(*args,**kwargs):
        with _LOCK:return fn(*args,**kwargs)
    return wrapper

def digest(model):
    return canonical_sha256(model.model_dump(mode="json"))

def prefix_digest(events):
    return canonical_sha256([e.model_dump(mode="json") for e in events])

def normalize(text):
    return unicodedata.normalize("NFKC",text).casefold()

def source_case_id(source):
    return uuid5(source.reflection_id,f"factory-knowledge-v1:{source.project_id}:{source.investigation_id}:{source.improvement_id}")

def source_from(repo,pid,iid,mid,rid):
    # 反復の最新状態ではなく、選択した過去の完了サイクルを固定。
    inv=InvestigationLibrary(repo).detail(pid,iid)
    ctx,_=snapshot_context(repo,pid,inv.investigation.source_analysis_id)
    if ctx!=inv.investigation.dataset:raise ValueError("Knowledge source snapshot changed")
    pdca=ImprovementLibrary(repo).detail(pid,iid,mid)
    reflection=next((e for e in pdca.events if e.event_id==rid and isinstance(e.action,Reflect)),None)
    if reflection is None:raise FileNotFoundError("Completed reflection not found")
    completed=pdca.events[:reflection.revision]
    state=pdca_state(completed)
    if state.phase!="reviewed" or not state.outcome:raise ValueError("Complete evaluation and reflection first")
    improvement=next(e for e in inv.events if e.event_id==mid)
    history=inv.events[:improvement.revision]
    selected=set(improvement.action.evidence_ids)
    evidence=[];hypothesis_ids=set()
    for event in history:
        if event.event_id not in selected:continue
        e=event.evidence;hid=getattr(event.action,"hypothesis_id",None)
        if hid:hypothesis_ids.add(hid)
        evidence.append(EvidenceReference(event_id=event.event_id,event_sha256=digest(event),
            source_analysis_id=e.source_analysis_id,method_id=e.method_id,evidence_kind=e.kind,
            summary=e.summary,limitation=e.limitation,next_check=e.next_check,hypothesis_id=hid,
            notebook_id=event.notebook.notebook_id if event.notebook else None))
    if len(evidence)!=len(selected):raise ValueError("Original evidence not found")
    hypotheses=[]
    for event in history:
        if event.event_id not in hypothesis_ids or not isinstance(event.action,Hypothesis):continue
        review=next((e for e in reversed(history) if isinstance(e.action,Assessment) and e.action.hypothesis_id==event.event_id),None)
        hypotheses.append(HypothesisReference(event_id=event.event_id,hypothesis=event.action,
            assessment_id=review.event_id if review else None,assessment=review.action if review else None))
    if len(hypotheses)!=len(hypothesis_ids):raise ValueError("Original hypothesis not found")
    outcome=state.outcome.outcome
    summary=OutcomeSummary(**outcome.model_dump(include=set(OutcomeSummary.model_fields)))
    source=KnowledgeSource.model_construct(project_id=pid,investigation_id=iid,investigation_title=inv.investigation.title,
        objective=inv.investigation.objective,improvement_id=mid,reflection_id=rid,outcome_id=state.outcome.event_id,
        reflection_revision=reflection.revision,investigation_prefix_sha256=prefix_digest(history),
        improvement_prefix_sha256=prefix_digest(completed),dataset=inv.investigation.dataset,proposal=improvement.action,
        evidence=evidence,hypotheses=hypotheses,plan=state.plan.plan,comparison=state.comparison.comparison,
        selection=state.decision.action,outcome=summary,reflection=reflection.action)
    fields=source.model_dump(mode="json",exclude={"source_sha256"})
    return KnowledgeSource(**fields,source_sha256=canonical_sha256(fields))

def version_for(source,content,previous=None):
    fields={"version_id":str(uuid4()),"supersedes":str(previous) if previous else None,
        "source_sha256":source.source_sha256,"content":content.model_dump(mode="json")}
    return KnowledgeVersion(**fields,version_sha256=canonical_sha256(fields))

def reconstruct(root,events):
    current=None;status="draft";approval=None;ids=set();commands=set();versions=set()
    for seq,e in enumerate(events,1):
        if e.case_id!=root.case_id or e.revision!=seq or e.event_id in ids or e.command_id in commands:
            raise ValueError("Knowledge journal identity mismatch")
        ids.add(e.event_id);commands.add(e.command_id)
        a=e.action
        if isinstance(a,Revise):
            v=e.version
            if not v or v.version_id in versions or v.source_sha256!=root.source.source_sha256 or v.content!=a.content or v.supersedes!=(current.version_id if current else None):
                raise ValueError("Knowledge version mismatch")
            current=v;versions.add(v.version_id);status="draft";approval=None
        else:
            if e.version or not current or a.version_id!=current.version_id or a.version_sha256!=current.version_sha256:
                raise ValueError("Review must match current version")
            if a.decision in ("approve","reject"):
                if status!="draft":raise ValueError("Review only a draft version")
                status="approved" if a.decision=="approve" else "rejected"
                approval=e.event_id if a.decision=="approve" else None
            else:
                if status!="approved":raise ValueError("Withdraw only an approved version")
                status="withdrawn";approval=None
    if not current:raise ValueError("No knowledge version")
    return KnowledgeDetail(case_id=root.case_id,source=root.source,events=events,current_version=current,approval_id=approval,status=status,revision=len(events))

class KnowledgeLibrary:
    def __init__(self,repo):
        require_local(repo);self.repo=repo

    def key(self,kid):return f"knowledge/cases/{kid}.json"
    def prefix(self,kid):return f"knowledge/events/{kid}/"
    def ref_prefix(self,pid,iid):return f"projects/{pid}/knowledge-references/{iid}/"

    def _write(self,key,model):
        blob=model.model_dump_json().encode("utf-8")
        if len(blob)>256_000:raise InvestigationConflict("Knowledge record exceeds size budget")
        self.repo.store.put_record(key,blob)

    @locked
    def detail(self,kid):
        root=self.repo._get(self.key(kid),CaseRoot)
        if root.case_id!=kid or source_case_id(root.source)!=kid or not isinstance(root.first_event.action,Revise):
            raise ValueError("Knowledge source identity mismatch")
        keys=self.repo.store.list_keys(self.prefix(kid))
        if len(keys)>=MAX_EVENTS:raise ValueError("Knowledge event limit exceeded")
        events=[root.first_event]
        for rev,key in enumerate(keys,2):
            e=self.repo._get(key,KnowledgeEvent)
            if key!=self.prefix(kid)+f"{rev:06d}.json":raise ValueError("Knowledge sequence mismatch")
            events.append(e)
        return reconstruct(root,events)

    def verify_source(self,source):
        actual=source_from(self.repo,source.project_id,source.investigation_id,source.improvement_id,source.reflection_id)
        if actual!=source:raise InvestigationConflict("Original knowledge evidence changed")

    @locked
    def create(self,pid,iid,mid,request):
        source=source_from(self.repo,pid,iid,mid,request.reflection_id)
        kid=source_case_id(source);req_hash=digest(request)
        try:
            existing=self.detail(kid)
        except FileNotFoundError:existing=None
        if existing:
            first=existing.events[0]
            if first.command_id==request.command_id and first.request_sha256==req_hash:return existing
            raise InvestigationConflict("Reflection already registered; open existing knowledge case")
        version=version_for(source,request.content)
        event=KnowledgeEvent(case_id=kid,event_id=uuid4(),command_id=request.command_id,request_sha256=req_hash,
            revision=1,created_at=now(),action=Revise(kind="revise",content=request.content),version=version)
        root=CaseRoot(case_id=kid,source=source,first_event=event)
        try:self._write(self.key(kid),root)
        except FileExistsError:
            existing=self.detail(kid)
            if existing.events[0].command_id==request.command_id and existing.events[0].request_sha256==req_hash:return existing
            raise InvestigationConflict("Reflection already registered")
        return self.detail(kid)

    @locked
    def for_project(self,pid,kid):
        self.repo.project(pid)
        d=self.detail(kid)
        if d.source.project_id!=pid and d.status!="approved":raise FileNotFoundError("Approved knowledge case not found")
        if d.status=="approved":self.verify_source(d.source)
        if d.source.project_id!=pid:
            # 横展開先には現行のレビュー済み版とその承認だけを公開する。
            events=[e for e in d.events if (e.version and e.version.version_id==d.current_version.version_id) or e.event_id==d.approval_id]
            return d.model_copy(update={"events":events})
        return d

    @locked
    def change(self,pid,kid,request):
        d=self.detail(kid)
        if d.source.project_id!=pid:raise FileNotFoundError("Source project required for review")
        req_hash=digest(request)
        prior=next((e for e in d.events if e.command_id==request.command_id),None)
        if prior:
            if prior.request_sha256!=req_hash:raise InvestigationConflict("Command ID reused with different content")
            return d
        if request.expected_revision!=d.revision:raise InvestigationConflict("Knowledge changed; refresh before retrying")
        if d.revision>=MAX_EVENTS:raise InvestigationConflict("Knowledge event limit reached")
        a=request.action;v=None
        if isinstance(a,Revise):
            self.verify_source(d.source)
            v=version_for(d.source,a.content,d.current_version.version_id)
        elif a.decision=="approve":self.verify_source(d.source)
        e=KnowledgeEvent(case_id=kid,event_id=uuid4(),command_id=request.command_id,request_sha256=req_hash,
            revision=d.revision+1,created_at=now(),action=a,version=v)
        root=self.repo._get(self.key(kid),CaseRoot);reconstruct(root,[*d.events,e])
        try:self._write(self.prefix(kid)+f"{e.revision:06d}.json",e)
        except FileExistsError:
            fresh=self.detail(kid)
            if any(x.command_id==request.command_id and x.request_sha256==req_hash for x in fresh.events):return fresh
            raise InvestigationConflict("Concurrent review; refresh")
        return self.detail(kid)

    @locked
    def search(self,pid,query="",scope="approved"):
        self.repo.project(pid)
        if scope not in ("approved","own"):raise ValueError("Unsupported search scope")
        words=normalize(query).split();out=[]
        for key in self.repo.store.list_keys("knowledge/cases/"):
            kid=UUID(key.rsplit("/",1)[-1].removesuffix(".json"))
            d=self.detail(kid);s=d.source;v=d.current_version
            if scope=="own" and s.project_id!=pid:continue
            if scope=="approved" and d.status!="approved":continue
            haystack=normalize(" ".join([v.content.title,*v.content.tags,v.content.guidance,v.content.applicability,
                s.investigation_title,s.objective,s.proposal.proposal,s.reflection.lesson,s.reflection.next_check,
                "目標達成" if s.outcome.target_met else "目標未達"," ".join(e.method_id for e in s.evidence),
                " ".join(h.hypothesis.statement for h in s.hypotheses)]))
            if not all(word in haystack for word in words):continue
            if d.status=="approved":self.verify_source(s)
            out.append(KnowledgeSummary(case_id=kid,source_project_id=s.project_id,source_investigation_id=s.investigation_id,
                title=v.content.title,tags=v.content.tags,status=d.status,version_id=v.version_id,version_sha256=v.version_sha256,
                revision=d.revision,target_met=s.outcome.target_met,method_ids=list(dict.fromkeys(e.method_id for e in s.evidence)),
                lesson=s.reflection.lesson))
        return sorted(out,key=lambda x:(normalize(x.title),str(x.case_id)))

    @locked
    def references(self,pid,iid):
        case=InvestigationLibrary(self.repo).detail(pid,iid).investigation
        result=[]
        for key in self.repo.store.list_keys(self.ref_prefix(pid,iid)):
            r=self.repo._get(key,KnowledgeReference)
            if r.project_id!=pid or r.investigation_id!=iid or key!=self.ref_prefix(pid,iid)+f"{r.reference_id}.json" or r.target_data_sha256!=case.dataset.data_sha256:
                raise ValueError("Knowledge reference identity mismatch")
            current=False
            try:
                d=self.detail(r.case_id)
                v=next((e.version for e in d.events if e.version and e.version.version_id==r.version_id),None)
                approval=next((e for e in d.events if e.event_id==r.approval_id and isinstance(e.action,Review)),None)
                if (not v or v.version_sha256!=r.version_sha256 or v.content!=r.content or not approval
                    or approval.action.decision!="approve" or approval.action.version_id!=r.version_id
                    or approval.action.version_sha256!=r.version_sha256 or d.source.source_sha256!=r.source_sha256
                    or r.source_project_id!=d.source.project_id or r.source_investigation_id!=d.source.investigation_id
                    or r.source_improvement_id!=d.source.improvement_id or r.source_reflection_id!=d.source.reflection_id
                    or r.lesson!=d.source.reflection.lesson or r.next_check!=d.source.reflection.next_check
                    or r.target_met!=d.source.outcome.target_met):
                    raise ValueError("Knowledge reference provenance mismatch")
                current=(d.status=="approved" and d.current_version.version_id==r.version_id and d.approval_id==r.approval_id)
                if current:self.verify_source(d.source)
            except (ValueError,FileNotFoundError):current=False
            result.append(ReferenceEntry(record=r,current_approval=current))
        return sorted(result,key=lambda r:(r.record.created_at,str(r.record.reference_id)))

    @locked
    def attach(self,pid,iid,request):
        target=InvestigationLibrary(self.repo).detail(pid,iid).investigation
        req_hash=digest(request)
        rid=uuid5(iid,str(request.version_id))
        key=self.ref_prefix(pid,iid)+f"{rid}.json"
        # 同じ版への同じコマンドの再送のみ冪等。旧版の参照は監査用として残す。
        try:prior=self.repo._get(key,KnowledgeReference)
        except FileNotFoundError:prior=None
        if prior:
            if prior.command_id==request.command_id and prior.request_sha256==req_hash:return self.references(pid,iid)
            raise InvestigationConflict("This knowledge version is already referenced")
        d=self.for_project(pid,request.case_id);v=d.current_version;s=d.source
        if d.status!="approved" or d.approval_id is None or v.version_id!=request.version_id or v.version_sha256!=request.version_sha256:
            raise InvestigationConflict("Select the currently approved knowledge version")
        if target.dataset.kind!=s.dataset.kind:raise InvestigationConflict("Dataset kind differs; do not transfer this case as a recommendation")
        if target.investigation_id==s.investigation_id:raise InvestigationConflict("Choose another investigation for reuse")
        ref=KnowledgeReference(reference_id=rid,project_id=pid,investigation_id=iid,target_data_sha256=target.dataset.data_sha256,
            case_id=d.case_id,version_id=v.version_id,version_sha256=v.version_sha256,source_sha256=s.source_sha256,
            approval_id=d.approval_id,source_project_id=s.project_id,source_investigation_id=s.investigation_id,
            source_improvement_id=s.improvement_id,source_reflection_id=s.reflection_id,content=v.content,
            lesson=s.reflection.lesson,next_check=s.reflection.next_check,target_met=s.outcome.target_met,reason=request.reason,
            command_id=request.command_id,request_sha256=req_hash,created_at=now())
        try:self._write(key,ref)
        except FileExistsError:
            prior=self.repo._get(key,KnowledgeReference)
            if prior.command_id!=request.command_id or prior.request_sha256!=req_hash:raise InvestigationConflict("Concurrent reference creation")
        return self.references(pid,iid)
