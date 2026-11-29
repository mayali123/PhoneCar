#!/usr/bin/env bash
set -euo pipefail
project_dir=$(cd -- "$(dirname -- "$0")" && pwd)
python_bin=${DELTA2C_PYTHON:-"$project_dir/.venv/bin/python"}
if [[ ! -x "$python_bin" ]]; then
    echo '请先创建虚拟环境并安装 requirements-viewer.txt（见 README.md）。' >&2
    exit 1
fi
exec "$python_bin" "$project_dir/tools/delta2c_launch.py" "$@"
