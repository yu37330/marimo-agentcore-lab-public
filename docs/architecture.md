# Architecture

```mermaid
flowchart TD
    P[Optional parent dashboard / authentication] -->|iframe 1| R[Example Fargate React tab]
    R -->|POST analyze| B[Example Fargate FastAPI]
    B -->|IAM InvokeAgentRuntime| A[AgentCore microVM per analysis]
    A --> C[Claude Agent SDK: validated plan]
    C --> M[marimo notebook]
    M --> E[Studio Prepared Export]
    E -->|write| S[(Private S3)]
    B -->|stop after response| A
    R -->|iframe 2| B
    B -->|IAM GetObject| S
```

## Security boundary

- This lab has no browser authentication. Bind to loopback locally. Never expose it as-is.
- Parent iframe authentication alone is not access control. Production must use the an authenticated reverse proxy/authorization on **every** Fargate API and artifact request. If users have different data access, authorize each analysis UUID before serving.
- The app uses ECS task role, not access keys. Bucket block public access. Restrict writer to artifacts/workspaces prefixes, reader to artifacts only; scope by site/user in production.
- Generated JS on a dedicated origin (same Fargate possible via host routing). Parent and app origins must both be allowed by frame-ancestors. Cookies must not be shared with artifact origin. Use CSP restrictions and review egress. Sandbox compatibility requires browser verification.
- No arbitrary agent-authored Python/JS execution in this initial PoC. The SDK selects a validated dimension; trusted notebook and official Studio starters generate views. marimo-pair and open-ended code generation are future isolated-runtime experiments. Keep synthetic data until production security review.
- Prepared state matrix is finite; unseen conditions require another analysis. No direct session endpoint or persistent websocket.
- S3 workspace save is not restore/resume. Each analysis has new UUID/runtime session.
- BFF request is synchronous for first PoC. Long-running jobs, durable status, SSE, timeout limits, rate limits, audit, manifests and versioned publish are production work.

## Project library (Phase 1A)

- projects/index/{project_id}.json: named project header.
- projects/{project_id}/runs/{analysis_id}.json: successful run record, prompt, validated plan, input SHA-256 and parent run ID.
- projects/{project_id}/bookmarks/{bookmark_id}.json: a named reference to an existing view, not a copy or rerun.
- Follow-up runs verify and restore the prior CSV snapshot and validated plan, then use the current trusted notebook template. Existing artifacts are immutable by analysis ID.
- Read history and bookmarks without invoking AgentCore. Local shared scope only by default; AWS requires explicit PROJECT_LIBRARY_SCOPE=shared plus upstream protection and equal access rights. User/tenant authorization and exact old-code rerun are future work.

## Simulation adapter and quality gate

The demo engine in examples/mock_simulator.py is a pure, deterministic shortfall-recovery model. It deliberately does not model actual equipment, downtime, yield, capacity, or process dynamics. It is a stand-in for a future validated computation service.
- Structured AnalysisPlan selects descriptive analysis or mock simulation, with a validated integer recovery percentage.
- In optional Claude mode, in-process SDK MCP tools expose bounded aggregate data and mock calculation only. Arbitrary shell/Python is not enabled. Real model invocation and live marimo pair remain unverified.
- The notebook and helper are trusted templates. Input snapshot, plan and helper content hashes are embedded into a cell and checked on execution to reduce stale cross-run cache risk.
- Prepared simulation report and dashboard manifests are checked against independent calls to the deterministic engine before publication. Descriptive report source values are checked against the input and grouping. Slides and PDFs still need visual/content QA before production.
- The current prototype is synthetic data only. Replace the adapter with typed, authorized simulation services after model validation; do not reinterpret gap recovery as downtime or yield improvement.

## Auto exploration and live authoring

Exploration runs the deterministic policy in a trusted marimo template. It profiles data, compares positive-gap concentration across dimensions, selects the largest eligible focus, drills into the remaining axes, and emits a trace and next evidence request. A source manifest gate compares the exploration report projected by both React and Typst with the independent engine. New views use the official installed Studio starters, preserving the frontend dependency lock.

Live Pair reads notebook state and Lens context through an explicit local server URL and session. Lens is automatically mounted in the Studio live editor; it is not a static Prepared feedback bridge. The bounded Claude tool catalog includes explore_production. Real LLM tool choice, automated cell editing, user selection-to-revision, production session auth and isolation remain separate milestones.

## Daily anomaly monitoring

The full dated CSV is a single immutable analysis snapshot (existing SHA-256 contract). A root run creates the deterministic synthetic 15-day dataset; existing non-temporal analysis paths use the latest day only. Branches retain the parent's exact bytes; undated snapshots produce not-evaluable temporal findings. No observed company history is invented or fetched.

The deterministic anomaly engine aggregates plan and actual by day and selected axis, then compares signed shortfall rate against the median and MAD over the preceding 14 calendar days (at least 7 positive-plan observations). The scale floor is 2 percentage points; the one-sided rule requires score >=3.5 and increase >=5 percentage points. This is an uncalibrated demo rule. Missing current observations, zero plan or insufficient history are reported separately. The highest-score candidate is drilled down using observed latest-day gaps. The bounded MCP tool returns evidence, not causal claims. The Studio dashboard and Typst source report are checked against the engine before publication. The fixture date is fixed, not a live clock or schedule.

## Monitoring catalog and investigation gate

The local-only monitor endpoint and CLI use a fixed synthetic source. They truncate it to the selected observation date, select an allowlisted versioned detector, and write an immutable claim keyed by the snapshot SHA-256, date, dimension, detector ID, render policy and pipeline version. A matching claim prevents concurrent and subsequent duplicate investigations. Completed and failed checks have separate immutable records. A process interrupted after claiming remains in the running/needs-review state; no implicit retry or lease expiry is implemented.

The two catalog entries are the daily upward shortfall-rate median/MAD rule and a three-consecutive-calendar-day confirmation policy that reuses that rule with each day's own historical baseline. Missing observations or insufficient history prevent confirmation. A nonflagged result is not a guarantee of normal equipment. These demo policies are not calibrated, independent detectors of physical faults.

A scan does not execute drilldown. Only a positive candidate count opens the deterministic investigation gate. The optional artifact path uses a trusted anomaly Notebook, the official installed React/Typst/Reveal starters, the existing Prepared quality gate and a fixed AnalysisPlan. It does not invoke the natural-language planner or Bedrock; all checks have zero LLM calls. The exporter independently recomputes the deterministic findings for the artifact. A result is accepted only with the expected plan, ID, digest and three views. The monitor API is disabled in an AWS-configured environment. Monitoring history is separate from the existing analysis-project library; no cloud scheduler, notification sink, production data adapter or automatic retry has been deployed.

## Auto Research and fixed-window CUSUM

The research policy profiles the immutable validated production snapshot, derives per-group eligibility from dated positive-plan observations, runs at most three registered temporal methods, and stores a comparison matrix, numeric evidence, input profile, decisions and drilldown. Only when all temporal methods are unavailable may it run the cross-sectional concentration fallback. If temporal methods run but find no candidates, investigation stops. Focus selection uses a fixed priority (daily MAD, CUSUM, consecutive confirmation), then the chosen method's internal score. Scores of different methods are not directly comparable and their shared-data evidence is not independent. Unsupported sensor/yield inputs remain explicitly unimplemented.

CUSUM is an actual one-sided cumulative-sum calculation with a seven-calendar-day complete monitor window and a separate preceding fourteen-calendar-day fixed baseline (minimum seven valid days). It uses robust median/MAD scale, floor 2 pp, k=0.5, h=5 and flags only the target-day cumulative score. It is recomputed within the finite window rather than maintaining a persistent production chart; the first threshold crossing is not an estimated change onset. Missing data is not normal. All parameters and thresholds are synthetic-demo defaults.

Research uses the existing Studio 0.4.2 official React/Typst/Reveal starters and quality gate; the notebook signature includes every trusted helper. The detector catalog, monitor API/CLI, plan schema and bounded SDK tool expose the CUSUM entry. The research MCP tool returns bounded evidence. Actual LLM routing, secure dynamic Notebook authoring, production calibration and scheduled monitoring remain future work.

## Detector evaluation workbench

The benchmark reuses the existing fixed detector catalog as a read-only offline evaluation; it is separate from analysis-project snapshots and monitoring claims. The deterministic fixture has seven scenarios (normal, spike, step, mild step, gradual, missing shift, volume change) and disjoint selection (11,23) / heldout (101,103,107) seeds. Each case has 28 warm-up and 14 evaluated calendar days for two equipment groups. Labels identify injected positive shifts, including missing observations. All methods use identical case observations. Each evaluation call receives only CSV observations through that day, never the labels or future rows. The evaluation log distinguishes TP/FP/TN/FN and positive/negative non-evaluable states. Episode detection is counted once per case/group; the current fixtures have at most one continuous positive episode per group. Delays are calendar days to the first true-positive alert within the episode and reported for detected episodes only.

Select one existing policy using the predeclared weighted loss on selection seeds, before calculating the heldout metrics. No actual threshold tuning, policy replacement, alert scheduling or LLM calls. Save the complete synthetic fixture, protocol, predictions, metrics, notebook and helper digests to a new local folder. Optionally use installed official Studio starters to export the benchmark report; verify the projected values against the independently calculated report. Seed separation tests generalization only within this synthetic generator, not new factories or independent time-series samples.

## Hybrid detector and alert lifecycle evaluation

This is an offline workbench, not an operational catalog update. Hybrid OR combines valid MAD/CUSUM candidates. Hybrid Gate also requires the CUSUM report's current-day delta >= 2.5 pp (using its four-decimal rounded evidence); MAD candidates are unaffected. A single valid component can determine a daily status; the component route and suppressed CUSUM evidence are logged. Neither component valid means not evaluable. A hybrid non-candidate with only one valid component cannot clear an open alert.

The immutable AlertState transition accepts exactly one consecutive ISO calendar day. Candidate opens a new episode or continues an existing one; only opening is a notification candidate. Two consecutive evaluable non-candidate days clear the rule episode. Missing or partial evidence resets the clear streak and preserves an open state. This is rule-level clearance, not physical recovery. Replay records transitions per case, method, group and date; no actual notifications, production state database, restart/reconciliation or scheduler is connected.

The new protocol has 40 cases, disjoint prior/selection/heldout seeds and an additional five-day shift/recovery scenario. Daily selection uses the same predeclared hypothetical loss, not an episode-level objective. Compare daily false positives separately from false opening events, notification episode recall/delay, clearance during positive labels, and open episodes at end of observation. Labels/future rows do not enter detector or state transition functions. All five methods receive the same synthetic observations. Store fixture, config, predictions, report and source hashes; use the locked official Studio starters and existing static report quality gate.

## Typed measurement snapshots

Measurement Auto Research is an explicit local-only synthetic root dataset, not a silent enrichment of production CSV. The versioned JSON bundle declares its target date and equipment universe, and independent quality/day, cycle-sample and synchronized sensor-sample collections. Pydantic validates keys, dates, finite values, units-by-field, bounds, duplicate observations and count relationships. Unknown/unsupported fields and future observations are rejected. Missing sensor fields use explicit null; no zero imputation. The contract is not a production ingestion pipeline.

The registered deterministic analysis functions evaluate applicability per equipment. Quality p-chart compares daily fraction defective against the past weighted center and an n-dependent upper three-sigma normal-approximation limit. Cycle tail compares current empirical median and exceedance of baseline P95. Sensor PCA fits centering/scaling and two components on complete baseline observations only, projects current observations and evaluates squared prediction error against a baseline P99/floor threshold. It does not detect all possible changes within the retained subspace; the rules, sampling assumptions and thresholds require validation. The notebook projects separate measurement-specific graphs and evidence, never equating scores or inferring causes. Quality history is plotted retrospectively using the target-day fitted baseline.

Project routes allow explicit dataset=measurements for a new root; parent runs restore measurements.json by SHA-256 instead of sample.csv. Fixed supported prompts bypass the natural-language planner, even in Claude-configured environments, and return mode=demo. The project API and runtime both reject measurement execution in AWS-configured environments. Existing production roots, plans and monitoring are unchanged. The same immutable project history and bookmarks, official Studio starters, prepared output quality gate and local artifact serving are reused. All helper source is included in the notebook fingerprint. No real data connector, arbitrary prompt, model invocation or automatic monitor promotion.

## Lens/Pair revision workbench

A fresh authenticated loopback Studio workspace is built from trusted source and the exact synthetic measurement fixture. Existing measurement project data can be reused only if it matches that fixture; stored user-authored notebook source is not executed by the export path. A fixed request catalog selects one equipment. Lens supplies the selection producer cell and captured code hash; Pair reads the live cell and verifies the original template, request revision and current code before performing a validated edit. A separate invocation verifies the executed report and chart title against the trusted independent engine, then reveals the updated cell and resolves the Lens request. For marimo 0.25.2 the installed document code_hash helper supplies the protocol-compatible hash because NotebookCell has no code_hash property. The script is version-specific and must be reviewed on upgrades.

The edit is a single supported revision in a dedicated trusted synthetic notebook; it is not arbitrary code isolation. The local receipt links the request, selection, cell and data SHA-256. Prepared artifacts are regenerated from the trusted template with the verified focus rather than replaying potentially arbitrary live notebook code. Static view values are checked against expected metrics. The receipt is a local audit record, not a signed security attestation. The existing project/monitor APIs and AWS configuration are unchanged. Browser session lifecycle, persistent project revisions and approved reusable templates remain separate future work.

## Revision lineage and reviewed template versions

A trusted local CLI imports one completed Lens workbench receipt into an existing measurement project as a child run. The original project/run and artifact remain untouched. Import verifies the parent identifier and exact synthetic snapshot, the stored focus cell, the allowed note, completion revision and recomputed report. The import run ID is deterministic over project, parent and receipt digest, with a create-only claim preventing repeated generation. A failed/interrupted claim requires manual inspection. Receipts are local evidence, not signed attestations; arbitrary saved source is not executed.

Each quality revision records its parent, recipe digest, and either the Lens request/receipt or template version. The fixed recipe fingerprint covers the trusted notebook, engines, relevant source and dependency declarations/lock (normalizing text line endings). A template is an immutable project-scoped version, with optional supersedes and a fixed equipment focus. An independent create-only local review record enables execution. Approval never carries to another version. Older compatible approved versions remain explicitly selectable. Changes to the fingerprint block reuse until a new verified version is registered and reviewed. The runtime independently checks the requested recipe and parent snapshot before executing a bounded fixed analysis, uses the installed official Studio starters and Prepared quality checks, and publishes a new run. No LLM invocation is needed.

The UI adds registration, local review and re-execution to the existing measurement project. It is a synthetic-only prototype; no production identity/authorization, role-separated approval, revocation, true general live-session manager, arbitrary source promotion or actual multi-factory reuse. The template endpoints are disabled with AWS configuration.

## Managed local live workbench

The optional single-process Linux BFF controller creates a fresh trusted synthetic workspace from the selected measurement run, checks its data digest, creates/builds an official Studio starter, and launches an authenticated loopback editor in an owned process group with a GNU timeout hard cap of 600 seconds. Credentials are not intentionally passed to the live child; a limited environment allowlist is used. The server does not accept caller-supplied filesystem paths, ports, code, or Pair session IDs. It binds the intended session from the actual notebook listing and uses the existing fixed Lens/Pair revision function. The live API defaults off, rejects cloud configuration, non-loopback clients/Host and cross-origin browser requests. Token URLs are returned only in local no-store responses and not persisted by the UI. This is not a sandbox or production authentication: the interactive editor executes code under its OS account and filesystem access is not isolated.

States are ready, edited, saved, closed, expired and failed. One active workspace per single-worker BFF; duplicate start for the same parent reuses it. On unknown edit failure stop rather than automatically retry. Save first stops the editor, then imports the verified receipt and regenerates Prepared artifacts using the existing trusted recipe path. Repeated save of the completed session returns the existing run. BFF lifespan shutdown stops its owned process; the timeout bounds runtime even if the BFF disappears. Workspaces remain local; controller state is not restored after restart. The React editor opens in a separate tab, not an arbitrary same-origin live iframe. This is a bounded synthetic demonstration, not AWS deployment, dynamic user-authored code or a complete live session service.
