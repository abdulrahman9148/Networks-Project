import argparse
import json
from pathlib import Path
import matplotlib.pyplot as plt

# Hamza Ayman Shehata, 64-16993, T-20

def _load_json(path_str: str | None) -> dict | None:
    if not path_str:
        return None
    p = Path(path_str)
    if not p.exists():
        print(f"Warning: file not found, skipping -> {p}")
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def build_rows(
    part_a: dict | None,
    part_b: dict | None,
    part_c: dict | None,
    load_rep: dict | None,
    latency_rep: dict | None,
    rubric_rep: dict | None,
) -> list[dict]:
    rows: list[dict] = []

    if part_a:
        rows.append(
            {
                "area": "A - QR & IP Discovery",
                "status": "PASS" if part_a.get("url") or part_a.get("ip") else "RECORDED",
                "metric_1": f"URL: {part_a.get('url', 'N/A')}",
                "metric_2": f"IP: {part_a.get('ip', 'N/A')}",
                "errors": 0,
            }
        )

    if part_b:
        reachable = bool(part_b.get("reachable", False))
        rows.append(
            {
                "area": "B - Reachability Check",
                "status": "PASS" if reachable else "FAIL",
                "metric_1": f"Target: {part_b.get('host', '?')}:{part_b.get('port', '?')}",
                "metric_2": f"Timeout: {part_b.get('timeout_sec', 'N/A')}s",
                "errors": 0 if reachable else 1,
            }
        )

    if part_c:
        err_cnt = int(part_c.get("errors", 0))
        rows.append(
            {
                "area": "C - Smoke Bots",
                "status": "PASS" if err_cnt == 0 else "FAIL",
                "metric_1": f"Bots: {part_c.get('bots', 'N/A')}",
                "metric_2": f"Received: {part_c.get('received', 'N/A')}",
                "errors": err_cnt,
            }
        )

    if load_rep:
        res = load_rep.get("results", {})
        err_cnt = int(res.get("error_count", 0))
        rows.append(
            {
                "area": "D - Load Test",
                "status": "PASS" if err_cnt == 0 and res.get("messages_received", 0) > 0 else "WARN/FAIL",
                "metric_1": f"Throughput: {res.get('received_per_sec', 0)} msg/s",
                "metric_2": f"Sent/Recv: {res.get('messages_sent', 0)}/{res.get('messages_received', 0)}",
                "errors": err_cnt,
            }
        )

    if latency_rep:
        lat = latency_rep.get("latency_ms", {})
        err_cnt = int(lat.get("error_count", 0))
        rows.append(
            {
                "area": "D - Latency Test",
                "status": "PASS" if err_cnt == 0 and lat.get("samples_recorded", 0) > 0 else "WARN/FAIL",
                "metric_1": f"p50/p95: {lat.get('p50_ms', 'N/A')}/{lat.get('p95_ms', 'N/A')} ms",
                "metric_2": f"p99/max: {lat.get('p99_ms', 'N/A')}/{lat.get('max_ms', 'N/A')} ms",
                "errors": err_cnt,
            }
        )

    if rubric_rep:
        checks = rubric_rep.get("checks", [])
        failed_checks = [c["name"] for c in checks if not c.get("passed")]
        rows.append(
            {
                "area": "D - Rubric Suite",
                "status": "PASS" if rubric_rep.get("all_passed") else "FAIL",
                "metric_1": f"Checks Passed: {len(checks) - len(failed_checks)}/{len(checks)}",
                "metric_2": f"Failed: {', '.join(failed_checks) if failed_checks else 'None'}",
                "errors": len(failed_checks),
            }
        )

    return rows


def to_markdown_table(rows: list[dict]) -> str:
    header = "| Test Area | Status | Primary Metric | Secondary Metric | Errors |\n| --- | --- | --- | --- | ---: |"
    lines = [header]
    for r in rows:
        lines.append(
            f"| {r['area']} | {r['status']} | {r['metric_1']} | {r['metric_2']} | {r['errors']} |"
        )
    return "\n".join(lines)


def to_csv_text(rows: list[dict]) -> str:
    lines = ["area,status,metric_1,metric_2,errors"]
    for r in rows:
        m1 = str(r["metric_1"]).replace('"', '""')
        m2 = str(r["metric_2"]).replace('"', '""')
        lines.append(f'"{r["area"]}","{r["status"]}","{m1}","{m2}",{r["errors"]}')
    return "\n".join(lines)


def generate_charts(
    out_dir: Path,
    load_rep: dict | None,
    latency_rep: dict | None,
    rubric_rep: dict | None,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    # Chart 1: Latency Percentiles
    if latency_rep and latency_rep.get("latency_ms"):
        lat = latency_rep["latency_ms"]
        labels = ["min", "p50", "avg", "p95", "p99", "max"]
        vals = [
            lat.get("min_ms") or 0.0,
            lat.get("p50_ms") or 0.0,
            lat.get("avg_ms") or 0.0,
            lat.get("p95_ms") or 0.0,
            lat.get("p99_ms") or 0.0,
            lat.get("max_ms") or 0.0,
        ]
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.bar(labels, vals)
        ax.set_title("WebSocket Round-Trip Latency (ms)")
        ax.set_ylabel("Milliseconds (ms)")
        ax.grid(axis="y", linestyle="--", alpha=0.5)
        fig.tight_layout()
        p1 = out_dir / "latency_percentiles.png"
        fig.savefig(p1, dpi=150)
        plt.close(fig)
        saved.append(p1)

    # Chart 2: Load Messages & Rubric Check Pass Status
    if load_rep or rubric_rep:
        fig, axes = plt.subplots(1, 2 if (load_rep and rubric_rep) else 1, figsize=(10, 4))
        ax_list = list(axes) if hasattr(axes, "__iter__") else [axes]
        idx = 0

        if load_rep and load_rep.get("results"):
            res = load_rep["results"]
            ax = ax_list[idx]
            idx += 1
            m_labels = ["Attempted", "Connected", "Sent", "Received", "Errors"]
            m_vals = [
                res.get("attempted_connections", 0),
                res.get("successful_connections", 0),
                res.get("messages_sent", 0),
                res.get("messages_received", 0),
                res.get("error_count", 0),
            ]
            ax.bar(m_labels, m_vals)
            ax.set_title("Load Test Counts")
            ax.tick_params(axis="x", rotation=20)
            ax.grid(axis="y", linestyle="--", alpha=0.5)

        if rubric_rep and rubric_rep.get("checks"):
            checks = rubric_rep["checks"]
            ax = ax_list[idx]
            c_labels = [c["name"].replace("_", "\n") for c in checks]
            c_vals = [1 if c.get("passed") else 0 for c in checks]
            ax.bar(c_labels, c_vals)
            ax.set_ylim(0, 1.2)
            ax.set_yticks([0, 1])
            ax.set_yticklabels(["FAIL (0)", "PASS (1)"])
            ax.set_title("Rubric Verification Results")
            ax.grid(axis="y", linestyle="--", alpha=0.5)

        fig.tight_layout()
        p2 = out_dir / "test_overview.png"
        fig.savefig(p2, dpi=150)
        plt.close(fig)
        saved.append(p2)

    return saved


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Merge A, B, C, and D test outputs into tables and charts")
    parser.add_argument("--part-a", default=None, help="JSON output from Part A (QR/IP)")
    parser.add_argument("--part-b", default=None, help="JSON output from Part B (reachability)")
    parser.add_argument("--part-c", default=None, help="JSON output from Part C (smoke bots)")
    parser.add_argument("--load", default=None, help="JSON output from load_test.py")
    parser.add_argument("--latency", default=None, help="JSON output from latency_test.py")
    parser.add_argument("--rubric", default=None, help="JSON output from rubric_test.py")
    parser.add_argument("--out-dir", default="docs/results", help="Directory for Markdown, CSV, and charts")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = build_rows(
        part_a=_load_json(args.part_a),
        part_b=_load_json(args.part_b),
        part_c=_load_json(args.part_c),
        load_rep=_load_json(args.load),
        latency_rep=_load_json(args.latency),
        rubric_rep=_load_json(args.rubric),
    )

    md_table = to_markdown_table(rows)
    print(md_table)

    (out_dir / "unified_summary.md").write_text(md_table + "\n", encoding="utf-8")
    (out_dir / "unified_summary.csv").write_text(to_csv_text(rows) + "\n", encoding="utf-8")

    charts = generate_charts(
        out_dir=out_dir,
        load_rep=_load_json(args.load),
        latency_rep=_load_json(args.latency),
        rubric_rep=_load_json(args.rubric),
    )
    print(f"\nSaved table & CSV -> {out_dir}")
    for c in charts:
        print(f"Saved chart -> {c}")


if __name__ == "__main__":
    main()