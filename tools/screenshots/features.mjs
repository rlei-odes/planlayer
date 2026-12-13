// Screenshots of the features, cropped to the part that shows each, for the presentation
// (docs_local/presentation/features.md names what each shows and for whom).
// Usage: node features.mjs [base URL]   (default http://localhost:5173)
// Only the names given in SHOTS (comma-separated) are taken, e.g. SHOTS=gridnote,approval.
//
// Each feature opens a page as a given user, in a given round and cost center, brings it into the
// state shown (a dialog open, rows typed into a gridnote, a preview run) without saving anything,
// and saves the part of the page that `crop` names into out/features/<name>.png, at twice the pixel
// density so it stays sharp on a slide. Light, unless the feature names a scheme. They need the
// development data, as the website's screenshots do (README.md).

import { mkdir } from 'node:fs/promises'
import { chromium } from 'playwright'

const [base = 'http://localhost:5173'] = process.argv.slice(2).filter((a) => !a.startsWith('--'))
const out = new URL('./out/features/', import.meta.url).pathname
const only = process.env.SHOTS?.split(',')

const CONTROLLER = 'controller@nordwerk.example'
const ADMIN = 'admin@nordwerk.example'
const OWNER = 'anna.keller@nordwerk.example' // plans DE1010 Machining and DE1020 Quality Assurance
const HR = 'hr@nordwerk.example'
const CFO = 'cfo@nordwerk.example' // approver at the root, so of every cost center
const SALES = 'felix.wagner@nordwerk.example' // plans DE, CH and PL; DE is still in progress

// The sales sheet of an entity, picked in the title: the sheet opens on the first entity.
const salesOf = async (page, code) => {
  await page.getByRole('combobox', { name: 'Entity' }).click()
  await page.getByRole('option', { name: new RegExp(`^${code} `) }).click()
}

// The number format every screenshot shows, whatever the user chose: each user's own choice is
// set for the shot and put back afterwards.
const NUMBER_FORMAT = { separators: 'comma_dot', decimals: false, scale: 'full', units: true }

// Margin around the cropped part, in CSS pixels.
const PAD = 12

// A tab, or the button of a segmented control, by its name (a RegExp where the name ends in a count).
const tab = (page, name) =>
  page.locator('main').getByRole('tab', { name, exact: true }).or(page.locator('main').getByRole('button', { name, exact: true })).first().click()
const step = (page, label) => page.locator(`.sg-step[title^="${label}"]`).click()
const card = (page, heading) => page.locator('.su-card', { has: page.getByRole('heading', { name: heading }) }).first()
const head = (page) => page.locator('.pg-head')
const dialog = (page) => page.locator('[role=dialog]').first()

// The grid renders only the rows in view: scroll it until `row` is among them.
async function scrollTo(page, row) {
  const grid = page.locator('revogr-scroll-virtual.vertical')
  for (let i = 0; i < 20 && !(await row.count()); i++) {
    await grid.evaluate((e) => { e.scrollTop += 300 })
    await page.waitForTimeout(200)
  }
}

// One entry per feature: the user, the page's route in App.tsx (the hash), the round and cost
// center it opens with, the viewport height where the part shown is taller than 900, `prepare`
// for the state shown and `crop`, the element or elements whose bounding box is saved; `pad` and
// `maxHeight` adjust the box (dialogs without margin, so the backdrop doesn't show).
const features = [
  // Cost center planning
  {
    name: 'planning',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1010',
    crop: (page) => page.locator('main'),
  },
  {
    name: 'planning-spread',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1010',
    prepare: (page) => page.locator('.pl-spread').nth(2).click(),
    crop: (page) => [page.locator('.pl-spread').nth(2), page.getByRole('listbox')],
  },
  {
    name: 'submit',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1010',
    crop: (page) => head(page),
  },
  {
    name: 'home',
    user: OWNER,
    page: 'home',
    height: 1100,
    crop: (page) => page.locator('main'),
  },
  {
    name: 'notes',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1010',
    // Her task from the CFO on 6300. The seeded notes give her none: `node shots.mjs --website`
    // writes it when missing (the `notes` highlight).
    prepare: async (page) => {
      const task = page.locator('.pl-mark.note.task').first()
      await scrollTo(page, task)
      await task.click()
    },
    crop: (page) => page.locator('.nt-panel'),
    maxHeight: 440,
  },
  {
    name: 'gridnote',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1010',
    // Typed, not saved: the gridnote stays a draft until Save gridnote.
    prepare: async (page) => {
      await page.locator('.pl-mark.note.empty').first().click()
      await page.getByRole('button', { name: '+ Gridnote' }).click()
      const rows = [
        ['Shift allowance, 3 shifts', '18000'],
        ['Overtime, peak months', '6400'],
        ['Summer temps, 2 × 3 months', '9500'],
        ['Training courses', '3200'],
      ]
      for (const [i, [what, amount]] of rows.entries()) {
        await page.getByPlaceholder('What').nth(i).fill(what)
        const field = page.getByPlaceholder('0.00').nth(i)
        await field.fill(amount)
        if (i < rows.length - 1) await field.press('Enter')
      }
    },
    crop: (page) => page.locator('.nt-panel'),
    maxHeight: 560,
  },
  {
    name: 'item-lists',
    user: OWNER,
    page: 'lists',
    prepare: (page) => page.locator('.il-row', { hasText: 'DE1010' }).filter({ hasText: '6300' }).click(),
    crop: (page) => dialog(page),
    pad: 0,
  },
  // Modules that feed the plan
  {
    name: 'capacity',
    user: OWNER,
    page: 'capacity',
    round: 'B2027',
    unit: 'DE1010',
    crop: (page) => page.locator('main'),
    maxHeight: 420,
  },
  {
    name: 'capacity-workforce',
    user: CONTROLLER,
    page: 'capacity',
    round: 'B2027',
    // PL1030 takes its hours from its positions: only such a cost center has the Workforce tab.
    unit: 'PL1030',
    prepare: (page) => tab(page, 'Workforce'),
    crop: (page) => card(page, 'Positions'),
  },
  {
    name: 'workforce',
    user: OWNER,
    page: 'workforce',
    round: 'B2027',
    unit: 'DE1010',
    height: 1300,
    crop: (page) => page.locator('main'),
  },
  {
    name: 'workforce-transfer',
    user: OWNER,
    page: 'workforce',
    round: 'B2027',
    unit: 'DE1010',
    prepare: async (page) => {
      await page.getByRole('button', { name: 'Transfer', exact: true }).first().click()
      // To the first cost center offered, during the year, from July.
      await dialog(page).getByRole('button', { name: 'To cost center' }).click()
      await page.getByRole('option').first().click()
      await dialog(page).getByRole('radiogroup', { name: 'Kind of transfer' }).getByRole('radio').nth(1).click()
      await dialog(page).getByRole('radiogroup', { name: 'Month of the transfer' }).getByRole('radio').nth(6).click()
    },
    crop: (page) => dialog(page),
    pad: 0,
  },
  {
    name: 'personnel',
    user: HR,
    page: 'personnel',
    round: 'B2027',
    unit: 'DE1010',
    height: 1200,
    prepare: (page) => page.locator('tr', { hasText: 'Ben Carter' }).getByRole('button', { name: /^(Edit|View)$/ }).click(),
    crop: (page) => dialog(page),
    pad: 0,
  },
  {
    name: 'pay-rules',
    user: HR,
    page: 'personnel',
    round: 'B2027',
    unit: 'DE1010',
    height: 1200,
    prepare: (page) => tab(page, 'Rules'),
    crop: (page) => card(page, /^Rules/),
  },
  {
    name: 'pay-access',
    user: HR,
    page: 'personnel',
    round: 'B2027',
    unit: 'DE1010',
    prepare: (page) => tab(page, 'Access control'),
    crop: (page) => page.locator('main'),
    maxHeight: 520,
  },
  {
    name: 'investments',
    user: CONTROLLER,
    page: 'capex',
    round: 'B2027',
    // The first project holds lines added in walkthroughs: it is closed, and the open project below
    // it selected, which shows the bar for confirming several at once.
    prepare: async (page) => {
      await page.locator('.cx-toggle').first().click()
      await page.getByRole('button', { name: 'Select ERP upgrade' }).click()
    },
    crop: (page) => page.locator('main'),
  },
  {
    name: 'investments-cash-out',
    user: CONTROLLER,
    page: 'capex',
    round: 'B2027',
    prepare: (page) => page.locator('button.cx-cash.full').first().click(), // a project's is a span
    crop: (page) => dialog(page),
    pad: 0,
  },
  {
    name: 'investments-overview',
    user: CONTROLLER,
    page: 'capex',
    round: 'B2027',
    height: 1000,
    prepare: (page) => tab(page, 'Overview'),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'forwarding',
    user: CONTROLLER,
    page: 'forwarding',
    round: 'B2027',
    height: 1100,
    // One forwarding open: its method and its receivers. Closed without saving.
    prepare: (page) => page.locator('main tbody tr').first().click(),
    crop: (page) => dialog(page),
    pad: 0,
  },
  // Sales planning
  {
    name: 'sales',
    user: SALES,
    page: 'sales',
    round: 'B2027',
    prepare: (page) => salesOf(page, 'DE'),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'sales-setup',
    user: CONTROLLER,
    page: 'setup',
    round: 'B2027',
    height: 1100,
    prepare: (page) => step(page, 'Sales'),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'sales-responsibilities',
    user: CONTROLLER,
    page: 'responsibilities',
    prepare: (page) => tab(page, 'Sales'),
    crop: (page) => page.locator('main'),
    maxHeight: 460, // one row per entity: the table ends well above the page
  },
  {
    name: 'sales-status',
    user: CONTROLLER,
    page: 'status',
    round: 'B2027',
    width: 1600,
    prepare: (page) => page.getByRole('group', { name: 'Module' }).getByRole('button', { name: 'Sales' }).click(),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'sales-overview',
    user: CONTROLLER,
    page: 'overview',
    round: 'B2027',
    // The first line picked: its entities open beside the table.
    prepare: async (page) => {
      await page.getByRole('group', { name: 'Module' }).getByRole('button', { name: 'Sales' }).click()
      await page.locator('.rv-table .tbl-open').first().click()
    },
    crop: (page) => [page.locator('main'), page.locator('.rv-panel')],
  },
  // Running a planning round
  {
    name: 'new-round',
    user: CONTROLLER,
    page: 'setup',
    round: 'B2027',
    prepare: (page) => page.getByRole('button', { name: 'New round' }).click(), // the form only
    crop: (page) => page.locator('main .su-card').first(),
  },
  {
    name: 'setup-forms',
    user: CONTROLLER,
    page: 'setup',
    round: 'B2027',
    height: 1100,
    prepare: (page) => step(page, 'Cost center planning'),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'setup-account-sets',
    user: CONTROLLER,
    page: 'setup',
    round: 'B2027',
    prepare: async (page) => {
      await step(page, 'Cost center planning')
      await tab(page, 'Account sets')
    },
    crop: (page) => page.locator('main'),
  },
  {
    name: 'setup-workforce',
    user: CONTROLLER,
    page: 'setup',
    round: 'B2027',
    height: 1100,
    prepare: (page) => step(page, 'Workforce'),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'responsibilities',
    user: CONTROLLER,
    page: 'responsibilities',
    crop: (page) => page.locator('main'),
  },
  {
    name: 'status',
    user: CONTROLLER,
    page: 'status',
    round: 'B2027',
    width: 1600, // at 1440 the table's last column (the row actions) scrolls out of its card
    crop: (page) => page.locator('main'),
  },
  {
    name: 'approval',
    user: CFO,
    page: 'status',
    round: 'B2027',
    width: 1600,
    prepare: (page) => tab(page, /^Waiting for me/), // the name ends in its count
    crop: (page) => page.locator('main'),
  },
  {
    name: 'overview',
    user: CONTROLLER,
    page: 'overview',
    round: 'B2027',
    // The deviation of the first line picked: its cost centers open beside the table.
    prepare: (page) => page.locator('.rv-dev').nth(1).click(), // the first is the group's total
    crop: (page) => [page.locator('main'), page.locator('.rv-panel')],
  },
  {
    name: 'deviations',
    user: CONTROLLER,
    page: 'deviations',
    round: 'B2027',
    crop: (page) => page.locator('main'),
  },
  {
    name: 'change-log',
    user: CONTROLLER,
    page: 'log',
    round: 'B2027',
    // The latest entry open, with the lines it changed.
    prepare: (page) => page.locator('.cl-row').first().click(),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'publish',
    user: CONTROLLER,
    page: 'publish',
    round: 'B2027',
    prepare: (page) => page.getByRole('button', { name: 'Preview publish' }).click(),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'checks',
    user: CONTROLLER,
    page: 'checks',
    crop: (page) => page.locator('main'),
  },
  // Running the installation
  {
    name: 'master-data',
    user: CONTROLLER,
    page: 'masterdata',
    crop: (page) => page.locator('main'),
  },
  {
    name: 'sync',
    user: CONTROLLER,
    page: 'masterdata',
    // The preview reads the source and changes nothing.
    prepare: async (page) => {
      await tab(page, 'Sync')
      await page.getByRole('button', { name: 'Preview sync' }).click()
      await page.getByText('Sync preview').waitFor({ timeout: 120_000 })
    },
    crop: (page) => [page.locator('main .su-card').first(), page.locator('main .su-card').last()],
  },
  {
    name: 'sources',
    user: ADMIN,
    page: 'masterdata',
    height: 1100,
    prepare: async (page) => {
      await tab(page, 'Sources')
      await page.locator('.md-dataset-head', { hasText: 'Cost centers' }).click()
    },
    crop: (page) => page.locator('.md-dataset', { hasText: 'Cost centers' }).first(),
  },
  {
    name: 'users',
    user: ADMIN,
    page: 'users',
    crop: (page) => page.locator('main'),
  },
  {
    name: 'login',
    user: ADMIN,
    page: 'settings',
    height: 1400, // the bar for the unsaved choice stays below the settings
    // OpenID Connect chosen, not saved: its settings show.
    prepare: async (page) => {
      await tab(page, 'Login')
      await page.getByRole('button', { name: 'OpenID Connect', exact: true }).click()
    },
    crop: (page) => page.locator('main .su-card').first(),
  },
  {
    name: 'connections',
    user: ADMIN,
    page: 'settings',
    prepare: (page) => tab(page, 'Connections'),
    crop: (page) => page.locator('main'),
  },
  {
    name: 'schedules',
    user: ADMIN,
    page: 'settings',
    height: 1000,
    prepare: (page) => tab(page, 'Schedules'),
    crop: (page) => page.locator('main'),
  },
  // For everyone
  {
    name: 'number-format',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1010',
    prepare: (page) => page.locator('.tb-user button').first().click(),
    crop: (page) => [page.locator('.tb-user'), page.locator('.nf-pop')],
  },
  {
    name: 'dark-mode',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1020',
    scheme: 'dark',
    crop: (page) => page.locator('main'),
  },
]

// The bounding box of the elements, with a margin (`pad`), within the viewport and no taller than
// `maxHeight`: a panel or grid that fills the page height ends where its content does.
async function box(page, crop, { pad = PAD, maxHeight = Infinity } = {}) {
  const boxes = []
  for (const el of [crop].flat()) {
    const b = await el.boundingBox()
    if (!b) throw new Error(`Nothing to crop: ${el} is not visible`)
    boxes.push(b)
  }
  const { width, height } = page.viewportSize()
  const x = Math.max(0, Math.min(...boxes.map((b) => b.x)) - pad)
  const y = Math.max(0, Math.min(...boxes.map((b) => b.y)) - pad)
  const right = Math.min(width, Math.max(...boxes.map((b) => b.x + b.width)) + pad)
  const bottom = Math.min(height, y + maxHeight, Math.max(...boxes.map((b) => b.y + b.height)) + pad)
  return { x, y, width: right - x, height: bottom - y }
}

await mkdir(out, { recursive: true })
const browser = await chromium.launch()
try {
  for (const shot of features.filter((s) => !only || only.includes(s.name))) {
    const context = await browser.newContext({
      viewport: { width: shot.width ?? 1440, height: shot.height ?? 900 },
      deviceScaleFactor: 2,
      colorScheme: shot.scheme ?? 'light',
    })
    const res = await context.request.post(`${base}/api/auth/demo-login`, { data: { login: shot.user } })
    if (!res.ok()) throw new Error(`Dev login as ${shot.user} failed: ${res.status()}`)
    const own = (await (await context.request.get(`${base}/api/me`)).json()).number_own
    const setFormat = async (data) => {
      const r = await context.request.put(`${base}/api/me/number-format`, { data })
      if (!r.ok()) throw new Error(`Setting the number format of ${shot.user} failed: ${r.status()}`)
    }
    await setFormat(NUMBER_FORMAT)
    try {
      await context.addInitScript(([round, unit]) => {
        localStorage.setItem('planlayer.sidebar', 'collapsed') // the crops show the page, not the menu
        if (round) localStorage.setItem('planlayer.round', round)
        if (unit) localStorage.setItem('planlayer.costCenter', unit)
      }, [shot.round, shot.unit])
      const page = await context.newPage()
      await page.goto(`${base}/#${shot.page}`)
      await page.waitForLoadState('networkidle')
      await page.waitForTimeout(500) // the grids lay out after their data arrives
      if (shot.prepare) {
        await shot.prepare(page)
        await page.waitForLoadState('networkidle')
        await page.waitForTimeout(500)
      }
      await page.screenshot({ path: `${out}${shot.name}.png`, clip: await box(page, shot.crop(page), shot) })
      console.log(`${shot.name}.png`)
    } finally {
      await setFormat(own)
      await context.close()
    }
  }
} finally {
  await browser.close()
}
