"""The Deviations list as an Excel workbook (ADR 0037): the lines as shown, one row each. No
database access here.

Amounts are written as numbers, not formulas; text from master data is always written as text,
so a name starting with ``=`` stays a name."""

import io

import openpyxl
from openpyxl.styles import Font

from planlayer.item_list_files import AMOUNT, MEDIA, _put, _widths
from planlayer.review import Deviations
from planlayer.texts import mark, tr
from planlayer.words import STATUS

__all__ = ["MEDIA", "workbook"]

PERCENT = "0.0"
FLAG = {"new": mark("New"), "dropped": mark("Dropped")}


def workbook(d: Deviations) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = tr("Deviations")
    reference = d.columns[d.reference].label if d.reference is not None else tr("Reference")
    account = d.by == "account"
    header = (
        tr("Cost center"), tr("Cost center name"), tr("Status"),
        tr("Account") if account else tr("Account group"),
        tr("Account name") if account else tr("Account group name"), reference, tr("Plan"),
        tr("Deviation"), tr("Deviation %"), "", tr("Open notes"),
    )  # fmt: skip
    for col, title in enumerate(header, start=1):
        _put(ws, 1, col, title)
        ws.cell(1, col).font = Font(bold=True)
    for row, x in enumerate(d.lines, start=2):
        _put(ws, row, 1, x.cost_center_code)
        _put(ws, row, 2, x.cost_center_name)
        _put(ws, row, 3, tr(STATUS[x.status]))
        _put(ws, row, 4, x.code)
        _put(ws, row, 5, x.name)
        _put(ws, row, 6, x.reference, AMOUNT)
        _put(ws, row, 7, x.plan, AMOUNT)
        _put(ws, row, 8, x.deviation, AMOUNT)
        _put(ws, row, 9, x.percent, PERCENT)
        _put(ws, row, 10, tr(FLAG[x.flag]) if x.flag else None)
        _put(ws, row, 11, x.notes_open or None)
    _widths(ws, (12, 30, 12, 12, 34, 14, 14, 14, 12, 10, 11))
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
