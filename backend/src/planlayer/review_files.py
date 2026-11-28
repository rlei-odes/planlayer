"""The Deviations list as an Excel workbook (ADR 0037): the lines as shown, one row each. No
database access here.

Amounts are written as numbers, not formulas; text from master data is always written as text,
so a name starting with ``=`` stays a name."""

import io

import openpyxl
from openpyxl.styles import Font

from planlayer.item_list_files import AMOUNT, MEDIA, _put, _widths
from planlayer.review import Deviations

__all__ = ["MEDIA", "workbook"]

PERCENT = "0.0"
FLAG = {"new": "New", "dropped": "Dropped"}


def workbook(d: Deviations) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Deviations"
    reference = d.columns[d.reference].label if d.reference is not None else "Reference"
    what = "Account" if d.by == "account" else "Account group"
    header = (
        "Cost center", "Cost center name", "Status", what, f"{what} name", reference, "Plan",
        "Deviation", "Deviation %", "", "Open notes",
    )  # fmt: skip
    for col, title in enumerate(header, start=1):
        _put(ws, 1, col, title)
        ws.cell(1, col).font = Font(bold=True)
    for row, x in enumerate(d.lines, start=2):
        _put(ws, row, 1, x.cost_center_code)
        _put(ws, row, 2, x.cost_center_name)
        _put(ws, row, 3, x.status.replace("_", " "))
        _put(ws, row, 4, x.code)
        _put(ws, row, 5, x.name)
        _put(ws, row, 6, x.reference, AMOUNT)
        _put(ws, row, 7, x.plan, AMOUNT)
        _put(ws, row, 8, x.deviation, AMOUNT)
        _put(ws, row, 9, x.percent, PERCENT)
        _put(ws, row, 10, FLAG[x.flag] if x.flag else None)
        _put(ws, row, 11, x.notes_open or None)
    _widths(ws, (12, 30, 12, 12, 34, 14, 14, 14, 12, 10, 11))
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
