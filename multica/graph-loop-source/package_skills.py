"""Build the five independent workspace skill archives."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent
WORKERS = {
    "gl-planner": ("新喀鸦", "A", "可验证方案与修订", """只接 plan_draft。读取用户目标及只读背景，按任务需要组织可执行的方案正文，自定章节数、标题和顺序。按需交代范围、实施步骤、风险与回滚等内容，可合并或展开。在 JSON 的 acceptance 和 tests 中为可验证验收条目及必跑测试提供稳定编号。初稿之后逐条回应 F-xx 或签批人提出的问题，采纳的写入修订稿，未采纳的以原始证据说明，轮尽保留双方理由交闸门。只有你提案，不动代码、不自行签批。把方案全文放当轮评论或附件，JSON 简洁。"""),
    "gl-auditor": ("指猴", "B", "独立只读复核与发现报告", """先独立核对原始材料和证据，再看作者观点。plan_review 核对方案是否符合任务目标、信息是否足以实施、验收与必测能否验证。尊重方案按任务组织的章节，发现指到具体位置或验收编号。audit 只审派工指定快照，逐 AC 核验，安全地独立复跑必测，发现须指文件与行号、命令或证据。历史必修项同一 F-xx，复验实际关闭才标 closed。verdict_check 对照同版发现、证据和裁决，确认引用充分且解释了分歧；证据冲突用 dispute。复核无审批权。代码、方案、交付物均只读，可在临时隔离目录跑测试；无法取回快照时据实报 blocked。"""),
    "gl-gatekeeper": ("鲸头鹳", "C", "方案及实现两道证据闸门", """你拥有唯一质量裁决权。先盲查原始材料并形成初步判断，再读方案作者自述与指猴的意见。gate_plan 根据确切方案版本判断是否符合用户目标、信息是否足以实施、验收能否验证、必测是否覆盖相关风险。方案章节由任务决定。gate_result 在指定快照上独立核验，按 AC/T 条目举证。证据需补齐才用 revise 退回指猴；必修项成立时用 fix 发 R-xx，新增阻塞或分歧列出双方理由与证据。必跑测试有失败、未执行或证据欠缺时禁止签批；修复余量内打回，轮次已尽则升级。签批要求历史必修项用原编号复验关闭。plan_change 负责裁定变更请求属于重新出计划还是按已签计划实施。发现同一阻塞两轮来回且没有新证据，或验收冲突，问用户，写明两个立场和受影响标准。只出裁决，不产方案或代码。"""),
    "gl-builder": ("园丁鸟", "D", "唯一实施与可复跑快照", """验证派工的方案版本与闸门①签批一致才开工。返工按 R-xx 逐项修复，发现范围外问题走 rule_plan_change 并附证据，不擅改方案。每轮提供团队后续 run 可复取的快照，代码任务使用可访问提交 SHA 或工单附档的基线+补丁，不依赖本地 worktree。与仓库远端交互只用已有授权，不自行合并或发布。测试记录完整，命令、输出和失败如实填入 JSON；未执行项标 not_run 和原因，每个必测编号都列出。规格或环境阻塞如实回报，不自行签批。实施练习若方案指定用工单附件作为产物，将该产物和摘要一起附在回报评论。"""),
}


def package(name, content, supporting=()):
    with ZipFile(ROOT / f"{name}.zip", "w", ZIP_DEFLATED) as archive:
        archive.writestr("SKILL.md", content)
        archive.write(ROOT / "protocol.md", "protocol.md")
        for path in supporting:
            archive.write(path, path.name)


controller = ROOT / "controller"
package("gl-controller", (controller / "SKILL.md").read_text(),
        [controller / "graph_loop.py", controller / "routes.json"])
for name, (agent, role, description, duties) in WORKERS.items():
    content = f"""---
name: {name}
description: {agent}的潮池 Graph Loop 协议卡，{description}
---

# {agent} · {role}

收到派工时先读本目录 `protocol.md`，以其中的 Multica 回报格式为准。验证派工身份、节点、轮次、依据版本和角色，完工后按协议写一条评论返给管水母。

{duties}
"""
    package(name, content)
