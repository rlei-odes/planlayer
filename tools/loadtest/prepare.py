"""Users for a load test, in an app store seeded with `planlayer seed-demo`: planners who own
the round's cost centers between them, deputies and approvers on nodes, and viewers. The access
view crosses users with cost centers (ADR 0009), so its cost shows only with many of both.

Run once, after seed-demo, with the load test's PLANLAYER_* environment:

    cd backend && uv run python ../tools/loadtest/prepare.py --planners 250

Adds only what is missing: running it again changes nothing.
"""

import argparse
import random
from collections.abc import Callable
from dataclasses import replace

from sqlalchemy import Engine, select

from planlayer import access
from planlayer.config import Settings
from planlayer.store.db import create_app_engine
from planlayer.store.schema import COST_CENTER, H_COST_CENTER, closure, member

DOMAIN = "load.example"
SEED = 7


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--planners", type=int, default=250)
    parser.add_argument("--deputies", type=int, default=40, help="planners also deputy on a node")
    parser.add_argument("--approvers", type=int, default=20, help="planners also approver")
    parser.add_argument("--viewers", type=int, default=10)
    args = parser.parse_args()

    settings = Settings()  # type: ignore[call-arg]  # values come from the env
    engine = create_app_engine(settings)
    system = access.system_user(engine)
    admin = replace(system, is_admin=True, is_controller=True)
    rng = random.Random(SEED)

    existing = {u.login for u in access.users(engine)}
    planners = [f"planner{i:03d}@{DOMAIN}" for i in range(1, args.planners + 1)]
    viewers = [f"viewer{i:02d}@{DOMAIN}" for i in range(1, args.viewers + 1)]
    for login in planners:
        if login not in existing:
            access.create_user(engine, admin, login, login.split("@")[0].title(), login)
    for login in viewers:
        if login not in existing:
            access.create_user(
                engine, admin, login, login.split("@")[0].title(), login, is_viewer=True
            )

    with engine.connect() as conn:
        rows = conn.execute(
            select(member.c.code, member.c.is_group)
            .where(member.c.dim_id == COST_CENTER)
            .order_by(member.c.code)
        ).all()
        # Nodes with leaves below them: where deputies and approvers act.
        nodes = sorted(
            {
                code
                for code, n in conn.execute(
                    select(member.c.code, closure.c.depth)
                    .join(closure, closure.c.ancestor_id == member.c.member_id)
                    .where(
                        member.c.dim_id == COST_CENTER,
                        member.c.is_group.is_(True),
                        closure.c.hier_id == H_COST_CENTER,
                    )
                ).all()
                if n > 0
            }
        )
    leaves = [code for code, group in rows if not group]

    # Every leaf gets one of the planners as owner, round-robin.
    for i, code in enumerate(leaves):
        access.set_owner(engine, admin, code, planners[i % len(planners)])

    # An assignment that exists already is left as it is (access._assignment).
    def assign(add: Callable[[Engine, access.User, str, str], None], count: int) -> int:
        chosen = rng.sample(planners, min(count, len(planners)))
        for login in chosen:
            add(engine, system, rng.choice(nodes), login)
        return len(chosen)

    deputies = assign(access.add_deputy, args.deputies)
    approvers = assign(access.add_approver, args.approvers)
    engine.dispose()
    print(
        f"{len(planners)} planners own {len(leaves)} cost centers; {deputies} deputies and "
        f"{approvers} approvers on {len(nodes)} nodes; {len(viewers)} viewers"
    )


if __name__ == "__main__":
    main()
