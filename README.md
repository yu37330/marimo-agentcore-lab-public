# Factory AI Studio — marimo-agentcore-lab

An experimental, synthetic-data manufacturing analytics workbench built with marimo, Marimo Studio, FastAPI and React. It explores a human-in-the-loop workflow from dashboard analysis to continuous improvement and reusable knowledge.

日本語の製造業向け分析・改善ワークベンチの研究用PoCです。実データや実工場の運用を前提としません。

## Features

- Versioned analysis projects, immutable data snapshots, bookmarks and branching.
- marimo notebooks and Studio Prepared dashboards, reports and slides.
- Deterministic exploration, anomaly candidates and detector evaluation on synthetic production and measurement data.
- Collaborative investigations: hypotheses, evidence, human assessment and improvement proposals.
- Human-reviewed iterative notebook generation with explicit plan approval.
- Improvement Studio: hypothetical recovery comparisons, synthetic follow-up observations and PDCA.
- Reviewed reference-only improvement knowledge and keyword search across local projects.
- Advisory reference catalog, including production planning and Gantt design patterns (not a scheduling solver or implemented Gantt editor).

The default mode uses fixed rules and mock assistance, not a live LLM. AWS and Claude Agent SDK integration scaffolding is included but actual cloud/model invocation is not verified.

## Quick start

Python 3.12, uv and Node.js 22 are recommended. Use Linux/WSL for real Studio exports; native Windows supports backend tests and frontend builds but not the locked Studio dependency stack.

```bash
uv sync --frozen
uv run --no-sync pytest -q
uv run --no-sync python -m scripts.smoke_export
```

Start the following in separate terminals from the repository root:

```bash
uv run uvicorn agentcore.main:app --host 127.0.0.1 --port 8080
```

```bash
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

```bash
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173. Create an analysis project and run an example analysis. Use the saved analysis to start a collaborative investigation. Artifacts and records are stored locally under `.local/` and are excluded from Git. Initial dependency installation and Studio builds may require network access.

For the opt-in local iterative notebook export, set `FACTORY_ITERATION_EXPORT=1` before starting the Linux/WSL backend. See the iteration guide for constraints. Live Pair/Lens is a separate experimental local-only workflow.

## Documentation

| Guide | Description |
| --- | --- |
| [Architecture](docs/architecture.md) | Proposed architecture and security boundaries |
| [Investigation](docs/investigation.md) | Collaborative analysis and evidence |
| [Iteration](docs/iteration.md) | Human-approved notebook versions |
| [Improvement](docs/improvement.md) | Synthetic PDCA |
| [Knowledge](docs/knowledge.md) | Reviewed reference cases |
| [Reference catalog](catalogs/README.md) | Advisory research and design patterns |
| [Verification](docs/status.md) | Test scope and limitations |
| [Roadmap](docs/roadmap.md) | Future work |
| [AWS integration](docs/aws.md) | Unverified integration design, not deployment instructions for production |

## Safety and limitations

This is a research prototype, not production software. It has no production authentication, tenant isolation or arbitrary-code sandbox. Run only on loopback with synthetic data. Do not expose the backend or live notebook editor to the internet. Do not supply credentials or confidential data to notebook code. Mock recovery is not a physical simulation or a prediction of improvement; anomaly candidates are not causal findings. Human review in this lab is not operational authorization. No actual cloud deployment, production data or paid model invocation is required for the default demo.

## License

[MIT](LICENSE) for this project's original code and documentation. Third-party dependencies and upstream examples remain subject to their own licenses. External catalog links are references, not permission to reuse third-party content. This independent project is not affiliated with or endorsed by the referenced vendors.
