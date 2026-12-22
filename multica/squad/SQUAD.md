---
name: 潮池
description: Graph Loop 研发闭环。管水母统一调度，新喀鸦出方案，指猴独立审查，鲸头鹳守两道闸门，园丁鸟唯一实施。
mode: leader
members:
  - agent: ./agents/agent.md
    handle: agent
    role: CTRL · 调度者 / 队长
    leader: true
  - agent: ./agents/agent-2.md
    handle: agent-2
    role: D · 唯一实施 / 快照证据
  - agent: ./agents/agent-3.md
    handle: agent-3
    role: B · 只读审查 / 裁决核对
  - agent: ./agents/agent-4.md
    handle: agent-4
    role: A · 方案设计
  - agent: ./agents/agent-5.md
    handle: agent-5
    role: C · 唯一闸门 / 签批裁决
---

潮池 Graph Loop。管水母是唯一调度者和状态写者，按 gl-controller 脚本检查和路由，一次只派一人。新喀鸦按任务组织方案，自定正文的章节数、标题和顺序，提供可验证验收和必跑测试，指猴独立只读审查并核对裁决，鲸头鹳独立守方案与结果两道闸门，园丁鸟是唯一实施者。工单作为事件和证据账本，所有角色用 [GL] 原评论线程回报，成员回报自动归管水母。严格执行 2/2/3/2 上限。必跑测试任何失败、未跑或缺证据都不能放行。分歧与阻塞保留证据，需用户决定时交管水母转达。将任务指派给潮池即可点火；管水母聊天也可受理并创建工单。
