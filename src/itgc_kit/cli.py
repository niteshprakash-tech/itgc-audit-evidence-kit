"""Command line: ``itgc-kit generate`` and ``itgc-kit collect``.

    itgc-kit generate sources/                       # synthetic database + host snapshot
    itgc-kit collect --db sources/app.db --host sources/host --out evidence/
    itgc-kit collect --demo --out evidence/          # both steps in one go

``collect`` exits with status 1 when any control has exceptions, so a
scheduler or CI job can tell a clean run from one that needs follow-up.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .catalogue import CatalogueError, load_catalogue
from .synth import generate
from .workbook import XLSX_NAME, write_evidence


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="itgc-kit", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="build the synthetic sources")
    g.add_argument("out_dir", type=Path)
    g.add_argument("--seed", type=int, default=42)

    c = sub.add_parser("collect", help="run every control and write the evidence pack")
    c.add_argument("--db", type=Path, help="application database (SQLite)")
    c.add_argument("--host", type=Path, help="host snapshot root (contains etc/)")
    c.add_argument("--catalogue", type=Path, help="control catalogue YAML (default: packaged)")
    c.add_argument("--out", type=Path, default=Path("evidence"))
    c.add_argument("--demo", action="store_true",
                   help="generate synthetic sources under OUT/sources first")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.cmd == "generate":
        from .synth import SynthConfig
        paths = generate(args.out_dir, SynthConfig(seed=args.seed))
        print(f"database: {paths['database']}\nhost:     {paths['host']}")
        return 0

    if args.demo:
        paths = generate(args.out / "sources")
        db, host_root = paths["database"], paths["host"]
    else:
        if not (args.db and args.host):
            print("itgc-kit collect: give --db and --host, or --demo", file=sys.stderr)
            return 2
        db, host_root = args.db, args.host
    for label, p in (("database", db), ("host snapshot", host_root)):
        if not Path(p).exists():
            print(f"itgc-kit collect: {label} not found: {p}", file=sys.stderr)
            return 2
    try:
        cat = load_catalogue(args.catalogue)
    except CatalogueError as e:
        print(e, file=sys.stderr)
        return 2

    collected = write_evidence(cat, db, host_root, args.out)
    for c in collected:
        print(c.result.summary())
    failed = sum(1 for c in collected if c.result.exceptions)
    print(f"\n{len(collected)} controls, {failed} with exceptions. "
          f"Evidence: {args.out / XLSX_NAME}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
