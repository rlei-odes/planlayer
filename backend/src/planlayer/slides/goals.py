"""The Goals page as slides (ADR 0042, O-13): a title slide, the initiatives with the goals and
investments behind them, then one slide per entity with its goals, the cost centers' goals beneath
the entity goal they contribute to most; an entity with more goals than fit goes on.

Every initiative and goal is a chevron row as on the page: the tip in its level's colour holds the
code of the initiative, entity or cost center; the band holds title, owner, status, progress and
money. It is the board the user sees, in their number format."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

from planlayer.goals import Board, Goal
from planlayer.goals_export import DASH, GOAL_STATUS, BoardView, number, parent_of, percent, years
from planlayer.number_format import NumberFormat
from planlayer.slides.deck import (
    BODY,
    CONTENT_Y,
    EDGE,
    FOOT_Y,
    MARGIN,
    MUTED,
    NAVY,
    SUB_ON_DARK,
    WHITE,
    Deck,
    style,
)
from planlayer.texts import plural, tr
from planlayer.words import long_date

LEVEL = {"initiative": "6A42B8", "entity": "0B7A83", "goal": "56657D"}
STATUS_COLOR = {
    "on_track": "1D6B3A", "at_risk": "E7B14A", "off_track": "A32121", "achieved": "1D6B3A",
    "missed": "A32121", "dropped": "8691A1", None: "C9CED8",
}  # fmt: skip
ROW, GAP, HEADING = 520_000, 90_000, 330_000
NOTCH = int(0.28 * ROW)
TIP = 1_250_000
INDENT = 520_000
BOTTOM = FOOT_Y - 150_000


@dataclass
class _Row:
    level: str  # initiative / entity / goal
    tip: str
    title: str
    meta: str
    money: str
    status: str | None = None
    progress: Decimal | None = None
    indent: int = 0
    has_status: bool = True


def _fit(text: str, width: int, size: float, bold: bool = False) -> str:
    """The text shortened with an ellipsis to about what fits the width at the size: Plus Jakarta
    Sans averages about 0.55 of its size per character, a little more in bold."""
    per_char = size * 12_700 * (0.6 if bold else 0.55)  # EMU per point: 12,700
    room = max(1, int(width / per_char))
    return text if len(text) <= room else text[: room - 1].rstrip() + "\u2026"


def _row(d: Deck, s: Any, y: int, r: _Row) -> None:
    x = MARGIN + r.indent
    tip = d.chevron(s, x, y, TIP, ROW, LEVEL[r.level])
    frame = tip.text_frame
    frame.margin_left = frame.margin_right = 0
    frame.word_wrap = False
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    run = paragraph.add_run()
    run.text = _fit(r.tip, TIP - 2 * NOTCH, 11, bold=True)
    style(run, 11, WHITE, True)
    bx = x + TIP - NOTCH + 40_000
    bw = d.width - MARGIN - bx
    d.chevron(s, bx, y, bw, ROW, WHITE, EDGE)
    left = bx + NOTCH + 140_000
    right = bx + bw - NOTCH - 120_000
    money_x = right - 1_250_000
    d.text(s, money_x, y + 150_000, 1_250_000, 220_000, r.money, 12, NAVY, bold=True,
           align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)  # fmt: skip
    title_end = money_x - 200_000
    if r.has_status:
        pct_x = money_x - 120_000 - 600_000
        if r.progress is not None:
            d.text(s, pct_x, y + 150_000, 600_000, 220_000, percent(r.progress), 10, BODY,
                   align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)  # fmt: skip
        color, label = STATUS_COLOR[r.status], tr(GOAL_STATUS[r.status])
        dot_x = pct_x - 150_000 - 1_150_000
        d.block(s, MSO_SHAPE.OVAL, dot_x, y + ROW // 2 - 45_000, 90_000, 90_000, color)
        d.text(s, dot_x + 150_000, y + 150_000, 1_000_000, 220_000, label, 10, BODY,
               anchor=MSO_ANCHOR.MIDDLE)  # fmt: skip
        title_end = dot_x - 200_000
    width = title_end - left
    title = _fit(r.title, width, 13, bold=True)
    d.text(s, left, y + 75_000, width, 230_000, title, 13, NAVY, bold=True, wrap=False)
    d.text(s, left, y + 300_000, width, 180_000, _fit(r.meta, width, 9.5), 9.5, MUTED, wrap=False)
    if r.progress is not None:
        start = bx + NOTCH
        filled = max(1, int((right - start) * float(r.progress)))
        d.block(s, MSO_SHAPE.RECTANGLE, start, y + ROW - 45_000, filled, 45_000, LEVEL[r.level])


def _rows(d: Deck, label: str, title: str, rows: list[_Row | str]) -> None:
    """Rows down slides of the label and title, a slide more as they need; a text is a small
    heading between rows."""
    s = d.slide(dark=False, label=label, title=title)
    y = CONTENT_Y
    for idx, r in enumerate(rows):
        height = HEADING if isinstance(r, str) else ROW + GAP
        # Keep a subheading with its first row instead of orphaning it at the bottom of a slide.
        needed = height + (ROW + GAP if isinstance(r, str) and idx + 1 < len(rows) else 0)
        if y + needed > BOTTOM:
            s = d.slide(dark=False, label=label, title=tr("{title} (continued)", title=title))
            y = CONTENT_Y
        if isinstance(r, str):
            d.text(s, MARGIN + INDENT, y + 60_000, 6_000_000, 220_000, r, 11, MUTED, bold=True)
        else:
            _row(d, s, y, r)
        y += height


def _title(d: Deck, board: Board, today: date) -> None:
    year = board.round.fiscal_year
    s = d.slide(
        dark=True,
        label=tr("Goals · {name}", name=board.round.name),
        title=tr("Goals {year}", year=year),
    )
    count = ", ".join(
        (
            plural(len(board.initiatives), "{count} initiative", "{count} initiatives"),
            plural(len(board.goals), "{count} goal", "{count} goals"),
        )
    )
    d.text(s, MARGIN, 2_050_000, 7_000_000, 420_000, count, 20, SUB_ON_DARK)
    d.text(s, MARGIN, 2_550_000, 7_000_000, 300_000, long_date(today), 12, SUB_ON_DARK)
    # The three levels as the page draws them: initiative, entity goal, goal.
    for n, level in enumerate(("initiative", "entity", "goal")):
        d.chevron(s, d.width - 4_300_000 + n * 450_000, 2_300_000 + n * 760_000,
                  3_000_000 - n * 450_000, 620_000, LEVEL[level])  # fmt: skip


def _goal_row(v: BoardView, f: NumberFormat, g: Goal, indent: int) -> _Row:
    ccs = {c.code: c.name for c in v.board.cost_centers}
    meta = [g.owner.name if g.owner else ""]
    if g.level == "cost_center":
        meta.insert(0, ccs.get(g.cost_center_code or "", ""))
    if g.kind == "operative":
        meta.append(tr("Operative"))
    below = v.beneath(g) if g.level == "entity" else []
    amount = g.amount + sum((x.amount for x in below), Decimal(0))
    has_money = bool(g.investments) or any(x.investments for x in below)
    return _Row(
        "entity" if g.level == "entity" else "goal",
        g.entity_code if g.level == "entity" else (g.cost_center_code or ""),
        g.title,
        " · ".join(m for m in meta if m),
        number(amount, f) if has_money else DASH,
        g.status,
        g.progress if g.key_results else None,
        indent,
    )


def slides(board: Board, f: NumberFormat, today: date) -> bytes:
    year = board.round.fiscal_year
    d = Deck(tr("Goals {year}", year=year))
    v = BoardView(board, f)
    _title(d, board, today)
    initiatives: list[_Row | str] = []
    for i in board.initiatives:
        serving = [g for g in board.goals if v.serves(g, i.initiative_id)]
        meta = [
            i.owner.name if i.owner else "",
            years(i),
            plural(len(serving), "{count} goal", "{count} goals"),
        ]
        if i.closed:
            meta.append(tr("Closed"))
        amount = sum((g.amount for g in serving), Decimal(0))
        initiatives.append(
            _Row("initiative", i.code, i.name, " · ".join(m for m in meta if m),
                 number(amount, f) if serving else DASH, has_status=False)
        )  # fmt: skip
    _rows(
        d,
        tr("Goals {year}", year=year),
        tr("Initiatives"),
        initiatives or [tr("No initiatives for {year}.", year=year)],
    )
    known = {e.code for e in board.entities}
    groups: list[tuple[str, str, list[Goal]]] = [
        (e.code, e.name, own)
        for e in board.entities
        if (own := [g for g in board.goals if g.entity_code == e.code])
    ]
    if orphans := [g for g in board.goals if g.entity_code not in known]:
        groups.append(("", tr("Without entity"), orphans))
    label = tr("Goals {year}", year=year)
    for code, name, own in groups:
        tops = [g for g in own if g.level == "entity"]
        top_ids = {g.goal_id for g in tops}
        ccs = sorted(
            (g for g in own if g.level == "cost_center"),
            key=lambda g: (g.cost_center_code or "", g.goal_id),
        )
        rows: list[_Row | str] = []
        for g in tops:
            rows.append(_goal_row(v, f, g, 0))
            rows += [_goal_row(v, f, x, INDENT) for x in ccs if parent_of(x) == g.goal_id]
        loose = [x for x in ccs if parent_of(x) not in top_ids]
        if loose and tops:
            rows.append(tr("Other goals"))
        rows += [_goal_row(v, f, x, INDENT if tops else 0) for x in loose]
        _rows(d, label if not code else f"{label} · {code}", name, rows)
    return d.save()
