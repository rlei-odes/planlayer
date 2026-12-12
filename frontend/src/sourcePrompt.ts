import type { Dataset, DatasetInfo } from './api'
import type * as S from './schema'

// A prompt per dataset for an AI coding agent that writes the dataset's source query with the
// admin: what Planlayer is, why it needs the dataset, its grain and fields, the forms a
// hierarchy may take, an example, and the rules the sync applies (planlayer/sync, ADR 0012). The source
// is always Postgres (adapters/source.py).

type Guide = {
  title: string
  why: string
  grain: string
  // What each field holds, by field name; the type and whether it is required come from the API.
  fields: Record<string, string>
  notes?: string[]
  example: string
}

const CODE = 'text; cast numeric keys to text, keep leading zeros'

const GUIDES: Record<Dataset, Guide> = {
  entities: {
    title: 'Entities',
    why: 'Entities are the legal companies (company codes) of the group. Every cost center belongs to one, and every actual is booked on one. Plans and reports are split and totalled by entity.',
    grain: 'One row per entity.',
    fields: {
      code: `the entity's code, as the ledger books it (${CODE})`,
      name: 'display name, e.g. "Acme GmbH"',
    },
    notes: [
      "A company with a single entity and no table listing it writes the row itself: SELECT '1000'::text AS code, 'Acme GmbH'::text AS name. The cost centers and actuals queries then deliver that code as entity_code ('1000'::text AS entity_code) unless their tables carry it.",
    ],
    example: `SELECT company_code::text AS code, company_name AS name
FROM erp.company
WHERE is_active`,
  },
  cost_centers: {
    title: 'Cost centers',
    why: 'Cost centers are what people plan: each owner plans their cost center per account and month. The hierarchy (e.g. division > department > cost center) gives the totals controllers review and approve, and decides who approves whom.',
    grain: 'One row per cost center. With a parent column, also one row per group node of the hierarchy.',
    fields: {
      code: `the cost center's code, exactly as the actuals book it (${CODE})`,
      name: 'display name',
      entity_code:
        'the entity (company code) the cost center belongs to; must be a code the entities dataset delivers. Empty on group rows',
      owner: "the person who plans it: their e-mail or login, as they sign in to Planlayer. Planlayer makes them the cost center's planner",
      valid_from: 'first day the cost center is in use; empty = always. A round plans only cost centers valid during its year',
      valid_to: 'last day the cost center is in use; empty = open-ended',
      is_group:
        'true for group nodes, false for cost centers. Leave unmapped and Planlayer treats a row as a group when another row names it as parent',
      sort_order: 'order among siblings; unmapped, the order of the rows',
    },
    example: `SELECT cc.kostl::text      AS code,
       cc.ktext            AS name,
       cc.bukrs::text      AS entity_code,
       u.email             AS owner,
       cc.datab            AS valid_from,
       NULLIF(cc.datbi, DATE '9999-12-31') AS valid_to,
       h.parent_node::text AS parent_code
FROM erp.cost_center cc
LEFT JOIN erp.cost_center_hierarchy h ON h.node = cc.kostl
LEFT JOIN erp.users u ON u.user_id = cc.responsible
UNION ALL
SELECT n.node::text, n.node_text, NULL, NULL, NULL, NULL, n.parent_node::text
FROM erp.cost_center_hierarchy_nodes n`,
  },
  accounts: {
    title: 'Accounts',
    why: 'Accounts are the rows of every planning sheet: each cost center plans its costs (and revenue) per account and month. The account hierarchy (e.g. personnel costs > salaries) gives the subtotals on the sheet and in reports.',
    grain: 'One row per account that can carry plan values or actuals. With a parent column, also one row per group node.',
    fields: {
      code: `the account's code, exactly as the actuals book it (${CODE})`,
      name: 'display name',
      account_type:
        "'revenue' for revenue accounts; any other value or empty counts as a cost. Planlayer uses it for subtotals and for the signs of published values",
      is_group:
        'true for group nodes, false for accounts. Leave unmapped and Planlayer treats a row as a group when another row names it as parent',
      sort_order: 'order among siblings (the line order on the sheet); unmapped, the order of the rows',
    },
    notes: [
      'Only accounts relevant to cost center planning belong here: usually the P&L cost and revenue accounts, not balance sheet accounts.',
    ],
    example: `-- Parent column form: groups are rows of their own.
SELECT a.account_no::text  AS code,
       a.account_name      AS name,
       CASE WHEN a.account_class = '4' THEN 'revenue' ELSE 'cost' END AS account_type,
       false               AS is_group,
       g.group_code::text  AS parent_code
FROM erp.gl_account a
LEFT JOIN erp.account_group_member g ON g.account_no = a.account_no
WHERE a.account_class IN ('4', '5', '6', '7')
UNION ALL
SELECT g.group_code::text, g.group_name, NULL, true, g.parent_group::text
FROM erp.account_group g`,
  },
  actuals: {
    title: 'Actuals',
    why: 'Actuals are the booked values. Planners see them next to their plan (last year, year to date), Planlayer spreads a year total over the months by them, and forecasts take closed months from them.',
    grain:
      'One row per month × entity × cost center × account. Several rows per cell (e.g. one per document) are added up by Planlayer, so aggregating in the query is optional but keeps the transfer small.',
    fields: {
      period: 'the month: any day in it counts as the month (a date, a timestamp, or text like 2026-03-01)',
      entity_code: 'the entity (company code); must be delivered by the entities dataset',
      cost_center_code: 'the cost center; must be a cost center (not a group) delivered by the cost centers dataset',
      account_code: 'the account; must be an account (not a group) delivered by the accounts dataset',
      amount: 'the amount in the group currency, at most 2 decimals (ROUND(..., 2)), in natural signs (see below)',
    },
    notes: [
      [
        'Natural signs: costs, revenue and credits all positive, a correction negative. Credits are the accounts credited for output: activity absorption (the accounts the activity types credit) and allocation or forwarding credits; in the source they often look like cost accounts. Find out which convention the source books in and turn accordingly:',
        '  - debit-positive (ledger): turn revenue and credit accounts around, keep costs;',
        '  - profit-positive (result): turn cost accounts around, keep revenue and credits.',
        '  Name the credit accounts explicitly, by account group or number range, not only revenue by account type. After the first sync, check that revenue and the credit accounts total above zero.',
      ].join('\n'),
      'Do not filter years: Planlayer wraps the query and filters on the period column itself, for the fiscal years a sync asks for.',
      'Leave out postings on cost centers or accounts outside the master data (e.g. balance sheet accounts): Planlayer refuses a sync with unknown codes.',
      'Only real postings: no plan or budget versions, no statistical postings, unless they belong in the comparison.',
    ],
    example: `SELECT date_trunc('month', p.posting_date)::date AS period,
       p.company_code::text AS entity_code,
       p.cost_center::text  AS cost_center_code,
       p.gl_account::text   AS account_code,
       -- A debit-positive ledger: revenue (class 4) and activity absorption (8200-8299,
       -- credited by the activity types) turned around to natural signs.
       ROUND(SUM(CASE WHEN a.account_class = '4' OR a.account_no BETWEEN '8200' AND '8299'
                      THEN -p.amount_group_ccy
                      ELSE p.amount_group_ccy END), 2) AS amount
FROM erp.gl_posting p
JOIN erp.gl_account a ON a.account_no = p.gl_account
WHERE p.ledger = '0L' AND p.cost_center IS NOT NULL
  AND a.account_class IN ('4', '5', '6', '7', '8')
GROUP BY 1, 2, 3, 4`,
  },
  activity_types: {
    title: 'Activity types',
    why: "Capacity planning: a productive cost center plans the hours its work centers will run per activity type (machine hours, set-up hours, repair work…). Hours × rate are credited to the activity type's account.",
    grain: 'One row per activity type.',
    fields: {
      code: `the activity type's code (${CODE})`,
      name: 'display name',
      account_code: 'the account credited with hours × rate; must be an account (not a group) of the accounts dataset',
      variable_account_code:
        'a second account for the variable part of a rate, where the source splits rates into fixed and variable; usually unmapped',
    },
    example: `SELECT lstar::text AS code, ktext AS name, credit_account::text AS account_code
FROM erp.activity_type`,
  },
  work_centers: {
    title: 'Work centers',
    why: 'Capacity planning: work centers (machines, lines, teams) are where hours are planned. Each belongs to the productive cost center that plans and is credited for its hours.',
    grain: 'One row per work center.',
    fields: {
      code: `the work center's code (${CODE})`,
      name: 'display name',
      cost_center_code: 'the cost center the work center belongs to; must be a cost center (not a group) of the cost centers dataset',
    },
    example: `SELECT arbpl::text AS code, ktext AS name, kostl::text AS cost_center_code
FROM erp.work_center`,
  },
  work_center_rates: {
    title: 'Work center rates',
    why: 'Capacity planning: which activity types a work center delivers, at which rate per hour. Each pair becomes a line on the capacity sheet; the rate is the starting point that planners may change in a round.',
    grain: 'One row per work center × activity type. Two rates for one pair are refused.',
    fields: {
      work_center_code: 'the work center; must be delivered by the work centers dataset',
      activity_type_code: 'the activity type; must be delivered by the activity types dataset',
      rate: 'the rate per hour in the group currency, not negative, at most 4 decimals',
    },
    notes: ["Where rates are kept per year, deliver the current or next fiscal year's rate only."],
    example: `SELECT arbpl::text AS work_center_code, lstar::text AS activity_type_code,
       ROUND(rate_per_hour, 4) AS rate
FROM erp.activity_rate
WHERE fiscal_year = extract(year FROM current_date)::int`,
  },
  capacity_actuals: {
    title: 'Work center actual hours',
    why: 'Capacity planning: the hours work centers actually ran per activity type, shown next to planned hours and used to spread a year total over months.',
    grain: 'One row per month × work center × activity type. Several rows per cell are added up by Planlayer.',
    fields: {
      period: 'the month: any day in it counts as the month',
      work_center_code: 'the work center; must be delivered by the work centers dataset',
      activity_type_code: 'the activity type; must be delivered by the activity types dataset',
      hours: 'hours, at most 2 decimals',
    },
    notes: ['Do not filter years: Planlayer filters on the period column itself.'],
    example: `SELECT date_trunc('month', confirmation_date)::date AS period,
       arbpl::text AS work_center_code, lstar::text AS activity_type_code,
       ROUND(SUM(actual_hours), 2) AS hours
FROM erp.confirmation
GROUP BY 1, 2, 3`,
  },
  staff_types: {
    title: 'Staff types',
    why: 'Workforce planning: the kind of contract a person has. FTE and headcount are planned per cost center × staff type × staff category. Planlayer comes with Employee, Apprentice, Temporary and Freelancer; a source adds HR’s own list (employee groups) next to them, and HR gives each type its account in the pay rules.',
    grain: 'One row per staff type.',
    fields: {
      code: `the type's code, as HR's staff list uses it (${CODE})`,
      name: 'display name',
      external:
        'true for external staff (agency, freelancers), false for employees: external staff need no contract percentage, are reported apart, and their pay is typed as an amount by default. Left out, every type counts as employed',
    },
    example: `SELECT persg::text AS code, ptext AS name, persg IN ('8', '9') AS external
FROM hr.employee_group`,
  },
  staff_categories: {
    title: 'Staff categories',
    why: 'Workforce planning: a grouping of people that controllers report on, such as job families or functions. FTE and headcount are planned per cost center × staff type × staff category.',
    grain: 'One row per category.',
    fields: {
      code: `the category's code, as HR's staff list uses it (${CODE})`,
      name: 'display name',
    },
    example: `SELECT job_family_code::text AS code, job_family_name AS name
FROM hr.job_family`,
  },
  staff: {
    title: 'Staff (HR)',
    why: "Workforce planning by positions, and personnel costs: HR's list of people and their positions. A round starts from it: who sits where, from when to when, at what contract percentage.",
    grain:
      'One row per person (or contract) currently employed or joining. A person with two contracts in parallel has two rows with two codes.',
    fields: {
      code: `the personnel number (${CODE})`,
      cost_center_code: 'the cost center the position is booked on; must be a cost center (not a group)',
      title: 'the job title; must not be empty',
      staff_type_code:
        "the staff type; must be a staff type code. Without a staff types dataset, Planlayer's own: EMP (employee), APP (apprentice), TMP (temporary, agency), FRL (freelancer); map HR's employee groups to them with a CASE",
      staff_category_code: 'the staff category; must be delivered by the staff categories dataset',
      person_name: "the person's name, shown to those allowed to see positions",
      entry_date: 'first day of employment',
      leave_date: 'last day of employment; empty = open-ended; not before entry_date',
      contract_percent: 'the contract as a percentage of full time: 0 < value ≤ 100, at most 2 decimals; required for internal staff types',
      monthly_salary:
        'monthly gross salary in the group currency, at most 2 decimals; read only while "Salaries from the source" is on, otherwise HR uploads salaries',
    },
    notes: [
      'People who left before the planning year can be left out.',
      'Salaries are sensitive: map monthly_salary only when the source role may read them and the admin wants them synced.',
    ],
    example: `SELECT e.pernr::text   AS code,
       e.kostl::text   AS cost_center_code,
       e.job_title     AS title,
       e.persg::text   AS staff_type_code,
       e.job_family::text AS staff_category_code,
       e.full_name     AS person_name,
       e.entry_date, e.exit_date AS leave_date,
       ROUND(e.capacity_pct, 2) AS contract_percent
FROM hr.employee e
WHERE e.exit_date IS NULL OR e.exit_date >= date_trunc('year', current_date)`,
  },
  workforce_actuals: {
    title: 'Workforce actuals',
    why: 'Workforce planning: actual headcount and FTE at month end, shown next to the plan, and the closed months of a forecast.',
    grain:
      "One row per month × cost center × staff type × staff category, as at the month's last day. Several rows per cell (e.g. one per person) are added up by Planlayer.",
    fields: {
      period: 'the month: any day in it counts as the month',
      cost_center_code: 'the cost center; must be a cost center (not a group)',
      staff_type_code: 'the staff type, the same codes as in the staff list (EMP, APP, TMP, FRL without a staff types dataset)',
      staff_category_code: 'the staff category, the same codes as in the staff list',
      headcount: 'heads at month end, not negative',
      fte: 'full-time equivalents at month end (contract % / 100, summed), not negative; empty where unknown',
    },
    notes: [
      'A person counts in a month when employed on its last day: entry on 15 March counts from March, leaving on 31 March still counts in March, leaving on 15 March does not.',
      'Do not filter years: Planlayer filters on the period column itself.',
    ],
    example: `SELECT m.month_end AS period,
       e.kostl::text AS cost_center_code, e.persg::text AS staff_type_code,
       e.job_family::text AS staff_category_code,
       count(*) AS headcount, ROUND(SUM(e.capacity_pct) / 100, 2) AS fte
FROM hr.employee_history e
JOIN hr.month_ends m ON m.month_end BETWEEN e.valid_from AND e.valid_to
GROUP BY 1, 2, 3, 4`,
  },
  business_lines: {
    title: 'Business lines',
    why: 'Sales planning: the lines a sales plan is made of when it plans by business line, such as order types (new machines, spare parts, field service) or product lines. The hierarchy gives the subtotals on the sales sheet.',
    grain: 'One row per business line that sales and order intake are booked on. With a parent column, also one row per group node.',
    fields: {
      code: `the business line's code, exactly as the sales actuals name it (${CODE})`,
      name: 'display name',
      is_group:
        'true for group nodes, false for business lines. Leave unmapped and Planlayer treats a row as a group when another row names it as parent',
      sort_order: 'order among siblings (the line order on the sheet); unmapped, the order of the rows',
    },
    example: `SELECT t.order_type::text AS code, t.description AS name,
       t.parent_type::text AS parent_code
FROM erp.order_type t`,
  },
  customers: {
    title: 'Customers',
    why: 'Sales planning: the customers a sales plan names one by one. Country, sales rep and segment are shown and filtered on the sales sheet, and published with the customers.',
    grain: 'One row per customer.',
    fields: {
      code: `the customer's number, exactly as the sales actuals name it (${CODE})`,
      name: 'display name',
      country_code: 'the country the customer is in; must be a country of the countries dataset (not a group)',
      sales_rep: 'the sales rep who looks after the customer, as a name',
      segment: 'the industry or customer group, as a name',
    },
    example: `SELECT k.customer_no::text AS code, k.name, k.country::text AS country_code,
       r.full_name AS sales_rep, k.industry AS segment
FROM erp.customer k
LEFT JOIN crm.sales_rep r ON r.rep_id = k.rep_id`,
  },
  products: {
    title: 'Products',
    why: 'Sales planning: the lines a sales plan is made of when it plans by product, with quantities and prices. The hierarchy (product lines, groups) gives the levels a round plans at.',
    grain: 'One row per product (SKU) that sales are booked on. With a parent column, also one row per group node.',
    fields: {
      code: `the product's number, exactly as the sales actuals name it (${CODE})`,
      name: 'display name',
      is_group:
        'true for group nodes, false for products. Leave unmapped and Planlayer treats a row as a group when another row names it as parent',
      sort_order: 'order among siblings; unmapped, the order of the rows',
    },
    example: `SELECT m.material_no::text AS code, m.description AS name,
       m.product_group::text AS parent_code, false AS is_group
FROM erp.material m
UNION ALL
SELECT g.group_code::text, g.group_name, g.product_line::text, true
FROM erp.product_group g`,
  },
  countries: {
    title: 'Countries',
    why: 'Sales planning: the countries sales are booked in, and the regions above them. A round can plan by country, and customers name their country.',
    grain: 'One row per country. With a parent column, also one row per region.',
    fields: {
      code: `the country's code, exactly as the sales actuals and customers name it (${CODE})`,
      name: 'display name',
      is_group:
        'true for regions, false for countries. Leave unmapped and Planlayer treats a row as a group when another row names it as parent',
      sort_order: 'order among siblings; unmapped, the order of the rows',
    },
    example: `SELECT c.iso_code::text AS code, c.name, c.region::text AS parent_code
FROM erp.country c`,
  },
  sales_actuals: {
    title: 'Sales actuals',
    why: 'Sales planning: actual sales and order intake per entity, shown next to the plan, as the reference for spreading year totals, and in the closed months of a forecast.',
    grain:
      'One row per month × entity × figure × the codes the source has (business line, customer, product, country). Several rows per cell (e.g. one per invoice line) are added up by Planlayer.',
    fields: {
      period: 'the month: any day in it counts as the month. Sales by invoice date, order intake by order date',
      entity_code: 'the entity that sold or took the order; must be an entity',
      figure: "'sales' for invoiced sales, 'order_intake' for orders received",
      amount: 'net amount in group currency, natural sign: sales and orders positive, returns and credit notes negative',
      quantity: 'units sold or ordered; empty where the row has none (e.g. service without a product)',
      business_line_code: 'the business line; must be a business line (not a group); empty where unknown',
      customer_code: 'the customer; must be a customer; empty where unknown',
      product_code: 'the product; must be a product (not a group); empty for sales without a product',
      country_code: 'the country sold to; must be a country (not a region); empty where unknown',
    },
    notes: [
      'Sales and order intake come in one query, told apart by figure: UNION ALL the invoice lines and the order lines.',
      'Do not filter years: Planlayer filters on the period column itself.',
    ],
    example: `SELECT date_trunc('month', i.invoice_date)::date AS period, i.company::text AS entity_code,
       'sales' AS figure, i.net_amount_eur AS amount, i.quantity,
       i.order_type::text AS business_line_code, i.customer_no::text AS customer_code,
       i.material_no::text AS product_code, i.country::text AS country_code
FROM erp.invoice_line i
UNION ALL
SELECT date_trunc('month', o.order_date)::date, o.company::text, 'order_intake',
       o.net_amount_eur, o.quantity, o.order_type::text, o.customer_no::text,
       o.material_no::text, o.country::text
FROM erp.order_line o`,
  },
}

// Sample trees for the two hierarchy forms, in each dataset's own terms.
const TREES: Partial<Record<Dataset, { parent: string; levels: string }>> = {
  cost_centers: {
    parent: `    code   name            parent_code   is_group
    1000   Operations      NULL          true
    1100   Production      1000          true
    1110   Assembly        1100          false
    1120   Paint shop      1100          false
    2000   Administration  NULL          true
    2010   Finance         2000          false`,
    levels: `    code   name        l1_code  l1_name         l2_code  l2_name
    1110   Assembly    1000     Operations      1100     Production
    1120   Paint shop  1000     Operations      1100     Production
    2010   Finance     2000     Administration  NULL     NULL`,
  },
  accounts: {
    parent: `    code   name               parent_code   is_group
    G6     Personnel costs    NULL          true
    G60    Salaries           G6            true
    6000   Salaries staff     G60           false
    6010   Bonuses            G60           false
    G7     Other costs        NULL          true
    7100   Rent               G7            false`,
    levels: `    code   name            l1_code  l1_name          l2_code  l2_name
    6000   Salaries staff  G6       Personnel costs  G60      Salaries
    6010   Bonuses         G6       Personnel costs  G60      Salaries
    7100   Rent            G7       Other costs      NULL     NULL`,
  },
}

function hierarchy(dataset: Dataset): string {
  const t = TREES[dataset]
  return `## Hierarchy

The hierarchy takes one of three forms. Choose the one the source has.

**Parent column.** One extra column names each row's parent code; top-level rows have NULL. Group nodes are rows of their own, with code and name, so the query usually is the members UNION ALL the groups. A row is a group when is_group says so, or, with is_group unmapped, when another row names it as parent. Any depth works.

${t?.parent ?? ''}

**Level columns.** One row per member only, with a code and a name column for each level from the top down, as in flattened ERP exports. Planlayer builds the group nodes from the distinct level values. An empty level is skipped, so ragged trees work (a member may sit under level 1 directly).

${t?.levels ?? ''}

**None.** Without a hierarchy in the source, deliver a flat list: one row per member, no parent or level columns. All members sit at the top level; the controller builds groups in Planlayer and moves members under them, and those moves survive later syncs. Totals roll up and approvers are assigned along the groups, so prefer a hierarchy where the source has one.

In every form codes are unique across members and groups, every parent must itself be delivered, and there are no cycles. Planlayer refuses a sync otherwise.`
}

function fieldTable(info: DatasetInfo, guide: Guide): string {
  const rows = info.fields.map((f) => `| ${f.name} | ${f.type} | ${f.required ? 'yes' : 'no'} | ${guide.fields[f.name] ?? ''} |`)
  return ['| Column | Type | Required | Holds |', '|---|---|---|---|', ...rows].join('\n')
}

function sourceText(source: S.SourceStatusOut | null): string {
  if (!source?.ok) return 'A PostgreSQL database. Ask me for the connection.'
  const readable = (source.schemas ?? []).filter((s) => !s.destination && s.relations > 0)
  const schemas = readable.length ? readable.map((s) => `${s.name} (${s.relations})`).join(', ') : 'none listed'
  return `${source.server ?? 'PostgreSQL'}, database \`${source.database}\`, read as role \`${source.user}\`. Schemas with tables or views this role may read, and how many: ${schemas}.`
}

/** The prompt for an agent that writes this dataset's query, with the query typed so far. */
export function sourcePrompt(info: DatasetInfo, source: S.SourceStatusOut | null, query: string): string {
  const g = GUIDES[info.dataset]
  const notes = [
    ...(g.notes ?? []),
    ...(info.window
      ? [`A sync reads fiscal years ${info.window.first} to ${info.window.last} by default; other years are chosen when syncing.`]
      : []),
  ]
  const parts = [
    `Help me write the SQL query that feeds the dataset "${g.title}" (\`${info.dataset}\`) into Planlayer, against our source database. Explore the source with me, write the query, test it, and give me the final query.`,
    `## About Planlayer

Planlayer is a self-hosted web app for corporate budgeting and forecasting. Controllers run planning rounds (budget, forecasts); cost center owners plan in an Excel-like grid per account and month; approvers review the totals up the hierarchy; results are published to tables for BI. Planlayer reads its master data and actuals from the company's own database: one read-only SQL query per dataset, whose result columns the admin maps to the dataset's fields. A sync previews what changes and then writes it into Planlayer.`,
    `## The dataset: ${g.title}

${g.why}

**Grain:** ${g.grain}`,
    `## Columns

${fieldTable(info, g)}

Name each result column after its field (code, name, …): the mapping is then obvious. Leave out optional columns the source does not have; do not fill them with constants.`,
    ...(info.has_hierarchy ? [hierarchy(info.dataset)] : []),
    ...(notes.length ? [`## Points to watch\n\n${notes.map((n) => `- ${n}`).join('\n')}`] : []),
    `## Example

The tables are made up; it shows the shape of the result.

\`\`\`sql
${g.example}
\`\`\``,
    `## Rules for the query

- PostgreSQL. One SELECT statement (WITH … SELECT works); no semicolon inside, no temporary tables, no writes. Planlayer runs it read-only as \`SELECT … FROM (query) AS src\`, with a statement timeout.
- Types must fit: a value that does not cast to the column's type is an error, not rounded. Dates as date (or a timestamp, or ISO text); decimals with no more decimals than allowed; true/false as boolean.
- Codes are compared exactly: trim them, keep leading zeros, and use the same code format in every dataset (the codes in actuals must be the codes the master data delivers).
- Zero and empty differ: deliver NULL where a value is unknown, not 0.`,
    `## Our source

${sourceText(source)}`,
    ...(query.trim() ? [`## The query so far\n\n\`\`\`sql\n${query.trim()}\n\`\`\``] : []),
    `## How to go about it

1. Find the tables that hold this data (information_schema, comments, sample rows). Where several candidates fit, show me and ask.
2. Write the query and run it. Check the grain with a query that counts duplicates on it, check required columns are never NULL, and check the codes against the other datasets.
3. Give me the final query, and for each field the column that holds it. I paste the query into Planlayer (Master data › Sources › ${g.title}), choose the columns and run the preview there.`,
  ]
  return parts.join('\n\n')
}
