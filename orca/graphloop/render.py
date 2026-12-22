from __future__ import annotations

from . import engine


def _artifact_line(item: dict) -> str:
    mark = "ok" if item["exists"] else "missing"
    return f"  {item['key']:<16} {item['path']}  [{mark}]"


def status_text(view: dict, graph: dict, team: dict) -> str:
    phase = view["phase"]
    node = graph["states"][phase]
    lines = [
        f"Graph Loop · {graph.get('name', '潮池')}",
        f"目标: {view['goal']}",
        f"阶段: {node['label']} ({node.get('step')}/9)",
        f"进度: 方案 {view['progress']['plan']} | 修订 {view['progress']['review']} | 修复 {view['progress']['fix']} | 核对 {view['progress']['verdict']} | 你 {view['progress']['user']}",
        f"负责: {view['owner_name']}",
        f"状态: {view['user_text']}",
        f"下一步: {view['next_hint']}",
    ]
    if view.get("graph_changed"):
        lines.append("警告: graph.json 已变更，tick 会拒绝；先 ./gl doctor 查看差异")
    active = view.get("active") or {}
    if active.get("role") and active.get("status") == "dispatched":
        lines.append(f"在途: {engine.role_name(team, active['role'])} · {active.get('thread')} · 等回报")
    if view["needs_user"]:
        esc = view.get("escalation") or {}
        lines.append(f"需要你: {esc.get('question') or esc.get('reason') or '做一个决定'}")
        if view.get("options"):
            lines.append("可选动作:")
            for item in view["options"]:
                lines.append(f"  {item['command']}")
                if item["description"]:
                    lines.append(f"    {item['description']}")
    else:
        lines.append("需要你: 否")
    if view["artifacts"]:
        lines.append("产物:")
        lines.extend(_artifact_line(item) for item in view["artifacts"])
    if view["terminal"]:
        lines.append(f"结束: {view['phase_label']} · {view.get('completed_at') or ''}")
    if view.get("summary_path"):
        lines.append(f"总结: {view['summary_path']}")
    lines.append("命令: ./gl status | ./gl log | ./gl abort")
    return "\n".join(lines)


def graph_mermaid(graph: dict, current: str | None = None) -> str:
    lines = ["flowchart TD"]
    for key, node in graph["states"].items():
        label = node["label"]
        suffix = ":::current" if key == current else ""
        lines.append(f'  {key}["{label}"]{suffix}')
    for item in graph.get("transitions", []):
        lines.append(f"  {item['from']} -->|{item['on']}| {item['to']}")
    lines.append("  classDef current fill:#111827,color:#ffffff,stroke:#111827;")
    return "\n".join(lines)


def graph_text(graph: dict) -> str:
    lines = [f"{graph.get('name', 'Graph Loop')} v{graph.get('version', '')}", ""]
    lines.append("阶段:")
    for key, node in graph["states"].items():
        lines.append(f"  {node.get('step', '-'):>2}. {node['label']:<8} {key:<14} owner={node.get('owner') or '-'}")
    lines.append("")
    lines.append("迁移:")
    for item in graph.get("transitions", []):
        inc = f" inc={item['inc']}" if item.get("inc") else ""
        lines.append(f"  {item['from']:<14} --{item['on']:<12}--> {item['to']}{inc}")
    lines.append("")
    lines.append("上限:")
    lines.append("  " + " | ".join(f"{key}={value}" for key, value in graph.get("caps", {}).items()))
    return "\n".join(lines)


def status_markdown(view: dict, graph: dict, team: dict) -> str:
    phase = view["phase"]
    node = graph["states"][phase]
    lines = [
        f"# Graph Loop · {graph.get('name', '潮池')}",
        "",
        f"> {view['goal']}",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 阶段 | **{node['label']}** ({node.get('step')}/9) |",
        f"| 负责 | {view['owner_name']} |",
        f"| 状态 | {view['user_text']} |",
        f"| 下一步 | {view['next_hint']} |",
        f"| 需要你 | {'是' if view['needs_user'] else '否'} |",
        f"| Run | {view.get('run_id') or '-'} |",
        f"| 图一致 | {'否' if view.get('graph_changed') else '是'} |",
        f"| 开始 | {view.get('started_at') or '-'} |",
        "",
        "## 进度",
        "",
        "| 方案 | 修订 | 修复 | 核对 | 你 |",
        "|---|---|---|---|---|",
        f"| {view['progress']['plan']} | {view['progress']['review']} | {view['progress']['fix']} | {view['progress']['verdict']} | {view['progress']['user']} |",
        "",
    ]
    if view["needs_user"]:
        esc = view.get("escalation") or {}
        lines.extend(
            [
                "## 需要你裁决",
                "",
                f"{esc.get('question') or esc.get('reason') or ''}",
                "",
                "| 动作 | 说明 | 命令 |",
                "|---|---|---|",
            ]
        )
        for item in view.get("options", []):
            lines.append(f"| {item['label']} | {item['description']} | `{item['command']}` |")
        lines.append("")
    lines.extend(["## 阶段图", "", "```mermaid", graph_mermaid(graph, current=phase), "```", ""])
    if view.get("summary_path"):
        lines.extend(["## 完成摘要", "", f"[{view['summary_path']}]({view['summary_path']})", ""])
    if view["artifacts"]:
        lines.extend(["## 产物", "", "| 键 | 路径 | 状态 |", "|---|---|---|"])
        for item in view["artifacts"]:
            lines.append(f"| {item['key']} | `{item['path']}` | {'ok' if item['exists'] else 'missing'} |")
        lines.append("")
    lines.extend(
        [
            "## 操作",
            "",
            "```bash",
            "./gl status",
            "./gl log",
            "./gl decide --option approve --note \"...\"",
            "./gl abort",
            "```",
            "",
        ]
    )
    return "\n".join(lines)