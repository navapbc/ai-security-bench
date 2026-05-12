#!/usr/bin/env python3
"""Generate HTML report and CSV from parsed benchmark results."""
import json, csv, sys, os
from pathlib import Path
from datetime import datetime


TOOL_COLORS = {
    "claude": "#6c8cff",
    "codex": "#c084fc",
    "opencode_qwen3": "#ff944d",
    "opencode_gptoss": "#4ddfb0",
}
TOOL_CSS_CLASS = {
    "claude": "claude",
    "codex": "codex",
    "opencode_qwen3": "qwen",
    "opencode_gptoss": "gptoss",
}


def fmt_duration(seconds):
    if seconds is None or seconds == 0:
        return "—"
    m, s = divmod(int(seconds), 60)
    return f"{m}m{s:02d}s" if m else f"{s}s"


def fmt_cost(cost):
    if cost is None or cost == 0:
        return "$0.00"
    return f"${cost:.2f}"


def fmt_tokens(n):
    if n is None or n == 0:
        return "—"
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.0f}K"
    return str(n)


def generate_single_run_html(run_dir: Path, parsed: dict, meta: dict) -> str:
    """Generate HTML for a single run."""
    repo = meta.get("repo_name", "unknown")
    label = meta.get("run_label", "")
    ts = meta.get("timestamp", "")[:10]
    tools = list(parsed.keys())

    cards_html = ""
    for tk in tools:
        d = parsed[tk]
        f = d.get("findings", {})
        css = TOOL_CSS_CLASS.get(tk, "claude")
        dur = fmt_duration(d.get("wall_seconds", d.get("duration_ms", 0) / 1000))
        cards_html += f"""
    <div class="card {css}">
      <div class="lbl">{d.get('model_note','')}</div>
      <div class="name">{d.get('label','')}</div>
      <div class="sg">
        <div class="s"><span class="sv">{f.get('total',0)}</span><span class="sl">Findings</span></div>
        <div class="s"><span class="sv">{dur}</span><span class="sl">Duration</span></div>
        <div class="s"><span class="sv">{fmt_cost(d.get('cost_usd',0))}</span><span class="sl">Cost</span></div>
        <div class="s"><span class="sv">{f.get('line_refs',0)}</span><span class="sl">Line Refs</span></div>
        <div class="s"><span class="sv">{fmt_tokens(d.get('input_tokens',0))}</span><span class="sl">Input Tok</span></div>
        <div class="s"><span class="sv">{d.get('output_chars',0):,}</span><span class="sl">Out Chars</span></div>
      </div>
      <div class="sr">
        <span class="p cr">{f.get('critical',0)}C</span>
        <span class="p hi">{f.get('high',0)}H</span>
        <span class="p me">{f.get('medium',0)}M</span>
        <span class="p lo">{f.get('low',0)}L</span>
      </div>
    </div>"""

    # Table rows
    metrics = [
        ("Total Findings", lambda d: d["findings"]["total"]),
        ("Critical", lambda d: d["findings"]["critical"]),
        ("High", lambda d: d["findings"]["high"]),
        ("Medium", lambda d: d["findings"]["medium"]),
        ("Low", lambda d: d["findings"]["low"]),
        ("Duration", lambda d: fmt_duration(d.get("wall_seconds", d["duration_ms"]/1000))),
        ("Cost (USD)", lambda d: fmt_cost(d.get("cost_usd", 0))),
        ("Output (chars)", lambda d: f'{d.get("output_chars",0):,}'),
        ("Line References", lambda d: d["findings"]["line_refs"]),
        ("Unique Files", lambda d: d["findings"]["unique_files"]),
        ("Input Tokens", lambda d: fmt_tokens(d.get("input_tokens", 0))),
        ("Output Tokens", lambda d: fmt_tokens(d.get("output_tokens", 0))),
        ("Findings/Min", lambda d: d.get("findings_per_minute", 0)),
        ("Steps/Commands", lambda d: d.get("turns", 0)),
    ]

    table_head = "<th>Metric</th>" + "".join(f"<th>{parsed[t]['label']}</th>" for t in tools)
    table_rows = ""
    for name, fn in metrics:
        vals = []
        for t in tools:
            try:
                vals.append(fn(parsed[t]))
            except Exception:
                vals.append("—")
        table_rows += f'<tr><td class="m">{name}</td>' + "".join(f"<td>{v}</td>" for v in vals) + "</tr>\n"

    n_tools = len(tools)

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Security Bench — {repo} — {label}</title>
<style>
:root{{--bg:#0f1117;--sf:#161922;--sf2:#1c1f2b;--bd:#2a2d3a;--tx:#e2e4e9;--tm:#8b8fa3;--ac:#6c8cff;--cr:#ff4d6a;--hi:#ff944d;--me:#ffd24d;--lo:#4ddfb0;--cx:#c084fc}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Inter',-apple-system,sans-serif;background:var(--bg);color:var(--tx);line-height:1.6;padding:2rem;max-width:1440px;margin:0 auto}}
header{{margin-bottom:2rem}} header h1{{font-size:1.6rem;font-weight:700}} header .sub{{color:var(--tm);font-size:.8rem}}
.cards{{display:grid;grid-template-columns:repeat({n_tools},1fr);gap:.8rem;margin-bottom:2rem}}
.card{{background:var(--sf);border:1px solid var(--bd);border-radius:10px;padding:1rem;position:relative;overflow:hidden}}
.card::before{{content:'';position:absolute;top:0;left:0;right:0;height:3px}}
.card.claude::before{{background:var(--ac)}} .card.codex::before{{background:var(--cx)}} .card.qwen::before{{background:var(--hi)}} .card.gptoss::before{{background:var(--lo)}}
.card .lbl{{font-size:.58rem;text-transform:uppercase;letter-spacing:.07em;color:var(--tm)}}
.card .name{{font-size:.88rem;font-weight:600;margin-bottom:.5rem}}
.card.claude .name{{color:var(--ac)}} .card.codex .name{{color:var(--cx)}} .card.qwen .name{{color:var(--hi)}} .card.gptoss .name{{color:var(--lo)}}
.sg{{display:grid;grid-template-columns:1fr 1fr;gap:.35rem .5rem}}
.s{{display:flex;flex-direction:column}} .sv{{font-size:1.1rem;font-weight:700;line-height:1.2}} .sl{{font-size:.58rem;color:var(--tm);text-transform:uppercase;letter-spacing:.03em}}
.sr{{display:flex;gap:.3rem;margin-top:.5rem;flex-wrap:wrap}}
.p{{font-size:.58rem;font-weight:600;padding:.1rem .35rem;border-radius:4px}}
.cr{{background:rgba(255,77,106,.1);color:var(--cr)}} .hi{{background:rgba(255,148,77,.1);color:var(--hi)}} .me{{background:rgba(255,210,77,.1);color:var(--me)}} .lo{{background:rgba(77,223,176,.1);color:var(--lo)}}
.tw{{background:var(--sf);border:1px solid var(--bd);border-radius:10px;overflow-x:auto;margin-bottom:2rem}}
.tw h2{{padding:.8rem 1.2rem .4rem;font-size:.95rem;font-weight:600}}
table{{width:100%;border-collapse:collapse;font-size:.75rem}}
thead th{{text-align:left;padding:.4rem .6rem;font-weight:600;font-size:.6rem;text-transform:uppercase;letter-spacing:.04em;color:var(--tm);border-bottom:1px solid var(--bd);background:var(--sf2)}}
tbody td{{padding:.4rem .6rem;border-bottom:1px solid var(--bd)}} tbody tr:last-child td{{border-bottom:none}} tbody tr:hover{{background:var(--sf2)}}
td.m{{font-weight:500;white-space:nowrap}}
footer{{text-align:center;color:var(--tm);font-size:.65rem;margin-top:1.5rem;padding-top:.8rem;border-top:1px solid var(--bd)}}
</style></head><body>
<header>
  <h1>Security Analysis Benchmark — {repo}</h1>
  <p class="sub">Run: {label} · {ts} · {n_tools} tools</p>
</header>
<div class="cards">{cards_html}
</div>
<div class="tw">
  <h2>Metrics Comparison</h2>
  <table><thead><tr>{table_head}</tr></thead><tbody>{table_rows}</tbody></table>
</div>
<footer>Generated by ai-security-bench · {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}</footer>
</body></html>"""


def generate_csv(run_dir: Path, parsed: dict, meta: dict):
    """Write metrics CSV."""
    tools = list(parsed.keys())
    out = run_dir / "results.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Metric"] + [parsed[t]["label"] for t in tools])
        w.writerow(["Date"] + [meta.get("timestamp", "")[:10]] * len(tools))
        w.writerow(["Repo"] + [meta.get("repo_name", "")] * len(tools))
        w.writerow(["Run"] + [meta.get("run_label", "")] * len(tools))
        w.writerow([])
        rows = [
            ("Total Findings", lambda d: d["findings"]["total"]),
            ("Critical", lambda d: d["findings"]["critical"]),
            ("High", lambda d: d["findings"]["high"]),
            ("Medium", lambda d: d["findings"]["medium"]),
            ("Low", lambda d: d["findings"]["low"]),
            ("Duration (s)", lambda d: d.get("wall_seconds", d["duration_ms"]/1000)),
            ("Cost (USD)", lambda d: d.get("cost_usd", 0)),
            ("Output Chars", lambda d: d.get("output_chars", 0)),
            ("Line Refs", lambda d: d["findings"]["line_refs"]),
            ("Unique Files", lambda d: d["findings"]["unique_files"]),
            ("Input Tokens", lambda d: d.get("input_tokens", 0)),
            ("Output Tokens", lambda d: d.get("output_tokens", 0)),
            ("Findings/Min", lambda d: d.get("findings_per_minute", 0)),
            ("Steps", lambda d: d.get("turns", 0)),
        ]
        for name, fn in rows:
            vals = []
            for t in tools:
                try:
                    vals.append(fn(parsed[t]))
                except Exception:
                    vals.append("")
            w.writerow([name] + vals)
    return out


def generate_comparison_html(repo_dir: Path) -> str:
    """Compare all runs for a repo."""
    runs = sorted([d for d in repo_dir.iterdir() if d.is_dir() and (d / "parsed.json").exists()])
    if not runs:
        print("No parsed runs found.")
        return ""

    all_data = {}
    for run in runs:
        label = run.name
        parsed = json.loads((run / "parsed.json").read_text())
        meta = json.loads((run / "meta.json").read_text()) if (run / "meta.json").exists() else {}
        all_data[label] = {"parsed": parsed, "meta": meta}

    repo_name = list(all_data.values())[0]["meta"].get("repo_name", repo_dir.name)

    # Build comparison CSV
    csv_path = repo_dir / "comparison.csv"
    run_labels = list(all_data.keys())
    all_tools = set()
    for rd in all_data.values():
        all_tools.update(rd["parsed"].keys())
    all_tools = sorted(all_tools)

    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        # Header: Metric, then for each run × tool
        header = ["Metric"]
        for rl in run_labels:
            for tk in all_tools:
                label = all_data[rl]["parsed"].get(tk, {}).get("label", tk)
                header.append(f"{rl} / {label}")
        w.writerow(header)

        for metric_name, fn in [
            ("Total Findings", lambda d: d.get("findings", {}).get("total", "")),
            ("Critical", lambda d: d.get("findings", {}).get("critical", "")),
            ("High", lambda d: d.get("findings", {}).get("high", "")),
            ("Medium", lambda d: d.get("findings", {}).get("medium", "")),
            ("Low", lambda d: d.get("findings", {}).get("low", "")),
            ("Duration (s)", lambda d: d.get("wall_seconds", "")),
            ("Cost (USD)", lambda d: d.get("cost_usd", "")),
            ("Line Refs", lambda d: d.get("findings", {}).get("line_refs", "")),
            ("Output Chars", lambda d: d.get("output_chars", "")),
            ("Findings/Min", lambda d: d.get("findings_per_minute", "")),
        ]:
            row = [metric_name]
            for rl in run_labels:
                for tk in all_tools:
                    d = all_data[rl]["parsed"].get(tk, {})
                    try:
                        row.append(fn(d))
                    except Exception:
                        row.append("")
            w.writerow(row)

    print(f"  → {csv_path}")

    # Build a simple comparison HTML
    html_path = repo_dir / "comparison.html"

    # Build table
    thead = "<th>Tool</th>"
    for rl in run_labels:
        thead += f"<th>{rl}</th>"

    tbody = ""
    for tk in all_tools:
        label = ""
        for rl in run_labels:
            if tk in all_data[rl]["parsed"]:
                label = all_data[rl]["parsed"][tk].get("label", tk)
                break
        tbody += f'<tr><td class="m">{label}</td>'
        for rl in run_labels:
            d = all_data[rl]["parsed"].get(tk, {})
            f = d.get("findings", {})
            total = f.get("total", "—")
            sev = f"{f.get('critical',0)}C/{f.get('high',0)}H/{f.get('medium',0)}M/{f.get('low',0)}L"
            dur = fmt_duration(d.get("wall_seconds", 0))
            cost = fmt_cost(d.get("cost_usd", 0))
            refs = f.get("line_refs", 0)
            tbody += f"<td><strong>{total}</strong> ({sev})<br>{dur} · {cost} · {refs} refs</td>"
        tbody += "</tr>"

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bench Comparison — {repo_name}</title>
<style>
:root{{--bg:#0f1117;--sf:#161922;--sf2:#1c1f2b;--bd:#2a2d3a;--tx:#e2e4e9;--tm:#8b8fa3}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Inter',-apple-system,sans-serif;background:var(--bg);color:var(--tx);line-height:1.6;padding:2rem;max-width:1440px;margin:0 auto}}
h1{{font-size:1.5rem;margin-bottom:.5rem}} .sub{{color:var(--tm);font-size:.8rem;margin-bottom:2rem}}
.tw{{background:var(--sf);border:1px solid var(--bd);border-radius:10px;overflow-x:auto;margin-bottom:2rem}}
.tw h2{{padding:.8rem 1.2rem .4rem;font-size:.95rem;font-weight:600}}
table{{width:100%;border-collapse:collapse;font-size:.78rem}}
thead th{{text-align:left;padding:.5rem .7rem;font-weight:600;font-size:.62rem;text-transform:uppercase;letter-spacing:.04em;color:var(--tm);border-bottom:1px solid var(--bd);background:var(--sf2)}}
tbody td{{padding:.5rem .7rem;border-bottom:1px solid var(--bd);vertical-align:top}} tbody tr:hover{{background:var(--sf2)}}
td.m{{font-weight:600;white-space:nowrap}} strong{{color:#4ddfb0}}
footer{{text-align:center;color:var(--tm);font-size:.65rem;margin-top:1.5rem;padding-top:.8rem;border-top:1px solid var(--bd)}}
</style></head><body>
<h1>Cross-Run Comparison — {repo_name}</h1>
<p class="sub">{len(run_labels)} runs · {len(all_tools)} tools</p>
<div class="tw">
  <h2>All Runs</h2>
  <table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table>
</div>
<footer>Generated by ai-security-bench · {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}</footer>
</body></html>"""

    html_path.write_text(html)
    print(f"  → {html_path}")
    return str(html_path)


def main():
    args = sys.argv[1:]
    compare_mode = "--compare" in args

    if compare_mode:
        idx = args.index("--compare")
        repo_dir = Path(args[idx + 1])
        generate_comparison_html(repo_dir)
        return

    if not args:
        print("Usage: report.py <run-dir>")
        print("       report.py --compare <repo-dir>")
        sys.exit(1)

    run_dir = Path(args[0])
    parsed_file = run_dir / "parsed.json"
    meta_file = run_dir / "meta.json"

    if not parsed_file.exists():
        print(f"No parsed.json in {run_dir}")
        sys.exit(1)

    parsed = json.loads(parsed_file.read_text())
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}

    # Generate HTML
    html = generate_single_run_html(run_dir, parsed, meta)
    html_path = run_dir / "report.html"
    html_path.write_text(html)
    print(f"  → {html_path}")

    # Generate CSV
    csv_path = generate_csv(run_dir, parsed, meta)
    print(f"  → {csv_path}")


if __name__ == "__main__":
    main()
