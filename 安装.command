#!/bin/bash
# 双击运行：自动安装 Python 3.11 + 全部依赖。只需跑一次。
cd "$(dirname "$0")" || exit 1

echo "=========================================="
echo "  dnfm-auto 环境安装"
echo "=========================================="

# 1. 检查 uv（用来装指定版本 Python 和依赖，比 pip 稳）
if ! command -v uv >/dev/null 2>&1; then
  echo "[1/4] 未找到 uv，正在安装..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
  if ! command -v uv >/dev/null 2>&1; then
    echo "安装 uv 失败。请先安装 Homebrew 后重试："
    echo '  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
    echo "然后 brew install uv"
    read -r -p "按回车关闭..."
    exit 1
  fi
else
  echo "[1/4] uv 已就绪：$(uv --version)"
fi

# 2. 建虚拟环境（Python 3.11，uv 会自动下载，无需系统预装）
echo "[2/4] 创建虚拟环境 (.venv)..."
rm -rf .venv
uv venv .venv --python 3.11
if [ ! -x .venv/bin/python ]; then
  echo "创建虚拟环境失败。"
  read -r -p "按回车关闭..."
  exit 1
fi

# 3. 装依赖：核心包用 --no-deps（绕开 scrcpy-client 的版本约束冲突），再补传递依赖
echo "[3/4] 安装依赖（约 30 秒）..."
uv pip install --python .venv/bin/python --no-deps \
  scrcpy-client==0.4.7 \
  av==18.1.1 \
  opencv-python==5.1.0.95 \
  numpy==2.4.6 \
  adbutils==2.12.0 \
  ncnn==1.0.20261020 \
  pillow==13.0.0
uv pip install --python .venv/bin/python \
  requests==2.34.2 \
  deprecation==2.1.0 \
  retry2==0.9.5 \
  tqdm==4.70.1 \
  certifi==2026.11.20 \
  charset-normalizer==3.5.3 \
  decorator==5.3.2 \
  idna==3.22 \
  packaging==26.4 \
  portalocker==4.4.2 \
  urllib3==2.8.0

# 4. 验证
echo "[4/4] 验证依赖..."
.venv/bin/python -c "import cv2, numpy, av, scrcpy, adbutils, ncnn; print('  依赖检查通过')"
if [ $? -ne 0 ]; then
  echo "依赖检查失败，请把上面的报错发给维护者。"
  read -r -p "按回车关闭..."
  exit 1
fi

echo ""
echo "=========================================="
echo "  安装完成！"
echo "  下一步：双击 启动.command 打开控制窗口"
echo "=========================================="
read -r -p "按回车关闭..."
