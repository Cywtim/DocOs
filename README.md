# DocOS 0.5.3

DocOS 是本地文档管理工具。可以在原项目内保存笔记，也可以把多个只读目录关联到独立知识库。支持 macOS 和 Linux，运行时只需 Python 3.9+ 标准库。无后台进程、联网调用或全盘索引。

**v0.5.3 区分没有绑定记录和证据已撤回。** 当最后一条依据被撤回时，任务上下文会提示重新核对原判断。

**v0.5.2 优先展示当前任务的直接命中。** 结果放不下反对意见或取代记录时，仍可从项目摘要识别缺失的关系类型。

**v0.5.1 保留超预算命中的入口。** 查看 `deferred` 后，可用同一作用域和笔记 ID 取回正文。通过 `omitted_by` 判断需要增加预算、提高条数上限还是检查来源。

**v0.5.0 新增 `context-build`**。用已有笔记和治理记录恢复任务。保留旧版 `context`，无需迁移、联网或部署模型。

**v0.4.5 会检查历史审批是否仍然适用，并在批准前核查上游依赖。** 先用 `docos status --project Demo` 查看积压、来源状态和异常。需要重新访问已授权目录时，运行 `docos review --project Demo --refresh`。提案仍然不会自动写回正式笔记。

## 按版本查新增用法

下表以代码项目 Demo 为例。表中命令表示各版本首次提供的能力。新版本继续支持前面各行的用法。

| 版本 | 这一版新增了什么 | 常用入口 | 主要写入位置 |
| --- | --- | --- | --- |
| [v0.1](#v01) | **内嵌项目**、笔记、搜索、临时工作区和恢复 | `docos init ./Lab --profile research` | 项目里的 `.docos/` 与 `DocOSNotes/` |
| [v0.2](#v02) | **多框架适配**，管理 Codex、DSH、Qoder 等入口 | `docos adapter doctor` | 检查不改入口，安装和更新写入框架目录 |
| [v0.3](#v03) | **外部项目和多目录联合索引**，来源目录保持只读 | `docos attach ./Lab --name Demo` | 注册表和独立 Vault |
| [v0.3.1](#v031) | **超时、异常空目录保护、损坏索引恢复** | `DOCOS_SCAN_TIMEOUT=180 docos refresh Demo` | 独立索引，损坏时保留原副本 |
| [v0.4.0](#v04) | **证据、关系、影响分析、复查与分组提案** | `docos review --project Demo`、`docos proposals list --project Demo` | 查询默认读缓存，治理记录单独保存 |
| [v0.4.1](#v041) | **逐条变化序号、离线记忆、异常隔离、治理自检** | `docos status --project Demo`、`docos doctor --project Demo --governance` | 查询读缓存，正式刷新将观测记录写入管理区 |
| [v0.4.2](#v042) | **证据健康分类与复查状态分离** | `docos evidence list --project Demo`、`docos status --project Demo` | 默认读取缓存 |
| [v0.4.3](#v043) | **撤回与替代、严格检查、锁等待超时** | `docos status --project Demo --strict`、`docos evidence list --project Demo --history` | 检查默认读缓存，替代时刷新并追加治理记录 |
| [v0.4.4](#v044) | **审批与决定历史、差异、批次复查和积压统计** | `docos proposals diff --project Demo ID`、`docos review --project Demo --summary` | 决定仅追加到治理目录 |
| [v0.4.5](#v045) | **审批有效性、传递依赖、显式替代与归档** | `docos decisions list --project Demo`、`docos status --project Demo --strict` | 查询动态计算，替代与归档仅追加决定 |
| [v0.5.0](#v050) | **目标、约束、一跳关联、治理提醒与多来源分配** | `docos context-build --project Demo 导出` | 只读已有记录和缓存 |
| [v0.5.1](#v051) | **超预算入口与遗漏分类** | `docos context-build --project Demo --note-id ID --budget 32000` | 只读已有记录和缓存 |
| [v0.5.2](#v052) | **跨项目命中优先，提示遗漏的矛盾和取代关系** | `docos context-build --workspace study 导出 --limit 1` | 只读已有记录和缓存 |
| [v0.5.3](#v053) | **证据绑定状态、撤回及替代历史计数** | `docos context-build --project Demo` | 只读已有记录和缓存 |

**如何选择**　已有目录要求零写入时，直接使用 v0.3 的 `attach` 或 `create`。希望笔记随仓库一起移动时，使用 v0.1 的 `init`。两种方式都能使用 v0.4。无需逐版安装或迁移旧笔记。

## 安装与试用

在 macOS 双击 `Install-DocOS.command`。它把本地版本复制到空的 `~/Documents/DocOs`，运行测试，通过后为 Codex 和命令行创建链接。目标非空或同名入口冲突时停止，不覆盖其他安装。Skill 位于 `skills/docos`，程序位于 `skills/docos/scripts/docos.py`。安装目录保存程序，个人笔记按项目分别存放。

在新对话中可以说「$docos 为我指定的两个项目建立 2 小时只读工作区，按目标、判断和下一步汇总」。已有项目先初始化并登记别名。仅登记不会扫描仓库。已有内容需要明确选择并摘录，原文不会自动进入查询范围。

<a id="v053"></a>
## v0.5.3 新增 · 区分未绑定与已撤回

同样是空的 `evidence` 列表，可能有不同原因。查看每条笔记的 `evidence_state`。

| 状态 | 含义 |
| --- | --- |
| `unbound` | 当前可见记录中没有证据绑定或撤回历史 |
| `active` | 至少还有一条绑定。检查 `evidence[].issues` 判断过期、缺失或变化，绑定仍在不代表内容已核实 |
| `retracted` | 当前没有绑定，历史中至少有一次明确撤回 |
| `superseded` | 当前没有绑定，只发现被替代的历史记录 |

`evidence_history` 分开统计 `retracted` 和 `superseded`，无历史时返回空对象。历史项不进入当前证据列表。项目的 `retracted_only` 统计本次候选笔记中状态为 `retracted` 的数量，包括因预算或条数限制未展示的候选。非零时上下文标记 `attention_required`，不改变治理命令的退出码、复查队列或原笔记。撤回依据不会自动否定判断。重新绑定后仍保留历史计数。

在已授权的单项目内可用 `docos evidence list --project Demo --note NOTE_ID --history` 核查历史。临时工作区不自动扩大查询范围。

<a id="v052"></a>
## v0.5.2 新增 · 跨项目选择与反对意见提醒

```bash
docos context-build --workspace study 导出 --limit 1
# 从 relation_hints 选择缺失端的 ID，继续使用同一工作区
docos context-build --workspace study --note-id NOTE_ID --budget 24000
```

有关键词或笔记 ID 时，先在有直接命中的项目之间轮流选取匹配笔记，再轮流分配其他提醒和关联笔记。无关键词时保留项目概览的原有顺序。文件提示仍按项目和来源轮流分配。

- `projects.<项目>.relation_alerts` 分别统计 `contradicts`（矛盾）和 `supersedes`（取代）。仅统计两端活跃且未撤回的关系，查询时限直接命中的一跳，概览时覆盖项目内的活跃笔记。无相关关系时返回空对象。
- `total` 是去重后的有向关系数。`omitted` 统计至少一端未返回完整正文的关系数，同一条关系两端都缺失也只计一次。遗漏触发 `attention_required`。完整展示的反对意见仍需独立判断。
- `relation_hints` 在正文分配后按剩余预算列出缺失关系的项目、类型、起点 `note` 和终点 `target`，最多 `--limit` 条。提示可能少于遗漏数，以项目计数为准。必要时增大预算或条数。取代关系从新记录指向旧记录，不自动归档旧笔记。
- 历史判断及批准记录仅提供当时的依据。面对新目标，应先核对适用条件与反例，不能据此推断用户当前授权。

<a id="v051"></a>
## v0.5.1 新增 · 找回超预算的直接命中

```bash
docos context-build --project Demo 导出
# 将 NOTE_ID 换成 deferred 中的 id，沿用原来的作用域
docos context-build --project Demo --note-id NOTE_ID --budget 32000
```

- `direct_matches` 统计直接命中总数，`direct_omitted` 统计未返回完整正文的直接命中数。只要后者非零，`attention_required` 和 `incomplete` 就会为真。不要把剩余提醒当成完整答案。
- `deferred` 只列因字节预算跳过的直接命中入口。每条含项目、笔记 ID、标题、正文 UTF-8 字节数 `body_bytes` 和 `reason=budget`。标题过长时先省略标题。入口没有正文，不占完整笔记名额，最多列出 `--limit` 条，也受总预算约束。仅命中超长笔记且连一个最小入口都放不下时，命令退出 2，需增加预算。
- `--note-id` 与关键词互斥，仍检查当前作用域、活跃状态和治理记录，按当前版本重新构建。需要给 JSON、关系和治理信息预留额外空间。工作区查询保持原工作区范围。
- 项目级 `omitted_by` 统计笔记，来源级 `roots.<别名>.omitted_by` 统计文件提示。已经尝试但放不下的记入 `budget`，达到条数上限后未处理的记入 `limit`，不可用来源中已知但未展示的记入 `unavailable`。三者不重复计数。若文件总数未知，请检查来源状态，计数为零不能证明没有文件。

<a id="v050"></a>
## v0.5.0 新增 · 任务上下文

在已有项目上选择一个作用域。省略关键词时恢复项目概况，指定关键词时对标题和正文做字面匹配。旧版 `context` 的刷新方式、字符预算和输出字段保持不变。

```bash
docos context-build --project Demo 导出
docos context-build --path ./Lab --budget 12000
docos context-build --workspace study --limit 10
```

1. 查看 `projects` 中每个项目的目标与约束遗漏数 `reminders_omitted`、待复查数、证据异常、审批和来源状态。工作区逐项目检查，不合并治理记录。来源目录只提供已缓存的路径线索，不访问其正文。需要更新时另行授权刷新。
2. 查看 `notes`。v0.5.2 起，关键词查询先分配直接命中，再考虑其他活跃约束与目标。直接命中可沿未撤回的关系和笔记链接双向展开一跳，关系保留原方向。归档笔记不参与。项目提醒可能与当前任务无关，历史判断和批准均不能代替当前授权。没有关键词命中时仍可能有提醒，检查 `direct_matches`。
3. 检查 `attention_required` 和各项目的 `attention_reasons`，以及笔记上的 `review_required`、`evidence[].issues` 和 `approvals`。需要理由或历史时再查原项目的 review、evidence list、decisions list。审批不代表正式笔记已修改。没有可用证据不代表结论成立。
4. 项目之间轮流选取笔记和文件提示，各项目内的文件按来源轮流选取。两类结果各最多 `--limit` 条，默认 10。先分配笔记，后分配文件。完整 JSON 行含换行默认最多 12000 个 UTF-8 字节，不是模型 token 数。放不下的条目整体跳过，检查 `incomplete`、`omitted` 和 `related_omitted`，按需缩小范围或加大预算。关联笔记可能单独缺失，不能推断未返回的内容不存在。

退出码 0 表示各项目记录完整，仍可能有待办或结果未展开。记录损坏或孤立时退出 1，保留摘要并隐藏受影响项目的笔记。作用域无效或预算连摘要都放不下时退出 2。运行时不生成摘要正文，不自动修改笔记，不使用向量库或模型。

<a id="v045"></a>
## v0.4.5 新增 · 审批有效性与依赖检查

`approved` 只表示曾经批准。先查 `lifecycle`，再看 `validity`。只有 `active` 且 `current` 才表示现有检查没有发现审批依据变化。所有批准仍为 `applied=false`。验证等级为 metadata，外部文件不读正文，未计算内容哈希。

```bash
docos review --project Demo --refresh
docos decisions list --project Demo
docos proposals show --project Demo PROPOSAL_ID
docos status --project Demo --strict
```

第一行刷新已授权的索引，后续查询使用缓存。决定列表中的 `decisions` 保留原记录，`assessment` 按决定 ID 给出当前评估。提案详情直接显示生命周期、有效性、原因和复查标记。

| 有效性 | 含义及处理 |
| --- | --- |
| current | 快照仍匹配。外部文件同大小且同修改时间的变化可能漏检。 |
| stale | 基线、依赖或证据版本变化。核对新版本，检查上游待办，重新取得令牌。 |
| invalidated | 原依据撤回、被替代、缺失、解绑或不在有效期。核对来源和绑定。 |
| unknown | 当前无法核实。先恢复访问或观测历史，再刷新。 |
| legacy_unverified | 旧审批缺少依赖指纹。请人工重审，不能从当前状态补造历史指纹。 |

`status.approvals` 按当前有效性、已替代和已归档统计，每份决定只计一次。普通模式在仅有审批异常时告警，严格模式退出 1。已替代或归档的批准保留历史，validity 为空，不再触发当前审批告警。独立的证据异常、未决提案冲突仍需处理。

### 如何替代或归档

先按当前修订创建一份新提案。OLD_DECISION_ID 来自 decisions list，NEW_PROPOSAL_ID 来自 propose。即使正文没有变化，也能显式替代同一笔记、同一字段的旧审批。先执行第一条，核实差异、依据和影响后再决定是否执行第二条。

```bash
docos proposals diff --project Demo NEW_PROPOSAL_ID --supersede OLD_DECISION_ID --refresh
docos proposals approve --project Demo NEW_PROPOSAL_ID --supersede OLD_DECISION_ID --token TOKEN --author WHO --reason "已按新依据重审"
```

两次必须指定相同的旧决定 ID。新决定以一条记录同时表达批准和替代。若其他人已先替代或归档，重新查询历史，不能复用旧令牌。若无需新版本，可明确归档原决定，例如 `docos decisions archive --project Demo OLD_DECISION_ID --author WHO --reason "该阶段已结束"`。归档保留原文和决定，不等于确认旧判断正确。已决定的原提案仍不能重复批准。

### 依赖与并发边界

- 复查待办仍只沿直接关系产生。审批会按影响方向反查全部上游，跳过 references 和 responds_to，遇到环路只访问每个节点一次。上游待复查或证据异常时，查看 diff 的 `upstream_blockers`。处理后必须重新核对差异，旧令牌可能因依赖指纹变化而失效。
- `reviewed --also` 提交前重新检查笔记和已授权来源，任一令牌变化则整批停止。二次扫描会增加远程 I/O。文件锁无法约束外部编辑器，最终检查后仍有竞态窗口。
- 升级前备份整个管理区与笔记。旧客户端不能可靠理解新替代关系和归档决定，应统一升级后再做治理操作。正式笔记沿用 schema 1，无自动迁移。

<a id="v044"></a>
## v0.4.4 新增 · 人工审批和批量复查

**批准只记录决定。** `approved` 表示接受该版本的提案，`applied=false` 表示没有通过审批命令修改笔记。使用者自行声明身份，令牌用于核对审阅版本，不能认证操作者。批准前需查看原文、差异、证据和影响范围。多个 Agent 共用项目时，先统一升级治理客户端。

### 在临时项目体验一次审批

下面只操作临时笔记。示例模拟人工批准。真实项目中应先停下来审阅 diff，再明确决定是否批准。

```bash
(
  set -eu
  D=docos
  if [ -x "$PWD/skills/docos/scripts/docos.py" ]; then D="$PWD/skills/docos/scripts/docos.py"; fi
  demo="$(mktemp -d)"
  trap 'rm -rf "$demo"' EXIT
  export DOCOS_HOME="$demo/state"
  P="$demo/Trial"
  "$D" init "$P"
  note=$("$D" capture "$P" judgment "实验" "结果待复核")
  N=$(printf '%s' "$note" | python3 -c 'import json,sys; print(json.load(sys.stdin)["meta"]["id"])')
  V=$(printf '%s' "$note" | python3 -c 'import json,sys; print(json.load(sys.stdin)["revision"])')
  proposal=$("$D" propose --path "$P" "$N" "建议增加独立样本复核" --base-revision "$V" --author analyst --reason "控制样本偏差")
  ID=$(printf '%s' "$proposal" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
  result=$("$D" proposals diff --path "$P" "$ID")
  printf '%s\n' "$result"
  T=$(printf '%s' "$result" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
  "$D" proposals approve --path "$P" "$ID" --token "$T" --author human --reason "同意复核建议"
  "$D" decisions list --path "$P" --note "$N"
  "$D" search "实验" --path "$P"
)
```

最后一次搜索仍返回“结果待复核”。外部项目可将作用域换成 `--project Demo`。

| 命令 | 用法与限制 |
| --- | --- |
| `proposals diff ID [--refresh]` | 比较提交时的字段与草稿。另列当前值、影响范围、证据快照、阻塞原因和令牌。默认读缓存。 |
| `proposals approve ID --token TOKEN --author WHO --reason WHY` | 刷新相关项目的已索引来源，检查基线、草稿、证据和复查状态后写入一份决定。同一笔记、字段和基线仅允许批准一份，其余未决定提案转为 conflict。 |
| `decisions list [--note NOTE] [--proposal ID] [--limit 50]` | 按时间倒序查看批准和驳回记录。已决定的提案不再进入待审队列。 |
| `review --summary [--limit 0]` | 汇总可确认和受阻数量。限制仅影响返回的条目数。 |
| `reviewed NOTE TOKEN --also NOTE2 TOKEN2 --author WHO --reason WHY` | 可重复提供 --also。每条都要给出独立令牌。全部核验通过才写入一份批次记录，共用作者和理由。使用 review --history 查询。 |
| `proposals list`、`status` | backlog 按提案条数统计未决定数 open、最老提交时间 oldest、等待秒数 oldest_wait_seconds、至少等待七天的条数 overdue_7d 和过去七天净增 net_change_7d。冲突计入积压，负数表示积压减少。 |

- 新提案会保存目标字段的原始值，请将治理记录纳入隐私与备份管理。旧提案只有在修订号一致时才能补显原文，缺失时 diff 为 null。正文用 body，其他字段按笔记头部同名键读取。
- 若令牌为空，先看 blockers。来源失联时恢复挂载后用 `proposals diff --refresh` 复查。依据失效时核实并更新绑定。上游变化时先处理 `review`。基线变化或竞争提案已获批准时保留历史，重新核对当前笔记。批准没有撤销或自动写回入口。
- 无证据的提案也可以记录人工决定。批准不证明研究结论正确。决定仅对应当时的快照，事后状态可用 `proposals show ID` 查看。正式笔记维持 schema 1。使用新审批或批次记录后，v0.4.3 仍可读笔记，但治理查询会报告未知记录和 incomplete，勿用旧客户端修复或删除新记录。

<a id="v043"></a>
## v0.4.3 新增 · 严格检查和证据生命周期

```bash
docos status --project Demo
docos status --project Demo --strict
docos doctor --project Demo --governance --strict
DOCOS_LOCK_TIMEOUT=5 docos status --project Demo
```

默认模式兼容 v0.4.2。两种模式均读缓存。要获取最新来源状态，先对已授权目录执行 `docos review --project Demo --refresh`。普通 `doctor` 仅检查笔记，不支持单独使用 `--strict`。

| 情形 | 默认退出码 | 严格退出码 |
| --- | --- | --- |
| 正常，或仅有普通待处理提案 | 0 | 0 |
| 待复查、提案冲突、未驳回提案的来源异常 | 0 | 1 |
| 孤立或损坏记录、笔记读取错误、已索引来源不可用或证据异常 | 1 | 1 |
| 锁等待超时或命令参数错误 | 2 | 2 |

- `ok` 表示当前模式是否通过。`integrity` 仅检查笔记读取错误、治理记录损坏及孤立引用，取值 healthy 或 impaired。证据健康另见 `evidence_health`。
- `attention_required` 与 `attention_reasons` 在两种模式下相同。原因包括 integrity、unavailable_roots、unhealthy_evidence、review_required、proposal_conflict 和 stale_proposals。默认返回 0 时也可能有事项需要处理。退出码 1 仍输出 JSON。
- 治理摘要和证据列表中的 `verification_basis=metadata`、`content_verified=false` 表示仅比对来源元数据。文件大小和修改时间相同的内容替换可能漏检。
- `DOCOS_LOCK_TIMEOUT` 默认为每次获取锁最多等待 60 秒，允许非负有限秒数，0 表示只尝试一次。超时后检查报错中的锁路径，等待占用操作完成再重试。不要删除锁文件。此参数与单个来源扫描的 `DOCOS_SCAN_TIMEOUT` 独立。注册项目仍共享全局锁。

### 撤回和替代证据

`capture --source` 写入的内嵌证据和 `evidence add` 新增的独立证据都可以撤回或替代。先用当前代码列出证据，核实笔记、来源和版本，再使用返回的完整 ID。以下示例中的 NOTE、OLD_ID、NEW_ID 和 WHO 需替换为实际值。

```bash
docos evidence list --project Demo --note NOTE --refresh
docos evidence add --project Demo NOTE main:results.csv --author WHO --reason "已核对新实验结果"
docos evidence supersede --project Demo OLD_ID NEW_ID --author WHO --reason "本轮结果替代旧版"
docos evidence list --project Demo --note NOTE --history
docos status --project Demo
```

- 如果没有替代证据，且确认需要撤回，单独使用 `docos evidence retract --project Demo OLD_ID --author WHO --reason "撤回理由"`。同一条旧证据只能处理一次。撤回全部证据后，健康统计为零条，不代表判断已获得支持。
- 替代要求两个 ID 不同、仍有效参与治理且属于同一笔记。提交时刷新已授权的已索引目录，检查新证据的元数据、判断和有效期。来源不可用、过期或版本变化时，先修复来源并重新核实。新增和替代是两次操作，替代失败时两条记录都保留。
- 默认仅列出 active。加 `--history` 可查看 retracted 和 superseded，`decision` 保存操作人、时间和理由，`decision.replacement` 指向替代证据。历史项退出复查和健康统计。笔记与源文件保持原样，搜索和上下文中的原始来源元数据仍会显示。历史不包含源文件正文。
- 内嵌 ID 改为按笔记和来源快照生成。请重新获取 ID，涉及内嵌证据的旧复查令牌可能需要重新确认。旧版客户端不能识别内嵌撤回，可能继续提示旧异常或孤立记录。使用这些操作前请统一治理客户端，备份笔记与整个管理区。

<a id="v042"></a>
## v0.4.2 新增 · 证据完整性

以已登记的 Demo 项目为例。先刷新获授权的索引，再查看逐条证据和汇总。只想读取缓存时跳过第一行。

```bash
docos review --project Demo --refresh
docos evidence list --project Demo
docos status --project Demo
```

- `health_issues` 列出每条证据的问题。`review_status` 表示所属笔记当前需要复查（required）、当前问题已确认（reviewed）或无需复查（not_required）。同一笔记的其他证据或上游关系也可能触发复查。
- `evidence_health` 统计正常（valid）、文件缺失（missing）、版本变化（stale）、无法确认（unknown）、来源解绑（detached）、已过期（expired）、尚未生效（not_yet_valid）和判断变化（claim_changed）。正常仅代表按本次可用的快照与绑定规则未发现异常。单条证据可有多个问题，去重总数看 `unhealthy_evidence`。
- **退出码变化**。只要存在异常证据，`status` 与 `doctor --governance` 都会返回 `ok=false` 和退出码 1。脚本应保留 JSON 输出。普通 `doctor` 行为不变。
- 例如删除一个已绑定的结果文件后，刷新并人工确认，可能看到 `review_required=0` 和 `unhealthy_evidence=1`。检查原文件或挂载，恢复后再次刷新。若版本已经变化，核实新证据并由人工决定是否撤回旧的独立绑定、建立新绑定。确认复查不会更新绑定或改写笔记。
- 单个来源的历史写入失败时，其他来源继续刷新。修复写入问题后重新刷新，检查 `unavailable_roots`。升级沿用原有格式及复查记录。

<a id="v041"></a>
## v0.4.1 新增 · 治理一致性与故障隔离

### 日常检查

下面以已注册项目 Demo 为例。内嵌项目可把 `--project Demo` 换成 `--path ./Lab`。治理检查不接受临时工作区。

```bash
docos --version
docos status --project Demo
docos doctor --project Demo --governance
docos review --project Demo --refresh
docos evidence list --project Demo
docos proposals list --project Demo
```

- **status 与 doctor --governance** 读取相同的治理摘要。普通 doctor 继续只校验笔记。摘要显示文档、证据、关系、提案、待复查条目、孤立记录、损坏记录和不可用来源。查看 `roots` 中的 last_attempt 与 last_success，区分最近一次尝试和上次成功快照。
- **离线与缓存**。index、refresh、外部项目 context 和带 --refresh 的治理查询会记录已授权来源的检查结果。已知离线后仍可查历史文件，关联证据显示 unknown，待办不会因读缓存而消失。重新连接后主动刷新。scan 与 diff 是预览，不更新观测记录。
- **判断与证据**。新增证据同时绑定判断摘要和来源版本。标题、正文、类型、归档状态变化会触发复查。仅改标签不触发新格式证据的判断复查。evidence list 的 claim_changed 和 status 分开表示两者的变化。
- **提案与依据**。提案的 pending、conflict、rejected 仍描述流程或目标基线。新增 source_status 和 review_required。即使草稿仍处于 pending，所附来源也可能已变化、解绑或不可用。stale_proposals 统计这类未驳回提案。
- **复查令牌**。已绑定文件按来源和相对路径独立计数。已记录的 B→C→B 会产生新的复查令牌。无关文件变化或反复读取不会推进该证据的序号。笔记内容轮次在建立绑定、治理刷新和复查确认时记录。仅用旧版工具或只读缓存查询，不能保证记住每一次往返变化。
- **故障隔离**。检测到孤立引用或异常来源时摘要退出码为 1。治理 JSON 损坏时可用查询会尽量返回其余记录，输出 incomplete、damaged 并以 1 退出。此时暂停治理写入，先备份并从可信副本恢复，再运行治理自检。不能把残缺列表当成全部结果。孤立记录不会自动删除，普通笔记操作仍独立可用。

### 升级与备份

1. 运行 `docos --version` 确认输出为 `0.5.3`。软链接直接使用新源码，独立副本需从原始 CLI 执行 `docos adapter update --all`。
2. 备份项目的笔记与整个 `.docos/`。本版新增 `.docos/observations/`，为每个绑定和项目笔记分开保存带校验和的 JSON。**这些文件承载历史，不能当作 SQLite 缓存清理。** 若历史丢失，新绑定记录将保守地要求复核。不得用删除历史的方式修复错误。
3. 旧项目无需批量改写。建议先执行一次 `docos review --project Demo --refresh`，重新取得令牌。旧复查记录保留，旧令牌不会直接替代本版确认。v0.4.0 独立证据沿用完整修订哈希，标签变化也可能触发复查。更旧的内嵌来源没有判断摘要，首次治理刷新只能从当时状态开始跟踪。
4. 默认仍只读取外部文件名、大小和修改时间。两次观察之间的瞬时变化，以及大小和时间均未改变的替换，可能无法识别。没有新增内容哈希扫描、审批写回或事务恢复。

性能复测可运行 `python3 tests/benchmark_governance.py --count 10000`。脚本在临时项目中用真实 CLI 提案作模板生成校验有效的记录，测量本地读取耗时，完成后清理。

<a id="v04"></a>
## v0.4.0 新增 · 证据、复查与独立提案

### 从旧版本升级

先运行 `docos --version` 确认版本不低于 0.4.0。软链接安装直接读取本地源码。副本安装请从更新后的原始 CLI 运行 `docos adapter update --all`，再用 `docos adapter doctor` 检查。新会话可重新读取技能说明。

保留旧版 Markdown 的 `schema: 1` 以及 `active`、`archived` 两种状态。v0.4 的治理记录写入项目管理区 `.docos/governance/`。外部项目的管理区位于 Vault，内嵌项目的管理区位于项目内部。首次新增记录时才创建该目录。需要备份整个管理区，不能只保存 SQLite 索引。旧版可以读取原笔记，但不会显示新记录，也不会执行复查规则。

### 可直接运行的演示

下面的脚本创建临时项目，模拟一条证据变化和两条关联笔记。只修改临时文件，退出后自动清理。已安装时使用 `docos`，在源码根目录运行时优先使用本地脚本。

```bash
(
  set -eu
  D=docos
  if [ -x "$PWD/skills/docos/scripts/docos.py" ]; then D="$PWD/skills/docos/scripts/docos.py"; fi
  demo="$(mktemp -d)"
  trap 'rm -rf "$demo"' EXIT
  export DOCOS_HOME="$demo/state"
  mkdir "$demo/source"
  printf 'sample A\n' > "$demo/source/sample.txt"
  "$D" attach "$demo/source" --name Trial
  "$D" index Trial

  # 取出 v0.1 笔记的 ID 和内容版本
  fact=$("$D" capture --project Trial fact "样本" "使用 A 样本")
  note=$("$D" capture --project Trial judgment "比较" "需要独立验证")
  F=$(printf '%s' "$fact" | python3 -c 'import json,sys; print(json.load(sys.stdin)["meta"]["id"])')
  N=$(printf '%s' "$note" | python3 -c 'import json,sys; print(json.load(sys.stdin)["meta"]["id"])')
  V=$(printf '%s' "$note" | python3 -c 'import json,sys; print(json.load(sys.stdin)["revision"])')

  # 给既有笔记添加证据、建立方向明确的关系
  "$D" evidence add --project Trial "$F" main:sample.txt --author human --reason "记录实验样本"
  "$D" relate --project Trial "$F" supports "$N" --author human --reason "判断基于该样本"
  "$D" impact --project Trial "$F"

  # 仅修改演示用数据，检查证据变化和直接受影响的判断
  printf 'sample B expanded\n' > "$demo/source/sample.txt"
  "$D" review --project Trial --refresh

  # 保存供审查的草稿，检查正式笔记仍保持原样
  "$D" propose --project Trial "$N" "请在 B 样本上重新验证" --base-revision "$V" --author assistant --reason "样本变化" --priority high
  "$D" proposals list --project Trial
  "$D" search "比较" --project Trial
)
```

预期 `impact.direct` 列出判断 ID，`review.required` 为 2，`counts.pending` 为 1。最后的搜索仍返回“需要独立验证”，草稿不会进入正式笔记搜索。

### 命令速查

下表省略了必需的作用域。外部项目使用 `--project Demo`。内嵌项目使用 `--path ./Lab`，已注册时也可用项目别名。治理命令不接受临时 Workspace。ID 和 revision 可从 `docos context --project Demo` 的 `results[].meta.id` 与 `results[].revision` 取得。

| 命令 | 使用场景 | 行为 |
| --- | --- | --- |
| `evidence add NOTE ROOT:PATH` | 给已存在的笔记补充索引证据，仅限外部项目 | 保存来源绑定、相对路径和元数据快照 |
| `evidence list [--note NOTE]` | 检查证据和时效 | 包括旧版 capture 的来源，默认读缓存 |
| `relate A supports B`、`relations` | 声明 A 支持 B 或列出关系 | 新关系独立保存 |
| `impact A` | 查 A 影响的对象 | 区分直接和间接影响，循环自动终止 |
| `review [--refresh] [--limit 10]` | 查看需要复查的项目 | 默认读缓存，加 --refresh 才刷新已索引目录 |
| `reviewed NOTE TOKEN` | 记录人工复查意见 | 重新核对来源与令牌，变化或不可用时拒绝过期确认 |
| `review --history` | 查看复查和撤回历史 | 不修改原始判断 |
| `propose NOTE DRAFT --base-revision REV` | 对指定版本提出修改 | 保存独立草稿，支持 --field、--priority 和重复传入 --source |
| `proposals list [--history] [--limit 10]` | 查看积压和优先级 | 按目标和字段分组，保留每份提案，默认隐藏已批准和已驳回项 |
| `proposals show ID`、`proposals reject ID` | 查看原始建议或记录驳回理由 | 驳回保留原文和决定，不写回笔记 |
| `retract ID` | 撤回证据或关系（内嵌证据需 v0.4.3+） | 保留历史，不删除来源文件或原笔记 |

**写入治理记录的命令都需要** `--author 名称 --reason "理由"`。名称由调用者声明，不提供认证。记录校验和用于发现意外改动，不提供防篡改保证。复查令牌来自 `review.items[].token`，只对当前问题组合有效。复查确认不修改证据状态。来源版本再次变化时会重新评估。未观察到的往返修改仍可能漏检。

**时间与影响**　`evidence add` 可指定 `--observed-at`、`--valid-from`、`--valid-until`。使用带时区的 ISO 8601 时间，如 `2027-01-01T00:00:00Z`。有效期包含起点，不包含终点。内容检查仍基于大小和修改时间。需要实际访问来源时使用 `review --refresh` 或 `evidence list --refresh`。来源离线返回 unknown，不能当作证据失效。

**八类关系**　`supports`、`constrains`、`supersedes` 从 A 影响 B。`depends_on` 和 `derived_from` 从 B 影响 A。`contradicts` 双向提示。`references` 和 `responds_to` 只作关联。复查只传播到直接依赖，间接项通过 impact 查询。取代关系不会自动归档旧笔记。

**提案边界**　优先级依次为 high、normal、low，同级优先展示较早提交的组。组内支持数不代表可信度。基线变化会显示 conflict，不会自动合并。v0.4.0 暂不提供 accept、自动写回、事务恢复或强制权限隔离。

<a id="v031"></a>
## v0.3.1 新增 · 故障恢复

- 每个来源由独立的只读扫描进程处理，默认 60 秒超时。远程或超大目录可用 `DOCOS_SCAN_TIMEOUT=180 docos refresh Demo` 调整。超时或遍历期间目录结构变化时，保留旧快照并报告 unavailable。超时范围仅覆盖索引扫描，首次绑定、系统挂载和本地存储操作仍取决于文件系统。
- 已有索引的目录突然变空时，检查挂载状态和排除规则。确认文件确实已全部移除后，运行 `docos index Demo --root source` 接受空结果。此保护无法识别所有远程文件系统的部分缺失。
- 遇到可识别的 SQLite 格式损坏时，缓存查询报告受影响的来源。刷新在完整扫描成功后重建对应索引，原文件保留在同目录的 `.damaged-*` 文件中。来源离线、数据库被占用或存在事务旁文件时，不强制替换。重建报告中的 added 表示重建的条目，不等于新发现的文件。
- 同一 DOCOS_HOME 下的 CLI 操作仍使用文件锁协调。慢来源会让并发请求等待。锁只协调本地 DocOS 进程，不协调其他编辑器或多机写入。
- 运行 `python3 tests/benchmark_index.py` 可在临时目录创建十万个空文件进行基准测试，结束后自动清理。

<a id="v03"></a>
## v0.3 新增 · 外部项目和多目录索引

已确定采用 **External-first + Multi-root + Incremental Sync**。已有目录默认只读接入，多个来源可组成一个长期项目，按需检测变化并更新外部索引。详见 [v0.3 架构决策与验收标准](docs/architecture-v0.3.md)。如需保持原目录不变，请用下方的外部模式。旧版 `init --existing` 仍会在目标目录写入项目元数据。

### 联合管理已有目录

以下示例把代码和文档放在同一个逻辑项目中。将路径替换为实际目录。没有安装命令行入口时，可用仓库内的 `skills/docos/scripts/docos.py` 代替 `docos`。

```bash
docos create Demo --virtual
docos root add Demo ./Example/Source --as source --exclude '*.tmp'
docos root add Demo ./Example/Docs --as docs --max-depth 2
docos root list Demo
docos scan Demo --dry-run
docos index Demo --level 1
docos context --project Demo
docos search README --project Demo
```

单一来源也可直接用 `docos attach /absolute/path --name P` 创建项目，默认别名为 `main`。随后执行 `docos index P`。外部项目自动注册，资料保存在 `$DOCOS_HOME/vaults/<项目ID>`，默认位于 `~/.docos/vaults/`。请备份整个 DOCOS_HOME，尤其是注册表、映射与人工笔记。禁止将来源与 DOCOS_HOME 相互嵌套。同一项目内不接受重叠的来源。不同项目可共享目录，授权和索引各自独立。

### 扫描与刷新

| 命令 | 作用 |
| --- | --- |
| `scan Demo --dry-run` | 预览元数据差异，不保存索引或授予持续扫描权限 |
| `index Demo --root source` | 为指定目录建立基线并允许后续刷新，省略根别名则覆盖所有已绑定目录 |
| `diff Demo` | 查看已索引目录的变化，不提交变化 |
| `refresh Demo` | 逐个刷新已索引目录，返回新增、修改、缺失文件 |
| `context --project Demo` | 先刷新已授权的来源，再返回笔记、文件列表和各来源状态 |
| `context --project Demo --cached` | 只查看已有快照。search 和临时工作区查询也只用缓存 |
| `root rebind Demo source /new/path` | 重新定位。设备号或 inode 改变时分配新绑定 ID，需再次 index |
| `root remove Demo source` | 解除单个绑定，保留历史笔记与本地快照 |
| `detach Demo` | 解除所有绑定，保留注册项目，旧文件退出查询范围 |

索引只保存相对路径、文件大小和纳秒修改时间。每次刷新会遍历授权范围，按差异更新 SQLite 文件行。不会读取源文件正文、计算内容哈希或调用模型。同大小且修改时间相同的变化可能无法发现。文件改名按缺失和新增处理。查询的 `results` 和 `files` 分别受 `--limit` 限制，正文预算只适用于笔记。大目录建议先限制深度和排除范围，远程文件系统可能导致扫描等待。

默认跳过隐藏项、符号链接、部分缓存和常见凭据文件。过滤规则不能保证识别所有敏感文件名。可重复提供 `--exclude`，按区分大小写的相对路径通配符匹配。深度 0 只看根目录文件。跨设备的子挂载点需排除并单独管理。请直接绑定移动盘挂载目录，避免将挂载点上级目录作为来源。

### 来源与判断

假设 source 下有已索引的 README.md，可记录一条带来源的判断。

```bash
docos capture --project Demo judgment "方案选择" "保留基线以便对照" --source source:README.md
docos context --project Demo
```

可重复指定 `--source`。引用保存快照中的绑定 ID、相对路径、元数据和观察时间。查询时按引用顺序显示 `source_status`。元数据匹配为 current，已变化为 stale，完整扫描后找不到为 missing，已移除绑定为 detached。cached 仅代表缓存匹配。离线或无法确认时标为 unknown。刷新不改写历史笔记。删除可重建的索引后，下次刷新会重新建立基线。

来源不可用时保留上次成功快照，其他目录独立刷新。显式扫描或刷新遇到不可用目录返回退出码 1。context 仍返回可用结果，请检查 `sources` 中各来源的 state 与 last_success。缓存不可当作当前事实。

<a id="v02"></a>
## v0.2 新增 · 框架适配器

用原始仓库的 `docos` 管理入口。每个入口共享同一套文档格式和命令。副本也能独立执行文档操作。多个入口要共享注册表与临时工作区，需使用相同的 `DOCOS_HOME` 和可访问的项目路径。

| 名称 | 默认入口 | 默认方式 |
| --- | --- | --- |
| codex | `$CODEX_HOME/skills/docos`，默认 `~/.codex/skills/docos` | 软链接 |
| dsh | `$DSH_HOME/skills/docos`，默认 `~/.dsh/skills/docos` | 副本 |
| qoder | `~/.qoder/skills/docos` | 副本 |
| generic | `$DOCOS_GENERIC_HOME/skills/docos`，需指定绝对路径作为根目录 | 副本 |

只读检查可先运行以下命令。

```bash
docos adapter list
docos adapter detect
docos adapter doctor
docos adapter verify codex
```

`detect` 分开报告可执行文件、配置目录和入口状态。`doctor` 默认允许尚未安装的入口，指定名称时要求已安装。`verify NAME` 执行同样的单入口检查。检查仅覆盖本机文件、Python 命令和副本完整性。`runtime_verified=false` 表示尚未在宿主会话中验证。可在新会话中让宿主用 DocOS 对指定测试项目运行 doctor 并对照项目 ID。权限由宿主控制。

按需安装和维护，下面各行是独立示例。

```bash
docos adapter install dsh
docos adapter install qoder --mode copy
docos adapter install generic --mode symlink
docos adapter update dsh
docos adapter update --all
docos adapter uninstall qoder
```

- 软链接直接使用源码。副本通过 `update` 从本地源码刷新，即使版本号未变也会重新复制。`current` 表示入口有效且版本相符。更新不下载源码，批量更新跳过缺失入口并逐项报告结果。
- 安装不会覆盖同名目录。切换方式前先卸载。副本带有文件摘要，检测到手工修改、额外文件或归属冲突时停止操作。请先另存改动并移走冲突目录。卸载保留公共命令和项目资料。
- 适配器配置位于 `skills/docos/adapters/*.json`。新增兼容框架时可参照 generic 配置声明名称、命令、根目录、默认策略和能力要求。只读命令不启动框架。失败项请查看 JSON 中的 `state` 和 `error`。

<a id="v01"></a>
## v0.1 新增 · 内嵌笔记和临时工作区

新建项目使用 `docos init ./Lab --profile research`。在非空项目内建立管理区使用 `docos init ./Lab --existing --profile research`，会在指定目录新增项目元数据。

以下命令在临时目录中演示两个独立项目。安装前也可在项目根目录运行。

```bash
(
  set -e
  D="$PWD/skills/docos/scripts/docos.py"
  demo="$(mktemp -d)"
  export DOCOS_HOME="$demo/state"
  "$D" init "$demo/A"
  "$D" init "$demo/B"
  "$D" register A "$demo/A"
  "$D" register B "$demo/B"
  "$D" capture "$demo/A" intention "学习目标" "本周完成示例练习"
  "$D" capture "$demo/B" action "下一步" "整理习题解答"
  "$D" workspace create study A B --hours 2
  "$D" context --workspace study
  "$D" workspace remove study B
  "$D" workspace close study
  "$D" doctor --path "$demo/A"
)
```

## 长期设计原则

**Harness-independent（与执行框架解耦）**。用户可以更换模型或执行框架，继续使用原有项目、笔记和工作区。即使移除所有框架入口，用户仍可通过本地 CLI 检索、修改和恢复笔记。

- 内核统一管理文档格式、ID、修订校验、备份和工作区范围。项目数据不依赖特定框架的会话 ID、配置或账号。
- 通用 `SKILL.md` 描述操作流程。Adapter 负责框架特有的技能发现、安装和调用差异，优先复用现有 CLI。支持相同格式的框架可以共用一份技能目录。
- 新增适配器须在临时项目验证跨入口读写、旧修订拒写和工作区关闭后的访问行为。卸载时只移除该适配器管理的入口，保留项目数据和其他入口。

## 维护

- 用 `python3 -m unittest discover -s tests -v` 回归测试。CLI 版本与笔记结构版本独立。扩展检索时实现 SearchProvider.score，传给 query。评分器只处理已选择的笔记。
- 文档使用 Markdown 和 JSON 形式的 YAML 头。只读检索每次按需构建内存索引。运行时配置、备份、原始笔记分别位于 ~/.docos、项目的 .docos 和 DocOSNotes。注意项目的版本管理忽略规则，避免误提交本地备份。
- 标识符绑定笔记，改名时保持 ID。修改前记录 revision。archive、link、restore 自动备份单份旧文档，备份哈希随结果返回。项目级备份仍需单独安排。
- 工作区按次检查过期时间。显式 close 可移除描述文件。工作区只约束本工具的读操作，不能阻止主程序自行读取文件。
- 详细命令及限制见 [操作指南](skills/docos/references/operations.md)。首版未包含自动迁移、后台定时、语义检索、跨设备同步或 MCP 服务。
