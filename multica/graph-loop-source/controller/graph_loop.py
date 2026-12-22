"""Validate a Multica Graph Loop event and reduce it without network or disk writes."""

import copy
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


ROUTES = json.loads(Path(__file__).with_name("routes.json").read_text())
LIMITS = ROUTES["limits"]
ROLES = ROUTES["roles"]
HEADER = re.compile(
    r"\[GL\] phase=(\w+) from=([ABCD]) to=CTRL round=(\d+)/(\d+) ref=([a-z0-9-]+)"
)
FINDING_ID = re.compile(r"F-\d{2,}")
ARTIFACTS = {
    "plan_draft": "plan",
    "plan_review": "findings",
    "gate_plan": "verdict",
    "audit": "findings",
    "gate_result": "verdict",
    "verdict_check": "check",
    "plan_change": "verdict",
}


class Invalid(ValueError):
    pass


def require(condition, error):
    if not condition:
        raise Invalid(error)


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def text_map(value):
    return isinstance(value, dict) and bool(value) and all(
        has_text(key) and has_text(item) for key, item in value.items()
    )


def text_content(value):
    return has_text(value) or text_map(value) or (
        isinstance(value, list) and bool(value) and all(map(has_text, value))
    )


def turn(state):
    phase = state["phase"]
    counter = {
        "implement": "fix", "audit": "fix", "gate_result": "fix",
        "verdict_check": "dispute", "plan_change": "plan",
    }.get(phase, "plan")
    return f'{state["counts"][counter]}/{LIMITS[counter]}'


def advance(state, target, source, reason):
    state["phase"] = target
    state["seq"] += 1
    state["last_event"] = source
    state["reason"] = reason
    state["outbox"] = {
        "token": f'gl-{state["seq"]}',
        "to": ROLES.get(target, "USER"),
        "round": turn(state),
    }
    return state


def plan_schema(body):
    for key in ("acceptance", "tests"):
        require(text_map(body.get(key)), f"{key} 需要非空的编号 → 条件/命令对象")


def findings_schema(body):
    findings = body.get("findings")
    require(isinstance(findings, list), "findings 必须是数组，可为空")
    ids = set()
    for item in findings:
        require(isinstance(item, dict), "发现必须是对象")
        key = item.get("id", "")
        require(isinstance(key, str) and FINDING_ID.fullmatch(key), "发现编号必须为 F-xx")
        require(key not in ids, f"{key} 重复")
        ids.add(key)
        require(item.get("severity") in ("blocking", "major", "minor"), f"{key} 严重度无效")
        require(item.get("status") in ("open", "closed", "wontfix"), f"{key} 状态无效")
        for field in ("claim", "location"):
            require(has_text(item.get(field)), f"{key} 缺少 {field}")
        require(text_content(item.get("evidence")), f"{key} 缺少 evidence")


def evidence_map(body, name, keys, *, all_pass=False):
    results = body.get(name)
    require(isinstance(results, dict) and results.keys() == keys, f"{name} 需要与签批方案编号完全对应")
    allowed = ("pass",) if all_pass else ("pass", "fail", "not_run")
    for key, result in results.items():
        require(
            isinstance(result, dict) and result.get("status") in allowed
            and text_content(result.get("evidence")),
            f"{name}.{key} 缺少证据或状态未达要求",
        )


def verdict_schema(state, phase, body):
    action = body["next_action"]
    decision = {"implement": "approved", "accept": "approved", "continue": "approved",
                "fix": "changes_requested", "revise": "changes_requested",
                "ask_human": "escalated"}
    require(body.get("verdict") == decision[action], "verdict 与 next_action 不相容")
    require(text_content(body.get("evidence")), "裁决缺可复核证据")
    blocking = body.get("blocking")
    require(isinstance(blocking, list) and all(
        isinstance(key, str) and FINDING_ID.fullmatch(key) for key in blocking
    ), "blocking 需要 F-xx 数组")
    require(len(set(blocking)) == len(blocking), "blocking 包含重复编号")
    if body["verdict"] == "approved":
        require(not blocking, "签批时 blocking 必须为空")
    if body["verdict"] == "changes_requested":
        require(blocking, "打回需要明确阻塞项")
    if body.get("major") and body["verdict"] == "approved":
        require(has_text(body.get("residual_risk")), "带 major 签批需记录残余风险及关闭条件")
    if phase == "gate_plan" and action == "implement":
        review = state["records"]["plan_review"]["body"]
        _check_disagreements(body, review, blocking)
    if phase == "gate_result":
        audit = state["records"]["audit"]["body"]
        if action in ("accept", "fix"):
            _check_disagreements(body, audit, blocking)
        if action == "revise":
            impl = state["records"]["implement"]["body"]
            require(all(test["status"] != "fail" for records in (audit, impl)
                        for test in records["tests"].values()),
                    "必跑测试已失败，只能打回修复或升级")
        if action == "fix":
            required = body.get("required")
            require(text_map(required) and all(re.fullmatch(r"R-\d{2,}", key) for key in required),
                    "修复需提供 R-xx 必修清单")
            require(set(blocking) <= set(FINDING_ID.findall(" ".join(required.values()))),
                    "必修清单必须覆盖每条 blocking")
            observed = {item["id"] for item in audit["findings"]}
            additions = body.get("new_findings", {})
            for key in set(blocking).difference(observed):
                require(isinstance(additions, dict) and has_text(additions.get(key)),
                        f"{key} 是闸门新增必修项，需逐项附证据")
        if action == "accept":
            plan = state["records"]["plan_draft"]["body"]
            impl = state["records"]["implement"]["body"]
            for name, plan_keys in (("acceptance", plan["acceptance"]), ("tests", plan["tests"])):
                evidence_map(audit, name, plan_keys.keys(), all_pass=True)
                evidence_map(body, name, plan_keys.keys(), all_pass=True)
            evidence_map(impl, "tests", plan["tests"].keys(), all_pass=True)
            closed = {item["id"] for item in audit["findings"] if item["status"] == "closed"}
            require(set(state.get("pending_fixes", [])) <= closed, "历史必修项尚未被独立复验关闭")


def _check_disagreements(body, report, blocking):
    open_blocking = {item["id"] for item in report["findings"]
                     if item["severity"] == "blocking" and item["status"] != "closed"}
    disagreements = body.get("disagreements", {})
    for key in open_blocking.difference(blocking):
        require(isinstance(disagreements, dict) and has_text(disagreements.get(key)),
                f"{key} 与指猴的分歧缺证据及双方理由")


def envelope(content):
    lines = content.strip().splitlines()
    fences = re.findall(r"(?ms)^\x60\x60\x60json\s*\n(.*?)^\x60\x60\x60[ \t]*$", "\n".join(lines[1:]))
    require(len(fences) == 1, "回报需要且只能有一个 JSON 信封")
    body = json.loads(fences[0])
    require(isinstance(body, dict), "信封必须是对象")
    return body


def digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def comment_body(issue, comment_id):
    cli = os.environ["MULTICA_CLI_PATH"]
    args = [cli, "issue", "comment", "list", issue, "--thread", comment_id,
            "--tail", "30", "--compact", "--output", "json"]
    cursor = []
    while True:
        result = subprocess.run(args + cursor, capture_output=True, text=True, check=True)
        for comment in json.loads(result.stdout):
            if comment["id"] == comment_id:
                require(not comment.get("deleted_at"), f"证据评论已删除：{comment_id}")
                return envelope(comment["content"])
        match = re.search(r"Next reply cursor: (--before \S+ --before-id \S+)", result.stderr)
        next_cursor = match[1].split() if match else []
        require(next_cursor and next_cursor != cursor, f"证据评论不可读取：{comment_id}")
        cursor = next_cursor


def hydrate(state, issue):
    if not state or not issue:
        return
    phase = state["phase"]
    dependencies = {
        "gate_plan": ["plan_review"],
        "implement": ["plan_draft"],
        "audit": ["plan_draft"],
        "gate_result": ["plan_draft", "implement", "audit"],
        "verdict_check": ["gate_result"],
    }
    records = [state["records"][name] for name in dependencies.get(phase, [])]
    fix_records = state.get("fix_records", []) if phase == "gate_result" else []
    for record in records + fix_records:
        if "body" not in record:
            body = comment_body(issue, record["id"])
            require(record.get("digest") == digest(body), f"已接受的证据发生变更：{record['ref']}")
            record["body"] = body
    if fix_records:
        state["pending_fixes"] = sorted({item for record in fix_records for item in record["body"]["blocking"]})


def version_number(ref):
    prefix, revision = ref.rsplit("-v", 1)
    return prefix, int(revision)


def migrate_versions(state):
    maxima = state.setdefault("version_max", {})
    for ref in state.pop("versions", {}):
        prefix, revision = version_number(ref)
        maxima[prefix] = max(revision, maxima.get(prefix, 0))


def compact_state(state):
    fix_records = state.get("fix_records", [])
    for record in list(state["records"].values()) + fix_records:
        if "body" in record:
            record["digest"] = digest(record.pop("body"))
    if fix_records:
        state.pop("pending_fixes", None)
    if not isinstance(state["reason"], str):
        state["reason"] = json.dumps(state["reason"], ensure_ascii=False)
    state["reason"] = state["reason"][:240]
    state["goal"] = state["goal"][:240]
    return state


def read_report(state, event):
    phase = state["phase"]
    require(event.get("parent") == state.get("dispatch") and state.get("dispatch"),
            "过期或乱序回报：需直接回复当前派工评论")
    require(event.get("author") == state["roster"][ROLES[phase]], "回报者与当前节点角色不符")
    lines = event.get("content", "").strip().splitlines()
    header = HEADER.fullmatch(lines[0]) if lines else None
    require(header, "第一行需为合法 [GL] 回报头")
    require((header[1], header[2], f"{header[3]}/{header[4]}") ==
            (phase, ROLES[phase], turn(state)), "回报阶段、角色或轮次不匹配")
    body = envelope(event["content"])
    action = body.get("next_action")
    require(isinstance(action, str) and action in ROUTES["edges"][phase], "该阶段没有此 next_action")
    ref = header[5]
    prefix = ARTIFACTS.get(phase, "snap" if action == "audit" else "request")
    require(re.fullmatch(rf"{prefix}-v[1-9]\d*", ref), f"ref 必须是 {prefix}-vN")
    require(version_number(ref)[1] > state["version_max"].get(prefix, 0), "ref 必须大于已接受的历史版本")
    subject_phase = {
        "plan_review": "plan_draft", "gate_plan": "plan_draft", "audit": "implement",
        "gate_result": "implement", "verdict_check": "gate_result", "plan_change": "implement",
    }.get(phase)
    if subject_phase:
        require(body.get("subject") == state["records"][subject_phase]["ref"], "subject 与当前依据版本不符")
    if phase == "plan_draft":
        plan_schema(body)
    elif phase == "implement":
        if action == "audit":
            require(has_text(body.get("snapshot")), "需要可复取的 commit SHA、工单附件或基线+补丁")
            require(text_content(body.get("changes")), "需要逐项改动记录")
            evidence_map(body, "tests", state["records"]["plan_draft"]["body"]["tests"].keys())
        else:
            require(text_content(body.get("evidence")), "计划变更或阻塞需附证据")
    elif phase in ("plan_review", "audit"):
        if action == "blocked":
            require(text_content(body.get("evidence")), "阻塞需附证据")
        else:
            findings_schema(body)
            if phase == "audit":
                plan = state["records"]["plan_draft"]["body"]
                evidence_map(body, "acceptance", plan["acceptance"].keys())
                evidence_map(body, "tests", plan["tests"].keys())
            elif action == "revise":
                require(body["findings"], "修订需要具体发现")
    elif phase == "verdict_check":
        require(text_content(body.get("evidence")), "裁决核对需附证据")
        if action != "dispute":
            require(action == state["records"]["gate_result"]["body"]["next_action"], "核对不能改写裁决")
    else:
        verdict_schema(state, phase, body)
    return ref, body, action


def reduce(state, event):
    state = copy.deepcopy(state)
    kind = event["kind"]
    source = event.get("id")
    require(has_text(source), "需要真实评论、唤醒或工作项 ID")
    if not state:
        require(kind == "start" and has_text(event.get("goal")), "首个事件需要 start 与用户目标")
        roster = event["roster"]
        require(set(roster) == set("ABCD") and len(set(roster.values())) == 4, "缺少已核对的小队名册")
        state = {"goal": event["goal"], "roster": roster, "seq": 0, "records": {},
                 "version_max": {}, "goal_ref": source, "counts": dict.fromkeys(LIMITS, 0), "pending_fixes": [],
                 "retries": 0, "dispatch": None}
        return advance(state, "plan_draft", source, "开环")
    if kind == "sent":
        require(event.get("token") == (state.get("outbox") or {}).get("token"), "outbox 已变更")
        state["dispatch"] = source
        state["outbox"] = None
        return state
    if source == state["last_event"] or any(source == r["id"] for r in state["records"].values()):
        return state
    migrate_versions(state)
    require(not state.get("outbox"), "先恢复待投递 outbox")
    phase = state["phase"]
    if kind == "human":
        require(phase == "blocked", "需要先进入待用户裁决阶段")
        action = event.get("action")
        require(action in ("replan", "stop"), "用户可明确回复带新目标的 replan 或 stop")
        if action == "stop" or state["counts"]["verdict"] >= LIMITS["verdict"]:
            return advance(state, "stopped", source, "用户停止或裁决回环已达上限")
        require(has_text(event.get("goal")), "重新开环需用户明确新的目标、范围或验收条件")
        state["counts"] = dict.fromkeys(LIMITS, 0) | {"verdict": state["counts"]["verdict"] + 1}
        state.update(goal=event["goal"], goal_ref=source, records={}, pending_fixes=[], fix_records=[], retries=0)
        return advance(state, "plan_draft", source, "按用户裁决重新起草")
    require(phase in ROLES, "当前阶段不接收此事件")
    if kind in ("timeout", "retry", "hold"):
        require(event.get("dispatch") == state["dispatch"], "事件属于旧派工")
        reason = event.get("reason", "派工未取得有效回报")
        if kind == "hold" or state["retries"] >= 3:
            return advance(state, "blocked", source, reason)
        state["retries"] += 1
        return advance(state, phase, source, reason)
    require(kind == "report", "未知事件")
    ref, body, action = read_report(state, event)
    prefix, revision = version_number(ref)
    state["version_max"][prefix] = revision
    state["records"][phase] = {"id": source, "ref": ref, "body": body}
    if phase == "verdict_check" and action == "fix":
        verdict = state["records"]["gate_result"]
        state.setdefault("fix_records", []).append(copy.deepcopy(verdict))
        state["pending_fixes"] = sorted(
            set(state.get("pending_fixes", [])) | set(verdict["body"]["blocking"])
        )
    target, *cap = ROUTES["edges"][phase][action]
    if cap:
        counter, *fallback = cap
        if state["counts"][counter] >= LIMITS[counter]:
            target = fallback[0] if fallback else "blocked"
        else:
            state["counts"][counter] += 1
    state["retries"] = 0
    reason = body.get("evidence") if target == "blocked" else None
    return advance(state, target, source, reason or (f"{ref} · {action} → {target}"))


def main():
    try:
        payload = json.load(sys.stdin)
        state = payload.get("state")
        if isinstance(state, str):
            state = json.loads(state)
        event = payload["event"]
        if state and event["kind"] == "report" and event.get("parent") == state.get("dispatch"):
            hydrate(state, payload.get("issue"))
        updated = compact_state(reduce(state, event))
    except (KeyError, ValueError, TypeError, AttributeError, OSError) as error:
        print(f"GL 拒绝: {error}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        print(f"GL 无法读取证据评论: {error.stderr.strip()}", file=sys.stderr)
        return 2
    print(json.dumps(updated, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
