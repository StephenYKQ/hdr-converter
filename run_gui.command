#!/bin/zsh

set -e
cd "${0:A:h}"

for env_dir in .venv-mac .venv; do
  if [[ -x "$env_dir/bin/python" ]]; then
    exec "$env_dir/bin/python" gui.py
  fi
done

print -u2 'No project Python environment found. Run: uv sync'
exit 1
