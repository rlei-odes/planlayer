// Screenshots of the main pages, logged in through the demo login (PLANLAYER_DEMO).
// Usage: node shots.mjs [--website] [base URL] [width]   (default http://localhost:5173, 1440 wide)
// Only the names given in SHOTS (comma-separated) are taken, e.g. SHOTS=capex,status.
//
// Without --website: one light screenshot per page in out/, for reviews. With --website: the
// website's highlights, each as a pair in out/website/, <name>-light.png and <name>-dark.png, for
// the website to show the one matching its visitor's colour scheme. The browser states the scheme;
// the app follows it, as it does for a user who hasn't chosen a theme.

import { mkdir } from 'node:fs/promises'
import { chromium, request } from 'playwright'

const args = process.argv.slice(2)
const website = args.includes('--website')
const [base = 'http://localhost:5173', width = '1440'] = args.filter((a) => !a.startsWith('--'))
const out = new URL(website ? './out/website/' : './out/', import.meta.url).pathname
const viewport = { width: Number(width), height: 900 }
const schemes = website ? ['light', 'dark'] : ['light']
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

// One entry per screenshot: the user who sees the page, its route in App.tsx (the hash) and,
// for pages that work on a round, the round to show (stored the way the app remembers it).
const shots = [
  { name: 'home', user: CONTROLLER, page: 'home' },
  { name: 'capacity', user: CONTROLLER, page: 'capacity', round: 'B2027' },
  { name: 'workforce', user: CONTROLLER, page: 'workforce', round: 'B2027' },
  { name: 'personnel', user: CONTROLLER, page: 'personnel', round: 'B2027' },
  { name: 'planning', user: CONTROLLER, page: 'planning', round: 'B2027' },
  { name: 'capex', user: CONTROLLER, page: 'capex', round: 'B2027' },
  { name: 'goals', user: CONTROLLER, page: 'goals', round: 'B2027' },
  { name: 'sales', user: CONTROLLER, page: 'sales', round: 'B2027', prepare: (page) => salesOf(page, 'DE') },
  { name: 'status', user: CONTROLLER, page: 'status', round: 'B2027' },
  { name: 'lists', user: CONTROLLER, page: 'lists' },
  { name: 'setup', user: CONTROLLER, page: 'setup', round: 'B2027' },
  { name: 'forwarding', user: CONTROLLER, page: 'forwarding', round: 'B2027' },
  { name: 'publish', user: CONTROLLER, page: 'publish', round: 'B2027' },
  { name: 'masterdata', user: CONTROLLER, page: 'masterdata' },
  { name: 'responsibilities', user: CONTROLLER, page: 'responsibilities' },
  { name: 'users', user: ADMIN, page: 'users' },
  { name: 'settings', user: ADMIN, page: 'settings' },
]

// The website's highlights (docs_local/website/copy.md), on the development data (seed-dev-plans,
// seed-dev-notes, seed-dev-capex, seed-dev-workforce, seed-dev-item-lists, seed-dev-goals). `unit` is the cost center the page opens
// with; `prepare` brings the page into the state shown, without saving anything.
const highlights = [
  { name: 'home', user: CONTROLLER, page: 'home' },
  {
    name: 'planning',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1020',
    // Scrolled to the end of the sheet.
    prepare: (page) => page.locator('revogr-scroll-virtual.vertical').evaluate((e) => { e.scrollTop = e.scrollHeight }),
  },
  // Her own lists, the controller's shared with her cost center, Luca Meier's where she is deputy;
  // one of hers open over them.
  {
    name: 'item-lists',
    user: OWNER,
    page: 'lists',
    prepare: (page) => page.locator('.il-row', { hasText: 'DE1010' }).filter({ hasText: '6300' }).click(),
  },
  // Her task from the CFO, open. The seeded notes give her none: `ensure` writes it when missing.
  {
    name: 'notes',
    user: OWNER,
    page: 'planning',
    round: 'B2027',
    unit: 'DE1010',
    ensure: () => ensureTask(CFO, OWNER, 'B2027', 'DE1010', '6300', '@Anna Keller can you check that?'),
    // The grid renders only the rows in view: scroll down until the task's line is among them,
    // then on until it stands mid-grid rather than on its bottom edge.
    prepare: async (page) => {
      const task = page.locator('.pl-mark.note.task').first()
      const rows = page.locator('revogr-scroll-virtual.vertical')
      const scroll = async (by) => {
        await rows.evaluate((e, by) => { e.scrollTop += by }, by)
        await page.waitForTimeout(200)
      }
      for (let i = 0; i < 20 && !(await task.count()); i++) await scroll(300)
      await scroll(200)
      await task.click()
    },
  },
  {
    name: 'setup',
    user: CONTROLLER,
    page: 'setup',
    round: 'B2027',
    prepare: (page) => page.locator('.sg-step[title^="Cost center planning"]').click(),
  },
  // Wider: at 1440 the table's last column (the row actions) scrolls out of its card.
  { name: 'status', user: CONTROLLER, page: 'status', round: 'B2027', width: 1600 },
  {
    name: 'investments',
    user: CONTROLLER,
    page: 'capex',
    round: 'B2027',
    // The first project, Hall 4 extension, is closed for room, and ERP upgrade, still open,
    // selected, which shows the bar for confirming several at once.
    prepare: async (page) => {
      await page.locator('.cx-toggle').first().click()
      await page.getByRole('checkbox', { name: 'Select ERP upgrade' }).click()
    },
  },
  {
    name: 'investments-overview',
    user: CONTROLLER,
    page: 'capex',
    round: 'B2027',
    prepare: (page) => page.getByRole('tab', { name: 'Overview' }).click(),
  },
  { name: 'sales', user: SALES, page: 'sales', round: 'B2027', prepare: (page) => salesOf(page, 'DE') },
  // Initiatives, then each entity's goals with its cost centers' goals beneath (seed-dev-goals).
  { name: 'goals', user: CONTROLLER, page: 'goals', round: 'B2027' },
  // An initiative picked: what serves it, the entities with nothing for it folded.
  {
    name: 'goals-focus',
    user: CONTROLLER,
    page: 'goals',
    round: 'B2027',
    prepare: (page) => page.getByRole('button', { name: /^Initiative NA / }).click(),
  },
  { name: 'capacity', user: CONTROLLER, page: 'capacity', round: 'B2027', unit: 'DE1010' },
  { name: 'workforce', user: CONTROLLER, page: 'workforce', round: 'B2027', unit: 'DE1010' },
  {
    name: 'personnel',
    user: HR,
    page: 'personnel',
    round: 'B2027',
    unit: 'DE1010',
    // One employee's pay open: salary, extras and the costs they make, month by month.
    prepare: (page) => page.locator('tr', { hasText: 'Ben Carter' }).getByRole('button', { name: /^(Edit|View)$/ }).click(),
  },
  {
    name: 'publish',
    user: CONTROLLER,
    page: 'publish',
    round: 'B2027',
    prepare: (page) => page.getByRole('button', { name: 'Preview publish' }).click(),
  },
]

// An open note thread on a cost sheet line, written by `author` and assigned to `assignee`, unless
// one with the same text is open there already. The development data keeps it, as walkthroughs do.
async function ensureTask(author, assignee, round, costCenter, account, body) {
  const api = await request.newContext({ baseURL: base })
  try {
    const res = await api.post('/api/auth/demo-login', { data: { login: author } })
    if (!res.ok()) throw new Error(`Dev login as ${author} failed: ${res.status()}`)
    const line = { module: 'cost_center', cost_center: costCenter, account }
    const got = await api.get(`/api/notes/line?${new URLSearchParams({ version: round, ...line })}`)
    if (!got.ok()) throw new Error(`Reading the notes on ${costCenter} ${account} failed: ${got.status()}`)
    const open = (await got.json()).threads.some(
      (t) => !t.resolved_at && t.assignee?.login === assignee && t.notes[0]?.body === body,
    )
    if (open) return
    const made = await api.post('/api/notes/threads', {
      data: { version: round, line, body, mentions: [assignee], assign: assignee },
    })
    if (!made.ok()) throw new Error(`Writing the note on ${costCenter} ${account} failed: ${made.status()} ${await made.text()}`)
    console.log(`note written on ${costCenter} ${account} in ${round}`)
  } finally {
    await api.dispose()
  }
}

await mkdir(out, { recursive: true })
const browser = await chromium.launch()
try {
  for (const shot of (website ? highlights : shots).filter((s) => !only || only.includes(s.name))) {
    await shot.ensure?.()
    for (const colorScheme of schemes) {
      const context = await browser.newContext({ viewport: { ...viewport, width: shot.width ?? viewport.width }, colorScheme })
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
        const file = website ? `${shot.name}-${colorScheme}.png` : `${shot.name}.png`
        await page.screenshot({ path: `${out}${file}` })
        console.log(file)
      } finally {
        await setFormat(own)
        await context.close()
      }
    }
  }
} finally {
  await browser.close()
}
