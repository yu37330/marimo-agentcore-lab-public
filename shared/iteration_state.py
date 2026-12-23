"""提案と承認の状態を不変イベントから復元する。"""
from dataclasses import dataclass
from shared.investigation_contracts import InvestigationEvent,PlanProposal,Analyze,canonical_sha256,Propose,ProposeFromExploration,AttachExploration,ReviseProposal,ReviewProposal,IterationStart,IterationFinish
from shared.iteration_recipe import iteration_recipe_digest

@dataclass
class LoopState:
    proposal: InvestigationEvent|None=None
    review: InvestigationEvent|None=None
    start: InvestigationEvent|None=None
    previous: InvestigationEvent|None=None
    status: str="idle"

def state_for(events):
    s=LoopState()
    prior={}
    for e in events:
        a=e.action
        if isinstance(a,(Propose,ProposeFromExploration,ReviseProposal)):
            if not e.proposal:raise ValueError("Missing analysis proposal")
            if isinstance(a,ProposeFromExploration):
                source=prior.get(a.evidence_id)
                if not source or not isinstance(source.action,AttachExploration) or not source.evidence:
                    raise ValueError("Exploration evidence link mismatch")
                if str(source.event_id) not in e.proposal.rationale or canonical_sha256(source.evidence.model_dump(mode="json")) not in e.proposal.rationale:
                    raise ValueError("Exploration proposal evidence fingerprint mismatch")
            if isinstance(a,ReviseProposal):
                if not s.proposal or a.proposal_id!=s.proposal.event_id or e.proposal.supersedes!=a.proposal_id or s.status not in ("pending","approved"):
                    raise ValueError("Invalid proposal revision")
            elif s.status in ("pending","approved","running") or e.proposal.supersedes:
                raise ValueError("Unresolved proposal")
            expected_parent=s.previous.notebook.notebook_id if s.previous else None
            if e.proposal.parent_notebook_id!=expected_parent:raise ValueError("Notebook parent mismatch")
            s.proposal=e;s.review=None;s.start=None;s.status="pending"
        elif isinstance(a,ReviewProposal):
            if s.status not in ("pending","approved") or not s.proposal or a.proposal_id!=s.proposal.event_id or a.plan_sha256!=s.proposal.proposal.plan_sha256:
                raise ValueError("Invalid proposal review")
            if s.status=="approved" and a.decision!="reject":raise ValueError("Already approved")
            s.review=e;s.status="approved" if a.decision=="approve" else "rejected"
        elif isinstance(a,IterationStart):
            if s.status!="approved" or not s.review or not s.proposal or a.proposal_id!=s.proposal.event_id or a.approval_id!=s.review.event_id or a.hypothesis_id!=s.proposal.proposal.analysis.hypothesis_id:
                raise ValueError("Iteration without current approval")
            s.start=e;s.status="running"
        elif isinstance(a,IterationFinish):
            if s.status!="running" or not s.start or not s.proposal or a.start_id!=s.start.event_id or a.proposal_id!=s.proposal.event_id or a.hypothesis_id!=s.proposal.proposal.analysis.hypothesis_id:
                raise ValueError("Unexpected iteration completion")
            if a.status=="succeeded":
                n=e.notebook;p=s.proposal.proposal
                if not n or not e.evidence or n.notebook_id!=s.start.event_id or n.parent_notebook_id!=p.parent_notebook_id or n.plan_sha256!=p.plan_sha256 or n.recipe_sha256!=p.recipe_sha256 or n.data_sha256!=p.data_sha256:
                    raise ValueError("Iteration result provenance mismatch")
                s.previous=e
            elif e.notebook or e.evidence:raise ValueError("Failed iteration cannot carry results")
            s.status=a.status
        elif s.status=="running":raise ValueError("Unexpected event during iteration")
        prior[e.event_id]=e
    return s

def new_proposal(case,analysis:Analyze,rationale,parent=None,supersedes=None):
    fields={"analysis":analysis.model_dump(mode="json"),"rationale":rationale,
        "data_sha256":case.dataset.data_sha256,"recipe_sha256":iteration_recipe_digest(),
        "parent_notebook_id":str(parent) if parent else None,"supersedes":str(supersedes) if supersedes else None}
    return PlanProposal(**fields,plan_sha256=canonical_sha256(fields))
