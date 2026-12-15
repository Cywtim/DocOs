#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
src="$(pwd -P)"
dst="$HOME/Documents/DocOs"
skill="${CODEX_HOME:-$HOME/.codex}/skills/docos"
bin="$HOME/.local/bin/docos"
fail() { echo "$1" >&2; exit 1; }
for pair in "$skill" "$bin"; do
  if [[ -e "$pair" || -L "$pair" ]]; then
    expected="$dst/skills/docos"
    [[ "$pair" == "$bin" ]] && expected="$expected/scripts/docos.py"
    [[ -L "$pair" && "$(readlink "$pair")" == "$expected" ]] || fail "已有其他安装，保留原样 $pair"
  fi
done
version="$(cat .docos-release)"
[[ "$(python3 skills/docos/scripts/docos.py --version)" == "$version" ]] || fail "当前 CLI 与版本文件不一致"
if [[ "$src" != "$dst" ]]; then
  [[ "$(git show HEAD:.docos-release)" == "$(cat .docos-release)" ]] || fail "源码版本尚未提交，请从已提交的版本安装"
  git diff --quiet HEAD -- skills/docos Install-DocOS.command tests || fail "程序或测试尚未提交，请从干净的版本安装"
  [[ ! -L "$dst" ]] || fail "目标为符号链接，停止"
  if [[ -e "$dst/.docos-release" ]]; then
    [[ "$(git -C "$dst" rev-parse HEAD)" == "$(git rev-parse HEAD)" ]] || fail "目标已有其他版本，停止"
  else
    mkdir -p "$dst"
    [[ -z "$(ls -A "$dst")" ]] || fail "目标目录非空，停止以保护已有文件 $dst"
    git clone --no-local --quiet "$src" "$dst"
    git -C "$dst" remote remove origin
  fi
fi
cd "$dst"
[[ "$(cat .docos-release)" == "$version" && "$(python3 skills/docos/scripts/docos.py --version)" == "$version" ]] || fail "安装目标版本不一致"
python3 -m unittest discover -s tests
mkdir -p "$(dirname "$bin")"
python3 skills/docos/scripts/docos.py adapter install codex --mode symlink
[[ -L "$bin" ]] || ln -s "$dst/skills/docos/scripts/docos.py" "$bin"
"$bin" --version
echo "DocOS 已安装至 $dst"
echo "打开新对话，输入 \$docos 查看使用方法。"
