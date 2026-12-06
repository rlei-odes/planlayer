"""Source files stay a size one can read: a module past the warning size is due to become a
package of layered modules, as workforce/ did; past the limit the suite fails. The frontend has
the same check in its lint (frontend/scripts/check-size.mjs)."""

import warnings
from pathlib import Path

WARN_LINES = 1400
MAX_LINES = 1800

SOURCE = Path(__file__).resolve().parents[1] / "src" / "planlayer"


def _sizes() -> dict[str, int]:
    return {
        str(path.relative_to(SOURCE)): len(path.read_text(encoding="utf-8").splitlines())
        for path in sorted(SOURCE.rglob("*.py"))
    }


def test_no_source_file_is_past_the_limit() -> None:
    sizes = _sizes()
    assert sizes, f"no Python files found under {SOURCE}"
    for name, lines in sizes.items():
        if WARN_LINES < lines <= MAX_LINES:
            warnings.warn(
                f"{name} has {lines} lines (warning at {WARN_LINES}, limit {MAX_LINES}): "
                "split it into a package of layered modules",
                stacklevel=1,
            )
    assert {n: s for n, s in sizes.items() if s > MAX_LINES} == {}
