from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from . import engine, orca, render, store


COORDINATOR_CHAT_NAME = "管水母 · GraphLoop"


def _load_runtime(ctx: store.Context) -> tuple[dict, dict, dict]:
    if not store.state_exists(ctx):
        raise engine.LoopError("闭环尚未开始；先运行 ./gl start 或 ./gl up")
    return store.load_graph(ctx), store.load_team(ctx), store.load_state(ctx)


def _write_status(ctx: store.Context, state: dict, graph: dict, team: dict, write: bool = True) -> dict:
    view = engine.status_view(ctx, state, graph, team)
    if write:
        ctx.status_path.write_text(render.status_markdown(view, graph, team), encoding="utf-8")
    return view


def _print_status(ctx: store.Context, state: dict, graph: dict, team: dict, as_json: bool = False) -> None:
    view = _write_status(ctx, state, graph, team)
    if as_json:
        print(json.dumps(view, ensure_ascii=False, indent=2))
    else:
        print(render.status_text(view, graph, team))


def _coordinator_prompt(ctx: store.Context, resume: bool = False) -> str:
    run_id = None
    if store.state_exists(ctx):
        run_id = store.load_state(ctx).get("run_id")
    lines = [
        "你是潮池的管水母（Graph Loop 协调者）。",
        "先读 graphloop/roles/coordinator.md。",
        "运行 ./gl whoami。",
    ]
    if resume and run_id:
        lines.extend(
            [
                f"这个闭环已有的 Run 是 {run_id}。",
                "如果 ./gl whoami 显示你不是绑定窗口：先向我确认旧的管水母 chat 是否已关闭。",
                "确认关闭后运行：",
                f"  orca orchestration run-use --id {run_id}",
                "然后运行 ./gl tick。不要运行 gl up。",
            ]
        )
    else:
        lines.extend(
            [
                "如果还没有 Run（state 不存在，或 state.run_id 为空）：问我目标和可验证验收，然后运行：",
                '  ./gl up --goal "<目标>" --accept "<验收>"',
                f'成功后如果这个 chat 还没有改名，运行 orca chat rename --name "{COORDINATOR_CHAT_NAME}"。',
                "然后运行 ./gl tick。",
            ]
        )
    lines.extend(
        [
            "如果已有 Run 且你是绑定窗口：直接运行 ./gl tick。",
            "如果已有 Run 但你不是绑定窗口：停手，告诉我回到真正的管水母 chat；不要运行 gl tick。",
            "之后每次醒来运行 ./gl tick。用户只跟你说话，不要要求用户敲命令。",
        ]
    )
    return "\n".join(lines)


def _ensure_coordinator(ctx: store.Context, state: dict) -> None:
    run_id = state.get("run_id")
    if not run_id:
        raise engine.LoopError("这个闭环还没有绑定 Run；先在管水母 chat 里运行 ./gl up 开环")
    current = orca.run_current(ctx)
    if current.get("error"):
        raise engine.LoopError("无法确认当前窗口绑定的 Run：" + str(current["error"]))
    current_run = current.get("run_id")
    if current_run != run_id:
        raise engine.LoopError(
            f"当前窗口不是管水母（绑定 {current_run or '无'}，闭环持有 {run_id}）。"
            "请回到管水母 chat；如果旧 chat 已关闭，在新 chat 运行 "
            f"orca orchestration run-use --id {run_id}，再 ./gl tick。"
        )


def cmd_whoami(args: argparse.Namespace, ctx: store.Context) -> int:
    if not store.state_exists(ctx):
        result = {
            "state": False,
            "candidate": True,
            "bound": False,
            "run_id": None,
            "current_run_id": None,
            "message": "还没有闭环状态；当前窗口是候选管水母。在管水母 chat 里运行 ./gl up 开环。",
        }
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(result["message"])
        return 0
    state = store.load_state(ctx)
    run_id = state.get("run_id")
    current = orca.run_current(ctx)
    if current.get("error"):
        result = {
            "state": True,
            "candidate": False,
            "bound": False,
            "run_id": run_id,
            "current_run_id": None,
            "message": "无法确认当前窗口绑定的 Run：" + str(current["error"]),
        }
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(result["message"], file=sys.stderr)
        return 1
    current_run = current.get("run_id")
    if not run_id:
        result = {
            "state": True,
            "candidate": True,
            "bound": False,
            "run_id": None,
            "current_run_id": current_run,
            "message": "这个闭环还没有 Run；当前窗口可以在管水母 chat 里运行 ./gl up 开环。",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else result["message"])
        return 0
    bound = current_run == run_id
    if bound:
        message = f"你是管水母，绑定 Run {run_id}。"
    else:
        message = (
            f"你不是管水母。当前窗口绑定 {current_run or '无'}；这个闭环的管水母持有 {run_id}。"
            "请回到管水母 chat；如果旧 chat 已关闭，在新 chat 运行 "
            f"orca orchestration run-use --id {run_id}，再 ./gl tick。"
        )
    result = {
        "state": True,
        "candidate": False,
        "bound": bound,
        "run_id": run_id,
        "current_run_id": current_run,
        "message": message,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(message, file=sys.stdout if bound else sys.stderr)
    return 0 if bound else 1


def cmd_coordinator(args: argparse.Namespace, ctx: store.Context) -> int:
    team = store.load_team(ctx)
    agent = args.agent or team.get("roles", {}).get("coordinator", {}).get("agent") or "opencode"
    state = store.load_state(ctx) if store.state_exists(ctx) else None
    run_id = (state or {}).get("run_id")
    if run_id and not args.resume:
        raise engine.LoopError(
            f"这个闭环已经有 Run（{run_id}），默认不再开第二个管水母。"
            "继续在原管水母 chat 说话；如果旧 chat 已关闭，用 ./gl coordinator --resume 恢复。"
        )
    if args.resume and not run_id:
        raise engine.LoopError("没有可恢复的 Run；直接运行 ./gl coordinator 开新闭环。")
    prompt = _coordinator_prompt(ctx, resume=bool(args.resume and run_id))
    if args.print_prompt:
        print(prompt)
        print("\n在 Orca UI 新开一个 Agent，粘贴上面的 prompt。")
        return 0
    if args.dry_run:
        print("将运行:")
        print(f'  orca agent launch --agent {agent} --surface {args.surface} --worktree current --prompt "<下方 prompt>" --focus --json')
        print("\nPrompt:")
        print(prompt)
        return 0
    try:
        receipt = orca.launch_agent(ctx, agent, prompt, surface=args.surface)
    except orca.OrcaError as exc:
        print(f"自动开 chat 失败：{exc}", file=sys.stderr)
        print("可以手动在 Orca UI 新开 Agent，粘贴以下 prompt：", file=sys.stderr)
        print(prompt)
        return 1
    session_id = receipt.get("session_id")
    if session_id:
        try:
            orca.rename_chat(ctx, COORDINATOR_CHAT_NAME, session_id=session_id)
        except orca.OrcaError as exc:
            print(f"提示：自动改名失败，新 chat 会按 prompt 自己改名：{exc}", file=sys.stderr)
    print(f"已开管水母 chat（{agent}）。")
    if session_id:
        print(f"session: {session_id}")
    print("去那个窗口说目标和验收；之后只跟管水母对话。")
    return 0


def cmd_start(args: argparse.Namespace, ctx: store.Context) -> int:
    ctx.ensure_layout()
    if store.state_exists(ctx) and not args.force:
        raise engine.LoopError("已有运行中的状态；要覆盖请加 --force")
    graph = store.load_graph(ctx)
    team = store.load_team(ctx)
    store.write_baseline(ctx)
    state = engine.new_state(ctx, graph, team, args.goal, args.accept)
    store.save_state(ctx, state)
    store.append_journal(ctx, {"event": "start", "goal": args.goal, "acceptance": args.accept})
    print(f"已创建闭环 {state['loop_id']}")
    print(f"目标: {args.goal}")
    print(f"验收: {args.accept}")
    print("下一步: ./gl up    # 起 ORCA worker 并开始；或 ./gl status 先看状态")
    _print_status(ctx, state, graph, team)
    return 0


def cmd_up(args: argparse.Namespace, ctx: store.Context) -> int:
    ctx.ensure_layout()
    if store.state_exists(ctx):
        existing = store.load_state(ctx)
        existing_run = existing.get("run_id")
        if existing_run:
            current = orca.run_current(ctx)
            if current.get("error"):
                raise engine.LoopError("无法确认当前窗口绑定的 Run：" + str(current["error"]))
            if current.get("run_id") != existing_run:
                raise engine.LoopError(
                    f"这个闭环的管水母是另一个 chat（持有 {existing_run}）。"
                    "请回到它；如果旧 chat 已关闭，在新 chat 运行 "
                    f"orca orchestration run-use --id {existing_run}，再 ./gl tick。不要在这里 up。"
                )
            if not args.force:
                raise engine.LoopError("你已经是管水母；继续 ./gl tick。要重开先 ./gl abort，再 ./gl up --force。")
    if store.state_exists(ctx) and args.force:
        old_state = store.load_state(ctx)
        if old_state.get("run_id"):
            print("覆盖前先停掉旧 worker...")
            _stop_workers(ctx, old_state, dry_run=args.dry_run)
    if store.state_exists(ctx) and not args.force:
        graph = store.load_graph(ctx)
        team = store.load_team(ctx)
        state = store.load_state(ctx)
        if state.get("run_id"):
            raise engine.LoopError("这个闭环已经绑定 Run；继续用 ./gl tick / ./gl status。要重起团队先 ./gl abort，再 ./gl start --force")
        if state["phase"] in engine.TERMINAL_PHASES:
            raise engine.LoopError("闭环已结束；先 ./gl start --force 新建一个闭环")
        store.write_baseline(ctx)
    else:
        if not args.goal:
            raise engine.LoopError("首次 up 需要 --goal")
        graph = store.load_graph(ctx)
        team = store.load_team(ctx)
        store.write_baseline(ctx)
        state = engine.new_state(ctx, graph, team, args.goal, args.accept)
        store.save_state(ctx, state)
        store.append_journal(ctx, {"event": "start", "goal": args.goal, "acceptance": args.accept})

    state["worktree"] = args.worktree or "current"
    store.save_state(ctx, state)
    if args.dry_run:
        run = orca.create_run(ctx, state["goal"], dry_run=True)
        print("将运行:")
        print("  " + " ".join(run["args"]))
        for role in engine.WORKER_ROLES:
            meta = team["roles"][role]
            receipt = orca.start_worker(ctx, role, meta, dry_run=True, worktree=args.worktree or "current")
            print("  " + " ".join(receipt["args"]))
        print("dry-run：未创建 Run，也未启动 worker。")
        return 0

    run = orca.create_run(ctx, state["goal"])
    state["run_id"] = run.get("run_id")
    store.save_state(ctx, state)
    store.append_journal(ctx, {"event": "run_create", "run_id": state["run_id"]})

    started: list[str] = []
    failures: list[str] = []
    for role in engine.WORKER_ROLES:
        meta = team["roles"][role]
        try:
            receipt = orca.start_worker(ctx, role, meta, worktree=args.worktree or "current")
            ids = receipt.get("ids") or {}
            state.setdefault("dispatches", {})[role] = {
                "task_id": ids.get("task_id"),
                "dispatch_id": ids.get("dispatch_id"),
                "terminal": receipt.get("terminal"),
                "agent": meta.get("agent"),
                "started_at": store.now_iso(),
            }
            store.save_state(ctx, state)
            started.append(f"{engine.role_name(team, role)}={ids.get('dispatch_id') or '?'}")
        except Exception as exc:
            failures.append(f"{engine.role_name(team, role)}: {exc}")
    store.save_state(ctx, state)
    store.append_journal(ctx, {"event": "workers_started", "started": started, "failures": failures})
    _print_status(ctx, state, graph, team)
    print("")
    if started:
        print("已启动: " + ", ".join(started))
    if failures:
        print("启动失败:")
        for item in failures:
            print("  - " + item)
        print("先用 ./gl abort 收尾，或修复后重新 ./gl up。")
        return 1
    print("下一步: ./gl tick    # 收 READY 并派第一条工")
    return 0


def cmd_boot(args: argparse.Namespace, ctx: store.Context) -> int:
    if not store.state_exists(ctx):
        if not args.goal:
            print("还没有闭环。请告诉管水母目标和可验证验收，然后运行：")
            print('  ./gl boot --goal "<目标>" --accept "<验收>"')
            return 2
        up_args = argparse.Namespace(goal=args.goal, accept=args.accept, force=False, dry_run=args.dry_run, worktree=args.worktree)
        return cmd_up(up_args, ctx)

    state = store.load_state(ctx)
    run_id = state.get("run_id")
    if not run_id:
        if not args.goal:
            print("已有未绑定闭环；请提供 --goal 开环，或回到原来的管水母窗口。")
            return 2
        up_args = argparse.Namespace(goal=args.goal, accept=args.accept, force=False, dry_run=args.dry_run, worktree=args.worktree)
        return cmd_up(up_args, ctx)

    current = orca.run_current(ctx)
    if current.get("error") or current.get("run_id") != run_id:
        print(f"这个窗口不是当前管水母（绑定 {run_id}）。")
        print("请回到原管水母窗口；如果旧窗口已关闭，用 ./gl coordinator --resume，")
        print(f"或在新的 agent 窗口运行 orca orchestration run-use --id {run_id}，再 ./gl tick。")
        return 1

    if state.get("phase") in engine.TERMINAL_PHASES:
        if args.goal:
            return cmd_new(args, ctx)
        print(f"闭环已结束：{state.get('phase')}。要开新任务，请在管水母窗口运行：")
        print('  ./gl new --goal "<目标>" --accept "<验收>"')
        return 0

    tick_args = argparse.Namespace(local=False, dry_run=args.dry_run, allow_graph_change=False, json=False)
    return cmd_tick(tick_args, ctx)


def cmd_new(args: argparse.Namespace, ctx: store.Context) -> int:
    if not args.goal:
        print("新闭环需要 --goal（可附带 --accept）。")
        return 2
    if store.state_exists(ctx):
        state = store.load_state(ctx)
        if state.get("phase") not in engine.TERMINAL_PHASES:
            print(f"当前闭环仍在进行：{state.get('phase')}。先完成或 ./gl abort，再开新闭环。")
            return 1
        _stop_workers(ctx, state)
    start_args = argparse.Namespace(goal=args.goal, accept=args.accept, force=True)
    rc = cmd_start(start_args, ctx)
    if rc != 0:
        return rc
    up_args = argparse.Namespace(goal=args.goal, accept=args.accept, force=False, dry_run=args.dry_run, worktree=args.worktree)
    return cmd_up(up_args, ctx)


def _load_local_messages(ctx: store.Context) -> tuple[list[dict], list[Path]]:
    messages: list[dict] = []
    files: list[Path] = []
    if not ctx.inbox_dir.is_dir():
        return messages, files
    for path in sorted(ctx.inbox_dir.glob("*.json")):
        files.append(path)
        try:
            data = store.json_load(path)
        except Exception:
            continue
        if isinstance(data, list):
            messages.extend([item for item in data if isinstance(item, dict)])
        elif isinstance(data, dict):
            messages.append(data)
    return messages, files


def _save_batch(ctx: store.Context, raw: Any) -> None:
    stamp = store.now_iso().replace(":", "").replace("+", "_")
    try:
        store.json_save(ctx.batches_dir / f"batch-{stamp}.json", raw)
    except Exception:
        pass


def _event_from_message(message: dict) -> dict | None:
    payload = message.get("payload")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return None
    if not isinstance(payload, dict):
        return None
    event = dict(payload)
    if not event.get("kind"):
        return None
    event["id"] = message.get("id") or event.get("id") or "msg_" + uuid.uuid4().hex[:12]
    if not event.get("from"):
        event["from"] = payload.get("from") or message.get("from")
    return event


def _trim_processed(state: dict) -> None:
    processed = state.get("processed") or []
    if len(processed) > 800:
        state["processed"] = processed[-800:]


def run_tick(ctx: store.Context, local: bool = False, dry_run: bool = False, allow_graph_change: bool = False) -> dict:
    graph, team, state = _load_runtime(ctx)
    current_hash = store.hash_json(graph)
    if state.get("graph_hash") != current_hash:
        if not allow_graph_change:
            raise engine.LoopError(
                "graph.json 已变更，但当前运行仍绑定旧图。先运行 ./gl doctor 查看差异；"
                "如果确认要改图，重跑 gl tick --allow-graph-change。"
            )
        state["graph_hash"] = current_hash
        store.append_journal(ctx, {"event": "graph_hash_updated"})

    working = copy.deepcopy(state) if dry_run else state
    files: list[Path] = []
    if local:
        messages, files = _load_local_messages(ctx)
    else:
        if dry_run:
            data = orca.check_messages(ctx)
        else:
            data = orca.check_messages(ctx)
            _save_batch(ctx, data.get("raw"))
        messages = data.get("messages") or []

    actions: list[dict] = []
    needs_user = False
    error_text = None
    processed_count = 0
    processed_ids = set(str(item) for item in (working.get("processed") or []))

    for message in messages:
        if not isinstance(message, dict):
            continue
        ident = str(message.get("id") or "")
        if ident and ident in processed_ids:
            actions.append({"action": "skipped", "id": ident, "reason": "already processed"})
            continue
        msg_type = message.get("type")
        if msg_type in {"worker_done", "heartbeat"}:
            continue
        event = _event_from_message(message)
        if event is None:
            actions.append({"action": "skipped", "id": ident, "reason": "no payload"})
            continue
        try:
            result = engine.apply_event(ctx, working, graph, team, event)
            actions.append(result)
            processed_count += 1
            if ident:
                processed_ids.add(ident)
        except engine.ValidationError as exc:
            reason = str(exc)
            actions.append({"action": "rejected", "id": ident, "error": reason})
            if not local and not dry_run:
                try:
                    orca.send_rejection(ctx, message, reason)
                except Exception as send_exc:
                    actions.append({"action": "rejection_send_failed", "error": str(send_exc)})
            working.setdefault("history", []).append(
                {"ts": store.now_iso(), "event": "rejected", "id": ident, "error": reason}
            )
        except engine.LoopError as exc:
            actions.append({"action": "error", "id": ident, "error": str(exc)})
            error_text = str(exc)
        if not dry_run:
            _trim_processed(working)
            store.save_state(ctx, working)

    if not error_text:
        try:
            action = engine.next_action(working, graph, team)
        except engine.LoopError as exc:
            action = {"kind": "error", "error": str(exc)}
        if action.get("kind") == "dispatch":
            if dry_run:
                actions.append({"action": "would_dispatch", "role": action["role"], "thread": action["thread"], "subject": action["subject"]})
                engine.mark_dispatched(working, action)
            elif local:
                out_path = ctx.outbox_dir / f"{action['thread']}-{uuid.uuid4().hex[:6]}.json"
                store.json_save(out_path, action)
                engine.mark_dispatched(working, action)
                actions.append({"action": "dispatch", "role": action["role"], "thread": action["thread"], "outbox": ctx.rel(out_path)})
            else:
                receipt = orca.send_dispatch(ctx, action)
                ids = receipt.get("ids") or {}
                engine.mark_dispatched(working, action, ids)
                actions.append(
                    {
                        "action": "dispatch",
                        "role": action["role"],
                        "thread": action["thread"],
                        "subject": action["subject"],
                        "task_id": ids.get("task_id"),
                        "dispatch_id": ids.get("dispatch_id"),
                    }
                )
        elif action.get("kind") == "user":
            needs_user = True
            actions.append({"action": "needs_user", "escalation": action.get("escalation")})
        elif action.get("kind") == "error":
            error_text = action.get("error")
            actions.append({"action": "error", "error": error_text})
        elif action.get("kind") == "done":
            actions.append({"action": "done", "phase": action.get("phase")})
        else:
            actions.append({"action": "wait", "role": action.get("role"), "reason": action.get("reason")})

    if not dry_run:
        _trim_processed(working)
        if working["phase"] == "DONE":
            engine.write_summary(ctx, working)
        store.save_state(ctx, working)
        view = _write_status(ctx, working, graph, team)
        if local:
            processed_dir = ctx.inbox_dir / "processed"
            processed_dir.mkdir(parents=True, exist_ok=True)
            for path in files:
                try:
                    shutil.move(str(path), str(processed_dir / path.name))
                except OSError:
                    pass
    else:
        view = engine.status_view(ctx, working, graph, team)

    summary = ""
    if needs_user:
        esc = view.get("escalation") or {}
        summary = "等待你裁决：" + str(esc.get("question") or esc.get("reason") or "")
    elif error_text:
        summary = "错误：" + error_text
    elif view["phase"] in engine.TERMINAL_PHASES:
        summary = "闭环结束：" + view["phase_label"]
    else:
        dispatch_actions = [item for item in actions if item.get("action") in {"dispatch", "would_dispatch"}]
        if dispatch_actions:
            summary = f"已派工：{dispatch_actions[-1].get('role')} · {dispatch_actions[-1].get('thread')}"
        else:
            owner = view.get("owner")
            if owner and not working.get("ready", {}).get(owner):
                summary = f"等待：{view['owner_name']} 启动完成（{view['phase_label']}）"
            else:
                summary = f"等待：{view['owner_name']} 回报（{view['phase_label']}）"
    return {
        "ok": error_text is None,
        "dry_run": dry_run,
        "local": local,
        "phase": view["phase"],
        "phase_label": view["phase_label"],
        "processed": processed_count,
        "actions": actions,
        "needs_user": needs_user,
        "escalation": view.get("escalation") if needs_user else None,
        "error": error_text,
        "summary": summary,
        "status": view,
    }


def cmd_tick(args: argparse.Namespace, ctx: store.Context) -> int:
    if not args.local and not args.dry_run:
        _, _, state = _load_runtime(ctx)
        _ensure_coordinator(ctx, state)
    result = run_tick(ctx, local=args.local, dry_run=args.dry_run, allow_graph_change=args.allow_graph_change)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["summary"])
        for item in result["actions"]:
            action = item.get("action")
            if action == "transition":
                print(f"  {item['from']} -> {item['to']} ({item.get('route')}, {item.get('role')})")
            elif action in {"dispatch", "would_dispatch"}:
                print(f"  dispatch -> {item.get('role')} · {item.get('thread')}")
            elif action == "rejected":
                print(f"  打回 {item.get('id')}: {item.get('error')}")
            elif action == "ready":
                print(f"  ready {item.get('role')}")
            elif action == "needs_user":
                print("  等待用户裁决")
            elif action == "error":
                print(f"  错误: {item.get('error')}")
    return 0 if result["ok"] else 1


def _artifact_kind(kind: str) -> str:
    return {
        "plan_done": "plan",
        "findings_done": "findings",
        "verdict": "verdict",
        "impl_done": "impl",
        "verdict_check": "verdict_check",
    }[kind]


def cmd_report(args: argparse.Namespace, ctx: store.Context) -> int:
    graph, team, state = _load_runtime(ctx)
    role = args.role
    if role not in engine.WORKER_ROLES:
        raise engine.LoopError(f"未知角色：{role}")
    kind = args.kind
    if kind == "ready":
        phase = "READY"
        round_no = 0
        thread = f"ready-{role}"
        record = (state.get("dispatches") or {}).get(role) or {}
        task_id = args.task_id or record.get("task_id")
        dispatch_id = args.dispatch_id or record.get("dispatch_id")
        artifact = None
    else:
        active = state.get("active") or {}
        if active.get("role") != role:
            raise engine.LoopError(f"现在不是 {role} 的回合（当前 {active.get('role') or '空闲'}）")
        phase = active.get("phase")
        round_no = active.get("round") or 0
        thread = active.get("thread") or f"{kind}-r{round_no}"
        task_id = args.task_id or active.get("task_id")
        dispatch_id = args.dispatch_id or active.get("dispatch_id")
        if not task_id or not dispatch_id:
            raise engine.LoopError("缺少 task_id / dispatch_id；让协调者重新运行 gl tick 派工")
        if not args.artifact:
            raise engine.LoopError(f"{kind} 需要 --artifact")
        artifact = args.artifact

    if kind != "ready":
        artifact_rel, artifact_path = engine._rel_under_root(ctx, artifact)
        event = {
            "kind": kind,
            "from": role,
            "phase": phase,
            "round": round_no,
            "thread": thread,
            "artifact": {"kind": _artifact_kind(kind), "version": Path(artifact_rel).stem, "path": artifact_rel},
            "decision": args.decision,
        }
        engine.validate_event(ctx, state, team, event)
        artifact = artifact_rel
        version = Path(artifact_rel).stem
    else:
        version = "ready"

    envelope: dict[str, Any] = {
        "kind": kind,
        "from": role,
        "phase": phase,
        "round": round_no,
        "thread": thread,
    }
    if artifact:
        envelope["artifact"] = {
            "kind": _artifact_kind(kind),
            "version": version,
            "path": artifact,
        }
        if args.extra:
            envelope["artifact"]["extra"] = args.extra
    if args.decision:
        envelope["decision"] = args.decision
    if args.summary:
        envelope["summary"] = args.summary

    subject = f"{version if version != 'ready' else 'ready'} 信封"
    body = args.summary or f"{kind} 已提交"
    if args.local:
        msg = {
            "id": "msg_" + uuid.uuid4().hex[:12],
            "type": "status",
            "from": role,
            "subject": subject,
            "body": body,
            "payload": envelope,
        }
        ctx.inbox_dir.mkdir(parents=True, exist_ok=True)
        out = ctx.inbox_dir / f"report-{store.now_iso().replace(':', '').replace('+', '_')}-{role}-{uuid.uuid4().hex[:6]}.json"
        store.json_save(out, msg)
        print(f"已写入本地 inbox：{ctx.rel(out)}")
        return 0

    if args.dry_run:
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
        print("worker_done:", task_id, dispatch_id)
        return 0

    status = orca.send_status(ctx, thread, subject, body, envelope)
    if task_id and dispatch_id:
        done = orca.send_worker_done(ctx, task_id, dispatch_id, f"{subject} 完成")
        done_ids = done.get("ids", {})
    else:
        done_ids = {}
        print("提示：READY 信封已发出，但尚未拿到 task/dispatch id，跳过 worker_done。", file=sys.stderr)
    print(json.dumps({"status": status.get("ids", {}), "worker_done": done_ids}, ensure_ascii=False))
    return 0


def cmd_status(args: argparse.Namespace, ctx: store.Context) -> int:
    if not store.state_exists(ctx):
        if args.json:
            print(json.dumps({"started": False}, ensure_ascii=False, indent=2))
        else:
            print("Graph Loop 尚未开始。")
            print('运行: ./gl start --goal "..." --accept "..."')
            print('或:   ./gl up --goal "..." --accept "..."')
        return 0
    graph, team, state = _load_runtime(ctx)
    if state["phase"] == "DONE":
        engine.write_summary(ctx, state)
    view = engine.status_view(ctx, state, graph, team)
    if not args.no_write:
        ctx.status_path.write_text(render.status_markdown(view, graph, team), encoding="utf-8")
    if args.json:
        print(json.dumps(view, ensure_ascii=False, indent=2))
    else:
        print(render.status_text(view, graph, team))
    return 0


def _stop_workers(ctx: store.Context, state: dict, dry_run: bool = False) -> None:
    for role, record in (state.get("dispatches") or {}).items():
        dispatch_id = record.get("dispatch_id")
        if not dispatch_id:
            continue
        if dry_run:
            print(f"would stop {role}: {dispatch_id}")
            continue
        result = orca.stop_worker(ctx, dispatch_id)
        if result.get("error"):
            print(f"停止 {role} 失败: {result['error']}", file=sys.stderr)


def cmd_decide(args: argparse.Namespace, ctx: store.Context) -> int:
    graph, team, state = _load_runtime(ctx)
    result = engine.apply_user_decision(ctx, state, graph, args.option, args.note or "")
    if state["phase"] == "DONE":
        engine.write_summary(ctx, state)
    store.save_state(ctx, state)
    store.append_journal(ctx, {"event": "user_decision", "option": args.option, "note": args.note, "to": state["phase"]})
    if state["phase"] == "ABORTED":
        _stop_workers(ctx, state)
    _print_status(ctx, state, graph, team)
    if args.tick:
        tick_result = run_tick(ctx)
        print(tick_result["summary"])
    return 0


def cmd_abort(args: argparse.Namespace, ctx: store.Context) -> int:
    graph, team, state = _load_runtime(ctx)
    state["phase"] = "ABORTED"
    state["active"] = engine.idle_active()
    state["escalation"] = None
    state["history"].append({"ts": store.now_iso(), "event": "abort"})
    store.save_state(ctx, state)
    store.append_journal(ctx, {"event": "abort"})
    if not args.no_stop:
        _stop_workers(ctx, state, dry_run=args.dry_run)
    _print_status(ctx, state, graph, team)
    return 0


def cmd_log(args: argparse.Namespace, ctx: store.Context) -> int:
    rows = store.read_journal(ctx, limit=args.limit)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("还没有日志。")
        return 0
    for row in rows:
        ts = str(row.get("ts", ""))[11:19]
        event = row.get("event", "?")
        if event == "transition":
            text = f"{row.get('from')} -> {row.get('to')} ({row.get('route')}, {row.get('role')})"
        elif event == "dispatch":
            text = f"dispatch {row.get('role')} · {row.get('thread')}"
        elif event == "user_decision":
            text = f"{row.get('option')} -> {row.get('to')} {row.get('note') or ''}"
        elif event == "rejected":
            text = f"{row.get('id')}: {row.get('error')}"
        elif event == "blocked":
            text = f"{row.get('from')}: {row.get('reason')}"
        else:
            text = json.dumps({k: v for k, v in row.items() if k not in {"ts", "event"}}, ensure_ascii=False)
        print(f"{ts}  {event:<14} {text}")
    return 0


def cmd_artifacts(args: argparse.Namespace, ctx: store.Context) -> int:
    items = []
    if store.state_exists(ctx):
        state = store.load_state(ctx)
        for key, raw in (state.get("artifacts") or {}).items():
            if not raw:
                continue
            path = ctx.resolve(raw)
            items.append({"key": key, "path": raw, "exists": path.is_file(), "size": path.stat().st_size if path.is_file() else 0})
    elif ctx.artifacts_dir.is_dir():
        for path in sorted(ctx.artifacts_dir.rglob("*")):
            if path.is_file():
                items.append({"key": "", "path": ctx.rel(path), "exists": True, "size": path.stat().st_size})
    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        if not items:
            print("还没有产物。")
        for item in items:
            print(f"{item['key']:<16} {item['path']}  [{'ok' if item['exists'] else 'missing'}, {item['size']} bytes]")
    return 0


def cmd_graph(args: argparse.Namespace, ctx: store.Context) -> int:
    graph = store.load_graph(ctx)
    if args.mermaid:
        current = None
        if store.state_exists(ctx):
            current = store.load_state(ctx).get("phase")
        print(render.graph_mermaid(graph, current=current))
    else:
        print(render.graph_text(graph))
    return 0


def cmd_doctor(args: argparse.Namespace, ctx: store.Context) -> int:
    issues: list[str] = []
    checks: list[str] = []
    for path in (ctx.graph_path, ctx.team_path):
        if not path.is_file():
            issues.append(f"缺少 {ctx.rel(path)}")
        else:
            try:
                store.json_load(path)
                checks.append(f"ok {ctx.rel(path)}")
            except Exception as exc:
                issues.append(f"{ctx.rel(path)} 不是合法 JSON：{exc}")
    try:
        graph = store.load_graph(ctx)
        team = store.load_team(ctx)
    except Exception as exc:
        print(f"配置读取失败：{exc}")
        return 1
    for role, meta in team.get("roles", {}).items():
        spec = meta.get("spec")
        if spec and not ctx.resolve(spec).is_file():
            issues.append(f"{role} 的角色卡不存在：{spec}")
    if store.state_exists(ctx):
        try:
            state = store.load_state(ctx)
            checks.append(f"ok state {state.get('loop_id')} · {state.get('phase')}")
            if state.get("graph_hash") and state["graph_hash"] != store.hash_json(graph):
                issues.append("graph.json 与当前运行状态不一致（图被改过）")
        except Exception as exc:
            issues.append(f"state.json 读取失败：{exc}")
    else:
        checks.append("state 尚未创建（正常，运行 gl start 后出现）")
    info = orca.doctor(ctx)
    if not info.get("orca"):
        issues.append("找不到 orca CLI")
    else:
        status = info.get("status")
        if isinstance(status, dict):
            result_data = status.get("result") if isinstance(status.get("result"), dict) else status
            runtime_data = result_data.get("runtime") if isinstance(result_data.get("runtime"), dict) else {}
            runtime = runtime_data.get("state") or status.get("runtimeState")
            if runtime and runtime != "ready":
                issues.append(f"Orca runtime 不是 ready：{runtime}")
            else:
                checks.append(f"ok Orca runtime: {runtime or 'unknown'}")
        else:
            issues.append(f"Orca status 失败：{info.get('status_error')}")
        worktree = info.get("worktree")
        if isinstance(worktree, dict):
            wt = worktree.get("result", {}).get("worktree", {})
            path = wt.get("path")
            if path and Path(path).resolve() != ctx.root.resolve():
                issues.append(f"Orca 当前 worktree 是 {path}，不是 {ctx.root}")
            else:
                checks.append(f"ok Orca worktree: {path or ctx.root}")
        else:
            issues.append(f"Orca worktree 检查失败：{info.get('worktree_error')}")
    result = {"ok": not issues, "checks": checks, "issues": issues}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for line in checks:
            print(line)
        if issues:
            print("问题:")
            for line in issues:
                print("  - " + line)
        else:
            print("ok 没有发现阻塞问题。")
    return 0 if not issues else 1


def _mock_plan(ctx: store.Context, version: int, allowed: list[str], prefix: str = "artifacts") -> str:
    rel = f"{prefix}/plan-v{version}.md"
    path = ctx.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "goal": "selftest",
        "allowed_paths": allowed,
        "acceptance": [{"id": "AC-1", "statement": "selftest passes", "proof": "python -m graphloop.cli selftest"}],
        "required_tests": [{"id": "T-1", "command": "pytest -q"}],
    }
    text = (
        f"# 方案 v{version}\n\n"
        "## 背景与目标\n\nselftest\n\n"
        "## 范围\n\n只改 src/。\n\n"
        "## 实施步骤\n\n1. 改 src/app.py\n\n"
        "## 验收条目\n\nAC-1\n\n"
        "## 必跑测试清单\n\nT-1\n\n"
        "## 风险与回滚\n\n删除新增文件。\n\n"
        f"<!-- gl-plan\n{json.dumps(meta, ensure_ascii=False, indent=2)}\n-->\n"
    )
    path.write_text(text, encoding="utf-8")
    return rel


def _mock_findings(ctx: store.Context, rel: str, target: str, findings: list[dict]) -> str:
    path = ctx.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    store.json_save(
        path,
        {
            "target": target,
            "conclusion": "findings" if findings else "no_changes",
            "findings": findings,
        },
    )
    return rel


def _mock_verdict(ctx: store.Context, rel: str, target: str, decision: str, blocking: list[str]) -> str:
    path = ctx.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    store.json_save(
        path,
        {
            "target": target,
            "decision": decision,
            "blocking": blocking,
            "evidence_refs": [target + "#check"],
            "reason": "selftest",
            "residual_risk": "",
        },
    )
    return rel


def _mock_impl(ctx: store.Context, rel: str, version: int, snap: str) -> str:
    path = ctx.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    store.json_save(
        path,
        {
            "round": version,
            "snapshot": snap,
            "files_modified": ["src/app.py"],
            "plan_steps_done": ["1"],
            "plan_steps_pending": [],
            "tests": [{"command": "pytest -q", "result": "1 passed", "status": "pass"}],
            "deviations": [],
        },
    )
    return rel


def _mock_verdict_check(ctx: store.Context, rel: str, target: str, decision: str) -> str:
    path = ctx.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    store.json_save(
        path,
        {
            "target": target,
            "decision": decision,
            "evidence_refs": [target + "#check"],
            "reason": "selftest",
        },
    )
    return rel


def _simulate_dispatch(ctx: store.Context, state: dict, graph: dict, team: dict) -> dict:
    action = engine.next_action(state, graph, team)
    if action.get("kind") != "dispatch":
        raise engine.LoopError(f"期望 dispatch，实际 {action.get('kind')}: {action}")
    engine.mark_dispatched(state, action)
    return action


def _simulate_report(ctx: store.Context, state: dict, graph: dict, team: dict, kind: str, role: str, artifact: str, decision: str | None = None) -> dict:
    active = state.get("active") or {}
    event = {
        "id": "msg_" + uuid.uuid4().hex[:12],
        "kind": kind,
        "from": role,
        "phase": active.get("phase"),
        "round": active.get("round") or 0,
        "thread": active.get("thread"),
        "artifact": {
            "kind": _artifact_kind(kind),
            "version": Path(artifact).stem,
            "path": artifact,
        },
        "decision": decision,
    }
    return engine.apply_event(ctx, state, graph, team, event)


def cmd_selftest(args: argparse.Namespace, ctx: store.Context) -> int:
    graph = store.load_graph(ctx)
    team = store.load_team(ctx)
    asset_dir = ctx.asset_dir
    with tempfile.TemporaryDirectory(prefix="graphloop-selftest-") as tmp:
        root = Path(tmp)
        test_ctx = store.Context.for_root(root, asset_dir=asset_dir, runtime_dir=root / ".graphloop")
        test_ctx.ensure_layout()
        store.write_baseline(test_ctx)
        state = engine.new_state(test_ctx, graph, team, "selftest", "self test passes")
        state["ready"] = {role: True for role in engine.WORKER_ROLES}
        state["dispatches"] = {
            role: {"task_id": f"task_{role}", "dispatch_id": f"ctx_{role}"}
            for role in engine.WORKER_ROLES
        }
        ar = state["artifact_root"]
        (root / "src").mkdir(exist_ok=True)
        (root / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")

        action = _simulate_dispatch(test_ctx, state, graph, team)
        assert action["role"] == "planner", action
        plan = _mock_plan(test_ctx, 1, ["src/"], ar)
        _simulate_report(test_ctx, state, graph, team, "plan_done", "planner", plan)
        assert state["phase"] == "PLAN_REVIEW", state["phase"]

        _simulate_dispatch(test_ctx, state, graph, team)
        findings = _mock_findings(test_ctx, f"{ar}/findings-plan-v1.json", "plan-v1", [])
        _simulate_report(test_ctx, state, graph, team, "findings_done", "auditor", findings)
        assert state["phase"] == "PLAN_GATE", state["phase"]

        _simulate_dispatch(test_ctx, state, graph, team)
        verdict = _mock_verdict(test_ctx, f"{ar}/verdict-plan-v1.json", "plan-v1", "approve", [])
        _simulate_report(test_ctx, state, graph, team, "verdict", "gatekeeper", verdict, decision="approve")
        assert state["phase"] == "IMPLEMENT", state["phase"]

        _simulate_dispatch(test_ctx, state, graph, team)
        (root / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
        snap = engine.snapshot(test_ctx, state, "snap-v1")
        assert not snap["violations"], snap
        impl = _mock_impl(test_ctx, f"{ar}/impl-v1.json", 1, snap["manifest"])
        _simulate_report(test_ctx, state, graph, team, "impl_done", "builder", impl)
        assert state["phase"] == "AUDIT", state["phase"]

        _simulate_dispatch(test_ctx, state, graph, team)
        findings = _mock_findings(
            test_ctx,
            f"{ar}/findings-impl-v1.json",
            "snap-v1",
            [{"id": "F-001", "severity": "blocking", "claim": "value is wrong", "evidence": "src/app.py:1 VALUE = 2", "status": "open"}],
        )
        _simulate_report(test_ctx, state, graph, team, "findings_done", "auditor", findings)
        assert state["phase"] == "RESULT_GATE", state["phase"]

        _simulate_dispatch(test_ctx, state, graph, team)
        verdict = _mock_verdict(test_ctx, f"{ar}/verdict-result-v1.json", "snap-v1", "fix", ["F-001"])
        _simulate_report(test_ctx, state, graph, team, "verdict", "gatekeeper", verdict, decision="fix")
        assert state["phase"] == "IMPLEMENT", state["phase"]
        assert state["counters"]["fix"] == 1, state["counters"]

        _simulate_dispatch(test_ctx, state, graph, team)
        (root / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
        snap = engine.snapshot(test_ctx, state, "snap-v2")
        impl = _mock_impl(test_ctx, f"{ar}/impl-v2.json", 2, snap["manifest"])
        _simulate_report(test_ctx, state, graph, team, "impl_done", "builder", impl)
        _simulate_dispatch(test_ctx, state, graph, team)
        findings = _mock_findings(test_ctx, f"{ar}/findings-impl-v2.json", "snap-v2", [])
        _simulate_report(test_ctx, state, graph, team, "findings_done", "auditor", findings)
        _simulate_dispatch(test_ctx, state, graph, team)
        verdict = _mock_verdict(test_ctx, f"{ar}/verdict-result-v2.json", "snap-v2", "approve", [])
        _simulate_report(test_ctx, state, graph, team, "verdict", "gatekeeper", verdict, decision="approve")
        assert state["phase"] == "VERDICT_CHECK", state["phase"]

        _simulate_dispatch(test_ctx, state, graph, team)
        check = _mock_verdict_check(test_ctx, f"{ar}/verdict-check-v1.json", "verdict-result-v2", "confirmed")
        _simulate_report(test_ctx, state, graph, team, "verdict_check", "auditor", check, decision="confirmed")
        assert state["phase"] == "DONE", state["phase"]

    with tempfile.TemporaryDirectory(prefix="graphloop-selftest-cap-") as tmp:
        root = Path(tmp)
        test_ctx = store.Context.for_root(root, asset_dir=asset_dir, runtime_dir=root / ".graphloop")
        test_ctx.ensure_layout()
        store.write_baseline(test_ctx)
        state = engine.new_state(test_ctx, graph, team, "cap selftest", "cap path works")
        state["ready"] = {role: True for role in engine.WORKER_ROLES}
        state["dispatches"] = {
            role: {"task_id": f"task_{role}", "dispatch_id": f"ctx_{role}"}
            for role in engine.WORKER_ROLES
        }
        ar = state["artifact_root"]
        _simulate_dispatch(test_ctx, state, graph, team)
        plan = _mock_plan(test_ctx, 1, ["src/"], ar)
        _simulate_report(test_ctx, state, graph, team, "plan_done", "planner", plan)
        _simulate_dispatch(test_ctx, state, graph, team)
        findings = _mock_findings(
            test_ctx,
            f"{ar}/findings-plan-v1.json",
            "plan-v1",
            [{"id": "F-001", "severity": "blocking", "claim": "need changes", "evidence": "plan-v1 section 4", "status": "open"}],
        )
        _simulate_report(test_ctx, state, graph, team, "findings_done", "auditor", findings)
        assert state["phase"] == "PLAN_DRAFT", state["phase"]
        _simulate_dispatch(test_ctx, state, graph, team)
        plan = _mock_plan(test_ctx, 2, ["src/"], ar)
        _simulate_report(test_ctx, state, graph, team, "plan_done", "planner", plan)
        _simulate_dispatch(test_ctx, state, graph, team)
        findings = _mock_findings(
            test_ctx,
            f"{ar}/findings-plan-v2.json",
            "plan-v2",
            [{"id": "F-001", "severity": "blocking", "claim": "still need changes", "evidence": "plan-v2 section 4", "status": "open"}],
        )
        _simulate_report(test_ctx, state, graph, team, "findings_done", "auditor", findings)
        assert state["phase"] == "PLAN_GATE", state["phase"]
        _simulate_dispatch(test_ctx, state, graph, team)
        verdict = _mock_verdict(test_ctx, f"{ar}/verdict-plan-v2.json", "plan-v2", "revise", ["F-001"])
        _simulate_report(test_ctx, state, graph, team, "verdict", "gatekeeper", verdict, decision="revise")
        assert state["phase"] == "BLOCKED", state["phase"]
        assert "revise" not in state["escalation"]["options"], state["escalation"]["options"]
        engine.apply_user_decision(test_ctx, state, graph, "approve", "selftest override")
        assert state["phase"] == "IMPLEMENT", state["phase"]

    print("selftest ok: 正常闭环 + 方案封顶/用户裁决路径")
    return 0


def cmd_snapshot(args: argparse.Namespace, ctx: store.Context) -> int:
    graph, team, state = _load_runtime(ctx)
    allowed = [item.strip() for item in args.allowed.split(",") if item.strip()] if args.allowed else None
    result = engine.snapshot(ctx, state, args.name, allowed=allowed)
    if args.json:
        print(json.dumps(result["data"], ensure_ascii=False, indent=2))
    else:
        print(f"snapshot: {result['manifest']}")
        print("changed: " + (", ".join(result["changed"]) or "(none)"))
        if result["violations"]:
            print("越界文件:", ", ".join(result["violations"]))
    return 0 if not result["violations"] else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gl",
        description="潮池 Graph Loop：状态、路由和闸门由脚本负责，worker 只生产各自产物。",
    )
    parser.add_argument("--root", help="工作区根目录；默认是脚本所在项目的根目录")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("start", help="初始化一个闭环（不启动 worker）")
    p.add_argument("--goal", required=True)
    p.add_argument("--accept", default="由方案者给出可验证验收条目")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("up", help="创建 ORCA Run、启动四个 worker，并准备点火")
    p.add_argument("--goal")
    p.add_argument("--accept", default="由方案者给出可验证验收条目")
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--worktree", default="current", help="worker 的 Orca worktree selector；默认 current")
    p.set_defaults(func=cmd_up)

    p = sub.add_parser("boot", help="Agent 友好：无闭环则 up，已绑定则 tick")
    p.add_argument("--goal")
    p.add_argument("--accept", default="由方案者给出可验证验收条目")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--worktree", default="current", help="worker 的 Orca worktree selector；默认 current")
    p.set_defaults(func=cmd_boot)

    p = sub.add_parser("new", help="结束/放弃旧闭环，新建 Run（不抢旧 Run）")
    p.add_argument("--goal", required=True)
    p.add_argument("--accept", default="由方案者给出可验证验收条目")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--worktree", default="current", help="worker 的 Orca worktree selector；默认 current")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("status", help="查看进度、当前负责人和下一步")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-write", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("coordinator", help="在新 Orca chat 里打开管水母")
    p.add_argument("--agent", help="默认读 team.json 的 coordinator.agent")
    p.add_argument("--surface", choices=["chat", "terminal"], default="chat")
    p.add_argument("--resume", action="store_true", help="旧管水母 chat 关闭后，恢复已有 Run")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--print-prompt", action="store_true", help="只打印可粘贴的 prompt，不 launch")
    p.set_defaults(func=cmd_coordinator)

    p = sub.add_parser("whoami", help="检查当前窗口是否是管水母")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_whoami)

    p = sub.add_parser("tick", help="协调者专用：收消息、校验、推进状态、派一条工")
    p.add_argument("--local", action="store_true", help="使用 .graphloop/inbox 的本地消息，不调用 ORCA")
    p.add_argument("--dry-run", action="store_true", help="只预览，不消费、不保存、不发消息")
    p.add_argument("--allow-graph-change", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_tick)

    p = sub.add_parser("report", help="worker 专用：校验产物并回报")
    p.add_argument("--role", required=True, choices=list(engine.WORKER_ROLES))
    p.add_argument("--kind", required=True, choices=["ready", "plan_done", "findings_done", "verdict", "impl_done", "verdict_check"])
    p.add_argument("--artifact")
    p.add_argument("--extra")
    p.add_argument("--decision")
    p.add_argument("--summary")
    p.add_argument("--task-id")
    p.add_argument("--dispatch-id")
    p.add_argument("--local", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("decide", help="用户裁决：approve / revise / change / abort")
    p.add_argument("--option", required=True, choices=["approve", "revise", "change", "abort"])
    p.add_argument("--note", default="")
    p.add_argument("--tick", action="store_true", help="记录后立刻推进一次")
    p.set_defaults(func=cmd_decide)

    p = sub.add_parser("abort", help="终止闭环并停止 worker")
    p.add_argument("--no-stop", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_abort)

    p = sub.add_parser("snapshot", help="园丁鸟专用：不用 git 生成可定位快照")
    p.add_argument("--name", required=True)
    p.add_argument("--allowed", help="逗号分隔的允许路径前缀；默认读方案的 allowed_paths")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("log", help="查看最近流水")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("artifacts", help="列出当前产物")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_artifacts)

    p = sub.add_parser("graph", help="查看图和状态说明")
    p.add_argument("--mermaid", action="store_true")
    p.set_defaults(func=cmd_graph)

    p = sub.add_parser("doctor", help="检查配置、状态和 ORCA 环境")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("selftest", help="离线跑通正常路径和封顶路径")
    p.set_defaults(func=cmd_selftest)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ctx = store.Context.for_root(Path(args.root)) if args.root else store.Context.default()
    try:
        return int(args.func(args, ctx))
    except (engine.LoopError, orca.OrcaError, FileNotFoundError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())