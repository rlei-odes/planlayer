"""The test company's goals (ADR 0042, O-10): Nordwerk's strategic initiatives, its entities'
goals of the round's fiscal year, and cost centers' goals beneath them, strategic and operative,
with the round's investments that serve them. Written by the controller; goals turned on."""

from dataclasses import replace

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
        linked = [items[(cc, n)] for n in names if (cc, n) in items]
        if linked:
            goals.link_investments(engine, controller, round_code, goal_id, linked)
    # Entity goals take investments of their entity's cost centers too.
    us = [items[k] for k in items if k[0] == "US1030"]
    if us and "us-shift" in keys:
        goals.link_investments(engine, controller, round_code, keys["us-shift"], us)
    return len(initiative_ids), made
