#!/usr/bin/env bash
set -euo pipefail

# One-command live demo runner:
# 1) bootstraps a domain file
# 2) asks two non-interactive reasoning questions
# 3) optionally opens interactive mode

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "$PYTHON_BIN" ]]; then
  if [[ -x .venv/bin/python ]]; then
    PYTHON_BIN=".venv/bin/python"
  else
    PYTHON_BIN="python3"
  fi
fi

if [[ -z "${GEMINI_API_KEY:-}" ]]; then
  echo "ERROR: GEMINI_API_KEY is not set. Configure .env first." >&2
  exit 1
fi

DOMAIN_DESC="${1:-${DATABASE_DOMAIN_DESC:-This is a logistics operations database}}"
SAVE_DOMAIN="${SAVE_DOMAIN:-domains/demo_generated.yaml}"
Q1="${DEMO_Q1:-Why did fulfillment delays spike this week?}"
Q2="${DEMO_Q2:-Which segment contributes most to the decline and why?}"
OPEN_INTERACTIVE="${DEMO_INTERACTIVE:-false}"

printf "\n[1/3] Bootstrapping domain...\n"
printf "Using domain description: %s\n" "$DOMAIN_DESC"
PYTHONPATH=src "$PYTHON_BIN" -m nl2sql.agent \
  --bootstrap "$DOMAIN_DESC" \
  --save-domain "$SAVE_DOMAIN"

printf "\n[2/3] Running question 1 with trace...\n"
PYTHONPATH=src "$PYTHON_BIN" -m nl2sql.agent \
  --domain "$SAVE_DOMAIN" \
  --question "$Q1" \
  --trace

printf "\n[3/3] Running question 2 with trace...\n"
PYTHONPATH=src "$PYTHON_BIN" -m nl2sql.agent \
  --domain "$SAVE_DOMAIN" \
  --question "$Q2" \
  --trace

if [[ "$OPEN_INTERACTIVE" == "true" ]]; then
  printf "\nOpening interactive mode (type 'quit' to exit)...\n"
  PYTHONPATH=src "$PYTHON_BIN" -m nl2sql.agent --domain "$SAVE_DOMAIN"
fi

printf "\nDemo completed successfully.\n"
