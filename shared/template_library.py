"""ローカルの固定レシピを承認付きの不変バージョンとして登録する。"""
import os
from datetime import datetime
from uuid import UUID,uuid4
from typing import Literal
from pydantic import BaseModel,ConfigDict
from shared.contracts import Title, Digest, EquipmentFocus
from shared.project_library import ProjectLibrary, now
from shared.revision_recipe import recipe_digest

class TemplateCreate(BaseModel):
    model_config=ConfigDict(extra="forbid")
    title: Title
    source_analysis_id: UUID
    supersedes: UUID | None=None

class TemplateVersion(TemplateCreate):
    project_id: UUID
    template_id: UUID
    focus: EquipmentFocus
    recipe_sha256: Digest
    created_at: datetime

class ApproveRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    reviewed: Literal[True]
    note: Title

class Approval(ApproveRequest):
    project_id: UUID
    template_id: UUID
    recipe_sha256: Digest
    approved_at: datetime

class TemplateEntry(BaseModel):
    version: TemplateVersion
    approval: Approval | None=None
    compatible: bool

class TemplateRunRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    parent_analysis_id: UUID

def require_local(repo):
    if repo.store.bucket or os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN"):
        raise ValueError("Template library is local synthetic-only")

class TemplateLibrary:
    def __init__(self,repo: ProjectLibrary):
        require_local(repo)
        self.repo=repo

    def key(self,pid,kind,tid):
        return f"projects/{pid}/{kind}/{tid}.json"

    def version(self,pid,tid):
        self.repo.project(pid)
        obj=self.repo._get(self.key(pid,"templates",tid),TemplateVersion)
        if obj.project_id!=pid or obj.template_id!=tid:
            raise ValueError("Template identity mismatch")
        return obj

    def entry(self,pid,tid):
        version=self.version(pid,tid)
        try:
            approval=self.repo._get(self.key(pid,"template-approvals",tid),Approval)
        except FileNotFoundError:
            approval=None
        if approval and (approval.project_id!=pid or approval.template_id!=tid or approval.recipe_sha256!=version.recipe_sha256):
            raise ValueError("Approval identity mismatch")
        return TemplateEntry(version=version,approval=approval,compatible=version.recipe_sha256==recipe_digest())

    def list(self,pid):
        self.repo.project(pid)
        values=[self.entry(pid,UUID(k.rsplit("/",1)[1][:-5])) for k in self.repo.store.list_keys(f"projects/{pid}/templates/")]
        return sorted(values,key=lambda x:(x.version.created_at,str(x.version.template_id)),reverse=True)

    def create(self,pid,request):
        source=self.repo.run(pid,request.source_analysis_id)
        result=source.result
        if not result.plan or not result.plan.quality_focus or result.mode!="demo" or not source.lineage or result.recipe_sha256!=recipe_digest():
            raise ValueError("Source is not a current verified quality revision")
        if request.supersedes is not None:
            old=self.version(pid,request.supersedes)
            if old.title!=request.title:
                raise ValueError("A new version must preserve the template title")
        version=TemplateVersion(**request.model_dump(),project_id=pid,template_id=uuid4(),
            focus=result.plan.quality_focus,recipe_sha256=result.recipe_sha256,created_at=now())
        self.repo._put(self.key(pid,"templates",version.template_id),version)
        return self.entry(pid,version.template_id)

    def approve(self,pid,tid,request):
        entry=self.entry(pid,tid)
        if not entry.compatible:
            raise ValueError("Recipe changed; register a new verified version")
        if entry.approval:
            raise FileExistsError("Version already approved")
        source=self.repo.run(pid,entry.version.source_analysis_id)
        if source.result.recipe_sha256!=entry.version.recipe_sha256 or not source.result.plan or source.result.plan.quality_focus!=entry.version.focus:
            raise ValueError("Source version mismatch")
        approval=Approval(**request.model_dump(),project_id=pid,template_id=tid,
            recipe_sha256=entry.version.recipe_sha256,approved_at=now())
        self.repo._put(self.key(pid,"template-approvals",tid),approval)
        return self.entry(pid,tid)

    def executable(self,pid,tid):
        entry=self.entry(pid,tid)
        if not entry.approval or not entry.compatible:
            raise ValueError("Only approved compatible template versions can run")
        return entry.version
