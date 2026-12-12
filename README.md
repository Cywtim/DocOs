# DocOS 0.1.0

面向 macOS 和 Linux 的本地文档 Skill。仅依赖 Python 3.9+ 标准库。macOS 安装脚本另需 Git。无后台进程、联网调用或全盘索引。

## 安装与试用

在 macOS 双击 `Install-DocOS.command`。它把本地版本复制到空的 `~/Documents/DocOs`，运行测试，通过后为 Codex 和命令行创建链接。目标非空或同名入口冲突时停止，不覆盖其他安装。Skill 位于 `skills/docos`，程序位于 `skills/docos/scripts/docos.py`。安装目录保存程序，个人笔记按项目分别存放。

在新对话中可以说「$docos 为我指定的两个项目建立 2 小时只读工作区，按目标、判断和下一步汇总」。已有项目先初始化并登记别名。仅登记不会扫描仓库。已有内容需要明确选择并摘录，原文不会自动进入查询范围。

## 一次独立演示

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

## 维护

- 用 `python3 -m unittest discover -s tests -v` 回归测试。CLI 版本与笔记结构版本独立。扩展检索时实现 SearchProvider.score，传给 query。评分器只处理已选择的笔记。
- 文档使用 Markdown 和 JSON 形式的 YAML 头。只读检索每次按需构建内存索引。运行时配置、备份、原始笔记分别位于 ~/.docos、项目的 .docos 和 DocOSNotes。注意项目的版本管理忽略规则，避免误提交本地备份。
- 标识符绑定笔记，改名时保持 ID。修改前记录 revision。archive、link、restore 自动备份单份旧文档，备份哈希随结果返回。项目级备份仍需单独安排。
- 工作区按次检查过期时间。显式 close 可移除描述文件。工作区只约束本工具的读操作，不能阻止主程序自行读取文件。
- 详细命令及限制见 [操作指南](skills/docos/references/operations.md)。首版未包含自动迁移、后台定时、语义检索、跨设备同步、Qoder 和 DSH 的专用安装器。
