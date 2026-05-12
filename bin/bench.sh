#!/usr/bin/env bash
# ai-security-bench — run security analysis across multiple AI coding tools
# Usage: bench.sh <repo-path> [options]
#   bench.sh /path/to/repo                    # run all tools, auto-label
#   bench.sh /path/to/repo --label v3         # custom run label
#   bench.sh /path/to/repo --only claude,codex  # subset of tools
#   bench.sh /path/to/repo --skip opencode_qwen3
#   bench.sh /path/to/repo --runs 2           # repeat N times
#   bench.sh /path/to/repo --prompt "custom prompt here"
#   bench.sh --compare <repo-name>            # compare all runs for a repo
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
CONFIG="$ROOT_DIR/config.json"
RESULTS_DIR="$ROOT_DIR/results"

# ── Colors ──
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[0;33m'
BLUE='\033[0;34m'; PURPLE='\033[0;35m'; CYAN='\033[0;36m'
BOLD='\033[1m'; DIM='\033[2m'; NC='\033[0m'

log()  { echo -e "${BLUE}[bench]${NC} $*"; }
ok()   { echo -e "${GREEN}[  ok ]${NC} $*"; }
warn() { echo -e "${YELLOW}[warn ]${NC} $*"; }
err()  { echo -e "${RED}[error]${NC} $*" >&2; }
hr()   { echo -e "${DIM}$(printf '─%.0s' {1..60})${NC}"; }

cleanup() { [[ -n "${PROMPT_FILE:-}" ]] && rm -f "$PROMPT_FILE"; }
trap cleanup EXIT

# ── Parse args ──
REPO_PATH=""
LABEL=""
ONLY=""
SKIP=""
NUM_RUNS=1
COMPARE_MODE=false
COMPARE_REPO=""
CUSTOM_PROMPT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --label)    LABEL="$2"; shift 2 ;;
    --only)     ONLY="$2"; shift 2 ;;
    --skip)     SKIP="$2"; shift 2 ;;
    --runs)     NUM_RUNS="$2"; shift 2 ;;
    --compare)  COMPARE_MODE=true; COMPARE_REPO="$2"; shift 2 ;;
    --config)   CONFIG="$2"; shift 2 ;;
    --prompt)   CUSTOM_PROMPT="$2"; shift 2 ;;
    --help|-h)
      echo "Usage: bench.sh <repo-path> [--label NAME] [--only tool1,tool2] [--skip tool1] [--runs N] [--prompt TEXT]"
      echo "       bench.sh --compare <repo-name>"
      echo ""
      echo "Tools: claude, codex, opencode_qwen3, opencode_gptoss"
      echo "       --only cloud     → claude,codex"
      echo "       --only local     → opencode_qwen3,opencode_gptoss"
      exit 0 ;;
    *)          REPO_PATH="$1"; shift ;;
  esac
done

# ── Convenience aliases for --only ──
case "${ONLY}" in
  cloud) ONLY="claude,codex" ;;
  local) ONLY="opencode_qwen3,opencode_gptoss" ;;
esac

# ── Compare mode ──
if $COMPARE_MODE; then
  log "Comparing all runs for ${BOLD}$COMPARE_REPO${NC}"
  python3 "$ROOT_DIR/lib/report.py" --compare "$RESULTS_DIR/$COMPARE_REPO"
  exit $?
fi

# ── Validate ──
if [[ -z "$REPO_PATH" ]]; then
  err "Usage: bench.sh <repo-path> [options]"
  exit 1
fi
REPO_PATH="$(cd "$REPO_PATH" 2>/dev/null && pwd)" || { err "Repo path not found: $REPO_PATH"; exit 1; }
REPO_NAME="$(basename "$REPO_PATH")"

if [[ ! -f "$CONFIG" ]]; then
  err "Config not found: $CONFIG"
  exit 1
fi

# ── Load prompt (write to temp file so quoting can't break anything) ──
PROMPT_FILE="$(mktemp)"
if [[ -n "$CUSTOM_PROMPT" ]]; then
  printf '%s' "$CUSTOM_PROMPT" > "$PROMPT_FILE"
else
  python3 -c "import json,sys; sys.stdout.write(json.load(open('$CONFIG'))['prompt'])" > "$PROMPT_FILE"
fi
PROMPT="$(cat "$PROMPT_FILE")"

ALL_TOOLS=($(python3 -c "import json; [print(t) for t in json.load(open('$CONFIG'))['tools'].keys()]"))
LOCAL_PREFIXES=($(python3 -c "import json; [print(p) for p in json.load(open('$CONFIG')).get('local_tool_prefixes',[])]" 2>/dev/null || true))

# ── Filter tools ──
ACTIVE_TOOLS=()
for tool in "${ALL_TOOLS[@]}"; do
  enabled="$(python3 -c "import json; print(json.load(open('$CONFIG'))['tools']['$tool'].get('enabled', True))")"
  [[ "$enabled" == "False" ]] && continue

  if [[ -n "$ONLY" ]]; then
    echo "$ONLY" | tr ',' '\n' | grep -qw "$tool" || continue
  fi
  if [[ -n "$SKIP" ]]; then
    echo "$SKIP" | tr ',' '\n' | grep -qw "$tool" && continue
  fi

  ACTIVE_TOOLS+=("$tool")
done

if [[ ${#ACTIVE_TOOLS[@]} -eq 0 ]]; then
  err "No tools selected. Available: ${ALL_TOOLS[*]}"
  exit 1
fi

# ── Helper: check if tool is local (needs sequential GPU) ──
is_local() {
  local tool="$1"
  for prefix in "${LOCAL_PREFIXES[@]}"; do
    [[ "$tool" == ${prefix}* ]] && return 0
  done
  return 1
}

# ── Run a single tool ──
run_tool() {
  local tool="$1"
  local run_dir="$2"

  local tool_label
  tool_label="$(python3 -c "import json; print(json.load(open('$CONFIG'))['tools']['$tool']['label'])")"
  local cwd_mode
  cwd_mode="$(python3 -c "import json; print(json.load(open('$CONFIG'))['tools']['$tool']['cwd_mode'])")"
  local output_file="$run_dir/${tool}.json"

  log "Starting ${BOLD}${tool_label}${NC}..."
  local start_ts
  start_ts=$(date +%s)

  # Build command — prompt read from file to avoid shell quoting issues
  local cmd
  cmd="$(python3 -c "
import json, shlex, sys
cfg = json.load(open('$CONFIG'))['tools']['$tool']
prompt = open('$PROMPT_FILE').read()
args = [a.replace('{prompt}', prompt).replace('{repo}', '$REPO_PATH') for a in cfg['args']]
print(shlex.join([cfg['command']] + args))
")"

  # Execute
  local exit_code
  if [[ "$cwd_mode" == "cd" ]]; then
    (cd "$REPO_PATH" && eval "$cmd" 2>&1) > "$output_file"
  else
    eval "$cmd" 2>&1 > "$output_file"
  fi
  exit_code=$?
  local end_ts
  end_ts=$(date +%s)
  local elapsed=$((end_ts - start_ts))

  # Save timing sidecar
  printf '{"tool":"%s","wall_seconds":%d,"exit_code":%d,"timestamp":"%s"}\n' \
    "$tool" "$elapsed" "$exit_code" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    > "$run_dir/${tool}.timing.json"

  if [[ $exit_code -eq 0 ]]; then
    ok "${tool_label} done in ${BOLD}${elapsed}s${NC} → $output_file"
  else
    warn "${tool_label} exited $exit_code in ${elapsed}s"
  fi
}

# ── Run loop ──
for run_num in $(seq 1 "$NUM_RUNS"); do
  if [[ -n "$LABEL" ]]; then
    RUN_LABEL="${LABEL}"
    [[ "$NUM_RUNS" -gt 1 ]] && RUN_LABEL="${LABEL}-run${run_num}"
  else
    RUN_LABEL="run-$(date +%Y%m%d-%H%M%S)"
  fi

  RUN_DIR="$RESULTS_DIR/$REPO_NAME/$RUN_LABEL"
  mkdir -p "$RUN_DIR"

  # Save run metadata
  python3 << PYMETA
import json, datetime, subprocess, sys
meta = {
    "repo_path": "$REPO_PATH",
    "repo_name": "$REPO_NAME",
    "run_label": "$RUN_LABEL",
    "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "tools": "${ACTIVE_TOOLS[*]}".split(),
    "prompt": open("$PROMPT_FILE").read(),
}
try:
    meta["git_sha"] = subprocess.check_output(
        ["git", "-C", "$REPO_PATH", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL
    ).decode().strip()
    meta["git_branch"] = subprocess.check_output(
        ["git", "-C", "$REPO_PATH", "rev-parse", "--abbrev-ref", "HEAD"], stderr=subprocess.DEVNULL
    ).decode().strip()
except Exception:
    pass
with open("$RUN_DIR/meta.json", "w") as f:
    json.dump(meta, f, indent=2)
PYMETA

  echo ""
  log "${BOLD}Run: $RUN_LABEL${NC} — repo: ${CYAN}$REPO_NAME${NC} — tools: ${ACTIVE_TOOLS[*]}"
  hr

  # Split tools into cloud (can run in parallel) and local (must be sequential)
  CLOUD_TOOLS=()
  LOCAL_TOOLS=()
  for tool in "${ACTIVE_TOOLS[@]}"; do
    if is_local "$tool"; then
      LOCAL_TOOLS+=("$tool")
    else
      CLOUD_TOOLS+=("$tool")
    fi
  done

  # Run cloud tools in parallel
  CLOUD_PIDS=()
  for tool in "${CLOUD_TOOLS[@]}"; do
    run_tool "$tool" "$RUN_DIR" &
    CLOUD_PIDS+=($!)
  done

  # Run local tools sequentially (Ollama can't serve two models at once)
  for tool in "${LOCAL_TOOLS[@]}"; do
    run_tool "$tool" "$RUN_DIR"
  done

  # Wait for cloud tools to finish
  for pid in "${CLOUD_PIDS[@]}"; do
    wait "$pid" 2>/dev/null || true
  done

  hr
  log "Parsing results..."
  python3 "$ROOT_DIR/lib/parse.py" "$RUN_DIR"

  log "Generating report..."
  python3 "$ROOT_DIR/lib/report.py" "$RUN_DIR"

  ok "Results in ${BOLD}$RUN_DIR${NC}"
  echo ""

  # Brief sleep between multi-runs to avoid timestamp collisions
  [[ "$run_num" -lt "$NUM_RUNS" ]] && sleep 2
done

# Auto-compare if multiple runs
if [[ "$NUM_RUNS" -gt 1 ]]; then
  log "Generating cross-run comparison..."
  python3 "$ROOT_DIR/lib/report.py" --compare "$RESULTS_DIR/$REPO_NAME"
  ok "Comparison report in $RESULTS_DIR/$REPO_NAME/"
fi
