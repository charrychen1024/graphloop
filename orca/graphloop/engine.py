from __future__ import annotations

import difflib
import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from . import store


class LoopError(Exception):
    pass


class ValidationError(LoopError):
    pass


WORKER_ROLES = ("planner", "auditor", "gatekeeper", "builder")
TERMINAL_PHASES = {"DONE", "ABORTED"}
PLAN_SECTIONS = (
    "背景与目标",
    "范围",
    "实施步骤",
    "验收条目",
    "必跑测试清单",
    "风险与回滚",
)
PLAN_META_RE = re.compile(r"<!--\s*gl-plan\s*(\{.*?\})\s*-->", re.DOTALL)


def role_name(team: dict, role: str | None) -> str:
    if not role:
        return "-"
    return team.get("roles", {}).get(role, {}).get("name", role)


def idle_active() -> dict:
    return {
        "role": None,
        "phase": None,
        "thread": None,
        "round": 0,
        "task": None,
        "task_id": None,
        "dispatch_id": None,
        "status": "idle",
        "since": None,
    }


def new_state(ctx: store.Context, graph: dict, team: dict, goal: str, acceptance: str) -> dict:
    stamp = store.now_iso()
    loop_id = "gl_" + stamp.replace("-", "").replace(":", "").replace("+", "_")[:15] + "_" + uuid.uuid4().hex[:6]
    return {
        "schema": "graphloop/state/v1",
        "loop_id": loop_id,
        "artifact_root": f"artifacts/{loop_id}",
        "goal": goal,
        "acceptance": acceptance,
        "phase": graph["start"],
        "counters": {"plan": 0, "review": 0, "fix": 0, "verdict": 0, "user": 0},
        "caps": dict(graph["caps"]),
        "graph_hash": store.hash_json(graph),
        "active": idle_active(),
        "dispatches": {},
        "ready": {role: False for role in WORKER_ROLES},
        "artifacts": {},
        "history": [],
        "processed": [],
        "escalation": None,
        "run_id": None,
        "started_at": stamp,
        "updated_at": stamp,
        "completed_at": None,
    }


def _rel_under_root(ctx: store.Context, raw: str) -> tuple[str, Path]:
    path = ctx.resolve(raw)
    try:
        rel = path.relative_to(ctx.root).as_posix()
    except ValueError as exc:
        raise ValidationError(f"产物路径越出工作区：{raw}") from exc
    return rel, path


def _is_allowed_output(team: dict, role: str, rel: str) -> bool:
    prefixes = team.get("roles", {}).get(role, {}).get("write_allow", [])
    return any(rel.startswith(prefix) for prefix in prefixes)


def _load_json_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"不是合法 JSON：{path}（{exc.msg} 第 {exc.lineno} 行）") from exc
    if not isinstance(data, dict):
        raise ValidationError(f"JSON 顶层必须是对象：{path}")
    return data


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def parse_plan(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    missing = [section for section in PLAN_SECTIONS if section not in text]
    if missing:
        raise ValidationError("方案缺少段落：" + "、".join(missing))
    match = PLAN_META_RE.search(text)
    if not match:
        raise ValidationError("方案缺少 <!-- gl-plan ... --> 元数据块")
    try:
        meta = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"gl-plan 元数据不是合法 JSON：{exc.msg}") from exc
    _require(bool(meta.get("goal")), "gl-plan.goal 不能为空")
    allowed = meta.get("allowed_paths")
    _require(isinstance(allowed, list) and bool(allowed), "gl-plan.allowed_paths 必须是非空数组")
    _require(all(isinstance(item, str) and item.strip() for item in allowed), "allowed_paths 里必须是非空字符串")
    acceptance = meta.get("acceptance")
    _require(isinstance(acceptance, list) and bool(acceptance), "gl-plan.acceptance 必须是非空数组")
    for index, item in enumerate(acceptance, 1):
        _require(isinstance(item, dict), f"第 {index} 条验收不是对象")
        for field in ("id", "statement", "proof"):
            _require(bool(item.get(field)), f"第 {index} 条验收缺少 {field}")
    tests = meta.get("required_tests")
    _require(isinstance(tests, list) and bool(tests), "gl-plan.required_tests 必须是非空数组")
    for index, item in enumerate(tests, 1):
        _require(isinstance(item, dict), f"第 {index} 条必跑测试不是对象")
        for field in ("id", "command"):
            _require(bool(item.get(field)), f"第 {index} 条必跑测试缺少 {field}")
    return meta


def parse_findings(path: Path) -> dict:
    data = _load_json_file(path)
    _require(bool(data.get("target")), "findings.target 不能为空")
    conclusion = data.get("conclusion")
    _require(conclusion in {"no_changes", "findings"}, "findings.conclusion 必须是 no_changes 或 findings")
    findings = data.get("findings")
    _require(isinstance(findings, list), "findings.findings 必须是数组")
    if conclusion == "no_changes":
        _require(not findings, "conclusion=no_changes 时 findings 必须为空")
    if conclusion == "findings":
        _require(bool(findings), "conclusion=findings 时 findings 不能为空")
    seen: set[str] = set()
    for index, item in enumerate(findings, 1):
        _require(isinstance(item, dict), f"第 {index} 条 finding 不是对象")
        for field in ("id", "severity", "claim", "evidence"):
            _require(bool(item.get(field)), f"第 {index} 条 finding 缺少 {field}")
        _require(item["severity"] in {"blocking", "major", "minor"}, f"{item['id']} 的 severity 不合法")
        _require(len(str(item["evidence"]).strip()) >= 8, f"{item['id']} 的 evidence 太短")
        _require(item["id"] not in seen, f"finding id 重复：{item['id']}")
        seen.add(item["id"])
    return data


def parse_verdict(path: Path, phase: str) -> dict:
    data = _load_json_file(path)
    _require(bool(data.get("target")), "verdict.target 不能为空")
    decision = data.get("decision")
    allowed = {"approve", "revise", "escalate"} if phase == "PLAN_GATE" else {"approve", "fix", "escalate"}
    _require(decision in allowed, f"{phase} 的 decision 必须是 {'/'.join(sorted(allowed))}")
    blocking = data.get("blocking")
    _require(isinstance(blocking, list), "verdict.blocking 必须是数组")
    evidence = data.get("evidence_refs")
    _require(isinstance(evidence, list) and bool(evidence), "verdict.evidence_refs 必须是非空数组")
    _require(all(isinstance(item, str) and item.strip() for item in evidence), "evidence_refs 里必须是非空字符串")
    _require(bool(data.get("reason")), "verdict.reason 不能为空")
    if decision == "approve":
        _require(not blocking, "approve 时 blocking 必须为空")
    if decision in {"revise", "fix"}:
        _require(bool(blocking), f"{decision} 时 blocking 不能为空")
    return data


def parse_impl(ctx: store.Context, path: Path, state: dict) -> dict:
    data = _load_json_file(path)
    _require(isinstance(data.get("round"), int) and data["round"] >= 0, "impl.round 必须是 >= 0 的整数")
    _require(bool(data.get("snapshot")), "impl.snapshot 不能为空")
    files = data.get("files_modified")
    _require(isinstance(files, list) and bool(files), "impl.files_modified 必须是非空数组")
    tests = data.get("tests")
    _require(isinstance(tests, list) and bool(tests), "impl.tests 必须是非空数组")
    for index, item in enumerate(tests, 1):
        _require(isinstance(item, dict), f"第 {index} 条测试不是对象")
        _require(bool(item.get("command")), f"第 {index} 条测试缺少 command")
        _require(item.get("status") in {"pass", "fail"}, f"第 {index} 条测试 status 不合法")
    _require(any(item.get("status") == "pass" for item in tests), "tests 里没有任何 pass 条目")
    snapshot_raw = str(data["snapshot"])
    snapshot_rel, snapshot_path = _rel_under_root(ctx, snapshot_raw)
    snapshot_root = f"{state.get('artifact_root') or 'artifacts'}/snapshots/"
    _require(snapshot_rel.startswith(snapshot_root), f"snapshot 必须放在 {snapshot_root} 下")
    _require(snapshot_path.is_file(), f"snapshot 清单不存在：{snapshot_raw}")
    manifest = _load_json_file(snapshot_path)
    violations = manifest.get("violations") or []
    _require(not violations, "快照越出方案允许范围：" + "、".join(map(str, violations)))
    changed = set(manifest.get("changed", [])) | set(manifest.get("added", [])) | set(manifest.get("deleted", []))
    for item in files:
        _require(item in changed, f"files_modified 里的 {item} 不在快照变更里")
    return data


def _enforce_required_tests(ctx: store.Context, state: dict, impl: dict) -> None:
    plan_raw = state.get("artifacts", {}).get("plan")
    _require(bool(plan_raw), "没有最终方案，不能验收实施记录")
    plan_meta = parse_plan(ctx.resolve(plan_raw))
    required = [str(item["command"]) for item in plan_meta.get("required_tests", [])]
    present = {str(item.get("command")) for item in impl.get("tests", [])}
    missing = [command for command in required if command not in present]
    _require(not missing, "缺少必跑测试：" + "、".join(missing))


def parse_verdict_check(path: Path) -> dict:
    data = _load_json_file(path)
    _require(bool(data.get("target")), "verdict_check.target 不能为空")
    _require(data.get("decision") in {"confirmed", "conflict"}, "verdict_check.decision 必须是 confirmed 或 conflict")
    evidence = data.get("evidence_refs")
    _require(isinstance(evidence, list) and bool(evidence), "verdict_check.evidence_refs 必须是非空数组")
    _require(bool(data.get("reason")), "verdict_check.reason 不能为空")
    return data


def _expected_artifact_name(state: dict, kind: str) -> str | None:
    plan_version = state["counters"]["plan"] + 1
    impl_version = state["counters"]["fix"] + 1
    if kind == "plan_done":
        return f"plan-v{plan_version}.md"
    if kind == "findings_done":
        if state["phase"] == "PLAN_REVIEW":
            return f"findings-plan-v{state['counters']['plan']}.json"
        if state["phase"] == "AUDIT":
            return f"findings-impl-v{impl_version}.json"
    if kind == "verdict":
        if state["phase"] == "PLAN_GATE":
            return f"verdict-plan-v{state['counters']['plan']}.json"
        if state["phase"] == "RESULT_GATE":
            return f"verdict-result-v{impl_version}.json"
    if kind == "impl_done":
        return f"impl-v{impl_version}.json"
    if kind == "verdict_check":
        return f"verdict-check-v{state['counters']['verdict']}.json"
    return None


def validate_event(ctx: store.Context, state: dict, team: dict, event: dict) -> dict:
    kind = event.get("kind")
    _require(kind in {"plan_done", "findings_done", "verdict", "impl_done", "verdict_check"}, f"未知事件类型：{kind}")
    role = event.get("from")
    _require(role in WORKER_ROLES, f"未知角色：{role}")
    artifact = event.get("artifact")
    _require(isinstance(artifact, dict), "消息缺少 artifact 对象")
    raw_path = artifact.get("path")
    _require(bool(raw_path), "消息缺少 artifact.path")
    rel, path = _rel_under_root(ctx, str(raw_path))
    _require(_is_allowed_output(team, role, rel), f"{role} 不允许写这个路径：{rel}")
    expected_name = _expected_artifact_name(state, kind)
    _require(expected_name is None or Path(rel).name == expected_name, f"产物文件名应为 {expected_name}，实际是 {Path(rel).name}")
    prefixes = team.get("roles", {}).get(role, {}).get("output_prefixes", [])
    _require(any(Path(rel).name.startswith(prefix) for prefix in prefixes), f"{role} 只能写 {prefixes} 这类产物：{rel}")
    _require(path.is_file(), f"产物不存在：{rel}")
    if kind == "plan_done":
        _require(re.match(r"plan-v\d+\.md$", Path(rel).name) is not None, "方案文件名必须是 plan-v<N>.md")
        data = parse_plan(path)
    elif kind == "findings_done":
        data = parse_findings(path)
    elif kind == "verdict":
        data = parse_verdict(path, state["phase"])
        if state["phase"] == "RESULT_GATE" and data["decision"] == "approve":
            impl_raw = state.get("artifacts", {}).get("impl")
            if impl_raw:
                impl = _load_json_file(ctx.resolve(impl_raw))
                if any(item.get("status") == "fail" for item in impl.get("tests", [])):
                    raise ValidationError("必跑测试存在失败，不能签批；必须打回或升级")
    elif kind == "impl_done":
        data = parse_impl(ctx, path, state)
        _require(
            data["round"] == state["counters"]["fix"] + 1,
            f"impl.round 应为 {state['counters']['fix'] + 1}，实际是 {data['round']}",
        )
        _enforce_required_tests(ctx, state, data)
    elif kind == "verdict_check":
        data = parse_verdict_check(path)
    else:
        raise ValidationError(f"未知事件类型：{kind}")
    return {"path": rel, "data": data}


def find_transition(graph: dict, phase: str, route: str) -> dict | None:
    for item in graph.get("transitions", []):
        if item.get("from") == phase and item.get("on") == route:
            return item
    return None


def _has_substantive(findings: dict) -> bool:
    return any(item.get("severity") in {"blocking", "major"} for item in findings.get("findings", []))


def route_for(state: dict, event: dict, parsed: dict) -> str:
    phase = state["phase"]
    kind = event["kind"]
    caps = state["caps"]
    counters = state["counters"]
    if kind == "plan_done":
        return "plan_done"
    if kind == "impl_done":
        return "impl_done"
    if kind == "findings_done":
        if phase == "AUDIT":
            return "findings_done"
        if phase == "PLAN_REVIEW":
            if not _has_substantive(parsed["data"]):
                return "clean"
            if counters["review"] + 1 > caps["review"] or counters["plan"] >= caps["plan"]:
                return "review_cap"
            return "disputed"
        raise ValidationError(f"{phase} 不接受 findings_done")
    if kind == "verdict":
        decision = parsed["data"]["decision"]
        if phase == "PLAN_GATE":
            if decision == "revise" and counters["plan"] >= caps["plan"]:
                return "plan_cap"
            return decision
        if phase == "RESULT_GATE":
            if decision == "fix" and counters["fix"] >= caps["fix"]:
                return "fix_cap"
            return decision
        raise ValidationError(f"{phase} 不接受 verdict")
    if kind == "verdict_check":
        decision = parsed["data"]["decision"]
        if decision == "confirmed":
            return "confirmed"
        if counters["verdict"] >= caps["verdict"]:
            return "verdict_cap"
        return "conflict"
    raise ValidationError(f"未知事件类型：{kind}")


def _block_targets(phase: str, route: str) -> tuple[str | None, str | None]:
    if phase == "PLAN_GATE":
        return "IMPLEMENT", "PLAN_DRAFT"
    if phase == "RESULT_GATE":
        return "DONE", "IMPLEMENT"
    if phase == "VERDICT_CHECK":
        return "DONE", "RESULT_GATE"
    return None, None


def _write_escalation(ctx: store.Context, state: dict, graph: dict, escalation: dict) -> None:
    options = escalation.get("options") or []
    labels = graph.get("user_options", {})
    lines = [
        "# ESCALATION",
        "",
        f"- 时间：{store.now_iso()}",
        f"- 目标：{state.get('goal', '')}",
        f"- 卡在：{escalation.get('source_phase', '-')}",
        f"- 原因：{escalation.get('reason', '')}",
        "",
        "## 需要你决定什么",
        "",
        escalation.get("question", ""),
        "",
        "## 可选动作",
        "",
    ]
    for key in options:
        meta = labels.get(key, {})
        lines.append(f"- `{key}`：{meta.get('label', '')}。{meta.get('description', '')}")
    lines.append("")
    lines.append("用 `./gl decide --option <动作> --note \"<你的理由或新目标>\"` 记录决定。")
    ctx.escalation_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def enter_blocked(
    ctx: store.Context,
    state: dict,
    graph: dict,
    source_phase: str,
    reason: str,
    question: str,
    approve_to: str | None,
    revise_to: str | None,
    options: list[str] | None = None,
) -> None:
    if state["counters"]["user"] >= state["caps"]["user"]:
        state["phase"] = "ABORTED"
        state["active"] = idle_active()
        state["escalation"] = {
            "reason": "用户裁决次数已达上限，闭环强制终止。",
            "source_phase": source_phase,
        }
        state["history"].append(
            {
                "ts": store.now_iso(),
                "event": "user_cap_reached",
                "from": source_phase,
                "to": "ABORTED",
                "reason": reason,
            }
        )
        return
    allowed = list(options or ["approve", "revise", "change", "abort"])
    if not approve_to and "approve" in allowed:
        allowed.remove("approve")
    counters = state["counters"]
    caps = state["caps"]
    if revise_to == "PLAN_DRAFT" and counters["plan"] >= caps["plan"] and "revise" in allowed:
        allowed.remove("revise")
    if revise_to == "IMPLEMENT" and counters["fix"] >= caps["fix"] and "revise" in allowed:
        allowed.remove("revise")
    if revise_to == "RESULT_GATE" and counters["verdict"] >= caps["verdict"] and "revise" in allowed:
        allowed.remove("revise")
    state["phase"] = "BLOCKED"
    state["active"] = idle_active()
    state["escalation"] = {
        "source_phase": source_phase,
        "reason": reason,
        "question": question,
        "approve_to": approve_to,
        "revise_to": revise_to,
        "options": allowed,
        "created_at": store.now_iso(),
    }
    state["history"].append(
        {
            "ts": store.now_iso(),
            "event": "blocked",
            "from": source_phase,
            "to": "BLOCKED",
            "reason": reason,
            "options": allowed,
        }
    )
    _write_escalation(ctx, state, graph, state["escalation"])


def apply_event(ctx: store.Context, state: dict, graph: dict, team: dict, event: dict) -> dict:
    kind = event.get("kind")
    role = event.get("from")
    if kind == "ready":
        _require(role in WORKER_ROLES, f"未知角色：{role}")
        state["ready"][role] = True
        state["processed"].append(event.get("id"))
        state["history"].append({"ts": store.now_iso(), "event": "ready", "role": role})
        return {"ok": True, "action": "ready", "role": role}
    if kind in {"question", "escalation"}:
        question = event.get("summary") or event.get("question") or "worker 请求人工介入"
        enter_blocked(
            ctx,
            state,
            graph,
            state["phase"],
            reason=question,
            question=question,
            approve_to=state["phase"],
            revise_to=state["phase"],
            options=["approve", "change", "abort"],
        )
        state["processed"].append(event.get("id"))
        return {"ok": True, "action": "blocked", "reason": question}

    active = state.get("active") or {}
    _require(active.get("role") == role, f"现在不是 {role} 的回合（当前 {active.get('role') or '空闲'}）")
    _require(active.get("phase") == state["phase"], f"消息阶段 {event.get('phase')} 与当前阶段 {state['phase']} 不一致")
    parsed = validate_event(ctx, state, team, event)
    route = route_for(state, event, parsed)
    phase = state["phase"]
    transition = find_transition(graph, phase, route)
    if transition is None:
        question = (
            f"{phase} 收到 {route}，但图里没有这条边。"
            "这是契约洞，不是 worker 的错；需要人决定是否补边或终止。"
        )
        enter_blocked(
            ctx,
            state,
            graph,
            phase,
            reason=question,
            question=question,
            approve_to=None,
            revise_to=None,
            options=["change", "abort"],
        )
        state["processed"].append(event.get("id"))
        return {"ok": True, "action": "blocked", "reason": "graph_hole", "route": route}

    inc = transition.get("inc")
    if inc:
        state["counters"][inc] += 1
    artifact_key = transition.get("artifact")
    if artifact_key:
        state["artifacts"][artifact_key] = parsed["path"]
    if kind == "impl_done":
        state["artifacts"]["snapshot"] = parsed["data"]["snapshot"]

    old_phase = phase
    new_phase = transition["to"]
    state["phase"] = new_phase
    state["active"] = idle_active()
    state["history"].append(
        {
            "ts": store.now_iso(),
            "event": "transition",
            "from": old_phase,
            "to": new_phase,
            "route": route,
            "role": role,
            "artifact": parsed["path"],
        }
    )
    state["processed"].append(event.get("id"))

    if new_phase == "BLOCKED":
        approve_to, revise_to = _block_targets(old_phase, route)
        reason = parsed["data"].get("reason") or parsed["data"].get("summary") or f"{old_phase} 需要用户裁决"
        question = f"{team.get('roles', {}).get(role, {}).get('name', role)} 在 {graph['states'][old_phase]['label']} 触发升级：{reason}"
        enter_blocked(
            ctx,
            state,
            graph,
            old_phase,
            reason,
            question,
            approve_to,
            revise_to,
        )
        new_phase = state["phase"]
    if new_phase == "DONE":
        state["completed_at"] = store.now_iso()
    return {
        "ok": True,
        "action": "transition",
        "from": old_phase,
        "to": new_phase,
        "route": route,
        "role": role,
        "artifact": parsed["path"],
    }


def apply_user_decision(ctx: store.Context, state: dict, graph: dict, option: str, note: str) -> dict:
    _require(state["phase"] == "BLOCKED", "当前不在等待用户裁决阶段")
    escalation = state.get("escalation") or {}
    options = escalation.get("options") or []
    _require(option in options, f"不可用的动作：{option}；可选 {', '.join(options)}")
    if option == "change":
        _require(bool(note.strip()), "change 需要 --note 写清新的目标")
    state["counters"]["user"] += 1
    source = escalation.get("source_phase")
    if option == "abort":
        state["phase"] = "ABORTED"
    elif option == "change":
        state["goal"] = note.strip()
        state["counters"].update({"plan": 0, "review": 0, "fix": 0, "verdict": 0})
        state["artifacts"] = {}
        state["phase"] = "PLAN_DRAFT"
    elif option == "approve":
        target = escalation.get("approve_to")
        _require(bool(target), "这个升级没有可用的“接受”路径，请改目标或终止")
        state["phase"] = target
    elif option == "revise":
        target = escalation.get("revise_to")
        _require(bool(target), "这个升级没有可用的“打回”路径，请改目标或终止")
        if target == "PLAN_DRAFT":
            _require(state["counters"]["plan"] < state["caps"]["plan"], "方案上限已到，不能再打回；只能接受、改目标或终止")
        if target == "IMPLEMENT":
            _require(state["counters"]["fix"] < state["caps"]["fix"], "修复上限已到，不能再打回；只能接受、改目标或终止")
        if target == "RESULT_GATE":
            _require(state["counters"]["verdict"] < state["caps"]["verdict"], "核对上限已到，不能再打回；只能接受、改目标或终止")
        state["phase"] = target
    else:
        raise ValidationError(f"未知裁决动作：{option}")
    state["active"] = idle_active()
    state["escalation"] = None
    if state["phase"] == "DONE":
        state["completed_at"] = store.now_iso()
    state["history"].append(
        {
            "ts": store.now_iso(),
            "event": "user_decision",
            "option": option,
            "note": note,
            "from": source,
            "to": state["phase"],
        }
    )
    return {"ok": True, "action": "user_decision", "option": option, "to": state["phase"], "note": note}


def _need(state: dict, key: str) -> str:
    value = state.get("artifacts", {}).get(key)
    if not value:
        raise ValidationError(f"缺少产物：{key}")
    return value


def _body_for(state: dict, phase: str, role: str, round_no: int, thread: str, write_to: str, report: str, inputs: dict) -> str:
    lines = [
        f"目标：{state['goal']}",
        f"验收标准：{state.get('acceptance') or '由方案者给出可验证条目'}",
        f"阶段：{phase}",
        f"轮次：{round_no}",
        f"线程：{thread}",
        "",
        "请先读：",
    ]
    for key, value in inputs.items():
        lines.append(f"- {key}: {value}")
    lines.extend(
        [
            "",
            f"本轮只写：{write_to}",
            f"完成后运行：{report}",
            "",
            f"如不确定你的角色边界，重读 graphloop/roles/{role}.md。",
        ]
    )
    return "\n".join(lines)


def build_dispatch(state: dict, graph: dict, team: dict) -> dict:
    phase = state["phase"]
    owner = graph["states"][phase].get("owner")
    _require(owner in WORKER_ROLES, f"当前阶段 {phase} 没有可派工的角色")
    counters = state["counters"]
    root = state.get("artifact_root") or "artifacts"
    inputs: dict[str, str] = {}
    if phase == "PLAN_DRAFT":
        round_no = counters["plan"] + 1
        thread = f"plan-r{round_no}"
        task = "plan_draft"
        write_to = f"{root}/plan-v{round_no}.md"
        report = f"./gl report --role planner --kind plan_done --artifact {write_to}"
        if state["artifacts"].get("findings_plan"):
            inputs["上一轮复核"] = state["artifacts"]["findings_plan"]
        if state["artifacts"].get("plan_verdict"):
            inputs["上一轮闸门裁决"] = state["artifacts"]["plan_verdict"]
        if state["artifacts"].get("plan"):
            inputs["上一版方案"] = state["artifacts"]["plan"]
    elif phase == "PLAN_REVIEW":
        round_no = counters["plan"]
        thread = f"review-r{round_no}"
        task = "plan_review"
        inputs["方案"] = _need(state, "plan")
        write_to = f"{root}/findings-plan-v{round_no}.json"
        report = f"./gl report --role auditor --kind findings_done --artifact {write_to}"
    elif phase == "PLAN_GATE":
        round_no = counters["plan"]
        thread = f"gate-plan-r{round_no}"
        task = "plan_gate"
        inputs["方案"] = _need(state, "plan")
        inputs["方案复核"] = _need(state, "findings_plan")
        write_to = f"{root}/verdict-plan-v{round_no}.json"
        report = f"./gl report --role gatekeeper --kind verdict --artifact {write_to} --decision approve|revise|escalate"
    elif phase == "IMPLEMENT":
        fix_round = counters["fix"]
        impl_version = fix_round + 1
        round_no = impl_version
        thread = f"impl-r{impl_version}"
        task = "implement" if fix_round == 0 else "fix"
        inputs["最终方案"] = _need(state, "plan")
        inputs["方案闸门裁决"] = _need(state, "plan_verdict")
        if state["artifacts"].get("result_verdict"):
            inputs["上一轮结果裁决"] = state["artifacts"]["result_verdict"]
        inputs["快照目录"] = f"{root}/snapshots/snap-v{impl_version}"
        write_to = f"{root}/impl-v{impl_version}.json"
        report = f"./gl report --role builder --kind impl_done --artifact {write_to}"
    elif phase == "AUDIT":
        impl_version = counters["fix"] + 1
        round_no = impl_version
        thread = f"audit-r{impl_version}"
        task = "audit"
        inputs["最终方案"] = _need(state, "plan")
        inputs["实现记录"] = _need(state, "impl")
        inputs["快照"] = _need(state, "snapshot")
        write_to = f"{root}/findings-impl-v{impl_version}.json"
        report = f"./gl report --role auditor --kind findings_done --artifact {write_to}"
    elif phase == "RESULT_GATE":
        impl_version = counters["fix"] + 1
        round_no = impl_version
        thread = f"gate-result-r{impl_version}"
        task = "result_gate"
        inputs["最终方案"] = _need(state, "plan")
        inputs["实现记录"] = _need(state, "impl")
        inputs["实现审查"] = _need(state, "findings_impl")
        inputs["快照"] = _need(state, "snapshot")
        write_to = f"{root}/verdict-result-v{impl_version}.json"
        report = f"./gl report --role gatekeeper --kind verdict --artifact {write_to} --decision approve|fix|escalate"
    elif phase == "VERDICT_CHECK":
        verdict_round = counters["verdict"]
        round_no = verdict_round
        thread = f"check-r{verdict_round}"
        task = "verdict_check"
        inputs["结果裁决"] = _need(state, "result_verdict")
        inputs["实现审查"] = _need(state, "findings_impl")
        write_to = f"{root}/verdict-check-v{verdict_round}.json"
        report = f"./gl report --role auditor --kind verdict_check --artifact {write_to} --decision confirmed|conflict"
    else:
        raise ValidationError(f"当前阶段 {phase} 不派工")

    role_meta = team["roles"][owner]
    dispatch = {
        "kind": "dispatch",
        "role": owner,
        "name": role_meta.get("name", owner),
        "phase": phase,
        "round": round_no,
        "thread": thread,
        "task": task,
        "subject": f"{graph['states'][phase]['label']} · {role_meta.get('name', owner)}",
        "write_to": write_to,
        "report": report,
        "body": _body_for(state=state, phase=phase, role=owner, round_no=round_no, thread=thread, write_to=write_to, report=report, inputs=inputs),
        "payload": {
            "kind": "dispatch",
            "from": "coordinator",
            "to": owner,
            "phase": phase,
            "round": round_no,
            "thread": thread,
            "task": task,
            "inputs": inputs,
            "write_to": write_to,
            "report": report,
        },
    }
    return dispatch


def next_action(state: dict, graph: dict, team: dict) -> dict:
    phase = state["phase"]
    if phase in TERMINAL_PHASES:
        return {"kind": "done", "phase": phase}
    if phase == "BLOCKED":
        return {"kind": "user", "phase": phase, "escalation": state.get("escalation")}
    owner = graph["states"][phase].get("owner")
    if owner not in WORKER_ROLES:
        return {"kind": "error", "error": f"阶段 {phase} 没有可派工的 owner"}
    active = state.get("active") or {}
    if active.get("role") == owner and active.get("status") == "dispatched":
        return {"kind": "wait", "phase": phase, "role": owner, "reason": f"等待 {role_name(team, owner)} 回报"}
    if not state.get("ready", {}).get(owner):
        return {"kind": "wait", "phase": phase, "role": owner, "reason": f"{role_name(team, owner)} 尚未 READY"}
    record = state.get("dispatches", {}).get(owner)
    if not record or not record.get("dispatch_id"):
        return {"kind": "error", "error": f"{role_name(team, owner)} 没有可用的 dispatch id，先运行 gl up"}
    dispatch = build_dispatch(state, graph, team)
    dispatch["task_id"] = record.get("task_id")
    dispatch["dispatch_id"] = record.get("dispatch_id")
    dispatch["terminal"] = record.get("terminal")
    dispatch["to"] = f"dispatch:{record.get('dispatch_id')}"
    return {"kind": "dispatch", **dispatch}


def mark_dispatched(state: dict, dispatch: dict, receipt: dict | None = None) -> None:
    role = dispatch["role"]
    receipt = receipt or {}
    task_id = receipt.get("task_id")
    dispatch_id = receipt.get("dispatch_id")
    record = state.setdefault("dispatches", {}).setdefault(role, {})
    if task_id:
        record["task_id"] = task_id
    if dispatch_id:
        record["dispatch_id"] = dispatch_id
    if dispatch.get("terminal"):
        record["terminal"] = dispatch["terminal"]
    state["active"] = {
        "role": role,
        "phase": dispatch["phase"],
        "thread": dispatch["thread"],
        "round": dispatch["round"],
        "task": dispatch["task"],
        "task_id": record.get("task_id"),
        "dispatch_id": record.get("dispatch_id"),
        "status": "dispatched",
        "since": store.now_iso(),
    }
    state["history"].append(
        {
            "ts": store.now_iso(),
            "event": "dispatch",
            "role": role,
            "phase": dispatch["phase"],
            "thread": dispatch["thread"],
            "round": dispatch["round"],
            "task_id": record.get("task_id"),
            "dispatch_id": record.get("dispatch_id"),
        }
    )


def write_summary(ctx: store.Context, state: dict) -> str | None:
    if state.get("phase") != "DONE":
        return None
    plan_meta: dict = {}
    plan_raw = state.get("artifacts", {}).get("plan")
    if plan_raw and ctx.resolve(plan_raw).is_file():
        try:
            plan_meta = parse_plan(ctx.resolve(plan_raw))
        except ValidationError:
            plan_meta = {}
    verdict: dict = {}
    verdict_raw = state.get("artifacts", {}).get("result_verdict")
    if verdict_raw and ctx.resolve(verdict_raw).is_file():
        try:
            verdict = _load_json_file(ctx.resolve(verdict_raw))
        except ValidationError:
            verdict = {}
    findings: dict = {}
    findings_raw = state.get("artifacts", {}).get("findings_impl")
    if findings_raw and ctx.resolve(findings_raw).is_file():
        try:
            findings = _load_json_file(ctx.resolve(findings_raw))
        except ValidationError:
            findings = {}
    open_findings = [
        item for item in findings.get("findings", []) if item.get("status", "open") == "open"
    ]
    last_override = None
    for entry in state.get("history", []):
        if entry.get("event") == "user_decision" and entry.get("to") == "DONE" and entry.get("option") == "approve":
            last_override = entry
    lines = [
        "# Graph Loop 完成摘要",
        "",
        f"- 闭环：`{state.get('loop_id')}`",
        f"- 目标：{state.get('goal')}",
        f"- 验收：{state.get('acceptance') or '见方案'}",
        f"- 开始：{state.get('started_at')}",
        f"- 完成：{state.get('completed_at')}",
        f"- 轮次：方案 {state['counters']['plan']} / 修订 {state['counters']['review']} / 修复 {state['counters']['fix']} / 核对 {state['counters']['verdict']}",
        "",
        "## 最终裁决",
        "",
        f"- 结论：{verdict.get('decision', '-')}",
        f"- 理由：{verdict.get('reason', '-')}",
        f"- 未关闭风险：{verdict.get('residual_risk') or '无'}",
        "",
    ]
    if last_override:
        lines.insert(
            len(lines) - 2,
            f"- 用户裁决：接受当前状态（覆盖闸门结论）— {last_override.get('note') or '无备注'}",
        )
    if plan_meta.get("acceptance"):
        lines.extend(["## 验收条目", ""])
        for item in plan_meta["acceptance"]:
            lines.append(f"- `{item.get('id')}` {item.get('statement')} — 证明：`{item.get('proof')}`")
        lines.append("")
    if plan_meta.get("required_tests"):
        lines.extend(["## 必跑测试", ""])
        for item in plan_meta["required_tests"]:
            lines.append(f"- `{item.get('id')}` `{item.get('command')}`")
        lines.append("")
    if open_findings:
        lines.extend(["## 未关闭发现", ""])
        for item in open_findings:
            lines.append(f"- `{item.get('id')}` [{item.get('severity')}] {item.get('claim')} — {item.get('evidence')}")
        lines.append("")
    lines.extend(["## 产物", ""])
    for key, raw in (state.get("artifacts") or {}).items():
        if raw:
            lines.append(f"- `{key}`：`{raw}`")
    lines.extend(
        [
            "",
            "## 如何复跑",
            "",
            "```bash",
            "./gl status",
            "./gl log",
            "./gl artifacts",
            "```",
            "",
        ]
    )
    path = ctx.root / (state.get("artifact_root") or "artifacts") / "SUMMARY.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return ctx.rel(path)


def status_view(ctx: store.Context, state: dict, graph: dict, team: dict) -> dict:
    phase = state["phase"]
    node = graph["states"][phase]
    active = state.get("active") or {}
    artifacts = []
    for key, raw in (state.get("artifacts") or {}).items():
        if not raw:
            continue
        path = ctx.resolve(raw)
        artifacts.append(
            {
                "key": key,
                "path": raw,
                "exists": path.is_file(),
                "size": path.stat().st_size if path.is_file() else 0,
            }
        )
    options = []
    escalation = state.get("escalation") or {}
    labels = graph.get("user_options", {})
    for key in escalation.get("options", []):
        meta = labels.get(key, {})
        options.append(
            {
                "option": key,
                "label": meta.get("label", key),
                "description": meta.get("description", ""),
                "command": f"./gl decide --option {key}" + (' --note "<理由/新目标>"' if key in {"change", "revise"} else ""),
            }
        )
    return {
        "loop_id": state["loop_id"],
        "goal": state["goal"],
        "acceptance": state.get("acceptance"),
        "phase": phase,
        "phase_label": node["label"],
        "phase_step": node.get("step"),
        "owner": node.get("owner"),
        "owner_name": role_name(team, node.get("owner")),
        "user_text": node["user"],
        "next_hint": node["next_hint"],
        "progress": {
            "plan": f"{state['counters']['plan']}/{state['caps']['plan']}",
            "review": f"{state['counters']['review']}/{state['caps']['review']}",
            "fix": f"{state['counters']['fix']}/{state['caps']['fix']}",
            "verdict": f"{state['counters']['verdict']}/{state['caps']['verdict']}",
            "user": f"{state['counters']['user']}/{state['caps']['user']}",
        },
        "active": active,
        "artifacts": artifacts,
        "needs_user": phase == "BLOCKED",
        "escalation": escalation if phase == "BLOCKED" else None,
        "options": options,
        "terminal": phase in TERMINAL_PHASES,
        "graph_changed": bool(state.get("graph_hash") and state["graph_hash"] != store.hash_json(graph)),
        "summary_path": ctx.rel(ctx.root / (state.get("artifact_root") or "artifacts") / "SUMMARY.md") if (ctx.root / (state.get("artifact_root") or "artifacts") / "SUMMARY.md").is_file() else None,
        "run_id": state.get("run_id"),
        "started_at": state.get("started_at"),
        "updated_at": state.get("updated_at"),
        "completed_at": state.get("completed_at"),
    }


def _allowed_prefixes(plan_meta: dict) -> list[str]:
    return [str(item).strip().lstrip("./") for item in plan_meta.get("allowed_paths", []) if str(item).strip()]


def snapshot(ctx: store.Context, state: dict, name: str, allowed: list[str] | None = None) -> dict:
    plan_path = state.get("artifacts", {}).get("plan")
    _require(bool(plan_path), "没有已提交方案，无法确定允许范围")
    plan_meta = parse_plan(ctx.resolve(plan_path))
    prefixes = allowed or _allowed_prefixes(plan_meta)
    baseline = store.load_baseline(ctx)
    base_files: dict[str, str] = baseline.get("files", {})
    current = store.workspace_manifest(ctx)
    all_paths = sorted(set(base_files) | set(current))
    changed: list[str] = []
    added: list[str] = []
    deleted: list[str] = []
    violations: list[str] = []
    for rel in all_paths:
        old = base_files.get(rel)
        new = current.get(rel)
        if old == new:
            continue
        if old is None:
            added.append(rel)
        elif new is None:
            deleted.append(rel)
        else:
            changed.append(rel)
        if not any(rel.startswith(prefix) for prefix in prefixes):
            violations.append(rel)
    snap_dir = ctx.root / (state.get("artifact_root") or "artifacts") / "snapshots" / name
    files_dir = snap_dir / "files"
    if snap_dir.exists():
        shutil.rmtree(snap_dir)
    files_dir.mkdir(parents=True, exist_ok=True)
    file_entries: dict[str, dict] = {}
    diff_chunks: list[str] = []
    for rel in changed + added + deleted:
        new_path = ctx.root / rel
        old_hash = base_files.get(rel)
        new_hash = current.get(rel)
        if new_hash:
            file_entries[rel] = {"sha256": new_hash, "size": new_path.stat().st_size}
            target = files_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(new_path, target)
        old_path = ctx.objects_dir / old_hash if old_hash else None
        if old_path and old_path.is_file() and new_path.is_file():
            try:
                old_text = old_path.read_text(encoding="utf-8").splitlines(keepends=True)
                new_text = new_path.read_text(encoding="utf-8").splitlines(keepends=True)
                diff_chunks.extend(
                    difflib.unified_diff(old_text, new_text, fromfile=f"a/{rel}", tofile=f"b/{rel}")
                )
            except (UnicodeDecodeError, OSError):
                diff_chunks.append(f"# binary changed: {rel}\n")
        elif new_path.is_file():
            try:
                new_text = new_path.read_text(encoding="utf-8").splitlines(keepends=True)
                diff_chunks.extend(difflib.unified_diff([], new_text, fromfile="/dev/null", tofile=f"b/{rel}"))
            except (UnicodeDecodeError, OSError):
                diff_chunks.append(f"# binary added: {rel}\n")
        elif old_path and old_path.is_file():
            try:
                old_text = old_path.read_text(encoding="utf-8").splitlines(keepends=True)
                diff_chunks.extend(difflib.unified_diff(old_text, [], fromfile=f"a/{rel}", tofile="/dev/null"))
            except (UnicodeDecodeError, OSError):
                diff_chunks.append(f"# binary deleted: {rel}\n")
    (snap_dir / "diff.patch").write_text("".join(diff_chunks), encoding="utf-8")
    manifest = {
        "id": name,
        "created_at": store.now_iso(),
        "plan": plan_path,
        "base_created_at": baseline.get("created_at"),
        "changed": changed,
        "added": added,
        "deleted": deleted,
        "files": file_entries,
        "allowed": prefixes,
        "violations": violations,
    }
    manifest_path = snap_dir / "manifest.json"
    store.json_save(manifest_path, manifest)
    return {
        "manifest": ctx.rel(manifest_path),
        "manifest_path": manifest_path,
        "data": manifest,
        "changed": changed + added + deleted,
        "violations": violations,
    }