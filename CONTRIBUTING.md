# Contributing

## Layout

- `orca/` — Orca runtime, `gl` CLI, state machine, role prompts, examples.
- `multica/` — exported Multica squad; start from `multica/squad/SQUAD.md`.
- Root docs — cross-variant overview, provenance, and repository policy.

Keep the two variants separate. Do not add Orca runtime state to `multica/`, and do not make `multica/` depend on the Orca `gl` CLI.

## Checks

From the repository root:

```bash
cd orca
./gl selftest
python3 -m unittest discover -s examples/contrast-checker/tests -v
node --test examples/color-contrast-page/tests/contrast.test.cjs

cd ../multica/graph-loop-source
python3 -m unittest -v test_graph_loop.py
```

The optional Chrome test is run from `orca/`:

```bash
node --test examples/color-contrast-page/tests/browser.test.cjs
```

## Rules

- Do not commit credentials, `.env` files, `opencode.json`, `.graphloop/`, `artifacts/`, `STATUS.md`, or private MCP/OAuth configuration.
- Do not weaken the role boundaries: coordinator routes; planner writes plans; auditor is read-only; gatekeeper is the only signer; builder is the only code writer.
- Preserve the 2/2/3/2 caps and the evidence/snapshot requirements unless a protocol change is explicitly proposed.
- If you change a role prompt, schema, graph transition, or reducer, update the corresponding README and tests.
- For Multica changes, update both `squad/skills/` and `graph-loop-source/` if the source and packaged copy are meant to stay in sync.
- Keep examples reproducible; record the exact command and expected result.

## Pull requests

Describe which variant changed, which role boundary or protocol edge is affected, and the commands you ran. Small documentation fixes can be direct PRs; protocol/state-machine changes should include a failing test first.
