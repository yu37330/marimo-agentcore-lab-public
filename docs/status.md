# Verification and limitations

The initial public source snapshot includes the locally tested synthetic-data prototype. The preceding development checks reported 159 passing Python tests on Windows and WSL, a successful React build, and browser workflow checks for saved dashboards, fixed Lens revisions, collaborative investigation, approved notebook iteration, synthetic PDCA and knowledge references. These are local development results, not independent certification or production validation.

- Actual Studio Prepared exports were exercised on Linux/WSL using compatible locked packages. Not every menu or output format has been visually verified.
- Native Windows does not support the locked Studio dependency stack.
- Actual Claude/Bedrock/AgentCore invocation, AWS deployment, real manufacturing data, production authorization and isolated arbitrary code execution are not verified.
- Planning/Gantt entries are advisory design references, not an implemented solver.
- Improvement comparisons are fixed hypothetical calculations and separate synthetic observations, not measured intervention effects.
- Knowledge search is keyword-based and reference-only. No automatic promotion to executable recipes or managed knowledge bases.
- Interrupted execution recovery and multi-worker production operation remain future work.

Reproduce local checks with the commands in the README. See the individual design guides for feature-specific limits.
