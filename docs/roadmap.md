# Factory AI Studio — development roadmap

## Product goal
現場が自然言語でデータを理解し、有用な分析を業務資産として蓄積する。後から検証済みの計算エンジンを組み合わせ、改善策の実験・意思決定へ発展させる。

## Architecture decisions
- 既存Fargate / React / FastAPIは画面管理・API・成果物配信を担当。
- AgentCoreは新しい分析・生成・再分析時だけ起動し、Studio Prepared成果物をPrivate S3へ保存する。
- marimo Notebookは分析の再現単位、Studio Viewは画面・資料の表現単位。
- 分析結果の固定保存と、承認済みテンプレートの再実行は別機能とする。
- 既存のSimPy、GA、Optuna、DDMRPは検証済みの計算サービスとして接続する。毎回シミュレーターを生成しない。
- 認証は既存アプリの境界を再利用するが、ユーザー/工場別の認可は別途必要。生成コードは強いAWS権限と隔離する。

## Phases
| Phase | Scope | Acceptance |
| --- | --- | --- |
| 0 | 技術PoC | marimo/StudioでReact・PDF・Slidesを生成し静的閲覧 |
| 1A | 分析プロジェクト・分岐・保存 | 履歴復元、同じデータの再分析、画面保存、閲覧時LLM不要 |
| 1B | 自律分析 | 隔離したmarimo pairでNotebook操作、EDA、コード検証、Studio生成 |
| 2 | 自動分析 | 定型実行、異常検知、失敗記録、差分通知 |
| 3 | 現場主導 | 自然言語の追加分析、View修正、選択箇所から指示 |
| 4 | 分析資産管理 | 個人/工場/全社権限、承認、バージョン、再実行 |
| 5 | Simulation Lab | 既存計算エンジンの入力契約とシナリオ比較 |
| 6 | Decision support | 仮説立案・実験・評価・人間の承認 |

Phase 1A is deliberately a deterministic synthetic-data milestone. It is not live kernel restoration or arbitrary AI analysis.

## Next incremental milestones

- Implemented bounded Phase 1B tool integration and an early Phase 5 mock adapter: structured analysis/simulation intent, read-only production inspection, mock shortfall experiment, Prepared artifact quality gate.
- Next: controlled live marimo pair session lifecycle and code-mode smoke test, isolated open-ended notebook authoring, then verified domain analysis tools and schedule execution.
- Simulation implementation is intentionally mocked. Real SimPy/GA/Optuna/DDMRP services are future integrations; no physical prediction is asserted.

## Autonomous exploration / latest compatible templates

- Mock exploration selects the investigation dimension and group from the input, drills down and saves evidence plus the next verification action. This is deterministic, not open-ended LLM research.
- Adopt the latest stable compatible Studio 0.4.2 + Lens 0.2.6; keep marimo 0.25.2 and export 0.2.x as required by Studio. Do not force marimo 0.26.1 or export 0.3.0.
- Use official packaged Studio/Lens Skills and installed Pair CLI help; preserve official starter structure and project-specific domain skill. Live Lens agent feedback and full AgentCore orchestration remain separate from static export.

## Daily monitoring milestone

The first time-series anomaly candidate detector, deterministic post-detection drilldown, factory-anomaly skill, and actual Studio exports are now implemented on synthetic history. Next: make reusable validated monitoring templates executable without LLM, add daily/triggered execution with idempotency and notification, and extend the detector catalog (yield, cycle time, inventory, change points) with backtesting/calibration. Continue official Studio/Lens authoring integration; do not interpret a mock signal as root cause or automated equipment control.

## Monitoring catalog / alert-gated investigation milestone

Implemented the local single-tick monitor with versioned detector catalog (daily MAD and three-day confirmation), candidate-only deterministic investigation and optional real Studio output, immutable execution history and duplicate/concurrency protection, and a monitoring UI. New factory-monitoring skill describes the boundaries. Next: extend the catalog with genuinely different detectors on suitable synthetic/validated signals (yield and cycle time, change-point/CUSUM), add historical calibration and false-positive evaluation, reusable monitoring configurations, safe retry/recovery and an approved scheduler/notification adapter. Connect the investigation to an actual isolated marimo Pair/LLM workflow after authorization and sandbox validation. The current monitor is not scheduled or deployed on AWS.

## Auto Research milestone

- Added a real finite-window one-sided CUSUM detector and registered it in the existing monitoring catalog.
- Implemented deterministic data profiling, per-method eligibility, bounded hypothesis comparison, evidence recording, focus selection, descriptive fallback and stopping conditions. Reuses the existing analysis library, official Studio/Lens tooling and validation gate.
- Next: historical labeled synthetic scenarios and detection-quality evaluation (false positives, detection delay, missingness, drift); typed measurement-specific inputs for yield/cycle time and multivariate methods. Then wire actual isolated Pair/LLM research, Lens selection-to-revision and validated reusable analysis templates. The current policy is not an autonomous LLM research system.

## Detector Evaluation Lab milestone

Added reproducible synthetic chronological replay, non-evaluable-aware metrics, episode detection/delay, separate selection and heldout seeds, and candidate selection using an explicitly assumed cost. The workbench preserves labels, observations and decisions for audit and reuses Studio templates. The actual monitor catalog/thresholds and Auto Research priority are unchanged.

Next: evaluate alert lifecycle and CUSUM recovery/hysteresis policies against single-spike residual alerts, design missingness-safe detector fallback, then evaluate candidate policies with separately registered scenarios and fresh heldout seeds. Extend typed production measurement contracts for yield/cycle time and multivariate techniques. Use a separate review/approval step to promote a candidate; retain Lens/Pair and real isolated agent milestones.

## Alert Policy Lab milestone

Added two experimental MAD/CUSUM policies and a deterministic alert lifecycle, evaluated against three existing rules on a new 40-case synthetic protocol with recovery and missingness scenarios. Candidate selection is based on a fixed hypothetical daily loss; episode events are evaluated separately. Existing operational monitor IDs, settings and Auto Research priorities are untouched.

Next: review the experimental winner with an independent labeled protocol (including multiple episodes, longer drifts, sampling gaps and a range of false-alert costs); design a persistent idempotent per-project/group/policy state store and a transactional notification outbox; allow explicit approval for catalog promotion. Also prioritize measurement-specific contracts and real isolated Pair/Lens authoring. Do not tune against the newly observed heldout results or automatically promote the candidate.

## Measurement Auto Research milestone

Added versioned typed measurement snapshots and per-equipment applicability for quality p-chart, cycle tail/median comparison and PCA residual monitoring. Separate synthetic measurement root and same-snapshot rerun in project UI/API; actual official Studio artifacts with plots, evidence and candidate-specific next checks. Existing production monitoring remains unchanged. Next: develop labeled measurement evaluation fixtures (including product-mix confounding, sampling drift, small sample counts and sensor missingness), add additional multivariate/quality methods after evaluation, and design a real connector and isolated agent workflow. Prioritize actual Lens selection-to-revision rather than expanding endless synthetic detector types. No actual LLM, AWS or production monitor integration.

## Lens / Pair revision milestone

Actual live selection and chat request, bounded mock routing, version-checked Pair cell edit, runtime verification and Lens resolution have been exercised on synthetic quality data. The local revision lab reconstructs an immutable-input static view using official Studio starters. Next: integrate controlled live session opening and revision lineage into the existing project UI; register versioned reusable view/analysis templates with review; expand approved edit intents (grouping, filter, layout), then add isolated Claude authoring. Preserve existing operational monitor policies and no automatic promotion.

## Revision and reusable template milestone

Link verified Lens workbench receipts to immutable child runs in the existing measurement project. Register fixed quality-focus recipes as explicit versions, require local review and matching source/dependency fingerprints, and re-execute approved versions on a selected compatible snapshot without LLM. Reuse official Studio generation and quality checks. This is a local synthetic workflow, not a production approval system. Next: integrate authenticated live-session start/stop and receipt handoff into React; generalize reviewed recipe parameters and display intents, add template comparison/revocation and production authorization before sharing, then connect an isolated Claude workflow and real data connectors.

## Managed live workbench milestone

Connect the existing project UI to a dedicated local Studio editor lifecycle and the real Lens/Pair fixed edit workflow. Save verified revisions back to the existing project library using trusted reconstruction. Next: design isolated runtime/authorization and persistent recovery, support multiple approved typed view intents, and parameterize reviewed templates for compatible new data. Keep the official Studio starter and Skill versions compatible. Do not deploy this local editor publicly.

## Reference & Design Catalog

Added offline searchable reference, analysis, visualization, template and skill catalogs. Existing PoC behavior unchanged. Reference priority is a design judgment; external examples require independent compatibility, license and quality checks before implementation. The next AWS/Claude integration should load only selected reviewed guidance, not execute external code or bypass approved recipe checks.

## Production planning design references

Added planning/scheduling references and proposed analysis, visualization and template patterns inside the existing five catalogs, plus a typed-data-contract design guide and planning visualization Skill. Start future implementation with a read-only Plotly resource/plan-vs-actual Gantt and independent validation of existing calculation outputs. Review external dependencies, commercial feature boundaries, and live/Prepared compatibility before considering interactive scheduling changes. No solver, runtime or production mutation is introduced.

## Collaborative Analysis & Improvement milestone

Added local synthetic investigation workspace launched from an existing saved dashboard, source snapshot metadata, append-only notes/hypotheses/analysis evidence/user assessments/improvement proposals, and React timeline. Reuses trusted typed measurement/production engines; no arbitrary NL code execution. Persisted records resume without rerunning analysis. Next: link repeated investigation steps directly to versioned marimo/Pair/Studio/Lens runs; add authorized Dataset Registry/connector, real isolated Claude collaboration, reviewed improvement experiments and measured outcomes. Do not confuse proposals with implemented actions or simulated outcomes with real effects.

## HITL iterative analysis milestone

Add deterministic analysis-plan proposals, human revise/approve/reject, separate explicit Notebook execution, immutable start/finish and versioned evidence. Each approved step generates a real fixed marimo Notebook and verified Studio Prepared dashboard on the same synthetic snapshot, preserving notebook lineage and prior evidence. Next: actual isolated Claude evidence-driven proposals, typed live Pair/Lens changes, authorized data registry and reviewed improvement experiments/observed outcomes; no automatic promotion or operational writes.

## Improvement Studio milestone

Add a proposal-scoped PDCA journal: typed scenario design/review, explicit fixed recovery-model comparison, human selection/hold, demo-only trial record, separate later synthetic observation and outcome review, next plan version. Preserve original investigation and Notebook history. Next: typed real simulation/optimization connector, cost/constraint checks, real approved followup snapshot and causal evaluation, trial-abort workflow, reviewed knowledge promotion and authorization. No actual operational changes.

## Continuous Improvement Knowledge Base milestone

Added reference-only versioned cases derived from completed synthetic PDCA reflections, exact source/evidence and version digests, human review/revision/withdrawal, keyword search and cross-project investigation reference receipts. Target evidence remains independent; no automatic execution or promotion. Next: production authorization and source-scoped retrieval, real validated outcome contracts, isolated actual Claude context retrieval, approved KB ingestion and separately validated recipe/Skill promotion.
