"""Sync master data and actuals from the source into the app store (ADR 0012, D-27).

Each dataset is read with the admin's query and field mapping, cast to the dataset's contract
(ADR 0004). A sync is planned first: every dataset is read, every code resolved and every
hierarchy built, and the plan lists problems, new, changed and no longer delivered members, and
matches (codes the source delivers that exist as manual members). Nothing is written by a plan.
A run applies the plan in one transaction, refusing while there are problems or unconfirmed
matches. Re-running a sync gives the same result. One sync writes at a time; a scheduled one
applies only a plan with nothing a person would be asked about (ADR 0039).

Members and edges keep effective values (the controller's overrides win) next to the source's.
Master data only grows: a member the source stops delivering keeps its values and its place in
the hierarchy.

Actuals and actual hours are synced for a window of fiscal years. Only the window's periods are
replaced; periods outside it stay as they are. The default window is what the setup and open
rounds compare with: their fiscal years and the years before.

The package's layers, each building on the ones before: ``common`` (datasets, fields, errors),
``mappings`` (the admin's queries, the window of years, reading the source), ``plan``,
``write`` (members, hierarchies, values) and ``run``.
"""

from planlayer.sync.common import ACTUALS_CODE as ACTUALS_CODE
from planlayer.sync.common import ATTRIBUTES as ATTRIBUTES
from planlayer.sync.common import DATASETS as DATASETS
from planlayer.sync.common import DIMENSIONS as DIMENSIONS
from planlayer.sync.common import FIELDS as FIELDS
from planlayer.sync.common import HIERARCHY_LOCK as HIERARCHY_LOCK
from planlayer.sync.common import LABEL as LABEL
from planlayer.sync.common import REQUIRED as REQUIRED
from planlayer.sync.common import SYNC_LOCK as SYNC_LOCK
from planlayer.sync.common import MappingError as MappingError
from planlayer.sync.common import Match as Match
from planlayer.sync.common import SourceMember as SourceMember
from planlayer.sync.common import SyncError as SyncError
from planlayer.sync.common import SyncStopped as SyncStopped
from planlayer.sync.common import YearCount as YearCount
from planlayer.sync.mappings import PAY_FIELDS as PAY_FIELDS
from planlayer.sync.mappings import PERIOD_DATASETS as PERIOD_DATASETS
from planlayer.sync.mappings import SOURCE_ERRORS as SOURCE_ERRORS
from planlayer.sync.mappings import Mapping as Mapping
from planlayer.sync.mappings import Window as Window
from planlayer.sync.mappings import Years as Years
from planlayer.sync.mappings import actuals_version_id as actuals_version_id
from planlayer.sync.mappings import check_query as check_query
from planlayer.sync.mappings import default_mappings as default_mappings
from planlayer.sync.mappings import default_window as default_window
from planlayer.sync.mappings import delete_mapping as delete_mapping
from planlayer.sync.mappings import mappings as mappings
from planlayer.sync.mappings import pay_from_source as pay_from_source
from planlayer.sync.mappings import read as read
from planlayer.sync.mappings import save_mapping as save_mapping
from planlayer.sync.mappings import set_pay_from_source as set_pay_from_source
from planlayer.sync.mappings import source_error as source_error
from planlayer.sync.mappings import staff_mapping as staff_mapping
from planlayer.sync.mappings import start_month as start_month
from planlayer.sync.mappings import window_of as window_of
from planlayer.sync.mappings import years as years
from planlayer.sync.plan import REFERENCES as REFERENCES
from planlayer.sync.plan import SyncPlan as SyncPlan
from planlayer.sync.plan import plan as plan
from planlayer.sync.run import SyncResult as SyncResult
from planlayer.sync.run import run as run
from planlayer.sync.run import run_unattended as run_unattended
from planlayer.sync.run import stop_reasons as stop_reasons
from planlayer.sync.run import sync_lock as sync_lock
from planlayer.sync.write import HierarchyCycle as HierarchyCycle
from planlayer.sync.write import rebuild_closure as rebuild_closure
