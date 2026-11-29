"""Load test: simulated users working on a Planlayer server at the same time, as on a planning
day. Planners type and paste on their sheets (two sessions share a cost
center), change positions, HR saves pay, controllers and viewers read the review pages. Every
request waits a simulated network round trip. At the end, every value the server confirmed must
still be stored, unless a later confirmed write replaced it.

Needs an app store prepared with seed-demo and prepare.py, and a server on it (serve.py):

    cd backend && uv run python ../tools/loadtest/run.py --url http://127.0.0.1:8100 \\
        --planners 14 --hr 2 --readers 4 --minutes 5 --think 2 --rtt-ms 40

Response times include the simulated round trip, as a user sees them.
"""

import argparse
import asyncio
import json
import math
import random
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2 as httpx
import psycopg

DOMAIN = "load.example"
READERS = ("controller@nordwerk.example", "cfo@nordwerk.example", "auditor@nordwerk.example")
HR = "hr@nordwerk.example"


# --- Measuring ----------------------------------------------------------------------------------


@dataclass
class Stats:
    calls: dict[str, list[tuple[float, int]]] = field(default_factory=lambda: defaultdict(list))
    errors: list[str] = field(default_factory=list)

    def record(self, op: str, ms: float, status: int) -> None:
        self.calls[op].append((ms, status))

    def table(self) -> list[dict[str, Any]]:
        out = []
        for op, calls in sorted(self.calls.items()):
            times = sorted(ms for ms, _ in calls)
            codes: dict[int, int] = defaultdict(int)
            for _, status in calls:
                codes[status] += 1
            out.append(
                {
                    "op": op,
                    "n": len(calls),
                    "ok": codes.get(200, 0),
                    "conflict": codes.get(409, 0),
                    "busy": codes.get(503, 0),
                    "other": sum(n for c, n in codes.items() if c not in (200, 409, 503)),
                    "p50": round(statistics.median(times)),
                    "p95": round(times[max(0, math.ceil(len(times) * 0.95) - 1)]),
                    "max": round(times[-1]),
                }
            )
        return out


@dataclass
class Net:
    """A network round trip around each request: half before, half after, with jitter."""

    rtt: float
    jitter: float
    rng: random.Random

    async def half(self) -> None:
        if self.rtt > 0:
            await asyncio.sleep(
                max(0.0, self.rtt + self.rng.uniform(-self.jitter, self.jitter)) / 2
            )


class Session:
    def __init__(self, base: str, login: str, net: Net, stats: Stats) -> None:
        self.login = login
        self.net = net
        self.stats = stats
        self.client = httpx.AsyncClient(base_url=base, timeout=300)

    async def call(self, op: str, method: str, url: str, body: Any = None) -> httpx.Response:
        await self.net.half()
        start = time.perf_counter()
        response = await self.client.request(method, url, json=body)
        await self.net.half()
        ms = (time.perf_counter() - start) * 1000 + self.net.rtt * 1000
        self.stats.record(op, ms, response.status_code)
        if response.status_code not in (200, 409, 503):
            self.stats.errors.append(f"{op} {response.status_code}: {response.text[:200]}")
        return response

    async def login_as(self) -> None:
        r = await self.client.post("/api/auth/demo-login", json={"login": self.login})
        r.raise_for_status()

    async def close(self) -> None:
        await self.client.aclose()


# --- What was confirmed -------------------------------------------------------------------------

Key = tuple[str, str, int]  # cost center, account, month


@dataclass
class Ledger:
    """Per cell, the confirmed write with the highest row version: what must be stored."""

    acked: dict[Key, tuple[str | None, int]] = field(default_factory=dict)
    edits: int = 0

    def confirm(
        self, cc: str, grid: dict[str, Any], typed: dict[tuple[str, int], str | None]
    ) -> None:
        rows = {r["code"]: r for r in grid["rows"] if r["kind"] == "account"}
        for (account, month), value in typed.items():
            cell = rows[account]["plan"][month]
            # Read after the commit: another session's later write may show already.
            if _same(cell["value"], value) and cell["row_version"] is not None:
                key = (cc, account, month)
                if key not in self.acked or self.acked[key][1] < cell["row_version"]:
                    self.acked[key] = (cell["value"], cell["row_version"])


def _same(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a is b
    return Decimal(a) == Decimal(b)


# --- The users ----------------------------------------------------------------------------------


@dataclass
class Plan:
    round: str
    deadline: float
    think: float
    rng: random.Random
    ledger: Ledger


def editable(grid: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        r
        for r in grid["rows"]
        if r["kind"] == "account" and r["months_editable"] and not r.get("credit")
    ]


async def planner(s: Session, p: Plan, ccs: list[str], shared: bool) -> None:
    rng = p.rng
    v = f"/api/versions/{p.round}"
    cc = rng.choice(ccs)
    grid = (await s.call("grid read", "GET", f"{v}/cost-centers/{cc}/grid")).json()
    while time.monotonic() < p.deadline:
        roll = rng.random()
        rows = editable(grid)
        if roll < 0.05 and not shared and len(ccs) > 1:
            cc = rng.choice(ccs)
            grid = (await s.call("grid read", "GET", f"{v}/cost-centers/{cc}/grid")).json()
        elif rows and (roll < 0.10 or roll >= 0.18):
            # Typing: one month, or (one in ten) a pasted block of months and lines.
            paste = roll < 0.10
            lines = rng.sample(rows, min(len(rows), 5)) if paste else [rng.choice(rows)]
            open_months = [m for m in range(12) if m >= grid["closed_months"]]
            months = open_months if paste else [rng.choice(open_months)]
            typed: dict[tuple[str, int], str | None] = {
                (r["code"], m): f"{rng.randint(1, 99999)}.00" for r in lines for m in months
            }
            edits = [
                {
                    "account_code": a,
                    "month": m,
                    "quarter": None,
                    "value": value,
                    "expected": [
                        c["row_version"] for c in next(r for r in lines if r["code"] == a)["plan"]
                    ],
                }
                for (a, m), value in typed.items()
            ]
            op = "paste (5 lines x 12)" if paste else "edit"
            r = await s.call(op, "POST", f"{v}/cost-centers/{cc}/edits", {"edits": edits})
            if r.status_code == 200:
                grid = r.json()
                p.ledger.edits += 1
                p.ledger.confirm(cc, grid, typed)
            else:
                grid = (await s.call("grid read", "GET", f"{v}/cost-centers/{cc}/grid")).json()
        elif roll < 0.15 and not shared:
            await position_change(s, p, cc)
        elif roll < 0.18:
            await s.call("home", "GET", "/api/home")
        await asyncio.sleep(p.think * rng.uniform(0.5, 1.5))


async def position_change(s: Session, p: Plan, cc: str) -> None:
    """A position's contract percentage changed: the round's personnel costs are recomputed."""
    w = f"/api/versions/{p.round}/workforce/{cc}"
    r = await s.call("workforce read", "GET", w)
    if r.status_code != 200:
        return
    positions = [x for x in r.json().get("positions", []) if x["contract_percent"]]
    if not positions:
        return
    x = p.rng.choice(positions)
    percent = "90" if Decimal(x["contract_percent"]) == 100 else "100"
    body = {
        k: x[k]
        for k in (
            "title",
            "staff_type_code",
            "staff_category_code",
            "person_name",
            "entry_date",
            "leave_date",
            "is_plan",
            "is_replacement",
            "description",
        )
    }
    await s.call(
        "position save",
        "PUT",
        f"{w}/positions/{x['position_id']}",
        {**body, "contract_percent": percent},
    )


async def hr(s: Session, p: Plan, ccs: list[str]) -> None:
    """HR changes bonuses: each save recomputes the round's personnel costs."""
    v = f"/api/versions/{p.round}/personnel"
    while time.monotonic() < p.deadline:
        cc = p.rng.choice(ccs)
        r = await s.call("pay read", "GET", f"{v}/{cc}")
        if r.status_code == 200:
            positions = [x for x in r.json()["positions"] if x["typed"] and not x["transferred_to"]]
            if positions:
                x = p.rng.choice(positions)
                bonus = f"{p.rng.randint(0, 20) * 500}"
                await s.call(
                    "pay save", "PUT", f"{v}/{cc}/positions/{x['position_id']}", {"bonus": bonus}
                )
        await asyncio.sleep(p.think * 2 * p.rng.uniform(0.5, 1.5))


async def reader(s: Session, p: Plan) -> None:
    v = f"/api/versions/{p.round}"
    pages = [
        ("status", f"{v}/overview"),
        ("review overview", f"{v}/review/overview"),
        ("deviations", f"{v}/review/deviations?by=account&sort=amount"),
        ("home", "/api/home"),
    ]
    while time.monotonic() < p.deadline:
        op, url = p.rng.choice(pages)
        await s.call(op, "GET", url)
        await asyncio.sleep(p.think * 2 * p.rng.uniform(0.5, 1.5))


# --- Locks --------------------------------------------------------------------------------------


async def sample_locks(
    admin_url: str, role: str, until: float, out: list[tuple[int, int, float]]
) -> None:
    """Every 0.2 s: the app role's active statements, those waiting for a lock, the longest wait."""
    async with await psycopg.AsyncConnection.connect(admin_url, autocommit=True) as conn:
        while time.monotonic() < until:
            cur = await conn.execute(
                """
                SELECT count(*) FILTER (WHERE state = 'active'),
                       count(*) FILTER (WHERE wait_event_type = 'Lock'),
                       coalesce(max(extract(epoch FROM now() - query_start))
                                FILTER (WHERE wait_event_type = 'Lock'), 0)
                FROM pg_stat_activity WHERE usename = %s
                """,
                (role,),
            )
            active, waiting, longest = await cur.fetchone()  # type: ignore[misc]
            out.append((int(active), int(waiting), float(longest)))
            await asyncio.sleep(0.2)


# --- Running ------------------------------------------------------------------------------------


async def check(sessions: dict[str, Session], owners: dict[str, str], p: Plan) -> dict[str, Any]:
    """Every confirmed value still stored, unless a later confirmed write replaced it."""
    lost: list[str] = []
    later = 0
    for cc in sorted({k[0] for k in p.ledger.acked}):
        r = await sessions[owners[cc]].client.get(f"/api/versions/{p.round}/cost-centers/{cc}/grid")
        rows = {x["code"]: x for x in r.json()["rows"] if x["kind"] == "account"}
        for (c, account, month), (value, version) in p.ledger.acked.items():
            if c != cc:
                continue
            cell = rows[account]["plan"][month]
            if cell["row_version"] == version and _same(cell["value"], value):
                continue
            if (cell["row_version"] or 0) > version:
                later += 1  # written again since, by a write whose answer showed another value
            else:
                lost.append(
                    f"{c} {account} month {month}: confirmed {value} v{version}, stored {cell}"
                )
    return {
        "cells confirmed": len(p.ledger.acked),
        "lost": len(lost),
        "rewritten since": later,
        "lost cells": lost[:10],
    }


async def run(args: argparse.Namespace) -> dict[str, Any]:
    rng = random.Random(args.seed)
    stats = Stats()
    net = Net(args.rtt_ms / 1000, args.jitter_ms / 1000, random.Random(args.seed + 1))
    p = Plan(args.round, 0.0, args.think, rng, Ledger())

    # Each planner's open cost centers, as the planner sees them; a cost center two of them
    # may write (a deputy on a node) goes to the first, so only the shared session overlaps.
    by_owner: dict[str, list[str]] = {}
    taken: set[str] = set()
    pool = [f"planner{i:03d}@{DOMAIN}" for i in range(1, args.pool + 1)]
    for login in rng.sample(pool, len(pool)):
        if len(by_owner) == args.planners:
            break
        probe = Session(args.url, login, net, stats)
        await probe.login_as()
        units = (await probe.client.get(f"/api/versions/{args.round}/cost-centers")).json()
        await probe.close()
        mine = [
            u["code"]
            for u in units
            if u["can_write"]
            and u["status"] in ("not_started", "in_progress")
            and u["code"] not in taken
        ]
        if mine:
            by_owner[login] = mine
            taken.update(mine)
    if len(by_owner) < args.planners:
        raise SystemExit(f"only {len(by_owner)} planners with open cost centers; run prepare.py")
    chosen = list(by_owner)

    sessions: dict[str, Session] = {}
    tasks = []
    p.deadline = time.monotonic() + args.minutes * 60
    for i, login in enumerate(chosen):
        s = Session(args.url, login, net, stats)
        await s.login_as()
        sessions[login] = s
        shared = i == 0 and args.shared > 0
        ccs = by_owner[login][:1] if shared else by_owner[login]
        tasks.append(planner(s, p, ccs, shared))
        if shared:
            # Further sessions of the same planner on the same cost center: owner and deputy.
            for j in range(args.shared):
                twin = Session(args.url, login, net, stats)
                await twin.login_as()
                sessions[f"{login}#{j}"] = twin
                tasks.append(
                    planner(
                        twin,
                        Plan(
                            p.round,
                            p.deadline,
                            p.think,
                            random.Random(args.seed + 10 + j),
                            p.ledger,
                        ),
                        ccs,
                        True,
                    )
                )
    all_ccs = sorted(c for cs in by_owner.values() for c in cs)
    for i in range(args.hr):
        s = Session(args.url, HR, net, stats)
        await s.login_as()
        sessions[f"hr#{i}"] = s
        tasks.append(
            hr(
                s,
                Plan(p.round, p.deadline, p.think, random.Random(args.seed + 100 + i), p.ledger),
                all_ccs,
            )
        )
    viewers = list(READERS) + [f"viewer{i:02d}@{DOMAIN}" for i in range(1, 11)]
    for i in range(args.readers):
        s = Session(args.url, viewers[i % len(viewers)], net, stats)
        await s.login_as()
        sessions[f"reader#{i}"] = s
        tasks.append(
            reader(
                s, Plan(p.round, p.deadline, p.think, random.Random(args.seed + 200 + i), p.ledger)
            )
        )

    locks: list[tuple[int, int, float]] = []
    tasks.append(sample_locks(args.admin_url, args.role, p.deadline, locks))
    started = time.monotonic()
    await asyncio.gather(*tasks)
    elapsed = time.monotonic() - started

    owner_of = {c: login for login, cs in by_owner.items() if login in sessions for c in cs}
    result = await check(sessions, owner_of, p)
    for s in sessions.values():
        await s.close()
    return {
        "settings": vars(args),
        "users": len(sessions),
        "seconds": round(elapsed),
        "requests": sum(len(c) for c in stats.calls.values()),
        "ops": stats.table(),
        "locks": {
            "peak active statements": max((a for a, _, _ in locks), default=0),
            "peak waiting for a lock": max((w for _, w, _ in locks), default=0),
            "longest lock wait s": round(max((x for _, _, x in locks), default=0.0), 2),
            "samples with a lock wait %": round(
                100 * sum(1 for _, w, _ in locks if w) / max(1, len(locks)), 1
            ),
        },
        "confirmed writes": p.ledger.edits,
        "check": result,
        "errors": stats.errors[:20],
    }


def report(r: dict[str, Any]) -> None:
    s = r["settings"]
    print(
        f"\n{r['users']} sessions for {r['seconds']} s: {r['requests']} requests "
        f"(think {s['think']} s, round trip {s['rtt_ms']} ms +/- {s['jitter_ms']})"
    )
    print(
        f"{'request':24} {'n':>6} {'ok':>6} {'409':>5} {'503':>5} {'err':>5} "
        f"{'p50':>7} {'p95':>7} {'max':>7}  ms"
    )
    for o in r["ops"]:
        print(
            f"{o['op']:24} {o['n']:6} {o['ok']:6} {o['conflict']:5} {o['busy']:5} {o['other']:5} "
            f"{o['p50']:7} {o['p95']:7} {o['max']:7}"
        )
    print("locks:", r["locks"])
    print("confirmed writes:", r["confirmed writes"], "check:", r["check"])
    for e in r["errors"]:
        print("error:", e)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8100")
    parser.add_argument("--round", default="B2027")
    parser.add_argument("--planners", type=int, default=14)
    parser.add_argument("--pool", type=int, default=250, help="planners prepare.py created")
    parser.add_argument(
        "--shared", type=int, default=1, help="extra sessions on one planner's cost center"
    )
    parser.add_argument("--hr", type=int, default=2)
    parser.add_argument("--readers", type=int, default=3)
    parser.add_argument("--minutes", type=float, default=5)
    parser.add_argument("--think", type=float, default=2.0, help="seconds between a user's actions")
    parser.add_argument("--rtt-ms", type=float, default=40)
    parser.add_argument("--jitter-ms", type=float, default=20)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--admin-url",
        default="postgresql://postgres:postgres@localhost:5432/planlayer",
        help="a superuser connection for sampling pg_stat_activity",
    )
    parser.add_argument("--role", default="planlayer", help="the app role whose locks are sampled")
    parser.add_argument("--out", type=Path, help="write the results as JSON here")
    args = parser.parse_args()
    result = asyncio.run(run(args))
    report(result)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
