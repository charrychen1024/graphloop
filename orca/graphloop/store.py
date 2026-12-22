from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


EXCLUDED_DIRS = {
    ".git",
    ".graphloop",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}

EXCLUDED_FILES = {
    ".DS_Store",
    "STATUS.md",
}

EXCLUDED_TOP_DIRS = {
    "artifacts",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def json_load(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def json_save(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def hash_json(data: Any) -> str:
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


@dataclass
class Context:
    root: Path
    asset_dir: Path
    graph_path: Path
    team_path: Path
    roles_dir: Path
    schemas_dir: Path
    runtime_dir: Path
    state_path: Path
    journal_path: Path
    inbox_dir: Path
    outbox_dir: Path
    batches_dir: Path
    artifacts_dir: Path
    snapshots_dir: Path
    objects_dir: Path
    baseline_path: Path
    status_path: Path
    escalation_path: Path

    @classmethod
    def for_root(cls, root: Path, asset_dir: Path | None = None, runtime_dir: Path | None = None) -> "Context":
        root = root.resolve()
        asset_dir = (asset_dir or Path(__file__).resolve().parent).resolve()
        runtime_dir = (runtime_dir or (root / ".graphloop")).resolve()
        return cls(
            root=root,
            asset_dir=asset_dir,
            graph_path=asset_dir / "graph.json",
            team_path=asset_dir / "team.json",
            roles_dir=asset_dir / "roles",
            schemas_dir=asset_dir / "schemas",
            runtime_dir=runtime_dir,
            state_path=runtime_dir / "state.json",
            journal_path=runtime_dir / "journal.jsonl",
            inbox_dir=runtime_dir / "inbox",
            outbox_dir=runtime_dir / "outbox",
            batches_dir=runtime_dir / "batches",
            artifacts_dir=root / "artifacts",
            snapshots_dir=root / "artifacts" / "snapshots",
            objects_dir=runtime_dir / "objects",
            baseline_path=runtime_dir / "baseline.json",
            status_path=root / "STATUS.md",
            escalation_path=runtime_dir / "ESCALATION.md",
        )

    @classmethod
    def default(cls) -> "Context":
        return cls.for_root(Path(__file__).resolve().parent.parent)

    def ensure_layout(self) -> None:
        for path in (
            self.runtime_dir,
            self.inbox_dir,
            self.outbox_dir,
            self.batches_dir,
            self.artifacts_dir,
            self.snapshots_dir,
            self.objects_dir,
        ):
            ensure_dir(path)

    def rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def resolve(self, raw: str) -> Path:
        path = Path(raw)
        if path.is_absolute():
            return path
        return (self.root / path).resolve()


def load_graph(ctx: Context) -> dict:
    return json_load(ctx.graph_path)


def load_team(ctx: Context) -> dict:
    return json_load(ctx.team_path)


def state_exists(ctx: Context) -> bool:
    return ctx.state_path.is_file()


def load_state(ctx: Context) -> dict:
    return json_load(ctx.state_path)


def save_state(ctx: Context, state: dict) -> None:
    state["updated_at"] = now_iso()
    json_save(ctx.state_path, state)


def append_journal(ctx: Context, entry: dict) -> None:
    ctx.runtime_dir.mkdir(parents=True, exist_ok=True)
    payload = {"ts": now_iso(), **entry}
    with ctx.journal_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def read_journal(ctx: Context, limit: int = 30) -> list[dict]:
    if not ctx.journal_path.is_file():
        return []
    rows: list[dict] = []
    with ctx.journal_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows[-limit:]


def _is_excluded_dir(name: str, path: Path, ctx: Context) -> bool:
    if name in EXCLUDED_DIRS:
        return True
    if path == ctx.root and name in EXCLUDED_TOP_DIRS:
        return True
    return False


def workspace_manifest(ctx: Context) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for base, dirs, files in os.walk(ctx.root):
        base_path = Path(base)
        dirs[:] = sorted(d for d in dirs if not _is_excluded_dir(d, base_path, ctx))
        for name in sorted(files):
            if name in EXCLUDED_FILES:
                continue
            path = base_path / name
            if path.is_symlink():
                continue
            try:
                rel = path.resolve().relative_to(ctx.root).as_posix()
            except ValueError:
                continue
            manifest[rel] = sha256_file(path)
    return manifest


def write_baseline(ctx: Context) -> dict:
    manifest = workspace_manifest(ctx)
    ensure_dir(ctx.objects_dir)
    for rel, digest in manifest.items():
        target = ctx.objects_dir / digest
        if target.is_file():
            continue
        source = ctx.root / rel
        try:
            shutil.copyfile(source, target)
        except OSError:
            continue
    data = {"created_at": now_iso(), "files": manifest}
    json_save(ctx.baseline_path, data)
    return data


def load_baseline(ctx: Context) -> dict:
    if not ctx.baseline_path.is_file():
        raise FileNotFoundError(f"baseline 不存在：{ctx.baseline_path}")
    return json_load(ctx.baseline_path)