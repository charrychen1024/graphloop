from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from . import store


class OrcaError(Exception):
    pass


def available() -> bool:
    return shutil.which("orca") is not None


def _run(args: list[str], cwd: store.Context, timeout: int = 180) -> tuple[int, str, str]:
    if not available():
        raise OrcaError("找不到 orca CLI；先在 Orca 应用里确认 CLI 可用")
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd.root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise OrcaError(f"orca 命令超时：{' '.join(args)}") from exc
    return proc.returncode, proc.stdout, proc.stderr


def parse_json_output(stdout: str) -> Any:
    text = stdout.strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                pass
    raise OrcaError(f"orca 返回的不是 JSON：{text[:400]}")


def run_json(ctx: store.Context, args: list[str], timeout: int = 180) -> dict:
    code, stdout, stderr = _run(args, ctx, timeout=timeout)
    if code != 0:
        raise OrcaError((stderr or stdout or f"orca 退出码 {code}").strip())
    data = parse_json_output(stdout)
    if isinstance(data, dict):
        return data
    return {"result": data}


def extract_ids(obj: Any) -> dict[str, str]:
    found: dict[str, str] = {}

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                normalized = {
                    "taskId": "task_id",
                    "task_id": "task_id",
                    "dispatchId": "dispatch_id",
                    "dispatch_id": "dispatch_id",
                    "runId": "run_id",
                    "run_id": "run_id",
                }.get(key)
                if normalized and isinstance(item, str) and item and normalized not in found:
                    found[normalized] = item
                if key in {"task", "dispatch", "run"} and isinstance(item, dict) and isinstance(item.get("id"), str):
                    normalized = {"task": "task_id", "dispatch": "dispatch_id", "run": "run_id"}[key]
                    if normalized not in found:
                        found[normalized] = item["id"]
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(obj)
    return found


def extract_terminal(obj: Any) -> str | None:
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"terminal", "terminalHandle", "terminal_handle"} and isinstance(item, str) and item.startswith("term_"):
                    found.append(item)
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(obj)
    return found[0] if found else None


def worker_terminal(ctx: store.Context, dispatch_id: str) -> str | None:
    data = run_json(ctx, ["orca", "orchestration", "worker-show", "--dispatch", dispatch_id, "--json"], timeout=30)
    return extract_terminal(data)


def create_run(ctx: store.Context, objective: str, dry_run: bool = False) -> dict:
    args = ["orca", "orchestration", "run-create", "--objective", objective, "--json"]
    if dry_run:
        return {"dry_run": True, "args": args, "run_id": None}
    data = run_json(ctx, args)
    ids = extract_ids(data)
    return {"dry_run": False, "args": args, "run_id": ids.get("run_id"), "raw": data, "ids": ids}


def _role_spec(ctx: store.Context, role: str, meta: dict) -> str:
    raw = meta.get("spec") or f"graphloop/roles/{role}.md"
    path = Path(raw)
    if path.is_absolute():
        return str(path)
    for base in (ctx.asset_dir.parent, ctx.asset_dir, ctx.root):
        candidate = base / path
        if candidate.is_file():
            return str(candidate)
    return str(ctx.asset_dir.parent / path)


def start_worker(ctx: store.Context, role: str, meta: dict, dry_run: bool = False, worktree: str = "current") -> dict:
    spec = _role_spec(ctx, role, meta)
    args = [
        "orca",
        "orchestration",
        "worker-start",
        "--spec-file",
        spec,
        "--worktree",
        worktree,
        "--agent",
        meta.get("agent", "claude"),
        "--keep-open",
        "--json",
    ]
    if meta.get("effort") and meta.get("model"):
        args.extend(["--effort", str(meta["effort"])])
    if meta.get("model"):
        args.extend(["--model", str(meta["model"])])
    if dry_run:
        return {"dry_run": True, "args": args, "role": role}
    data = run_json(ctx, args, timeout=240)
    ids = extract_ids(data)
    if not ids.get("dispatch_id"):
        raise OrcaError(f"{role} 启动回执里没有 dispatch id：{json.dumps(data, ensure_ascii=False)[:600]}")
    terminal = None
    try:
        terminal = worker_terminal(ctx, ids["dispatch_id"])
    except OrcaError:
        terminal = None
    return {"dry_run": False, "args": args, "role": role, "ids": ids, "terminal": terminal, "raw": data}


def send_dispatch(ctx: store.Context, dispatch: dict, dry_run: bool = False) -> dict:
    payload = json.dumps(dispatch["payload"], ensure_ascii=False, separators=(",", ":"))
    target = dispatch.get("to")
    terminal = dispatch.get("terminal")
    dispatch_id = dispatch.get("dispatch_id")
    if not dispatch_id and isinstance(target, str) and target.startswith("dispatch:"):
        dispatch_id = target.split(":", 1)[1]
    if not terminal and dispatch_id:
        try:
            terminal = worker_terminal(ctx, dispatch_id)
        except OrcaError:
            terminal = None
    if terminal:
        target = terminal
    args = [
        "orca",
        "orchestration",
        "send",
        "--to",
        target,
        "--type",
        "dispatch",
        "--thread-id",
        dispatch["thread"],
        "--subject",
        dispatch["subject"],
        "--body",
        dispatch["body"],
        "--payload",
        payload,
        "--json",
    ]
    if dry_run:
        return {"dry_run": True, "args": args, "ids": {}}
    data = run_json(ctx, args)
    if terminal:
        nudge = (
            f"新的派工（{dispatch.get('thread')}）已到你的终端邮箱，"
            f"请运行 orca orchestration check --terminal {terminal} --json 取件并执行。"
        )
        try:
            run_json(
                ctx,
                ["orca", "terminal", "send", "--terminal", terminal, "--text", nudge, "--enter", "--json"],
                timeout=30,
            )
        except OrcaError:
            pass
    return {"dry_run": False, "args": args, "ids": extract_ids(data), "raw": data}


def send_status(ctx: store.Context, thread: str, subject: str, body: str, payload: dict, dry_run: bool = False) -> dict:
    payload_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    args = [
        "orca",
        "orchestration",
        "send",
        "--type",
        "status",
        "--thread-id",
        thread,
        "--subject",
        subject,
        "--body",
        body,
        "--payload",
        payload_text,
        "--json",
    ]
    if dry_run:
        return {"dry_run": True, "args": args}
    data = run_json(ctx, args)
    return {"dry_run": False, "args": args, "ids": extract_ids(data), "raw": data}


def send_worker_done(
    ctx: store.Context,
    task_id: str,
    dispatch_id: str,
    subject: str,
    outcome: str = "succeeded",
    dry_run: bool = False,
) -> dict:
    if not task_id or not dispatch_id:
        raise OrcaError("worker_done 需要 task_id 和 dispatch_id；先让协调者派工")
    args = [
        "orca",
        "orchestration",
        "send",
        "--type",
        "worker_done",
        "--task-id",
        task_id,
        "--dispatch-id",
        dispatch_id,
        "--outcome",
        outcome,
        "--subject",
        subject,
        "--json",
    ]
    if dry_run:
        return {"dry_run": True, "args": args}
    data = run_json(ctx, args)
    return {"dry_run": False, "args": args, "ids": extract_ids(data), "raw": data}


def send_rejection(ctx: store.Context, message: dict, reason: str, dry_run: bool = False) -> dict:
    target = message.get("from")
    if not target:
        return {"dry_run": dry_run, "skipped": "message has no from handle"}
    payload = {
        "kind": "rejected",
        "from": "coordinator",
        "reason": reason,
    }
    thread = ""
    body_payload = message.get("payload")
    if isinstance(body_payload, dict):
        thread = str(body_payload.get("thread") or "")
    args = [
        "orca",
        "orchestration",
        "send",
        "--to",
        target,
        "--type",
        "status",
        "--subject",
        "协议打回",
        "--body",
        reason,
        "--payload",
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        "--json",
    ]
    if thread:
        args.extend(["--thread-id", thread])
    if dry_run:
        return {"dry_run": True, "args": args}
    data = run_json(ctx, args)
    return {"dry_run": False, "args": args, "raw": data}


def check_messages(ctx: store.Context, dry_run: bool = False) -> dict:
    args = ["orca", "orchestration", "check", "--all", "--json"]
    if dry_run:
        return {"dry_run": True, "args": args, "raw": {}, "messages": []}
    data = run_json(ctx, args)
    return {"dry_run": False, "args": args, "raw": data, "messages": extract_messages(data)}


PROTOCOL_KINDS = {
    "ready",
    "plan_done",
    "findings_done",
    "verdict",
    "impl_done",
    "verdict_check",
    "question",
    "escalation",
    "rejected",
}


def _looks_like_protocol_message(value: dict) -> bool:
    if "id" not in value and "messageId" not in value:
        return False
    payload = value.get("payload")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return False
    if isinstance(payload, dict) and payload.get("kind") in PROTOCOL_KINDS:
        return True
    if value.get("type") == "escalation" and isinstance(payload, dict):
        return True
    return value.get("type") in {"worker_done", "heartbeat"} and isinstance(payload, dict)


def extract_messages(obj: Any) -> list[dict]:
    found: list[dict] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if _looks_like_protocol_message(value):
                found.append(value)
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(obj)
    deduped: list[dict] = []
    seen: set[str] = set()
    for item in found:
        ident = str(item.get("id") or item.get("messageId") or "")
        if ident and ident in seen:
            continue
        if ident:
            seen.add(ident)
        deduped.append(item)
    return deduped


def extract_session_id(obj: Any) -> str | None:
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"sessionId", "session_id", "chatSessionId", "chat_session_id"} and isinstance(item, str) and item:
                    found.append(item)
                if key in {"chat", "session"} and isinstance(item, dict) and isinstance(item.get("id"), str):
                    found.append(item["id"])
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(obj)
    return found[0] if found else None


def run_current(ctx: store.Context) -> dict:
    try:
        data = run_json(ctx, ["orca", "orchestration", "run-current", "--json"])
        ids = extract_ids(data)
        return {"run_id": ids.get("run_id"), "raw": data, "error": None}
    except OrcaError as exc:
        return {"run_id": None, "raw": {}, "error": str(exc)}


def launch_agent(
    ctx: store.Context,
    agent: str,
    prompt: str,
    surface: str = "chat",
    focus: bool = True,
    dry_run: bool = False,
) -> dict:
    args = [
        "orca",
        "agent",
        "launch",
        "--agent",
        agent,
        "--surface",
        surface,
        "--worktree",
        "current",
        "--prompt",
        prompt,
    ]
    if focus:
        args.append("--focus")
    args.append("--json")
    if dry_run:
        return {"dry_run": True, "args": args, "session_id": None, "raw": {}}
    data = run_json(ctx, args, timeout=240)
    return {
        "dry_run": False,
        "args": args,
        "session_id": extract_session_id(data),
        "ids": extract_ids(data),
        "raw": data,
    }


def rename_chat(ctx: store.Context, name: str, session_id: str | None = None, dry_run: bool = False) -> dict:
    args = ["orca", "chat", "rename", "--name", name, "--json"]
    if session_id:
        args.extend(["--session", session_id])
    if dry_run:
        return {"dry_run": True, "args": args}
    data = run_json(ctx, args)
    return {"dry_run": False, "args": args, "raw": data}


def stop_worker(ctx: store.Context, dispatch_id: str, dry_run: bool = False) -> dict:
    args = ["orca", "orchestration", "worker-stop", "--dispatch", dispatch_id, "--json"]
    if dry_run:
        return {"dry_run": True, "args": args}
    try:
        data = run_json(ctx, args)
        return {"dry_run": False, "args": args, "raw": data}
    except OrcaError as exc:
        return {"dry_run": False, "args": args, "error": str(exc)}


def doctor(ctx: store.Context) -> dict:
    result: dict[str, Any] = {"orca": available()}
    if not available():
        return result
    try:
        result["status"] = run_json(ctx, ["orca", "status", "--json"])
    except OrcaError as exc:
        result["status_error"] = str(exc)
    try:
        result["worktree"] = run_json(ctx, ["orca", "worktree", "current", "--json"])
    except OrcaError as exc:
        result["worktree_error"] = str(exc)
    return result