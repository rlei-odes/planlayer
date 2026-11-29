"""Bulk writes split to fit Postgres's parameter limit per statement."""

from planlayer.store.bulk import MAX_PARAMETERS, chunked


def test_chunks_stay_within_the_parameter_limit() -> None:
    rows = list(range(30_000))
    parts = list(chunked(rows, 8))
    assert [x for part in parts for x in part] == rows
    assert all(len(part) * 8 <= MAX_PARAMETERS for part in parts)
    assert len(parts) == 4
    assert list(chunked([], 3)) == []
    # A row wider than the limit still goes, one per statement.
    assert list(chunked([1, 2], MAX_PARAMETERS + 1)) == [[1], [2]]
