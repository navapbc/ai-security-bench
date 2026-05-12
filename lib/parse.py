#!/usr/bin/env python3
"""Parse raw tool output into normalized metrics JSON."""
import json, re, sys, os
from pathlib import Path


def parse_claude_json(path: Path) -> dict:
    """Parse Claude Code --output-format json."""
    data = json.loads(path.read_text())
    result = data.get("result", "")
    usage = data.get("usage", {})
    model_usage = data.get("modelUsage", {})

    models = []
    total_cost = data.get("total_cost_usd", 0)
    for model, info in model_usage.items():
        models.append({"model": model, "cost": info.get("costUSD", 0)})

    return {
        "text": result,
        "duration_ms": data.get("duration_ms", 0),
        "turns": data.get("num_turns", 0),
        "cost_usd": total_cost,
        "input_tokens": (
            usage.get("input_tokens", 0)
            + usage.get("cache_read_input_tokens", 0)
            + usage.get("cache_creation_input_tokens", 0)
        ),
        "output_tokens": usage.get("output_tokens", 0),
        "cache_read_tokens": usage.get("cache_read_input_tokens", 0),
        "cache_creation_tokens": usage.get("cache_creation_input_tokens", 0),
        "models": models,
        "stop_reason": data.get("stop_reason", ""),
    }


def parse_opencode_jsonl(path: Path) -> dict:
    """Parse OpenCode --format json (newline-delimited events)."""
    events = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass

    if not events:
        return {"text": "", "duration_ms": 0, "turns": 0, "cost_usd": 0,
                "input_tokens": 0, "output_tokens": 0}

    first_ts = events[0].get("timestamp", 0)
    last_ts = events[-1].get("timestamp", 0)

    total_in = total_out = steps = 0
    for e in events:
        if e.get("type") == "step_finish":
            steps += 1
            t = e["part"].get("tokens", {})
            total_in += t.get("input", 0)
            total_out += t.get("output", 0)

    text_parts = []
    for e in events:
        if e.get("type") == "text":
            text_parts.append(e["part"].get("text", ""))

    tools = []
    for e in events:
        if e.get("type") == "tool_use":
            tools.append(e["part"].get("tool", "unknown"))

    return {
        "text": "\n".join(text_parts),
        "duration_ms": last_ts - first_ts,
        "turns": steps,
        "cost_usd": 0.0,
        "input_tokens": total_in,
        "output_tokens": total_out,
        "tool_calls": len(tools),
        "tool_breakdown": {t: tools.count(t) for t in set(tools)},
    }


def parse_codex_jsonl(path: Path) -> dict:
    """Parse Codex CLI --json (newline-delimited events)."""
    events = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass

    text_parts = []
    cmds = 0
    for e in events:
        if e.get("type") == "item.completed":
            item = e.get("item", {})
            if item.get("type") == "agent_message":
                t = item.get("text", "")
                if t:
                    text_parts.append(t)
            elif item.get("type") == "command_execution":
                cmds += 1

    usage = {}
    for e in events:
        if e.get("type") == "turn.completed":
            usage = e.get("usage", {})

    # Duration from file timestamps (no event-level timestamps in codex)
    stat = path.stat()
    duration_ms = 0  # filled from .timing.json sidecar

    return {
        "text": "\n".join(text_parts),
        "duration_ms": duration_ms,
        "turns": cmds,
        "cost_usd": 0.0,  # estimated externally
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "cached_input_tokens": usage.get("cached_input_tokens", 0),
        "reasoning_tokens": usage.get("reasoning_output_tokens", 0),
        "commands": cmds,
    }


def extract_findings(text: str) -> dict:
    """Extract severity counts and line references from analysis text."""
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}

    # Try multiple patterns for severity counts
    patterns = [
        # "Critical: 8" or "Critical | 8"
        r'(?:total\s+)?{sev}[\s:|\-]+(\d+)',
        # "| Critical | 8 |" or "| **Critical** | 8 |"
        r'\|\s*\*?\*?{sev}\*?\*?\s*\|\s*(\d+)',
        # "- **Critical**: 8"
        r'[-*]\s*\*?\*?{sev}\*?\*?\s*[:|-]\s*\*?\*?(\d+)',
        # "Critical: 8 | High: ..."  (inline)
        r'{sev}:\s*(\d+)',
    ]

    for sev in counts:
        for pat_tmpl in patterns:
            pat = pat_tmpl.format(sev=sev)
            m = re.search(pat, text, re.I | re.M)
            if m:
                counts[sev] = int(m.group(1))
                break

    # Count file:line references
    line_refs = re.findall(r'[a-zA-Z_/.\-]+\.[a-zA-Z]+[:\s]+\d+', text)
    unique_files = set()
    for ref in line_refs:
        fname = re.split(r'[:\s]+', ref)[0]
        unique_files.add(fname)

    return {
        "critical": counts["critical"],
        "high": counts["high"],
        "medium": counts["medium"],
        "low": counts["low"],
        "total": sum(counts.values()),
        "line_refs": len(line_refs),
        "unique_files": len(unique_files),
    }


PARSERS = {
    "claude_json": parse_claude_json,
    "codex_jsonl": parse_codex_jsonl,
    "opencode_jsonl": parse_opencode_jsonl,
}


def parse_run(run_dir: str):
    """Parse all tool outputs in a run directory, write parsed.json."""
    run_path = Path(run_dir)
    config_path = run_path.parent.parent.parent / "config.json"
    if not config_path.exists():
        # Try relative to script
        config_path = Path(__file__).parent.parent / "config.json"

    config = json.loads(config_path.read_text())
    results = {}

    for tool_key, tool_cfg in config["tools"].items():
        raw_file = run_path / f"{tool_key}.json"
        timing_file = run_path / f"{tool_key}.timing.json"

        if not raw_file.exists():
            continue

        fmt = tool_cfg["output_format"]
        parser = PARSERS.get(fmt)
        if not parser:
            print(f"  ⚠ Unknown format: {fmt} for {tool_key}")
            continue

        try:
            parsed = parser(raw_file)
        except Exception as e:
            print(f"  ⚠ Parse error for {tool_key}: {e}")
            continue

        # Overlay wall-clock timing from sidecar
        if timing_file.exists():
            timing = json.loads(timing_file.read_text())
            if parsed["duration_ms"] == 0:
                parsed["duration_ms"] = timing["wall_seconds"] * 1000
            parsed["wall_seconds"] = timing["wall_seconds"]
            parsed["exit_code"] = timing.get("exit_code", -1)

        # Extract findings from text
        findings = extract_findings(parsed.get("text", ""))
        parsed["findings"] = findings

        # Derived metrics
        dur_min = max(parsed.get("wall_seconds", parsed["duration_ms"] / 1000), 1) / 60
        parsed["findings_per_minute"] = round(findings["total"] / dur_min, 1) if dur_min > 0 else 0
        parsed["output_chars"] = len(parsed.get("text", ""))

        # Don't persist the full text in parsed.json (it's in the raw file)
        parsed.pop("text", None)

        parsed["tool_key"] = tool_key
        parsed["label"] = tool_cfg["label"]
        parsed["model_note"] = tool_cfg.get("model_note", "")
        results[tool_key] = parsed

        total = findings["total"]
        sev = f"{findings['critical']}C/{findings['high']}H/{findings['medium']}M/{findings['low']}L"
        print(f"  ✓ {tool_cfg['label']}: {total} findings ({sev}), {parsed.get('wall_seconds', '?')}s")

    out_file = run_path / "parsed.json"
    json.dump(results, open(out_file, "w"), indent=2)
    print(f"  → {out_file}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: parse.py <run-dir>")
        sys.exit(1)
    parse_run(sys.argv[1])
