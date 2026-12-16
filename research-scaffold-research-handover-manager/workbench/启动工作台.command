#!/bin/sh
cd "$(dirname "$0")" || exit 1
export SCAFFOLD_DATA="${SCAFFOLD_DATA:-$PWD/var}"
if command -v python3 >/dev/null; then
    python3 runtime/launcher.py && exit 0
else
    echo '请先安装 Python 3.10 或更新版本。'
fi
printf '按回车键退出。'
read -r answer
