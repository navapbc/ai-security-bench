# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A bash + Python harness that runs the same security-analysis prompt against multiple AI coding CLIs (Claude Code, Codex, OpenCode w/ local Ollama models) and produces a normalized HTML/CSV report comparing their outputs. No test suite, no build step — it's a wrapper around external CLIs.

## Common commands

```bash
./bin/bench.sh <repo-path>                      # run all enabled tools, auto-labeled run
./bin/bench.sh <repo-path> --label v3           # named run dir
./bin/bench.sh <repo-path> --only claude,codex  # subset; aliases: --only cloud | --only local
./bin/bench.sh <repo-path> --skip opencode_qwen3
./bin/bench.sh <repo-path> --runs 2             # repeat (auto-generates comparison.html at end)
./bin/bench.sh <repo-path> --prompt "..."       # override the config.json prompt
./bin/bench.sh --compare <repo-name>            # rebuild cross-run comparison from existing results

# Re-parse / re-report a single existing run without re-running the tools:
python3 lib/parse.py  results/<repo>/<run>/
python3 lib/report.py results/<repo>/<run>/
python3 lib/report.py --compare results/<repo>/
```

External dependencies are the CLIs themselves: `claude`, `codex`, `opencode` (+ a running Ollama with the models in `config.json` pulled). Python 3.8+, stdlib only.

## Architecture

Three pieces, in order:

1. **`bin/bench.sh`** — orchestrator. Reads `config.json`, filters tools by `--only`/`--skip`/`enabled`, splits them into **cloud** (parallel) and **local** (sequential, because Ollama can't serve two models at once — see `local_tool_prefixes` in config and `is_local()` in bench.sh). Each tool's stdout goes to `<tool>.json`; a sidecar `<tool>.timing.json` captures wall-clock + exit code. Run metadata (repo path, git sha, prompt, tool list) lands in `meta.json`. The prompt is written to a tempfile and read by Python to avoid shell-quoting hazards — keep it that way if you touch the dispatch code.

2. **`lib/parse.py`** — three format-specific parsers (`parse_claude_json`, `parse_codex_jsonl`, `parse_opencode_jsonl`) selected by each tool's `output_format` field. They each emit a uniform dict (text, duration_ms, turns, cost_usd, input/output_tokens, …). Then `extract_findings()` runs **regex heuristics over the agent's freeform text** to count Critical/High/Medium/Low and `file.ext:line` references — it is the weak link in the pipeline; if a tool's output style changes, severity counts go to zero silently. The raw `text` is stripped from `parsed.json` before write (it's still on disk in `<tool>.json`).

3. **`lib/report.py`** — pure templating. Renders one HTML/CSV per run from `parsed.json` + `meta.json`, and a cross-run `comparison.html`/`comparison.csv` per repo when called with `--compare`. Self-contained CSS in a single f-string; no JS, no external assets.

Data flow: `config.json` + repo → bench.sh dispatches CLIs → raw `<tool>.json` per tool → parse.py normalizes → `parsed.json` → report.py renders.

Output layout (per `README.md`):
```
results/<repo>/<run-label>/{meta,<tool>,<tool>.timing,parsed}.json + report.html + results.csv
results/<repo>/comparison.{html,csv}   # after --compare or --runs >1
```

## Adding a new tool

1. Add an entry to `config.json` under `tools`: set `command`, `args` (use `{prompt}` and `{repo}` placeholders — substitution happens in bench.sh's Python heredoc), `cwd_mode` (`"cd"` to chdir to the repo, `"flag"` if the CLI takes the repo as an argument), `output_format`, `label`, `model_note`.
2. If the tool's output is a format the existing three parsers don't handle, add a parser to `lib/parse.py` and register it in the `PARSERS` dict. It must return at minimum: `text`, `duration_ms`, `turns`, `cost_usd`, `input_tokens`, `output_tokens`.
3. If the tool runs locally and shares GPU resources with the other local tools, prefix its key with something in `local_tool_prefixes` (currently `["opencode_"]`) so bench.sh serializes it.
4. To surface it with its own color in the report, add entries to `TOOL_COLORS` and `TOOL_CSS_CLASS` in `lib/report.py` and a matching `.card.<class>::before` rule in the inline CSS — otherwise it falls back to the `claude` styling.

## Things that will bite you

- **Findings extraction is regex over prose.** A tool that emits findings only in JSON, or that uses a non-standard severity label, will register zero findings while looking like it completed fine. When a new tool's counts look wrong, check `extract_findings()` against the actual `<tool>.json` text before assuming the tool underperformed.
- **`codex` has no per-event timestamps**, so its `duration_ms` is filled from the `.timing.json` sidecar (wall-clock). OpenCode and Claude report their own durations.
- **Cost is only populated for Claude** (`total_cost_usd` from its JSON). Codex and OpenCode show `$0.00` — that's expected, not a bug.
- **`set -uo pipefail` without `-e`** in bench.sh is intentional: one failing tool shouldn't abort the run. Don't add `-e`.
- Run labels default to `run-YYYYMMDD-HHMMSS`; `--runs N` with a `--label` suffixes `-runN`. There's a `sleep 2` between repeated runs to avoid timestamp collisions in the auto-labeled case.
