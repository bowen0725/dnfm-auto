#!/bin/bash
# 双击运行：打开控制窗口
cd "$(dirname "$0")" || exit 1

# 优先用 .venv（安装脚本建的），本机历史环境叫 .venv311，两个都认
PY=""
if [ -x .venv/bin/python ]; then
  PY=".venv/bin/python"
elif [ -x .venv311/bin/python ]; then
  PY=".venv311/bin/python"
else
  echo "未检测到运行环境。请先双击 安装.command 完成安装。"
  read -r -p "按回车关闭..."
  exit 1
fi

# 用 pythonw 启动可避免弹出多余终端；没有则用 python
PYDIR=$(dirname "$PY")
if [ -x "$PYDIR/pythonw" ]; then
  "$PYDIR/pythonw" gui.py
else
  "$PY" gui.py
fi
