/* Super_AstrBot 控制台前端（ES Module）
 *
 * 为什么必须是 module 且只走 bridge：
 * 1. AstrBot 把 bridge SDK 注入到 </body> 之前；classic 内联脚本会在注入前执行，
 *    此时 window.AstrBotPluginPage 为 null。module 脚本天然 defer，能保证顺序。
 * 2. 插件页运行在 sandbox iframe（无 allow-same-origin），origin 为 opaque，
 *    直接 fetch 会变成跨源请求且拿不到 Dashboard 的鉴权，浏览器抛 "Failed to fetch"。
 *    因此这里**完全不使用 fetch**，所有请求都通过 bridge 代理。
 */

const I18N_PREFIX = "pages.dashboard.";
const THEME_KEY = "super-astrbot-theme";

const LOCAL_I18N = {
  "zh-CN": {
    "shell.title": "Super_AstrBot 控制台",
    "shell.subtitle": "单人格 · 群聊拟人化",
    "nav.overview": "总览",
    "nav.features": "功能",
    "nav.memories": "记忆",
    "nav.recall": "检索",
    "nav.journals": "现实桥",
    "nav.weeklies": "每周总结",
    "nav.reviews": "待审",
    "nav.persona": "学习",
    "nav.graph": "图谱",
    "nav.monitor": "监控",
    "nav.models": "模型",
    "nav.prompts": "提示词",
    "nav.system": "系统",
    "nav.identity": "身份",
    "nav.groupPersona": "人格",
    "nav.groupMemory": "记忆",
    "nav.groupEmpathy": "共情与主动",
    "nav.groupRecord": "记录",
    "nav.groupSystem": "系统",
    "nav.personaForge": "人格内核",
    "nav.personaLegacy": "表达·黑话·好感度",
    "nav.personaEvolution": "演化轨迹",
    "nav.styleSamples": "风格样本",
    "nav.memoryBackend": "记忆后端",
    "nav.worldbook": "世界书",
    "nav.empathy": "共情管线",
    "nav.proactive": "主动关怀",
    "domain.members": "群友识别",
    "domain.forge": "三层人格",
    "domain.evolution": "人格演化",
    "domain.empathy": "共情管线",
    "domain.latrace": "时序图谱",
    "domain.tiers": "三级记忆",
    "domain.worldbook": "世界书",
    "domain.fusion": "融合与衰减",
    "domain.rivermemo": "RiverMemo 波浪检索",
    "domain.flow": "Flow 对话流",
    "domain.metis": "元思考巡检",
    "domain.splitter": "对话分段",
    "action.delete": "删除",
    "action.edit": "编辑",
    "action.cancel": "取消",
    "action.confirm": "确认",
    "overview.manageFeatures": "管理功能",
    "overview.pipeline": "群聊消息编排流水线",
    "overview.pipelineHint": "拟人化成败落在①身份识别 → ②作用域归属 → ⑤回复生成：识别不清=认错人，作用域错=记忆串台，无策略=对谁都一个调。",
    "overview.fusion": "融合模块健康",
    "features.groupContext": "群上下文与接管原则",
    "forge.title": "三层人格（PersonaForge · 单人格）",
    "forge.hint": "bot 只有一个稳定人格：注入与演化都作用在这一份画像上；群友差异由「群友策略」在表层微调。",
    "forge.reset": "重置为出厂",
    "forge.previewNow": "生成预览",
    "forge.layerCore": "① 核心特质（认知与特质）",
    "forge.layerStyle": "② 表层风格（语言与行为模式）",
    "forge.layerState": "③ 动态状态（心情 · 能量 · 关系）",
    "forge.mbti": "MBTI",
    "forge.mbtiCustom": "自定义 MBTI",
    "forge.mbtiHint": "选择 16 型会按四个维度预置下方大五人格滑块的基准值；再微调任意滑块即自动切换为「自定义」，不会被类型覆盖。",
    "forge.defense": "防御机制",
    "forge.values": "价值观（逗号分隔）",
    "forge.interests": "兴趣标签（逗号分隔）",
    "forge.sentence": "句长偏好",
    "forge.vocabulary": "词汇等级",
    "forge.punctuation": "标点习惯",
    "forge.emoji": "表情使用",
    "forge.catchphrases": "口头禅（逗号分隔）",
    "forge.toneMarkers": "语气词（逗号分隔）",
    "forge.mood": "当前心情",
    "forge.energy": "能量值（0-100）",
    "forge.text": "注入预览（人格摘要）",
    "forge.saved": "三层人格已保存",
    "forge.resetDone": "已重置为出厂人格",
    "evolution.title": "人格演化轨迹（character-sim）",
    "evolution.overview": "演化概览（character-sim）",
    "evolution.hint": "每轮互动按经验类型施加微量特质漂移（单轮上限 0.03），长期累积成人物弧光。",
    "evolution.resetEvents": "清空轨迹",
    "evolution.radar": "9 轴人格雷达",
    "evolution.radarHint": "5 个大五轴 + 3 个派生轴 + 兴趣广度；派生轴为线性折算，不额外引入自由度。",
    "evolution.drift": "漂移曲线（按日）",
    "evolution.trajectory": "人格演化轨迹",
    "evolution.trajectoryHint": "按时间倒序记录里程碑与事件；漂移量是这一轮互动对特质轴的累计影响。",
    "evolution.timeline": "里程碑与事件时间线",
    "styleSamples.tabSamples": "风格样本",
    "styleSamples.tabReview": "待审",
    "styleSamples.members": "群友风格档案（distilly 离线蒸馏 + 在线自写）",
    "styleSamples.membersHint": "有离线蒸馏产物时优先接入，否则用该群友的高权重记忆在线自写；档案只存表层策略。",
    "styleSamples.distill": "刷新档案",
    "styleSamples.strategy": "差异化对话策略",
    "styleSamples.member": "群友",
    "styleSamples.loadStrategy": "载入策略",
    "styleSamples.relation": "关系类型",
    "styleSamples.tone": "语气",
    "styleSamples.address": "称呼",
    "styleSamples.topics": "话题（逗号分隔）",
    "styleSamples.taboo": "禁忌（逗号分隔）",
    "styleSamples.patterns": "表达样本（persona · StyleService）",
    "styleSamples.strategySaved": "群友策略已保存",
    "styleSamples.strategyDeleted": "群友策略已删除",
    "styleSamples.noMember": "先在下方群友档案里选一位群友",
    "styleSamples.senderIdHint": "发送者标识：",
    "filter.tier": "层级（letta）",
    "filter.sender": "发送者",
    "filter.allSenders": "全部群友",
    "filter.pageOnlyHint": "发送者 / 层级过滤作用于当前拉取的整批结果（最多 100 条）。",
    "tier.core": "核心",
    "tier.recall": "召回",
    "tier.archive": "归档",
    "recall.sender": "发送者过滤",
    "recall.provenance": "证据链",
    "recall.expanded": "图扩展召回",
    "backend.title": "记忆后端状态（进程内）",
    "backend.hint": "全部后端都在插件进程内运行：SQLite + LATRACE 时序图谱 + letta 三级分级；不启动任何外部服务。",
    "backend.rebuild": "重建时序图谱",
    "backend.tiers": "三级记忆占比（核心 / 召回 / 归档）",
    "backend.decay": "艾宾浩斯衰减曲线（AMBRACE）",
    "backend.curveNatural": "自然遗忘",
    "backend.curveReviewed": "主动复习后",
    "backend.curveThreshold": "接近遗忘阈值",
    "worldbook.title": "世界书 / Lorebook（AMBRACE）",
    "worldbook.hint": "触发词在当前消息里出现时注入；触发词留空表示手动条目（只存档不注入）。",
    "worldbook.newEntry": "新条目",
    "worldbook.triggers": "触发词（逗号分隔）",
    "worldbook.priority": "优先级",
    "worldbook.scope": "作用域",
    "worldbook.scopeGlobal": "全局",
    "worldbook.scopeUser": "指定群友",
    "worldbook.scopeSession": "指定会话",
    "worldbook.scopeId": "作用域标识（群友 ID / UMO）",
    "worldbook.enabled": "启用",
    "worldbook.on": "启用",
    "worldbook.off": "停用",
    "worldbook.content": "注入内容",
    "worldbook.saved": "世界书条目已保存",
    "worldbook.deleted": "世界书条目已删除",
    "empathy.title": "三阶段共情（CogEmp）",
    "empathy.hint": "识别 → 理解 → 共情：只在识别到情绪信号时注入「怎么回」的语气指引，不代写回复，也不改变人格。",
    "empathy.stageIdentify": "① 情绪识别",
    "empathy.stageUnderstand": "② 原因理解",
    "empathy.stageEmpathize": "③ 认知共情润色",
    "empathy.temperature": "共情温度",
    "empathy.log": "最近共情事件",
    "empathy.logHint": "点任意一行打开侧滑详情",
    "empathy.editSettings": "侧滑编辑设置",
    "empathy.saved": "共情设置已保存",
    "proactive.title": "主动关怀（约定回访 + 前瞻）",
    "proactive.hint": "队列项到期后由调度器投递；发送失败自动重试，连续 3 次失败转为「已跳过」。",
    "proactive.newItem": "+ 登记回访",
    "proactive.pending": "待发",
    "proactive.sent": "已发送",
    "proactive.skipped": "已跳过",
    "proactive.canceled": "已取消",
    "proactive.kind": "类型",
    "proactive.kindCallback": "约定回访",
    "proactive.kindForecast": "前瞻关怀",
    "proactive.umo": "目标会话（UMO）",
    "proactive.dueIn": "延迟（小时）",
    "proactive.content": "内容",
    "proactive.schedule": "计划轨 / 空闲轨（原主动消息）",
    "proactive.saved": "回访已登记",
    "proactive.deleted": "队列项已删除",
    "proactive.needUmo": "请填写目标会话 UMO",
    "graph.layer": "图层",
    "graph.layerTkg": "时序图谱（TKG）",
    "graph.layerCooccur": "共现图谱",
    "graph.rebuild": "重建时序图谱",
    "graph.timeline": "关系时间线（证据链）",
    "graph.edgeRecent": "近 7 天",
    "graph.edgeNormal": "较早",
    "graph.edgeStale": "超过 30 天",
    "monitor.fusion": "融合服务健康",
    "features.title": "功能开关",
    "features.hint": "开关与「具体设置」都会立即写入插件配置并落盘，与插件配置页双向同步；标注「需重载」的项目将在重载插件后生效。",
    "features.empty": "没有可用的功能项。",
    "features.switchOn": "开",
    "features.switchOff": "关",
    "features.settings": "具体设置",
    "features.settingsOpen": "收起设置",
    "features.syncedAt": "与配置页双向同步 · %1",
    "features.syncNow": "立即同步",
    "features.syncFailed": "同步失败（插件可能在重载），保留当前显示",
    "features.externalSync": "已从插件配置页同步 %1 项改动",
    "features.listHint": "逗号分隔",
    "features.editHint": "失焦或回车后保存",
    "features.needsReload": "需重载",
    "features.runtimeUnsupported": "环境不支持",
    "features.blockedBy": "依赖未开启",
    "domain.basic": "基础",
    "domain.memory": "记忆",
    "domain.reflection": "自我学习",
    "domain.consolidation": "记忆整合",
    "domain.journal": "现实桥",
    "domain.agent": "Agent 工具",
    "domain.context": "上下文治理",
    "domain.group": "群聊语义",
    "domain.runtime": "运行时与性能",
    "domain.proactive": "主动交互",
    "domain.persona": "拟人化学习",
    "domain.graph": "记忆图谱",
    "domain.review": "自动审核",
    "domain.maibot": "MaiBot 增强",
    "action.refresh": "刷新",
    "action.theme": "主题",
    "action.nav": "导航",
    "badge.pending": "待审",
    "desc.overview": "一屏看清运行状态、能力开关与最近写入",
    "desc.features": "逐项开启 / 关闭能力，即改即生效",
    "desc.personaForge": "单人格的三层内核与双过程内省",
    "desc.personaLegacy": "表达样本、群内用语与好感度明细",
    "desc.personaEvolution": "人格漂移曲线、里程碑与失谐点",
    "desc.styleSamples": "群友风格档案、差异化策略与待审队列",
    "desc.memories": "浏览、筛选与检索长期记忆",
    "desc.recall": "输入一句话，看召回结果与打分明细",
    "desc.graph": "记忆知识图谱的实体与关系",
    "desc.memoryBackend": "三级记忆分层、时序图谱与艾宾浩斯衰减",
    "desc.worldbook": "触发词命中即注入的事实卡",
    "desc.empathy": "情绪识别 → 原因理解 → 语气指引",
    "desc.proactive": "约定回访与前瞻关怀的到期队列",
    "desc.journals": "周记 / 日记 / 随笔等现实记录",
    "desc.weeklies": "每周总结的浏览与导入导出",
    "desc.monitor": "运行指标、趋势图与自动审核状态",
    "desc.models": "三类模型的分工与当前提供商",
    "desc.prompts": "逐项覆盖各功能的系统提示词与模板",
    "desc.system": "框架诊断、后台任务与维护操作",
    "filter.origin": "来源",
    "filter.sort": "排序",
    "sort.createdDesc": "最新创建",
    "sort.createdAsc": "最早创建",
    "sort.importanceDesc": "重要度从高到低",
    "sort.accessDesc": "访问次数最多",
    "sort.lastAccessDesc": "最近访问",
    "sort.updatedDesc": "最近更新",
    "sort.eventDesc": "时间从新到旧",
    "sort.eventAsc": "时间从旧到新",
    "graph.canvas": "图谱可视化",
    "models.title": "模型与提供商",
    "models.hint": "三类模型分工不同：对话模型负责生成与推理，嵌入模型负责向量化检索，重排序模型负责精选 top-k。这里只做核对，具体选择在 AstrBot 插件配置页的对应分组。",
    "models.auxiliary": "辅助调用模型（对话模型）",
    "models.auxiliaryHint": "留空表示跟随会话默认模型。若填了嵌入 / 重排序提供商的 ID，调用前会被识别并回退到默认模型。",
    "models.providers": "可用提供商",
    "features.saved": "已保存",
    "status.ready": "就绪",
    "status.notReady": "未就绪",
    "status.running": "运行中",
    "status.noDegraded": "运行中 · 无降级",
    "status.degradedN": "降级 {n} 项",
    "action.query": "查询",
    "action.search": "检索",
    "action.prev": "上一页",
    "action.next": "下一页",
    "action.close": "关闭",
    "action.reindex": "重建检索索引",
    "action.approve": "批准",
    "action.reject": "驳回",
    "overview.capabilities": "能力状态",
    "overview.recent": "最近写入的记忆",
    "stat.active": "正式记忆",
    "stat.buffered": "对话缓冲",
    "stat.pending": "待审",
    "stat.archived": "归档",
    "stat.journals": "现实桥",
    "stat.tasks": "后台任务",
    "filter.status": "状态",
    "filter.kind": "类型",
    "filter.keyword": "关键词",
    "filter.all": "全部",
    "status.active": "正式",
    "status.buffered": "缓冲",
    "status.pending": "待审",
    "status.archived": "归档",
    "status.forgotten": "已遗忘",
    "recall.query": "检索词",
    "recall.umo": "会话 UMO（可选）",
    "recall.limit": "条数",
    "recall.hint": "不填 UMO 时按关键词跨作用域匹配；填写后走混合检索并展示打分构成。",
    "journals.title": "现实桥（周记 / 日记 / 随笔）",
    "journals.add": "+ 新增记录",
    "journals.edit": "编辑",
    "journals.delete": "删除",
    "journals.scope": "作用域",
    "journals.scopeHint": "global:* / user:123 / group:456",
    "table.actions": "操作",
    "journals.emotion": "情绪 (1-5)",
    "journals.emotionColumn": "情绪",
    "journals.tagsColumn": "标签",
    "journals.content": "内容",
    "journals.tags": "标签（逗号分隔）",
    "journals.exported": "已导出",
    "journals.imported": "导入完成：新增 %1，跳过 %2",
    "journals.type": "类型",
    "journals.titleField": "标题",
    "journals.record": "标题 / 内容",
    "journals.createdAt": "创建时间",
    "journals.titleHint": "留空自动使用当天日期时间（例 2015061517:00）",
    "journals.selectPage": "本页全选",
    "journals.selectFilter": "全选当前筛选（{count} 条）",
    "journals.selectNone": "清空选择",
    "journals.selectedCount": "已选 {count} 条",
    "journals.noneSelected": "尚未选择",
    "journals.exportSelected": "导出所选 JSON",
    "journals.exportSelectedDone": "已导出 {count} 条",
    "journals.empty": "还没有记录（可用 /sab 日记 内容 记录，或点「新增记录」）",
    "journals.newTitle": "+ 新增记录",
    "jtype.all": "全部",
    "jtype.weekly": "周记",
    "jtype.diary": "日记",
    "jtype.essay": "随笔",
    "weeklies.title": "每周总结",
    "weeklies.hint": "每周总结由「周度洞察」基于本周现实桥记录自动生成，独立于现实桥管理；可删除或导入导出。",
    "weeklies.empty": "还没有每周总结（开启周度洞察后自动生成，或导入历史 JSON）",
    "weeklies.imported": "导入完成：新增 %1，跳过 %2",
    "action.exportJournals": "导出全部 JSON",
    "action.importJournals": "导入 JSON",
    "action.exportWeeklies": "导出 JSON",
    "action.importWeeklies": "导入 JSON",
    "persona.title": "拟人化学习",
    "persona.hint": "风格样本、群内用语与好感度都在这里查看；未经批准的学习结果不会影响对话。",
    "persona.umo": "会话 UMO（可选）",
    "persona.styles": "表达样本",
    "persona.jargons": "群内用语",
    "persona.affinity": "好感度",
    "graph.title": "记忆图谱",
    "graph.hint": "实体与关系从长期记忆中抽取并按作用域隔离；填写 UMO 只查看对应会话的图谱。",
    "graph.umo": "会话 UMO（可选）",
    "graph.limit": "节点上限",
    "graph.query": "查询",
    "graph.layout": "散点关系图 · 滚轮缩放 · 拖拽平移",
    "graph.type.person": "人物",
    "graph.type.place": "地点",
    "graph.type.org": "组织",
    "graph.type.event": "事件",
    "graph.type.concept": "概念",
    "graph.type.thing": "事物",
    "graph.type.topic": "主题",
    "graph.type.summary": "总结",
    "graph.enabled": "开关",
    "graph.nodes": "节点",
    "graph.edges": "关系",
    "graph.empty": "暂无图谱数据",
    "graph.truncated": "数据已截断（可提高节点上限）",
    "monitor.title": "运行监控",
    "monitor.hint": "聚合最近的运行指标与自动审核情况，指标名形如 llm.calls、retrieval.calls。",
    "monitor.range": "时间范围",
    "monitor.bucket": "粒度",
    "monitor.metric": "指标",
    "monitor.trend": "趋势",
    "monitor.summary": "指标汇总",
    "monitor.review": "自动审核",
    "monitor.empty": "该区间暂无数据",
    "monitor.hour": "小时",
    "monitor.day": "天",
    "monitor.live": "实时指标",
    "monitor.pending": "待处理",
    "monitor.decidedAuto": "自动通过",
    "monitor.retention": "保留天数",
    "prompts.title": "提示词定制",
    "prompts.hint":
      "文本框已填好内置提示词，可直接修改；自定义模板必须保留标注的必填占位符，否则保存会被拒绝。「重置为默认」恢复内置内容。",
    "prompts.meta": "共 {total} 项，已自定义 {custom} 项；保存后立即生效。",
    "prompts.empty": "没有可定制的提示词。",
    "prompts.custom": "已自定义",
    "prompts.builtin": "内置默认",
    "prompts.required": "必填占位符",
    "action.save": "保存",
    "action.resetDefault": "重置为默认",
    "reviews.title": "待审记录",
    "reviews.disabled": "待审队列包含反思产出与拟人化学习结果，批准后才会生效。",
    "system.framework": "框架与环境",
    "system.jobs": "后台任务",
    "system.budget": "辅助调用预算",
    "system.maintenance": "维护",
    "system.configMaintenance": "配置维护",
    "system.configHint": "导出当前插件配置为 JSON 备份；导入会按配置 Schema 校验并合并，导入后自动热应用（能力开关与各模块配置即时生效，无需重载）。",
    "system.configImported": "配置已导入并热应用",
    "action.importConfig": "导入配置 JSON",
    "action.exportConfig": "导出配置 JSON",
    "action.exportMemories": "导出 JSON",
    "action.importMemories": "导入 JSON",
    "memories.imported": "导入完成：新增 %1，跳过 %2",
    "system.reindexHint": "根据当前配置重建关键词索引与向量索引，不会删除记忆。",
    "backup.title": "备份与导出",
    "backup.hint": "全局备份：把插件全部业务表（记忆 / 现实桥 / 图谱 / 拟人化学习 / 待审 / 身份观测等）、配置与数据库快照打包成一个 zip。包内 manifest.json 记录逐表行数、每个文件的大小与 sha256，并写明未包含的表及原因；服务器 backups/ 目录保留最近若干份。",
    "backup.notes": "备注（可选）",
    "backup.export": "导出备份 ZIP",
    "backup.import": "导入备份 ZIP",
    "backup.imported": "导入完成",
    "backup.mode": "导入模式",
    "backup.modeMerge": "合并导入（推荐，保留备份之后的新数据）",
    "backup.modeReplace": "完全覆盖（恢复到备份时刻）",
    "backup.modeMergeShort": "合并导入",
    "backup.modeReplaceShort": "完全覆盖",
    "backup.resultMode": "本次模式",
    "backup.replaceConfirmTitle": "完全覆盖确认",
    "backup.replaceConfirmBody": "将用备份内容覆盖业务表：备份里没有的行会被删除，且不可撤销（恢复前会自动留一份数据库快照）。",
    "backup.replaceConfirmPlan": "将写入 {1} 行；预计删除 ≥{2} 行（估计值：当前行数 − 备份行数，主键有差异时实际更多）。",
    "backup.replaceConfirmTail": "确认后立即执行。",
    "backup.dbRestore": "整库恢复",
    "backup.dbRestoreHint": "用包内数据库快照替换整个库：这是唯一能连未导出的表（风格 / 图谱 / 待审）与运行态一起还原的方式。",
    "backup.dbRestoreConfirm": "将断开数据库连接 → 把当前库另存为 pre-restore 备份 → 用快照覆盖 → 重新连接并跑迁移。任一步失败会自动回滚原库。",
    "backup.dbRestored": "整库恢复完成",
    "backup.dbRestoreBackup": "原库备份",
    "backup.importHint": "恢复为逐表合并（备份优先）：备份里有的行一定恢复，备份之后新产生的行不受影响；写库前自动留一份数据库快照。数据库文件另存到 backups/，整库恢复需停用插件后手动替换。",
    "backup.downloading": "正在打包，包体较大时请稍候…",
    "backup.done": "备份包已生成：{1}",
    "backup.savedAt": "服务器副本：{1}",
    "backup.empty": "还没有备份包（点「导出备份 ZIP」生成第一份）",
    "backup.colFile": "文件",
    "backup.colSize": "大小",
    "backup.colTime": "生成时间",
    "backup.colPath": "服务器路径",
    "identity.title": "身份诊断",
    "identity.hint": "记忆按「谁说的」归属，而部分平台的用户标识会随会话变化。这里观测每条会话上出现过的发送者标识：若同一昵称对应多个 ID，说明平台 ID 不稳定，应改用昵称策略，否则记忆仍会被会话切碎。",
    "identity.clear": "清空观测",
    "identity.cleared": "已清空 {1} 条身份观测",
    "identity.strategy": "身份策略",
    "identity.scopeType": "作用域类型",
    "identity.tracking": "观测开关",
    "identity.umoCount": "已观测会话",
    "identity.verdict": "结论",
    "identity.colUmo": "会话 UMO",
    "identity.colPlatform": "平台",
    "identity.colSenderId": "发送者 ID",
    "identity.colSenderName": "昵称",
    "identity.colScope": "作用域",
    "identity.colEvents": "次数",
    "identity.colLast": "最近",
    "identity.empty": "还没有身份观测数据（用户说一句话后即可看到）",
    "identity.scopeTitle": "作用域分布与迁移",
    "identity.scopeHint": "只有带发送者标识的记忆才能按用户归属；迁移前请先预览，落库前插件会自动备份数据库。",
    "identity.fromScope": "来源作用域",
    "identity.toScope": "迁移目标",
    "identity.toUser": "按发送者归属到用户",
    "identity.toGlobal": "整体提升为全局",
    "identity.toArchive": "仅归档",
    "identity.toUserElseArchive": "能归属的归用户，其余归档",
    "identity.preview": "预览",
    "identity.apply": "执行迁移",
    "identity.applyConfirm": "即将写入数据库（会先自动备份）：",
    "identity.colTotal": "总数",
    "identity.colActive": "可召回",
    "identity.colAttributed": "带身份",
    "identity.distEmpty": "还没有记忆数据",
    "identity.on": "开启",
    "identity.off": "关闭",
    "verdict.empty": "无样本",
    "verdict.unstable_id": "ID 不稳定",
    "verdict.stable_id": "ID 稳定",
    "verdict.single": "样本不足",
    "reviews.approveAll": "批准当前筛选全部",
    "reviews.rejectAll": "驳回当前筛选全部",
    "reviews.batchConfirm": "将对当前筛选下的全部待审记录执行：",
    "reviews.batchDone": "已处理 {1} 条",
    "modal.detail": "详情",
    "peek.memoryTitle": "记忆 #{id}",
    "peek.evolutionTitle": "演化事件 #{id}",
    "peek.evolution.experience": "经验类型",
    "peek.evolution.deltas": "特质轴漂移",
    "peek.evolution.noDeltas": "本轮无特质漂移（如内省/情绪类事件）",
    "peek.evolution.confidence": "置信 {value}",
    "peek.journalTitle": "现实记录 #{id}",
    "peek.weeklyTitle": "每周总结 #{id}",
    "peek.edit": "编辑",
    "peek.delete": "删除",
    "peek.save": "保存",
    "peek.cancel": "取消",
    "peek.content": "内容",
    "peek.metadata": "元数据",
    "peek.editContent": "编辑内容",
    "peek.needContent": "内容不能为空",
    "peek.saved": "已保存",
    "peek.deleted": "已删除",
    "peek.gone": "条目不存在（可能已被删除，或不在当前页）",
    "peek.untitled": "（无标题）",
    "peek.empty": "（空内容）",
    "peek.importance": "重要度 {value}",
    "peek.emotion": "情绪 {value}",
    "peek.close": "关闭详情面板",
    "peek.field.status": "状态",
    "peek.field.kind": "类型",
    "peek.field.source": "来源",
    "peek.field.scope": "作用域",
    "peek.field.importance": "重要度",
    "peek.field.confidence": "置信度",
    "peek.field.accessCount": "访问次数",
    "peek.field.createdAt": "创建时间",
    "peek.field.updatedAt": "更新时间",
    "peek.field.lastAccessAt": "最近访问",
    "peek.field.tags": "标签",
    "peek.field.senderId": "发送者 ID",
    "peek.field.senderName": "发送者昵称",
    "peek.field.originUmo": "来源会话",
    "peek.field.title": "标题",
    "peek.field.emotion": "情绪",
    "peek.editMode": "编辑模式",
    "peek.editMemoryHint": "保存时会重建该条记忆的关键词 / 向量索引；标签用逗号分隔。",
    "peek.editJournalHint": "修改类型、标题、标签与情绪后即时落库。",
    "peek.tagsHint": "逗号分隔",
    "peek.emotionHint": "1-5，可留空",
    "peek.scopeLocked": "作用域创建后不可在此修改",
    "peek.noChanges": "没有改动",
    "peek.changedItems": "已保存 {count} 项",
    "peek.empathyTitle": "共情事件 #{id}",
    "peek.empathySettings": "共情管线设置",
    "peek.empathySettingsHint": "这里修改的参数与功能页开关双向同步，保存后立即热应用。",
    "peek.stages": "三阶段开关",
    "peek.attributes": "属性",
    "peek.basics": "基础",
    "peek.neighbors": "一跳邻居",
    "peek.causes": "原因线索",
    "peek.guidance": "语气指引",
    "peek.umo": "会话 UMO",
    "peek.intensity": "情绪强度",
    "peek.temperature": "共情温度",
    "peek.minIntensity": "强度门槛",
    "peek.maxChars": "注入字符上限",
    "peek.enabled": "管线开关",
    "peek.stageIdentify": "① 情绪识别",
    "peek.stageUnderstand": "② 原因理解",
    "peek.stageEmpathize": "③ 认知共情润色",
    "kind.fact": "事实",
    "kind.insight": "洞察",
    "kind.preference": "偏好",
    "kind.journal": "周记",
    "kind.episode": "片段",
    "errors.bridgeMissing": "插件页桥接 SDK 未加载：请重载插件或刷新页面",
    "errors.requestFailed": "请求失败",
    "empty.none": "暂无数据",
  },
  "en-US": {
    "shell.title": "Super_AstrBot Console",
    "shell.subtitle": "Single persona · Group chat anthropomorphic",
    "nav.overview": "Overview",
    "nav.features": "Features",
    "nav.memories": "Memories",
    "nav.recall": "Recall",
    "nav.journals": "Reality Bridge",
    "nav.weeklies": "Weekly digest",
    "nav.reviews": "Reviews",
    "nav.persona": "Learning",
    "nav.identity": "Identity",
    "nav.groupPersona": "Persona",
    "nav.groupMemory": "Memory",
    "nav.groupEmpathy": "Empathy & proactive",
    "nav.groupRecord": "Records",
    "nav.groupSystem": "System",
    "nav.personaForge": "Persona core",
    "nav.personaLegacy": "Style · jargon · affinity",
    "nav.personaEvolution": "Evolution",
    "nav.styleSamples": "Style samples",
    "nav.memoryBackend": "Memory backends",
    "nav.worldbook": "Worldbook",
    "nav.empathy": "Empathy pipeline",
    "nav.proactive": "Proactive care",
    "domain.members": "Member recognition",
    "domain.forge": "PersonaForge",
    "domain.evolution": "Persona evolution",
    "domain.empathy": "Empathy pipeline",
    "domain.latrace": "Temporal graph",
    "domain.tiers": "Three-tier memory",
    "domain.worldbook": "Worldbook",
    "domain.fusion": "Fusion & decay",
    "domain.rivermemo": "RiverMemo retrieval",
    "domain.flow": "Flow continuity",
    "domain.metis": "Meta inspection",
    "domain.splitter": "Reply splitter",
    "action.delete": "Delete",
    "action.edit": "Edit",
    "action.cancel": "Cancel",
    "action.confirm": "Confirm",
    "overview.manageFeatures": "Manage features",
    "overview.pipeline": "Group chat orchestration pipeline",
    "overview.pipelineHint": "Anthropomorphic quality hinges on ① identity → ② scope → ⑤ reply: mis-identification, cross-talk and one-size-fits-all tone are the failure modes.",
    "overview.fusion": "Fusion module health",
    "features.groupContext": "Group context & takeover rules",
    "forge.title": "Three-layer persona (PersonaForge)",
    "forge.hint": "One stable persona: injection and evolution both target this single profile; member-level differences are surface tweaks.",
    "forge.reset": "Reset to default",
    "forge.previewNow": "Preview",
    "forge.layerCore": "① Core traits",
    "forge.layerStyle": "② Speaking style",
    "forge.layerState": "③ Dynamic state",
    "forge.mbti": "MBTI",
    "forge.mbtiCustom": "Custom MBTI",
    "forge.mbtiHint": "Picking one of the 16 types seeds the Big Five sliders; moving any slider afterwards switches the selector to Custom.",
    "forge.defense": "Defense mechanism",
    "forge.values": "Values (comma separated)",
    "forge.interests": "Interests (comma separated)",
    "forge.sentence": "Sentence length",
    "forge.vocabulary": "Vocabulary level",
    "forge.punctuation": "Punctuation habit",
    "forge.emoji": "Emoji usage",
    "forge.catchphrases": "Catchphrases (comma separated)",
    "forge.toneMarkers": "Tone markers (comma separated)",
    "forge.mood": "Current mood",
    "forge.energy": "Energy (0-100)",
    "forge.text": "Injection preview",
    "forge.saved": "Persona saved",
    "forge.resetDone": "Reset to default persona",
    "evolution.title": "Persona evolution (character-sim)",
    "evolution.overview": "Evolution overview (character-sim)",
    "evolution.hint": "Each exchange applies a micro trait shift (capped at 0.03 per turn), accumulating into a character arc.",
    "evolution.resetEvents": "Clear events",
    "evolution.radar": "9-axis persona radar",
    "evolution.radarHint": "Five Big Five axes plus three derived axes and interest breadth; derived axes are linear projections.",
    "evolution.drift": "Daily drift",
    "evolution.trajectory": "Persona evolution trail",
    "evolution.trajectoryHint": "Milestones and events in reverse chronological order; drift is the cumulative trait shift from that exchange.",
    "evolution.timeline": "Milestones & events",
    "styleSamples.tabSamples": "Style samples",
    "styleSamples.tabReview": "Pending review",
    "styleSamples.members": "Member style profiles",
    "styleSamples.membersHint": "Prefers offline distilly artifacts, otherwise builds from top-weight memories; profiles store surface strategy only.",
    "styleSamples.distill": "Refresh profiles",
    "styleSamples.strategy": "Differentiated dialogue strategy",
    "styleSamples.member": "Member",
    "styleSamples.loadStrategy": "Load strategy",
    "styleSamples.relation": "Relationship",
    "styleSamples.tone": "Tone",
    "styleSamples.address": "Address as",
    "styleSamples.topics": "Topics (comma separated)",
    "styleSamples.taboo": "Taboos (comma separated)",
    "styleSamples.patterns": "Style samples",
    "styleSamples.strategySaved": "Strategy saved",
    "styleSamples.strategyDeleted": "Strategy deleted",
    "styleSamples.noMember": "Pick a member from the roster first",
    "styleSamples.senderIdHint": "Sender ID: ",
    "filter.tier": "Tier (letta)",
    "filter.sender": "Sender",
    "filter.allSenders": "All members",
    "filter.pageOnlyHint": "Sender / tier filters apply to the fetched batch (up to 100 rows).",
    "tier.core": "Core",
    "tier.recall": "Recall",
    "tier.archive": "Archive",
    "recall.sender": "Sender filter",
    "recall.provenance": "Evidence chain",
    "recall.expanded": "Graph-expanded",
    "backend.title": "Memory backend status (in-process)",
    "backend.hint": "All backends run inside the plugin process: SQLite, LATRACE temporal graph, letta tiering. No external services.",
    "backend.rebuild": "Rebuild temporal graph",
    "backend.tiers": "Three-tier distribution",
    "backend.decay": "Ebbinghaus forgetting curve",
    "backend.curveNatural": "Natural forgetting",
    "backend.curveReviewed": "After active review",
    "backend.curveThreshold": "Recall threshold",
    "worldbook.title": "Worldbook / Lorebook",
    "worldbook.hint": "Entries inject when a trigger appears in the current message; empty triggers mean manual-only.",
    "worldbook.newEntry": "New entry",
    "worldbook.triggers": "Triggers (comma separated)",
    "worldbook.priority": "Priority",
    "worldbook.scope": "Scope",
    "worldbook.scopeGlobal": "Global",
    "worldbook.scopeUser": "Specific member",
    "worldbook.scopeSession": "Specific session",
    "worldbook.scopeId": "Scope id (member id / UMO)",
    "worldbook.enabled": "Enabled",
    "worldbook.on": "On",
    "worldbook.off": "Off",
    "worldbook.content": "Injected content",
    "worldbook.saved": "Entry saved",
    "worldbook.deleted": "Entry deleted",
    "empathy.title": "Three-stage empathy (CogEmp)",
    "empathy.hint": "Identify → understand → empathize: injects tone guidance only when emotion is detected; never rewrites the reply or the persona.",
    "empathy.stageIdentify": "① Emotion identification",
    "empathy.stageUnderstand": "② Cause understanding",
    "empathy.stageEmpathize": "③ Cognitive empathy",
    "empathy.temperature": "Empathy temperature",
    "empathy.log": "Recent empathy events",
    "empathy.logHint": "Click a row to open the side panel",
    "empathy.editSettings": "Edit in side panel",
    "empathy.saved": "Empathy settings saved",
    "proactive.title": "Proactive care (callbacks & forecast)",
    "proactive.hint": "Due items are delivered by the scheduler; failures retry and then fall back to skipped.",
    "proactive.newItem": "+ New callback",
    "proactive.pending": "Pending",
    "proactive.sent": "Sent",
    "proactive.skipped": "Skipped",
    "proactive.canceled": "Canceled",
    "proactive.kind": "Kind",
    "proactive.kindCallback": "Callback",
    "proactive.kindForecast": "Forecast",
    "proactive.umo": "Target session (UMO)",
    "proactive.dueIn": "Delay (hours)",
    "proactive.content": "Content",
    "proactive.schedule": "Scheduled / idle tracks",
    "proactive.saved": "Callback queued",
    "proactive.deleted": "Queue item deleted",
    "proactive.needUmo": "Please fill in the target session UMO",
    "graph.layer": "Layer",
    "graph.layerTkg": "Temporal graph (TKG)",
    "graph.layerCooccur": "Co-occurrence graph",
    "graph.rebuild": "Rebuild temporal graph",
    "graph.timeline": "Relation timeline (evidence)",
    "graph.edgeRecent": "Last 7 days",
    "graph.edgeNormal": "Older",
    "graph.edgeStale": "Older than 30 days",
    "monitor.fusion": "Fusion service health",
    "nav.graph": "Graph",
    "nav.monitor": "Monitor",
    "nav.models": "Models",
    "nav.prompts": "Prompts",
    "nav.system": "System",
    "features.title": "Feature toggles",
    "features.hint": "Toggles and per-feature settings are written to the plugin config immediately and stay two-way in sync with the config page; items marked \"reload\" take effect after reloading the plugin.",
    "features.empty": "No features available.",
    "features.switchOn": "On",
    "features.switchOff": "Off",
    "features.settings": "Settings",
    "features.settingsOpen": "Hide settings",
    "features.syncedAt": "Two-way synced with config page · %1",
    "features.syncNow": "Sync now",
    "features.syncFailed": "Sync failed (plugin may be reloading), keeping current view",
    "features.externalSync": "Synced %1 change(s) from the plugin config page",
    "features.listHint": "Comma separated",
    "features.editHint": "Saves on blur or Enter",
    "features.needsReload": "Reload",
    "features.runtimeUnsupported": "Unsupported",
    "features.blockedBy": "Dependencies off",
    "domain.basic": "Basics",
    "domain.memory": "Memory",
    "domain.reflection": "Self-learning",
    "domain.consolidation": "Consolidation",
    "domain.journal": "Reality Bridge",
    "domain.agent": "Agent tools",
    "domain.context": "Context control",
    "domain.group": "Group semantics",
    "domain.runtime": "Runtime & performance",
    "domain.proactive": "Proactive chat",
    "domain.persona": "Persona learning",
    "domain.graph": "Knowledge graph",
    "domain.review": "Auto review",
    "domain.maibot": "MaiBot boost",
    "action.refresh": "Refresh",
    "action.theme": "Theme",
    "action.nav": "Navigation",
    "badge.pending": "Pending",
    "desc.overview": "Runtime status, capability toggles and recent writes at a glance",
    "desc.features": "Toggle capabilities item by item; applies immediately",
    "desc.personaForge": "The single persona's three-layer core and dual-process introspection",
    "desc.personaLegacy": "Style samples, group jargon and affinity details",
    "desc.personaEvolution": "Persona drift curve, milestones and dissonance points",
    "desc.styleSamples": "Member style profiles, per-member strategy and the review queue",
    "desc.memories": "Browse, filter and search long-term memories",
    "desc.recall": "Try a query and inspect recall results plus score breakdown",
    "desc.graph": "Entities and relations of the memory knowledge graph",
    "desc.memoryBackend": "Three memory tiers, temporal graph and Ebbinghaus decay",
    "desc.worldbook": "Fact cards injected when a trigger word matches",
    "desc.empathy": "Emotion detection -> cause understanding -> tone guidance",
    "desc.proactive": "Due queue of scheduled callbacks and forecasts",
    "desc.journals": "Journal / diary / notes stored as real-life records",
    "desc.weeklies": "Browse and import / export weekly summaries",
    "desc.monitor": "Runtime metrics, trend chart and auto-review status",
    "desc.models": "The three model roles and the active providers",
    "desc.prompts": "Override each feature's system prompts and templates",
    "desc.system": "Framework diagnostics, scheduled jobs and maintenance",
    "filter.origin": "Origin",
    "filter.sort": "Sort",
    "sort.createdDesc": "Newest created",
    "sort.createdAsc": "Oldest created",
    "sort.importanceDesc": "Importance: high to low",
    "sort.accessDesc": "Most accessed",
    "sort.lastAccessDesc": "Recently accessed",
    "sort.updatedDesc": "Recently updated",
    "sort.eventDesc": "Newest first",
    "sort.eventAsc": "Oldest first",
    "graph.canvas": "Graph visualization",
    "models.title": "Models and providers",
    "models.hint": "The three model roles differ: the chat model generates and reasons, the embedding model vectorizes for retrieval, and the rerank model picks the top-k. This page is for verification only; configure them in the matching groups of the AstrBot plugin config page.",
    "models.auxiliary": "Auxiliary model (chat model)",
    "models.auxiliaryHint": "Leave blank to follow the session's default model. If an embedding / rerank provider ID is set here, it is detected before the call and falls back to the default model.",
    "models.providers": "Available providers",
    "features.saved": "Saved",
    "status.ready": "Ready",
    "status.notReady": "Not ready",
    "status.running": "Running",
    "status.noDegraded": "Running · no degradation",
    "status.degradedN": "{n} degraded",
    "action.query": "Query",
    "action.search": "Search",
    "action.prev": "Prev",
    "action.next": "Next",
    "action.close": "Close",
    "action.reindex": "Rebuild index",
    "action.approve": "Approve",
    "action.reject": "Reject",
    "overview.capabilities": "Capabilities",
    "overview.recent": "Recently written memories",
    "stat.active": "Active",
    "stat.buffered": "Buffered",
    "stat.pending": "Pending",
    "stat.archived": "Archived",
    "stat.journals": "Bridge",
    "stat.tasks": "Tasks",
    "filter.status": "Status",
    "filter.kind": "Kind",
    "filter.keyword": "Keyword",
    "filter.all": "All",
    "status.active": "Active",
    "status.buffered": "Buffered",
    "status.pending": "Pending",
    "status.archived": "Archived",
    "status.forgotten": "Forgotten",
    "recall.query": "Query",
    "recall.umo": "Session UMO (optional)",
    "recall.limit": "Limit",
    "recall.hint": "Without UMO it matches keywords across all scopes; with UMO it runs hybrid retrieval with score breakdown.",
    "journals.title": "Reality Bridge (weekly / diary / essay)",
    "journals.add": "+ Add entry",
    "journals.edit": "Edit",
    "journals.delete": "Delete",
    "journals.scope": "Scope",
    "journals.scopeHint": "global:* / user:123 / group:456",
    "table.actions": "Actions",
    "journals.emotion": "Emotion (1-5)",
    "journals.emotionColumn": "Mood",
    "journals.tagsColumn": "Tags",
    "journals.content": "Content",
    "journals.tags": "Tags (comma separated)",
    "journals.exported": "Exported",
    "journals.imported": "Imported: %1 added, %2 skipped",
    "journals.type": "Type",
    "journals.titleField": "Title",
    "journals.record": "Title / content",
    "journals.createdAt": "Created",
    "journals.titleHint": "Leave empty to use today's date-time (e.g. 2015061517:00)",
    "journals.selectPage": "Select page",
    "journals.selectFilter": "Select all filtered ({count})",
    "journals.selectNone": "Clear selection",
    "journals.selectedCount": "{count} selected",
    "journals.noneSelected": "Nothing selected",
    "journals.exportSelected": "Export selected JSON",
    "journals.exportSelectedDone": "Exported {count} entries",
    "journals.empty": "No entries yet (use /sab diary <text>, or click \"Add entry\")",
    "journals.newTitle": "+ Add entry",
    "jtype.all": "All",
    "jtype.weekly": "Weekly",
    "jtype.diary": "Diary",
    "jtype.essay": "Essay",
    "weeklies.title": "Weekly digest",
    "weeklies.hint": "Weekly digests are generated by the weekly insight from this week's reality-bridge entries; manage, export or import them here.",
    "weeklies.empty": "No weekly digests yet (enable weekly insight, or import a JSON backup)",
    "weeklies.imported": "Imported: %1 added, %2 skipped",
    "action.exportJournals": "Export all JSON",
    "action.importJournals": "Import JSON",
    "action.exportWeeklies": "Export JSON",
    "action.importWeeklies": "Import JSON",
    "persona.title": "Persona learning",
    "persona.hint": "Style samples, group jargon and affinity are listed here; unapproved learnings never affect replies.",
    "persona.umo": "Session UMO (optional)",
    "persona.styles": "Style samples",
    "persona.jargons": "Group jargon",
    "persona.affinity": "Affinity",
    "graph.title": "Knowledge graph",
    "graph.hint": "Entities and relations are extracted from long-term memory and isolated by scope; set an UMO to view one session only.",
    "graph.umo": "Session UMO (optional)",
    "graph.limit": "Node limit",
    "graph.query": "Query",
    "graph.layout": "Scatter graph · scroll to zoom · drag to pan",
    "graph.type.person": "Person",
    "graph.type.place": "Place",
    "graph.type.org": "Org",
    "graph.type.event": "Event",
    "graph.type.concept": "Concept",
    "graph.type.thing": "Thing",
    "graph.type.topic": "Topic",
    "graph.type.summary": "Summary",
    "graph.enabled": "Enabled",
    "graph.nodes": "Nodes",
    "graph.edges": "Relations",
    "graph.empty": "No graph data",
    "graph.truncated": "Truncated (raise the node limit)",
    "monitor.title": "Monitor",
    "monitor.hint": "Aggregates recent runtime metrics and auto-review status; metric names look like llm.calls, retrieval.calls.",
    "monitor.range": "Range",
    "monitor.bucket": "Bucket",
    "monitor.metric": "Metric",
    "monitor.trend": "Trend",
    "monitor.summary": "Metric totals",
    "monitor.review": "Auto review",
    "monitor.empty": "No data in this window",
    "monitor.hour": "Hour",
    "monitor.day": "Day",
    "monitor.live": "Live metrics",
    "monitor.pending": "Pending",
    "monitor.decidedAuto": "Auto-approved",
    "monitor.retention": "Retention (days)",
    "prompts.title": "Prompt customization",
    "prompts.hint":
      "Each box is pre-filled with the built-in prompt. Custom templates must keep every required placeholder or the save is rejected. \"Reset to default\" restores the built-in text.",
    "prompts.meta": "{total} items, {custom} customized; changes take effect immediately.",
    "prompts.empty": "No customizable prompts.",
    "prompts.custom": "Customized",
    "prompts.builtin": "Built-in",
    "prompts.required": "Required placeholders",
    "action.save": "Save",
    "action.resetDefault": "Reset to default",
    "reviews.title": "Pending reviews",
    "reviews.disabled": "The queue holds reflection results and persona learnings; they take effect only after approval.",
    "system.framework": "Framework",
    "system.jobs": "Scheduled jobs",
    "system.budget": "LLM budget",
    "system.maintenance": "Maintenance",
    "system.configMaintenance": "Config maintenance",
    "system.configHint": "Export the plugin config as a JSON backup; import validates against the schema, merges and hot-applies (capability switches and module configs take effect immediately, no reload needed).",
    "system.configImported": "Config imported and hot-applied",
    "action.exportConfig": "Export config JSON",
    "action.importConfig": "Import config JSON",
    "action.exportMemories": "Export JSON",
    "action.importMemories": "Import JSON",
    "memories.imported": "Imported: %1 added, %2 skipped",
    "system.reindexHint": "Rebuild keyword and vector indexes from current config. Memories are not deleted.",
    "backup.title": "Backup & export",
    "backup.hint": "Global backup: packs every business table (memories, reality bridge, graph, persona learning, reviews, identity observations ...), the config and a database snapshot into one zip. manifest.json records per-table row counts, each file's size and sha256, and why some tables are excluded; recent archives are kept in the server's backups/ directory.",
    "backup.notes": "Note (optional)",
    "backup.export": "Export backup ZIP",
    "backup.import": "Import backup ZIP",
    "backup.imported": "Import finished",
    "backup.mode": "Import mode",
    "backup.modeMerge": "Merge (recommended; keeps data created after the backup)",
    "backup.modeReplace": "Full replace (restore to the backup moment)",
    "backup.modeMergeShort": "Merge",
    "backup.modeReplaceShort": "Full replace",
    "backup.resultMode": "Mode used",
    "backup.replaceConfirmTitle": "Confirm full replace",
    "backup.replaceConfirmBody": "Business tables will be overwritten by the backup: rows missing from the backup are deleted and this cannot be undone (a database snapshot is taken first).",
    "backup.replaceConfirmPlan": "Will write {1} rows; at least {2} rows are expected to be deleted (estimate: current rows minus backup rows; more when primary keys differ).",
    "backup.replaceConfirmTail": "Runs immediately after confirmation.",
    "backup.dbRestore": "Restore whole database",
    "backup.dbRestoreHint": "Replaces the entire database with the snapshot inside the package: the only way to restore tables that were never exported (persona / graph / reviews) plus runtime state.",
    "backup.dbRestoreConfirm": "The plugin will disconnect, save the current database as a pre-restore backup, overwrite it with the snapshot, then reconnect and run migrations. Any failure rolls the original database back automatically.",
    "backup.dbRestored": "Whole-database restore finished",
    "backup.dbRestoreBackup": "Previous database backup",
    "backup.importHint": "Restores table by table with backup-wins merging: rows present in the backup are restored, rows created after the backup are untouched; a database snapshot is taken before writing. The database file is stashed under backups/ and must be swapped in while the plugin is disabled.",
    "backup.downloading": "Packing, this can take a moment for large data...",
    "backup.done": "Backup archive created: {1}",
    "backup.savedAt": "Server copy: {1}",
    "backup.empty": "No backup archives yet (click \"Export backup ZIP\")",
    "backup.colFile": "File",
    "backup.colSize": "Size",
    "backup.colTime": "Created",
    "backup.colPath": "Server path",
    "identity.title": "Identity diagnostics",
    "identity.hint": "Memories are attributed to whoever said them, but some platforms change the user identifier per session. These observations show which sender identifiers appear on which session: if one nickname maps to several IDs, the platform ID is unstable and the nickname strategy should be used instead.",
    "identity.clear": "Clear observations",
    "identity.cleared": "Cleared {1} identity observations",
    "identity.strategy": "Identity strategy",
    "identity.scopeType": "Scope type",
    "identity.tracking": "Observation",
    "identity.umoCount": "Sessions seen",
    "identity.verdict": "Verdict",
    "identity.colUmo": "Session UMO",
    "identity.colPlatform": "Platform",
    "identity.colSenderId": "Sender ID",
    "identity.colSenderName": "Nickname",
    "identity.colScope": "Scope",
    "identity.colEvents": "Events",
    "identity.colLast": "Last seen",
    "identity.empty": "No identity observations yet (they appear after a user speaks)",
    "identity.scopeTitle": "Scope distribution & migration",
    "identity.scopeHint": "Only memories carrying a sender identifier can be attributed to a user. Preview first; the plugin backs up the database before writing.",
    "identity.fromScope": "From scope",
    "identity.toScope": "Target",
    "identity.toUser": "Attribute to user by sender",
    "identity.toGlobal": "Promote everything to global",
    "identity.toArchive": "Archive only",
    "identity.toUserElseArchive": "Attributed to user, rest archived",
    "identity.preview": "Preview",
    "identity.apply": "Migrate now",
    "identity.applyConfirm": "This writes to the database (an automatic backup runs first):",
    "identity.colTotal": "Total",
    "identity.colActive": "Recallable",
    "identity.colAttributed": "Attributed",
    "identity.distEmpty": "No memories yet",
    "identity.on": "on",
    "identity.off": "off",
    "verdict.empty": "No samples",
    "verdict.unstable_id": "ID unstable",
    "verdict.stable_id": "ID stable",
    "verdict.single": "Not enough samples",
    "reviews.approveAll": "Approve all filtered",
    "reviews.rejectAll": "Reject all filtered",
    "reviews.batchConfirm": "Applies to every pending record under the current filter:",
    "reviews.batchDone": "Handled {1} records",
    "modal.detail": "Detail",
    "peek.memoryTitle": "Memory #{id}",
    "peek.evolutionTitle": "Evolution event #{id}",
    "peek.evolution.experience": "Experience",
    "peek.evolution.deltas": "Trait drift",
    "peek.evolution.noDeltas": "No trait drift in this event (e.g. introspection)",
    "peek.evolution.confidence": "Confidence {value}",
    "peek.journalTitle": "Journal #{id}",
    "peek.weeklyTitle": "Weekly #{id}",
    "peek.edit": "Edit",
    "peek.delete": "Delete",
    "peek.save": "Save",
    "peek.cancel": "Cancel",
    "peek.content": "Content",
    "peek.metadata": "Metadata",
    "peek.editContent": "Edit content",
    "peek.needContent": "Content cannot be empty",
    "peek.saved": "Saved",
    "peek.deleted": "Deleted",
    "peek.gone": "Item not found (it may have been deleted or is off the current page)",
    "peek.untitled": "(untitled)",
    "peek.empty": "(empty)",
    "peek.importance": "Importance {value}",
    "peek.emotion": "Mood {value}",
    "peek.close": "Close detail panel",
    "peek.field.status": "Status",
    "peek.field.kind": "Kind",
    "peek.field.source": "Source",
    "peek.field.scope": "Scope",
    "peek.field.importance": "Importance",
    "peek.field.confidence": "Confidence",
    "peek.field.accessCount": "Access count",
    "peek.field.createdAt": "Created",
    "peek.field.updatedAt": "Updated",
    "peek.field.lastAccessAt": "Last access",
    "peek.field.tags": "Tags",
    "peek.field.senderId": "Sender ID",
    "peek.field.senderName": "Sender name",
    "peek.field.originUmo": "Origin session",
    "peek.field.title": "Title",
    "peek.field.emotion": "Mood",
    "peek.editMode": "Editing",
    "peek.editMemoryHint": "Saving rebuilds this memory's keyword / vector indexes; separate tags with commas.",
    "peek.editJournalHint": "Type, title, tags and mood are written immediately on save.",
    "peek.tagsHint": "Comma separated",
    "peek.emotionHint": "1-5, optional",
    "peek.scopeLocked": "Scope cannot be changed here after creation",
    "peek.noChanges": "No changes",
    "peek.changedItems": "Saved {count} field(s)",
    "peek.empathyTitle": "Empathy event #{id}",
    "peek.empathySettings": "Empathy pipeline settings",
    "peek.empathySettingsHint": "These values stay in sync with the feature page and apply immediately after saving.",
    "peek.stages": "Stages",
    "peek.attributes": "Attributes",
    "peek.basics": "Basics",
    "peek.neighbors": "One-hop neighbors",
    "peek.causes": "Cause cues",
    "peek.guidance": "Tone guidance",
    "peek.umo": "Session UMO",
    "peek.intensity": "Intensity",
    "peek.temperature": "Empathy temperature",
    "peek.minIntensity": "Intensity threshold",
    "peek.maxChars": "Max injected chars",
    "peek.enabled": "Pipeline",
    "peek.stageIdentify": "① Emotion identification",
    "peek.stageUnderstand": "② Cause understanding",
    "peek.stageEmpathize": "③ Cognitive empathy",
    "kind.fact": "Fact",
    "kind.insight": "Insight",
    "kind.preference": "Preference",
    "kind.journal": "Journal",
    "kind.episode": "Episode",
    "errors.bridgeMissing": "Plugin page bridge SDK not loaded: reload the plugin or refresh the page",
    "errors.requestFailed": "Request failed",
    "empty.none": "No data",
  },
};

const FEATURES_POLL_MS = 5000;

const state = {
  page: "overview",
  locale: "zh-CN",
  context: null,
  overview: null,
  featuresItems: [],
  featuresClosedGroups: new Set(),
  featuresOpenSettings: new Set(),
  memories: {
    offset: 0,
    limit: 20,
    // 默认「正式记忆 + 全部类型」：status 仍收敛到 active（原料与已遗忘不入默认视图），
    // kind 不预设叙事/事实——两类记忆默认都展示（与 index.html 的 selected 保持同步）。
    status: "active",
    kind: "",
    keyword: "",
    sort: "created_desc",
    total: 0,
  },
  journals: {
    offset: 0,
    limit: 20,
    keyword: "",
    type: "",
    sort: "event_desc",
    total: 0,
    /** 后端配置的默认类型（journal.default_entry_type），新增记录时预选。 */
    defaultType: "weekly",
  },
  journalsItems: [],
  /** 已勾选的记录 id（跨页保留，直到筛选或翻页动作重置）。 */
  journalsSelected: new Set(),
  /** 勾选状态是否为「全选当前筛选」：此时导出交给后端按筛选条件取全量。 */
  journalsSelectAll: false,
  weeklies: { offset: 0, limit: 20, keyword: "", total: 0 },
  weekliesItems: [],
  reviews: { offset: 0, limit: 20, origin: "", umo: "", total: 0 },
};

/* ---------------------------------------------------------------------- */
/* 基础工具                                                                */
/* ---------------------------------------------------------------------- */

function getBridge() {
  return window.AstrBotPluginPage || null;
}

function t(key, fallback) {
  // 本地字典优先（随插件打包、切语言即时生效），bridge 里注册的插件 i18n 可覆盖，
  // fallback（通常是节点现有文案）只作为 key 完全未知的最后兜底。
  // 否则传节点文案当 fallback 会让本地字典永远用不上，静态节点切不了语言。
  const dict = LOCAL_I18N[state.locale] || LOCAL_I18N["zh-CN"];
  const base = LOCAL_I18N["zh-CN"];
  const local =
    dict[key] !== undefined
      ? dict[key]
      : base[key] !== undefined
        ? base[key]
        : fallback !== undefined
          ? fallback
          : key;
  const bridge = getBridge();
  if (bridge && typeof bridge.t === "function") {
    try {
      const value = bridge.t(I18N_PREFIX + key, local);
      if (value) return value;
    } catch (error) {
      /* 桥接 i18n 不可用时退回本地字典 */
    }
  }
  return local;
}

/** 简单插值：把 {name} 替换为对应值，缺值原样保留。 */
function tpl(text, values) {
  return String(text).replace(/\{(\w+)\}/g, (match, name) =>
    values[name] === undefined ? match : String(values[name])
  );
}

/** 完整转义五个字符：只转义部分会留下属性注入（存储型 XSS）风险。 */
function esc(value) {
  return String(value === null || value === undefined ? "" : value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function fmtTime(ts) {
  const value = Number(ts || 0);
  if (!value) return "—";
  const date = new Date(value * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function fmtDuration(seconds) {
  const value = Number(seconds);
  if (!Number.isFinite(value)) return "—";
  if (value < 60) return `${Math.round(value)}s`;
  if (value < 3600) return `${Math.round(value / 60)}m`;
  return `${(value / 3600).toFixed(1)}h`;
}

function num(value, digits = 2) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(digits) : "—";
}

function $(id) {
  return document.getElementById(id);
}

function toast(message, kind = "info") {
  const region = $("toasts");
  if (!region) return;
  const node = document.createElement("div");
  node.className = `toast ${kind}`;
  node.textContent = String(message);
  region.appendChild(node);
  window.setTimeout(() => {
    if (!node.isConnected) return;
    // 出场比入场快（150ms vs 200ms），transitionend 后移除；reduced-motion 下可能不触发，兜底定时
    node.classList.add("leaving");
    const done = () => node.remove();
    node.addEventListener("transitionend", done, { once: true });
    window.setTimeout(done, 400);
  }, 4200);
}

let modalCloseTimer = 0;

function openModal(title, html) {
  // 快速「关闭→再打开」时，取消还没播完的退场回调，别把新弹窗藏掉
  window.clearTimeout(modalCloseTimer);
  $("modal").classList.remove("closing");
  $("modal-title").textContent = title;
  $("modal-body").innerHTML = html;
  $("modal").hidden = false;
}

function closeModal() {
  const modal = $("modal");
  if (modal.hidden || modal.classList.contains("closing")) return;
  // 先播 150ms 退场动画再隐藏，避免瞬间消失的跳变；
  // transitionend 会冒泡，只认 modal 自身的 opacity 过渡，另有定时器兜底
  modal.classList.add("closing");
  const done = () => {
    window.clearTimeout(modalCloseTimer);
    modal.classList.remove("closing");
    modal.hidden = true;
    $("modal-body").innerHTML = "";
  };
  modal.addEventListener("transitionend", function handler(event) {
    if (event.target !== modal) return;
    modal.removeEventListener("transitionend", handler);
    done();
  });
  modalCloseTimer = window.setTimeout(done, 400);
}

/* ---------------------------------------------------------------------- */
/* API（仅经 bridge）                                                       */
/* ---------------------------------------------------------------------- */

async function ensureBridge() {
  const bridge = getBridge();
  if (!bridge || typeof bridge.ready !== "function") {
    throw new Error(t("errors.bridgeMissing"));
  }
  if (!state.context) {
    state.context = await bridge.ready();
  }
  return bridge;
}

/** 兼容两种响应包裹：bridge 可能已解一层，也可能原样返回后端信封。 */
function unwrap(response) {
  const body =
    response && response.data && response.data.status ? response.data : response;
  if (body && body.status === "ok") return body.data === undefined ? {} : body.data;
  if (body && body.status === "error") {
    throw new Error(body.message || t("errors.requestFailed"));
  }
  if (body && body.success === false) {
    throw new Error(body.message || body.error || t("errors.requestFailed"));
  }
  return body === undefined || body === null ? {} : body;
}

function cleanParams(params) {
  const result = {};
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value === undefined || value === null || value === "") return;
    result[key] = value;
  });
  return result;
}

async function apiGet(endpoint, params) {
  const bridge = await ensureBridge();
  return unwrap(await bridge.apiGet(endpoint, cleanParams(params)));
}

async function apiPost(endpoint, body) {
  const bridge = await ensureBridge();
  return unwrap(await bridge.apiPost(endpoint, body || {}));
}

/* ---------------------------------------------------------------------- */
/* 渲染辅助                                                                */
/* ---------------------------------------------------------------------- */

/* 表格排序登记表：``options.sortable`` 的表格留下最近一次数据与排序状态，
   点击表头时按同一份数据重排，无需重新请求后端。 */
const TABLE_STATE = new Map();

function columnSortable(column) {
  return Boolean(column.key) || typeof column.sortValue === "function";
}

function tableSortValue(column, row, index) {
  if (typeof column.sortValue === "function") return column.sortValue(row, index);
  return column.key ? row[column.key] : "";
}

function sortTableRows(columns, rows, sortIndex, direction) {
  const column = columns[sortIndex];
  if (!column) return rows;
  const factor = direction === "desc" ? -1 : 1;
  return rows.slice().sort((left, right) => {
    const a = tableSortValue(column, left);
    const b = tableSortValue(column, right);
    if (typeof a === "number" && typeof b === "number") return (a - b) * factor;
    return String(a ?? "").localeCompare(String(b ?? ""), "zh-CN", { numeric: true }) * factor;
  });
}

/** 键值对单元格：面板多个分区共用。 */
function kv(label, value) {
  return `<div class="kv"><div class="k">${esc(label)}</div><div class="v">${esc(value)}</div></div>`;
}

function renderStats(target, pairs) {
  target.innerHTML = pairs
    .map(
      ([label, value]) =>
        `<div class="stat"><div class="label">${esc(label)}</div><div class="value">${esc(
          value === null || value === undefined ? "—" : value
        )}</div></div>`
    )
    .join("");
}

function renderEmpty(target, message) {
  target.innerHTML = `<div class="empty">${esc(message || t("empty.none"))}</div>`;
}

function renderError(target, error) {
  target.innerHTML = `<div class="err-text">${esc(error && error.message ? error.message : error)}</div>`;
}

function renderTable(target, columns, rows, options = {}) {
  if (!rows || rows.length === 0) {
    TABLE_STATE.delete(target.id);
    renderEmpty(target, options.emptyText);
    return;
  }
  const previous = TABLE_STATE.get(target.id);
  const entry = {
    columns,
    rows,
    options,
    sortable: Boolean(options.sortable),
    sortIndex: previous && previous.sortIndex >= 0 ? previous.sortIndex : -1,
    direction: previous ? previous.direction : "desc",
  };
  if (entry.sortable && target.id) TABLE_STATE.set(target.id, entry);
  else TABLE_STATE.delete(target.id);
  paintTable(target, entry);
}

function paintTable(target, entry) {
  const { columns, rows, sortable, sortIndex, direction } = entry;
  const data = sortIndex >= 0 ? sortTableRows(columns, rows, sortIndex, direction) : rows;
  const head = columns
    .map((column, index) => {
      const clickable = sortable && columnSortable(column);
      // 让表头继承列类名（如 num），使数值列表头与单元格右对齐
      const classes = [clickable ? "sortable" : "", column.className || ""].filter(Boolean).join(" ");
      const cls = classes ? ` class="${classes}"` : "";
      const attr = clickable ? ` data-sort-col="${index}"` : "";
      const titleAttr = column.title ? ` title="${esc(column.title)}"` : "";
      const mark =
        clickable && index === sortIndex
          ? `<span class="sort-mark">${direction === "desc" ? "▼" : "▲"}</span>`
          : "";
      return `<th${cls}${attr}${titleAttr} scope="col">${esc(column.title)}${mark}</th>`;
    })
    .join("");
  const body = data
    .map((row, index) => {
      const cells = columns
        .map((column) => {
          const cls = column.className ? ` class="${column.className}"` : "";
          const content = column.render ? column.render(row, index) : esc(row[column.key]);
          return `<td${cls}>${content}</td>`;
        })
        .join("");
      const rowAttrs = entry.options.rowAttrs ? entry.options.rowAttrs(row) : "";
      return `<tr${rowAttrs}>${cells}</tr>`;
    })
    .join("");
  target.innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

/** 点击可排序表头：在已加载的数据上切换升/降序，不重新请求后端。 */
function handleSortClick(header) {
  const wrap = header.closest(".table-wrap");
  const entry = wrap ? TABLE_STATE.get(wrap.id) : null;
  if (!entry) return;
  const index = Number(header.dataset.sortCol);
  entry.direction = entry.sortIndex === index && entry.direction === "desc" ? "asc" : "desc";
  entry.sortIndex = index;
  paintTable(wrap, entry);
}

function truncate(text, limit = 120) {
  const value = String(text || "").replace(/\s+/g, " ").trim();
  return value.length > limit ? `${value.slice(0, limit - 1)}…` : value;
}

function kindPill(kind) {
  return `<span class="pill info">${esc(kind)}</span>`;
}

/** 顶部细进度条：切换分区与手动刷新时给出统一的加载反馈。 */
function showLoading(active) {
  const bar = $("loading-bar");
  if (bar) bar.classList.toggle("active", Boolean(active));
}

/* ---------------------------------------------------------------------- */
/* 章节：总览                                                              */
/* ---------------------------------------------------------------------- */

/** 刷新顶栏与侧栏的待审条数徽标（批准/驳回后也需调用，避免过期计数）。 */
async function refreshPendingBadge() {
  try {
    const pending = await apiGet("reviews", { limit: 1 });
    const count = Number(pending.total || 0);
    const badge = $("tb-pending");
    if (badge) {
      badge.hidden = count <= 0;
      badge.textContent = `${t("badge.pending")} ${count}`;
      badge.title = `${t("badge.pending")} ${count}`;
    }
    const nav = $("nav-pending");
    if (nav) nav.textContent = count > 0 ? String(count) : "—";
  } catch (error) {
    /* 徽标失败不影响主流程 */
  }
}

async function loadOverview(force = false) {
  const statsEl = $("ov-stats");
  try {
    if (!state.overview || force) {
      state.overview = await apiGet("overview");
    }
    const data = state.overview;
    const memory = data.memory || {};
    const framework = data.framework || {};

    renderStats(statsEl, [
      [t("stat.active"), memory.active],
      [t("stat.buffered"), memory.buffered],
      [t("stat.pending"), memory.pending],
      [t("stat.archived"), memory.archived],
      [t("stat.journals"), memory.journals],
      [t("stat.tasks"), data.pending_tasks],
    ]);

    $("footer-version").textContent = `v${data.plugin_version || "?"} · AstrBot ${framework.version || "?"}`;
    $("footer-ready").textContent = data.ready
      ? `${t("status.ready")} · ${data.database || ""}`
      : t("status.notReady");

    // 顶栏徽标：待审条数（点击直达待审队列）
    await refreshPendingBadge();

    // 能力开关（点击任意一个跳到「功能」页）
    const caps = data.capabilities || {};
    $("ov-caps").innerHTML =
      Object.entries(caps)
        .map(
          ([key, value]) =>
            `<span class="pill ${value ? "on" : "off"} clickable" data-goto="features" title="${esc(key)}">${esc(
              capabilityLabel(key)
            )}</span>`
        )
        .join("") +
      `<span class="muted clickable" data-goto="features">→ ${esc(t("overview.manageFeatures"))}</span>`;

    // 降级原因
    const degraded = data.degraded || [];
    const missing = framework.missing || [];
    const notes = [
      ...degraded.map((item) => `${item.capability}：${item.reason}`),
      ...(missing.length ? [`框架符号缺失：${missing.join("、")}`] : []),
      ...(data.fts === false ? ["SQLite 无 FTS5，关键词检索已降级为 LIKE"] : []),
    ];
    $("ov-degraded").innerHTML = notes.length
      ? notes.map((text) => `<div class="item">${esc(text)}</div>`).join("")
      : "";

    // 顶栏状态线：就绪 / 降级一目了然；存在降级或未就绪时转红（危急值观感）
    const line = $("app-status-line");
    if (line) {
      const critical = !data.ready || notes.length > 0;
      line.classList.toggle("critical", critical);
      line.textContent = critical
        ? `${data.ready ? t("status.running") : t("status.notReady")} · ${tpl(t("status.degradedN"), { n: notes.length })}`
        : t("status.noDegraded");
    }
  } catch (error) {
    renderError(statsEl, error);
  }

  // 最近记忆
  try {
    const result = await apiGet("memories", { limit: 5, status: "active" });
    renderTable(
      $("ov-recent"),
      [
        { title: "#", key: "id", className: "num" },
        {
          title: "内容",
          className: "content",
          render: (row) =>
            `<span class="clickable" data-memory="${esc(row.id)}" title="${esc(
              row.content
            )}">${esc(truncate(row.content, 110))}</span>`,
        },
        { title: "类型", render: (row) => kindPill(row.kind) },
        { title: "来源", key: "source" },
        { title: "重要度", className: "num", render: (row) => esc(num(row.importance)) },
        { title: "时间", className: "num", render: (row) => esc(fmtTime(row.created_at)) },
      ],
      result.items || [],
      { emptyText: "还没有正式记忆（对话累积后会被反思提炼为记忆）" }
    );
  } catch (error) {
    renderError($("ov-recent"), error);
  }

  // 融合域：编排流水线（①→⑧）与融合模块健康；两块各自失败不影响总览其余部分
  await loadPipeline();
  await loadFusionHealth("ov-fusion");
}

/* ---------------------------------------------------------------------- */
/* 章节：功能开关                                                          */
/* ---------------------------------------------------------------------- */

const DOMAIN_TITLES = {
  basic: "domain.basic",
  memory: "domain.memory",
  reflection: "domain.reflection",
  consolidation: "domain.consolidation",
  journal: "domain.journal",
  agent: "domain.agent",
  context: "domain.context",
  group: "domain.group",
  proactive: "domain.proactive",
  persona: "domain.persona",
  graph: "domain.graph",
  review: "domain.review",
  maibot: "domain.maibot",
  // 融合域（群聊拟人化）：与 spec/capabilities.py 的 domain 一一对应
  members: "domain.members",
  forge: "domain.forge",
  evolution: "domain.evolution",
  empathy: "domain.empathy",
  latrace: "domain.latrace",
  tiers: "domain.tiers",
  worldbook: "domain.worldbook",
  fusion: "domain.fusion",
  rivermemo: "domain.rivermemo",
  flow: "domain.flow",
  metis: "domain.metis",
  splitter: "domain.splitter",
};

function featureStatusPill(item) {
  if (item.status === "needs_reload") {
    return `<span class="pill warn">${esc(t("features.needsReload"))}</span>`;
  }
  if (item.status === "runtime_unsupported") {
    return `<span class="pill warn">${esc(t("features.runtimeUnsupported"))}</span>`;
  }
  const label = item.enabled ? t("features.switchOn") : t("features.switchOff");
  return `<span class="pill ${item.enabled ? "on" : "off"}">${esc(label)}</span>`;
}

function renderFeatureItem(item) {
  // 「需重载」与「环境不支持」两类不允许在页面上直接切换：
  // 前者切了也要重载才生效，后者切了会立刻被能力解析回退，徒增困惑。
  // switchless（无开关设置组，如 runtime）只渲染说明与设置面板。
  const locked = item.status === "needs_reload" || item.status === "runtime_unsupported";
  const blocked = (item.blocked_by || []).length
    ? `<div class="blocked">${esc(`${t("features.blockedBy")}：${item.blocked_by.join("、")}`)}</div>`
    : "";
  const settings = item.settings || [];
  const settingsBtn = settings.length
    ? `<button type="button" class="btn ghost small${
        state.featuresOpenSettings.has(item.key) ? " active" : ""
      }" data-settings-toggle="${esc(item.key)}">${esc(
        state.featuresOpenSettings.has(item.key) ? t("features.settingsOpen") : t("features.settings")
      )}</button>`
    : "";
  const pill = item.switchless ? "" : featureStatusPill(item);
  const toggle = item.switchless
    ? ""
    : `<label class="switch">
          <input type="checkbox" data-feature="${esc(item.key)}"
            ${item.enabled ? "checked" : ""} ${locked ? "disabled" : ""} />
          <span class="track"></span><span class="thumb"></span>
        </label>`;
  return `
    <div class="feature-item">
      <div class="info">
        <div class="name">${esc(item.title)}${pill ? " " + pill : ""}
          <span class="key">${esc(item.key)}</span></div>
        <div class="desc">${esc(item.description || "")}</div>
        ${blocked}
      </div>
      <div class="ops">
        ${settingsBtn}
        ${toggle}
      </div>
    </div>`;
}

function renderSettingRow(spec) {
  const type = spec.type || "string";
  // prev 用于保存失败时回滚；JSON 字符串里的引号由 esc 转义
  const prevAttr = `data-prev='${esc(JSON.stringify(spec.value === undefined ? null : spec.value))}'`;
  const common = `data-setting="${esc(spec.key)}" data-type="${esc(type)}" ${prevAttr}`;
  let control;
  if (type === "bool") {
    control = `<label class="switch"><input type="checkbox" ${common} ${
      spec.value ? "checked" : ""
    } /><span class="track"></span><span class="thumb"></span></label>`;
  } else if (type === "int" || type === "float") {
    control = `<input type="number" ${type === "int" ? 'step="1"' : 'step="any"'} ${common} value="${esc(
      spec.value === null || spec.value === undefined ? "" : spec.value
    )}" />`;
  } else if (type === "string" && Array.isArray(spec.options) && spec.options.length) {
    const opts = spec.options
      .map((opt, index) => {
        const label = Array.isArray(spec.labels) ? spec.labels[index] : opt;
        const selected = String(spec.value ?? "") === String(opt) ? "selected" : "";
        return `<option value="${esc(opt)}" ${selected}>${esc(label ?? opt)}</option>`;
      })
      .join("");
    control = `<select ${common}>${opts}</select>`;
  } else if (type === "text") {
    control = `<textarea rows="3" ${common} placeholder="${esc(t("features.editHint"))}">${esc(
      spec.value ?? ""
    )}</textarea>`;
  } else if (type === "list") {
    const text = Array.isArray(spec.value) ? spec.value.join(", ") : String(spec.value ?? "");
    control = `<input type="text" ${common} value="${esc(text)}" placeholder="${esc(
      t("features.listHint")
    )}" />`;
  } else {
    control = `<input type="text" ${common} value="${esc(spec.value ?? "")}" />`;
  }
  const hint = [spec.key, type === "list" ? t("features.listHint") : "", spec.hint]
    .filter(Boolean)
    .map((part) => esc(part))
    .join(" · ");
  return `
    <div class="setting-row">
      <div class="setting-info">
        <div class="setting-name">${esc(spec.description || spec.key)}</div>
        <div class="setting-key">${hint}</div>
      </div>
      <div class="setting-ctl">${control}</div>
    </div>`;
}

function renderFeatureBlock(item) {
  const settings = item.settings || [];
  const open = state.featuresOpenSettings.has(item.key);
  const panel = settings.length
    ? `<div class="feature-settings${open ? " open" : ""}" data-settings-panel="${esc(item.key)}">
        <div class="feature-settings-inner">${settings.map(renderSettingRow).join("")}</div>
      </div>`
    : "";
  return `<div class="feature-block">${renderFeatureItem(item)}${panel}</div>`;
}

function renderFeatureGroups(items) {
  const groups = new Map();
  items.forEach((item) => {
    const domain = item.domain || "other";
    if (!groups.has(domain)) groups.set(domain, []);
    groups.get(domain).push(item);
  });

  // 分组顺序：沿用后端能力清单的声明顺序，只把「对话分段」挪到
  // 「主动交互」之后、「拟人化学习」之前——分段属于回复发送链路，
  // 放在学习类能力之前更符合阅读顺序。
  const domainOrder = [...groups.keys()];
  const splitterIndex = domainOrder.indexOf("splitter");
  if (splitterIndex >= 0) {
    domainOrder.splice(splitterIndex, 1);
    const proactiveIndex = domainOrder.indexOf("proactive");
    domainOrder.splice(proactiveIndex >= 0 ? proactiveIndex + 1 : 0, 0, "splitter");
  }

  const blocks = [];
  domainOrder.forEach((domain) => {
    const groupItems = groups.get(domain) || [];
    const title = DOMAIN_TITLES[domain] ? t(DOMAIN_TITLES[domain]) : domain;
    const open = !state.featuresClosedGroups.has(domain);
    blocks.push(`
      <section class="fgroup${open ? " open" : ""}" data-group="${esc(domain)}">
        <button type="button" class="fgroup-head" data-group-toggle="${esc(domain)}">
          <span class="chev" aria-hidden="true">▸</span>
          <span class="fgroup-title">${esc(title)}</span>
          <span class="fgroup-count mono">${groupItems.length}</span>
        </button>
        <div class="fgroup-body"><div class="fgroup-body-inner">
          ${groupItems.map(renderFeatureBlock).join("")}
        </div></div>
      </section>`);
  });
  $("feat-list").innerHTML = blocks.join("");
}

function updateFeatureSyncTime() {
  const node = $("feat-sync");
  if (!node) return;
  node.textContent = t("features.syncedAt").replaceAll("%1", new Date().toLocaleTimeString());
  const line = node.closest("#feat-sync-line");
  if (line) line.classList.remove("sync-error");
}

/** 对比拉取到的数据与内存快照，统计外部改动（自己的保存会同步快照，不会误报）。 */
function diffFeatureChanges(items) {
  const previous = state.featuresItems || [];
  if (!previous.length) return [];
  const prevEnabled = new Map(previous.map((item) => [item.key, !!item.enabled]));
  const prevValues = new Map();
  previous.forEach((item) =>
    (item.settings || []).forEach((spec) => prevValues.set(spec.key, JSON.stringify(spec.value ?? null)))
  );

  const changed = [];
  items.forEach((item) => {
    if (prevEnabled.has(item.key) && prevEnabled.get(item.key) !== !!item.enabled) {
      changed.push(item.title || item.key);
    }
    (item.settings || []).forEach((spec) => {
      if (prevValues.has(spec.key) && prevValues.get(spec.key) !== JSON.stringify(spec.value ?? null)) {
        changed.push(spec.description || spec.key);
      }
    });
  });
  return changed;
}

async function loadFeatures(options = {}) {
  const silent = !!options.silent;
  const target = $("feat-list");
  try {
    const result = await apiGet("features");
    const items = result.items || [];
    if (items.length === 0) {
      renderEmpty(target, t("features.empty"));
      return;
    }
    // 轮询路径：先对比再更新快照，外部改动给出可见提示
    if (silent) {
      const changed = diffFeatureChanges(items);
      if (changed.length) {
        toast(t("features.externalSync").replaceAll("%1", String(changed.length)), "ok");
      }
    }
    state.featuresItems = items;
    renderFeatureGroups(items);
    updateFeatureSyncTime();
    // 群上下文与接管原则：与开关同页展示，避免「开了群聊语义却不知道阈值」的猜测
    await loadGroupContext();
  } catch (error) {
    if (silent) {
      // 官方配置页保存会触发插件热重载，重载窗口内请求可能失败：
      // 保留当前界面不砸掉，只标记同步状态，下一轮轮询自动恢复
      const node = $("feat-sync");
      if (node) {
        node.textContent = t("features.syncFailed");
        const line = node.closest("#feat-sync-line");
        if (line) line.classList.add("sync-error");
      }
    } else {
      renderError(target, error);
    }
  }
}

function syncFeaturesNow() {
  if (state.page !== "features") return;
  const list = $("feat-list");
  if (list && list.contains(document.activeElement)) return;
  loadFeatures({ silent: true });
}

/** 双向同步（读取向）：轮询 + 聚焦/可见即拉取，官方配置页的改动最迟数秒内到达。 */
function startFeatureSyncPolling() {
  window.setInterval(() => {
    if (state.page !== "features" || document.hidden) return;
    syncFeaturesNow();
  }, FEATURES_POLL_MS);
  // 切回面板页 / 窗口聚焦时立即拉一次，不等下一个周期
  const pullOnWake = () => {
    if (state.page === "features" && !document.hidden) syncFeaturesNow();
  };
  document.addEventListener("visibilitychange", pullOnWake);
  window.addEventListener("focus", pullOnWake);
}



async function saveFeatureSetting(key, control) {
  const type = control.dataset.type;
  let value;
  if (type === "bool") value = control.checked;
  else if (type === "int" || type === "float") {
    value = control.value === "" ? null : Number(control.value);
  } else {
    value = control.value;
  }
  control.disabled = true;
  try {
    const result = await apiPost("feature-setting", { key, value });
    toast(result.message || t("features.saved", "已保存"), "ok");
    // 同步内存快照，重载/轮询前界面与后端一致
    for (const item of state.featuresItems || []) {
      const spec = (item.settings || []).find((entry) => entry.key === key);
      if (spec) {
        spec.value = result.value;
        break;
      }
    }
    state.overview = null;
  } catch (error) {
    toast(error.message || String(error), "err");
    // 回滚到保存前的值
    let prev = null;
    try {
      prev = JSON.parse(control.dataset.prev || "null");
    } catch (parseError) {
      prev = null;
    }
    if (type === "bool") control.checked = !!prev;
    else if (type === "list") control.value = Array.isArray(prev) ? prev.join(", ") : "";
    else control.value = prev === null || prev === undefined ? "" : prev;
  } finally {
    control.disabled = false;
  }
}

async function handleFeatureToggle(key, enabled, input) {
  input.disabled = true;
  try {
    const result = await apiPost("feature-toggle", { key, enabled });
    toast(result.message || "已更新", "ok");
    // 概览页的能力指示与系统页都依赖 overview，清缓存后按需重取
    state.overview = null;
    await loadFeatures();
  } catch (error) {
    toast(error.message || String(error), "err");
    input.checked = !enabled;
    input.disabled = false;
  }
}

/* ---------------------------------------------------------------------- */
/* 章节：记忆                                                              */
/* ---------------------------------------------------------------------- */

function valClass(n, kind = "score") {
  const v = Number(n);
  if (!Number.isFinite(v)) return "v";
  if (kind === "score") {
    if (v >= 8) return "v v-critical";   // 高重要度 → 危急值观感
    if (v >= 6) return "v v-warn";
    return "v";
  }
  return "v";
}

/** 能力键 → 面板上的短标签：去掉通用后缀，保留域前缀（避免一屏「enabled」）。 */
function capabilityLabel(key) {
  const text = String(key || "");
  return (
    text
      .replace(/\.(enabled|auto|decay|apply)$/, "")
      .replace(/^basic$/, t("domain.basic")) || text
  );
}

function memoryColumns() {
  return [
    { title: "#", key: "id", className: "num" },
    {
      title: "内容",
      className: "content",
      render: (row) =>
        `<span class="clickable" data-memory="${esc(row.id)}" title="${esc(
          row.content
        )}">${esc(truncate(row.content, 150))}</span>`,
    },
    {
      // 类型 / 状态 / 层级合并：三种徽标本来就是同一层过滤信息，
      // 拆成三列会把正文压成每行几个字；完整字段在详情面板里仍可查
      title: "类型",
      className: "cell-type",
      render: (row) => {
        const tier = tierOf(row);
        // 归档 / 已遗忘的层级必然是 archive，再挂一个「归档」徽标只是重复噪声
        const showTier = !["archived", "forgotten"].includes(row.status) && tier !== "archive";
        return `<div class="cell-pills">${kindPill(row.kind)}<span class="pill ${memoryStatusPill(
          row.status
        )}">${esc(t(`status.${row.status}`, row.status))}</span>${
          showTier ? tierPill(tier) : ""
        }</div>`;
      },
    },
    {
      // 发送者 + 作用域合并，详情面板仍保留完整字段
      title: "归属",
      render: (row) =>
        `<div class="cell-stack"><span>${esc(
          row.sender_name || row.sender_id || "—"
        )}</span><span class="cell-sub mono" title="${esc(row.scope || "")}">${esc(
          row.scope || ""
        )}</span></div>`,
    },
    {
      title: "重要度",
      className: "num",
      render: (row) =>
        `<div class="cell-stack cell-stack-end"><span class="${valClass(
          row.importance
        )}">${esc(num(row.importance))}</span><span class="cell-sub">访问 ${
          row.access_count ?? 0
        }</span></div>`,
      sortValue: (row) => Number(row.importance || 0),
    },
    {
      title: "创建",
      className: "num",
      render: (row) => esc(fmtTime(row.created_at)),
      sortValue: (row) => Number(row.created_at || 0),
    },
  ];
}

/* ---------------------------------------------------------------------- */
/* 章节：现实桥（周记 / 日记 / 随笔）                                        */
/* ---------------------------------------------------------------------- */

const JOURNAL_TYPES = ["weekly", "diary", "essay"];

/** 类型中文名；未知类型原样回退，避免渲染出 "jtype.xxx" 这类半成品文案。 */
function journalTypeLabel(type) {
  const key = `jtype.${type}`;
  const text = t(key);
  return text === key ? String(type || "") : text;
}

/** 默认标题：与后端 spec.entry_types.TITLE_TIME_FORMAT 一致（YYYYMMDDHH:MM）。 */
function defaultJournalTitle(date) {
  const moment = date instanceof Date ? date : new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return (
    `${moment.getFullYear()}${pad(moment.getMonth() + 1)}${pad(moment.getDate())}` +
    `${pad(moment.getHours())}:${pad(moment.getMinutes())}`
  );
}

function journalRowIds() {
  return (state.journalsItems || [])
    .map((item) => Number(item.id))
    .filter((id) => Number.isFinite(id));
}

function isJournalSelected(id) {
  return state.journalsSelectAll || state.journalsSelected.has(Number(id));
}

/** 筛选条件变化时丢弃勾选：否则「已选」会跨条件悄悄累积。 */
function resetJournalSelection() {
  state.journalsSelected = new Set();
  state.journalsSelectAll = false;
}

function syncJournalSelectionUi() {
  const ids = journalRowIds();
  const selected = state.journalsSelectAll
    ? Number(state.journals.total || 0)
    : state.journalsSelected.size;

  const info = $("jr-select-info");
  if (info) {
    info.textContent = selected
      ? tpl(t("journals.selectedCount"), { count: selected })
      : t("journals.noneSelected");
  }
  const exportButton = $("jr-export-selected");
  if (exportButton) exportButton.disabled = selected === 0;
  const matchButton = $("jr-select-match");
  if (matchButton) {
    matchButton.textContent = tpl(t("journals.selectFilter"), {
      count: Number(state.journals.total || 0),
    });
  }
  const checkAll = $("jr-check-all");
  if (checkAll) {
    checkAll.checked = ids.length > 0 && ids.every((id) => isJournalSelected(id));
    checkAll.disabled = ids.length === 0;
  }
}

/** 只改行选中样式，不重绘表格（重绘会打断勾选连击）。 */
function syncJournalRowSelection() {
  document.querySelectorAll("#jr-table tbody tr").forEach((row) => {
    const box = row.querySelector("[data-journal-check]");
    if (box) row.classList.toggle("selected", box.checked);
  });
}

function journalColumns() {
  return [
    {
      title: "",
      className: "check",
      render: (row) =>
        `<input type="checkbox" data-journal-check="${esc(row.id)}"${
          isJournalSelected(row.id) ? " checked" : ""
        } aria-label="${esc(t("journals.selectPage"))}" />`,
    },
    { title: "#", key: "id", className: "num" },
    {
      // 标题 + 摘要合并：标题是找记录的入口，正文留在同一格第二行，
      // 既保留可读性，也不再让正文列把类型/标签/操作挤到屏幕外
      title: t("journals.record"),
      className: "content",
      render: (row) =>
        `<div class="cell-stack">
          <span class="cell-title clickable" data-journal="${esc(row.id)}">${esc(
            row.title || "—"
          )}</span>
          <span class="cell-sub clickable" data-journal="${esc(row.id)}"
            title="${esc(row.content)}">${esc(truncate(row.content, 120))}</span>
        </div>`,
    },
    {
      title: t("journals.type"),
      className: "num",
      render: (row) =>
        `<span class="pill jt-${esc(row.type || "")}">${esc(journalTypeLabel(row.type))}</span>`,
    },
    {
      title: t("journals.tagsColumn"),
      render: (row) => {
        const tags = Array.isArray(row.tags) ? row.tags : [];
        return tags.length
          ? tags.map((tag) => `<span class="tag">${esc(tag)}</span>`).join("")
          : "—";
      },
    },
    {
      title: t("journals.emotionColumn"),
      className: "num",
      render: (row) => esc(row.emotion || "—"),
    },
    {
      title: t("journals.createdAt"),
      className: "num",
      render: (row) => esc(fmtTime(row.created_at)),
    },
    {
      title: t("table.actions"),
      className: "actions",
      render: (row) =>
        `<button class="link-btn" data-journal-edit="${esc(row.id)}">${esc(
          t("journals.edit")
        )}</button><button class="link-btn danger-soft" data-journal-del="${esc(
          row.id
        )}">${esc(t("journals.delete"))}</button>`,
    },
  ];
}

function paintJournalsTable() {
  renderTable($("jr-table"), journalColumns(), state.journalsItems || [], {
    emptyText: t("journals.empty"),
    rowAttrs: (row) => (isJournalSelected(row.id) ? ' class="selected"' : ""),
  });
}

async function loadJournals() {
  const target = $("jr-table");
  const cursor = state.journals;
  try {
    const result = await apiGet("journals", {
      offset: cursor.offset,
      limit: cursor.limit,
      keyword: cursor.keyword,
      entry_type: cursor.type,
      sort: cursor.sort,
    });
    cursor.total = Number(result.total || 0);
    if (JOURNAL_TYPES.includes(result.default_type)) {
      cursor.defaultType = result.default_type;
    }
    state.journalsItems = result.items || [];
    paintJournalsTable();
    syncPeekAfterReload("journal", state.journalsItems);
  } catch (error) {
    renderError(target, error);
  }
  const from = cursor.total === 0 ? 0 : cursor.offset + 1;
  const to = Math.min(cursor.offset + cursor.limit, cursor.total);
  $("jr-page-info").textContent = `${from}-${to} / ${cursor.total}`;
  $("jr-prev").disabled = cursor.offset <= 0;
  $("jr-next").disabled = cursor.offset + cursor.limit >= cursor.total;
  syncJournalSelectionUi();
}

/* ---------------------------------------------------------------------- */
/* 章节：现实桥管理（admin-diary-proxy 模式：面板增/编/删/导入导出）          */
/* ---------------------------------------------------------------------- */

function openJournalEditor(entry) {
  entry = entry || {};
  const isEdit = !!entry.id;
  const tagsText = Array.isArray(entry.tags) ? entry.tags.join(", ") : String(entry.tags ?? "");
  // 新增时预填「当天日期时间」的默认标题：与后端补的默认值一致，用户可随手改掉。
  const type = JOURNAL_TYPES.includes(entry.type)
    ? entry.type
    : state.journals.type || state.journals.defaultType || JOURNAL_TYPES[0];
  const title = isEdit ? String(entry.title || "") : defaultJournalTitle();
  openModal(
    isEdit ? `${t("journals.edit")} #${entry.id}` : t("journals.newTitle"),
    `
      <div class="form-grid">
        <label class="field">
          <span>${esc(t("journals.type"))}</span>
          <select id="jrf-type">
            ${JOURNAL_TYPES.map(
              (value) =>
                `<option value="${value}"${value === type ? " selected" : ""}>${esc(
                  journalTypeLabel(value)
                )}</option>`
            ).join("")}
          </select>
        </label>
        <label class="field grow">
          <span>${esc(t("journals.titleField"))}</span>
          <input type="text" id="jrf-title" value="${esc(title)}"
            placeholder="${esc(t("journals.titleHint"))}" />
        </label>
        <label class="field">
          <span>${esc(t("journals.emotion"))}</span>
          <input type="number" id="jrf-emotion" min="1" max="5"
            value="${esc(entry.emotion ?? "")}" />
        </label>
      </div>
      <div class="form-grid" style="margin-top:8px">
        <label class="field grow">
          <span>${esc(t("journals.scope"))}</span>
          <input type="text" id="jrf-scope" value="${esc(entry.scope || "global:*")}"
            placeholder="${esc(t("journals.scopeHint"))}" ${isEdit ? "disabled" : ""} />
        </label>
        <label class="field grow">
          <span>${esc(t("journals.tags"))}</span>
          <input type="text" id="jrf-tags" value="${esc(tagsText)}" />
        </label>
      </div>
      <label class="field grow" style="margin-top:8px">
        <span>${esc(t("journals.content"))}</span>
        <textarea id="jrf-content" rows="5">${esc(entry.content || "")}</textarea>
      </label>
      <div class="row" style="margin-top:12px;justify-content:flex-end">
        <button class="btn ghost" id="journal-cancel">${esc(t("action.close"))}</button>
        <button class="btn" id="journal-save" data-id="${esc(entry.id ?? "")}">${esc(
          t("action.save")
        )}</button>
      </div>`
  );
}

async function saveJournal() {
  const id = Number($("journal-save").dataset.id || 0);
  const payload = {
    content: $("jrf-content").value,
    title: $("jrf-title").value,
    entry_type: $("jrf-type").value,
    tags: $("jrf-tags").value,
    emotion: $("jrf-emotion").value === "" ? null : Number($("jrf-emotion").value),
  };
  try {
    let result;
    if (id) {
      result = await apiPost("journals/update", { id, ...payload });
    } else {
      payload.scope = $("jrf-scope").value.trim() || "global:*";
      result = await apiPost("journals/add", payload);
    }
    toast(result.message || "已保存", "ok");
    closeModal();
    resetJournalSelection();
    // 抽屉里点「编辑」→ 保存后要把面板内容一起刷新，否则停在旧正文上
    await loadJournals();
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

function downloadJsonExport(payload, filename) {
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

async function importJsonFile(file, endpoint, successText) {
  try {
    const result = await uploadFile(endpoint, file);
    toast(
      (successText || "导入完成").replace("%1", String(result.imported ?? 0)).replace("%2", String(result.skipped ?? 0)),
      "ok"
    );
    return true;
  } catch (error) {
    toast(error.message || String(error), "err");
    return false;
  }
}

/** 文件上传导入：必须走 bridge.upload（multipart，字段名固定 file），
 * 不能用 apiPost——JSON body 无法承载文件，后端 request.files() 会拿不到。 */
async function uploadFile(endpoint, file) {
  const bridge = await ensureBridge();
  return unwrap(await bridge.upload(endpoint, file));
}

/** 轻量确认弹窗：复用详情 modal，返回 Promise<boolean>。 */
/**
 * 轻量确认弹窗。
 *
 * ``text`` 默认按纯文本转义；需要多行排版时传 ``options.html = true``（调用方自行保证内容安全）。
 * 返回的 Promise 在用户点「确认」时 resolve ``true``、点「关闭」时 resolve ``false``——
 * 覆盖恢复这类不可逆操作必须能区分「没确认」和「确认了」，不能一厢情愿地当成同意。
 */
function confirmRequest(title, text, onConfirm, options = {}) {
  const body = options.html ? String(text) : esc(text);
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(value);
    };
    const cleanup = () => {
      const ok = $("confirm-ok");
      const cancel = $("confirm-cancel");
      if (ok) ok.removeEventListener("click", onOk);
      if (cancel) cancel.removeEventListener("click", onCancel);
      closeModal();
    };
    const onOk = async () => {
      finish(true);
      try {
        await onConfirm();
      } catch (error) {
        toast(error.message || String(error), "err");
      }
    };
    const onCancel = () => finish(false);

    openModal(
      title,
      `<p style="margin:0 0 12px">${body}</p>
       <div class="row" style="justify-content:flex-end">
         <button class="btn ghost" id="confirm-cancel">${esc(t("action.close"))}</button>
         <button class="btn danger" id="confirm-ok">${esc(t("action.confirm"))}</button>
       </div>`
    );
    $("confirm-ok").addEventListener("click", onOk);
    $("confirm-cancel").addEventListener("click", onCancel);
  });
}

/* ---------------------------------------------------------------------- */
/* 章节：每周总结（周度洞察产出，独立管理 + 导入导出）                        */
/* ---------------------------------------------------------------------- */

async function loadWeeklies() {
  const target = $("wk-table");
  const cursor = state.weeklies;
  try {
    const result = await apiGet("weeklies", {
      offset: cursor.offset,
      limit: cursor.limit,
      keyword: cursor.keyword,
    });
    cursor.total = Number(result.total || 0);
    state.weekliesItems = result.items || [];
    syncPeekAfterReload("weekly", state.weekliesItems);
    renderTable(
      target,
      [
        { title: "#", key: "id", className: "num" },
        {
          title: "内容",
          className: "content",
          render: (row) =>
            `<span class="clickable" data-weekly="${esc(row.id)}" title="${esc(
              row.content
            )}">${esc(truncate(row.content, 160))}</span>`,
        },
        { title: "重要度", className: "num", render: (row) => esc(num(row.importance)) },
        { title: "作用域", render: (row) => `<span class="muted">${esc(row.scope)}</span>` },
        { title: "时间", className: "num", render: (row) => esc(fmtTime(row.created_at)) },
        {
          title: t("table.actions"),
          className: "actions",
          render: (row) =>
            `<button class="link-btn danger-soft" data-weekly-del="${row.id}">${esc(
              t("journals.delete")
            )}</button>`,
        },
      ],
      result.items || [],
      { emptyText: t("weeklies.empty") }
    );
  } catch (error) {
    renderError(target, error);
  }
  const from = cursor.total === 0 ? 0 : cursor.offset + 1;
  const to = Math.min(cursor.offset + cursor.limit, cursor.total);
  $("wk-page-info").textContent = `${from}-${to} / ${cursor.total}`;
  $("wk-prev").disabled = cursor.offset <= 0;
  $("wk-next").disabled = cursor.offset + cursor.limit >= cursor.total;
}

/* ---------------------------------------------------------------------- */
/* 章节：待审                                                              */
/* ---------------------------------------------------------------------- */

/** 刷新「来源」下拉：选项来自后端实际出现过的来源，保留用户当前选择。 */
function syncOriginOptions(origins, current) {
  const select = $("rv-origin");
  if (!select) return;
  const values = ["", ...origins.filter(Boolean)];
  if (current && !values.includes(current)) values.push(current);
  const signature = values.join("|");
  if (select.dataset.signature === signature) {
    select.value = current || "";
    return;
  }
  select.dataset.signature = signature;
  select.innerHTML = values
    .map((value) => `<option value="${esc(value)}">${esc(value || "全部")}</option>`)
    .join("");
  select.value = current || "";
}

async function loadReviews() {
  const target = $("rv-table");
  const hint = $("rv-hint");
  const cursor = state.reviews;
  try {
    const result = await apiGet("reviews", {
      limit: cursor.limit,
      offset: cursor.offset,
      origin: cursor.origin,
      umo: cursor.umo,
    });
    cursor.total = Number(result.total || 0);
    syncOriginOptions(result.origins || [], cursor.origin);
    hint.textContent = cursor.total
      ? `${t("reviews.disabled")}（共 ${cursor.total} 条待审）`
      : `${t("reviews.disabled")}（队列为空）`;

    renderTable(
      target,
      [
        { title: "#", key: "id", className: "num" },
        {
          title: "内容",
          className: "content",
          render: (row) =>
            `<span title="${esc(row.summary || "")}">${esc(
              truncate(row.summary || "", 180)
            )}</span>`,
        },
        { title: "来源", key: "origin" },
        { title: "作用域", render: (row) => `<span class="muted">${esc(row.scope || "")}</span>` },
        {
          title: "时间",
          className: "num",
          render: (row) => esc(fmtTime(row.created_at)),
          sortValue: (row) => Number(row.created_at || 0),
        },
        {
          title: "操作",
          className: "actions",
          render: (row) =>
            `<button class="btn" data-review="${esc(row.id)}" data-action="approve">${esc(
              t("action.approve")
            )}</button><button class="btn ghost" data-review="${esc(row.id)}" data-action="reject">${esc(
              t("action.reject")
            )}</button>`,
        },
      ],
      result.items || [],
      { emptyText: "当前筛选下没有待审记录。" }
    );
  } catch (error) {
    hint.textContent = "";
    renderError(target, error);
  }
  const from = cursor.total === 0 ? 0 : cursor.offset + 1;
  const to = Math.min(cursor.offset + cursor.limit, cursor.total);
  $("rv-page-info").textContent = `${from}-${to} / ${cursor.total}`;
  $("rv-prev").disabled = cursor.offset <= 0;
  $("rv-next").disabled = cursor.offset + cursor.limit >= cursor.total;
}

async function handleReviewAction(id, action, button) {
  button.disabled = true;
  try {
    await apiPost("review-action", { id: Number(id), action });
    toast(action === "approve" ? "已批准" : "已驳回", "ok");
    await loadReviews();
    await refreshPendingBadge();
    state.overview = null;
  } catch (error) {
    toast(error.message || String(error), "err");
    button.disabled = false;
  }
}

/* ---------------------------------------------------------------------- */
/* 章节：拟人化学习                                                        */
/* ---------------------------------------------------------------------- */

async function loadPersona() {
  const target = $("pn-style");
  const meta = $("pn-meta");
  const umo = $("pn-umo").value.trim();
  try {
    const result = await apiGet("persona", { umo, limit: 30 });
    const counts = result.counts || {};
    const enabled = result.enabled || {};
    const flag = (value) => (value ? "开" : "关");
    meta.textContent =
      `表达样本 ${counts.style ?? 0} 条（${flag(enabled.style)}）｜` +
      `群内用语 ${counts.jargon ?? 0} 条（${flag(enabled.jargon)}）｜` +
      `好感度 ${counts.affinity ?? 0} 条（${flag(enabled.affinity)}）｜` +
      `待审 ${result.pending ?? 0} 条`;

    renderTable(
      $("pn-style"),
      [
        { title: "#", key: "id", className: "num" },
        { title: "场景", key: "situation", className: "content", render: (row) => esc(row.situation || "") },
        { title: "表达", key: "expression", className: "content", render: (row) => esc(row.expression || "") },
        { title: "权重", key: "weight", className: "num", render: (row) => esc(num(row.weight)) },
        { title: "命中", className: "num", key: "hits" },
        { title: "作用域", key: "scope", render: (row) => `<span class="muted">${esc(row.scope || "")}</span>` },
      ],
      result.style || [],
      { sortable: true, emptyText: "还没有学到表达样本" }
    );

    renderTable(
      $("pn-jargon"),
      [
        { title: "#", key: "id", className: "num" },
        { title: "词语", key: "term", render: (row) => esc(row.term || "") },
        { title: "含义", key: "meaning", className: "content", render: (row) => esc(row.meaning || "") },
        { title: "置信度", key: "confidence", className: "num", render: (row) => esc(num(row.confidence)) },
        { title: "证据", className: "num", key: "evidence" },
        { title: "作用域", key: "scope", render: (row) => `<span class="muted">${esc(row.scope || "")}</span>` },
      ],
      result.jargon || [],
      { sortable: true, emptyText: "还没有收录群内用语" }
    );

    // 好感度：改用 persona/affinity 面板（按群友 + 人工校准滑块），
    // 只读表由 loadAffinityPanel 内部渲染，避免两处口径漂移。
    await loadAffinityPanel();
  } catch (error) {
    meta.textContent = "";
    renderError(target, error);
  }
}

/* ---------------------------------------------------------------------- */
/* 章节：系统                                                              */
/* ---------------------------------------------------------------------- */

async function loadSystem(force = false) {
  try {
    if (!state.overview || force) {
      state.overview = await apiGet("overview");
    }
    const data = state.overview;
    const framework = data.framework || {};
    const memory = data.memory || {};

    $("sys-fw").innerHTML = [
      kv("插件版本", data.plugin_version || "—"),
      kv("AstrBot 版本", framework.version || "—"),
      kv("框架符号", framework.symbols_ok ? "完整" : "有缺失（已降级）"),
      kv("缺失符号", (framework.missing || []).join("、") || "无"),
      kv("数据库", data.database || "—"),
      kv("FTS 全文索引", data.fts ? "可用" : "降级为 LIKE"),
      kv("检索路", (memory.routes || []).join(" + ") || "—"),
      kv("注入方式", memory.injection_method || "—"),
      kv("后台任务", String(data.pending_tasks ?? "—")),
    ].join("");

    renderTable(
      $("sys-jobs"),
      [
        { title: "任务", key: "key" },
        { title: "类型", key: "kind" },
        { title: "运行", className: "num", key: "runs" },
        { title: "失败", className: "num", key: "failures" },
        { title: "跳过", className: "num", key: "skipped" },
        {
          title: "下次执行",
          className: "num",
          render: (row) => esc(row.seconds_to_next === null ? "—" : `约 ${fmtDuration(row.seconds_to_next)} 后`),
        },
        {
          title: "最近错误",
          render: (row) => `<span class="muted">${esc(truncate(row.last_error, 60) || "—")}</span>`,
        },
      ],
      data.scheduler || []
    );

    const budget = data.budget || {};
    renderTable(
      $("sys-budget"),
      [
        { title: "日期", key: "day" },
        { title: "已用", className: "num", key: "used" },
        {
          title: "每日上限",
          className: "num",
          render: (row) => esc(row.daily_limit ? row.daily_limit : "不限制"),
        },
        {
          title: "剩余",
          className: "num",
          render: (row) => esc(row.remaining === null || row.remaining === undefined ? "—" : row.remaining),
        },
        { title: "被拒次数", className: "num", key: "rejected" },
        {
          title: "按用途",
          render: (row) => {
            const byPurpose = row.by_purpose || {};
            const keys = Object.keys(byPurpose);
            return keys.length
              ? `<span class="muted">${esc(keys.map((key) => `${key}=${byPurpose[key]}`).join("  "))}</span>`
              : "—";
          },
        },
      ],
      Object.keys(budget).length ? [budget] : []
    );
    await loadBackups();
  } catch (error) {
    renderError($("sys-fw"), error);
  }
}

/* ---------------------------------------------------------------------- */
/* 章节：备份与导出（配置 + 数据库快照 + 各类数据 → zip）                     */
/* ---------------------------------------------------------------------- */

function fmtBytes(size) {
  const value = Number(size);
  if (!Number.isFinite(value) || value <= 0) return "—";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1048576).toFixed(2)} MB`;
}

async function loadBackups() {
  const table = $("bk-table");
  const meta = $("bk-meta");
  try {
    const result = await apiGet("backup/list");
    const tables = result.tables || [];
    const excluded = Object.keys(result.excluded || {});
    meta.textContent = `${tpl(t("backup.savedAt"), { 1: result.dir || "—" })}（保留最近 ${
      result.keep ?? "—"
    } 份 · 全量 ${tables.length} 张表 · 不含 ${excluded.join(" / ") || "无"}）`;
    renderTable(
      table,
      [
        { title: t("backup.colFile"), key: "filename" },
        { title: t("backup.colSize"), className: "num", render: (row) => esc(fmtBytes(row.size)) },
        {
          title: t("backup.colTime"),
          className: "num",
          render: (row) => esc(fmtTime(row.created_at)),
        },
        {
          title: t("backup.colPath"),
          render: (row) => `<span class="muted">${esc(row.path)}</span>`,
        },
      ],
      result.items || [],
      { emptyText: t("backup.empty") }
    );
  } catch (error) {
    renderError(table, error);
  }
}

/** 备份下载：优先走 bridge.download（官方通道），不可用时退回内联 base64。 */
async function downloadBackup() {
  const button = $("bk-export");
  // 备份包固定包含配置 + 数据库快照 + 全部数据（不再让用户挑类型：
  // 少一份勾选就少一种「以为备份全了」的错误）
  const params = { notes: $("bk-notes").value.trim() };
  button.disabled = true;
  toast(t("backup.downloading"), "info");
  try {
    const bridge = await ensureBridge();
    let filename = "super_astrbot_backup.zip";
    if (typeof bridge.download === "function") {
      const result = await bridge.download("backup/export", params);
      filename = (result && result.filename) || filename;
    } else {
      const payload = await apiGet("backup/export", params);
      filename = (payload && payload.filename) || filename;
      if (payload && payload.content) {
        const bytes = Uint8Array.from(atob(payload.content), (char) => char.charCodeAt(0));
        const blob = new Blob([bytes], { type: "application/zip" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = filename;
        link.click();
        URL.revokeObjectURL(url);
      }
    }
    toast(tpl(t("backup.done"), { 1: filename }), "ok");
    await loadBackups();
  } catch (error) {
    toast(error.message || String(error), "err");
  } finally {
    button.disabled = false;
  }
}

/** 文件 → base64（分块拼接，避免大文件触发参数长度上限）。 */
async function fileToBase64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  const chunk = 0x8000;
  for (let index = 0; index < bytes.length; index += chunk) {
    binary += String.fromCharCode.apply(null, bytes.subarray(index, index + chunk));
  }
  return btoa(binary);
}

/** 备份包导入：merge（默认）或 replace（完全覆盖，需二次确认并展示删除估算）。 */
async function importBackup(file) {
  const button = $("bk-import-label");
  const mode = $("bk-mode").value === "replace" ? "replace" : "merge";
  button.disabled = true;
  try {
    const content = await fileToBase64(file);
    if (mode === "replace") {
      // 覆盖会删数据：先取一次预览（不写库）把「将写入 / 预计删除」摆给用户看
      const preview = await apiPost("backup/import", {
        mode,
        dry_run: true,
        content_b64: content,
      });
      const ok = await confirmRequest(
        t("backup.replaceConfirmTitle"),
        `${t("backup.replaceConfirmBody")}<br />${tpl(t("backup.replaceConfirmPlan"), {
          1: preview.rows_written ?? 0,
          2: preview.estimated_deleted_total ?? 0,
        })}<br />${t("backup.replaceConfirmTail")}`,
        async () => {},
        { html: true }
      );
      if (!ok) {
        button.disabled = false;
        return;
      }
    }
    const result = await apiPost("backup/import", { mode, dry_run: false, content_b64: content });
    toast(result.message || t("backup.imported"), "ok");
    // 明细写在卡片里（toast 只放摘要，避免一长串挤在一起看不清）
    const lines = [];
    lines.push(
      `${t("backup.resultMode")}：${
        result.mode === "replace" ? t("backup.modeReplaceShort") : t("backup.modeMergeShort")
      }`
    );
    if (result.config && result.config.message) lines.push(`配置：${result.config.message}`);
    const tables = Object.entries(result.tables || {}).filter(([, rows]) => rows > 0);
    if (tables.length) {
      lines.push(`逐表恢复：${tables.map(([name, rows]) => `${name} ${rows} 行`).join("、")}`);
    }
    if (result.reindex) lines.push(result.reindex);
    if (result.backup) lines.push(`恢复前快照：${result.backup}`);
    if (result.database && result.database.message) lines.push(result.database.message);
    if (Array.isArray(result.warnings) && result.warnings.length) {
      lines.push(`提示：${result.warnings.join("；")}`);
    }
    $("bk-result").textContent = lines.join("　·　");
    renderDatabaseRestoreEntry(result);
    await loadBackups();
  } catch (error) {
    $("bk-result").textContent = error.message || String(error);
    toast(error.message || String(error), "err");
  } finally {
    button.disabled = false;
  }
}

/** 包内有数据库快照时给出「整库恢复」入口（未导出的表与 kv_state 只能靠它还原）。 */
function renderDatabaseRestoreEntry(result) {
  const host = $("bk-db-actions");
  if (!host) return;
  const path = result && result.database ? result.database.saved_to : "";
  if (!path || !result.can_replace_database) {
    host.hidden = true;
    host.innerHTML = "";
    return;
  }
  host.hidden = false;
  host.innerHTML =
    `<button class="btn danger" id="bk-db-restore">${esc(t("backup.dbRestore"))}</button>` +
    `<span class="muted">${esc(t("backup.dbRestoreHint"))}</span>`;
  const button = $("bk-db-restore");
  if (!button) return;
  button.addEventListener("click", () =>
    confirmRequest(t("backup.dbRestore"), t("backup.dbRestoreConfirm"), async () => {
      const outcome = await apiPost("backup/replace-database", { path });
      toast(outcome.message || t("backup.dbRestored"), "ok");
      $("bk-result").textContent = `${outcome.message || ""}　·　${
        outcome.backup ? `${t("backup.dbRestoreBackup")}：${outcome.backup}` : ""
      }`;
      await loadBackups();
    })
  );
}

/* ---------------------------------------------------------------------- */
/* 章节：身份诊断与作用域迁移                                              */
/* ---------------------------------------------------------------------- */

const VERDICT_KIND = {
  empty: "off",
  single: "warn",
  unstable_id: "warn",
  stable_id: "on",
};

async function loadIdentity() {
  const summary = $("id-summary");
  const hint = $("id-hint");
  const table = $("id-table");
  try {
    const result = await apiGet("identity/observe");
    const analysis = result.analysis || {};
    summary.innerHTML = [
      kv(t("identity.strategy"), result.strategy || "—"),
      kv(t("identity.scopeType"), result.scope_type || "—"),
      kv(t("identity.umoCount"), String(result.total ?? 0)),
      kv(t("identity.tracking"), result.tracking ? t("identity.on") : t("identity.off")),
      kv(t("identity.verdict"), t(`verdict.${analysis.verdict}`)),
    ].join("");
    hint.textContent = analysis.hint || "";
    renderTable(
      table,
      [
        { title: t("identity.colUmo"), render: (row) => esc(row.umo) },
        { title: t("identity.colPlatform"), render: (row) => esc(row.platform || "—") },
        { title: t("identity.colSenderId"), render: (row) => esc(row.sender_id || "—") },
        { title: t("identity.colSenderName"), render: (row) => esc(row.sender_name || "—") },
        { title: t("identity.colScope"), render: (row) => esc(row.user_key || "—") },
        { title: t("identity.colEvents"), className: "num", render: (row) => esc(row.events) },
        {
          title: t("identity.colLast"),
          className: "num",
          render: (row) => esc(fmtTime(row.last_seen)),
        },
      ],
      result.items || [],
      { emptyText: t("identity.empty") }
    );
    await loadScopes();
  } catch (error) {
    renderError(table, error);
  }
}

async function loadScopes() {
  const table = $("sc-table");
  try {
    const result = await apiGet("scopes");
    renderTable(
      table,
      [
        {
          title: t("filter.kind"),
          render: (row) => `<span class="mono">${esc(row.scope_type)}</span>`,
        },
        { title: t("identity.colScope"), render: (row) => esc(row.scope_id) },
        { title: t("identity.colTotal"), className: "num", render: (row) => esc(row.total) },
        { title: t("identity.colActive"), className: "num", render: (row) => esc(row.active) },
        {
          title: t("identity.colAttributed"),
          className: "num",
          render: (row) => esc(row.attributed),
        },
        {
          title: t("identity.colLast"),
          className: "num",
          render: (row) => esc(fmtTime(row.last_at)),
        },
      ],
      result.scopes || [],
      { emptyText: t("identity.distEmpty") }
    );
  } catch (error) {
    renderError(table, error);
  }
}

async function migrateScope(dryRun) {
  const payload = {
    to: $("sc-to").value,
    from_scope_type: $("sc-from").value,
    dry_run: dryRun,
  };
  const out = $("sc-result");
  try {
    const result = await apiPost("identity/migrate", payload);
    out.textContent = result.message || "";
    if (result.dry_run) {
      toast(result.message || "", "info");
      return;
    }
    toast(result.message || "", "ok");
    await loadScopes();
  } catch (error) {
    out.textContent = error.message || String(error);
    toast(error.message || String(error), "err");
  }
}

/* ---------------------------------------------------------------------- */
/* 章节：模型                                                              */
/* ---------------------------------------------------------------------- */

function modelStatusText(kind, info) {
  if (kind === "embedding") {
    if (!info.available) return "不可用（检索降级为关键词路）";
    const dim = info.dimension ? `${info.dimension} 维` : "维度未知";
    return `可用 · ${dim}${info.selected ? "" : " · 自动选择"}`;
  }
  if (kind === "rerank") {
    if (!info.enabled) return "未启用";
    if (!info.available) return `模型不可用（回退 ${info.fallback || "none"}）`;
    return `可用 · 权重 ${num(info.weight, 2)} · 候选 ${info.candidates ?? "—"}`;
  }
  return info.model || "—";
}

async function loadModels() {
  const meta = $("md-meta");
  try {
    const result = await apiGet("models");
    const chat = result.chat || {};
    const embedding = result.embedding || {};
    const rerank = result.rerank || {};

    meta.innerHTML = [
      kv("对话模型", `${(chat.providers || []).length} 个可用`),
      kv("嵌入模型", modelStatusText("embedding", embedding)),
      kv("重排序模型", modelStatusText("rerank", rerank)),
      kv(
        "重排序状态",
        rerank.enabled ? rerank.state || "—" : "未启用（检索使用融合排名）"
      ),
    ].join("");

    renderTable(
      $("md-aux"),
      [
        { title: "功能", key: "title" },
        { title: "模型类型", key: "model_type" },
        {
          title: "配置的提供商",
          render: (row) =>
            row.provider_id
              ? esc(row.provider_id)
              : `<span class="muted">会话默认</span>`,
        },
        { title: "配置项", key: "config_key" },
      ],
      chat.auxiliary || [],
      { sortable: true, emptyText: "没有需要单独指定模型的辅助功能。" }
    );

    const rows = [];
    (chat.providers || []).forEach((item) =>
      rows.push({ kind: "对话", id: item.id, model: item.model || "—" })
    );
    (embedding.providers || []).forEach((item) =>
      rows.push({ kind: "嵌入", id: item.id, model: item.model || "—" })
    );
    (rerank.providers || []).forEach((item) =>
      rows.push({ kind: "重排序", id: item.id, model: item.model || "—" })
    );
    renderTable(
      $("md-providers"),
      [
        { title: "类型", key: "kind" },
        { title: "提供商 ID", key: "id" },
        { title: "模型", key: "model" },
      ],
      rows,
      {
        sortable: true,
        emptyText: "未检测到任何模型提供商：请在 AstrBot 中配置对话 / 嵌入 / 重排序提供商。",
      }
    );
  } catch (error) {
    renderError(meta, error);
  }
}

/* ---------------------------------------------------------------------- */
/* 侧滑详情面板（记忆 / 现实桥 / 每周总结共用一只抽屉）                       */
/* ---------------------------------------------------------------------- */

/* 节奏与居中弹窗同源：入场交给 CSS animation，出场先加 .closing 播完再隐藏；
   transitionend 只认面板自身，另有定时器兜底（reduced-motion 下不会触发过渡）。
   抽屉层级低于 modal，因此抽屉里点「编辑」弹出的表单、删除确认框都盖在抽屉之上。 */
let peekCloseTimer = 0;
const peekState = { type: "", item: null, isEditing: false };

function peekPanelFill(titleHtml, parts = {}) {
  $("peek-title").innerHTML = titleHtml;
  $("peek-badges").innerHTML = parts.badges || "";
  $("peek-actions").innerHTML = parts.actions || "";
  $("peek-body").innerHTML = parts.body || "";
}

function openPeekPanel(wide = false) {
  // 快速「关闭 → 再打开」时取消未播完的退场回调，别把刚打开的面板藏掉
  window.clearTimeout(peekCloseTimer);
  const panel = $("peek-panel");
  const overlay = $("peek-overlay");
  panel.classList.remove("closing");
  overlay.classList.remove("closing");
  panel.classList.toggle("wide", Boolean(wide));
  panel.hidden = false;
  overlay.hidden = false;
  panel.setAttribute("aria-hidden", "false");
  panel.removeAttribute("inert");
}

function closePeekPanel() {
  peekState.type = "";
  peekState.item = null;
  peekState.isEditing = false;
  const panel = $("peek-panel");
  const overlay = $("peek-overlay");
  if (panel.hidden) return;
  panel.classList.add("closing");
  overlay.classList.add("closing");
  const done = () => {
    window.clearTimeout(peekCloseTimer);
    panel.classList.remove("closing");
    overlay.classList.remove("closing");
    panel.hidden = true;
    overlay.hidden = true;
    panel.setAttribute("aria-hidden", "true");
    panel.setAttribute("inert", "");
    panel.classList.remove("wide");
    peekPanelFill("—");
  };
  const onEnd = (event) => {
    if (event.target !== panel) return;
    panel.removeEventListener("transitionend", onEnd);
    done();
  };
  panel.addEventListener("transitionend", onEnd);
  peekCloseTimer = window.setTimeout(done, 400);
}

function peekBadges(items) {
  return items
    .filter(Boolean)
    .map(([cls, text]) => `<span class="pill ${cls}">${esc(text)}</span>`)
    .join("");
}

function peekSection(title, inner) {
  return `<section class="peek-section"><h4 class="peek-section-title">${esc(
    title
  )}</h4>${inner}</section>`;
}

function peekMetaGrid(pairs) {
  const cells = pairs
    .map(
      ([label, value]) =>
        `<div class="peek-meta-item"><span class="peek-meta-label">${esc(
          label
        )}</span><span class="peek-meta-value">${esc(value)}</span></div>`
    )
    .join("");
  return `<div class="peek-meta-grid">${cells}</div>`;
}

function peekActionButtons(editing) {
  if (editing) {
    return (
      `<button class="btn" data-peek-save>${esc(t("peek.save"))}</button>` +
      `<button class="btn ghost" data-peek-cancel>${esc(t("peek.cancel"))}</button>`
    );
  }
  return (
    `<button class="btn" data-peek-edit>${esc(t("peek.edit"))}</button>` +
    `<button class="btn danger" data-peek-delete>${esc(t("peek.delete"))}</button>`
  );
}

function peekEditSection(value) {
  return peekSection(
    t("peek.editContent"),
    `<textarea class="peek-textarea" id="peek-edit-content">${esc(value)}</textarea>`
  );
}

function peekTagsText(tags) {
  return Array.isArray(tags) && tags.length ? tags.join("、") : "—";
}

function memoryStatusPill(status) {
  if (status === "active") return "on";
  if (status === "buffered" || status === "pending") return "warn";
  return "off";
}

function reRenderPeek() {
  const { type, item } = peekState;
  if (!item) return;
  if (type === "memory") renderMemoryPeek(item);
  else if (type === "journal") renderJournalPeek(item);
  else if (type === "weekly") renderWeeklyPeek(item);
  else if (type === "empathy") renderEmpathyPeek(item);
  else if (type === "empathy-config") renderEmpathyConfigPeek(item.config || {});
  else if (type === "graph-node") renderGraphNodePeek(item);
}

function memoryKindLabel(kind) {
  const key = `kind.${kind}`;
  const text = t(key);
  return text === key ? String(kind || "—") : text;
}

const MEMORY_STATUS_CHOICES = ["active", "buffered", "archived", "forgotten"];
const MEMORY_KIND_CHOICES = ["fact", "insight", "preference", "journal", "episode"];

/** 记忆编辑表单（参考 livingmemory 的结构化编辑：内容 + 属性 + 只读元信息）。 */
function memoryEditBody(item) {
  const statusOptions = MEMORY_STATUS_CHOICES.map(
    (value) =>
      `<option value="${value}"${item.status === value ? " selected" : ""}>${esc(
        t(`status.${value}`, value)
      )}</option>`
  ).join("");
  const kindOptions = MEMORY_KIND_CHOICES.map(
    (value) =>
      `<option value="${value}"${item.kind === value ? " selected" : ""}>${esc(
        memoryKindLabel(value)
      )}（${value}）</option>`
  ).join("");
  const importance = Number(item.importance || 0);
  const confidence = Number(item.confidence || 0);
  const tags = Array.isArray(item.tags) ? item.tags.join(", ") : "";
  return `
    <div class="peek-edit-bar">
      <span>${esc(t("peek.editMode"))} · #${esc(item.id)}</span>
      <span class="mono">${esc(item.scope || "")}</span>
    </div>
    ${peekSection(
      t("peek.content"),
      `<textarea class="peek-textarea" id="peek-edit-content" rows="8">${esc(item.content || "")}</textarea>
       <p class="peek-hint">${esc(t("peek.editMemoryHint"))}</p>`
    )}
    ${peekSection(
      t("peek.attributes"),
      `<div class="peek-form-grid">
        <label class="field"><span>${esc(t("peek.field.status"))}</span>
          <select id="peek-edit-status">${statusOptions}</select></label>
        <label class="field"><span>${esc(t("peek.field.kind"))}</span>
          <select id="peek-edit-kind">${kindOptions}</select></label>
        <label class="field peek-field-wide"><span>${esc(t("peek.field.importance"))}</span>
          <div class="peek-slider">
            <input type="range" id="peek-edit-importance" min="0" max="1" step="0.01" value="${importance}" />
            <span class="peek-slider-value" id="peek-edit-importance-value">${importance.toFixed(2)}</span>
          </div></label>
        <label class="field peek-field-wide"><span>${esc(t("peek.field.confidence"))}</span>
          <div class="peek-slider">
            <input type="range" id="peek-edit-confidence" min="0" max="1" step="0.01" value="${confidence}" />
            <span class="peek-slider-value" id="peek-edit-confidence-value">${confidence.toFixed(2)}</span>
          </div></label>
        <label class="field peek-field-wide"><span>${esc(t("peek.field.tags"))} · ${esc(
          t("peek.tagsHint")
        )}</span>
          <input type="text" id="peek-edit-tags" value="${esc(tags)}" /></label>
      </div>`
    )}
    ${peekSection(
      t("peek.metadata"),
      `<div class="peek-readonly">
        ${[
          [t("peek.field.source"), item.source],
          [t("peek.field.scope"), item.scope],
          [t("peek.field.senderId"), item.sender_id || "—"],
          [t("peek.field.senderName"), item.sender_name || "—"],
          [t("peek.field.createdAt"), fmtTime(item.created_at)],
          [t("peek.field.updatedAt"), item.updated_at ? fmtTime(item.updated_at) : "—"],
          [t("peek.field.accessCount"), item.access_count ?? 0],
          [t("peek.field.originUmo"), item.origin_umo || "—"],
        ]
          .map(
            ([label, value]) =>
              `<div class="peek-meta-item"><span class="peek-meta-label">${esc(
                label
              )}</span><span class="peek-meta-value">${esc(value)}</span></div>`
          )
          .join("")}
      </div>`
    )}`;
}

function renderMemoryPeek(item) {
  const editing = peekState.isEditing;
  const meta = peekMetaGrid([
    [t("peek.field.status"), t(`status.${item.status}`, item.status)],
    [t("peek.field.kind"), memoryKindLabel(item.kind)],
    [t("peek.field.source"), item.source],
    [t("peek.field.scope"), item.scope],
    [t("peek.field.importance"), num(item.importance)],
    [t("peek.field.confidence"), num(item.confidence)],
    [t("peek.field.accessCount"), String(item.access_count ?? 0)],
    [t("peek.field.createdAt"), fmtTime(item.created_at)],
    [t("peek.field.updatedAt"), item.updated_at ? fmtTime(item.updated_at) : "—"],
    [t("peek.field.lastAccessAt"), item.last_access_at ? fmtTime(item.last_access_at) : "—"],
    [t("peek.field.tags"), peekTagsText(item.tags)],
    // 身份三列是「跨会话识别用户」的依据，放在详情里便于核对归属
    [t("peek.field.senderId"), item.sender_id || "—"],
    [t("peek.field.senderName"), item.sender_name || "—"],
    [t("peek.field.originUmo"), item.origin_umo || "—"],
  ]);
  const overview =
    `<div class="peek-stat-row">
      <div class="peek-stat"><div class="label">${esc(t("peek.field.importance"))}</div><div class="value">${esc(
        num(item.importance)
      )}</div></div>
      <div class="peek-stat"><div class="label">${esc(t("peek.field.confidence"))}</div><div class="value">${esc(
        num(item.confidence)
      )}</div></div>
      <div class="peek-stat"><div class="label">${esc(t("peek.field.accessCount"))}</div><div class="value">${esc(
        item.access_count ?? 0
      )}</div></div>
    </div>`;
  peekPanelFill(tpl(t("peek.memoryTitle"), { id: item.id }), {
    badges: peekBadges([
      [memoryStatusPill(item.status), t(`status.${item.status}`, item.status)],
      ["info", memoryKindLabel(item.kind)],
      ["off", tpl(t("peek.importance"), { value: num(item.importance) })],
    ]),
    actions: peekActionButtons(editing),
    body: editing
      ? memoryEditBody(item)
      : overview +
        peekSection(t("peek.content"), `<pre class="peek-content">${esc(item.content)}</pre>`) +
        peekSection(t("peek.metadata"), meta),
  });
  if (editing) bindMemoryEditPreview();
}

function bindMemoryEditPreview() {
  [
    ["peek-edit-importance", "peek-edit-importance-value"],
    ["peek-edit-confidence", "peek-edit-confidence-value"],
  ].forEach(([sliderId, valueId]) => {
    const slider = $(sliderId);
    const value = $(valueId);
    if (!slider || !value) return;
    const sync = () => {
      value.textContent = Number(slider.value).toFixed(2);
    };
    slider.addEventListener("input", sync);
    sync();
  });
}

function renderEvolutionPeek(item) {
  const kindText =
    item.kind === "milestone" ? "里程碑" : item.label || item.kind || "事件";
  const deltas = Object.entries(item.delta_labels || {});
  const meta = peekMetaGrid([
    [t("peek.evolution.experience"), item.experience || "—"],
    [t("peek.field.kind"), kindText],
    [t("peek.field.createdAt"), fmtTime(item.created_at)],
    [t("peek.field.confidence"), num(item.confidence)],
  ]);
  const drift = deltas.length
    ? `<div class="peek-stat-row">${deltas
        .map(
          ([axis, value]) =>
            `<div class="peek-stat"><div class="label">${esc(axis)}</div><div class="value">${esc(
              signed(value)
            )}</div></div>`
        )
        .join("")}</div>`
    : `<p class="muted">${esc(t("peek.evolution.noDeltas"))}</p>`;
  peekPanelFill(tpl(t("peek.evolutionTitle"), { id: item.id }), {
    badges: peekBadges([
      [item.kind === "milestone" ? "warn" : "info", kindText],
      ["off", item.experience || "shift"],
      ["off", tpl(t("peek.evolution.confidence"), { value: num(item.confidence) })],
    ]),
    body:
      meta +
      peekSection(t("peek.evolution.deltas"), drift) +
      peekSection(t("peek.content"), `<pre class="peek-content">${esc(item.summary || "—")}</pre>`),
  });
}

function journalEditBody(entry) {
  const type = JOURNAL_TYPES.includes(entry.type) ? entry.type : JOURNAL_TYPES[0];
  const tagsText = Array.isArray(entry.tags) ? entry.tags.join(", ") : String(entry.tags ?? "");
  return `
    <div class="peek-edit-bar">
      <span>${esc(t("peek.editMode"))} · #${esc(entry.id)}</span>
      <span class="mono">${esc(entry.scope || "")}</span>
    </div>
    ${peekSection(
      t("peek.basics"),
      `<div class="peek-form-grid">
        <label class="field"><span>${esc(t("journals.type"))}</span>
          <select id="peek-jr-type">${JOURNAL_TYPES.map(
            (value) =>
              `<option value="${value}"${value === type ? " selected" : ""}>${esc(
                journalTypeLabel(value)
              )}</option>`
          ).join("")}</select></label>
        <label class="field"><span>${esc(t("journals.emotion"))}</span>
          <select id="peek-jr-emotion">
            <option value="">—</option>
            ${[1, 2, 3, 4, 5]
              .map(
                (value) =>
                  `<option value="${value}"${
                    String(entry.emotion || "") === String(value) ? " selected" : ""
                  }>${value}</option>`
              )
              .join("")}
          </select></label>
        <label class="field peek-field-wide"><span>${esc(t("journals.titleField"))}</span>
          <input type="text" id="peek-jr-title" value="${esc(entry.title || "")}"
            placeholder="${esc(t("journals.titleHint"))}" /></label>
        <label class="field peek-field-wide"><span>${esc(t("journals.tags"))}</span>
          <input type="text" id="peek-jr-tags" value="${esc(tagsText)}" /></label>
      </div>`
    )}
    ${peekSection(
      t("peek.content"),
      `<textarea class="peek-textarea" id="peek-edit-content" rows="9">${esc(
        entry.content || ""
      )}</textarea>
       <p class="peek-hint">${esc(t("peek.editJournalHint"))}</p>`
    )}
    ${peekSection(
      t("peek.metadata"),
      `<div class="peek-readonly">
        <div class="peek-meta-item"><span class="peek-meta-label">${esc(
          t("peek.field.scope")
        )}</span><span class="peek-meta-value">${esc(entry.scope || "—")}</span></div>
        <div class="peek-meta-item"><span class="peek-meta-label">${esc(
          t("peek.field.createdAt")
        )}</span><span class="peek-meta-value">${esc(fmtTime(entry.created_at))}</span></div>
      </div>
      <p class="peek-hint">${esc(t("peek.scopeLocked"))}</p>`
    )}`;
}

function renderJournalPeek(entry) {
  const editing = peekState.isEditing;
  const meta = peekMetaGrid([
    [t("peek.field.title"), entry.title || t("peek.untitled")],
    [t("peek.field.kind"), journalTypeLabel(entry.type)],
    [t("peek.field.emotion"), entry.emotion ? String(entry.emotion) : "—"],
    [t("peek.field.scope"), entry.scope || "—"],
    [t("peek.field.tags"), peekTagsText(entry.tags)],
    [t("peek.field.createdAt"), fmtTime(entry.created_at)],
  ]);
  peekPanelFill(tpl(t("peek.journalTitle"), { id: entry.id }), {
    badges: peekBadges([
      [`jt-${entry.type || "weekly"}`, journalTypeLabel(entry.type)],
      entry.emotion ? ["info", tpl(t("peek.emotion"), { value: entry.emotion })] : null,
    ]),
    actions: peekActionButtons(editing),
    body: editing
      ? journalEditBody(entry)
      : peekSection(
          t("peek.field.title"),
          `<pre class="peek-content">${esc(entry.title || t("peek.untitled"))}</pre>`
        ) +
        peekSection(
          t("peek.content"),
          `<pre class="peek-content">${esc(entry.content || t("peek.empty"))}</pre>`
        ) +
        peekSection(t("peek.metadata"), meta),
  });
}

function renderWeeklyPeek(item) {
  const editing = peekState.isEditing;
  const meta = peekMetaGrid([
    [t("peek.field.importance"), num(item.importance)],
    [t("peek.field.kind"), item.kind || "insight"],
    [t("peek.field.scope"), item.scope],
    [t("peek.field.createdAt"), fmtTime(item.created_at)],
  ]);
  peekPanelFill(tpl(t("peek.weeklyTitle"), { id: item.id }), {
    badges: peekBadges([
      ["weekly-type", t("nav.weeklies")],
      ["off", tpl(t("peek.importance"), { value: num(item.importance) })],
    ]),
    actions: peekActionButtons(editing),
    body: editing
      ? peekEditSection(item.content)
      : peekSection(t("peek.content"), `<pre class="peek-content">${esc(item.content)}</pre>`) +
        peekSection(t("peek.metadata"), meta),
  });
}

/* --------------------- 共情事件详情 / 管线设置侧滑 --------------------- */

const empathyState = { items: [], config: {} };

function empathyStagesText(item) {
  const stages = Array.isArray(item.stages) ? item.stages : [];
  const map = {
    identify: t("peek.stageIdentify"),
    understand: t("peek.stageUnderstand"),
    empathize: t("peek.stageEmpathize"),
  };
  return stages.map((stage) => map[stage] || stage).join(" · ") || "—";
}

function renderEmpathyPeek(item) {
  const intense = Number(item.intensity || 0);
  peekPanelFill(tpl(t("peek.empathyTitle"), { id: item.id }), {
    badges: peekBadges([
      [["开心", "感激", "喜悦"].includes(item.emotion) ? "on" : "warn", item.emotion || "—"],
      ["info", tpl(t("peek.intensity"), {}) + " " + intense.toFixed(2)],
      ["off", (item.sender_name || item.sender_id || "—")],
    ]),
    actions: "",
    body:
      `<div class="peek-stat-row">
        <div class="peek-stat"><div class="label">${esc(t("peek.field.emotion"))}</div><div class="value">${esc(
          item.emotion || "—"
        )}</div></div>
        <div class="peek-stat"><div class="label">${esc(t("peek.intensity"))}</div><div class="value">${esc(
          intense.toFixed(2)
        )}</div></div>
        <div class="peek-stat"><div class="label">${esc(t("peek.stages"))}</div><div class="value" style="font-size:13px">${esc(
          empathyStagesText(item)
        )}</div></div>
      </div>` +
      peekSection(
        t("peek.guidance"),
        `<pre class="peek-content">${esc(item.guidance || t("peek.empty"))}</pre>`
      ) +
      peekSection(
        t("peek.causes"),
        (item.causes || []).length
          ? `<div class="peek-neighbor-list">${item.causes
              .map((cause) => `<span class="peek-neighbor">${esc(cause)}</span>`)
              .join("")}</div>`
          : `<span class="muted">—</span>`
      ) +
      peekSection(
        t("peek.metadata"),
        `<div class="peek-readonly">
          <div class="peek-meta-item"><span class="peek-meta-label">${esc(
            t("peek.field.senderName")
          )}</span><span class="peek-meta-value">${esc(item.sender_name || "—")}</span></div>
          <div class="peek-meta-item"><span class="peek-meta-label">${esc(
            t("peek.field.senderId")
          )}</span><span class="peek-meta-value">${esc(item.sender_id || "—")}</span></div>
          <div class="peek-meta-item"><span class="peek-meta-label">${esc(
            t("peek.umo")
          )}</span><span class="peek-meta-value">${esc(item.umo || "—")}</span></div>
          <div class="peek-meta-item"><span class="peek-meta-label">${esc(
            t("peek.field.createdAt")
          )}</span><span class="peek-meta-value">${esc(fmtTime(item.created_at))}</span></div>
        </div>`
      ),
  });
}

function openEmpathyDetail(id) {
  const item = (empathyState.items || []).find((entry) => String(entry.id) === String(id));
  if (!item) {
    toast(t("peek.gone"), "warn");
    return;
  }
  peekState.type = "empathy";
  peekState.item = item;
  peekState.isEditing = false;
  renderEmpathyPeek(item);
  openPeekPanel(false);
}

function empathyConfigBody(config) {
  const temperature = Math.round(Number(config.temperature ?? 0.55) * 100);
  const minIntensity = Math.round(Number(config.min_intensity ?? 0.35) * 100);
  const stages = [
    ["stage_identify", t("peek.stageIdentify"), "empathy.stage_identify"],
    ["stage_understand", t("peek.stageUnderstand"), "empathy.stage_understand"],
    ["stage_empathize", t("peek.stageEmpathize"), "empathy.stage_empathize"],
  ];
  return `
    <div class="peek-edit-bar">
      <span>${esc(t("peek.editMode"))}</span>
      <span class="mono">empathy</span>
    </div>
    ${peekSection(
      t("peek.stages"),
      `<div class="peek-stage-list">${stages
        .map(
          ([field, label, key]) => `
          <div class="peek-stage-row">
            <div>
              <div class="name">${esc(label)}</div>
              <div class="desc">${esc(key)}</div>
            </div>
            <label class="switch"><input type="checkbox" data-empathy-field="${esc(field)}" ${
            config[field] ? "checked" : ""
          } /><span class="track"></span><span class="thumb"></span></label>
          </div>`
        )
        .join("")}</div>`
    )}
    ${peekSection(
      t("peek.temperature"),
      `<div class="peek-slider">
        <input type="range" id="peek-empathy-temperature" min="0" max="100" step="1" value="${temperature}" />
        <span class="peek-slider-value" id="peek-empathy-temperature-value">${(temperature / 100).toFixed(2)}</span>
      </div>
      <p class="peek-hint">低 = 克制理性，高 = 温暖陪伴。</p>`
    )}
    ${peekSection(
      t("peek.minIntensity"),
      `<div class="peek-slider">
        <input type="range" id="peek-empathy-min" min="0" max="100" step="1" value="${minIntensity}" />
        <span class="peek-slider-value" id="peek-empathy-min-value">${(minIntensity / 100).toFixed(2)}</span>
      </div>
      <p class="peek-hint">低于门槛的情绪只留痕、不注入语气指引。</p>`
    )}
    ${peekSection(
      t("peek.maxChars"),
      `<input type="number" id="peek-empathy-maxchars" min="80" max="1200" step="10"
        value="${esc(config.max_injected_chars ?? 300)}" />
       <p class="peek-hint">${esc(t("peek.empathySettingsHint"))}</p>`
    )}`;
}

function renderEmpathyConfigPeek(config) {
  peekPanelFill(t("peek.empathySettings"), {
    badges: peekBadges([
      ["info", config.enabled ? t("features.switchOn") : t("features.switchOff")],
      ["off", `${num(config.temperature ?? 0.55, 2)}`],
    ]),
    actions: peekActionButtons(true),
    body: empathyConfigBody(config || {}),
  });
  const bind = (sliderId, valueId) => {
    const slider = $(sliderId);
    const value = $(valueId);
    if (!slider || !value) return;
    const sync = () => {
      value.textContent = (Number(slider.value) / 100).toFixed(2);
    };
    slider.addEventListener("input", sync);
    sync();
  };
  bind("peek-empathy-temperature", "peek-empathy-temperature-value");
  bind("peek-empathy-min", "peek-empathy-min-value");
}

function openEmpathySettings() {
  peekState.type = "empathy-config";
  peekState.item = { config: empathyState.config || {} };
  peekState.isEditing = true;
  renderEmpathyConfigPeek(peekState.item.config);
  openPeekPanel(true);
}

async function peekSaveEmpathy(button) {
  const item = peekState.item;
  if (!item || peekState.type !== "empathy-config") return;
  const stageValues = {};
  document.querySelectorAll("[data-empathy-field]").forEach((input) => {
    stageValues[input.dataset.empathyField] = input.checked;
  });
  const payload = {
    ...stageValues,
    temperature: Number(($("peek-empathy-temperature") || {}).value || 55) / 100,
    min_intensity: Number(($("peek-empathy-min") || {}).value || 35) / 100,
    max_injected_chars: Number(($("peek-empathy-maxchars") || {}).value || 300),
  };
  if (button) button.disabled = true;
  try {
    const result = await apiPost("empathy/config", payload);
    toast(result.message || t("empathy.saved"), "ok");
    closePeekPanel();
    await loadEmpathy();
  } catch (error) {
    toast(error.message || String(error), "err");
  } finally {
    if (button) button.disabled = false;
  }
}

/** 列表刷新后同步抽屉：同一条记录换成新数据，列表里已经没有了就直接关掉。 */
function syncPeekAfterReload(type, items) {
  if (peekState.type !== type || $("peek-panel").hidden || !peekState.item) return;
  const updated = (items || []).find((item) => String(item.id) === String(peekState.item.id));
  if (!updated) {
    closePeekPanel();
    return;
  }
  peekState.item = updated;
  reRenderPeek();
}

async function openMemoryDetail(id) {
  try {
    const item = await apiGet("memory", { id });
    peekState.type = "memory";
    peekState.item = item;
    peekState.isEditing = false;
    renderMemoryPeek(item);
    openPeekPanel(true);
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

function openJournalDetail(id) {
  const entry = (state.journalsItems || []).find((item) => String(item.id) === String(id));
  if (!entry) {
    toast(t("peek.gone"), "warn");
    return;
  }
  peekState.type = "journal";
  peekState.item = entry;
  peekState.isEditing = false;
  renderJournalPeek(entry);
  openPeekPanel(true);
}

function openWeeklyDetail(id) {
  const entry = (state.weekliesItems || []).find((item) => String(item.id) === String(id));
  if (!entry) {
    toast(t("peek.gone"), "warn");
    return;
  }
  peekState.type = "weekly";
  peekState.item = entry;
  peekState.isEditing = false;
  renderWeeklyPeek(entry);
  openPeekPanel();
}

/** 抽屉内的「编辑」：记忆 / 现实桥 / 每周总结统一切换成结构化侧滑编辑。 */
function peekStartEdit() {
  if (!peekState.item) return;
  peekState.isEditing = true;
  reRenderPeek();
  const box = $("peek-edit-content");
  if (box) box.focus();
}

function peekCancelEdit() {
  // 共情设置没有「详情态」可回退，取消即关闭面板
  if (peekState.type === "empathy-config") {
    closePeekPanel();
    return;
  }
  peekState.isEditing = false;
  reRenderPeek();
}

async function peekSaveContent(button) {
  const { type, item } = peekState;
  if (!item) return;
  if (type === "empathy-config") {
    return peekSaveEmpathy(button);
  }
  const box = $("peek-edit-content");
  if (!box) return;
  const content = box.value.trim();
  if (!content) {
    toast(t("peek.needContent"), "warn");
    box.focus();
    return;
  }
  if (button) button.disabled = true;
  try {
    if (type === "weekly") {
      const result = await apiPost("weeklies/update", { id: Number(item.id), content });
      toast(result.message || t("peek.saved"), "ok");
      item.content = content;
      peekState.isEditing = false;
      renderWeeklyPeek(item);
      loadWeeklies();
      return;
    }
    if (type === "journal") {
      const payload = {
        id: Number(item.id),
        content,
        entry_type: $("peek-jr-type") ? $("peek-jr-type").value : item.type,
        title: $("peek-jr-title") ? $("peek-jr-title").value : item.title,
        tags: $("peek-jr-tags") ? splitList($("peek-jr-tags").value) : item.tags,
        emotion:
          $("peek-jr-emotion") && $("peek-jr-emotion").value !== ""
            ? Number($("peek-jr-emotion").value)
            : null,
      };
      const result = await apiPost("journals/update", payload);
      toast(result.message || t("peek.saved"), "ok");
      peekState.isEditing = false;
      await loadJournals();
      // 列表刷新会通过 syncPeekAfterReload 换新数据；找不到时回退到本地更新
      if (peekState.item === item) {
        Object.assign(item, {
          content,
          type: payload.entry_type,
          title: payload.title,
          tags: payload.tags,
          emotion: payload.emotion,
        });
        renderJournalPeek(item);
      }
      return;
    }
    // 记忆：内容 + 属性一次性提交（后端会重建索引）
    const payload = {
      id: Number(item.id),
      content,
      status: $("peek-edit-status") ? $("peek-edit-status").value : undefined,
      kind: $("peek-edit-kind") ? $("peek-edit-kind").value : undefined,
      importance: $("peek-edit-importance")
        ? Number($("peek-edit-importance").value)
        : undefined,
      confidence: $("peek-edit-confidence")
        ? Number($("peek-edit-confidence").value)
        : undefined,
      tags: $("peek-edit-tags") ? splitList($("peek-edit-tags").value) : undefined,
    };
    const result = await apiPost("memories/update", payload);
    toast(result.message || t("peek.saved"), "ok");
    peekState.isEditing = false;
    await openMemoryDetail(item.id);
    loadMemories();
  } catch (error) {
    toast(error.message || String(error), "err");
  } finally {
    if (button) button.disabled = false;
  }
}

function peekDelete() {
  const { type, item } = peekState;
  if (!item) return;
  const endpoints = { weekly: "weeklies/delete", journal: "journals/delete", memory: "memories/delete" };
  const labelKeys = {
    weekly: "peek.weeklyTitle",
    journal: "peek.journalTitle",
    memory: "peek.memoryTitle",
  };
  const endpoint = endpoints[type] || endpoints.memory;
  const labelKey = labelKeys[type] || labelKeys.memory;
  confirmRequest(t("peek.delete"), tpl(t(labelKey), { id: item.id }), async () => {
    const result = await apiPost(endpoint, { id: Number(item.id) });
    toast(result.message || t("peek.deleted"), "ok");
    closePeekPanel();
    if (type === "weekly") loadWeeklies();
    else if (type === "journal") {
      resetJournalSelection();
      loadJournals();
    } else loadMemories();
  });
}

/* ---------------------------------------------------------------------- */
/* 章节：图谱                                                              */
/* ---------------------------------------------------------------------- */

const GRAPH_COLORS = {
  person: "#2f9fb0",
  place: "#3aa86b",
  org: "#d99a3c",
  event: "#e05a5a",
  concept: "#8a7fd4",
  thing: "#4fb3c9",
  topic: "#78a94b",
  summary: "#df6d62",
};

/** 社群轮廓配色：与节点类型色分开，避免「线是类型还是社群」的误读。 */
const GRAPH_COMMUNITY_COLORS = [
  "#78a94b",
  "#2a9e96",
  "#df6d62",
  "#c58c2a",
  "#74868a",
  "#6684b8",
  "#b07cc6",
  "#3f9b8f",
];

function hexToRgba(hex, alpha) {
  const value = String(hex || "").replace("#", "");
  if (!/^[0-9a-fA-F]{6}$/.test(value)) return `rgba(120,119,116,${alpha})`;
  const number = parseInt(value, 16);
  return `rgba(${(number >> 16) & 255},${(number >> 8) & 255},${number & 255},${alpha})`;
}

const graphState = {
  data: null,
  positions: new Map(), // 力导向散点世界坐标（0,0 为中心），同数据确定性生成
  view: { scale: 1, offsetX: 0, offsetY: 0 },
  size: { width: 0, height: 0 },
  activeId: null,
  hoverId: null,
  neighbors: new Set(),
  communities: new Map(),
  drag: { active: false, x: 0, y: 0, moved: false },
  layer: "tkg",
  userAdjusted: false, // 用户手动缩放/平移过：尺寸变化时保留视图，不再自动拟合
};

/**
 * 社群轮廓分组（空间 k-means）。
 *
 * 为什么不直接跑标签传播：知识图谱常有跨话题的枢纽边，标签传播很容易把整张图
 * 收敛成「1 个社群」，椭圆退化成一个大包围盒。这里按力导向布局后的空间位置分组，
 * 保证轮廓确实圈住一群视觉上相邻的实体；确定性初始化 + 固定迭代，刷新不抖动。
 */
function computeGraphCommunities(nodes, edges) {
  const list = (nodes || []).filter((node) => node && node.id != null);
  const result = new Map();
  if (!list.length) return result;
  const points = list
    .map((node) => {
      const pos = graphState.positions.get(String(node.id));
      if (!pos) return null;
      return {
        id: String(node.id),
        x: pos.x,
        y: pos.y,
        degree: Number(node.degree || 0),
      };
    })
    .filter(Boolean);
  if (points.length !== list.length) {
    // 布局尚未生成（首次调用）时先全部归入 0，下一帧布局完成会重算
    list.forEach((node) => result.set(String(node.id), 0));
    return result;
  }
  const clusterCount = Math.max(1, Math.min(6, Math.round(points.length / 8)));
  if (clusterCount <= 1) {
    points.forEach((point) => result.set(point.id, 0));
    return result;
  }

  const cx = points.reduce((sum, point) => sum + point.x, 0) / points.length;
  const cy = points.reduce((sum, point) => sum + point.y, 0) / points.length;
  // 最远点采样：确定性、覆盖均匀（k-means++ 的简化版）
  const seeds = [];
  let first = points.reduce((best, point) =>
    Math.hypot(point.x - cx, point.y - cy) < Math.hypot(best.x - cx, best.y - cy) ? point : best
  );
  seeds.push({ x: first.x, y: first.y });
  while (seeds.length < clusterCount) {
    let candidate = points[0];
    let bestDistance = -1;
    for (const point of points) {
      const nearest = Math.min(
        ...seeds.map((seed) => Math.hypot(point.x - seed.x, point.y - seed.y))
      );
      if (nearest > bestDistance) {
        bestDistance = nearest;
        candidate = point;
      }
    }
    seeds.push({ x: candidate.x, y: candidate.y });
  }

  const assignment = new Map();
  for (let round = 0; round < 18; round += 1) {
    let changed = false;
    points.forEach((point) => {
      let best = 0;
      let bestDistance = Infinity;
      seeds.forEach((seed, index) => {
        const distance = (point.x - seed.x) ** 2 + (point.y - seed.y) ** 2;
        if (distance < bestDistance) {
          bestDistance = distance;
          best = index;
        }
      });
      if (assignment.get(point.id) !== best) {
        assignment.set(point.id, best);
        changed = true;
      }
    });
    if (!changed) break;
    const sums = seeds.map(() => ({ x: 0, y: 0, count: 0 }));
    points.forEach((point) => {
      const index = assignment.get(point.id) || 0;
      sums[index].x += point.x;
      sums[index].y += point.y;
      sums[index].count += 1;
    });
    sums.forEach((sum, index) => {
      if (sum.count) {
        seeds[index].x = sum.x / sum.count;
        seeds[index].y = sum.y / sum.count;
      }
    });
  }

  // 按簇大小重排编号（C/01 永远是最大簇），颜色分配稳定
  const sizes = new Map();
  points.forEach((point) => {
    const index = assignment.get(point.id) || 0;
    sizes.set(index, (sizes.get(index) || 0) + 1);
  });
  const rank = new Map(
    [...sizes.entries()]
      .sort((a, b) => b[1] - a[1] || a[0] - b[0])
      .map(([index], order) => [index, order])
  );
  points.forEach((point) => {
    result.set(point.id, rank.get(assignment.get(point.id) || 0) ?? 0);
  });
  return result;
}

function graphFont() {
  return 'system-ui, -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif';
}

function graphColor(type) {
  return GRAPH_COLORS[String(type || "").toLowerCase()] || "#8b949e";
}

function graphThemeColor(name, fallback) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

/** 确定性伪随机（mulberry32）：同一份数据永远得到同一张布局，刷新不抖动。 */
function graphRand(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * 力导向散点布局（替代旧环形布局）。
 *
 * 环形布局把任何结构都画成一个圈——社群、枢纽、连通性全部不可见；
 * 散点布局用「全对斥力 + 边弹簧 + 向心力」让自然社团浮现，
 * 孤立节点外环补位不挡主体。迭代数随规模自适应，全程同步有界
 * （300 节点约数百毫秒），确定性种子保证刷新不重排。
 */
function computeScatterLayout(nodes, edges) {
  const list = (nodes || []).filter((node) => node && node.id != null);
  const positions = new Map();
  if (!list.length) {
    graphState.positions = positions;
    return positions;
  }
  const rand = graphRand(0x5eed1234);
  const ids = [];
  for (const node of list) {
    const key = String(node.id);
    const angle = rand() * Math.PI * 2;
    const r = Math.sqrt(rand()) * 90 + 8;
    positions.set(key, { x: Math.cos(angle) * r, y: Math.sin(angle) * r, vx: 0, vy: 0 });
    ids.push(key);
  }

  const degree = new Map();
  const adjacency = new Map();
  for (const edge of edges || []) {
    const a = String(edge.src_entity_id);
    const b = String(edge.dst_entity_id);
    if (!positions.has(a) || !positions.has(b) || a === b) continue;
    degree.set(a, (degree.get(a) || 0) + 1);
    degree.set(b, (degree.get(b) || 0) + 1);
    if (!adjacency.has(a)) adjacency.set(a, []);
    if (!adjacency.has(b)) adjacency.set(b, []);
    const w = Math.max(0.2, Number(edge.weight) || 0.5);
    adjacency.get(a).push({ id: b, w });
    adjacency.get(b).push({ id: a, w });
  }

  const iterations = ids.length > 140 ? 260 : 340;
  for (let step = 0; step < iterations; step += 1) {
    const alpha = 1 - step / iterations;
    // 斥力：全对（上限 300 节点可接受），高度数节点占据更大空间
    for (let i = 0; i < ids.length; i += 1) {
      const pa = positions.get(ids[i]);
      const da = degree.get(ids[i]) || 0;
      for (let j = i + 1; j < ids.length; j += 1) {
        const pb = positions.get(ids[j]);
        const db = degree.get(ids[j]) || 0;
        let dx = pa.x - pb.x;
        let dy = pa.y - pb.y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 1e-6) {
          dx = (rand() - 0.5) * 0.6;
          dy = (rand() - 0.5) * 0.6;
          d2 = dx * dx + dy * dy;
        }
        const d = Math.sqrt(d2);
        const repel = ((1500 + 70 * (da + db)) / d2) * alpha;
        pa.vx += (dx / d) * repel;
        pa.vy += (dy / d) * repel;
        pb.vx -= (dx / d) * repel;
        pb.vy -= (dy / d) * repel;
      }
    }
    // 弹簧：沿边吸引，目标距离随两端度数松弛；权重高的边拉得更紧
    for (const [id, links] of adjacency) {
      const pa = positions.get(id);
      for (const link of links) {
        if (link.id < id) continue; // 每条边只计一次
        const pb = positions.get(link.id);
        const dx = pb.x - pa.x;
        const dy = pb.y - pa.y;
        const d = Math.hypot(dx, dy) || 0.01;
        const desired = 46 + 14 * ((degree.get(id) || 0) + (degree.get(link.id) || 0));
        const force = (d - desired) * 0.06 * (0.5 + link.w) * alpha;
        const fx = (dx / d) * force;
        const fy = (dy / d) * force;
        pa.vx += fx;
        pa.vy += fy;
        pb.vx -= fx;
        pb.vy -= fy;
      }
    }
    // 向心力 + 阻尼 + 位置积分（单步位移设上限，防炸）
    for (const id of ids) {
      const p = positions.get(id);
      p.vx -= p.x * 0.012 * alpha;
      p.vy -= p.y * 0.012 * alpha;
      p.vx *= 0.82;
      p.vy *= 0.82;
      p.x += Math.max(-40, Math.min(40, p.vx));
      p.y += Math.max(-40, Math.min(40, p.vy));
    }
  }

  // 孤立节点外环补位：不参与主社团，沿外圈均匀落座
  const connectedSet = new Set(ids.filter((id) => (degree.get(id) || 0) > 0));
  const orphans = ids.filter((id) => !connectedSet.has(id)).sort();
  if (orphans.length) {
    let maxR = 0;
    for (const id of connectedSet) {
      const p = positions.get(id);
      maxR = Math.max(maxR, Math.hypot(p.x, p.y));
    }
    const ring = Math.max(maxR * 1.25, 130);
    orphans.forEach((id, index) => {
      const angle = (Math.PI * 2 * index) / orphans.length;
      const p = positions.get(id);
      p.x = Math.cos(angle) * ring;
      p.y = Math.sin(angle) * ring;
    });
  }
  graphState.positions = positions;
  return positions;
}

/**
 * 首屏自适应：整张图缩放平移到画布中央（留出标签空间）。
 * 自行测量舞台尺寸——不能依赖 ``graphState.size``（那是由 drawGraph 写入的，
 * 首次 loadGraph 时还是 {0,0}，会让首帧跳过自适应、与第二帧视图不一致）。
 */
function fitGraphToStage() {
  const canvas = $("gp-canvas");
  const stage = canvas ? canvas.parentElement : null;
  if (!stage || graphState.positions.size === 0) return;
  const rect = stage.getBoundingClientRect();
  const width = Math.max(1, Math.round(rect.width));
  const height = Math.max(1, Math.round(rect.height));
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const p of graphState.positions.values()) {
    minX = Math.min(minX, p.x);
    maxX = Math.max(maxX, p.x);
    minY = Math.min(minY, p.y);
    maxY = Math.max(maxY, p.y);
  }
  const pad = 64;
  const bw = Math.max(1, maxX - minX);
  const bh = Math.max(1, maxY - minY);
  const scale = Math.min(
    2.2,
    Math.max(0.2, Math.min((width - pad * 2) / bw, (height - pad * 2) / bh))
  );
  graphState.view = {
    scale,
    offsetX: width / 2 - ((minX + maxX) / 2) * scale,
    offsetY: height / 2 - ((minY + maxY) / 2) * scale,
  };
}

function graphNodeRadius(node) {
  const degree = Number(node.degree || 0);
  const mentions = Number(node.mentions || 0);
  const weight = Number(node.weight || 0);
  return 4.2 + Math.min(8.5, degree * 0.85 + mentions * 0.12 + weight * 1.2);
}

function graphNodeScreen(node) {
  const p = graphState.positions.get(String(node.id));
  const { scale, offsetX, offsetY } = graphState.view;
  return {
    x: (p ? p.x : 0) * scale + offsetX,
    y: (p ? p.y : 0) * scale + offsetY,
    radius: graphNodeRadius(node) * (0.75 + 0.25 * Math.min(1.5, scale)),
  };
}

function graphNodeLabel(node) {
  return String(node.label || node.name || node.canonical_name || `#${node.id}`);
}

function truncateLabel(text, limit = 8) {
  const value = String(text || "");
  return value.length > limit ? `${value.slice(0, limit)}…` : value;
}

/** 关系时间线配色（与图例一一对应）：近 7 天 / 30 天内 / 更早；无时间戳用中性灰。 */
const GRAPH_RECENCY = {
  recent: { var: "--red", alpha: 0.8 },
  normal: { var: "--info", alpha: 0.65 },
  stale: { var: "--text-faint", alpha: 0.75 },
  flat: { var: "--graph-edge-flat", alpha: 1 },
};

function graphEdgeRecency(edge, now) {
  const from = Number(edge.valid_from || 0);
  if (!from) return "flat";
  if (now - from <= 7 * 86400) return "recent";
  if (now - from <= 30 * 86400) return "normal";
  return "stale";
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

/**
 * 标签：参考 livingmemory 的「密实但不打架」观感——不画一个个标签框，
 * 而是给文字本身描一圈背景色描边；按「焦点 > 邻居 > 悬停 > 高度数」
 * 优先级争夺屏幕单元格，避免文字互相覆盖。
 */
function drawGraphLabels(ctx, nodes, style) {
  const { width, height, labelBg, textColor, focus, scale } = style;
  if (scale < 0.3) return;
  const font = scale < 0.8 ? 10 : 11;
  const labelFont = `${font}px ${graphFont()}`;
  const cellW = 68;
  const cellH = 20;
  const occupied = new Set();
  const priorityOf = (node, key) => {
    if (key === focus || key === graphState.hoverId) return 4;
    if (graphState.neighbors.has(key)) return 3;
    if (Number(node.degree || 0) >= 4) return 2;
    return 1;
  };
  const candidates = [];
  ctx.font = labelFont;
  for (const node of nodes) {
    const key = String(node.id);
    const priority = priorityOf(node, key);
    // 低缩放时只保留焦点 / 邻居 / 高度数节点，避免一屏糊字
    if (scale < 0.55 && priority < 3 && Number(node.degree || 0) < 4) continue;
    if (scale < 0.85 && priority < 2) continue;
    const pos = graphNodeScreen(node);
    const text = truncateLabel(graphNodeLabel(node), 22);
    if (!text) continue;
    const bw = ctx.measureText(text).width;
    const bh = font + 4;
    let bx = pos.x + pos.radius + 6;
    if (bx + bw > width - 6) bx = pos.x - pos.radius - 6 - bw;
    const by = pos.y - bh / 2;
    candidates.push({ text, bx, by, bw, bh, key, priority });
  }
  candidates.sort((a, b) => b.priority - a.priority || (a.key < b.key ? -1 : 1));
  const plans = [];
  for (const cand of candidates) {
    let free = true;
    const x0 = Math.floor(cand.bx / cellW);
    const x1 = Math.floor((cand.bx + cand.bw) / cellW);
    const y0 = Math.floor(Math.max(0, cand.by) / cellH);
    const y1 = Math.floor(Math.min(height, cand.by + cand.bh) / cellH);
    for (let cx = x0; cx <= x1 && free; cx += 1) {
      for (let cy = y0; cy <= y1 && free; cy += 1) {
        if (occupied.has(`${cx},${cy}`)) free = false;
      }
    }
    if (!free) continue;
    for (let cx = x0; cx <= x1; cx += 1) {
      for (let cy = y0; cy <= y1; cy += 1) occupied.add(`${cx},${cy}`);
    }
    plans.push(cand);
  }
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.font = labelFont;
  for (const plan of plans) {
    const faded = focus && !graphState.neighbors.has(plan.key) && plan.key !== focus;
    const y = Math.max(8, Math.min(height - 8, plan.by + plan.bh / 2));
    ctx.globalAlpha = faded ? 0.22 : 1;
    ctx.lineWidth = 3.2;
    ctx.strokeStyle = labelBg;
    ctx.lineJoin = "round";
    ctx.strokeText(plan.text, plan.bx, y);
    ctx.fillStyle = textColor;
    ctx.fillText(plan.text, plan.bx, y);
  }
  ctx.globalAlpha = 1;
}

/** 边的弯曲方向与幅度：由边标识确定，刷新不抖动；避免全部直线像蜘蛛网。 */
function graphEdgeCurve(edge, a, b) {
  const key = String(
    edge.id != null ? edge.id : `${edge.src_entity_id}-${edge.dst_entity_id}-${edge.relation || ""}`
  );
  let seed = 0;
  for (let i = 0; i < key.length; i += 1) seed = (seed * 31 + key.charCodeAt(i)) >>> 0;
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const distance = Math.hypot(dx, dy) || 1;
  const bend = (seed % 2 === 0 ? 1 : -1) * (0.045 + (seed % 5) * 0.012) * distance;
  return {
    cx: (a.x + b.x) / 2 - (dy / distance) * bend,
    cy: (a.y + b.y) / 2 + (dx / distance) * bend,
    distance,
  };
}

/** 原生 Canvas 2D 渲染：点阵 + 主网格背景、社群轮廓、弯曲关系边、光晕节点与描边标签。 */
function drawGraph(data) {
  const canvas = $("gp-canvas");
  const stage = canvas ? canvas.parentElement : null;
  if (!canvas || !stage) return;
  const rect = stage.getBoundingClientRect();
  const width = Math.max(1, Math.round(rect.width));
  const height = Math.max(1, Math.round(rect.height));
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  graphState.size = { width, height };

  const dim = graphThemeColor("--text-dim", "#98a1b0");
  const accent = graphThemeColor("--accent", "#4c8dff");
  const dotColor = graphThemeColor("--graph-dot", "rgba(55,53,47,0.16)");
  const labelBg = graphThemeColor("--graph-label-bg", "rgba(255,255,255,0.92)");
  const textColor = graphThemeColor("--text", "#37352f");
  const ringColor = graphThemeColor("--graph-node-ring", "rgba(255,255,255,0.85)");
  const majorColor = graphThemeColor("--chart-grid", "rgba(55,53,47,0.12)");
  const nodes = (data && data.nodes) || [];
  const edges = (data && data.edges) || [];

  // 背景：点阵 + 每 5 格一条主网格线（livingmemory 的画布坐标系观感）
  const step = Math.max(20, Math.min(46, 28 * graphState.view.scale));
  const ox = ((graphState.view.offsetX % step) + step) % step;
  const oy = ((graphState.view.offsetY % step) + step) % step;
  ctx.fillStyle = dotColor;
  for (let x = ox; x < width; x += step) {
    for (let y = oy; y < height; y += step) {
      ctx.beginPath();
      ctx.arc(x, y, 0.8, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.strokeStyle = majorColor;
  ctx.lineWidth = 1;
  ctx.globalAlpha = 0.5;
  const major = step * 5;
  for (let x = ((graphState.view.offsetX % major) + major) % major; x < width; x += major) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
    ctx.stroke();
  }
  for (let y = ((graphState.view.offsetY % major) + major) % major; y < height; y += major) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
    ctx.stroke();
  }
  ctx.globalAlpha = 1;

  if (nodes.length === 0) {
    ctx.fillStyle = dim;
    ctx.font = `13px ${graphFont()}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(t("graph.empty"), width / 2, height / 2);
    updateGraphHud(nodes, edges);
    return;
  }

  const nodeMap = new Map(nodes.map((node) => [String(node.id), node]));
  const focus = graphState.activeId;
  const scale = graphState.view.scale;
  const now = Date.now() / 1000;
  if (!graphState.communities || graphState.communities.size === 0) {
    graphState.communities = computeGraphCommunities(nodes, edges);
  }

  // 社群轮廓（虚线椭圆 + C/xx 标记）：先画，压在边和节点下面
  const communityBoxes = new Map();
  nodes.forEach((node) => {
    const key = String(node.id);
    const community = graphState.communities.get(key) ?? 0;
    const pos = graphNodeScreen(node);
    const box = communityBoxes.get(community) || {
      minX: Infinity,
      maxX: -Infinity,
      minY: Infinity,
      maxY: -Infinity,
      count: 0,
    };
    box.minX = Math.min(box.minX, pos.x);
    box.maxX = Math.max(box.maxX, pos.x);
    box.minY = Math.min(box.minY, pos.y);
    box.maxY = Math.max(box.maxY, pos.y);
    box.count += 1;
    communityBoxes.set(community, box);
  });
  if (scale > 0.35) {
    ctx.save();
    ctx.setLineDash([5, 8]);
    communityBoxes.forEach((box, community) => {
      if (box.count < 2) return;
      const color = GRAPH_COMMUNITY_COLORS[community % GRAPH_COMMUNITY_COLORS.length];
      const cx = (box.minX + box.maxX) / 2;
      const cy = (box.minY + box.maxY) / 2;
      const rx = Math.max(36, (box.maxX - box.minX) / 2 + 26);
      const ry = Math.max(28, (box.maxY - box.minY) / 2 + 22);
      ctx.beginPath();
      ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
      ctx.fillStyle = hexToRgba(color, 0.045);
      ctx.strokeStyle = hexToRgba(color, 0.25);
      ctx.lineWidth = 1;
      ctx.fill();
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = hexToRgba(color, 0.9);
      ctx.font = `600 9px ${graphFont()}`;
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillText(
        `C/${String(community + 1).padStart(2, "0")} · ${box.count}`,
        cx - rx + 10,
        cy - ry + 8
      );
      ctx.setLineDash([5, 8]);
    });
    ctx.restore();
  }

  // 边：弯曲 + 粗细随权重 + 颜色按关系时间线（TKG 层带 valid_from；共现层中性灰）
  edges.forEach((edge) => {
    const src = nodeMap.get(String(edge.src_entity_id));
    const dst = nodeMap.get(String(edge.dst_entity_id));
    if (!src || !dst) return;
    const a = graphNodeScreen(src);
    const b = graphNodeScreen(dst);
    const related =
      focus && graphState.neighbors.has(String(src.id)) && graphState.neighbors.has(String(dst.id));
    const recency = GRAPH_RECENCY[graphEdgeRecency(edge, now)];
    const curve = graphEdgeCurve(edge, a, b);
    ctx.globalAlpha = focus ? (related ? Math.max(0.85, recency.alpha) : 0.07) : recency.alpha;
    ctx.strokeStyle = focus && related ? accent : graphThemeColor(recency.var, "#8b949e");
    ctx.lineWidth =
      (0.6 + Math.min(2, Number(edge.weight || 0))) * (0.75 + 0.25 * Math.min(1.5, scale));
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.quadraticCurveTo(curve.cx, curve.cy, b.x, b.y);
    ctx.stroke();
    if (scale > 1.5 && edge.relation) {
      ctx.globalAlpha = focus ? (related ? 0.85 : 0.05) : 0.5;
      ctx.fillStyle = dim;
      ctx.font = `10px ${graphFont()}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(
        truncateLabel(edge.relation, 6),
        (a.x + 2 * curve.cx + b.x) / 4,
        (a.y + 2 * curve.cy + b.y) / 4 - 4
      );
    }
  });
  ctx.globalAlpha = 1;

  // 节点：光晕表示「重要/当前焦点」，半径随度数与提及次数增长
  nodes.forEach((node) => {
    const pos = graphNodeScreen(node);
    const key = String(node.id);
    const faded = focus && !graphState.neighbors.has(key);
    const color = graphColor(node.entity_type);
    const prominent =
      Number(node.degree || 0) >= 3 || Number(node.weight || 0) >= 0.7 || key === focus;
    ctx.globalAlpha = faded ? 0.18 : 1;
    if (prominent && !faded) {
      ctx.beginPath();
      ctx.arc(pos.x, pos.y, pos.radius + (key === focus ? 8 : 5), 0, Math.PI * 2);
      ctx.fillStyle = hexToRgba(color, key === focus ? 0.18 : 0.09);
      ctx.fill();
    }
    ctx.beginPath();
    ctx.arc(pos.x, pos.y, pos.radius, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.lineWidth = key === focus || key === graphState.hoverId ? 2.2 : 1.1;
    ctx.strokeStyle =
      key === focus || key === graphState.hoverId ? accent : ringColor;
    ctx.stroke();
  });
  ctx.globalAlpha = 1;

  drawGraphLabels(ctx, nodes, {
    width,
    height,
    labelBg,
    textColor,
    focus,
    scale,
  });
  updateGraphHud(nodes, edges);
}

function updateGraphHud(nodes, edges) {
  const hud = $("gp-stats");
  if (!hud) return;
  if (!nodes || !nodes.length) {
    hud.textContent = "—";
    return;
  }
  const communities = new Set((graphState.communities || new Map()).values()).size || 1;
  hud.textContent =
    `${nodes.length} 节点 · ${(edges || []).length} 关系 · ` +
    `${communities} 社群 · ${Math.round(graphState.view.scale * 100)}%`;
}

function graphHitTest(mx, my) {
  if (!graphState.data) return null;
  let best = null;
  let bestDistance = Infinity;
  (graphState.data.nodes || []).forEach((node) => {
    const pos = graphNodeScreen(node);
    const distance = Math.hypot(pos.x - mx, pos.y - my);
    if (distance <= pos.radius + 8 && distance < bestDistance) {
      best = node;
      bestDistance = distance;
    }
  });
  return best;
}

function showGraphTip(node, clientX, clientY) {
  const tip = $("gp-tip");
  const stage = document.querySelector(".graph-stage");
  if (!tip || !stage) return;
  tip.innerHTML =
    `<div class="tip-name">${esc(graphNodeLabel(node))}</div>` +
    `<div class="tip-row"><span>类型</span><span>${esc(node.entity_type || "—")}</span></div>` +
    `<div class="tip-row"><span>权重</span><span>${esc(num(node.weight))}</span></div>` +
    (node.mentions != null
      ? `<div class="tip-row"><span>提及</span><span>${esc(num(node.mentions))}</span></div>`
      : "") +
    `<div class="tip-row"><span>证据</span><span>${esc(node.evidence ?? "—")}</span></div>`;
  tip.hidden = false;
  const rect = stage.getBoundingClientRect();
  let left;
  let top;
  if (typeof clientX === "number" && typeof clientY === "number") {
    left = clientX - rect.left + 12;
    top = clientY - rect.top + 12;
  } else {
    const pos = graphNodeScreen(node);
    left = pos.x + 14;
    top = pos.y + 14;
  }
  left = Math.max(4, Math.min(left, rect.width - tip.offsetWidth - 4));
  top = Math.max(4, Math.min(top, rect.height - tip.offsetHeight - 4));
  tip.style.left = `${left}px`;
  tip.style.top = `${top}px`;
}

function hideGraphTip() {
  const tip = $("gp-tip");
  if (tip) tip.hidden = true;
}

/** 高亮某节点及其一跳邻居，并在提示卡里展示详情。 */
function focusGraphNode(id) {
  const data = graphState.data;
  if (!data) return;
  const key = String(id);
  const node = (data.nodes || []).find((item) => String(item.id) === key);
  if (!node) return;
  const neighbors = new Set([key]);
  (data.edges || []).forEach((edge) => {
    const src = String(edge.src_entity_id);
    const dst = String(edge.dst_entity_id);
    if (src === key) neighbors.add(dst);
    if (dst === key) neighbors.add(src);
  });
  graphState.activeId = key;
  graphState.neighbors = neighbors;
  showGraphTip(node);
  drawGraph(data);
}

/** 节点详情侧滑：沿用记忆 / 现实桥的详情面板模式（参考 livingmemory）。 */
function renderGraphNodePeek(node) {
  const data = graphState.data || {};
  const nodeMap = new Map((data.nodes || []).map((item) => [String(item.id), item]));
  const key = String(node.id);
  const links = [];
  (data.edges || []).forEach((edge) => {
    const src = String(edge.src_entity_id);
    const dst = String(edge.dst_entity_id);
    const otherId = src === key ? dst : dst === key ? src : "";
    if (!otherId) return;
    const other = nodeMap.get(otherId);
    links.push({
      id: otherId,
      label: other ? graphNodeLabel(other) : `#${otherId}`,
      type: other ? other.entity_type : "",
      relation: edge.relation || "相关",
      weight: Number(edge.weight || 0),
    });
  });
  const community = (graphState.communities.get(key) ?? 0) + 1;
  peekPanelFill(esc(graphNodeLabel(node)), {
    badges: peekBadges([
      ["info", node.entity_type || "—"],
      ["off", `C/${String(community).padStart(2, "0")}`],
      ["off", `${links.length} 条关系`],
    ]),
    actions: `<button class="btn" data-graph-locate="${esc(key)}">定位到画布</button>`,
    body:
      `<div class="peek-stat-row">
        <div class="peek-stat"><div class="label">度数</div><div class="value">${esc(
          node.degree ?? links.length
        )}</div></div>
        <div class="peek-stat"><div class="label">权重</div><div class="value">${esc(
          num(node.weight)
        )}</div></div>
        <div class="peek-stat"><div class="label">提及</div><div class="value">${esc(
          node.mentions ?? "—"
        )}</div></div>
      </div>` +
      peekSection(
        t("peek.metadata"),
        `<div class="peek-readonly">
          <div class="peek-meta-item"><span class="peek-meta-label">类型</span><span class="peek-meta-value">${esc(
            node.entity_type || "—"
          )}</span></div>
          <div class="peek-meta-item"><span class="peek-meta-label">作用域</span><span class="peek-meta-value">${esc(
            node.scope || "—"
          )}</span></div>
          <div class="peek-meta-item"><span class="peek-meta-label">证据</span><span class="peek-meta-value">${esc(
            node.evidence ?? "—"
          )}</span></div>
        </div>`
      ) +
      peekSection(
        t("peek.neighbors"),
        links.length
          ? `<div class="peek-neighbor-list">${links
              .sort((a, b) => b.weight - a.weight)
              .map(
                (link) =>
                  `<span class="peek-neighbor clickable" data-node="${esc(link.id)}" title="${esc(
                    link.relation
                  )}"><i class="dot" style="background:${graphColor(
                    link.type
                  )};width:7px;height:7px;border-radius:50%;display:inline-block"></i>${esc(
                    link.label
                  )}</span>`
              )
              .join("")}</div>`
          : `<span class="muted">暂无相邻实体</span>`
      ),
  });
}

function openGraphNodeDetail(id) {
  const node = ((graphState.data || {}).nodes || []).find(
    (item) => String(item.id) === String(id)
  );
  if (!node) {
    toast(t("peek.gone"), "warn");
    return;
  }
  peekState.type = "graph-node";
  peekState.item = node;
  peekState.isEditing = false;
  renderGraphNodePeek(node);
  openPeekPanel(false);
}

async function loadGraph() {
  const meta = $("gp-meta");
  const nodesEl = $("gp-nodes");
  const edgesEl = $("gp-edges");
  try {
    const umo = $("gp-umo").value.trim();
    const limitNodes = Number($("gp-limit").value) || 120;
    const layer = ($("gp-layer") && $("gp-layer").value) || "tkg";
    const data = await apiGet("graph", { umo, limit_nodes: limitNodes, layer });
    graphState.data = data;
    graphState.layer = layer;
    graphState.activeId = null;
    graphState.hoverId = null;
    graphState.neighbors = new Set();
    graphState.view = { scale: 1, offsetX: 0, offsetY: 0 };
    graphState.userAdjusted = false; // 新数据：尺寸变化时恢复自动拟合
    hideGraphTip();

    const stats = data.stats || {};
    const layerName =
      data.layer === "tkg" ? t("graph.layerTkg", "时序图谱") : t("graph.layerCooccur", "共现图谱");
    const parts = [
      `${layerName}`,
      `${t("graph.nodes")}：${stats.entities ?? 0}`,
      `${t("graph.edges")}：${stats.relations ?? 0}`,
      `作用域：${stats.scopes ?? 0}`,
    ];
    if (data.truncated) parts.push(t("graph.truncated"));
    meta.textContent = parts.join("　|　");

    const nodes = data.nodes || [];
    const edges = data.edges || [];
    const labelOf = (id) => {
      const found = nodes.find((node) => String(node.id) === String(id));
      return found ? graphNodeLabel(found) : `#${id}`;
    };

    renderTable(
      nodesEl,
      [
        {
          title: t("graph.nodes"),
          sortValue: (row) => graphNodeLabel(row),
          render: (row) =>
            `<span class="clickable" data-node="${esc(row.id)}">${esc(graphNodeLabel(row))}</span>`,
        },
        { title: "类型", key: "entity_type", render: (row) => esc(row.entity_type || "—") },
        { title: "权重", key: "weight", className: "num", render: (row) => esc(num(row.weight)) },
        { title: "证据", key: "evidence", className: "num", render: (row) => esc(row.evidence ?? "—") },
        { title: "度数", key: "degree", className: "num", render: (row) => esc(row.degree ?? 0) },
        { title: "作用域", key: "scope", render: (row) => `<span class="muted">${esc(row.scope || "")}</span>` },
      ],
      nodes,
      { sortable: true, emptyText: t("graph.empty") }
    );

    renderTable(
      edgesEl,
      [
        {
          title: "起点",
          sortValue: (row) => labelOf(row.src_entity_id),
          render: (row) => esc(labelOf(row.src_entity_id)),
        },
        { title: "关系", key: "relation", render: (row) => esc(row.relation || "—") },
        {
          title: "终点",
          sortValue: (row) => labelOf(row.dst_entity_id),
          render: (row) => esc(labelOf(row.dst_entity_id)),
        },
        { title: "权重", key: "weight", className: "num", render: (row) => esc(num(row.weight)) },
        {
          title: "置信度",
          key: "confidence",
          className: "num",
          render: (row) => esc(num(row.confidence)),
        },
      ],
      edges,
      { sortable: true, emptyText: t("graph.empty") }
    );

    // 散点布局 + 社群发现 + 首屏自适应（替代旧环形布局）
    computeScatterLayout(nodes, edges);
    graphState.communities = computeGraphCommunities(nodes, edges);
    fitGraphToStage();
    drawGraph(data);
    renderGraphLegend(data, data.layer || layer);
    // 时序图谱附加信息：关系时间线（证据链），失败不影响图谱渲染
    await loadGraphTimeline();
    // 画布在页面顶部、筛选在下方：点「查询」后把画布滚回视野，
    // 否则用户停在按钮处看不到上方图谱刷新（block:"nearest" 已可见时不滚动）
    const stage = document.querySelector(".graph-stage");
    if (stage && typeof stage.scrollIntoView === "function") {
      try {
        stage.scrollIntoView({ block: "nearest", behavior: "smooth" });
      } catch (error) {
        /* 老浏览器忽略 */
      }
    }
  } catch (error) {
    meta.textContent = "";
    renderError(nodesEl, error);
    renderError(edgesEl, error);
  }
}

/** 图例：关系时间线配色（仅 TKG 层有意义）+ 节点类型计数。 */
function renderGraphLegend(data, layer) {
  const host = $("gp-legend");
  if (!host) return;
  host.querySelectorAll("[data-recency]").forEach((node) => {
    node.hidden = layer !== "tkg";
  });
  const typesHost = host.querySelector("[data-legend-types]");
  if (!typesHost) return;
  const counts = new Map();
  for (const node of (data && data.nodes) || []) {
    const type = String(node.entity_type || "concept").toLowerCase();
    counts.set(type, (counts.get(type) || 0) + 1);
  }
  const sorted = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
  const communities = new Set((graphState.communities || new Map()).values()).size;
  typesHost.innerHTML =
    sorted
      .map(([type, count]) => {
        const label = t(`graph.type.${type}`, type);
        return `<span class="legend-chip"><i style="background:${graphColor(
          type
        )}"></i>${esc(label)} · ${count}</span>`;
      })
      .join("") +
    (communities
      ? `<span class="legend-chip"><i style="background:${themeColor(
          "--text-faint",
          "#9b9a97"
        )}"></i>社群 · ${communities}</span>`
      : "");
}

function bindGraphCanvas() {
  const canvas = $("gp-canvas");
  if (!canvas) return;

  canvas.addEventListener(
    "wheel",
    (event) => {
      if (!graphState.data) return;
      event.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const mx = event.clientX - rect.left;
      const my = event.clientY - rect.top;
      const view = graphState.view;
      const factor = event.deltaY < 0 ? 1.12 : 1 / 1.12;
      const next = Math.min(3, Math.max(0.3, view.scale * factor));
      const ratio = next / view.scale;
      view.offsetX = mx - (mx - view.offsetX) * ratio;
      view.offsetY = my - (my - view.offsetY) * ratio;
      view.scale = next;
      graphState.userAdjusted = true;
      drawGraph(graphState.data);
    },
    { passive: false }
  );

  canvas.addEventListener("mousedown", (event) => {
    if (event.button !== 0 || !graphState.data) return;
    event.preventDefault();
    graphState.drag = { active: true, x: event.clientX, y: event.clientY, moved: false };
    canvas.style.cursor = "grabbing";
  });

  canvas.addEventListener("mousemove", (event) => {
    if (!graphState.data) return;
    const rect = canvas.getBoundingClientRect();
    const mx = event.clientX - rect.left;
    const my = event.clientY - rect.top;
    const drag = graphState.drag;
    if (drag.active) {
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      graphState.view.offsetX += dx;
      graphState.view.offsetY += dy;
      drag.x = event.clientX;
      drag.y = event.clientY;
      graphState.userAdjusted = true;
      hideGraphTip();
      drawGraph(graphState.data);
      return;
    }
    const hit = graphHitTest(mx, my);
    if (hit) {
      graphState.hoverId = String(hit.id);
      showGraphTip(hit, event.clientX, event.clientY);
      canvas.style.cursor = "pointer";
    } else {
      graphState.hoverId = null;
      hideGraphTip();
      canvas.style.cursor = "grab";
    }
  });

  canvas.addEventListener("mouseleave", () => {
    graphState.hoverId = null;
    hideGraphTip();
    if (!graphState.drag.active) canvas.style.cursor = "grab";
  });

  window.addEventListener("mouseup", (event) => {
    const drag = graphState.drag;
    if (!drag.active) return;
    const wasClick = !drag.moved;
    drag.active = false;
    canvas.style.cursor = "grab";
    if (wasClick) {
      const rect = canvas.getBoundingClientRect();
      const hit = graphHitTest(event.clientX - rect.left, event.clientY - rect.top);
      if (hit) {
        focusGraphNode(hit.id);
        openGraphNodeDetail(hit.id);
      }
    }
  });
}

/**
 * 舞台尺寸变化（窗口缩放 / 侧栏折叠 / 页面首次可见）时重绘。
 * 用户没有手动缩放平移过（``userAdjusted`` 为假）时**重新自适应**：
 * 否则「导航进图谱页的自动加载」会用布局过渡态的尺寸拟合一次，
 * 随后 ResizeObserver 又按旧视图重绘，与显式查询的拟合视图不一致
 * （同一份数据画出三种画面）。
 */
function redrawGraphOnResize() {
  if (!graphState.data) return;
  if (!graphState.userAdjusted) fitGraphToStage();
  drawGraph(graphState.data);
}

function observeGraphResize() {
  const stage = document.querySelector(".graph-stage");
  if (!stage) return;
  if (typeof ResizeObserver === "function") {
    const observer = new ResizeObserver(() => redrawGraphOnResize());
    observer.observe(stage);
  } else {
    window.addEventListener("resize", () => redrawGraphOnResize());
  }
}

/* ---------------------------------------------------------------------- */
/* 章节：监控                                                              */
/* ---------------------------------------------------------------------- */

const MONITOR_LIVE_METRICS = [
  ["LLM 调用", "llm.calls"],
  ["LLM 失败", "llm.errors"],
  ["检索次数", "retrieval.calls"],
  ["注入字符", "inject.chars"],
  ["注入回退", "inject.fallbacks"],
  ["任务运行", "scheduler.runs"],
  ["任务失败", "scheduler.failures"],
];

function metricBucketValue(bucket) {
  if (!bucket) return null;
  const total = Number(bucket.total || 0);
  if (total > 0) return total;
  return Number(bucket.count || 0);
}

function metricValue(source, name) {
  return source ? metricBucketValue(source[name]) : null;
}

function fillMetricOptions(names) {
  const select = $("mt-metric");
  if (!select) return;
  const signature = names.join(",");
  if (select.dataset.signature === signature) return;
  const current = select.value;
  select.dataset.signature = signature;
  select.innerHTML = names
    .map((name) => `<option value="${esc(name)}">${esc(name)}</option>`)
    .join("");
  if (names.includes(current)) select.value = current;
}

/** 累计量型指标（字符数/耗时/token/命中）用 total 更合适。 */
function metricUsesTotal(name) {
  return /\.(chars|ms|tokens|hits|duration_ms)$/.test(String(name || ""));
}

function renderMonitorLive(data) {
  const live = data.live || {};
  const totals = data.totals || {};
  const pairs = MONITOR_LIVE_METRICS.map(([label, name]) => {
    let value = metricValue(live, name);
    if (value === null) value = metricValue(totals, name);
    return [label, value === null ? "—" : value];
  });
  renderStats($("mt-live"), pairs);
}

function renderMonitorChart(data, chosen) {
  const svg = $("mt-chart");
  const legend = $("mt-legend");
  if (!svg) return;
  const series = ((data.series || {})[chosen] || []).slice();
  if (!chosen || series.length === 0) {
    drawLineChart(svg, {
      series: [],
      labels: [],
      height: 240,
      emptyText: t("monitor.empty"),
    });
    if (legend) legend.textContent = "";
    return;
  }

  const useTotal = metricUsesTotal(chosen);
  const values = series.map((point) => Number(useTotal ? point.total : point.count) || 0);
  const bucketSeconds = Number(($("mt-bucket") && $("mt-bucket").value) || 3600);
  const labels = series.map((point) => point.bucket_ts || 0);
  const accent = themeColor("--accent", "#2383e2");
  drawLineChart(svg, {
    series: [
      {
        name: chosen,
        color: accent,
        values,
        area: true,
        width: 2.2,
      },
    ],
    labels,
    height: 240,
    zeroLine: false,
    yTicks: 4,
    yFormat: fmtCompact,
    xLabel: (ts) => fmtShortDate(ts, bucketSeconds < 86400),
    tipTitle: (ts) => fmtTime(ts),
    emptyText: t("monitor.empty"),
  });

  const sum = values.reduce((acc, value) => acc + value, 0);
  const peak = values.length ? Math.max(...values) : 0;
  const average = values.length ? sum / values.length : 0;
  if (legend) {
    legend.innerHTML =
      `<span class="pill info">${esc(chosen)}</span>` +
      `<span class="muted">${esc(useTotal ? "Σ total" : "Σ count")}：${esc(
        fmtCompact(sum)
      )}</span>` +
      `<span class="muted">峰值：${esc(fmtCompact(peak))}</span>` +
      `<span class="muted">均值：${esc(fmtCompact(average))}</span>`;
  }
}

function renderMonitorTotals(data) {
  const rows = Object.entries(data.totals || {}).map(([name, bucket]) => {
    const count = Number((bucket || {}).count || 0);
    const total = Number((bucket || {}).total || 0);
    return { name, count, total, avg: count > 0 ? total / count : null };
  });
  renderTable(
    $("mt-totals"),
    [
      { title: t("monitor.metric"), render: (row) => esc(row.name) },
      { title: "次数", className: "num", render: (row) => esc(row.count) },
      { title: "合计", className: "num", render: (row) => esc(row.total) },
      {
        title: "均值",
        className: "num",
        render: (row) => esc(row.avg === null ? "—" : num(row.avg)),
      },
    ],
    rows,
    { emptyText: t("monitor.empty") }
  );
}

function renderMonitorReview(data) {
  const target = $("mt-review");
  if (!target) return;
  const review = data.review || {};
  const flag = (value) => (value ? t("features.switchOn") : t("features.switchOff"));
  target.innerHTML = [
    kv(t("monitor.review"), flag(review.enabled)),
    kv("LLM", flag(review.use_llm)),
    kv("审核待处理", review.pending ?? 0),
    kv(t("monitor.decidedAuto"), review.decided_by_auto ?? 0),
    kv(t("monitor.pending"), data.pending ?? 0),
    kv(t("monitor.retention"), data.retention_days ?? "—"),
  ].join("");
}

async function loadMonitor(isRetry = false) {
  const meta = $("mt-meta");
  const rangeSelect = $("mt-range");
  try {
    const rangeHours = Number(rangeSelect.value) || 24;
    const bucketSeconds = Number($("mt-bucket").value) || 3600;
    const requested = $("mt-metric").value || "";
    const data = await apiGet("monitor", {
      range_hours: rangeHours,
      bucket_seconds: bucketSeconds,
      metrics: requested,
    });

    const names = Array.isArray(data.metrics) ? data.metrics : [];
    fillMetricOptions(names);
    const select = $("mt-metric");
    const chosen = names.includes(requested) ? requested : names[0] || "";
    select.value = chosen;

    const series = (data.series || {})[chosen] || [];
    // 首次未指定指标时，若后端只回传所选指标的曲线，补一次请求
    if (!isRetry && chosen && series.length === 0) {
      await loadMonitor(true);
      return;
    }

    const option = rangeSelect.selectedOptions[0];
    const rangeLabel = option ? option.textContent : `${rangeHours}h`;
    meta.textContent =
      `${t("monitor.range")}：${rangeLabel}　|　` +
      `${t("monitor.bucket")}：${bucketSeconds >= 86400 ? t("monitor.day") : t("monitor.hour")}　|　` +
      `${t("monitor.metric")}：${chosen || "—"}`;

    renderMonitorLive(data);
    renderMonitorChart(data, chosen);
    renderMonitorTotals(data);
    renderMonitorReview(data);
    await loadFusionHealth("mt-fusion");
  } catch (error) {
    meta.textContent = "";
    renderError($("mt-live"), error);
    renderError($("mt-totals"), error);
    const svg = $("mt-chart");
    if (svg) svg.innerHTML = "";
    const legend = $("mt-legend");
    if (legend) legend.textContent = "";
  }
}

/* ---------------------------------------------------------------------- */
/* 章节：提示词定制                                                        */
/* ---------------------------------------------------------------------- */

function renderPromptItem(item) {
  const badge = item.custom
    ? `<span class="pill on">${esc(t("prompts.custom"))}</span>`
    : `<span class="pill off">${esc(t("prompts.builtin"))}</span>`;
  const required = (item.required || []).length
    ? `<div class="muted">${esc(t("prompts.required"))}：${esc(
        item.required.map((name) => `{${name}}`).join("、")
      )}</div>`
    : "";
  return `
    <div class="prompt-item">
      <div class="name">${esc(item.title)} ${badge}
        <span class="key">${esc(item.key)}</span></div>
      ${item.hint ? `<div class="desc">${esc(item.hint)}</div>` : ""}
      ${required}
      <textarea class="prompt-text" data-prompt-text="${esc(item.key)}"
        rows="10" spellcheck="false"></textarea>
      <div class="row">
        <button class="btn" data-prompt-save="${esc(item.key)}">${esc(t("action.save"))}</button>
        <button class="btn ghost" data-prompt-reset="${esc(item.key)}">${esc(
          t("action.resetDefault")
        )}</button>
      </div>
    </div>`;
}

async function loadPrompts() {
  const target = $("pm-list");
  const meta = $("pm-meta");
  try {
    const result = await apiGet("prompts");
    const items = result.items || [];
    if (items.length === 0) {
      target.innerHTML = "";
      meta.textContent = t("prompts.empty");
      return;
    }

    const blocks = [];
    let group = "";
    items.forEach((item) => {
      if (item.group && item.group !== group) {
        group = item.group;
        blocks.push(`<div class="muted prompt-group">${esc(group)}</div>`);
      }
      blocks.push(renderPromptItem(item));
    });
    target.innerHTML = blocks.join("");

    // 默认值可能含 < & 等字符，用 value 赋值而非拼进 HTML 属性，避免转义歧义。
    items.forEach((item) => {
      const node = document.querySelector(`[data-prompt-text="${item.key}"]`);
      if (node) node.value = item.value || "";
    });

    const custom = items.filter((item) => item.custom).length;
    meta.textContent = tpl(t("prompts.meta"), { total: items.length, custom });
  } catch (error) {
    renderError(target, error);
    meta.textContent = "";
  }
}

async function handlePromptSave(key, button) {
  const textarea = document.querySelector(`[data-prompt-text="${key}"]`);
  if (!textarea) return;
  button.disabled = true;
  try {
    const result = await apiPost("prompt-save", { key, value: textarea.value });
    toast(result.message || t("action.save"), "ok");
    await loadPrompts();
  } catch (error) {
    toast(error.message || String(error), "err");
    button.disabled = false;
  }
}

async function handlePromptReset(key, button) {
  button.disabled = true;
  try {
    const result = await apiPost("prompt-reset", { key });
    toast(result.message || t("action.resetDefault"), "ok");
    await loadPrompts();
  } catch (error) {
    toast(error.message || String(error), "err");
    button.disabled = false;
  }
}

/* ---------------------------------------------------------------------- */
/* 路由与事件绑定                                                          */
/* ---------------------------------------------------------------------- */

/* 导航顺序 = 页码顺序（导航重构版）：总览 / 功能 / 人格×4 / 记忆×5 / 共情与主动×2 / 记录×2 / 系统×4 */
const PAGE_TITLES = {
  overview: "nav.overview",
  features: "nav.features",
  "persona-forge": "nav.personaForge",
  "persona-legacy": "nav.personaLegacy",
  "persona-evolution": "nav.personaEvolution",
  "style-samples": "nav.styleSamples",
  memories: "nav.memories",
  recall: "nav.recall",
  graph: "nav.graph",
  "memory-backend": "nav.memoryBackend",
  worldbook: "nav.worldbook",
  empathy: "nav.empathy",
  proactive: "nav.proactive",
  journals: "nav.journals",
  weeklies: "nav.weeklies",
  monitor: "nav.monitor",
  models: "nav.models",
  prompts: "nav.prompts",
  system: "nav.system",
};

/** 每个页面的「一句话用途」：显示在顶栏标题下方，降低新用户的摸索成本。 */
const PAGE_DESCS = {
  overview: "desc.overview",
  features: "desc.features",
  "persona-forge": "desc.personaForge",
  "persona-legacy": "desc.personaLegacy",
  "persona-evolution": "desc.personaEvolution",
  "style-samples": "desc.styleSamples",
  memories: "desc.memories",
  recall: "desc.recall",
  graph: "desc.graph",
  "memory-backend": "desc.memoryBackend",
  worldbook: "desc.worldbook",
  empathy: "desc.empathy",
  proactive: "desc.proactive",
  journals: "desc.journals",
  weeklies: "desc.weeklies",
  monitor: "desc.monitor",
  models: "desc.models",
  prompts: "desc.prompts",
  system: "desc.system",
};

/** 渲染页题：编号前缀（01/02…）随导航顺序生成，并同步一行用途说明。 */
function renderPageHeader(target) {
  const index = String(Object.keys(PAGE_TITLES).indexOf(target) + 1).padStart(2, "0");
  $("page-title").innerHTML = `<span class="title-index" id="page-index">${index}</span>${esc(t(PAGE_TITLES[target]))}`;
  const descNode = $("page-desc");
  if (descNode) descNode.textContent = t(PAGE_DESCS[target] || "", "");
}

const LOADERS = {
  overview: () => loadOverview(true),
  features: () => loadFeatures(),
  "persona-forge": () => loadForge(),
  "persona-legacy": () => loadPersona(),
  "persona-evolution": () => loadEvolution(),
  "style-samples": () => loadStyleSamples(),
  memories: () => loadMemories(),
  recall: () => runRecall(),
  graph: () => loadGraph(),
  "memory-backend": () => loadMemoryBackend(),
  worldbook: () => loadWorldbook(),
  empathy: () => loadEmpathy(),
  proactive: () => loadProactive(),
  journals: () => loadJournals(),
  weeklies: () => loadWeeklies(),
  monitor: () => loadMonitor(),
  models: () => loadModels(),
  prompts: () => loadPrompts(),
  system: () => loadSystem(true),
};

/** 统一执行分区加载器，并驱动顶部加载条。 */
async function runLoader(page) {
  const loader = LOADERS[page];
  if (!loader) return;
  showLoading(true);
  try {
    await loader();
  } finally {
    showLoading(false);
  }
}

function navigate(page, options = {}) {
  const target = PAGE_TITLES[page] ? page : "overview";
  state.page = target;
  document.querySelectorAll(".nav-item").forEach((node) => {
    const active = node.dataset.page === target;
    node.classList.toggle("active", active);
    if (active) node.setAttribute("aria-current", "page");
    else node.removeAttribute("aria-current");
  });
  document.querySelectorAll(".page").forEach((node) => {
    node.classList.toggle("active", node.id === `page-${target}`);
  });
  revealNavGroup(target);
  renderPageHeader(target);
  setNavOpen(false);
  if (!options.skipLoad && target !== "recall") {
    runLoader(target);
  }
  if (!options.skipHash) {
    window.location.hash = `#/${target}`;
  }
}

function currentPageFromHash() {
  const match = /^#\/([a-z-]+)/.exec(window.location.hash || "");
  return match && PAGE_TITLES[match[1]] ? match[1] : "overview";
}

function applyStaticI18n() {
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    const key = node.getAttribute("data-i18n");
    const text = t(key, node.textContent);
    if (node.tagName === "TITLE") {
      document.title = text;
    } else if (node.tagName === "OPTION" || node.children.length === 0) {
      node.textContent = text;
    } else {
      // 含子元素（如导航项里的徽标 span）：只替换首个文本节点，保留子元素
      const textNode = Array.from(node.childNodes).find((child) => child.nodeType === Node.TEXT_NODE);
      if (textNode) textNode.textContent = text;
    }
  });
  // 侧栏收起成图标栏后只剩图标：把标签同步为 title，悬停即可读
  document.querySelectorAll(".nav-item").forEach((node) => {
    const label = node.querySelector(".nav-label");
    if (label) node.setAttribute("title", label.textContent);
  });
  // 属性型文案（读屏与提示气泡）：纯图标按钮的可见文本是符号，兜底文案留在属性里
  document.querySelectorAll("[data-i18n-aria]").forEach((node) => {
    const key = node.getAttribute("data-i18n-aria");
    const text = t(key, node.getAttribute("aria-label") || "");
    node.setAttribute("aria-label", text);
    node.setAttribute("title", text);
  });
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme === "light" ? "light" : "dark";
  // 画布颜色取自 CSS 变量，主题切换后必须重绘，否则图谱仍是旧主题色
  if (graphState && graphState.data) {
    try { drawGraph(graphState.data); } catch (error) { /* 画布未挂载时忽略 */ }
  }
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  applyTheme(next);
  try {
    window.localStorage.setItem(THEME_KEY, next);
  } catch (error) {
    /* 隐私模式下 localStorage 不可用，忽略 */
  }
}

function bindEvents() {
  // 导航采用 document 级事件委托：侧栏节点若被宿主重绘也不会丢监听；
  // closest 兼容点击落在图标（SVG）或标签 span 上。
  document.addEventListener("click", (event) => {
    const target = event.target;
    const button = target && typeof target.closest === "function" ? target.closest(".nav-item") : null;
    if (button && button.dataset.page) navigate(button.dataset.page);
  });

  // 待审徽标：直达「风格样本 → 待审」标签页并加载队列
  if ($("tb-pending")) {
    $("tb-pending").addEventListener("click", () => {
      navigate("style-samples");
      activateTab("style-samples", "ss-review");
      loadReviews();
    });
  }

  $("btn-refresh").addEventListener("click", async () => {
    const button = $("btn-refresh");
    button.disabled = true;
    state.overview = null;
    try {
      if (state.page === "recall") await runRecall();
      else await runLoader(state.page);
      toast("已刷新", "ok");
    } catch (error) {
      toast(error.message || String(error), "err");
    } finally {
      button.disabled = false;
    }
  });

  $("btn-theme").addEventListener("click", toggleTheme);

  const syncNowButton = $("feat-sync-now");
  if (syncNowButton) {
    syncNowButton.addEventListener("click", () => {
      syncNowButton.disabled = true;
      loadFeatures({ silent: true }).finally(() => {
        syncNowButton.disabled = false;
      });
    });
  }

  // 记忆列表筛选
  $("mem-search").addEventListener("click", () => {
    state.memories.status = $("mem-status").value;
    state.memories.kind = $("mem-kind").value;
    state.memories.keyword = $("mem-keyword").value.trim();
    state.memories.sort = $("mem-sort").value;
    state.memories.offset = 0;
    loadMemories();
  });
  $("mem-sort").addEventListener("change", () => {
    state.memories.sort = $("mem-sort").value;
    state.memories.offset = 0;
    loadMemories();
  });
  $("mem-keyword").addEventListener("keydown", (event) => {
    if (event.key === "Enter") $("mem-search").click();
  });
  $("mem-prev").addEventListener("click", () => {
    state.memories.offset = Math.max(0, state.memories.offset - state.memories.limit);
    loadMemories();
  });
  $("mem-next").addEventListener("click", () => {
    state.memories.offset += state.memories.limit;
    loadMemories();
  });

  // 检索
  $("recall-run").addEventListener("click", runRecall);
  $("recall-query").addEventListener("keydown", (event) => {
    if (event.key === "Enter") runRecall();
  });

  // 现实桥：类型/关键词筛选、排序与分页（筛选条件变化会清空勾选）
  const journalQuery = () => {
    state.journals.type = $("jr-type").value;
    state.journals.keyword = $("jr-keyword").value.trim();
    state.journals.sort = $("jr-sort").value;
    state.journals.offset = 0;
    resetJournalSelection();
    loadJournals();
  };
  $("jr-search").addEventListener("click", journalQuery);
  $("jr-sort").addEventListener("change", journalQuery);
  $("jr-type").addEventListener("change", journalQuery);
  $("jr-keyword").addEventListener("keydown", (event) => {
    if (event.key === "Enter") journalQuery();
  });
  $("jr-prev").addEventListener("click", () => {
    state.journals.offset = Math.max(0, state.journals.offset - state.journals.limit);
    resetJournalSelection();
    loadJournals();
  });
  $("jr-next").addEventListener("click", () => {
    state.journals.offset += state.journals.limit;
    resetJournalSelection();
    loadJournals();
  });

  // 现实桥：勾选（单选 / 本页全选 / 全选当前筛选 / 清空）
  $("jr-table").addEventListener("change", (event) => {
    const box = event.target.closest("[data-journal-check]");
    if (!box) return;
    const id = Number(box.dataset.journalCheck);
    if (state.journalsSelectAll) {
      // 从「全选当前筛选」降级为显式集合：先把本页其余条目落进集合再摘掉这一条
      state.journalsSelectAll = false;
      journalRowIds().forEach((item) => state.journalsSelected.add(item));
    }
    if (box.checked) state.journalsSelected.add(id);
    else state.journalsSelected.delete(id);
    syncJournalRowSelection();
    syncJournalSelectionUi();
  });
  $("jr-check-all").addEventListener("change", (event) => {
    const ids = journalRowIds();
    if (state.journalsSelectAll) {
      state.journalsSelectAll = false;
      state.journalsSelected = new Set(ids);
    }
    ids.forEach((id) => {
      if (event.target.checked) state.journalsSelected.add(id);
      else state.journalsSelected.delete(id);
    });
    paintJournalsTable();
    syncJournalSelectionUi();
  });
  $("jr-select-match").addEventListener("click", () => {
    state.journalsSelectAll = true;
    state.journalsSelected = new Set();
    paintJournalsTable();
    syncJournalSelectionUi();
    if (Number(state.journals.total || 0) === 0) {
      toast(t("journals.noneSelected"), "warn");
    }
  });
  $("jr-select-none").addEventListener("click", () => {
    resetJournalSelection();
    paintJournalsTable();
    syncJournalSelectionUi();
  });

  // 现实桥管理：新增 / 导出全部 / 导出所选 / 导入 / 行内编辑删除
  $("jr-add").addEventListener("click", () => openJournalEditor(null));
  $("jr-export").addEventListener("click", async () => {
    try {
      const payload = await apiGet("journals/export");
      downloadJsonExport(payload, "super_astrbot_journals.json");
      toast(t("journals.exported"), "ok");
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  });
  $("jr-export-selected").addEventListener("click", async () => {
    const selectAll = state.journalsSelectAll;
    const ids = [...state.journalsSelected];
    if (!selectAll && ids.length === 0) {
      toast(t("journals.noneSelected"), "warn");
      return;
    }
    const button = $("jr-export-selected");
    button.disabled = true;
    try {
      const payload = await apiPost("journals/export-selected", {
        ids,
        all: selectAll,
        entry_type: state.journals.type || "",
        keyword: state.journals.keyword || "",
      });
      downloadJsonExport(payload, "super_astrbot_journals_selected.json");
      toast(
        tpl(t("journals.exportSelectedDone"), { count: Number(payload.count || ids.length) }),
        "ok"
      );
    } catch (error) {
      toast(error.message || String(error), "err");
    } finally {
      button.disabled = false;
      syncJournalSelectionUi();
    }
  });
  $("jr-import-label").addEventListener("click", () => $("jr-import").click());
  $("jr-import").addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    const done = await importJsonFile(file, "journals/import", t("journals.imported"));
    if (done) {
      resetJournalSelection();
      loadJournals();
    }
    event.target.value = "";
  });
  $("jr-table").addEventListener("click", (event) => {
    const editNode = event.target.closest("[data-journal-edit]");
    const delNode = event.target.closest("[data-journal-del]");
    if (editNode) {
      const entry = (state.journalsItems || []).find(
        (item) => String(item.id) === String(editNode.dataset.journalEdit)
      );
      if (entry) {
        // 行内「编辑」与抽屉内「编辑」同一套结构化表单
        openJournalDetail(entry.id);
        peekStartEdit();
      }
    } else if (delNode) {
      const id = delNode.dataset.journalDel;
      confirmRequest(t("journals.delete"), `#${id}`, async () => {
        const result = await apiPost("journals/delete", { id: Number(id) });
        toast(result.message || "已删除", "ok");
        resetJournalSelection();
        loadJournals();
      });
    } else {
      return; // 不是行内按钮 → 交给文档级委托（点开侧滑详情）
    }
    // 行内按钮优先于整行点击：别再让文档级委托把面板也打开
    event.stopPropagation();
  });
  $("modal-body").addEventListener("click", (event) => {
    if (event.target.closest("#journal-save")) saveJournal();
    else if (event.target.closest("#journal-cancel")) closeModal();
  });

  // 备份与导出
  $("bk-export").addEventListener("click", downloadBackup);
  $("bk-import-label").addEventListener("click", () => $("bk-import").click());
  $("bk-import").addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    await importBackup(file);
    event.target.value = "";
  });

  // 身份诊断与作用域迁移
  $("id-refresh").addEventListener("click", () => loadIdentity());
  $("id-clear").addEventListener("click", async () => {
    try {
      const result = await apiPost("identities/clear", {});
      toast(tpl(t("identity.cleared"), { 1: result.removed ?? 0 }), "ok");
      await loadIdentity();
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  });
  $("sc-preview").addEventListener("click", () => migrateScope(true));
  $("sc-apply").addEventListener("click", () => {
    const to = $("sc-to").value;
    confirmRequest(
      t("identity.apply"),
      `${t("identity.applyConfirm")}${$("sc-from").value} → ${to}`,
      () => migrateScope(false)
    );
  });

  // 待审：按当前筛选批量批准 / 驳回
  const batchReview = (action) => {
    confirmRequest(
      action === "approve" ? t("reviews.approveAll") : t("reviews.rejectAll"),
      `${t("reviews.batchConfirm")} origin=${$("rv-origin").value || "全部"} umo=${
        $("rv-umo").value.trim() || "全部"
      }`,
      async () => {
        const result = await apiPost("reviews/batch", {
          action,
          origin: $("rv-origin").value,
          umo: $("rv-umo").value.trim(),
        });
        $("rv-batch-result").textContent = result.message || "";
        toast(tpl(t("reviews.batchDone"), { 1: result.handled ?? 0 }), "ok");
        await loadReviews();
        await refreshPendingBadge();
      }
    );
  };
  $("rv-approve-all").addEventListener("click", () => batchReview("approve"));
  $("rv-reject-all").addEventListener("click", () => batchReview("reject"));

  // 每周总结：查询 / 翻页 / 导出 / 导入 / 行内删除
  const weekliesQuery = () => {
    state.weeklies.keyword = $("wk-keyword").value.trim();
    state.weeklies.offset = 0;
    loadWeeklies();
  };
  $("wk-search").addEventListener("click", weekliesQuery);
  $("wk-keyword").addEventListener("keydown", (event) => {
    if (event.key === "Enter") weekliesQuery();
  });
  $("wk-prev").addEventListener("click", () => {
    if (state.weeklies.offset > 0) {
      state.weeklies.offset = Math.max(0, state.weeklies.offset - state.weeklies.limit);
      loadWeeklies();
    }
  });
  $("wk-next").addEventListener("click", () => {
    state.weeklies.offset += state.weeklies.limit;
    loadWeeklies();
  });
  $("wk-export").addEventListener("click", async () => {
    try {
      const payload = await apiGet("weeklies/export");
      downloadJsonExport(payload, "super_astrbot_weeklies.json");
      toast(t("journals.exported"), "ok");
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  });
  $("wk-import-label").addEventListener("click", () => $("wk-import").click());
  $("wk-import").addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    const done = await importJsonFile(file, "weeklies/import", t("weeklies.imported"));
    if (done) loadWeeklies();
    event.target.value = "";
  });
  $("wk-table").addEventListener("click", (event) => {
    const delNode = event.target.closest("[data-weekly-del]");
    if (!delNode) return; // 不是行内删除 → 交给文档级委托（点开侧滑详情）
    const id = delNode.dataset.weeklyDel;
    confirmRequest(t("journals.delete"), `#${id}`, async () => {
      const result = await apiPost("weeklies/delete", { id: Number(id) });
      toast(result.message || "已删除", "ok");
      loadWeeklies();
    });
    // 行内按钮优先于整行点击
    event.stopPropagation();
  });


  // 待审：来源筛选与分页
  const reviewQuery = () => {
    state.reviews.origin = $("rv-origin").value;
    state.reviews.umo = $("rv-umo").value.trim();
    state.reviews.offset = 0;
    loadReviews();
  };
  $("rv-search").addEventListener("click", reviewQuery);
  $("rv-origin").addEventListener("change", reviewQuery);
  $("rv-umo").addEventListener("keydown", (event) => {
    if (event.key === "Enter") reviewQuery();
  });
  $("rv-prev").addEventListener("click", () => {
    state.reviews.offset = Math.max(0, state.reviews.offset - state.reviews.limit);
    loadReviews();
  });
  $("rv-next").addEventListener("click", () => {
    state.reviews.offset += state.reviews.limit;
    loadReviews();
  });

  // 拟人化学习
  $("pn-query").addEventListener("click", loadPersona);
  $("pn-umo").addEventListener("keydown", (event) => {
    if (event.key === "Enter") loadPersona();
  });

  // 图谱
  $("gp-query").addEventListener("click", loadGraph);
  $("gp-umo").addEventListener("keydown", (event) => {
    if (event.key === "Enter") loadGraph();
  });
  bindGraphCanvas();

  // 监控
  $("mt-query").addEventListener("click", () => loadMonitor());
  ["mt-range", "mt-bucket", "mt-metric"].forEach((id) => {
    $(id).addEventListener("change", () => loadMonitor());
  });

  // 维护
  $("btn-reindex").addEventListener("click", async () => {
    const button = $("btn-reindex");
    button.disabled = true;
    try {
      const result = await apiPost("maintenance", { action: "reindex" });
      const stats = result.stats || {};
      const note = result.note || stats.note || "";
      // 向量没建起来的原因必须写在界面上：否则「向量 0 条」看起来像坏掉了。
      $("sys-reindex-note").textContent = note;
      toast(
        `索引重建完成：关键词 ${stats.indexed ?? 0} 条，向量 ${stats.vectorized ?? 0} 条`,
        note ? "warn" : "ok"
      );
    } catch (error) {
      toast(error.message || String(error), "err");
    } finally {
      button.disabled = false;
    }
  });

  // 事件委托：跳转、详情、审批、表头排序
  document.addEventListener("click", (event) => {
    const sortHeader = event.target.closest("th[data-sort-col]");
    if (sortHeader) {
      handleSortClick(sortHeader);
      return;
    }
    const gotoNode = event.target.closest("[data-goto]");
    if (gotoNode) {
      navigate(gotoNode.dataset.goto);
      return;
    }
    const memoryNode = event.target.closest("[data-memory]");
    if (memoryNode) {
      openMemoryDetail(memoryNode.dataset.memory);
      return;
    }
    const empathyNode = event.target.closest("[data-empathy]");
    if (empathyNode) {
      openEmpathyDetail(empathyNode.dataset.empathy);
      return;
    }
    const journalNode = event.target.closest("[data-journal]");
    if (journalNode) {
      openJournalDetail(journalNode.dataset.journal);
      return;
    }
    const weeklyNode = event.target.closest("[data-weekly]");
    if (weeklyNode) {
      openWeeklyDetail(weeklyNode.dataset.weekly);
      return;
    }
    // 侧滑面板头部的「编辑 / 保存 / 取消 / 删除」
    if (event.target.closest("[data-peek-edit]")) {
      peekStartEdit();
      return;
    }
    if (event.target.closest("[data-peek-cancel]")) {
      peekCancelEdit();
      return;
    }
    const peekSave = event.target.closest("[data-peek-save]");
    if (peekSave) {
      peekSaveContent(peekSave);
      return;
    }
    if (event.target.closest("[data-peek-delete]")) {
      peekDelete();
      return;
    }
    const nodeItem = event.target.closest("[data-node]");
    if (nodeItem) {
      focusGraphNode(nodeItem.dataset.node);
      openGraphNodeDetail(nodeItem.dataset.node);
      return;
    }
    const locateNode = event.target.closest("[data-graph-locate]");
    if (locateNode) {
      focusGraphNode(locateNode.dataset.graphLocate);
      closePeekPanel();
      return;
    }
    const reviewNode = event.target.closest("[data-review]");
    if (reviewNode) {
      handleReviewAction(reviewNode.dataset.review, reviewNode.dataset.action, reviewNode);
      return;
    }
    const promptSave = event.target.closest("[data-prompt-save]");
    if (promptSave) {
      handlePromptSave(promptSave.dataset.promptSave, promptSave);
      return;
    }
    const promptReset = event.target.closest("[data-prompt-reset]");
    if (promptReset) {
      handlePromptReset(promptReset.dataset.promptReset, promptReset);
    }
  });

  // 配置维护：导出 / 导入（导入后热应用，能力开关与各模块配置即时生效）
  $("cfg-export").addEventListener("click", async () => {
    try {
      const payload = await apiGet("config/export");
      downloadJsonExport(payload, "super_astrbot_config.json");
      toast(t("journals.exported"), "ok");
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  });
  $("cfg-import-label").addEventListener("click", () => $("cfg-import").click());
  $("cfg-import").addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    try {
      // Send parsed JSON directly so older host bridges need not forward multipart uploads.
      const payload = JSON.parse(await file.text());
      const result = await apiPost("config/import", payload);
      toast(result.message || t("system.configImported"), "ok");
      // 配置可能影响能力开关与总览统计：清缓存刷新
      state.overview = null;
      if (state.page === "system") {
        /* 系统页无独立 loader，能力状态在总览/功能页体现 */
      }
    } catch (error) {
      toast(error.message || String(error), "err");
    }
    event.target.value = "";
  });

  // 记忆导入导出
  $("mem-export").addEventListener("click", async () => {
    try {
      const payload = await apiGet("memories/export");
      downloadJsonExport(payload, "super_astrbot_memories.json");
      toast(t("journals.exported"), "ok");
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  });
  $("mem-import-label").addEventListener("click", () => $("mem-import").click());
  $("mem-import").addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    try {
      const result = await uploadFile("memories/import", file);
      toast(
        t("memories.imported")
          .replaceAll("%1", String(result.imported ?? 0))
          .replaceAll("%2", String(result.skipped ?? 0)),
        "ok"
      );
      loadMemories();
    } catch (error) {
      toast(error.message || String(error), "err");
    }
    event.target.value = "";
  });

  // 功能开关（复选框只有 click 无法覆盖键盘操作，用 change 更稳妥）
  document.addEventListener("change", (event) => {
    const input = event.target.closest("[data-feature]");
    if (input) {
      handleFeatureToggle(input.dataset.feature, input.checked, input);
      return;
    }
    const setting = event.target.closest("[data-setting]");
    if (setting) saveFeatureSetting(setting.dataset.setting, setting);
  });

  // 功能页：域折叠 + 单个功能的具体设置折叠
  $("feat-list").addEventListener("click", (event) => {
    const groupButton = event.target.closest("[data-group-toggle]");
    if (groupButton) {
      const domain = groupButton.dataset.groupToggle;
      const group = groupButton.closest(".fgroup");
      const willOpen = !group.classList.contains("open");
      group.classList.toggle("open", willOpen);
      if (willOpen) state.featuresClosedGroups.delete(domain);
      else state.featuresClosedGroups.add(domain);
      return;
    }
    const settingsButton = event.target.closest("[data-settings-toggle]");
    if (settingsButton) {
      const key = settingsButton.dataset.settingsToggle;
      const panel = document.querySelector(
        `[data-settings-panel="${CSS.escape(key)}"]`
      );
      if (!panel) return;
      const willOpen = !panel.classList.contains("open");
      panel.classList.toggle("open", willOpen);
      if (willOpen) state.featuresOpenSettings.add(key);
      else state.featuresOpenSettings.delete(key);
      settingsButton.classList.toggle("active", willOpen);
      settingsButton.textContent = willOpen
        ? t("features.settingsOpen")
        : t("features.settings");
    }
  });

  $("modal-close").addEventListener("click", closeModal);
  $("modal").addEventListener("click", (event) => {
    if (event.target === $("modal")) closeModal();
  });

  // 侧滑详情面板：关闭按钮、遮罩点击、ESC
  $("peek-close").addEventListener("click", closePeekPanel);
  $("peek-overlay").addEventListener("click", closePeekPanel);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    // 面板里点「编辑」/「删除」会弹出居中弹窗：ESC 先关弹窗，再关抽屉
    const modal = $("modal");
    if (modal && !modal.hidden) {
      closeModal();
      return;
    }
    closePeekPanel();
    setNavOpen(false);
  });

  window.addEventListener("hashchange", () => {
    const next = currentPageFromHash();
    // 自己调用 navigate 时也会触发 hashchange，避免重复加载
    if (next === state.page) return;
    navigate(next);
  });
}

/* ---------------------------------------------------------------------- */
/* 启动                                                                    */
/* ---------------------------------------------------------------------- */

async function init() {
  bindEvents();
  bindFusionControls();
  observeGraphResize();

  // 主题：本地记忆优先，其次跟随 Dashboard
  let theme = null;
  try {
    theme = window.localStorage.getItem(THEME_KEY);
  } catch (error) {
    theme = null;
  }

  if (getBridge()) {
    try {
      await ensureBridge();
      // ensureBridge 返回的是 bridge 本身；ready() 的结果存在 state.context
      const context = state.context;
      if (context) {
        if (context.locale) state.locale = context.locale;
        if (!theme && typeof context.isDark === "boolean") {
          theme = context.isDark ? "dark" : "light";
        }
      }
      const bridge = getBridge();
      if (bridge && typeof bridge.onContext === "function") {
        bridge.onContext((next) => {
          if (next && next.locale && next.locale !== state.locale) {
            state.locale = next.locale;
            applyStaticI18n();
            refreshNavTitles();
            renderPageHeader(state.page);
            runLoader(state.page);
          }
          if (next && typeof next.isDark === "boolean") {
            applyTheme(next.isDark ? "dark" : "light");
          }
        });
      }
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  } else {
    toast(t("errors.bridgeMissing"), "err");
  }

  applyTheme(theme || "light");
  applyStaticI18n();
  refreshNavTitles();
  navigate(currentPageFromHash(), { skipLoad: true, skipHash: true });
  await loadOverview(true);
  if (state.page !== "overview") {
    await runLoader(state.page);
  }
  // 功能页与插件配置页的双向同步：轮询拉取外部改动（写方向即时落盘）
  startFeatureSyncPolling();
  // 融合域首屏：群友清单（记忆页筛选项依赖它）与导航角标
  loadMembers().catch(() => {});
  loadFusionHealth("ov-fusion").catch(() => {});
}

/* ======================================================================
 * 融合域页面逻辑（群聊拟人化 · 与实施总纲第 3 节逐页对应）
 * ----------------------------------------------------------------------
 * 本段追加在既有逻辑之后，只新增函数与两个绑定入口（bindNavGroups /
 * bindFusionControls），不改写既有页面行为；所有请求仍只走 bridge。
 * ====================================================================== */

/* ---------------------------------------------------------------------- */
/* 通用小工具                                                              */
/* ---------------------------------------------------------------------- */

/** 把「逗号分隔文本」拆成数组（中英文逗号与换行都接受）。 */
function splitList(value) {
  return String(value || "")
    .replace(/，/g, ",")
    .replace(/\n/g, ",")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

/** 0~1 数值 → 百分比文本。 */
function asPct(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return `${Math.round(number * 100)}%`;
}

/** 带符号的微小数值（特质漂移用），保留 3 位小数。 */
function signed(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  const text = Math.abs(number) < 0.0005 ? "0" : number.toFixed(3);
  return number > 0 ? `+${text}` : text;
}

/** 层级（letta）判定：与后端 memory/tiers.py 同一套只读规则。 */
function tierOf(row) {
  const status = String(row.status || "active");
  if (status === "archived" || status === "forgotten") return "archive";
  const importance = Number(row.importance || 0);
  const access = Number(row.access_count || 0);
  if (importance >= 0.75 || access >= 3) return "core";
  if (importance < 0.35) return "archive";
  return "recall";
}

const TIER_LABEL = { core: "核心", recall: "召回", archive: "归档" };
const TIER_PILL = { core: "on", recall: "info", archive: "off" };

function tierPill(tier) {
  return `<span class="pill ${TIER_PILL[tier] || "off"}">${esc(TIER_LABEL[tier] || tier)}</span>`;
}

/** 读取主题色（SVG 图形着色用；主题切换后重绘即可换色）。 */
function themeColor(name, fallback) {
  try {
    const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return value || fallback;
  } catch (error) {
    return fallback;
  }
}

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, String(value)));
  return node;
}

/** 空态占位（与既有 renderEmpty 同款观感）。 */
function renderSoftEmpty(target, text) {
  if (!target) return;
  target.innerHTML = `<div class="empty">${esc(text)}</div>`;
}

/* ---------------------------------------------------------------------- */
/* 通用 SVG 折线 / 面积图（参考 cost_control 的图表观感）                     */
/* ---------------------------------------------------------------------- */

const CHART_STATE = new WeakMap();
let chartGradientSeq = 0;

function fmtCompact(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  const abs = Math.abs(number);
  if (abs >= 1e9) return `${(number / 1e9).toFixed(abs >= 1e10 ? 0 : 1)}B`;
  if (abs >= 1e6) return `${(number / 1e6).toFixed(abs >= 1e7 ? 0 : 1)}M`;
  if (abs >= 1e4) return `${(number / 1e3).toFixed(0)}k`;
  if (abs >= 1000) return `${(number / 1e3).toFixed(1)}k`;
  if (abs >= 10) return number.toFixed(0);
  if (abs >= 1) return number.toFixed(2).replace(/\.?0+$/, "");
  if (abs === 0) return "0";
  return number.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

function fmtShortDate(ts, withTime = false) {
  const value = Number(ts || 0);
  if (!value) return "—";
  const date = new Date(value * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  const md = `${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  return withTime ? `${md} ${pad(date.getHours())}:00` : md;
}

/** 「好看」的刻度步长：1 / 2 / 5 × 10^n。 */
function niceStep(raw) {
  if (!Number.isFinite(raw) || raw <= 0) return 1;
  const exponent = Math.floor(Math.log10(raw));
  const fraction = raw / 10 ** exponent;
  const nice =
    fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10;
  return nice * 10 ** exponent;
}

/** 生成刻度值（含首尾）；全 0 数据也能给出 0 / 1 两条基线。 */
function niceTicks(min, max, count = 4) {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  if (min === max) {
    const pad = Math.abs(min) > 1 ? Math.abs(min) * 0.2 : 1;
    min -= pad;
    max += pad;
  }
  const step = niceStep((max - min) / Math.max(1, count));
  const start = Math.floor(min / step) * step;
  const end = Math.ceil(max / step) * step;
  const ticks = [];
  for (let value = start; value <= end + step * 0.5; value += step) {
    ticks.push(Math.abs(value) < step * 1e-6 ? 0 : Number(value.toFixed(10)));
  }
  return ticks.length > 1 ? ticks : [start, end];
}

/** Fritsch-Carlson 单调三次插值：曲线平滑又不会冲出数据点（避免假峰值）。 */
function smoothLinePath(points) {
  const list = points.filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y));
  if (list.length === 0) return "";
  if (list.length === 1) return `M${list[0].x.toFixed(2)},${list[0].y.toFixed(2)}`;
  if (list.length === 2) {
    return `M${list[0].x.toFixed(2)},${list[0].y.toFixed(2)}L${list[1].x.toFixed(2)},${list[1].y.toFixed(2)}`;
  }
  const deltas = [];
  for (let i = 0; i < list.length - 1; i += 1) {
    const dx = list[i + 1].x - list[i].x;
    deltas.push(dx === 0 ? 0 : (list[i + 1].y - list[i].y) / dx);
  }
  const slopes = [deltas[0]];
  for (let i = 1; i < list.length - 1; i += 1) {
    const prev = deltas[i - 1];
    const next = deltas[i];
    if (prev * next <= 0) slopes.push(0);
    else slopes.push((prev + next) / 2);
  }
  slopes.push(deltas[deltas.length - 1]);
  let path = `M${list[0].x.toFixed(2)},${list[0].y.toFixed(2)}`;
  for (let i = 0; i < list.length - 1; i += 1) {
    const dx = list[i + 1].x - list[i].x;
    const c1x = list[i].x + dx / 3;
    const c1y = list[i].y + (slopes[i] * dx) / 3;
    const c2x = list[i + 1].x - dx / 3;
    const c2y = list[i + 1].y - (slopes[i + 1] * dx) / 3;
    path +=
      `C${c1x.toFixed(2)},${c1y.toFixed(2)} ` +
      `${c2x.toFixed(2)},${c2y.toFixed(2)} ` +
      `${list[i + 1].x.toFixed(2)},${list[i + 1].y.toFixed(2)}`;
  }
  return path;
}

function chartTooltip(parent) {
  let tip = Array.from(parent.children).find((node) => node.classList.contains("chart-tip"));
  if (!tip) {
    tip = document.createElement("div");
    tip.className = "chart-tip";
    parent.appendChild(tip);
  }
  return tip;
}

function chartEmpty(svg, width, height, text) {
  svg.innerHTML =
    `<text class="chart-empty" x="${width / 2}" y="${height / 2}" ` +
    `text-anchor="middle">${esc(text || t("empty.none"))}</text>`;
}

/**
 * 把一组序列画成折线 / 面积图。
 *
 * config 字段：
 * - series: [{ name, color, values, dashed?, area?, width? }]
 * - labels: 每个数据点的 x 轴标签
 * - height / xLabel / yFormat / tipTitle / tipFormat
 * - zeroLine: 是否强制包含 0（漂移量有正有负）
 * - guides: [{ value, color?, label? }] 额外横线（如遗忘阈值）
 */
function drawLineChart(svg, config) {
  if (!svg) return;
  const state = CHART_STATE.get(svg) || {};
  state.config = config;
  state.currentConfig = null;
  CHART_STATE.set(svg, state);
  state.render = () => {
    const box = svg.parentElement;
    const width = Math.max(320, Math.round((box ? box.clientWidth : 800) - 18));
    // 尺寸没变且配置没换 → 跳过（避免 ResizeObserver 自己触发自己）
    if (state.lastWidth === width && state.currentConfig === state.config && svg.innerHTML) {
      return;
    }
    state.lastWidth = width;
    state.currentConfig = state.config;
    renderLineChart(svg, state.config, width);
  };
  state.render();
  if (!state.observer && typeof ResizeObserver === "function" && svg.parentElement) {
    state.observer = new ResizeObserver(() => state.render());
    state.observer.observe(svg.parentElement);
  }
}

function renderLineChart(svg, config, width) {
  const height = Math.max(180, Number(config.height || 240));
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
  const series = (config.series || []).filter((item) => item && item.values && item.values.length);
  if (!series.length) {
    chartEmpty(svg, width, height, config.emptyText);
    return;
  }
  const labels = config.labels || [];
  const count = Math.max(...series.map((item) => item.values.length));
  const padLeft = Number(config.padLeft || 54);
  const padRight = 20;
  const padTop = 18;
  const padBottom = 32;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const xFor = (index) => (count <= 1 ? padLeft + plotW / 2 : padLeft + (index / (count - 1)) * plotW);

  let min = Infinity;
  let max = -Infinity;
  series.forEach((item) =>
    item.values.forEach((value) => {
      const number = Number(value);
      if (!Number.isFinite(number)) return;
      min = Math.min(min, number);
      max = Math.max(max, number);
    })
  );
  (config.guides || []).forEach((guide) => {
    const number = Number(guide.value);
    if (Number.isFinite(number)) {
      min = Math.min(min, number);
      max = Math.max(max, number);
    }
  });
  if (!Number.isFinite(min) || !Number.isFinite(max)) {
    min = 0;
    max = 1;
  }
  if (config.zeroLine) {
    min = Math.min(0, min);
    max = Math.max(0, max);
  }
  const explicitDomain = Number.isFinite(config.yMin) || Number.isFinite(config.yMax);
  if (Number.isFinite(config.yMin)) min = Number(config.yMin);
  if (Number.isFinite(config.yMax)) max = Number(config.yMax);
  if (explicitDomain) {
    // 百分比曲线（如遗忘率）显式给 0~105，避免自动留白画出负百分比
    if (max <= min) max = min + 1;
  } else {
    const span = max - min;
    if (span === 0) {
      min -= 1;
      max += 1;
    } else {
      min -= span * 0.08;
      max += span * 0.08;
    }
  }
  const ticks = niceTicks(min, max, Number(config.yTicks || 4));
  const domainMin = ticks[0];
  const domainMax = ticks[ticks.length - 1];
  const yFor = (value) =>
    padTop + (1 - (Number(value) - domainMin) / (domainMax - domainMin || 1)) * plotH;
  const yFormat = config.yFormat || fmtCompact;

  const parts = [];
  // 横向网格 + y 轴刻度（虚线网格沿用 cost_control 的读图节奏）
  ticks.forEach((tick) => {
    const y = yFor(tick);
    parts.push(
      `<line class="grid" x1="${padLeft}" y1="${y.toFixed(1)}" x2="${width - padRight}" y2="${y.toFixed(1)}" />`
    );
    parts.push(
      `<text class="axis-label" x="${padLeft - 8}" y="${(y + 3).toFixed(1)}" text-anchor="end">${esc(
        yFormat(tick)
      )}</text>`
    );
  });

  // x 轴标签：首尾 + 均匀取 4-6 个，日期太长时交给 xLabel 截断
  const maxLabels = Math.max(2, Math.min(7, Math.floor(plotW / 96)));
  const indexes = new Set();
  if (count === 1) indexes.add(0);
  else {
    for (let i = 0; i < maxLabels; i += 1) {
      indexes.add(Math.round((i / (maxLabels - 1)) * (count - 1)));
    }
  }
  [...indexes]
    .sort((a, b) => a - b)
    .forEach((index) => {
      const x = xFor(index);
      const anchor = index === 0 && count > 1 ? "start" : index === count - 1 && count > 1 ? "end" : "middle";
      const raw = labels[index] === undefined ? String(index) : labels[index];
      const text = config.xLabel ? config.xLabel(raw, index) : String(raw);
      parts.push(
        `<text class="axis-label" x="${x.toFixed(1)}" y="${height - 10}" text-anchor="${anchor}">${esc(
          text
        )}</text>`
      );
    });

  // 额外横线（阈值 / 零线）
  (config.guides || []).forEach((guide) => {
    const value = Number(guide.value);
    if (!Number.isFinite(value)) return;
    const y = yFor(value);
    parts.push(
      `<line x1="${padLeft}" y1="${y.toFixed(1)}" x2="${width - padRight}" y2="${y.toFixed(1)}" ` +
        `stroke="${esc(guide.color || themeColor("--text-faint", "#9b9a97"))}" stroke-width="1" ` +
        `stroke-dasharray="${guide.dashed === false ? "0" : "4 4"}" opacity="0.8" />`
    );
    if (guide.label) {
      parts.push(
        `<text class="axis-label" x="${width - padRight}" y="${(y - 5).toFixed(1)}" ` +
          `text-anchor="end">${esc(guide.label)}</text>`
      );
    }
  });

  // 面积 + 折线
  const defs = [];
  series.forEach((item, index) => {
    const values = item.values.map((value) => Number(value));
    const points = values.map((value, i) => ({ x: xFor(i), y: yFor(value) }));
    const path = smoothLinePath(points);
    if (!path) return;
    if (item.area) {
      const gradientId = `chart-grad-${(chartGradientSeq += 1)}`;
      const baseY = yFor(domainMin);
      defs.push(
        `<linearGradient id="${gradientId}" x1="0" y1="0" x2="0" y2="1">` +
          `<stop offset="0%" stop-color="${esc(item.color)}" stop-opacity="0.28" />` +
          `<stop offset="100%" stop-color="${esc(item.color)}" stop-opacity="0.01" />` +
          `</linearGradient>`
      );
      parts.push(
        `<path d="${path}L${points[points.length - 1].x.toFixed(2)},${baseY.toFixed(2)}` +
          `L${points[0].x.toFixed(2)},${baseY.toFixed(2)}Z" fill="url(#${gradientId})" />`
      );
    }
    parts.push(
      `<path d="${path}" fill="none" stroke="${esc(item.color)}" ` +
        `stroke-width="${Number(item.width || 2)}" stroke-linecap="round" stroke-linejoin="round" ` +
        `${item.dashed ? 'stroke-dasharray="5 4" ' : ""}${item.opacity ? `opacity="${item.opacity}"` : ""}/>`
    );
    // 终点小圆点：让「当前值」有落点
    const last = points[points.length - 1];
    if (last && index < 3) {
      parts.push(
        `<circle class="series-dot" cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="3" fill="${esc(
          item.color
        )}" />`
      );
    }
  });

  // 单点数据：曲线不可见，补一个点让数值有落点
  if (count === 1) {
    series.forEach((item) => {
      parts.push(
        `<circle class="series-dot" cx="${xFor(0).toFixed(1)}" cy="${yFor(
          Number(item.values[0])
        ).toFixed(1)}" r="3.5" fill="${esc(item.color)}" />`
      );
    });
  }

  parts.push(
    `<line class="crosshair" id="chart-crosshair" x1="0" y1="${padTop}" x2="0" y2="${
      padTop + plotH
    }" visibility="hidden" />`
  );
  const focusDots = series
    .map(
      (item, index) =>
        `<circle class="series-dot" data-chart-focus="${index}" r="4" fill="${esc(
          item.color
        )}" visibility="hidden" />`
    )
    .join("");
  parts.push(focusDots);
  parts.push(
    `<rect id="chart-hit" x="${padLeft}" y="${padTop}" width="${plotW}" height="${plotH}" ` +
      `fill="transparent" style="cursor:crosshair" />`
  );

  svg.innerHTML = defs.length ? `<defs>${defs.join("")}</defs>${parts.join("")}` : parts.join("");

  // 交互：十字线 + tooltip（与 cost_control 的 hover 读数一致）
  const tip = chartTooltip(svg.parentElement);
  const hit = svg.querySelector("#chart-hit");
  const crosshair = svg.querySelector("#chart-crosshair");
  const dots = Array.from(svg.querySelectorAll("[data-chart-focus]"));
  const hide = () => {
    tip.classList.remove("show");
    if (crosshair) crosshair.setAttribute("visibility", "hidden");
    dots.forEach((dot) => dot.setAttribute("visibility", "hidden"));
  };
  svg.onmouseleave = hide;
  if (!hit) return;
  svg.onmousemove = (event) => {
    const rect = svg.getBoundingClientRect();
    if (!rect.width) return;
    const scale = width / rect.width;
    const localX = (event.clientX - rect.left) * scale;
    const ratio = plotW <= 0 ? 0 : (localX - padLeft) / plotW;
    const index = Math.max(0, Math.min(count - 1, Math.round(ratio * (count - 1))));
    if (ratio < -0.08 || ratio > 1.08) {
      hide();
      return;
    }
    const x = xFor(index);
    if (crosshair) {
      crosshair.setAttribute("x1", x.toFixed(1));
      crosshair.setAttribute("x2", x.toFixed(1));
      crosshair.setAttribute("visibility", "visible");
    }
    dots.forEach((dot, seriesIndex) => {
      const item = series[seriesIndex];
      const value = item && Number(item.values[index]);
      if (!item || !Number.isFinite(value)) {
        dot.setAttribute("visibility", "hidden");
        return;
      }
      dot.setAttribute("cx", x.toFixed(1));
      dot.setAttribute("cy", yFor(value).toFixed(1));
      dot.setAttribute("visibility", "visible");
    });
    const rawLabel = labels[index] === undefined ? "" : labels[index];
    const title = config.tipTitle ? config.tipTitle(rawLabel, index) : String(rawLabel);
    const rows = series
      .map((item) => {
        const value = Number(item.values[index]);
        if (!Number.isFinite(value)) return "";
        const formatted = config.tipFormat
          ? config.tipFormat(value, item, index)
          : yFormat(value);
        return (
          `<div class="tip-row"><span><i class="tip-swatch" style="background:${esc(
            item.color
          )}"></i>${esc(item.name || "")}</span>` +
          `<span class="tip-val">${esc(formatted)}</span></div>`
        );
      })
      .join("");
    tip.innerHTML = `<div class="tip-head">${esc(title)}</div>${rows}`;
    tip.classList.add("show");
    const boxRect = svg.parentElement.getBoundingClientRect();
    const svgRect = svg.getBoundingClientRect();
    const screenX = svgRect.left - boxRect.left + (x / width) * svgRect.width;
    const screenY = event.clientY - boxRect.top;
    const tipWidth = tip.offsetWidth || 160;
    let left = screenX + 14;
    if (left + tipWidth > boxRect.width - 8) left = screenX - tipWidth - 14;
    tip.style.left = `${Math.max(8, left)}px`;
    tip.style.top = `${Math.max(8, Math.min(screenY + 12, boxRect.height - 60))}px`;
  };
}

/* ---------------------------------------------------------------------- */
/* 导航分组折叠 + 标签页                                                   */
/* ---------------------------------------------------------------------- */

const NAV_GROUPS_KEY = "super-astrbot-nav-groups";

function bindNavGroups() {
  let collapsed = [];
  try {
    collapsed = JSON.parse(window.localStorage.getItem(NAV_GROUPS_KEY) || "[]");
  } catch (error) {
    collapsed = [];
  }
  document.querySelectorAll(".nav-group").forEach((group) => {
    const key = group.dataset.group;
    if (!key) return;
    const head = group.querySelector(".nav-group-head");
    if (!head) return;
    const isCollapsed = collapsed.includes(key);
    group.classList.toggle("collapsed", isCollapsed);
    head.setAttribute("aria-expanded", isCollapsed ? "false" : "true");
    head.addEventListener("click", () => {
      const next = !group.classList.contains("collapsed");
      group.classList.toggle("collapsed", next);
      head.setAttribute("aria-expanded", next ? "false" : "true");
      const current = new Set(
        Array.from(document.querySelectorAll(".nav-group.collapsed")).map((node) => node.dataset.group)
      );
      try {
        window.localStorage.setItem(NAV_GROUPS_KEY, JSON.stringify(Array.from(current)));
      } catch (error) {
        /* 隐私模式忽略 */
      }
    });
  });
}

/** 切页时自动展开目标页所在分组：折叠状态不该把用户挡在门外。 */
function revealNavGroup(page) {
  const item = document.querySelector(`.nav-item[data-page="${CSS.escape(page)}"]`);
  if (!item) return;
  const group = item.closest(".nav-group");
  if (!group || !group.classList.contains("collapsed")) return;
  group.classList.remove("collapsed");
  const head = group.querySelector(".nav-group-head");
  if (head) head.setAttribute("aria-expanded", "true");
  const current = new Set(
    Array.from(document.querySelectorAll(".nav-group.collapsed")).map((node) => node.dataset.group)
  );
  try {
    window.localStorage.setItem(NAV_GROUPS_KEY, JSON.stringify(Array.from(current)));
  } catch (error) {
    /* 忽略 */
  }
}

/** 图标栏模式下导航文字全部隐藏：给分组头与导航项补 title 悬停提示。
 *  必须在 applyStaticI18n 之后调用（读的是当前语言的标签文本），
 *  语言切换时同样要重新执行，否则 title 会停留在旧语言。 */
function refreshNavTitles() {
  document.querySelectorAll(".nav-group-head, .nav-item").forEach((node) => {
    const label = node.querySelector(".nav-label");
    const text = (label && label.textContent ? label.textContent : "").trim();
    if (text) node.title = text;
    else node.removeAttribute("title");
  });
}

/* ---------------------------------------------------------------------- */
/* 窄屏侧栏抽屉                                                            */
/* ---------------------------------------------------------------------- */

const NAV_MEDIA = "(max-width: 980px)";
const NAV_COLLAPSE_KEY = "super-astrbot-nav-collapsed";

/** 打开 / 收起窄屏侧栏抽屉；桌面端调用是安全的空操作。 */
function setNavOpen(open) {
  const app = document.querySelector(".app");
  const toggle = $("nav-toggle");
  const backdrop = $("sidebar-backdrop");
  const shouldOpen = Boolean(open) && window.matchMedia(NAV_MEDIA).matches;
  if (app) app.classList.toggle("nav-open", shouldOpen);
  if (toggle) toggle.setAttribute("aria-expanded", shouldOpen ? "true" : "false");
  if (backdrop) backdrop.hidden = !shouldOpen;
  document.body.classList.toggle("nav-locked", shouldOpen);
}

/** 桌面端：把整条侧栏收起 / 展开（窄屏由抽屉接管）。 */
function setNavCollapsed(collapsed) {
  const app = document.querySelector(".app");
  if (app) app.classList.toggle("nav-collapsed", Boolean(collapsed));
  const toggle = $("nav-toggle");
  if (toggle) toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
  try {
    window.localStorage.setItem(NAV_COLLAPSE_KEY, collapsed ? "1" : "0");
  } catch (error) {
    /* 隐私模式 / sandbox iframe 下忽略 */
  }
}

function bindSidebar() {
  const toggle = $("nav-toggle");
  const backdrop = $("sidebar-backdrop");
  if (toggle) {
    toggle.addEventListener("click", () => {
      const app = document.querySelector(".app");
      // 窄屏切抽屉、桌面切整体收起——同一个汉堡按钮承担两种形态
      if (window.matchMedia(NAV_MEDIA).matches) {
        setNavOpen(!(app && app.classList.contains("nav-open")));
      } else {
        setNavCollapsed(!(app && app.classList.contains("nav-collapsed")));
      }
    });
  }
  if (backdrop) backdrop.addEventListener("click", () => setNavOpen(false));
  // 视口变宽后立即收起，避免遗留抽屉状态
  window.addEventListener("resize", () => {
    if (!window.matchMedia(NAV_MEDIA).matches) setNavOpen(false);
  });
  // 恢复上次的桌面收起状态（窄屏由抽屉逻辑接管，不套用）
  try {
    if (!window.matchMedia(NAV_MEDIA).matches) {
      setNavCollapsed(window.localStorage.getItem(NAV_COLLAPSE_KEY) === "1");
    }
  } catch (error) {
    /* 忽略 */
  }
}

/** 激活指定页内的某个标签页（供标签点击与徽标直达复用）。 */
function activateTab(pageId, tabId) {
  const container = document.getElementById(`page-${pageId}`);
  if (!container) return;
  container.querySelectorAll(".tabs .tab").forEach((node) => {
    node.classList.toggle("active", node.dataset.tab === tabId);
  });
  container.querySelectorAll(".tab-pane").forEach((pane) => {
    pane.classList.toggle("active", pane.id === tabId);
  });
}

function bindTabs() {
  const tabs = document.querySelectorAll(".tabs .tab");
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const page = tab.closest(".page");
      if (page) activateTab(page.id.replace(/^page-/, ""), tab.dataset.tab);
    });
  });
}

/** Notion 招牌「悬停出现拖拽手柄」：给每张卡片注入 ⋮⋮ 手柄。 */
function injectDragHandles() {
  document.querySelectorAll(".content .card").forEach((card) => {
    if (card.querySelector(":scope > .drag-handle")) return;
    const handle = document.createElement("span");
    handle.className = "drag-handle";
    handle.setAttribute("aria-hidden", "true");
    handle.textContent = "⋮⋮";
    card.insertBefore(handle, card.firstChild);
  });
}

/* ---------------------------------------------------------------------- */
/* 总览：编排流水线 + 融合健康                                             */
/* ---------------------------------------------------------------------- */

async function loadPipeline() {
  const flow = $("ov-flow");
  const summary = $("ov-pipeline-summary");
  if (!flow) return;
  try {
    const data = await apiGet("fusion/pipeline");
    const stages = data.stages || [];
    if (!stages.length) {
      renderSoftEmpty(flow, data.degraded || "编排流水线未装配");
      if (summary) summary.textContent = "";
      return;
    }
    flow.innerHTML = stages
      .map((stage) => {
        const detail = stage.detail || {};
        const hint = detail.hint || detail.error || "";
        return `<div class="step ${esc(stage.status || "on")}">
          <div class="n">${esc(stage.index)} ${esc(stage.status === "off" ? "未启用" : stage.status === "degraded" ? "降级" : "在线")}</div>
          <div class="t">${esc(stage.title)}</div>
          <div class="d">${esc(hint)}</div>
          <div class="pg clickable" data-goto="${esc(stage.target)}">前往 →</div>
        </div>`;
      })
      .join("");
    const info = data.summary || {};
    if (summary) {
      summary.textContent = `①→⑧：在线 ${info.on || 0} · 降级 ${info.degraded || 0} · 未启用 ${info.off || 0}`;
    }
  } catch (error) {
    renderError(flow, error);
  }
}

async function loadFusionHealth(targetId) {
  const target = $(targetId);
  if (!target) return;
  try {
    const data = await apiGet("monitor/fusion");
    const items = data.items || [];
    if (!items.length) {
      renderSoftEmpty(target, data.degraded || "融合模块未装配");
      return;
    }
    renderTable(
      target,
      [
        { title: "模块", render: (row) => `<span class="title">${esc(row.title)}</span>` },
        {
          title: "状态",
          render: (row) =>
            `<span class="pill ${row.status === "online" ? "on" : row.status === "degraded" ? "warn" : "off"}">${
              row.status === "online" ? "在线" : row.status === "degraded" ? "降级" : "未启用"
            }</span>`,
        },
        { title: "能力键", render: (row) => `<span class="mono muted">${esc(row.capability)}</span>` },
        { title: "详情", className: "content", render: (row) => esc(row.detail || "—") },
      ],
      items,
      { emptyText: "没有融合模块。" }
    );
    const summary = data.summary || {};
    const nav = $("nav-latrace");
    if (nav) {
      const latrace = items.find((item) => item.key === "latrace");
      nav.textContent = latrace
        ? latrace.status === "online"
          ? "就绪"
          : latrace.status === "degraded"
            ? "待回填"
            : "未启用"
        : "—";
    }
    if (targetId === "mt-fusion" && summary.degraded) {
      /* 监控页把降级数体现在提示里，避免只看表格漏掉 */
      $("mt-meta").textContent = `${$("mt-meta").textContent || ""}`.trim();
    }
  } catch (error) {
    renderError(target, error);
  }
}

/* ---------------------------------------------------------------------- */
/* 人格内核（PersonaForge 三层）                                           */
/* ---------------------------------------------------------------------- */

const forgeState = { snapshot: null, lastCustomMbti: "INFJ-T" };

/** 16 型 MBTI（四组二分维度，附中文惯用译名）。 */
const MBTI_TYPES = [
  ["INTJ", "建筑师"],
  ["INTP", "逻辑学家"],
  ["ENTJ", "指挥官"],
  ["ENTP", "辩论家"],
  ["INFJ", "提倡者"],
  ["INFP", "调停者"],
  ["ENFJ", "主人公"],
  ["ENFP", "竞选者"],
  ["ISTJ", "物流师"],
  ["ISFJ", "守卫者"],
  ["ESTJ", "总经理"],
  ["ESFJ", "执政官"],
  ["ISTP", "鉴赏家"],
  ["ISFP", "探险家"],
  ["ESTP", "企业家"],
  ["ESFP", "表演者"],
];
const MBTI_CUSTOM = "__custom__";

/**
 * 类型 → 大五基准值：只映射四个二分维度（E/I、S/N、T/F、J/P），
 * 神经质不赋值（MBTI 没有对应维度，留给用户自己调）。
 * 选择类型只是「填好起点」，之后任何滑块改动都会归位自定义。
 */
function mbtiPreset(code) {
  const text = String(code || "").toUpperCase();
  if (!/^[EI][SN][TF][JP]/.test(text)) return null;
  return {
    extraversion: text[0] === "E" ? 0.72 : 0.3,
    openness: text[1] === "N" ? 0.72 : 0.34,
    agreeableness: text[2] === "F" ? 0.72 : 0.34,
    conscientiousness: text[3] === "J" ? 0.72 : 0.34,
  };
}

function baseMbtiOf(value) {
  const text = String(value || "").trim().toUpperCase();
  const match = text.match(/^[EI][SN][TF][JP]/);
  return match ? match[0] : "";
}

function fillMbtiSelect(current) {
  const select = $("pf-mbti");
  if (!select) return "";
  const base = baseMbtiOf(current);
  const normalized = String(current || "").trim().toUpperCase();
  // 只把「恰好四字母」的取值视为内置 16 型；INFJ-T / 手写标签归入自定义，
  // 避免保存时把用户的后缀或备注悄悄改掉。
  const known = MBTI_TYPES.some(([code]) => code === normalized);
  select.innerHTML =
    MBTI_TYPES.map(
      ([code, name]) =>
        `<option value="${code}"${code === base ? " selected" : ""}>${code} · ${esc(name)}</option>`
    ).join("") +
    `<option value="${MBTI_CUSTOM}"${known ? "" : " selected"}>${esc(
      t("forge.mbtiCustom")
    )}…</option>`;
  const customWrap = $("pf-mbti-custom-field");
  const customInput = $("pf-mbti-custom");
  if (customWrap && customInput) {
    customWrap.hidden = known;
    customInput.value = known ? (current || base) : String(current || "");
    if (!known && !String(current || "").trim()) {
      select.value = MBTI_CUSTOM;
      customWrap.hidden = false;
    }
  }
  return known ? base : MBTI_CUSTOM;
}

/** 滑块一改就把 MBTI 选择器归位「自定义」，并把原类型文本留给自定义输入框。 */
function switchMbtiToCustom() {
  const select = $("pf-mbti");
  const wrap = $("pf-mbti-custom-field");
  const input = $("pf-mbti-custom");
  if (!select || !wrap || !input) return;
  if (select.value === MBTI_CUSTOM) return;
  forgeState.lastCustomMbti = select.value;
  input.value = select.value;
  select.value = MBTI_CUSTOM;
  wrap.hidden = false;
}

/** 选中预设类型时把四个维度的基准值写进滑块。 */
function applyMbtiPreset(code) {
  const preset = mbtiPreset(code);
  if (!preset) return;
  document.querySelectorAll("[data-forge-axis]").forEach((input) => {
    const axis = input.dataset.forgeAxis;
    if (!(axis in preset)) return;
    const percent = Math.round(preset[axis] * 100);
    input.value = String(percent);
    const chip = document.querySelector(
      `[data-forge-axis-value="${CSS.escape(axis)}"]`
    );
    if (chip) chip.textContent = (percent / 100).toFixed(2);
  });
}

async function loadForge() {
  try {
    const snapshot = await apiGet("persona/forge");
    forgeState.snapshot = snapshot;
    renderForge(snapshot);
  } catch (error) {
    renderError($("pf-meta"), error);
  }
}

function forgeDial(axis, label, value) {
  const percent = Math.round(Number(value || 0) * 100);
  return `<div class="dial">
    <span class="name">${esc(label)}</span>
    <input type="range" data-forge-axis="${esc(axis)}" min="0" max="100" step="1" value="${percent}" />
    <span class="val mono" data-forge-axis-value="${esc(axis)}">${(percent / 100).toFixed(2)}</span>
  </div>`;
}

function fillSelect(id, options, labels, current) {
  const node = $(id);
  if (!node) return;
  node.innerHTML = options
    .map(
      (option) =>
        `<option value="${esc(option)}"${option === current ? " selected" : ""}>${esc(
          labels[option] || option
        )}</option>`
    )
    .join("");
}

function renderForge(snapshot) {
  const profile = snapshot.profile;
  if (!profile) {
    renderSoftEmpty($("pf-meta"), snapshot.degraded || "三层人格未装配");
    return;
  }
  const meta = snapshot.meta || {};
  const labels = snapshot.labels || {};
  renderStats($("pf-meta"), [
    ["双过程内省", meta.introspection_enabled ? "开启" : "关闭"],
    ["当前心情", profile.dynamic_state.current_mood || "—"],
    ["能量值", `${profile.dynamic_state.energy_level}/100`],
    ["已建关系", `${meta.relationships || 0} 位群友`],
    ["内省次数", meta.introspection_count || 0],
    ["最近保存", meta.updated_at ? fmtTime(meta.updated_at) : "—"],
  ]);

  // ① 核心特质
  const bigFive = profile.core_traits.big_five || {};
  fillMbtiSelect(profile.core_traits.mbti || "");
  fillSelect("pf-defense", Object.keys(labels.defense || {}), labels.defense || {}, profile.core_traits.defense_mechanism);
  $("pf-core").innerHTML = (snapshot.axes || [])
    .map((axis) => forgeDial(axis, (labels.big_five || {})[axis] || axis, bigFive[axis]))
    .join("");
  $("pf-values").value = (profile.core_traits.values || []).join(", ");
  $("pf-interests").value = (profile.interests || []).join(", ");

  // ② 表层风格
  const style = profile.speaking_style || {};
  fillSelect("pf-sentence", Object.keys(labels.sentence || {}), labels.sentence || {}, style.sentence_length);
  fillSelect("pf-vocabulary", Object.keys(labels.vocabulary || {}), labels.vocabulary || {}, style.vocabulary_level);
  fillSelect("pf-punctuation", Object.keys(labels.punctuation || {}), labels.punctuation || {}, style.punctuation_habit);
  fillSelect("pf-emoji", Object.keys(labels.emoji || {}), labels.emoji || {}, style.emoji_frequency);
  $("pf-catchphrases").value = (style.catchphrases || []).join(", ");
  $("pf-tone-markers").value = (style.tone_markers || []).join(", ");

  // ③ 动态状态
  const state = profile.dynamic_state || {};
  $("pf-mood").value = state.current_mood || "";
  const energy = Number(state.energy_level || 0);
  $("pf-energy").value = String(energy);
  $("pf-energy-value").textContent = String(energy);

  const relations = Object.entries(state.relationship_map || {});
  renderTable(
    $("pf-relations"),
    [
      { title: "对象", render: (row) => `<span class="mono">${esc(row.target)}</span>` },
      { title: "亲密度", className: "num", render: (row) => esc(num(row.intimacy, 1)) },
      { title: "历史摘要", className: "content", render: (row) => esc(row.history_summary || "—") },
    ],
    relations.map(([target, info]) => ({ target, ...info })),
    { emptyText: "还没有互动记录（聊过天之后关系会在这里累积）。" }
  );

  $("pf-monologue-state").textContent = meta.introspection_enabled
    ? `双过程内省已开启${meta.last_introspection_at ? ` · 上次 ${fmtTime(meta.last_introspection_at)}` : ""}`
    : "双过程内省关闭（功能页可开）";
  $("pf-text").textContent = snapshot.profile_text || "—";
}

function forgePatchFromForm() {
  const bigFive = {};
  document.querySelectorAll("[data-forge-axis]").forEach((input) => {
    bigFive[input.dataset.forgeAxis] = Number(input.value) / 100;
  });
  const mbtiSelect = $("pf-mbti");
  const mbtiValue =
    mbtiSelect && mbtiSelect.value !== MBTI_CUSTOM
      ? mbtiSelect.value
      : ($("pf-mbti-custom") && $("pf-mbti-custom").value.trim()) || "INFJ-T";
  return {
    core_traits: {
      mbti: mbtiValue,
      big_five: bigFive,
      values: splitList($("pf-values").value),
      defense_mechanism: $("pf-defense").value,
    },
    speaking_style: {
      sentence_length: $("pf-sentence").value,
      vocabulary_level: $("pf-vocabulary").value,
      punctuation_habit: $("pf-punctuation").value,
      emoji_frequency: $("pf-emoji").value,
      catchphrases: splitList($("pf-catchphrases").value),
      tone_markers: splitList($("pf-tone-markers").value),
    },
    dynamic_state: {
      current_mood: $("pf-mood").value.trim() || "平静",
      energy_level: Number($("pf-energy").value),
    },
    interests: splitList($("pf-interests").value),
  };
}

async function saveForge(button) {
  if (button) button.disabled = true;
  try {
    const result = await apiPost("persona/forge-update", {
      action: "update",
      patch: forgePatchFromForm(),
    });
    toast(result.message || t("forge.saved"), "ok");
    if (result.snapshot) {
      forgeState.snapshot = result.snapshot;
      renderForge(result.snapshot);
    }
  } catch (error) {
    toast(error.message || String(error), "err");
  } finally {
    if (button) button.disabled = false;
  }
}

async function resetForge() {
  confirmRequest(
    t("forge.reset"),
    "会把三层人格恢复为出厂画像（当前数值不再保留），确定继续吗？",
    async () => {
      try {
        const result = await apiPost("persona/forge-update", { action: "reset" });
        toast(result.message || t("forge.resetDone"), "ok");
        if (result.snapshot) renderForge(result.snapshot);
      } catch (error) {
        toast(error.message || String(error), "err");
      }
    }
  );
}

/* ---------------------------------------------------------------------- */
/* 演化轨迹（character-sim）                                               */
/* ---------------------------------------------------------------------- */

const RADAR_AXES = [
  "openness",
  "conscientiousness",
  "extraversion",
  "agreeableness",
  "emotional_stability",
  "warmth",
  "assertiveness",
  "humor_inclination",
  "interest_breadth",
];

const DRIFT_COLORS = [
  "#2383e2",
  "#d44c47",
  "#0f7b6c",
  "#a67c00",
  "#8250df",
  "#337ea9",
  "#eb5757",
  "#4dab9a",
  "#bf6b3f",
];

async function loadEvolution() {
  try {
    const data = await apiGet("persona/evolution");
    if (data.degraded) {
      renderSoftEmpty($("pe-meta"), data.degraded);
      return;
    }
    const stats = data.stats || {};
    renderStats($("pe-meta"), [
      ["事件总数", stats.total],
      ["近 7 天", stats.recent],
      ["里程碑", stats.milestones],
      ["主要经验", (stats.by_experience || [])[0] ? `${(stats.by_experience || [])[0].label}×${(stats.by_experience || [])[0].count}` : "—"],
      ["雷达轴数", (data.radar || {}).axes ? (data.radar || {}).axes.length : 0],
      ["统计窗口", `${stats.window_days || 7} 天`],
    ]);
    drawRadar($("pe-radar"), data.radar || {});
    drawDrift($("pe-drift"), data.drift || {}, $("pe-drift-legend"));
    const timeline = data.timeline || [];
    const target = $("pe-timeline");
    const timelineMeta = $("pe-timeline-meta");
    if (timelineMeta) {
      timelineMeta.textContent = `${timeline.length} 条事件 · 里程碑 ${stats.milestones ?? 0}`;
    }
    if (!timeline.length) {
      renderSoftEmpty(target, "还没有演化事件（聊天里出现情绪 / 冲突 / 高光等信号后会自动记录）。");
      return;
    }
    target.innerHTML = timeline
      .map((item, index) => {
        const deltas = Object.entries(item.delta_labels || {})
          .map(
            ([axis, value]) =>
              `<span class="tag">${esc(axis)} ${esc(signed(value))}</span>`
          )
          .join("");
        return `<div class="ev ${esc(item.kind)}" data-pe-idx="${index}" role="button" tabindex="0">
          <div class="when">${esc(fmtTime(item.created_at))}</div>
          <div class="dot-mark"></div>
          <div class="what">
            <div class="ev-head">
              <span class="pill ${item.kind === "milestone" ? "warn" : "info"}">${esc(
                item.kind === "milestone" ? "里程碑" : item.label || item.kind
              )}</span>
              <span class="ev-summary">${esc(truncate(item.summary || "", 80))}</span>
            </div>
            ${deltas ? `<div class="ev-deltas muted">特质漂移：${deltas}</div>` : ""}
          </div>
        </div>`;
      })
      .join("");
    // 点击任意演化事件 → 记忆页同款侧边弹窗（peek-panel）
    target.querySelectorAll(".ev").forEach((row) => {
      const item = timeline[Number(row.dataset.peIdx || 0)];
      if (!item) return;
      const open = () => {
        peekState.type = "evolution";
        peekState.item = item;
        peekState.isEditing = false;
        renderEvolutionPeek(item);
        openPeekPanel(false);
      };
      row.addEventListener("click", open);
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          open();
        }
      });
    });
  } catch (error) {
    renderError($("pe-meta"), error);
  }
}

function drawRadar(svg, radar) {
  if (!svg) return;
  svg.innerHTML = "";
  svg.setAttribute("viewBox", "0 0 560 560");
  const values = radar.values || {};
  const labels = radar.labels || {};
  const centerX = 280;
  const centerY = 274;
  const radius = 178;
  const axes = RADAR_AXES.filter((axis) => axis in labels || axis in values);
  const meta = $("pe-radar-meta");
  if (!axes.length) {
    const empty = svgEl("text", {
      x: centerX,
      y: centerY,
      class: "axis-label",
      "text-anchor": "middle",
    });
    empty.textContent = "暂无画像数据";
    svg.appendChild(empty);
    if (meta) meta.textContent = "—";
    return;
  }
  if (meta) {
    const numbers = axes.map((axis) => Math.max(0, Math.min(1, Number(values[axis] || 0))));
    const average = numbers.reduce((sum, value) => sum + value, 0) / Math.max(1, numbers.length);
    const peakIndex = numbers.indexOf(Math.max(...numbers));
    meta.textContent = `均值 ${average.toFixed(2)} · 最高：${labels[axes[peakIndex]] || axes[peakIndex]}`;
  }

  const gridColor = themeColor("--chart-grid", "rgba(55,53,47,0.12)");
  const textColor = themeColor("--text-dim", "#787774");
  const faint = themeColor("--text-faint", "#9b9a97");
  const accent = themeColor("--accent", "#2383e2");
  const panel = themeColor("--panel", "#ffffff");
  const gradientId = `radar-fill-${(chartGradientSeq += 1)}`;
  const defs = svgEl("defs");
  const gradient = svgEl("radialGradient", { id: gradientId, cx: "50%", cy: "50%", r: "65%" });
  gradient.appendChild(svgEl("stop", { offset: "0%", "stop-color": accent, "stop-opacity": "0.34" }));
  gradient.appendChild(svgEl("stop", { offset: "100%", "stop-color": accent, "stop-opacity": "0.10" }));
  defs.appendChild(gradient);
  svg.appendChild(defs);

  // 4 圈网格 + 轴线
  [0.25, 0.5, 0.75, 1].forEach((ratio) => {
    const points = axes
      .map((axis, index) => {
        const angle = (Math.PI * 2 * index) / axes.length - Math.PI / 2;
        const r = radius * ratio;
        return `${(centerX + r * Math.cos(angle)).toFixed(1)},${(centerY + r * Math.sin(angle)).toFixed(1)}`;
      })
      .join(" ");
    svg.appendChild(
      svgEl("polygon", {
        points,
        fill: ratio === 1 ? themeColor("--bg-soft", "#f7f6f3") : "none",
        "fill-opacity": ratio === 1 ? 0.35 : 0,
        stroke: gridColor,
        "stroke-width": ratio === 1 ? 1.2 : 1,
      })
    );
    if (ratio === 1) {
      // 最外圈刻度值（沿 -90° 轴上方标注 25/50/75/100）
      [0.25, 0.5, 0.75, 1].forEach((tick) => {
        const tickY = centerY - radius * tick;
        const tickText = svgEl("text", {
          x: centerX + 6,
          y: (tickY + 3).toFixed(1),
          class: "axis-label",
          fill: faint,
          "font-size": "9",
        });
        tickText.textContent = String(Math.round(tick * 100));
        svg.appendChild(tickText);
      });
    }
  });
  axes.forEach((axis, index) => {
    const angle = (Math.PI * 2 * index) / axes.length - Math.PI / 2;
    const x2 = centerX + radius * Math.cos(angle);
    const y2 = centerY + radius * Math.sin(angle);
    svg.appendChild(
      svgEl("line", {
        x1: centerX,
        y1: centerY,
        x2: x2.toFixed(1),
        y2: y2.toFixed(1),
        stroke: gridColor,
        "stroke-width": 1,
      })
    );
    const labelRadius = radius + 28;
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);
    const anchor = cos > 0.35 ? "start" : cos < -0.35 ? "end" : "middle";
    const value = Math.max(0, Math.min(1, Number(values[axis] || 0)));
    const label = svgEl("text", {
      x: (centerX + labelRadius * cos).toFixed(1),
      y: (centerY + labelRadius * sin + (sin > 0.4 ? 8 : sin < -0.4 ? -5 : 4)).toFixed(1),
      class: "axis-label",
      fill: textColor,
      "font-size": "12",
      "text-anchor": anchor,
    });
    // 标签与数值合成一行：9 个轴在窄侧栏里分两行会互相压字
    label.textContent = `${labels[axis] || axis} ${value.toFixed(2)}`;
    svg.appendChild(label);
  });

  // 数值多边形
  const points = axes
    .map((axis, index) => {
      const angle = (Math.PI * 2 * index) / axes.length - Math.PI / 2;
      const value = Math.max(0, Math.min(1, Number(values[axis] || 0)));
      const r = radius * value;
      return {
        x: centerX + r * Math.cos(angle),
        y: centerY + r * Math.sin(angle),
      };
    });
  svg.appendChild(
    svgEl("polygon", {
      points: points.map((point) => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(" "),
      fill: `url(#${gradientId})`,
      stroke: accent,
      "stroke-width": 2.2,
      "stroke-linejoin": "round",
    })
  );
  points.forEach((point, index) => {
    svg.appendChild(
      svgEl("circle", {
        cx: point.x.toFixed(1),
        cy: point.y.toFixed(1),
        r: 3.6,
        fill: accent,
        stroke: panel,
        "stroke-width": 1.6,
      })
    );
    const value = Math.max(0, Math.min(1, Number(values[axes[index]] || 0)));
    const title = svgEl("title");
    title.textContent = `${labels[axes[index]] || axes[index]}：${value.toFixed(2)}`;
    svg.lastChild.appendChild(title);
  });
  // 中心锚点 + 图名
  svg.appendChild(svgEl("circle", { cx: centerX, cy: centerY, r: 2, fill: faint, opacity: 0.7 }));
  const caption = svgEl("text", {
    x: centerX,
    y: centerY + radius + 48,
    class: "axis-label",
    fill: faint,
    "text-anchor": "middle",
  });
  caption.textContent = "人格画像 · 9 轴";
  svg.appendChild(caption);
}

/** 把后端「有事件的日期」补成连续日期序列，曲线才不会在跳日处骗人。 */
function fillDriftDays(days, axesMap) {
  if (!days.length) return { days: [], axes: {} };
  const sorted = [...days].sort();
  const start = new Date(`${sorted[0]}T00:00:00`);
  const end = new Date(`${sorted[sorted.length - 1]}T00:00:00`);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
    return { days: sorted, axes: axesMap };
  }
  const filled = [];
  const cursor = new Date(start);
  let guard = 0;
  while (cursor <= end && guard < 370) {
    const pad = (n) => String(n).padStart(2, "0");
    filled.push(
      `${cursor.getFullYear()}-${pad(cursor.getMonth() + 1)}-${pad(cursor.getDate())}`
    );
    cursor.setDate(cursor.getDate() + 1);
    guard += 1;
  }
  return { days: filled, axes: axesMap };
}

function drawDrift(svg, drift, legendEl) {
  if (!svg) return;
  const meta = $("pe-drift-meta");
  const rawDays = drift.days || [];
  const axesMap = drift.axes || {};
  const labels = drift.labels || {};
  if (!rawDays.length) {
    drawLineChart(svg, {
      series: [],
      labels: [],
      height: 250,
      emptyText: "暂无漂移记录",
    });
    if (legendEl) legendEl.innerHTML = "";
    if (meta) meta.textContent = "—";
    return;
  }
  const filled = fillDriftDays(rawDays, axesMap);
  const days = filled.days;
  // 按「轴」重组成累计曲线（轴名取各日增量的键并集，缺日按 0 计）。
  const axisNames = [];
  rawDays.forEach((day) => {
    Object.keys(axesMap[day] || {}).forEach((axis) => {
      if (!axisNames.includes(axis)) axisNames.push(axis);
    });
  });
  const seriesData = {};
  axisNames.forEach((axis) => {
    let cumulative = 0;
    seriesData[axis] = days.map((day) => {
      cumulative += Number((axesMap[day] || {})[axis] || 0);
      return cumulative;
    });
  });
  // 只画真正发生过变化的轴；按末值绝对值排序，颜色分配稳定
  const activeAxes = axisNames
    .filter((axis) => seriesData[axis].some((value) => Math.abs(value) > 1e-9))
    .sort(
      (a, b) =>
        Math.abs(seriesData[b][seriesData[b].length - 1]) -
        Math.abs(seriesData[a][seriesData[a].length - 1])
    );
  const series = activeAxes.map((axis, index) => ({
    name: labels[axis] || axis,
    color: DRIFT_COLORS[index % DRIFT_COLORS.length],
    values: seriesData[axis],
    width: index === 0 ? 2.2 : 1.7,
    opacity: index < 5 ? 1 : 0.75,
  }));
  drawLineChart(svg, {
    series,
    labels: days,
    height: 250,
    zeroLine: true,
    yTicks: 4,
    yFormat: (value) => signed(Number(value)),
    xLabel: (label) => String(label).slice(5),
    guides: [{ value: 0, color: themeColor("--text-faint", "#9b9a97"), label: "0", dashed: true }],
    tipTitle: (label) => String(label),
    tipFormat: (value) => signed(Number(value)),
    emptyText: "暂无漂移记录",
  });
  if (legendEl) {
    legendEl.innerHTML = series
      .map(
        (item) =>
          `<span><i style="background:${item.color}"></i>${esc(item.name)}</span>`
      )
      .join("");
  }
  if (meta) {
    meta.textContent = `${days.length} 天 · ${series.length} 条轴`;
  }
}

/* ---------------------------------------------------------------------- */
/* 风格样本（群友档案 + 策略 + 表达样本）                                   */
/* ---------------------------------------------------------------------- */

const memberState = { members: [] };

async function loadStyleSamples() {
  await Promise.all([loadMembers(), loadStylePatterns()]);
}

async function loadMembers() {
  try {
    const data = await apiGet("members/list");
    const members = data.members || [];
    memberState.members = members;
    const stability = data.stability || {};
    const meta = $("ss-member-meta");
    if (meta) {
      meta.textContent = `群友 ${members.length} 位 · 标识稳定 ${stability.stable || 0} / 不稳定 ${stability.unstable || 0}`;
    }
    renderTable(
      $("ss-member-table"),
      [
        { title: "群友", render: (row) => `<span class="title">${esc(row.stable_name || row.sender_id)}</span>` },
        { title: "标识", render: (row) => `<span class="mono muted">${esc(row.sender_id)}</span>` },
        {
          title: "稳定性",
          render: (row) =>
            `<span class="pill ${row.stability === "stable" ? "on" : row.stability === "unstable" ? "err" : "off"}">${
              row.stability === "stable" ? "稳定" : row.stability === "unstable" ? "不稳定" : "未知"
            }</span>`,
        },
        { title: "好感度", className: "num", render: (row) => esc(row.affinity === null || row.affinity === undefined ? "—" : num(row.affinity, 2)) },
        { title: "记忆", className: "num", key: "memory_count" },
        { title: "关系", render: (row) => esc(row.relation || "—") },
        { title: "语气策略", render: (row) => esc(row.tone || "—") },
        { title: "来源", render: (row) => `<span class="muted">${esc(row.source || "未建档")}</span>` },
        { title: "最近互动", className: "num", render: (row) => esc(row.last_interact ? fmtTime(row.last_interact) : "—") },
        {
          title: "操作",
          className: "ops",
          render: (row) =>
            `<button class="link-btn" data-member-distill="${esc(row.sender_id)}">蒸馏档案</button>` +
            `<button class="link-btn" data-member-strategy="${esc(row.sender_id)}">编辑策略</button>`,
        },
      ],
      members,
      { emptyText: "还没有群友观测：让群友在群里说句话后，身份观测会自动建档。" }
    );

    const select = $("ss-strategy-member");
    if (select) {
      const current = select.value;
      select.innerHTML = members
        .map(
          (row) =>
            `<option value="${esc(row.sender_id)}">${esc(row.stable_name || row.sender_id)}（${esc(
              row.sender_id
            )}）</option>`
        )
        .join("");
      if (current && members.some((row) => row.sender_id === current)) select.value = current;
    }
    // 发送者筛选项来自 memory/facets（带记忆条数，口径与记忆表一致）
    let senderOptions = "";
    try {
      const facets = await apiGet("memory/facets");
      senderOptions = (facets.senders || [])
        .map(
          (row) =>
            `<option value="${esc(row.sender_id)}">${esc(row.sender_name || row.sender_id)}（${esc(
              row.count
            )}）</option>`
        )
        .join("");
    } catch (error) {
      senderOptions = members
        .map((row) => `<option value="${esc(row.sender_id)}">${esc(row.stable_name || row.sender_id)}</option>`)
        .join("");
    }
    ["mem-sender", "recall-sender"].forEach((id) => {
      const node = $(id);
      if (!node) return;
      const current = node.value;
      node.innerHTML = `<option value="">${esc(t("filter.allSenders"))}</option>${senderOptions}`;
      node.value = current;
    });
  } catch (error) {
    renderError($("ss-member-table"), error);
  }
}

async function loadStrategy(senderId) {
  const id = senderId || ($("ss-strategy-member") ? $("ss-strategy-member").value : "");
  if (!id) {
    toast(t("styleSamples.noMember"), "warn");
    return;
  }
  try {
    const data = await apiPost("members/strategy", { action: "get", sender_id: id });
    const row = data.strategy || {};
    $("ss-relation").value = row.relation || "";
    $("ss-tone").value = row.tone || "";
    $("ss-address").value = row.address_as || "";
    $("ss-topics").value = (row.topics || []).join(", ");
    $("ss-taboo").value = (row.taboo || []).join(", ");
    $("ss-strategy-meta").textContent = row.source
      ? `来源：${row.source}${row.updated_at ? ` · 更新于 ${fmtTime(row.updated_at)}` : ""}`
      : "该群友还没有策略（保存后即刻生效：只微调语气 / 称呼 / 话题 / 禁忌）";
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

async function saveStrategy() {
  const id = $("ss-strategy-member") ? $("ss-strategy-member").value : "";
  if (!id) {
    toast(t("styleSamples.noMember"), "warn");
    return;
  }
  try {
    const result = await apiPost("members/strategy", {
      action: "save",
      sender_id: id,
      relation: $("ss-relation").value.trim(),
      tone: $("ss-tone").value.trim(),
      address_as: $("ss-address").value.trim(),
      topics: splitList($("ss-topics").value),
      taboo: splitList($("ss-taboo").value),
      source: "manual",
    });
    toast(result.message || t("styleSamples.strategySaved"), "ok");
    await loadMembers();
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

async function deleteStrategy() {
  const id = $("ss-strategy-member") ? $("ss-strategy-member").value : "";
  if (!id) {
    toast(t("styleSamples.noMember"), "warn");
    return;
  }
  confirmRequest(t("action.delete"), `删除该群友的对话策略？（画像与记忆不受影响）`, async () => {
    try {
      const result = await apiPost("members/strategy", { action: "delete", sender_id: id });
      toast(result.message || t("styleSamples.strategyDeleted"), "ok");
      await loadMembers();
      await loadStrategy(id);
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  });
}

async function distillMember(senderId) {
  try {
    const result = await apiPost("members/strategy", { action: "distill", sender_id: senderId });
    toast(`${result.origin === "distilly:offline" ? "已接入离线蒸馏档案" : "已用在线样本自写档案"}`, "ok");
    await loadMembers();
    await loadStrategy(senderId);
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

async function distillAll() {
  try {
    const result = await apiPost("members/strategy", { action: "distill-all", sender_id: "-" });
    toast(`已为 ${result.distilled || 0} 位未建档群友生成档案`, "ok");
    await loadMembers();
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

async function loadStylePatterns() {
  try {
    const data = await apiGet("persona", { limit: 50 });
    renderTable(
      $("ss-pattern-table"),
      [
        {
          title: "场景",
          render: (row) =>
            `<span title="${esc(row.situation || "")}">${esc(
              truncate(row.situation || "", 40)
            )}</span>`,
        },
        {
          title: "表达",
          className: "content",
          render: (row) =>
            `<span title="${esc(row.expression || "")}">${esc(
              truncate(row.expression || "", 60)
            )}</span>`,
        },
        { title: "权重", className: "num", render: (row) => esc(num(row.weight, 2)) },
        { title: "命中", className: "num", key: "hits" },
        { title: "作用域", render: (row) => `<span class="muted mono">${esc(row.scope || "")}</span>` },
      ],
      data.style || [],
      { emptyText: "还没有学习到表达样本（可在功能页开启「风格模仿」并批准待审记录）。" }
    );
  } catch (error) {
    renderError($("ss-pattern-table"), error);
  }
}

/* ---------------------------------------------------------------------- */
/* 记忆：发送者 / 层级过滤（作用于本批最多 100 条）                         */
/* ---------------------------------------------------------------------- */

/* ---------------------------------------------------------------------- */
/* 记忆：发送者 / 层级过滤（服务端真过滤，翻页不会漏数据）                   */
/* ---------------------------------------------------------------------- */

async function loadMemories() {
  const sender = $("mem-sender") ? $("mem-sender").value : "";
  const tier = $("mem-tier") ? $("mem-tier").value : "";
  const target = $("mem-table");
  const cursor = state.memories;
  try {
    const result = await apiGet("memory/list", {
      offset: cursor.offset,
      limit: cursor.limit,
      status: cursor.status,
      kind: cursor.kind,
      keyword: cursor.keyword,
      sort: cursor.sort,
      // 后端按同一口径在 SQL 层过滤（与 tiers.classify 一致），
      // 不再是「本批最多 100 条」的客户端过滤。
      sender_id: sender,
      tier,
    });
    cursor.total = Number(result.total || 0);
    renderTable(target, memoryColumns(), result.items || [], {
      emptyText: "该筛选条件下没有记忆。",
      // 整行可点：长内容换行后点击行内空白也能打开详情
      rowAttrs: (row) => ` class="clickable" data-memory="${esc(row.id)}"`,
    });
  } catch (error) {
    renderError(target, error);
  }
  const from = cursor.total === 0 ? 0 : cursor.offset + 1;
  const to = Math.min(cursor.offset + cursor.limit, cursor.total);
  $("mem-page-info").textContent = `${from}-${to} / ${cursor.total}`;
  $("mem-prev").disabled = cursor.offset <= 0;
  $("mem-next").disabled = cursor.offset + cursor.limit >= cursor.total;
}

/* ---------------------------------------------------------------------- */
/* 检索：混合召回 + 证据链 + 图扩展                                        */
/* ---------------------------------------------------------------------- */

async function runRecall() {
  const query = $("recall-query").value.trim();
  const umo = $("recall-umo").value.trim();
  const senderId = $("recall-sender") ? $("recall-sender").value : "";
  const limit = Math.max(1, Math.min(20, Number($("recall-limit").value) || 5));
  const target = $("recall-table");
  const meta = $("recall-meta");

  if (!query) {
    meta.textContent = "请输入检索词。";
    renderEmpty(target, "请输入检索词。");
    return;
  }

  meta.textContent = "检索中…";
  renderEmpty(target, "检索中…");
  try {
    const result = await apiPost("memory/recall", { query, umo, sender_id: senderId, limit });
    const parts = [
      `命中 ${result.total || 0} 条`,
      `检索路：${result.routes || "—"}`,
      `耗时：${result.elapsed_ms !== undefined ? `${result.elapsed_ms}ms` : "—"}`,
    ];
    if (result.sender_id) parts.push(`发送者过滤：${result.sender_id}（本页过滤掉 ${result.filtered_out || 0} 条）`);
    if (result.tkg) parts.push("已附时序图谱证据链");
    if ((result.expanded || []).length) parts.push(`图扩展补充 ${result.expanded.length} 条`);
    if (result.rerank) parts.push(result.rerank);
    if (result.degraded) parts.push(`提示：${result.degraded}`);
    meta.textContent = parts.join("　|　");

    const rows = [...(result.items || []), ...(result.expanded || [])];
    renderTable(
      target,
      [
        { title: "#", key: "id", className: "num" },
        {
          title: "内容",
          className: "content",
          render: (row) =>
            `<span class="clickable" data-memory="${esc(row.id)}" title="${esc(
              row.content
            )}">${esc(truncate(row.content, 160))}</span>`,
        },
        { title: "发送者", render: (row) => esc(row.sender_name || row.sender_id || "—") },
        {
          title: "最终分",
          className: "num",
          render: (row) => esc(row.score === null || row.score === undefined ? "—" : num(row.score, 3)),
        },
        {
          title: "Provenance",
          className: "content",
          render: (row) => {
            if (row.source === "tkg-expand") {
              return `<span class="muted">图扩展：${esc(row.via || "")}</span>`;
            }
            const entities = ((row.provenance || {}).entities || []).join("、");
            const chips = [row.match ? esc(row.match) : "", entities ? `实体：${esc(entities)}` : ""].filter(Boolean);
            return chips.length ? `<span class="muted">${chips.join("　")}</span>` : `<span class="muted">—</span>`;
          },
        },
      ],
      rows,
      { emptyText: "没有命中任何记忆。" }
    );
  } catch (error) {
    meta.textContent = "";
    renderError(target, error);
  }
}

/* ---------------------------------------------------------------------- */
/* 记忆后端：后端状态 + 三级占比 + 衰减曲线                                */
/* ---------------------------------------------------------------------- */

const BACKEND_PILL = { online: "on", degraded: "warn", off: "off", "monitor-only": "info" };

async function loadMemoryBackend() {
  try {
    const data = await apiGet("memory/backends");
    const backends = data.backends || [];
    renderTable(
      $("mb-backends"),
      [
        { title: "后端", render: (row) => `<span class="title">${esc(row.title)}</span>` },
        {
          title: "状态",
          render: (row) =>
            `<span class="pill ${BACKEND_PILL[row.status] || "off"}">${
              row.status === "online"
                ? "就绪"
                : row.status === "degraded"
                  ? "降级"
                  : row.status === "monitor-only"
                    ? "仅展示"
                    : "未启用"
            }</span>`,
        },
        { title: "详情", className: "content", render: (row) => esc(row.detail || "—") },
      ],
      backends,
      { emptyText: data.degraded || "没有可用的记忆后端。" }
    );
    $("mb-meta").textContent = `当前生效后端：${data.active_backend === "latrace" ? "LATRACE 时序图谱（进程内）" : "本地 SQLite"}`;

    // 三级占比：走专用路由（含每层的样本与门槛说明）
    let tiers = [];
    try {
      const tierData = await apiGet("memory/tiers", { samples: 5 });
      tiers = tierData.tiers || [];
    } catch (error) {
      tiers = ((data.tiers_detail || {}).tiers) || [];
    }
    renderTable(
      $("mb-tiers"),
      [
        { title: "层级", render: (row) => `${tierPill(row.tier)} ${esc(row.label)}` },
        { title: "条数", className: "num", key: "count" },
        { title: "占比", className: "num", render: (row) => esc(asPct(row.share)) },
        { title: "说明", className: "content", render: (row) => esc(row.hint || "") },
      ],
      tiers,
      { emptyText: "还没有记忆，三级占比为空。" }
    );
    const decoded = await apiGet("memory/decay", { limit: 8 });
    // 曲线内的 threshold_pct 是模块默认值；面板以顶层配置值为准
    drawDecayCurve($("mb-decay"), {
      ...(decoded.curves || {}),
      threshold_pct: decoded.threshold_pct ?? (decoded.curves || {}).threshold_pct,
    });
    $("mb-decay-meta").textContent = decoded.degraded
      ? decoded.degraded
      : `默认强度 ${decoded.strength_days} 天 · 写回重要度：${decoded.write_back ? "开启" : "关闭"} · 接近遗忘阈值 ${decoded.threshold_pct}%`;
    const samples = decoded.samples || [];
    renderTable(
      $("mb-decay-table"),
      [
        { title: "#", key: "id", className: "num" },
        {
          title: "内容",
          className: "content",
          render: (row) =>
            `<span title="${esc(row.content)}">${esc(truncate(row.content, 80))}</span>`,
        },
        { title: "发送者", render: (row) => esc(row.sender_name || row.sender_id || "—") },
        { title: "保留率", className: "num", render: (row) => `<span class="${valClass(Number(row.retention || 0) / 100)}">${esc(num(row.retention, 1))}%</span>` },
        { title: "强度(天)", className: "num", render: (row) => esc(num(row.strength_days, 1)) },
        { title: "距上次活跃(天)", className: "num", render: (row) => esc(num(row.elapsed_days, 1)) },
      ],
      samples,
      { emptyText: decoded.degraded || "暂无临近遗忘的记忆。" }
    );
  } catch (error) {
    renderError($("mb-backends"), error);
  }
}

function drawDecayCurve(svg, curves) {
  if (!svg) return;
  const points = curves.points || [];
  const natural = curves.natural || [];
  const reviewed = curves.reviewed || [];
  if (!points.length) {
    drawLineChart(svg, {
      series: [],
      labels: [],
      height: 260,
      emptyText: "暂无衰减数据",
      padLeft: 52,
    });
    return;
  }
  const lookup = (rows) => {
    const map = new Map();
    (rows || []).forEach((item) => {
      const day = Number(item.day);
      const value = Number(item.retention);
      if (Number.isFinite(day) && Number.isFinite(value)) map.set(day, value);
    });
    return points.map((day) => (map.has(Number(day)) ? map.get(Number(day)) : 0));
  };
  const threshold = Number(curves.threshold_pct || 20);
  drawLineChart(svg, {
    series: [
      {
        name: t("backend.curveNatural"),
        color: themeColor("--red", "#d44c47"),
        values: lookup(natural),
        width: 2.2,
      },
      {
        name: t("backend.curveReviewed"),
        color: themeColor("--green", "#0f7b6c"),
        values: lookup(reviewed),
        width: 2.2,
      },
    ],
    labels: points.map((day) => `${day}d`),
    height: 260,
    yTicks: 4,
    yMin: 0,
    yMax: 100,
    yFormat: (value) => `${Math.round(Number(value))}%`,
    guides: [
      {
        value: threshold,
        color: themeColor("--text-faint", "#9b9a97"),
        label: `${threshold}%`,
        dashed: true,
      },
    ],
    tipTitle: (label) => `第 ${String(label).replace("d", "")} 天`,
    tipFormat: (value) => `${Number(value).toFixed(1)}%`,
    padLeft: 52,
    emptyText: "暂无衰减数据",
  });
}

/* ---------------------------------------------------------------------- */
/* 世界书（Lorebook）                                                      */
/* ---------------------------------------------------------------------- */

const worldbookState = { editingId: 0 };

function resetWorldbookEditor() {
  worldbookState.editingId = 0;
  $("wb-triggers").value = "";
  $("wb-priority").value = "5";
  $("wb-scope-type").value = "global";
  $("wb-scope-id").value = "";
  $("wb-enabled").value = "1";
  $("wb-content").value = "";
  $("wb-editor-meta").textContent = "新条目（保存后生效）";
}

async function loadWorldbook() {
  try {
    const data = await apiGet("memory/worldbook");
    const items = data.items || [];
    const stats = data.stats || {};
    renderTable(
      $("wb-table"),
      [
        { title: "#", key: "id", className: "num" },
        {
          title: "触发词",
          render: (row) =>
            (row.triggers || []).length
              ? (row.triggers || []).map((trigger) => `<span class="tag">${esc(trigger)}</span>`).join("")
              : `<span class="muted">手动条目</span>`,
        },
        {
          title: "注入内容",
          className: "content",
          render: (row) =>
            `<span title="${esc(row.content)}">${esc(truncate(row.content, 120))}</span>`,
        },
        { title: "作用域", render: (row) => `<span class="muted mono">${esc(row.scope)}</span>` },
        { title: "优先级", className: "num", key: "priority" },
        {
          title: "状态",
          render: (row) => `<span class="pill ${row.enabled ? "on" : "off"}">${row.enabled ? "启用" : "停用"}</span>`,
        },
        { title: "命中", className: "num", key: "hits" },
        {
          title: "操作",
          className: "ops",
          render: (row) =>
            `<button class="link-btn" data-worldbook-edit="${esc(row.id)}">编辑</button>` +
            `<button class="link-btn danger" data-worldbook-del="${esc(row.id)}">删除</button>`,
        },
      ],
      items,
      { emptyText: data.degraded || "还没有世界书条目（新增后按触发词自动注入）。" }
    );
    $("wb-editor-meta").textContent = `共 ${stats.entries || 0} 条 · 启用 ${stats.enabled || 0} 条 · 累计命中 ${stats.hits || 0} 次`;
    worldbookState.items = items;
  } catch (error) {
    renderError($("wb-table"), error);
  }
}

function editWorldbook(id) {
  const row = (worldbookState.items || []).find((item) => String(item.id) === String(id));
  if (!row) return;
  worldbookState.editingId = row.id;
  $("wb-triggers").value = (row.triggers || []).join(", ");
  $("wb-priority").value = String(row.priority);
  $("wb-scope-type").value = row.scope_type || "global";
  $("wb-scope-id").value = row.scope_id || "";
  $("wb-enabled").value = row.enabled ? "1" : "0";
  $("wb-content").value = row.content || "";
  $("wb-editor-meta").textContent = `编辑条目 #${row.id}`;
}

async function saveWorldbook() {
  const content = $("wb-content").value.trim();
  if (!content) {
    toast("注入内容不能为空", "warn");
    return;
  }
  const payload = {
    triggers: splitList($("wb-triggers").value),
    content,
    priority: Number($("wb-priority").value) || 5,
    scope_type: $("wb-scope-type").value,
    scope_id: $("wb-scope-id").value.trim(),
    enabled: $("wb-enabled").value === "1",
  };
  const endpoint = worldbookState.editingId ? "memory/worldbook-update" : "memory/worldbook-add";
  if (worldbookState.editingId) payload.id = worldbookState.editingId;
  try {
    const result = await apiPost(endpoint, payload);
    toast(result.message || t("worldbook.saved"), "ok");
    resetWorldbookEditor();
    await loadWorldbook();
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

async function deleteWorldbook(id) {
  confirmRequest(t("action.delete"), `删除世界书条目 #${id}？`, async () => {
    try {
      const result = await apiPost("memory/worldbook-del", { id: Number(id) });
      toast(result.message || t("worldbook.deleted"), "ok");
      await loadWorldbook();
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  });
}

/* ---------------------------------------------------------------------- */
/* 共情管线（CogEmp）                                                      */
/* ---------------------------------------------------------------------- */

async function loadEmpathy() {
  try {
    const data = await apiGet("empathy/config");
    // 事件流单独走 empathy/log：与配置解耦，可按会话过滤
    const logData = await apiGet("empathy/log", { limit: 50 }).catch(() => ({ items: [] }));
    const config = data.config || {};
    const stats = data.stats || {};
    empathyState.config = config;
    // 侧栏徽标：共情管线未装配或未开启时标注「未启用」
    const nav = $("nav-empathy");
    if (nav) nav.textContent = data.degraded || !config.enabled ? "未启用" : "就绪";
    renderStats($("ep-meta"), [
      ["开关", config.enabled ? "开启" : "关闭"],
      ["共情温度", config.temperature !== undefined ? num(config.temperature, 2) : "—"],
      ["强度门槛", config.min_intensity !== undefined ? num(config.min_intensity, 2) : "—"],
      ["近 24h 事件", stats.events || 0],
      ["阶段数", (config.stage_identify ? 1 : 0) + (config.stage_understand ? 1 : 0) + (config.stage_empathize ? 1 : 0)],
      ["注入上限", `${config.max_injected_chars || 0} 字`],
    ]);
    if ($("ep-stage-identify")) $("ep-stage-identify").checked = Boolean(config.stage_identify);
    if ($("ep-stage-understand")) $("ep-stage-understand").checked = Boolean(config.stage_understand);
    if ($("ep-stage-empathize")) $("ep-stage-empathize").checked = Boolean(config.stage_empathize);
    if ($("ep-temperature")) {
      const value = Math.round(Number(config.temperature || 0.55) * 100);
      $("ep-temperature").value = String(value);
      $("ep-temperature-value").textContent = (value / 100).toFixed(2);
    }
    const items = (logData.items && logData.items.length ? logData.items : data.items) || [];
    empathyState.items = items;
    renderTable(
      $("ep-log"),
      [
        {
          title: "时间",
          className: "num",
          render: (row) =>
            `<span class="clickable" data-empathy="${esc(row.id)}">${esc(fmtTime(row.created_at))}</span>`,
        },
        { title: "群友", render: (row) => esc(row.sender_name || row.sender_id || "—") },
        {
          title: "情绪",
          render: (row) => `<span class="pill ${row.emotion === "开心" || row.emotion === "感激" ? "on" : "warn"}">${esc(row.emotion || "—")}</span>`,
        },
        { title: "强度", className: "num", render: (row) => esc(num(row.intensity, 2)) },
        { title: "原因线索", render: (row) => esc((row.causes || []).join("、") || "—") },
        {
          title: "共情润色",
          className: "content",
          render: (row) =>
            `<span class="clickable" data-empathy="${esc(row.id)}" title="${esc(
              row.guidance || ""
            )}">${esc(truncate(row.guidance || "", 90))}</span>`,
        },
      ],
      items,
      {
        emptyText: data.degraded || "还没有共情事件（识别到情绪后会自动留痕）。",
        rowAttrs: (row) => ` class="clickable" data-empathy="${esc(row.id)}"`,
      }
    );
  } catch (error) {
    renderError($("ep-meta"), error);
  }
}

async function saveEmpathy() {
  try {
    const payload = {
      stage_identify: $("ep-stage-identify").checked,
      stage_understand: $("ep-stage-understand").checked,
      stage_empathize: $("ep-stage-empathize").checked,
      temperature: Number($("ep-temperature").value) / 100,
    };
    const result = await apiPost("empathy/config", payload);
    toast(result.message || t("empathy.saved"), "ok");
    await loadEmpathy();
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

/* ---------------------------------------------------------------------- */
/* 主动关怀（回访队列 + 计划轨）                                            */
/* ---------------------------------------------------------------------- */

const proactiveState = { editingId: 0 };

async function loadProactive() {
  try {
    const status = $("pq-status") ? $("pq-status").value : "";
    const data = await apiGet("proactive/queue", { status, limit: 50 });
    const stats = data.stats || {};
    if ($("pq-meta")) {
      $("pq-meta").textContent = `待发 ${stats.pending || 0} · 到期 ${stats.due || 0} · 已发送 ${stats.sent || 0} · 总数 ${stats.total || 0}`;
    }
    const nav = $("nav-queue");
    if (nav) nav.textContent = stats.pending ? String(stats.pending) : "—";
    renderTable(
      $("pq-table"),
      [
        { title: "#", key: "id", className: "num" },
        { title: "类型", render: (row) => `<span class="pill info">${esc(row.kind_label)}</span>` },
        { title: "对象", render: (row) => esc(row.target || row.umo || "—") },
        { title: "到期时间", className: "num", render: (row) => esc(row.due_at ? fmtTime(row.due_at) : "—") },
        {
          title: "内容",
          className: "content",
          render: (row) =>
            `<span title="${esc(row.content)}">${esc(truncate(row.content, 90))}</span>`,
        },
        {
          title: "状态",
          render: (row) =>
            `<span class="pill ${row.status === "pending" ? "warn" : row.status === "sent" ? "on" : "off"}">${esc(row.status_label)}</span>`,
        },
        { title: "尝试", className: "num", key: "attempts" },
        {
          title: "操作",
          className: "ops",
          render: (row) =>
            (row.status === "pending"
              ? `<button class="link-btn" data-queue-sent="${esc(row.id)}">标记已发</button>` +
                `<button class="link-btn" data-queue-cancel="${esc(row.id)}">取消</button>`
              : "") +
            `<button class="link-btn danger" data-queue-del="${esc(row.id)}">删除</button>`,
        },
      ],
      data.items || [],
      { emptyText: data.degraded || "回访队列为空（登记后到期自动投递）。" }
    );

    // 计划轨 / 空闲轨
    try {
      const schedule = await apiGet("proactive/schedule");
      const config = schedule.config || {};
      const snapshot = schedule.snapshot || {};
      renderStats($("pq-schedule"), [
        ["主动消息开关", config.enabled ? "开启" : "关闭"],
        ["计划轨", config.daily_enabled ? `每天 ${config.daily_time || "—"}` : "关闭"],
        ["空闲轨", config.idle_enabled ? `静默 ${config.idle_minutes || 0} 分钟` : "关闭"],
        ["目标会话", (config.targets || []).length],
        ["每日上限", config.daily_max || "—"],
        ["已发送", snapshot.sent !== undefined ? snapshot.sent : "—"],
      ]);
      const log = await apiGet("proactive/log", { limit: 20 });
      renderTable(
        $("pq-log"),
        [
          { title: "#", key: "id", className: "num" },
          { title: "类型", render: (row) => esc(row.kind_label) },
          { title: "对象", render: (row) => esc(row.target || row.umo || "—") },
          {
            title: "内容",
            className: "content",
            render: (row) =>
              `<span title="${esc(row.content)}">${esc(truncate(row.content, 80))}</span>`,
          },
          { title: "状态", render: (row) => esc(row.status_label) },
          { title: "更新时间", className: "num", render: (row) => esc(row.updated_at ? fmtTime(row.updated_at) : "—") },
        ],
        log.items || [],
        { emptyText: "还没有投递记录。" }
      );
    } catch (error) {
      renderSoftEmpty($("pq-log"), error.message || String(error));
    }
  } catch (error) {
    renderError($("pq-table"), error);
  }
}

function newProactiveItem() {
  proactiveState.editingId = 0;
  $("pq-content").value = "";
  $("pq-umo").value = "";
  $("pq-due-hours").value = "24";
  $("pq-editor-meta").textContent = "新登记（到期后自动投递）";
}

async function saveProactive() {
  const content = $("pq-content").value.trim();
  const umo = $("pq-umo").value.trim();
  if (!content) {
    toast("内容不能为空", "warn");
    return;
  }
  if (!umo) {
    toast(t("proactive.needUmo"), "warn");
    return;
  }
  try {
    const result = await apiPost("proactive/queue", {
      action: "add",
      kind: $("pq-kind").value,
      umo,
      target: umo,
      content,
      due_in_hours: Number($("pq-due-hours").value) || 24,
    });
    toast(result.message || t("proactive.saved"), "ok");
    newProactiveItem();
    await loadProactive();
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

async function updateQueueStatus(id, action) {
  try {
    await apiPost("proactive/queue", { action, id: Number(id) });
    toast("队列状态已更新", "ok");
    await loadProactive();
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

async function deleteQueueItem(id) {
  confirmRequest(t("action.delete"), `删除队列项 #${id}？`, async () => {
    try {
      const result = await apiPost("proactive/queue", { action: "delete", id: Number(id) });
      toast(result.message || t("proactive.deleted"), "ok");
      await loadProactive();
    } catch (error) {
      toast(error.message || String(error), "err");
    }
  });
}

/* ---------------------------------------------------------------------- */
/* 功能页：群上下文卡片                                                    */
/* ---------------------------------------------------------------------- */

async function loadGroupContext() {
  const target = $("feat-group");
  if (!target) return;
  try {
    const data = await apiGet("group/context");
    if (data.degraded) {
      renderSoftEmpty(target, data.degraded);
      return;
    }
    const engineNames = {
      legacy: "旧版（问句检测）",
      light: "轻量（方案 A）",
      full: "完整（方案 B）",
    };
    // 插话阈值随引擎取值：legacy 用 attention_threshold，light/full 用 interject_threshold
    const threshold =
      data.engine === "legacy"
        ? num(data.attention_threshold, 2)
        : num(data.interject_threshold, 2);
    const pairs = [
      ["群聊语义", data.enabled ? "开启" : "关闭"],
      ["决策引擎", engineNames[data.engine] || data.engine || "—"],
      ["插话阈值", threshold],
      ["活跃度", num(data.activity, 2)],
      ["补一句概率", num(data.followup_rate, 2)],
      ["短反应", data.backchannel_enabled ? "开" : "关"],
      ["犹豫", data.hold_enabled ? "开" : "关"],
      ["冷却（秒）", data.cooldown_seconds],
      ["每小时上限", data.max_per_hour],
      ["合并窗口（秒）", num(data.merge_window_seconds, 1)],
      ["称呼词", (data.bot_aliases || []).join("、") || "—"],
      ["白名单", (data.whitelist || []).join("、") || "不限"],
      ["黑名单", (data.blacklist || []).join("、") || "无"],
    ];
    target.innerHTML = pairs.map(([label, value]) => kv(label, String(value))).join("");
  } catch (error) {
    renderSoftEmpty(target, error.message || String(error));
  }
}

/* ---------------------------------------------------------------------- */
/* 图谱页：图层切换 / 时间线 / 重建                                        */
/* ---------------------------------------------------------------------- */

async function rebuildTkg(button) {
  if (button) button.disabled = true;
  try {
    const result = await apiPost("graph/rebuild", { limit: 300 });
    toast(`时序图谱已回填：扫描 ${result.memories || 0} 条记忆，实体 ${result.entities || 0} 个`, "ok");
    await loadGraph();
  } catch (error) {
    toast(error.message || String(error), "err");
  } finally {
    if (button) button.disabled = false;
  }
}

async function loadGraphTimeline() {
  const target = $("gp-timeline");
  if (!target) return;
  try {
    const data = await apiGet("graph/timeline", { limit: 20 });
    const items = data.items || [];
    renderTable(
      target,
      [
        { title: "时间", className: "num", render: (row) => esc(row.valid_from ? fmtTime(row.valid_from) : "—") },
        { title: "主体", render: (row) => esc(row.src || "—") },
        { title: "关系", render: (row) => `<span class="pill info">${esc(row.relation)}</span>` },
        { title: "客体", render: (row) => esc(row.dst || "—") },
        { title: "权重", className: "num", render: (row) => esc(num(row.weight, 2)) },
        { title: "证据", className: "content", render: (row) => `<span class="muted mono">${esc(row.evidence || "—")}</span>` },
      ],
      items,
      { emptyText: data.degraded || "时序图谱为空：点「重建时序图谱」从既有记忆回填。" }
    );
  } catch (error) {
    renderError(target, error);
  }
}

/* ---------------------------------------------------------------------- */
/* 新页面控件绑定（在 init 中调用一次）                                     */
/* ---------------------------------------------------------------------- */

function bindFusionControls() {
  bindNavGroups();
  bindSidebar();
  bindTabs();
  injectDragHandles();

  // 人格内核
  if ($("pf-save")) $("pf-save").addEventListener("click", (event) => saveForge(event.currentTarget));
  if ($("pf-reload")) $("pf-reload").addEventListener("click", loadForge);
  if ($("pf-reset")) $("pf-reset").addEventListener("click", resetForge);
  if ($("pf-preview")) {
    $("pf-preview").addEventListener("click", () => {
      const snapshot = forgeState.snapshot || {};
      $("pf-text").textContent = snapshot.profile_text || "—";
      toast("已刷新注入预览（保存后生效的是表单内容）", "info");
    });
  }
  if ($("pf-core")) {
    $("pf-core").addEventListener("input", (event) => {
      const input = event.target.closest("[data-forge-axis]");
      if (!input) return;
      const chip = document.querySelector(`[data-forge-axis-value="${CSS.escape(input.dataset.forgeAxis)}"]`);
      if (chip) chip.textContent = (Number(input.value) / 100).toFixed(2);
      // 手动调过大五滑块 → 类型归位「自定义」，保存时不会被预设覆盖
      switchMbtiToCustom();
    });
  }
  if ($("pf-mbti")) {
    $("pf-mbti").addEventListener("change", () => {
      const select = $("pf-mbti");
      const wrap = $("pf-mbti-custom-field");
      const custom = $("pf-mbti-custom");
      const isCustom = select.value === MBTI_CUSTOM;
      if (wrap) wrap.hidden = !isCustom;
      if (isCustom) {
        if (custom && !custom.value.trim()) custom.value = forgeState.lastCustomMbti || "INFJ-T";
        if (custom) custom.focus();
        return;
      }
      forgeState.lastCustomMbti = select.value;
      applyMbtiPreset(select.value);
    });
  }
  if ($("pf-mbti-custom")) {
    $("pf-mbti-custom").addEventListener("input", () => {
      if ($("pf-mbti") && $("pf-mbti").value !== MBTI_CUSTOM) {
        $("pf-mbti").value = MBTI_CUSTOM;
        if ($("pf-mbti-custom-field")) $("pf-mbti-custom-field").hidden = false;
      }
    });
  }
  if ($("pf-energy")) {
    $("pf-energy").addEventListener("input", () => {
      $("pf-energy-value").textContent = $("pf-energy").value;
    });
  }

  // 演化轨迹
  if ($("pe-reload")) $("pe-reload").addEventListener("click", loadEvolution);
  if ($("pe-reset")) {
    $("pe-reset").addEventListener("click", () => {
      confirmRequest(t("evolution.resetEvents"), "清空全部演化事件？当前人格画像不会被重置。", async () => {
        try {
          const result = await apiPost("persona/evolution-reset", {});
          toast(`已清空 ${result.deleted || 0} 条演化事件`, "ok");
          await loadEvolution();
        } catch (error) {
          toast(error.message || String(error), "err");
        }
      });
    });
  }

  // 风格样本 / 群友档案
  if ($("ss-distill")) $("ss-distill").addEventListener("click", distillAll);
  if ($("ss-strategy-load")) $("ss-strategy-load").addEventListener("click", () => loadStrategy());
  if ($("ss-strategy-save")) $("ss-strategy-save").addEventListener("click", saveStrategy);
  if ($("ss-strategy-del")) $("ss-strategy-del").addEventListener("click", deleteStrategy);
  if ($("ss-strategy-member")) {
    $("ss-strategy-member").addEventListener("change", () => loadStrategy());
  }
  if ($("ss-member-table")) {
    $("ss-member-table").addEventListener("click", (event) => {
      const distill = event.target.closest("[data-member-distill]");
      if (distill) return distillMember(distill.dataset.memberDistill);
      const strategy = event.target.closest("[data-member-strategy]");
      if (strategy) {
        if ($("ss-strategy-member")) $("ss-strategy-member").value = strategy.dataset.memberStrategy;
        return loadStrategy(strategy.dataset.memberStrategy);
      }
    });
  }

  // 记忆页：过滤（分页按钮统一在 bindEvents 绑定，此处不再重复绑定）
  if ($("mem-sender")) $("mem-sender").addEventListener("change", () => { state.memories.offset = 0; loadMemories(); });
  if ($("mem-tier")) $("mem-tier").addEventListener("change", () => { state.memories.offset = 0; loadMemories(); });

  // 记忆后端
  if ($("mb-reload")) $("mb-reload").addEventListener("click", loadMemoryBackend);
  if ($("mb-rebuild")) $("mb-rebuild").addEventListener("click", (event) => rebuildTkg(event.currentTarget));

  // 世界书
  if ($("wb-reload")) $("wb-reload").addEventListener("click", loadWorldbook);
  if ($("wb-clear-editor")) $("wb-clear-editor").addEventListener("click", resetWorldbookEditor);
  if ($("wb-save")) $("wb-save").addEventListener("click", saveWorldbook);
  if ($("wb-table")) {
    $("wb-table").addEventListener("click", (event) => {
      const edit = event.target.closest("[data-worldbook-edit]");
      if (edit) return editWorldbook(edit.dataset.worldbookEdit);
      const del = event.target.closest("[data-worldbook-del]");
      if (del) return deleteWorldbook(del.dataset.worldbookDel);
    });
  }

  // 共情
  if ($("ep-reload")) $("ep-reload").addEventListener("click", loadEmpathy);
  if ($("ep-edit")) $("ep-edit").addEventListener("click", openEmpathySettings);
  if ($("ep-save")) $("ep-save").addEventListener("click", saveEmpathy);
  if ($("ep-temperature")) {
    $("ep-temperature").addEventListener("input", () => {
      $("ep-temperature-value").textContent = (Number($("ep-temperature").value) / 100).toFixed(2);
    });
  }

  // 主动关怀
  if ($("pq-reload")) $("pq-reload").addEventListener("click", loadProactive);
  if ($("pq-status")) $("pq-status").addEventListener("change", loadProactive);
  if ($("pq-new")) $("pq-new").addEventListener("click", newProactiveItem);
  if ($("pq-save")) $("pq-save").addEventListener("click", saveProactive);
  if ($("pq-table")) {
    $("pq-table").addEventListener("click", (event) => {
      const sent = event.target.closest("[data-queue-sent]");
      if (sent) return updateQueueStatus(sent.dataset.queueSent, "sent");
      const cancel = event.target.closest("[data-queue-cancel]");
      if (cancel) return updateQueueStatus(cancel.dataset.queueCancel, "cancel");
      const del = event.target.closest("[data-queue-del]");
      if (del) return deleteQueueItem(del.dataset.queueDel);
    });
  }

  // 好感度校准（滑块改动即写入）
  bindAffinityPanel();

  // 图谱
  if ($("gp-rebuild")) $("gp-rebuild").addEventListener("click", (event) => rebuildTkg(event.currentTarget));
  if ($("gp-timeline-refresh")) $("gp-timeline-refresh").addEventListener("click", loadGraphTimeline);
  if ($("gp-layer")) $("gp-layer").addEventListener("change", loadGraph);
  const zoomGraph = (factor) => {
    if (!graphState.data || !graphState.size.width) return;
    const view = graphState.view;
    const next = Math.min(3, Math.max(0.25, view.scale * factor));
    const ratio = next / view.scale;
    const mx = graphState.size.width / 2;
    const my = graphState.size.height / 2;
    view.offsetX = mx - (mx - view.offsetX) * ratio;
    view.offsetY = my - (my - view.offsetY) * ratio;
    view.scale = next;
    graphState.userAdjusted = true;
    drawGraph(graphState.data);
  };
  if ($("gp-zoom-in")) $("gp-zoom-in").addEventListener("click", () => zoomGraph(1.25));
  if ($("gp-zoom-out")) $("gp-zoom-out").addEventListener("click", () => zoomGraph(0.8));
  if ($("gp-fit")) {
    $("gp-fit").addEventListener("click", () => {
      fitGraphToStage();
      graphState.userAdjusted = false;
      drawGraph(graphState.data);
    });
  }
  if ($("gp-canvas")) {
    $("gp-canvas").addEventListener("dblclick", () => {
      fitGraphToStage();
      graphState.userAdjusted = false;
      drawGraph(graphState.data);
    });
  }
}


/* ---------------------------------------------------------------------- */
/* 好感度（按群友 · 人工校准滑块）                                          */
/* ---------------------------------------------------------------------- */

async function loadAffinityPanel() {
  const target = $("pn-affinity");
  if (!target) return;
  const umo = $("pn-umo") ? $("pn-umo").value.trim() : "";
  try {
    const data = await apiGet("persona/affinity", { umo, limit: 100 });
    const items = data.items || [];
    if (!items.length) {
      renderSoftEmpty(target, data.degraded || "还没有好感度记录（开启「社交好感度」后随互动累积）。");
      return;
    }
    target.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>群友</th><th>作用域</th><th>好感度</th><th>人工校准</th>
            <th>心情</th><th>互动次数</th><th>最近互动</th>
          </tr>
        </thead>
        <tbody>
          ${items
            .map((row) => {
              const score = Number(row.score || 0);
              return `<tr>
                <td class="mono">${esc(row.target_id || "—")}</td>
                <td class="muted mono">${esc(row.scope || "")}</td>
                <td class="num"><span class="${valClass(score)}">${esc(num(score, 2))}</span></td>
                <td>
                  <input type="range" min="0" max="100" step="1" value="${Math.round(score * 100)}"
                    data-affinity-target="${esc(row.target_id || "")}" />
                </td>
                <td>${esc(row.mood || "—")}</td>
                <td class="num">${esc(row.interactions ?? 0)}</td>
                <td class="num">${esc(row.last_interaction ? fmtTime(row.last_interaction) : "—")}</td>
              </tr>`;
            })
            .join("")}
        </tbody>
      </table>
      <p class="muted">拖动滑块即可人工校准：带 UMO 时写入会话作用域，不带时写入按用户归属的记录。</p>`;
  } catch (error) {
    renderError(target, error);
  }
}

async function saveAffinity(input) {
  const targetId = input.dataset.affinityTarget;
  if (!targetId) return;
  const umo = $("pn-umo") ? $("pn-umo").value.trim() : "";
  try {
    const result = await apiPost("persona/affinity", {
      target_id: targetId,
      umo,
      score: Number(input.value) / 100,
    });
    toast(`好感度已更新为 ${num(result.score, 2)}`, "ok");
    await loadAffinityPanel();
  } catch (error) {
    toast(error.message || String(error), "err");
  }
}

function bindAffinityPanel() {
  const target = $("pn-affinity");
  if (!target) return;
  target.addEventListener("change", (event) => {
    const input = event.target.closest("[data-affinity-target]");
    if (input) saveAffinity(input);
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
