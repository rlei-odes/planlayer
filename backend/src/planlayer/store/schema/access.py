"""Users, logins and sessions, and who plans which cost center (ADR 0009, 0030)."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from planlayer.crypto import SealedText
from planlayer.store.schema.core import (
    NUMBER_SCALE,
    NUMBER_SEPARATORS,
    UNIT_MODULE_CHECK,
    metadata,
)

# --- Users and access (ADR 0009) ------------------------------------------------------------------

app_user = Table(
    "app_user",
    metadata,
    Column("user_id", Integer, primary_key=True),
    Column("login", Text, nullable=False, unique=True),  # lowercase
    Column("email", Text),
    Column("display_name", Text, nullable=False),
    Column("is_admin", Boolean, nullable=False, server_default="false"),
    Column("is_controller", Boolean, nullable=False, server_default="false"),
    Column("is_viewer", Boolean, nullable=False, server_default="false"),
    Column("is_hr", Boolean, nullable=False, server_default="false"),  # reads pay (ADR 0022)
    Column("is_system", Boolean, nullable=False, server_default="false"),
    Column("disabled", Boolean, nullable=False, server_default="false"),
    # The user's own number format; NULL takes the installation's (planlayer.number_format).
    Column("number_separators", Text),
    Column("number_decimals", Boolean),
    Column("number_scale", Text),
    Column("number_units", Boolean),
    # The user's own interface language; NULL takes the installation's (planlayer.language).
    Column("language", Text),
    # A local account's password (scrypt, planlayer.login.passwords); NULL: no local password.
    Column("password_hash", Text),
    # The provider's key of the user once they logged in through it (ADR 0030):
    # ``oidc:<issuer> <sub>`` or ``ldap:<dn>``.
    Column("identity", Text, unique=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(NUMBER_SEPARATORS.format("number_separators"), name="number_separators"),
    CheckConstraint(NUMBER_SCALE.format("number_scale"), name="number_scale"),
)

# The login provider, set up by the admin on the Settings page (ADR 0030). One row. No secret is
# kept here: OpenID Connect runs as a public client, LDAP binds as the user logging in.
login_setting = Table(
    "login_setting",
    metadata,
    Column("id", SmallInteger, primary_key=True, server_default="1"),
    Column("method", Text, nullable=False, server_default="none"),  # none, oidc, ldap
    Column("oidc_label", Text, nullable=False, server_default=""),  # the button: "Microsoft"
    Column("oidc_issuer", Text, nullable=False, server_default=""),
    Column("oidc_client_id", Text, nullable=False, server_default=""),
    Column("oidc_scopes", Text, nullable=False, server_default="openid profile email"),
    Column("oidc_login_claim", Text, nullable=False, server_default="preferred_username"),
    Column("oidc_email_claim", Text, nullable=False, server_default="email"),
    Column("oidc_name_claim", Text, nullable=False, server_default="name"),
    Column("oidc_groups_claim", Text, nullable=False, server_default="groups"),
    Column("oidc_hosted_domain", Text, nullable=False, server_default=""),  # Google's hd claim
    # Sealed (ADR 0029); PLANLAYER_OIDC_CLIENT_SECRET, when set, is used instead.
    Column("oidc_client_secret", SealedText("login_setting.oidc_client_secret")),
    Column("ldap_url", Text, nullable=False, server_default=""),
    Column("ldap_bind_dn", Text, nullable=False, server_default=""),  # with {login}
    Column("ldap_base_dn", Text, nullable=False, server_default=""),
    Column("ldap_login_attribute", Text, nullable=False, server_default="uid"),
    Column("ldap_email_attribute", Text, nullable=False, server_default="mail"),
    Column("ldap_name_attribute", Text, nullable=False, server_default="cn"),
    Column("ca_pem", Text, nullable=False, server_default=""),  # the provider's CA, if private
    Column("allowed_group", Text, nullable=False, server_default=""),
    Column("admin_group", Text, nullable=False, server_default=""),
    Column("controller_group", Text, nullable=False, server_default=""),
    Column("viewer_group", Text, nullable=False, server_default=""),
    Column("hr_group", Text, nullable=False, server_default=""),
    # The first run's setup code (hash), while no admin can log in.
    Column("setup_code_hash", Text),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("id = 1", name="single_row"),
    CheckConstraint("method IN ('none', 'oidc', 'ldap')", name="login_method"),
)

# OpenID Connect logins between the redirect to the provider and its callback, ten minutes at
# most. A test login carries the settings tried and keeps its result for the admin.
oidc_login = Table(
    "oidc_login",
    metadata,
    Column("state", Text, primary_key=True),
    Column("nonce", Text, nullable=False),
    Column("verifier", Text, nullable=False),
    Column("redirect_uri", Text, nullable=False),
    Column("test_by", Integer, ForeignKey("app_user.user_id"), index=True),
    Column("settings", JSONB),
    Column("result", JSONB),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Every login attempt (ADR 0030); also read to refuse logins after too many failures.
login_event = Table(
    "login_event",
    metadata,
    Column("event_id", BigInteger, Identity(always=True), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("login", Text, nullable=False),  # as tried
    Column("method", Text, nullable=False),  # demo, password, oidc, setup, session
    Column(
        "outcome", Text, nullable=False
    ),  # success, failed, refused, blocked, error, logout, ended
    Column("address", Text),
    Column("user_agent", Text),
    Column("detail", Text),
    Column("user_id", Integer, ForeignKey("app_user.user_id"), index=True),
    CheckConstraint(
        "method IN ('demo', 'password', 'oidc', 'setup', 'session')", name="login_event_method"
    ),
    CheckConstraint(
        "outcome IN ('success', 'failed', 'refused', 'blocked', 'error', 'logout', 'ended')",
        name="login_event_outcome",
    ),
)

# Login sessions; only a hash of the token is stored.
user_session = Table(
    "user_session",
    metadata,
    Column("token_hash", Text, primary_key=True),
    Column("user_id", Integer, ForeignKey("app_user.user_id"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)

# The controller's choice of planner for a cost center, replacing the matched owner. A NULL
# user means the cost center has no owner.
owner_override = Table(
    "owner_override",
    metadata,
    Column("cost_center_id", Integer, ForeignKey("member.member_id"), primary_key=True),
    Column("user_id", Integer, ForeignKey("app_user.user_id")),
    Column("set_by", Text),
    Column("set_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Planning rights per module: in the cost center module the deputies, on a cost center or on
# every cost center below a node.
planner_grant = Table(
    "planner_grant",
    metadata,
    Column("module", Text, nullable=False),
    Column("member_id", Integer, ForeignKey("member.member_id"), nullable=False),
    Column("user_id", Integer, ForeignKey("app_user.user_id"), nullable=False),
    Column("granted_by", Text),
    Column("granted_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("member_id", "module", "user_id"),
    CheckConstraint(UNIT_MODULE_CHECK, name="module"),
)

# Views (migration 0004), declared for queries only.
cost_center_owner = Table(
    "cost_center_owner",
    metadata,
    Column("cost_center_id", Integer),
    Column("user_id", Integer),  # effective planner-owner
    Column("matched_user_id", Integer),  # matched from the synced owner
    Column("overridden", Boolean),
)
# Who reads an entity's sales and whether they write them (ADR 0043), a view (migration 0017).
sales_access = Table(
    "sales_access",
    metadata,
    Column("user_id", Integer),
    Column("entity_id", Integer),
    Column("can_write", Boolean),
)
cost_center_access = Table(
    "cost_center_access",
    metadata,
    Column("user_id", Integer),
    Column("cost_center_id", Integer),
    Column("can_write", Boolean),
)
