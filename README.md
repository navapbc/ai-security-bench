# ai-security-bench

Benchmark AI coding tools on security analysis tasks. Runs the same prompt against multiple tools, parses results into normalized metrics, and generates HTML reports + CSV data.

## Quick Start

```bash
# Run all 4 tools against a repo
./bin/bench.sh ~/dev/some-repo

# Custom label
./bin/bench.sh ~/dev/some-repo --label v1

# Only cloud tools
./bin/bench.sh ~/dev/some-repo --only claude,codex

# Skip a slow tool
./bin/bench.sh ~/dev/some-repo --skip opencode_qwen3

# Run twice for consistency analysis
./bin/bench.sh ~/dev/some-repo --label test --runs 2

# Compare all runs for a repo
./bin/bench.sh --compare some-repo
```

## Tools Supported

| Key | Tool | Model | Location |
|-----|------|-------|----------|
| `claude` | Claude Code CLI | Opus 4.7 | Cloud (Anthropic) |
| `codex` | Codex CLI | GPT-5.5 | Cloud (OpenAI) |
| `opencode_qwen3` | OpenCode | Qwen3-Coder 30B | Local (Ollama) |
| `opencode_gptoss` | OpenCode | GPT-OSS 120B | Local (Ollama) |

## Output Structure

```
results/
  <repo-name>/
    <run-label>/
      meta.json           # run metadata (repo, git sha, timestamp)
      claude.json          # raw tool output
      claude.timing.json   # wall-clock timing
      codex.json
      codex.timing.json
      opencode_qwen3.json
      opencode_gptoss.json
      parsed.json          # normalized metrics for all tools
      report.html          # visual dashboard
      results.csv          # spreadsheet data
    comparison.html        # cross-run comparison (after --compare)
    comparison.csv
```

## Configuration

Edit `config.json` to:
- Change the analysis prompt
- Enable/disable tools
- Add new tools or models
- Modify CLI arguments

## Requirements

- `claude` CLI (Claude Code)
- `codex` CLI (OpenAI Codex)
- `opencode` CLI + Ollama running locally
- Python 3.8+
