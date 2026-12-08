"""Merge language CTRF reports into one JSON document and a static HTML report."""

from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
KNOWN_STATUS = {"passed", "failed", "skipped", "pending", "other"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge CTRF JSON reports")
    parser.add_argument("--reports", type=Path, default=ROOT / "reports")
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "ctrf-merged.json")
    parser.add_argument("--html", type=Path, default=ROOT / "reports" / "index.html")
    args = parser.parse_args()

    sources = sorted(
        path
        for path in args.reports.glob("ctrf-*.json")
        if path.name != "ctrf-merged.json"
    )
    if not sources:
        print(f"No CTRF inputs found in {args.reports}")
        return 1

    tests: list[dict[str, Any]] = []
    starts: list[int] = []
    stops: list[int] = []
    tools: list[str] = []
    for source in sources:
        document = json.loads(source.read_text(encoding="utf-8"))
        results = document.get("results") if isinstance(document.get("results"), dict) else document
        tool_name = ((results.get("tool") or {}).get("name")) or source.stem.removeprefix("ctrf-")
        tools.append(str(tool_name))
        summary = results.get("summary") or {}
        if isinstance(summary.get("start"), (int, float)):
            starts.append(int(summary["start"]))
        if isinstance(summary.get("stop"), (int, float)):
            stops.append(int(summary["stop"]))
        for test in results.get("tests") or []:
            if isinstance(test, dict):
                tests.append(decorate(test, str(tool_name)))

    summary = summarize(tests, starts, stops)
    merged = {
        "reportFormat": "CTRF",
        "specVersion": "0.0.0",
        "generatedBy": "polyglot-ctrf-merge",
        "results": {
            "tool": {"name": "polyglot-ctrf-merge", "version": "1.0.0"},
            "summary": summary,
            "environment": target_environment(),
            "tests": tests,
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    args.html.write_text(render_html(merged, tools), encoding="utf-8")
    print(f"Merged {len(sources)} report(s), {summary['tests']} test(s) -> {args.out}")
    print(f"HTML report -> {args.html}")
    return 0


def target_environment() -> dict[str, str]:
    document = json.loads((ROOT / "specs" / "environments.json").read_text(encoding="utf-8"))
    selected = os.environ.get("API_ENV") or str(document.get("activeEnvironment") or "local")
    environment = (document.get("environments") or {}).get(selected) or {}
    base_url = os.environ.get("API_BASE_URL") or str(environment.get("baseUrl") or "")
    return {"testEnvironment": selected, "baseUrl": base_url}


def decorate(test: dict[str, Any], tool_name: str) -> dict[str, Any]:
    copied = dict(test)
    status = str(copied.get("status") or "other").lower()
    copied["status"] = status if status in KNOWN_STATUS else "other"
    name = str(copied.get("name") or "unnamed test")
    prefix = f"[{tool_name}] "
    if not name.startswith(prefix):
        copied["name"] = prefix + name
    tags = list(copied.get("tags") or [])
    if tool_name not in tags:
        tags.append(tool_name)
    copied["tags"] = tags
    return copied


def summarize(tests: list[dict[str, Any]], starts: list[int], stops: list[int]) -> dict[str, int]:
    counts = {status: 0 for status in ("passed", "failed", "skipped", "pending", "other")}
    for test in tests:
        counts[str(test["status"])] += 1
    return {
        "tests": len(tests),
        "passed": counts["passed"],
        "failed": counts["failed"],
        "skipped": counts["skipped"],
        "pending": counts["pending"],
        "other": counts["other"],
        "start": min(starts) if starts else 0,
        "stop": max(stops) if stops else 0,
    }


def render_html(report: dict[str, Any], tools: list[str]) -> str:
    summary = report["results"]["summary"]
    rows = []
    for test in report["results"]["tests"]:
        status = html.escape(str(test["status"]))
        message = html.escape(str(test.get("message") or test.get("trace") or ""))
        duration = int(test.get("duration") or 0)
        rows.append(
            "<tr data-status=\"{status}\">"
            "<td><span class=\"status {status}\">{status}</span></td>"
            "<td>{name}</td>"
            "<td>{duration} ms</td>"
            "<td><pre>{message}</pre></td>"
            "</tr>".format(
                status=status,
                name=html.escape(str(test.get("name") or "")),
                duration=duration,
                message=message,
            )
        )
    tool_list = ", ".join(html.escape(tool) for tool in tools) or "none"
    environment = report["results"].get("environment") or {}
    target_name = html.escape(str(environment.get("testEnvironment") or ""))
    base_url = html.escape(str(environment.get("baseUrl") or ""))
    cards = "".join(
        f"<article><p>{label}</p><strong>{summary[key]}</strong></article>"
        for label, key in (
            ("Tests", "tests"),
            ("Passed", "passed"),
            ("Failed", "failed"),
            ("Skipped", "skipped"),
            ("Other", "other"),
        )
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Polyglot API test report</title>
  <style>
    :root {{
      color-scheme: light;
      --ink: #1c1915;
      --muted: #5e584f;
      --paper: #f6f3ec;
      --card: #fffdf8;
      --line: #ddd6c8;
      --pass: #1f6b3a;
      --fail: #9f2d2d;
      --skip: #8a5a00;
      --other: #3d4c63;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", "Source Sans 3", sans-serif;
      background: var(--paper);
      color: var(--ink);
    }}
    main {{ max-width: 1100px; margin: 0 auto; padding: 32px 20px 64px; }}
    h1 {{ font-size: 32px; margin: 0 0 8px; letter-spacing: -0.03em; }}
    p.lead {{ margin: 0 0 24px; color: var(--muted); }}
    .cards {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; }}
    article {{ background: var(--card); border: 1px solid var(--line); padding: 14px 16px; }}
    article p {{ margin: 0; color: var(--muted); font-size: 13px; text-transform: uppercase; letter-spacing: 0.04em; }}
    article strong {{ display: block; margin-top: 6px; font-size: 28px; }}
    .filters {{ display: flex; gap: 8px; margin: 24px 0 12px; flex-wrap: wrap; }}
    button {{
      border: 1px solid var(--line);
      background: var(--card);
      padding: 8px 12px;
      cursor: pointer;
      font: inherit;
    }}
    button.active {{ border-color: var(--ink); }}
    table {{ width: 100%; border-collapse: collapse; background: var(--card); }}
    th, td {{ border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; padding: 10px 12px; }}
    th {{ font-size: 13px; color: var(--muted); }}
    pre {{ white-space: pre-wrap; margin: 0; font-family: Consolas, "Courier New", monospace; font-size: 12px; }}
    .status {{ font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; }}
    .passed {{ color: var(--pass); }}
    .failed {{ color: var(--fail); }}
    .skipped, .pending {{ color: var(--skip); }}
    .other {{ color: var(--other); }}
    @media (max-width: 800px) {{
      .cards {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      table, thead, tbody, th, td, tr {{ display: block; }}
      th {{ display: none; }}
    }}
  </style>
</head>
<body>
  <main>
    <h1>Polyglot API test report</h1>
    <p class="lead">Merged CTRF results from {tool_list}. Environment {target_name} at {base_url}.</p>
    <section class="cards">{cards}</section>
    <div class="filters">
      <button class="active" type="button" data-filter="all">All</button>
      <button type="button" data-filter="failed">Failed</button>
      <button type="button" data-filter="passed">Passed</button>
      <button type="button" data-filter="skipped">Skipped</button>
    </div>
    <table>
      <thead><tr><th>Status</th><th>Test</th><th>Duration</th><th>Message</th></tr></thead>
      <tbody>
        {''.join(rows)}
      </tbody>
    </table>
  </main>
  <script>
    const buttons = document.querySelectorAll(".filters button");
    buttons.forEach((button) => {{
      button.addEventListener("click", () => {{
        buttons.forEach((item) => item.classList.remove("active"));
        button.classList.add("active");
        const filter = button.dataset.filter;
        document.querySelectorAll("tbody tr").forEach((row) => {{
          row.hidden = filter !== "all" && row.dataset.status !== filter;
        }});
      }});
    }});
  </script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main())
