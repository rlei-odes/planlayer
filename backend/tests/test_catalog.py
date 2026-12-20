"""The app store's catalog (F-11): every table in the app schema is either protected, with what
its kind requires, or listed as open with the reason; every table has a primary key; every
foreign key is indexed unless rows of the table it references are not deleted in normal work.
A new module's migration that forgets one of these fails here, and so does a new table nobody
classified."""

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from sqlalchemy import Connection, create_engine, text

from planlayer.config import Settings
from planlayer.store import security

from .conftest import TEST_DATABASE_URL

RLS = "row-level security enabled and forced"
READ = "a read policy"
AUDIT = "an audit trigger"
LOCK = "a lock trigger"

# Tables holding plan values, actuals, pay, notes, item lists, or their logs (ADR 0009, 0022).
VALUES = {RLS, READ, AUDIT, LOCK}
PROTECTED: dict[str, set[str]] = {
    "fact_cost_center": VALUES,
    "fact_capacity": VALUES,
    "fact_workforce": VALUES,
    "fact_sales": VALUES,
    "capacity_line": VALUES,
    "capacity_position": VALUES,
    "capacity_unit": VALUES,
    "capex_item": VALUES,
    "capex_cash_out": VALUES,
    # A decision on an investment of the year before: outside the lock of values, the trigger
    # checks the round is open (ADR 0044).
    "capex_carry": {RLS, READ, AUDIT},
    "position_pay": VALUES,
    "workforce_position": VALUES,
    # How a line spreads and which staff lines a sheet has: settings of a sheet, locked with it;
    # the values they lead to are audited where they are stored.
    "line_spread": {RLS, READ, LOCK},
    "workforce_line": {RLS, READ, LOCK},
    "sales_line": {RLS, READ, LOCK},
    # Notes and item lists live outside the round's locks (ADR 0017).
    "note": {RLS, READ, AUDIT},
    "note_grid": {RLS, READ, AUDIT},
    "note_mention": {RLS, READ, AUDIT},
    "note_thread": {RLS, READ, AUDIT},
    "item": {RLS, READ, AUDIT},
    "item_list": {RLS, READ, AUDIT},
    # HR's staff list and salaries, as synced; the sync records its runs.
    "hr_staff": {RLS, READ},
    "hr_pay": {RLS, READ},
    # A transfer keeps who proposed and who decided in its own row.
    "workforce_transfer": {RLS, READ},
    # Goals and initiatives live outside the round's locks: commitments tracked all year
    # (ADR 0042). Their log is written by their triggers.
    "initiative": {RLS, READ, AUDIT},
    "goal": {RLS, READ, AUDIT},
    "goal_contribution": {RLS, READ, AUDIT},
    "goal_investment": {RLS, READ, AUDIT},
    "goal_key_result": {RLS, READ, AUDIT},
    "goal_carry": {RLS, READ, AUDIT},
    # A check-in is itself the record: who, when and what, never changed.
    "goal_check_in": {RLS, READ},
    # Logs: the change logs read as their values are; the rest only written by their triggers,
    # read by a DBA or the backup role (BYPASSRLS).
    "change_log": {RLS, READ},
    "capacity_change_log": {RLS, READ},
    "workforce_change_log": {RLS, READ},
    "sales_change_log": {RLS, READ},
    "position_pay_log": {RLS, READ},
    "capacity_line_log": {RLS, READ},
    "workforce_position_log": {RLS},
    "capex_log": {RLS, READ},
    "goal_log": {RLS},
    "capacity_staff_log": {RLS},
    "annotation_log": {RLS},
}

MASTER_DATA = "master data and hierarchies: everyone reads them, the sync and admins write them"
ACCESS = "logins and who plans or approves what: read to check access, written by admins"
SETUP = "a round's setup: read by everyone working in the round, written by controllers"
WORKFLOW = "the cost centers' status and its history: everyone in the round reads them"
PAY_RULES = "the round's pay rules and who reads pay, not anyone's pay; written by HR"
OPEN: dict[str, str] = {
    "alembic_version": "the schema's migration revision",
    "installation": "the installation's settings",
    "dataset_mapping": "how the source's views map to the datasets",
    "sync_run": "the syncs' runs and what they wrote",
    "job_schedule": "when the scheduled jobs run",
    "job_run": "the scheduled jobs' runs",
    "check_run": "the invariant checks' runs: problems named by codes, never amounts",
    "publish_run": "the publish runs; the published values are in the output schema",
    "dimension": MASTER_DATA,
    "hierarchy": MASTER_DATA,
    "member": MASTER_DATA,
    "member_override": MASTER_DATA,
    "member_shadow": MASTER_DATA,
    "hier_edge": MASTER_DATA,
    "edge_override": MASTER_DATA,
    "closure": MASTER_DATA,
    "work_center_rate": "the work centers' rates, as synced: prices, not anyone's values",
    "app_user": ACCESS,
    "user_session": ACCESS,
    "login_event": ACCESS,
    "login_setting": ACCESS,
    "oidc_login": ACCESS,
    "owner_override": ACCESS,
    "planner_grant": ACCESS,
    "approver_assignment": ACCESS,
    "capacity_grant": ACCESS,
    "version": SETUP,
    "planning_round": SETUP,
    "round_module": SETUP,
    "round_member": SETUP,
    "comparison": SETUP,
    "entry_form": SETUP,
    "not_planned_account": SETUP,
    "module_account": SETUP,
    "account_total_line": SETUP,
    "account_set": SETUP,
    "account_set_account": SETUP,
    "account_set_assignment": SETUP,
    "sheet_account": SETUP,
    "seasonality_profile": SETUP,
    "capex_setting": SETUP,
    "sales_setting": SETUP,
    "capex_type": SETUP,
    "forwarding": SETUP,
    "forwarding_receiver": SETUP,
    "workflow_status": WORKFLOW,
    "workflow_event": WORKFLOW,
    "pay_rule": PAY_RULES,
    "pay_rule_step": PAY_RULES,
    "pay_setting": PAY_RULES,
    "pay_staff_type": PAY_RULES,
    "pay_reader": PAY_RULES,
    "pay_release": PAY_RULES,
    "pay_review": PAY_RULES,
    "pay_handover": PAY_RULES,
    "pay_owner_seen": PAY_RULES,
    "pay_access_log": PAY_RULES,
    "pay_small_group": "which personnel cost lines are small groups, not their amounts",
}

# Referenced tables whose rows aren't deleted in normal work: a foreign key to them needs no
# index of its own (an index on each would slow every write to the facts).
UNINDEXED: dict[str, str] = {
    "member": "only an admin deletes a manual member, one nothing refers to yet",
    "app_user": "users are disabled, never deleted",
    "version": "rounds and versions are not deleted",
    "planning_round": "rounds are not deleted",
    "dimension": "the dimensions are fixed",
    "round_module": "removed only when a module is switched off in a round's setup",
}


@dataclass(frozen=True)
class Table:
    name: str
    rls: bool
    read: bool
    audit: bool
    lock: bool
    primary_key: bool


def tables(conn: Connection, schema: str) -> dict[str, Table]:
    rows = conn.execute(
        text("""
        SELECT c.relname,
               c.relrowsecurity AND c.relforcerowsecurity,
               EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid
                       AND p.polcmd IN ('r', '*')),
               EXISTS (SELECT 1 FROM pg_trigger t WHERE t.tgrelid = c.oid AND NOT t.tgisinternal
                       AND (t.tgname LIKE 'audit%' OR t.tgname = 'log')),
               EXISTS (SELECT 1 FROM pg_trigger t WHERE t.tgrelid = c.oid AND NOT t.tgisinternal
                       AND t.tgname LIKE 'lock%'),
               EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conrelid = c.oid AND k.contype = 'p')
        FROM pg_class c
        WHERE c.relnamespace = CAST(:schema AS regnamespace) AND c.relkind IN ('r', 'p')
        """),
        {"schema": schema},
    )
    return {r[0]: Table(*r) for r in rows}


def unindexed_foreign_keys(conn: Connection, schema: str) -> list[tuple[str, str, str]]:
    """(table, foreign key, referenced table) for each foreign key no index starts with."""
    rows = conn.execute(
        text("""
        SELECT k.conrelid::regclass::text, k.conname, r.relname
        FROM pg_constraint k JOIN pg_class r ON r.oid = k.confrelid
        WHERE k.contype = 'f' AND k.connamespace = CAST(:schema AS regnamespace)
          AND NOT EXISTS (
              SELECT 1 FROM pg_index i
              WHERE i.indrelid = k.conrelid
                AND i.indpred IS NULL
                AND (string_to_array(i.indkey::text, ' ')::int2[])[1:cardinality(k.conkey)]
                    = k.conkey)
        ORDER BY 1, 2
        """),
        {"schema": schema},
    )
    return [(t.split(".")[-1], fk, ref) for t, fk, ref in rows]


def problems(conn: Connection, schema: str) -> list[str]:
    found = tables(conn, schema)
    out = []
    for name in sorted(set(found) - set(PROTECTED) - set(OPEN)):
        out.append(f"{name}: not classified; add it to PROTECTED or OPEN")
    for name in sorted((set(PROTECTED) | set(OPEN)) - set(found)):
        out.append(f"{name}: classified but no such table")
    for name, needs in PROTECTED.items():
        t = found.get(name)
        if t is None:
            continue
        has = {RLS: t.rls, READ: t.read, AUDIT: t.audit, LOCK: t.lock}
        out += [f"{name}: lacks {need}" for need in sorted(needs) if not has[need]]
    out += [f"{t.name}: no primary key" for t in found.values() if not t.primary_key]
    out += [
        f"{table}: foreign key {fk} to {ref} has no index"
        for table, fk, ref in unindexed_foreign_keys(conn, schema)
        if ref not in UNINDEXED
    ]
    return out


@pytest.fixture
def catalog(migrated: Settings) -> Iterator[Connection]:
    """A superuser connection: it creates the probe table and reads every catalog row."""
    admin = create_engine(TEST_DATABASE_URL or "")
    with admin.connect() as conn:
        yield conn
        conn.rollback()
    admin.dispose()


def test_the_app_checks_the_tables_classified_here() -> None:
    """The app's own check of row-level security (store/security.py) covers the same tables."""
    assert set(security.SECURED) == {t for t, needs in PROTECTED.items() if RLS in needs}
    assert {t for t, needs in PROTECTED.items() if READ not in needs} == security.UNREAD


def test_every_table_has_what_its_kind_requires(catalog: Connection, migrated: Settings) -> None:
    assert problems(catalog, migrated.app_schema) == []


def test_a_table_missing_its_protections_is_flagged(
    catalog: Connection, migrated: Settings
) -> None:
    """Must-flag: a new table without a primary key or a classification, a foreign key without
    an index, and a protected table whose row-level security was switched off."""
    s = migrated.app_schema
    catalog.execute(
        text(f"CREATE TABLE {s}.probe (profile_id int REFERENCES {s}.seasonality_profile)")
    )
    catalog.execute(text(f"ALTER TABLE {s}.note NO FORCE ROW LEVEL SECURITY"))
    found = problems(catalog, s)
    assert "probe: not classified; add it to PROTECTED or OPEN" in found
    assert "probe: no primary key" in found
    assert any(p.startswith("probe: foreign key") for p in found)
    assert f"note: lacks {RLS}" in found
