#!/usr/bin/env bash
# Cross-platform macOS / Linux launcher for the security-hardened official Google colab-mcp bridge
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
BRIDGE_SCRIPT="${SCRIPT_DIR}/colab_mcp_bridge.py"
NB_URL="https://colab.research.google.com/notebooks/empty.ipynb"

if [[ -f "${REPO_ROOT}/config.json" ]]; then
  PARSED_URL="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf-8")); u=d.get("colab",{}).get("preferred_notebook_url",""); print(u if u and "<YOUR_" not in u else "")' "${REPO_ROOT}/config.json" 2>/dev/null || true)"
  if [[ -n "${PARSED_URL}" ]]; then
    NB_URL="${PARSED_URL}"
  fi
fi

exec uvx --from "git+https://github.com/googlecolab/colab-mcp" python "${BRIDGE_SCRIPT}" --http-port 18765 --notebook-url "${NB_URL}" --open
