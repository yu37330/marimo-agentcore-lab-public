"""プロジェクト・実行履歴・保存ビューを独立した不変メタデータとして保存する。"""
from datetime import datetime, timezone
from uuid import UUID, uuid4

from shared.contracts import (
    Bookmark, BookmarkCreate, Project, ProjectDetail, ProjectRunRequest, RunRecord, AnalysisResult, RevisionLineage, RunOrigin
)
from shared.storage import Store

def now():
    return datetime.now(timezone.utc)

class ProjectLibrary:
    def __init__(self, store: Store):
        self.store = store

    def _get(self, key, model):
        return model.model_validate_json(self.store.read_bytes(key, max_bytes=256_000))

    def _put(self, key, value):
        self.store.put_record(key, value.model_dump_json().encode("utf-8"))

    def create(self, title: str) -> Project:
        project = Project(project_id=uuid4(), title=title, created_at=now())
        self._put(f"projects/index/{project.project_id}.json", project)
        return project

    def project(self, project_id: UUID) -> Project:
        return self._get(f"projects/index/{project_id}.json", Project)

    def projects(self) -> list[Project]:
        items = [self._get(key, Project) for key in self.store.list_keys("projects/index/")]
        return sorted(items, key=lambda x: (x.created_at, str(x.project_id)), reverse=True)

    def run(self, project_id: UUID, analysis_id: UUID) -> RunRecord:
        record = self._get(f"projects/{project_id}/runs/{analysis_id}.json", RunRecord)
        if record.project_id != project_id or record.analysis_id != analysis_id:
            raise ValueError("Run manifest identity mismatch")
        return record

    def detail(self, project_id: UUID) -> ProjectDetail:
        project = self.project(project_id)
        runs = [self._get(key, RunRecord) for key in self.store.list_keys(f"projects/{project_id}/runs/")]
        bookmarks = [self._get(key, Bookmark) for key in self.store.list_keys(f"projects/{project_id}/bookmarks/")]
        return ProjectDetail(
            project=project,
            runs=sorted(runs, key=lambda x:(x.created_at, str(x.analysis_id)), reverse=True),
            bookmarks=sorted(bookmarks, key=lambda x:(x.created_at, str(x.bookmark_id)), reverse=True),
        )

    def record_run(self, project_id: UUID, request: ProjectRunRequest, result: AnalysisResult, *, lineage: RevisionLineage | None=None, origin: RunOrigin | None=None) -> RunRecord:
        self.project(project_id)
        if result.plan is None or result.data_sha256 is None:
            raise ValueError("Runtime did not return snapshot provenance")
        if (result.plan.quality_focus is not None)!=(lineage is not None):
            raise ValueError("Quality revision requires explicit lineage")
        if lineage and (request.parent_analysis_id is None or not result.recipe_sha256 or result.mode!="demo"):
            raise ValueError("Invalid revision provenance")
        if request.parent_analysis_id is not None:
            parent = self.run(project_id, request.parent_analysis_id)
            if parent.result.data_sha256 != result.data_sha256:
                raise ValueError("Follow-up analysis changed the input snapshot")
        if origin:
            if request.parent_analysis_id is not None or lineage or result.mode!="demo":
                raise ValueError("Replay or monitor origin must be an independent local root")
            if origin.kind=="replay":
                source=self.run(project_id,origin.source_id)
                if source.result.data_sha256!=origin.source_data_sha256 or source.result.plan!=result.plan or source.result.data_sha256==result.data_sha256:
                    raise ValueError("Replay provenance mismatch")
            elif origin.source_data_sha256!=result.data_sha256:
                raise ValueError("Monitor provenance mismatch")
        record = RunRecord(
            project_id=project_id, analysis_id=result.analysis_id,
            parent_analysis_id=request.parent_analysis_id, prompt=request.prompt,
            created_at=now(), result=result, lineage=lineage, origin=origin,
        )
        # 成功した実行だけ履歴へ登録する。失敗・未完了の生成物はライブラリに出さない。
        self._put(f"projects/{project_id}/runs/{record.analysis_id}.json", record)
        return record

    def bookmark(self, project_id: UUID, request: BookmarkCreate) -> Bookmark:
        self.project(project_id)
        record = self.run(project_id, request.analysis_id)
        if request.view not in record.result.artifacts:
            raise ValueError("View is unavailable")
        bookmark = Bookmark(**request.model_dump(), bookmark_id=uuid4(), project_id=project_id, created_at=now())
        self._put(f"projects/{project_id}/bookmarks/{bookmark.bookmark_id}.json", bookmark)
        return bookmark
