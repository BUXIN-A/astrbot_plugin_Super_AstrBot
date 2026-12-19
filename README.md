<div align="center">

<img src="pages/dashboard/docs.png" alt="Super_AstrBot 控制台预览" width="100%">

<br>

# Super AstrBot

**面向 AstrBot 的长期记忆与群聊拟人化增强插件：记得住每个人、接得住每句话，并把对话慢慢沉淀成自己的记忆与性格。**

<img src="https://img.shields.io/badge/version-1.2.6%2Ba--target.5-2f6f4e" alt="version">
<img src="https://img.shields.io/badge/AstrBot-%E2%89%A5%204.24.2-4c6ef5" alt="AstrBot >= 4.24.2">
<img src="https://img.shields.io/badge/dependencies-0-c9a227" alt="zero dependencies">
<img src="https://img.shields.io/badge/license-AGPL--3.0-b8452f" alt="AGPL-3.0">

</div>

> 作者：[BUXIN-A](https://github.com/BUXIN-A) · 核心贡献者：[buldJoson](https://github.com/buldJoson)
> 仓库：<https://github.com/BUXIN-A/astrbot_plugin_Super_AstrBot>
> 版本号只信任 `metadata.yaml`，代码不硬编码。

本插件在 AstrBot 的公开 API 之上提供一套**进程内**的长期记忆与拟人化能力：自动采集对话、反思成记忆、混合召回后注入；同时提供群友档案、三层人格、共情管线、群聊读空气、主动关怀与 19 页 Notion 风格控制台。**无 docker、无外部服务、无第三方运行时依赖**，任何能力不可用时只降级、不打断对话。

---

**导航**：[功能](#-功能) · [快速开始](#-快速开始) · [指令](#-指令) · [控制台](#-控制台) · [配置](#-配置) · [可选能力](#-可选能力) · [排障](#-排障) · [架构](#-架构) · [开发与测试](#-开发与测试) · [隐私](#-隐私与数据) · [致谢](#-致谢与灵感来源) · [许可证](#-许可证)

---

## ✨ 功能

| 能力 | 说明 |
|---|---|
| 长期记忆 | 对话自动沉淀（用户发言记 `用户(昵称)：`、Bot 发言记 `我：`），检索后注入模型；注入**不写入对话历史**，不破坏前缀缓存 |
| 分层检索 | FTS5 关键词路 + 向量语义路 + RRF 融合 + 相关性/重要性/新近度加权 + 词袋去重；缺 FTS5 自动退化为 LIKE |
| 记忆生命周期 | 重要度指数衰减、低价值记忆归档、缓冲清理；可选记忆整合与艾宾浩斯保留率视图 |
| 现实桥 | `/sab 周记 / 日记 / 随笔` 三类记录共用写入与检索链路，作为高权重记忆参与召回，并产出周度洞察 |
| 记忆归属 | 每条记忆记录发送者与来源会话，支持按用户跨会话识别、作用域迁移（session / user / global / 归档） |
| 反思式学习 | 按轮数 / 间隔 / 任一触发，让模型回顾对话缓冲提炼洞察；支持人工审批与自动审核 |
| 群聊读空气 | 按注意力得分决定是否接话，带冷却与每小时配额；未被点名时先礼让群友，连续消息自动合并 |
| 群友识别 | 一位群友一份档案：稳定称呼、身份稳定性、个人记忆摘要、好感度与差异化对话策略 |
| 三层人格 | 核心特质 / 表层风格 / 动态状态（PersonaForge），回复前注入人格摘要抑制长对话漂移；带 9 轴演化轨迹 |
| 共情管线 | 情绪识别 → 原因理解 → 认知共情，只在识别到情绪信号时注入语气指引，不代写回复 |
| 时序知识图谱 | 实体 / 关系带时间语义与证据链，检索做图扩展；三级记忆（核心 / 召回 / 归档）只读派生 |
| 主动交互 | 计划轨 + 空闲轨双轨调度，受免打扰时段、每日上限与 `/sab quiet` 约束；含回访与前瞻关怀队列 |
| 表达学习 | 风格样本 few-shot、群内黑话释义（明确要求不复读）、社交好感度按关系档位调语气 |
| 上下文治理 | 请求级占位压缩 + 摘要压缩，只影响本次请求、不改写历史；最近消息与系统提示永不被压缩 |
| 对话分段 | 长回复按句末切成多条依次发送并模拟打字停顿；保护 URL / 代码 / 引号内区间，失败自动回填 |
| 备份恢复 | 22 张业务表 + 配置 + 数据库快照打成 zip，逐表 sha256 校验；合并 / 完全覆盖两种模式，写前自动快照 |
| 控制台 | 19 页面板：总览流水线、人格编辑、记忆检索、双图层图谱、监控、提示词定制、备份导出 |
| 可观测 | `/sab status` 环境诊断、`/sab why` 打分明细、运行指标小时桶、能力降级原因可见 |

设计取舍：**不改 AstrBot Core**（只用公开 API）、**框架接触面收敛在 `harness/`**、**失败只降级**、**缓冲与正式记忆分离**、**后台任务随插件卸载收敛**。

---

## 🚀 快速开始

**要求**：AstrBot `>= 4.24.2`；主要面向 QQ（`aiocqhttp` / `qq_official`）。

### 方式一：插件市场（推荐）

在 AstrBot WebUI 的插件市场搜索 `Super_AstrBot`，或填入仓库地址安装：

```
https://github.com/BUXIN-A/astrbot_plugin_Super_AstrBot
```

### 方式二：手动放入

```bash
cd <AstrBot 根目录>/data/plugins
git clone https://github.com/BUXIN-A/astrbot_plugin_Super_AstrBot.git
```

在 WebUI 插件管理页点击 **重载插件**。首次启动会自动创建
`data/plugin_data/astrbot_plugin_Super_AstrBot/` 与 SQLite 数据库。

### 验证

在任意会话发送：

```
/sab status
```

日志中应出现 `Super_AstrBot 已就绪；生效能力：…`，`/sab status` 会列出框架符号、生效能力、降级原因与后台任务。
随后可用 `/sab remember 我喜欢在周三晚上跑步` 写入一条记忆，再用 `/sab search 跑步` 验证召回。

> 数据写入 AstrBot 的 `data/` 目录，升级或重装插件不会丢失。

---

## 💬 指令

所有子命令挂在同一个顶层指令 `sab` 下（别名 `superastrbot`）。只注册一个顶层指令可最大限度避免与其它插件撞名。默认「管理指令仅管理员可用」，可在配置中关闭。

| 指令 | 说明 |
|---|---|
| `/sab help` | 显示帮助 |
| `/sab status` | 版本、框架符号、生效能力、降级原因、任务与预算诊断 |
| `/sab search <关键词>` | 检索记忆：命中数、检索路、耗时、打分明细 |
| `/sab why <关键词>` | 同上，用于调参时查看打分构成 |
| `/sab remember <内容>` | 手动写入一条长期记忆 |
| `/sab journal / diary / essay <内容> [#标签]` | 写周记 / 日记 / 随笔（别名为中文） |
| `/sab journals [类型] [条数]` | 查看最近记录，默认 5 条 |
| `/sab edit <编号> [类型] [标题 \| ] 正文 [#标签]` | 修改记录；标题留空则保持原标题 |
| `/sab review` / `approve <编号>` / `reject <编号>` | 查看并审批待审记录 |
| `/sab persona [style\|jargon\|affinity]` | 查看拟人化学习概况与明细 |
| `/sab graph [UMO]` | 查看知识图谱概况 |
| `/sab reset confirm` | 清空当前作用域的记忆、缓冲与学习结果（不可逆） |
| `/sab reindex` | 重建 FTS / 向量索引 |
| `/sab quiet [on\|off]` | 暂停 / 恢复本会话的主动消息 |

---

## 🖥️ 控制台

插件详情页 → **Pages** → `dashboard`。19 页按七个分区组织（浅深双主题）：

| 分区 | 内容 |
|---|---|
| 总览 | 记忆 / 缓冲 / 待审 / 归档 / 现实桥 / 任务统计，①→⑧ 编排流水线，能力状态与融合模块健康 |
| 功能 | 图形化能力开关，即改即生效（总开关需重载） |
| 人格 | 三层人格编辑器、9 轴演化雷达与漂移曲线、表达样本 / 黑话 / 好感度、群友策略 |
| 记忆 | 状态 / 类型 / 发送者 / 层级筛选，详情面板编辑；检索打分构成；TKG 与共现双图层图谱；世界书 |
| 共情与主动 | 三阶段开关与共情温度、近 24h 事件；回访队列与双轨投递日志 |
| 记录 | 现实桥、每周总结、风格样本与待审批量审批 |
| 系统 | 框架符号诊断、任务与预算、配置导入导出、索引重建、全表备份与恢复 |

页面脚本使用 `type="module"`（等待 bridge 注入），所有请求经 `window.AstrBotPluginPage` 代理（sandbox iframe 内无 `fetch`），样式与脚本自包含、不引用 CDN。

### 备份包格式

| | **format 2**（推荐） | **format 1**（旧版） |
|---|---|---|
| 包内数据 | `tables/*.json`：22 张业务表全字段 | `data/*.json`：仅三类视图 |
| 可恢复内容 | 逐表恢复（合并 / 完全覆盖） | 仅记忆、现实桥、周总结 |
| 风格 / 图谱 / 待审 / 身份 | 随表恢复 | 包内没有 |
| 完整恢复途径 | 直接导入 | 仅能用包内数据库快照整库替换 |

判断方式：打开 zip 有 `tables/` 即 format 2。**合并**保留备份之后的新数据，日常回滚用；**完全覆盖**让业务表与备份逐表一致，需二次确认并在写前自动留快照。`kv_state`、`write_ops` 与 FTS 表属于运行态，不进入 `tables/`，要连它们一起还原只能用整库替换。

---

## ⚙️ 配置

配置项见 `_conf_schema.json`，主要分组：

| 分组 | 关键项 |
|---|---|
| 基础 | 总开关、调试日志、命令权限、默认记忆作用域、用户身份策略、身份观测 |
| 记忆与检索 | 采集开关、召回条数、注入预算与方式、FTS / 向量开关、RRF 常数、半衰期、多因子权重、去重阈值 |
| 反思学习 | 触发模式与阈值、冷却、反思模型、单次产出上限、是否需审批 |
| 现实桥 | 开关、写入权限、召回加权、周度洞察时间 |
| 群聊语义 | 注意力权重、插话阈值、冷却、每小时配额、合并窗口、Bot 称呼词 |
| 人格与学习 | 三层人格、演化护栏、共情温度、风格样本、黑话、好感度 |
| 图谱与增强 | 抽取方式、扩展跳数与折扣、剪枝；Rerank 提供商与回退；MaiBot 发送者个性化 |
| 运行与性能 | LLM 超时、辅助调用并发与每日上限、向量扫描上限、上下文治理预算 |

**默认关闭**的能力：Agent 工具、上下文治理、群聊语义、主动交互、风格 / 黑话 / 好感度、知识图谱、重排序、自动审核、MaiBot 增强、对话分段。

> 排障时先开「调试日志」，会以 `DEBUG` 输出检索路命中、注入字符数、注入方式与治理结果。

**嵌入模型下拉**：AstrBot 的 `_special: select_provider` 在框架内被硬编码为对话模型，因此本项目改为运行时注入真实嵌入模型列表（每 10 分钟刷新）。未配置嵌入提供商或注入未完成时，该字段保持文本框，可手填提供商 ID。

---

## 🔧 可选能力

<details>
<summary><b>Agent 函数工具</b>（默认关闭，需重载）</summary>

向模型暴露 `sab_memory_search` 与 `sab_memory_write`，让 Bot 主动回忆与记录。写入权限与 `/sab remember` 一致；框架缺少 `FunctionTool` 时跳过注册并告警一次。会给所有会话附加工具定义，建议先小范围验证。
</details>

<details>
<summary><b>上下文治理</b>（默认关闭，热切换）</summary>

三段式：未超 token 上限不干预；超限先占位压缩早期工具结果与图片（零模型调用）；仍超才把较早历史压成摘要。默认保留最近 12 条原文，摘要按会话缓存并增量续写。失败自动退化为仅占位压缩。
</details>

<details>
<summary><b>群聊语义</b>（默认关闭）</summary>

被 @ / 引用 / wake 前缀 → 直接回复；@ 其他群友或全体 → 不抢答；其余消息计算注意力得分，达阈值才接话。未点名时先短暂等待，其他群友发言则礼让。接话后进入冷却（默认 90 秒）与配额（默认 6 次/小时）。可开启并发合并，把拆条发送的同一句话合成一次请求。
</details>

<details>
<summary><b>主动交互</b>（默认关闭）</summary>

计划轨（每天固定时间）与空闲轨（会话静默过久）双轨调度，基于记忆素材生成消息。受免打扰时段、每日上限、手动暂停与竞态保护约束；回访队列失败重试 3 次后转「已跳过」。
</details>

<details>
<summary><b>拟人化学习</b>（默认关闭）</summary>

风格样本：把「用户提问 → Bot 回答」配对为表达样本，相似场景作 few-shot 注入，不调用模型；群内用语：统计高频候选词后由模型推断词义，注入时明确要求不复读；好感度：按交互类型累积并回归基线，只调语气不换人格。
</details>

<details>
<summary><b>记忆知识图谱</b>（默认关闭）</summary>

从记忆抽取实体与关系建图（默认零成本，不调用模型），检索时召回图中相邻记忆，并在面板提供 Canvas 双图层可视化。支持衰减与剪枝。
</details>

<details>
<summary><b>重排序（Rerank）</b>（默认关闭）</summary>

召回后用外部重排序模型对候选重新打分并精选 top-k；模型不可用或熔断时回退本地词法重排或纯融合排名，不影响召回本身。
</details>

<details>
<summary><b>自动审核</b>（默认关闭）</summary>

定时扫描待审队列，规则优先；规则拿不准且允许时才交给模型裁决。全程留痕，人工审批始终优先。
</details>

<details>
<summary><b>对话分段</b>（默认关闭）</summary>

只切句末（`。！？!?；;…` 与换行），逗号不切；保护 URL、代码块、行内代码与成对引号；短段合并，均衡模式下超限反复合并最短相邻对。三档停顿预设（fast / natural / slow），按下一段字数估算。富文本与流式输出整条跳过；某段发送失败会把剩余文本回填消息链，不丢字。完整回复另行挂到 `_sab_full_reply`，保证记忆采集拿到全文。与其它分段插件共存时默认让位。
</details>

---

## 🩺 排障

插件「任何异常都不打断对话」，问题通常表现为**静默降级**。先执行 `/sab status` 对照：

| 输出 | 含义 | 处理 |
|---|---|---|
| `就绪：否` | 初始化未完成或持久层不可用 | 查日志中 `初始化失败` / `数据库初始化失败` |
| `框架符号缺失：…` | AstrBot 版本不匹配，相关能力降级 | 升级 / 降级框架，见下方折叠表 |
| `FTS=降级` | SQLite 无 FTS5 | 功能仍可用（LIKE），精度略降 |
| `向量：降级` | 未检测到 Embedding 提供商 | 配置后重载插件 |
| `重排序：回退` | 模型不可用或熔断 | 检查 Rerank 提供商；不处理也可自动词法兜底 |
| `未生效：memory.xxx（…）` | 能力被配置或前置条件关闭 | 按括号原因处理 |

常见问题：

- **不写记忆**：确认「启用长期记忆」与「自动采集」已开；命令类消息与过短消息不会进入缓冲（有意设计）。
- **反思不触发**：默认「任一满足」——单会话缓冲达到最少消息数，或全库待反思总数达阈值；还需超过冷却时间。
- **注入没生效**：先用 `/sab search` 确认能检索到；缺 `TextPart` 时会回退系统提示词注入，`/sab status` 与 `inject.fallbacks` 指标可判定。
- **面板打不开**：面板注册失败不影响核心功能；确认框架 `>= 4.24.2`。
- **话太多 / 不说话**：被 @ 永远立即回复；其余看阈值、冷却剩余秒数与每小时配额。

<details>
<summary><b>框架符号缺失对照</b></summary>

| 缺失符号 | 影响 |
|---|---|
| `TextPart` | 无法使用临时内容块注入，回退系统提示词 |
| `ProviderRequest` | `on_llm_request` 签名不匹配，记忆注入失效（需 ≥ 4.24） |
| `StarTools` | 数据目录按 `data/plugin_data/<插件名>` 兜底推断 |
| `web_request` / `json_response` | 面板后端不可用，核心功能不受影响 |

</details>

**备份 / 迁移**：复制 `data/plugin_data/astrbot_plugin_Super_AstrBot/super_astrbot.db` 即可；换机器保留该文件。
**指令冲突**：本插件只注册 `sab`（别名 `superastrbot`），冲突列表中若是其它插件名，与本插件无关。

---

## 🧱 架构

```
main.py                 装配层：注册钩子 / 指令 / Web API（薄）
└── super_astrbot/
    ├── spec/           契约：能力注册表、作用域、错误类型
    ├── harness/        ★ 唯一接触 AstrBot 的层（协议 + 适配 + 兼容探测）
    ├── loop/           TaskScope / Scheduler / 并发门闸 / LLM 预算
    ├── storage/        sqlite3 连接、迁移、仓储、可恢复写日志
    ├── support/        分词、相似度、token 估算
    ├── memory/         检索 / 重排序 / 生命周期 / 身份 / TKG / 三级 / 衰减
    ├── backup/         全表 + 配置 + 快照打包与逐表恢复
    ├── journal/        现实桥        ├── learning/  反思与审批
    ├── context/        上下文治理    ├── group/     群聊语义
    ├── proactive/      主动交互      ├── persona/   人格 / 学习 / 演化 / 世界书
    ├── graph/          知识图谱      ├── review/    自动审核
    ├── monitor/        运行监控      ├── maibot/    MaiBot 增强
    ├── members/        群友识别      ├── empathy/   共情三阶段
    ├── fusion/         融合状态聚合（①→⑧ 流水线）
    ├── commands/       指令逻辑（不依赖框架）
    └── web/            面板后端适配
```

依赖方向单向：业务域 → `loop` → `storage` → `harness`。框架升级只需改 `harness/` 与 `main.py`。完整规格见 [SPEC.md](SPEC.md)。

技术栈：Python 标准库（`sqlite3` / `asyncio` / `zipfile` / `hashlib`），无第三方运行时依赖，`jieba` 为可选增强；前端为原生 ES Module + Canvas + CSS，无构建步骤。

---

## 🧪 开发与测试

```bash
python -m pytest tests -q     # 512 passed，无需 AstrBot 环境（使用最小替身）
python -m ruff check .        # 提交前必做
python -m ruff format .
```

覆盖范围包括：能力依赖解析、迁移幂等、FTS 与降级、事务回滚、可恢复写日志、RRF 融合、去重、端到端召回、缓冲隔离、作用域可见性、注入与清理、任务作用域与超时、调度幂等、预算限流、反思闭环、审批流程、重排序容错、上下文治理、群聊评分、主动交互竞态、拟人化学习、知识图谱、自动审核、运行监控、提示词覆盖、对话分段、备份恢复与回滚，以及**能力键 ↔ 配置 schema 一致性**与**应用容器整体集成**（启动 → 注入 → 采集 → 状态 → 卸载）。

本地 AstrBot 源码仅用于阅读框架 API，实际运行验证在服务器上进行。

---

## 🔒 隐私与数据

- 所有数据保存在本地 SQLite：`data/plugin_data/astrbot_plugin_Super_AstrBot/super_astrbot.db`。
- 不上报遥测，不访问外部网络（只调用你在 AstrBot 中配置的模型提供商）。
- 记忆内容会随检索注入模型请求（这是功能本身）；不需要时可把「记忆注入方式」设为「仅检索不注入」。
- 备份 zip 含明文对话数据，请自行妥善保管。
- `/sab reset confirm` 可清空当前作用域数据。

---

## 🤝 参与贡献

1. Fork 仓库并从 `main` 拉出功能分支；
2. 修改后确保 `python -m pytest tests -q` 与 `python -m ruff check .` 均通过；
3. 功能变更同步更新 `CHANGELOG.md`；
4. 提交 PR 时说明动机、行为变化与验证方式。

> 感谢每一位提交代码、反馈问题与提出建议的贡献者。

---

## 🙏 致谢与灵感来源

**原有能力**为思路借鉴与公开 API 用法参考；**群聊拟人化融合层**（v1.2.0 起）在明确标注下做了「数据结构 / 公式 / 影响向量」级别的移植改写。全部为**插件进程内**的 Python 模块重写，不运行对方服务、不引入其运行时依赖。

| 融合模块 | 来源项目 | 移植程度 |
|---|---|---|
| `persona/forge/` 三层人格与双过程内省 | [PersonaForge](https://github.com/fqwQf/PersonaForge) | 三层人格模型与「关键轮判定 + 内心独白」提示词结构改写移植 |
| `persona/evolution.py` 人格演化 | character-sim | 影响向量与三重护栏逐值移植；经验分类改为中文关键词规则 |
| `empathy/` 共情管线 | [CogEmp](https://github.com/CogEmp/CogEmp) | 三阶段结构改写；只产出语气指引，不代写回复 |
| `memory/decay.py` 艾宾浩斯 | AMBRACE | `R=exp(-Δt/S)` 与展示口径移植，写回默认关闭 |
| `persona/worldbook.py` 世界书 | AMBRACE | 功能点重写，表结构与实现自研 |
| `memory/tiers.py` 三级记忆 | [letta](https://github.com/letta-ai/letta) | 概念移植：只读派生核心 / 召回 / 归档 |
| `memory/tkg.py` 时序图谱 | LATRACE-AI | 时序语义 + 证据链 + 图扩展召回自研实现 |

思路借鉴（未复制代码）：[AstrBot](https://github.com/AstrBotDevs/AstrBot)、[astrbot_plugin_livingmemory](https://github.com/lxfight-s-Astrbot-Plugins/astrbot_plugin_livingmemory)、[astrbot_plugin_memory_beyond](https://github.com/AlanBacker/astrbot_plugin_memory_beyond)、[astrbot_plugin_group_chat_plus](https://github.com/Him666233/astrbot_plugin_group_chat_plus)、[astrbot_plugin_self_learning](https://github.com/NickCharlie/astrbot_plugin_self_learning)、[astrbot_plugin_proactive_chat](https://github.com/Pancakes-Labs/astrbot_plugin_proactive_chat)、[astrbot_plugin_livingmemory_ext](https://github.com/yulimfish/astrbot_plugin_livingmemory_ext)、[astrbot_plugin_AstrNa](https://github.com/Sisyphbaous-DT-Project/astrbot_plugin_AstrNa)（MIT）、[MaiBot](https://github.com/MaiBot-Dev/MaiBot)；Sibyl / agentsensus / LD-Agent / MIRACLE / CASE / charactergpt / Necko / kirara-ai 仅作为方向参考。

---

## 📄 许可证

**GNU Affero General Public License v3.0（AGPL-3.0）**，全文见 [LICENSE](LICENSE)。Copyright (C) 2026 BUXIN-A。

> 若需以不同许可证分发或移植本项目代码，请先阅读 AGPL-3.0 条款。

---

## 🗺️ 路线

功能自 v1.1.0 起进入稳定期；v1.2.0 增加群聊拟人化融合层，v1.2.3–v1.2.5 持续增强控制台，v1.3.x 完成框架适配与数据安全修复，**v1.4.0 合入对话分段、群聊双引擎、记忆膨胀治理并回归原版命名**。后续迭代见 [SPEC.md](SPEC.md) 第 22 节与 [CHANGELOG.md](CHANGELOG.md)。
