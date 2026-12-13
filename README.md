# DocOS 0.4.1

DocOS 是本地文档管理工具。可以在原项目内保存笔记，也可以把多个只读目录关联到独立知识库。支持 macOS 和 Linux，运行时只需 Python 3.9+ 标准库。无后台进程、联网调用或全盘索引。

**v0.4.1 新增治理自检和逐条证据变化追踪。** 先用 `docos status --project TDE` 查看积压、来源状态和异常。需要重新访问已授权目录时，运行 `docos review --project TDE --refresh`。提案仍然不会自动写回正式笔记。

## 按版本查新增用法

下表以代码项目 TDE 为例。表中命令表示各版本首次提供的能力。新版本继续支持前面各行的用法。

| 版本 | 这一版新增了什么 | 常用入口 | 主要写入位置 |
| --- | --- | --- | --- |
| [v0.1](#v01) | **内嵌项目**、笔记、搜索、临时工作区和恢复 | `docos init ./Lab --profile research` | 项目里的 `.docos/` 与 `DocOSNotes/` |
| [v0.2](#v02) | **多框架适配**，管理 Codex、DSH、Qoder 等入口 | `docos adapter doctor` | 检查不改入口，安装和更新写入框架目录 |
| [v0.3](#v03) | **外部项目和多目录联合索引**，来源目录保持只读 | `docos attach ./Lab --name TDE` | 注册表和独立 Vault |
| [v0.3.1](#v031) | **超时、异常空目录保护、损坏索引恢复** | `DOCOS_SCAN_TIMEOUT=180 docos refresh TDE` | 独立索引，损坏时保留原副本 |
| [v0.4.0](#v04) | **证据、关系、影响分析、复查与分组提案** | `docos review --project TDE`、`docos proposals list --project TDE` | 查询默认读缓存，治理记录单独保存 |
| [v0.4.1](#v041) | **逐条变化序号、离线记忆、异常隔离、治理自检** | `docos status --project TDE`、`docos doctor --project TDE --governance` | 查询读缓存，正式刷新将观测记录写入管理区 |

**如何选择**　已有目录要求零写入时，直接使用 v0.3 的 `attach` 或 `create`。希望笔记随仓库一起移动时，使用 v0.1 的 `init`。两种方式都能使用 v0.4。无需逐版安装或迁移旧笔记。

## 安装与试用

在 macOS 双击 `Install-DocOS.command`。它把本地版本复制到空的 `~/Documents/DocOs`，运行测试，通过后为 Codex 和命令行创建链接。目标非空或同名入口冲突时停止，不覆盖其他安装。Skill 位于 `skills/docos`，程序位于 `skills/docos/scripts/docos.py`。安装目录保存程序，个人笔记按项目分别存放。

在新对话中可以说「$docos 为我指定的两个项目建立 2 小时只读工作区，按目标、判断和下一步汇总」。已有项目先初始化并登记别名。仅登记不会扫描仓库。已有内容需要明确选择并摘录，原文不会自动进入查询范围。

<a id="v041"></a>
## v0.4.1 新增 · 治理一致性与故障隔离

### 日常检查

下面以已注册项目 TDE 为例。内嵌项目可把 `--project TDE` 换成 `--path ./Lab`。治理检查不接受临时工作区。

```bash
docos --version
docos status --project TDE
docos doctor --project TDE --governance
docos review --project TDE --refresh
docos evidence list --project TDE
docos proposals list --project TDE
```

- **status 与 doctor --governance** 读取相同的治理摘要。普通 doctor 继续只校验笔记。摘要显示文档、证据、关系、提案、待复查条目、孤立记录、损坏记录和不可用来源。查看 `roots` 中的 last_attempt 与 last_success，区分最近一次尝试和上次成功快照。
- **离线与缓存**。index、refresh、外部项目 context 和带 --refresh 的治理查询会记录已授权来源的检查结果。已知离线后仍可查历史文件，关联证据显示 unknown，待办不会因读缓存而消失。重新连接后主动刷新。scan 与 diff 是预览，不更新观测记录。
- **判断与证据**。新增证据同时绑定判断摘要和来源版本。标题、正文、类型、归档状态变化会触发复查。仅改标签不触发新格式证据的判断复查。evidence list 的 claim_changed 和 status 分开表示两者的变化。
- **提案与依据**。提案的 pending、conflict、rejected 仍描述流程或目标基线。新增 source_status 和 review_required。即使草稿仍处于 pending，所附来源也可能已变化、解绑或不可用。stale_proposals 统计这类未驳回提案。
- **复查令牌**。已绑定文件按来源和相对路径独立计数。已记录的 B→C→B 会产生新的复查令牌。无关文件变化或反复读取不会推进该证据的序号。笔记内容轮次在建立绑定、治理刷新和复查确认时记录。仅用旧版工具或只读缓存查询，不能保证记住每一次往返变化。
- **故障隔离**。检测到孤立引用或异常来源时摘要退出码为 1。治理 JSON 损坏时可用查询会尽量返回其余记录，输出 incomplete、damaged 并以 1 退出。此时暂停治理写入，先备份并从可信副本恢复，再运行治理自检。不能把残缺列表当成全部结果。孤立记录不会自动删除，普通笔记操作仍独立可用。

### 升级与备份

1. 运行 `docos --version` 确认输出为 `0.4.1`。软链接直接使用新源码，独立副本需从原始 CLI 执行 `docos adapter update --all`。
2. 备份项目的笔记与整个 `.docos/`。本版新增 `.docos/observations/`，为每个绑定和项目笔记分开保存带校验和的 JSON。**这些文件承载历史，不能当作 SQLite 缓存清理。** 若历史丢失，新绑定记录将保守地要求复核。不得用删除历史的方式修复错误。
3. 旧项目无需批量改写。建议先执行一次 `docos review --project TDE --refresh`，重新取得令牌。旧复查记录保留，旧令牌不会直接替代本版确认。v0.4.0 独立证据沿用完整修订哈希，标签变化也可能触发复查。更旧的内嵌来源没有判断摘要，首次治理刷新只能从当时状态开始跟踪。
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

下表省略了必需的作用域。外部项目使用 `--project TDE`。内嵌项目使用 `--path ./Lab`，已注册时也可用项目别名。治理命令不接受临时 Workspace。ID 和 revision 可从 `docos context --project TDE` 的 `results[].meta.id` 与 `results[].revision` 取得。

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
| `proposals list [--history] [--limit 10]` | 查看积压和优先级 | 按目标和字段分组，保留每份提案，默认隐藏已驳回项 |
| `proposals show ID`、`proposals reject ID` | 查看原始建议或记录驳回理由 | 驳回保留原文和决定，不写回笔记 |
| `retract ID` | 撤回独立证据或关系 | 保留历史，不删除来源文件或原笔记 |

**写入治理记录的命令都需要** `--author 名称 --reason "理由"`。名称由调用者声明，不提供认证。记录校验和用于发现意外改动，不提供防篡改保证。复查令牌来自 `review.items[].token`，只对当前问题组合有效。复查确认不修改证据状态。来源版本再次变化时会重新评估。未观察到的往返修改仍可能漏检。

**时间与影响**　`evidence add` 可指定 `--observed-at`、`--valid-from`、`--valid-until`。使用带时区的 ISO 8601 时间，如 `2027-01-01T00:00:00Z`。有效期包含起点，不包含终点。内容检查仍基于大小和修改时间。需要实际访问来源时使用 `review --refresh` 或 `evidence list --refresh`。来源离线返回 unknown，不能当作证据失效。

**八类关系**　`supports`、`constrains`、`supersedes` 从 A 影响 B。`depends_on` 和 `derived_from` 从 B 影响 A。`contradicts` 双向提示。`references` 和 `responds_to` 只作关联。复查只传播到直接依赖，间接项通过 impact 查询。取代关系不会自动归档旧笔记。

**提案边界**　优先级依次为 high、normal、low，同级优先展示较早提交的组。组内支持数不代表可信度。基线变化会显示 conflict，不会自动合并。v0.4.0 暂不提供 accept、自动写回、事务恢复或强制权限隔离。

<a id="v031"></a>
## v0.3.1 新增 · 故障恢复

- 每个来源由独立的只读扫描进程处理，默认 60 秒超时。远程或超大目录可用 `DOCOS_SCAN_TIMEOUT=180 docos refresh TDE` 调整。超时或遍历期间目录结构变化时，保留旧快照并报告 unavailable。超时范围仅覆盖索引扫描，首次绑定、系统挂载和本地存储操作仍取决于文件系统。
- 已有索引的目录突然变空时，检查挂载状态和排除规则。确认文件确实已全部移除后，运行 `docos index TDE --root model` 接受空结果。此保护无法识别所有远程文件系统的部分缺失。
- 遇到可识别的 SQLite 格式损坏时，缓存查询报告受影响的来源。刷新在完整扫描成功后重建对应索引，原文件保留在同目录的 `.damaged-*` 文件中。来源离线、数据库被占用或存在事务旁文件时，不强制替换。重建报告中的 added 表示重建的条目，不等于新发现的文件。
- 同一 DOCOS_HOME 下的 CLI 操作仍使用文件锁协调。慢来源会让并发请求等待。锁只协调本地 DocOS 进程，不协调其他编辑器或多机写入。
- 运行 `python3 tests/benchmark_index.py` 可在临时目录创建十万个空文件进行基准测试，结束后自动清理。

<a id="v03"></a>
## v0.3 新增 · 外部项目和多目录索引

已确定采用 **External-first + Multi-root + Incremental Sync**。已有目录默认只读接入，多个来源可组成一个长期项目，按需检测变化并更新外部索引。详见 [v0.3 架构决策与验收标准](docs/architecture-v0.3.md)。如需保持原目录不变，请用下方的外部模式。旧版 `init --existing` 仍会在目标目录写入项目元数据。

### 联合管理已有目录

以下示例把代码和论文放在同一个逻辑项目中。将路径替换为实际目录。没有安装命令行入口时，可用仓库内的 `skills/docos/scripts/docos.py` 代替 `docos`。

```bash
docos create TDE --virtual
docos root add TDE ~/Documents/LLM/Classification --as model --exclude '*.pt'
docos root add TDE ~/Documents/Papers/TDE --as paper --max-depth 2
docos root list TDE
docos scan TDE --dry-run
docos index TDE --level 1
docos context --project TDE
docos search README --project TDE
```

单一来源也可直接用 `docos attach /absolute/path --name P` 创建项目，默认别名为 `main`。随后执行 `docos index P`。外部项目自动注册，资料保存在 `$DOCOS_HOME/vaults/<项目ID>`，默认位于 `~/.docos/vaults/`。请备份整个 DOCOS_HOME，尤其是注册表、映射与人工笔记。禁止将来源与 DOCOS_HOME 相互嵌套。同一项目内不接受重叠的来源。不同项目可共享目录，授权和索引各自独立。

### 扫描与刷新

| 命令 | 作用 |
| --- | --- |
| `scan TDE --dry-run` | 预览元数据差异，不保存索引或授予持续扫描权限 |
| `index TDE --root model` | 为指定目录建立基线并允许后续刷新，省略根别名则覆盖所有已绑定目录 |
| `diff TDE` | 查看已索引目录的变化，不提交变化 |
| `refresh TDE` | 逐个刷新已索引目录，返回新增、修改、缺失文件 |
| `context --project TDE` | 先刷新已授权的来源，再返回笔记、文件列表和各来源状态 |
| `context --project TDE --cached` | 只查看已有快照。search 和临时工作区查询也只用缓存 |
| `root rebind TDE model /new/path` | 重新定位。设备号或 inode 改变时分配新绑定 ID，需再次 index |
| `root remove TDE model` | 解除单个绑定，保留历史笔记与本地快照 |
| `detach TDE` | 解除所有绑定，保留注册项目，旧文件退出查询范围 |

索引只保存相对路径、文件大小和纳秒修改时间。每次刷新会遍历授权范围，按差异更新 SQLite 文件行。不会读取源文件正文、计算内容哈希或调用模型。同大小且修改时间相同的变化可能无法发现。文件改名按缺失和新增处理。查询的 `results` 和 `files` 分别受 `--limit` 限制，正文预算只适用于笔记。大目录建议先限制深度和排除范围，远程文件系统可能导致扫描等待。

默认跳过隐藏项、符号链接、部分缓存和常见凭据文件。过滤规则不能保证识别所有敏感文件名。可重复提供 `--exclude`，按区分大小写的相对路径通配符匹配。深度 0 只看根目录文件。跨设备的子挂载点需排除并单独管理。请直接绑定移动盘挂载目录，避免将挂载点上级目录作为来源。

### 来源与判断

假设 model 下有已索引的 README.md，可记录一条带来源的判断。

```bash
docos capture --project TDE judgment "模型选择" "保留基线以便对照" --source model:README.md
docos context --project TDE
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
  "$D" capture "$demo/A" intention "学习目标" "本周完成微分几何习题"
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
