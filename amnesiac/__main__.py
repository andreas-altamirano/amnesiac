"""Command line.

  python -m amnesiac run --input rows.csv --column description --schema schema.json \\
        --model llama3.2 --out kept.jsonl --receipt receipt.json
  python -m amnesiac leaktest
"""
from __future__ import annotations

import argparse
import csv
import json
import sys

from .backends import OllamaBackend
from .core import process
from .schema import Schema


def cmd_run(a) -> int:
    spec = json.load(open(a.schema, encoding="utf-8"))
    schema = Schema.from_dict(spec["fields"])
    backend = OllamaBackend(a.model, base_url=a.ollama_url, allow_remote=a.allow_remote)
    with open(a.input, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows or a.column not in rows[0]:
        sys.exit(f"column {a.column!r} not found in {a.input}")
    records = [r[a.column] for r in rows]

    run = process(records, spec["instruction"], schema, backend, retries=a.retries)

    with open(a.out, "w", encoding="utf-8") as f:       # kept answers only: NO input text
        for k in run.kept:
            f.write(json.dumps(k) + "\n")
    with open(a.receipt, "w", encoding="utf-8") as f:
        json.dump(run.receipt, f, indent=2)
    # Print counts only. Never print records or model text.
    print(f"{run.receipt['accepted']} accepted, {run.receipt['rejected']} rejected "
          f"of {run.receipt['records_in']} records; model host: {backend.host} "
          f"({'local' if backend.is_local else 'REMOTE'})")
    print(f"answers: {a.out}   receipt: {a.receipt}")
    return 0


def cmd_leaktest(_a) -> int:
    from .leaktest import run_all, format_report
    results = run_all()
    print(format_report(results))
    return 0 if all(r["passed"] for r in results if not r["known_limit"]) else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="amnesiac", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="process a CSV column one record at a time")
    r.add_argument("--input", required=True)
    r.add_argument("--column", required=True, help="CSV column holding the record text")
    r.add_argument("--schema", required=True, help="JSON file: {instruction, fields}")
    r.add_argument("--model", required=True, help="Ollama model name, e.g. llama3.2")
    r.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    r.add_argument("--allow-remote", action="store_true",
                   help="allow a non-local model host (it will see every record)")
    r.add_argument("--retries", type=int, default=1)
    r.add_argument("--out", default="kept.jsonl")
    r.add_argument("--receipt", default="receipt.json")
    r.set_defaults(fn=cmd_run)
    t = sub.add_parser("leaktest", help="run the built-in leak tests against hostile fake models")
    t.set_defaults(fn=cmd_leaktest)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
