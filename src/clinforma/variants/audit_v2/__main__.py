"""Run one adaptive run with auditor v2: ``python -m clinforma.variants.audit_v2 <clinforma.run arguments>``.

The pre-run-0 stand-in for ``python -m clinforma.run --auditor v2``: clinforma.run stays untouched, and only
``--system adaptive`` is accepted.
"""

from __future__ import annotations

import sys


def system_of(argv: list[str]) -> str | None:
    for i, a in enumerate(argv):
        if a == "--system" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--system="):
            return a.split("=", 1)[1]
    return None


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    system = system_of(argv)
    if system != "adaptive":
        print(f"auditor v2 runs only with --system adaptive (got {system!r})", file=sys.stderr)
        return 2
    from clinforma import run
    from clinforma.variants.audit_v2 import enabled

    with enabled():
        return run.main(argv)


if __name__ == "__main__":
    sys.exit(main())
