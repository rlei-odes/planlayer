"""The test company's goals (ADR 0042, O-10): Nordwerk's strategic initiatives, its entities'
goals of the round's fiscal year, and cost centers' goals beneath them, strategic and operative,
with the round's investments that serve them. Written by the controller; goals turned on."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine, select

from planlayer import access, goals
from planlayer.store.schema import app_user

CONTROLLER, CFO = "controller@nordwerk.example", "cfo@nordwerk.example"

# Code, name, description, first and last year (relative to the round's), owner.
INITIATIVES = (
    ("NA", "Grow in North America", "Double the US business through assembly in Texas and "
     "distributors across the US and Canada.", -1, 2, CFO),
    ("SRV", "Service to 30 % of revenue", "Field service, spare parts and digital service grow "
     "faster than new equipment.", -2, 2, CFO),
    ("OPX", "Operational excellence", "Less scrap, shorter lead times, every plant on one way of "
     "working.", -1, None, CONTROLLER),
    ("ESG", "Net zero plants by 2030", "Energy per part down every year; the plants' own "
     "emissions to zero.", -1, 4, CFO),
)  # fmt: skip

# An entity's goals: key, entity, title, contributions (initiative, weight), status.
EntityGoal = tuple[str, str, str, tuple[tuple[str, int], ...], str | None]
ENTITY_GOALS: tuple[EntityGoal, ...] = (
    ("us-shift", "US", "Second assembly shift running by Q3", (("NA", 3), ("OPX", 1)), "on_track"),
    ("de-service", "DE", "Service revenue up 15 %", (("SRV", 3),), "on_track"),
    ("de-scrap", "DE", "Scrap below 2 % in machining and assembly", (("OPX", 3), ("ESG", 1)),
     "at_risk"),
    ("pl-energy", "PL", "Energy per casting down 10 %", (("ESG", 3), ("OPX", 2)), "on_track"),
    ("ch-lead", "CH", "Valve lead time under six weeks", (("OPX", 2),), None),
)  # fmt: skip

# A cost center's goal: cost center, title, kind, contributions (an entity goal's key or an
# initiative, weight), status, and the investments serving it (by name).
CcGoal = tuple[str, str, str, tuple[tuple[str, int], ...], str | None, tuple[str, ...]]
CC_GOALS: tuple[CcGoal, ...] = (
    ("DE1190", "Two new service routes in Bavaria", "strategic",
     (("de-service", 3), ("SRV", 2)), "on_track", ("Service vans (3)",)),
    ("DE1220", "Remote diagnostics on 200 installed pumps", "strategic",
     (("de-service", 2),), "at_risk", ()),
    ("DE1010", "5-axis cell producing by September", "strategic",
     (("de-scrap", 3),), "on_track", ("5-axis machining cell",)),
    ("DE1020", "Inline measurement on line 1", "strategic",
     (("de-scrap", 2),), None, ("Coordinate measuring machine",)),
    ("DE1280", "LED lighting in every hall", "strategic",
     (("ESG", 2),), "on_track", ("LED lighting hall 2",)),
    ("DE1260", "ERP upgrade live by Q4", "operative", (), "on_track", ("ERP upgrade",)),
    ("DE1260", "Replace the firewall cluster", "operative", (), "off_track", ("Firewall cluster",)),
    ("DE1260", "Laptop refresh for the plant offices", "operative", (), "achieved",
     ("Laptop refresh (60)",)),
    ("US1010", "Automated line accepted by quality", "strategic",
     (("us-shift", 3),), "on_track", ("Assembly line automation",)),
    ("US1070", "Ten new distributor accounts", "strategic",
     (("us-shift", 1), ("NA", 3)), None, ()),
    ("PL1010", "New induction furnace commissioned", "strategic",
     (("pl-energy", 3),), "on_track", ("Induction furnace replacement",)),
    ("PL1080", "Welder certification for 40 staff", "operative", (), None,
     ("Welding simulators (4)",)),
    ("CH1020", "CNC lathe in production by May", "strategic",
     (("ch-lead", 3),), "on_track", ("CNC lathe",)),
)  # fmt: skip


# Key results of some goals: name, unit, start, target, due month (of the fiscal year). Without a
# target, an estimated one: its values are its progress in percent.
KEY_RESULTS: dict[str, tuple[tuple[str, str | None, int, int | None, int], ...]] = {
    "Two new service routes in Bavaria": (
        ("Routes running", "routes", 0, 2, 6), ("Service orders a month", "orders", 40, 120, 12)),
    "Remote diagnostics on 200 installed pumps": (
        ("Pumps connected", "pumps", 0, 200, 12),
        ("Service contract offer ready", None, 0, None, 9)),
    "5-axis cell producing by September": (
        ("Cell in production", "%", 0, 100, 9), ("Parts a shift", "parts", 0, 60, 12)),
    "Inline measurement on line 1": (("Scrap rate line 1", "%", 4, 2, 12),),
    "LED lighting in every hall": (("Halls converted", "halls", 1, 4, 11),),
    "ERP upgrade live by Q4": (
        ("Modules migrated", "modules", 0, 9, 10), ("Users trained", "users", 0, 180, 11),
        ("Data cleansed", None, 0, None, 8)),
    "Automated line accepted by quality": (("Acceptance tests passed", "tests", 0, 24, 9),),
    "Ten new distributor accounts": (("Distributors signed", "accounts", 0, 10, 12),),
    "New induction furnace commissioned": (("Energy per casting", "kWh", 610, 550, 12),),
}  # fmt: skip

# Check-ins of those goals, oldest first: days ago, status, the key results' values, comment.
CHECK_INS: dict[str, tuple[tuple[int, str, tuple[int, ...], str], ...]] = {
    "Two new service routes in Bavaria": (
        (60, "at_risk", (0, 44), "Hiring for the second crew is late."),
        (30, "on_track", (1, 61), "First route running since November."),
        (4, "on_track", (1, 78), "Second van delivered; route two starts in January."),
    ),
    "Remote diagnostics on 200 installed pumps": (
        (45, "on_track", (35, 20), "Pilot customers connected."),
        (6, "at_risk", (60, 45), "Gateway firmware delayed by the supplier."),
    ),
    "5-axis cell producing by September": ((20, "on_track", (15, 0), "Foundation poured."),),
    "ERP upgrade live by Q4": (
        (50, "on_track", (2, 0, 30), "Finance and purchasing migrated in the test system."),
        (10, "on_track", (4, 25, 70), "Key users trained."),
    ),
    "Automated line accepted by quality": ((14, "on_track", (6,), "First six tests passed."),),
    "New induction furnace commissioned": ((25, "on_track", (604,), "Old furnace measured."),),
}  # fmt: skip


def _results(title: str, year: int, values: tuple[int, ...] | None) -> list[goals.KeyResultIn]:
    """A goal's key results, measured at the values given, or not yet."""
    out = []
    for n, (name, unit, start, target, month) in enumerate(KEY_RESULTS[title]):
        value = None if values is None else Decimal(values[n])
        due = date(year, month, 1)
        if target is None:
            estimate = None if value is None else value / 100
            out.append(
                goals.KeyResultIn(
                    name, None, Decimal(0), None, None, due, None, "estimated", estimate
                )
            )
        else:
            out.append(goals.KeyResultIn(name, unit, Decimal(start), Decimal(target), value, due))
    return out


def seed_goals(engine: Engine, round_code: str) -> tuple[int, int]:
    """Goals on, the initiatives and the goals of the round's fiscal year. A year with goals is
    left alone. Returns (initiatives, goals)."""
    system = access.system_user(engine)
    goals.switch(engine, replace(system, is_admin=True), True)
    with engine.connect() as conn:
        controller = access.user_by_login(conn, CONTROLLER)
        known = set(conn.execute(select(app_user.c.login)).scalars())
    board = goals.board(engine, controller, round_code)
    if board.goals:
        return 0, 0
    year = board.round.fiscal_year
    initiative_ids = {i.code: i.initiative_id for i in board.initiatives}
    for code, name, text, first, last, owner in INITIATIVES:
        if code in initiative_ids:
            continue
        initiative_ids[code] = goals.save_initiative(
            engine,
            controller,
            None,
            goals.InitiativeIn(
                code, name, text, owner if owner in known else None, year + first,
                None if last is None else year + last, False,
            ),
        )  # fmt: skip
    owners = {c.code: c.owner for c in board.cost_centers}
    entities = {e.code for e in board.entities}
    keys: dict[str, int] = {}
    made = 0

    def contributions(pairs: tuple[tuple[str, int], ...]) -> list[goals.Contribution]:
        return [
            goals.Contribution(w, parent_goal_id=keys[k])
            if k in keys
            else goals.Contribution(w, initiative_id=initiative_ids[k])
            for k, w in pairs
            if k in keys or k in initiative_ids
        ]

    for key, entity, title, pairs, status in ENTITY_GOALS:
        if entity not in entities:
            continue
        keys[key] = goals.save_goal(
            engine, controller, round_code, None,
            goals.GoalIn(title, None, CFO if CFO in known else None, "strategic",
                         status, contributions(pairs), entity=entity),  # type: ignore[arg-type]
        )  # fmt: skip
        made += 1
    items = {(i.cost_center_code, i.name): i.item_id for i in board.investments}
    for cc, title, kind, pairs, status, names in CC_GOALS:
        if cc not in owners:
            continue
        goal_id = goals.save_goal(
            engine, controller, round_code, None,
            goals.GoalIn(title, None, owners[cc], kind, status,  # type: ignore[arg-type]
                         contributions(pairs), cost_center=cc),
        )  # fmt: skip
        made += 1
        history = CHECK_INS.get(title, ())
        steps = history or ((None, status, None, None),)
        # The goal's owner checks in; the controller where it has none.
        checker = controller
        if owners[cc]:
            with engine.connect() as conn:
                checker = access.user_by_login(conn, owners[cc])  # type: ignore[arg-type]
        for days, step_status, values, comment in steps if title in KEY_RESULTS else ():
            at = None if days is None else datetime.now(UTC) - timedelta(days=days)
            goals.save_goal(
                engine,
                checker,
                round_code,
                goal_id,
                goals.GoalIn(
                    title,
                    None,
                    owners[cc],
                    kind,  # type: ignore[arg-type]
                    step_status,  # type: ignore[arg-type]
                    contributions(pairs),
                    key_results=_results(title, year, values),
                    check_in=None if at is None else goals.CheckInIn(comment, at),
                ),
            )
        linked = [items[(cc, n)] for n in names if (cc, n) in items]
        if linked:
            goals.link_investments(engine, controller, round_code, goal_id, linked)
    # Entity goals take investments of their entity's cost centers too.
    us = [items[k] for k in items if k[0] == "US1030"]
    if us and "us-shift" in keys:
        goals.link_investments(engine, controller, round_code, keys["us-shift"], us)
    return len(initiative_ids), made
