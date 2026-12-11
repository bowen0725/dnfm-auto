#!/bin/bash
# 双击运行：打开控制窗口
cd "$(dirname "$0")" || exit 1

if [ ! -x .venv/bin/python ]; then
  echo "未检测到运行环境。请先双击 安装.command 完成安装。"
  read -r -p "按回车关闭..."
  exit 1
fi

# 用 pythonw 启动可避免弹出多余终端；没有则用 python
if [ -x .venv/bin/pythonw ]; then
  .venv/bin/pythonw gui.py
else
  .venv/bin/python gui.py
fi
