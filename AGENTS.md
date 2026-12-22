# GraphLoop repository guide

This repository contains two independent implementations of the same five-role Graph Loop:

- `orca/` — Orca runtime. The executable `gl` and all Orca instructions live in this subdirectory. Run commands from `orca/`, not from the repository root.
- `multica/` — Multica squad export. Start with `multica/squad/SQUAD.md`; the protocol, reducer, and tests are in `multica/graph-loop-source/`.

Rules for agents working in this repository:

1. Do not mix the two variants' state. `.graphloop/` and `artifacts/` belong to `orca/`; Multica issues and `gl_state` belong to `multica/`.
2. If the user asks to run GraphLoop, first ask which variant and which target project. Then follow that variant's README and role boundaries.
3. Do not put credentials, runtime state, `.graphloop/`, `artifacts/`, or private MCP/OAuth configuration into the repository.
4. Preserve the role boundaries: the coordinator does not write plans/code/findings/verdicts; the auditor is read-only; only the gatekeeper signs off; only the builder changes code.
5. Before proposing a release, run the checks in `CONTRIBUTING.md`.
