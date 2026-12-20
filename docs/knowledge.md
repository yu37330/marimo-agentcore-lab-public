# Continuous Improvement Knowledge Base — Local reviewed reference library

## Purpose and workflow

Turn a completed synthetic PDCA cycle into a versioned, reviewed reference case. Preserve observed facts, hypotheses, limitations, failed outcomes and human judgments. Reusing a case means consulting guidance and independently validating it against the new investigation's data; it is not importing proof, operating instructions, code, or permission to execute.

1. In an investigation, open 改善知識 and expand 完了した改善サイクルを知識化. Select the improvement proposal and a saved reflection after evaluation. An earlier completed cycle remains selectable after the next improvement plan is created.
2. Register a draft with title, searchable tags, reusable investigation guidance and applicability/revalidation conditions. The original source is captured by the server, not supplied by the editor.
3. Review the exact version with a reason and explicit synthetic/reference-only acknowledgement. Approve or reject. Approval is for consulting the case, not for a real intervention, operational template, Skill or KB promotion.
4. Search currently approved local shared cases by keyword. The source project's management view includes drafts/rejected/withdrawn cases. Another project sees only the currently approved version and its approval, not the source project's draft/review history.
5. In another investigation of the same dataset kind, open an approved case and record a purpose and explicit acknowledgement. The reference receipt binds the approved version, approval, source and target dataset digest. It appears in the investigation's reference-links section.
6. The new investigation must obtain its own evidence and perform its own validation. References are separate from evidence IDs and do not modify the original or target investigation timeline.
7. Revisions create a fresh draft and invalidate the previous approval for new reference use. Withdrawal also removes the current case from approved search. Earlier reference receipts remain for audit and are marked historical/not currently approved.

## Source and version integrity

- Source scope: an existing improvement event, its selected evidence, linked hypotheses and their latest recorded assessments as of the original improvement proposal, and a specific completed PDCA reflection. The server resolves the corresponding historical plan, comparison, selection and outcome from the journal prefix. Later plans do not alter that source.
- The source captures summary values from the original outcome, explicit synthetic/causal limitations, lesson and next check, source analysis/Notebook/event references, source snapshot, investigation prefix hash and improvement prefix hash. It excludes raw followup CSV from the shared reference case. The original PDCA journal retains it.
- A deterministic case ID is derived from source project, investigation, improvement and reflection IDs. One case per completed reflection. Draft changes are immutable versions with source and content digests. Review refers to exact version ID and digest; prior approval does not carry over.
- Before creating, revising, approving or newly reusing a case, reconstruct and verify the recorded source and the original supported synthetic snapshot. Approved detail/search also verify source. Source changes or missing evidence fail closed; this is local integrity checking, not signed attestation or production authorization.
- Knowledge events and reference records are create-only. A single-process lock orders reviews and reference creation; expected revision, command ID and atomic file creation prevent duplicate commands/overwrite. Up to 32 events per case and 256000 bytes per record. The prototype assumes a single local BFF process, not multi-worker/distributed transactions.

## Persistence and APIs

- `knowledge/cases/{case_id}.json` — immutable source plus initial draft event.
- `knowledge/events/{case_id}/{revision:06d}.json` — subsequent revision/review history.
- `projects/{project_id}/knowledge-references/{investigation_id}/{reference_id}.json` — reference-only receipt; at most one receipt per target investigation and version.
- `GET /api/projects/{project_id}/knowledge?q=...&scope=approved|own` — approved shared search or source-project management. Search uses NFKC/case-folded AND keyword matching (space-separated), not embeddings, semantic similarity or model ranking.
- `GET /api/projects/{project_id}/knowledge/{case_id}` — source project's case detail or current approved shared case.
- `POST /api/projects/{project_id}/knowledge/{case_id}/events` — source-project revision/review.
- `POST /api/projects/{project_id}/investigations/{investigation_id}/improvements/{improvement_id}/knowledge` — draft from a selected completed reflection.
- `GET/POST /api/projects/{project_id}/investigations/{investigation_id}/knowledge` — list historical/current reference receipts or register an approved case version.

## Scope and future work

Local synthetic shared store only. Existing analysis, iteration and improvement recipe source files are not changed. The reference case is not a verified production success, causal model, executable template or Skill. The current fixture supports production PDCA only; measurements/other data types do not become numerically validated through this library. Search is manual keyword retrieval; actual LLM context retrieval/recommendation and prompt integration are not connected. The cross-project demo uses the same synthetic source, not independent real factories. The local approval is not separate reviewer identity or role authorization.

Next: review authorized production data contracts and real evaluation, access-controlled search and source-level authorization, managed KB/Wiki ingestion of explicitly reviewed material, and a separate quality/compatibility gate to promote an analysis recipe or Skill into an executable asset. No automatic promotion, real LLM calls, AWS creation/deployment, production data or operational writes.
