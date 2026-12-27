"""The Goals page as a Markdown document (ADR 0042, O-13): the initiatives running in the round's
fiscal year with what serves them, then each entity's goals with the cost centers' goals beneath
the entity goal they contribute to most, their key results and the investments behind them.

It is the board the user sees: the same goals, and amounts of the investments they read, in their
number format. Text from goals is escaped where Markdown would read it as structure."""

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from planlayer.goals import Board, Goal, Initiative, KeyResult
from planlayer.number_format import NumberFormat
from planlayer.texts import mark, tr
from planlayer.words import long_date, month_year

DASH = "\u2013"  # an en dash: no value, and year ranges
GOAL_STATUS: dict[str | None, str] = {
    "on_track": mark("On track"), "at_risk": mark("At risk"), "off_track": mark("Off track"),
    "achieved": mark("Achieved"), "missed": mark("Missed"), "dropped": mark("Dropped"),
    None: mark("No status"),
}  # fmt: skip
WEIGHT = {1: mark("low"), 2: mark("medium"), 3: mark("high")}
SEPARATORS = {
    "comma_dot": (",", "."), "dot_comma": (".", ","),
    "apostrophe_dot": ("'", "."), "space_comma": (" ", ","),
}  # fmt: skip


def _text(value: str) -> str:
    """Goal text in a line or a table cell: pipes and line breaks don't break the layout."""
    return " ".join(value.replace("|", "\\|").split())


def number(value: Decimal | None, f: NumberFormat, places: int | None = None) -> str:
    if value is None:
        return DASH
    group, point = SEPARATORS[f.separators]
    digits = places if places is not None else (2 if f.decimals else 0)
    rounded = value.quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP)
    sign = "-" if rounded < 0 else ""
    whole, _, frac = f"{abs(rounded):f}".partition(".")
    grouped = f"{int(whole):,}".replace(",", group)
    return f"{sign}{grouped}{point + frac if frac else ''}"


def _value(value: Decimal | None, f: NumberFormat) -> str:
    """A key result's value: its own decimals, trailing zeros dropped."""
    if value is None:
        return DASH
    exponent = value.normalize().as_tuple().exponent
    return number(value, f, max(0, -exponent) if isinstance(exponent, int) else 0)


def percent(share: Decimal | None) -> str:
    return DASH if share is None else f"{(share * 100).quantize(Decimal(1), ROUND_HALF_UP)} %"


def years(i: Initiative) -> str:
    if i.last_year is None:
        return tr("from {year}", year=i.first_year)
    return (
        str(i.first_year) if i.first_year == i.last_year else f"{i.first_year}{DASH}{i.last_year}"
    )


@dataclass
class BoardView:
    board: Board
    f: NumberFormat
    goals: dict[int, Goal] = field(init=False)
    initiatives: dict[int, Initiative] = field(init=False)

    def __post_init__(self) -> None:
        self.goals = {g.goal_id: g for g in self.board.goals}
        self.initiatives = {i.initiative_id: i for i in self.board.initiatives}

    def serves(self, g: Goal, initiative_id: int) -> bool:
        """Directly, or through an entity goal that does."""
        return any(
            c.initiative_id == initiative_id
            or (
                c.parent_goal_id in self.goals
                and any(
                    p.initiative_id == initiative_id
                    for p in self.goals[c.parent_goal_id].contributions
                )
            )
            for c in g.contributions
        )

    def beneath(self, g: Goal) -> list[Goal]:
        return [
            x
            for x in self.board.goals
            if any(c.parent_goal_id == g.goal_id for c in x.contributions)
        ]

    def contributions(self, g: Goal) -> str:
        parts = []
        for c in g.contributions:
            if c.initiative_id in self.initiatives:
                parts.append(
                    f"{_text(self.initiatives[c.initiative_id].code)} ({tr(WEIGHT[c.weight])})"
                )
            elif c.parent_goal_id in self.goals:
                parts.append(
                    f"{_text(self.goals[c.parent_goal_id].title)} ({tr(WEIGHT[c.weight])})"
                )
        return ", ".join(parts)


def parent_of(g: Goal) -> int | None:
    """The entity goal it hangs under: the one it contributes to most."""
    parents = [c for c in g.contributions if c.parent_goal_id is not None]
    return max(parents, key=lambda c: c.weight).parent_goal_id if parents else None


def _head(*titles: str) -> str:
    return f"| {' | '.join(titles)} |"


def _initiatives(d: BoardView, year: int) -> list[str]:
    out = [f"## {tr('Initiatives')}", ""]
    if not d.board.initiatives:
        return [*out, tr("No initiatives for {year}.", year=year), ""]
    out += [
        _head(tr("Initiative"), tr("Owner"), tr("Years"), tr("Goals"), tr("Investments")),
        "|---|---|---|---:|---:|",
    ]
    for i in d.board.initiatives:
        serving = [g for g in d.board.goals if d.serves(g, i.initiative_id)]
        amount = sum((g.amount for g in serving), Decimal(0))
        name = f"**{_text(i.code)}** {_text(i.name)}" + (f" ({tr('closed')})" if i.closed else "")
        owner = _text(i.owner.name) if i.owner else DASH
        money = number(amount, d.f) if serving else DASH
        out.append(f"| {name} | {owner} | {years(i)} | {len(serving)} | {money} |")
    return [*out, ""]


def _key_results(results: list[KeyResult], f: NumberFormat) -> list[str]:
    if not results:
        return []
    out = [
        # Translators, "Now": column: a key result's current value
        _head(tr("Key result"), tr("Start"), tr("Target"), tr("Now"), tr("Due"), tr("Progress")),
        "|---|---:|---:|---:|---|---:|",
    ]
    for k in results:
        unit = f" {_text(k.unit)}" if k.unit else ""
        due = month_year(k.due_month, short=True) if k.due_month else DASH
        if k.kind == "estimated":
            out.append(f"| {_text(k.name)} | | | | {due} | {percent(k.progress)} |")
        else:
            out.append(
                f"| {_text(k.name)} | {_value(k.start, f)}{unit} | {_value(k.target, f)}{unit} "
                f"| {_value(k.current, f)}{unit} | {due} | {percent(k.progress)} |"
            )
    return [*out, ""]


def _goal(d: BoardView, g: Goal, heading: str) -> list[str]:
    ccs = {c.code: c.name for c in d.board.cost_centers}
    facts = [
        tr("Entity goal")
        if g.level == "entity"
        else f"{g.cost_center_code} {_text(ccs.get(g.cost_center_code or '', ''))}".strip()
    ]
    if g.owner:
        facts.append(_text(g.owner.name))
    facts.append(tr(GOAL_STATUS[g.status]))
    if g.key_results:
        facts.append(percent(g.progress))
    below = d.beneath(g) if g.level == "entity" else []
    if g.investments or any(x.investments for x in below):
        total = g.amount + sum((x.amount for x in below), Decimal(0))
        own = (
            # Translators: of the total amount, the goal's own part
            " " + tr("(own {amount})", amount=number(g.amount, d.f))
            if below and total != g.amount
            else ""
        )
        facts.append(number(total, d.f) + own)
    out = [f"{heading} {_text(g.title)}", "", " · ".join(facts), ""]
    if g.kind == "operative":
        out += [tr("Operative."), ""]
    elif g.contributions:
        out += [tr("Contributes to {goals}.", goals=d.contributions(g)), ""]
    else:
        out += [tr("Not aligned yet."), ""]
    if g.description:
        out += [_text(g.description), ""]
    return out + _key_results(g.key_results, d.f)


def _entity(d: BoardView, code: str, name: str, own: list[Goal]) -> list[str]:
    heading = f"## {_text(name)} ({code})" if code else f"## {_text(name)}"
    out = [heading, ""]
    tops = [g for g in own if g.level == "entity"]
    top_ids = {g.goal_id for g in tops}
    cc_goals = sorted(
        (g for g in own if g.level == "cost_center"),
        key=lambda g: (g.cost_center_code or "", g.goal_id),
    )
    for g in tops:
        out += _goal(d, g, "###")
        for child in (x for x in cc_goals if parent_of(x) == g.goal_id):
            out += _goal(d, child, "####")
    loose = [x for x in cc_goals if parent_of(x) not in top_ids]
    if loose and tops:
        out += [f"### {tr('Other goals')}", ""]
    for child in loose:
        out += _goal(d, child, "####")
    return out


def markdown(board: Board, f: NumberFormat, today: date) -> str:
    year = board.round.fiscal_year
    d = BoardView(board, f)
    out = [f"# {tr('Goals {year}', year=year)}", "", f"{board.round.name}, {long_date(today)}.", ""]
    out += _initiatives(d, year)
    known = {e.code for e in board.entities}
    groups: list[tuple[str, str, list[Goal]]] = [
        (e.code, e.name, own)
        for e in board.entities
        if (own := [g for g in board.goals if g.entity_code == e.code])
    ]
    if orphans := [g for g in board.goals if g.entity_code not in known]:
        groups.append(("", tr("Without entity"), orphans))
    if not groups:
        out += [tr("No goals for {year}.", year=year), ""]
    for code, name, own in groups:
        out += _entity(d, code, name, own)
    return "\n".join(out).rstrip() + "\n"
