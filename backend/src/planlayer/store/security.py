"""Row-level security in force (ADR 0009): the app's database role is subject to it, and every
table that scopes its rows to the user has it enabled, forced and a read policy.

The queries repeat the policies' read rules (access.py), so an installation that lost row-level
security still shows each user only theirs; but writes, the audit's view of who sees what and
any query added later rely on it too. A role with superuser or BYPASSRLS skips every policy
without a word, and an installation can get there by a shortcut (the superuser in the app's
database URL, the backup role's URL copied). The app refuses to start then (api/app.py), and
the Checks page reports it, for a table changed while the app runs."""

from sqlalchemy import Connection, text

# Every table with row-level security; tests/test_catalog.py classifies each with what else its
# kind requires, and fails when the two lists differ.
SECURED: tuple[str, ...] = (
    "annotation_log",
    "capacity_change_log",
    "capacity_line",
    "capacity_line_log",
    "capacity_position",
    "capacity_staff_log",
    "capacity_unit",
    "capex_carry",
    "capex_cash_out",
    "capex_item",
    "capex_log",
    "change_log",
    "fact_capacity",
    "fact_cost_center",
    "fact_sales",
    "fact_workforce",
    "goal",
    "goal_carry",
    "goal_check_in",
    "goal_contribution",
    "goal_investment",
    "goal_key_result",
    "goal_log",
    "hr_pay",
    "hr_staff",
    "initiative",
    "item",
    "item_list",
    "line_spread",
    "note",
    "note_grid",
    "note_mention",
    "note_thread",
    "position_pay",
    "position_pay_log",
    "sales_change_log",
    "sales_line",
    "workforce_change_log",
    "workforce_line",
    "workforce_position",
    "workforce_position_log",
    "workforce_transfer",
)

# Logs only their triggers write, read by a DBA or the backup role: no read policy, so the app's
# own reads of them find nothing.
UNREAD = {
    "annotation_log",
    "capacity_staff_log",
    "capex_log",
    "goal_log",
    "workforce_position_log",
}


def problems(conn: Connection, schema: str) -> list[str]:
    """What keeps row-level security from applying to the app, one line each; none when it is in
    force. A table or schema not created yet (before the migrations) is not a problem here."""
    out = []
    role, superuser, bypasses = conn.execute(
        text("SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
    ).one()
    if superuser:
        out.append(f"the app's database role {role} is a superuser, which row-level security skips")
    if bypasses:
        out.append(f"the app's database role {role} has BYPASSRLS, which skips row-level security")
    rows = conn.execute(
        text("""
        SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
               EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid
                       AND p.polcmd IN ('r', '*'))
        FROM pg_class c
        WHERE c.relnamespace = to_regnamespace(:schema) AND c.relname = ANY(:names)
        ORDER BY c.relname
        """),
        {"schema": schema, "names": list(SECURED)},
    )
    for name, enabled, forced, read in rows:
        if not enabled:
            out.append(f"row-level security is off on {name}")
        elif not forced:
            out.append(
                f"row-level security isn't forced on {name}, so its owner (the app) skips it"
            )
        if not read and name not in UNREAD:
            out.append(f"{name} has no read policy")
    return out
