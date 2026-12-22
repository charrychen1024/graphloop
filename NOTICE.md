# Notice and provenance

## Orca implementation

`orca/` is a packaged version of the GraphLoop local suite. Its Python engine, role prompts, examples, and screenshots were produced for this project. They are covered by the MIT license in `LICENSE`, except where a file says otherwise.

`orca/examples/color-contrast-page/` uses the locally installed Google Chrome only for its optional browser test. The page itself has no external runtime dependency.

## Multica export

`multica/` is an export of the **潮池** squad from a Multica workspace, dated 2026-12-22. It includes:

- the native `潮池.squad` package;
- the extracted `squad/` tree, which is the recommended reading entry;
- a configuration snapshot under `config/`;
- six PNG avatars under `avatars/`;
- the Graph Loop source, reducer, packaging script, and regression test under `graph-loop-source/`.

The export includes non-secret workspace, squad, member, and agent UUIDs. It does not include environment variables, private MCP configuration, or OAuth credentials according to its own README. The UUIDs are not credentials, but they refer to the source workspace and should be replaced when rebuilding the squad elsewhere.

The MIT license in `LICENSE` does **not** grant rights to the Multica team names, avatars, exported team instructions, or other third-party content in `multica/`. Those remain with their original authors. They are included here as a configuration and protocol reference.

## Names

Orca, Multica, Codex, Claude, OpenCode, and other product names are trademarks of their respective owners. This repository is not affiliated with or endorsed by those projects.
