#!/usr/bin/env bash
# 一键重建并运行盲改席申诉演练，然后跑全部单元测试与磁盘复核。
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m appealdesk.cli all
echo
echo "==================== verify ===================="
python3 -m appealdesk.cli verify
echo
echo "==================== unit tests ===================="
python3 -m unittest discover -s tests -v
