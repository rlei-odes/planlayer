// Every text the interface shows is wrapped for translation (`t`, `Trans`, `plural` from Lingui,
// ADR 0045). Finds text in JSX, in props and fields that hold labels, and strings that read as
// words. A string that is not shown, or stays English, says why in a comment on its line or the
// one above: `// not translated: ...`. Run by `npm run lint`; with `--list`, prints every finding,
// those of the files still to convert too.

import { readdirSync, readFileSync } from 'node:fs'
import { parse } from '@babel/parser'

const SRC = new URL('../src/', import.meta.url).pathname

// Not converted yet: a file leaves this list with its last unwrapped text. New files never enter it.
const TO_CONVERT = new Set([
  'api.ts',
  'App.tsx',
  'CapacityPage.tsx',
  'CapacityWorkforce.tsx',
  'CapexCashOut.tsx',
  'CapexList.tsx',
  'CapexOverview.tsx',
  'CapexPage.tsx',
  'CapexTakenOver.tsx',
  'capex.ts',
  'CapexTypes.tsx',
  'ChangeLogPage.tsx',
  'ChecksPage.tsx',
  'ClientSecret.tsx',
  'closeGuard.tsx',
  'ConfirmButton.tsx',
  'Connections.tsx',
  'DeviationsPage.tsx',
  'ErrorBoundary.tsx',
  'ForwardingPage.tsx',
  'GoalCheckIns.tsx',
  'GoalDialog.tsx',
  'GoalKeyResults.tsx',
  'GoalsPage.tsx',
  'GoalsTakenOver.tsx',
  'goals.ts',
  'HomePage.tsx',
  'InitiativeDialog.tsx',
  'ItemListEditor.tsx',
  'ItemListExport.tsx',
  'ItemListPlace.tsx',
  'ItemListsPage.tsx',
  'itemLists.ts',
  'ItemListTakeOver.tsx',
  'LeaveDialog.tsx',
  'lineMarks.ts',
  'LoginPage.tsx',
  'LoginSettings.tsx',
  'MasterDataPage.tsx',
  'MasterDataRecords.tsx',
  'MasterDataSources.tsx',
  'MasterDataSync.tsx',
  'ModuleSwitch.tsx',
  'MonthPicker.tsx',
  'NotesPanel.tsx',
  'NumberFormat.tsx',
  'OverviewPage.tsx',
  'PasswordMenu.tsx',
  'PayAccess.tsx',
  'PayBreakdown.tsx',
  'PayKeyCopy.tsx',
  'PayKey.tsx',
  'PayRules.tsx',
  'periods.ts',
  'PersonnelPage.tsx',
  'PlannerPreview.tsx',
  'PlanningPage.tsx',
  'Positions.tsx',
  'PublishPage.tsx',
  'ResponsibilitiesPage.tsx',
  'ResponsibilitiesSales.tsx',
  'ReviewHead.tsx',
  'RoundPrep.tsx',
  'SalaryUpload.tsx',
  'SalesAddLine.tsx',
  'SalesOverview.tsx',
  'SalesPage.tsx',
  'SaveBar.tsx',
  'Schedules.tsx',
  'ScopeTabs.tsx',
  'Select.tsx',
  'SettingsPage.tsx',
  'SetupAccountSets.tsx',
  'SetupCapacity.tsx',
  'SetupCapex.tsx',
  'SetupClearing.tsx',
  'SetupForms.tsx',
  'SetupModules.tsx',
  'SetupPage.tsx',
  'SetupProfiles.tsx',
  'SetupRound.tsx',
  'SetupSales.tsx',
  'setupShared.ts',
  'SetupSteps.tsx',
  'SetupWorkforce.tsx',
  'StatusPage.tsx',
  'theme.ts',
  'totals.ts',
  'TransferDialog.tsx',
  'Transfers.tsx',
  'TreePicker.tsx',
  'UndoButtons.tsx',
  'undo.ts',
  'UpdateNotice.tsx',
  'UsersPage.tsx',
  'WorkforcePage.tsx',
  'WorkforcePreview.tsx',
])

// Not shown, or English on purpose: the prompt for writing a source query.
const EXEMPT = new Set(['schema.ts', 'sourcePrompt.ts'])

// Props and fields that hold a text whatever it looks like, and those that never do.
const LABELS = /^(title|label|hint|sub|text|placeholder|eyebrow|alt|explain|display|aria-label|aria-description|\w+Label)$/
const NEVER =
  /^(className|class|id|key|type|role|href|src|d|viewBox|style|transform|pattern|autoComplete|inputMode|fill|stroke|points|rel|target)$/
const WORDS = /\p{L}{2,}[,.:;…’]? +[\p{L}\d(“]/u
const CSS = /\dpx\b|\d(\.\d+)?m?s\b|var\(--/
const WORD = /^\p{Lu}\p{Ll}+[….]?$/u

/** The unwrapped texts of a file: [{ line, text }]. */
function unwrapped(source) {
  const lines = source.split('\n')
  const found = []
  const add = (node, text) => {
    if (CSS.test(text)) return
    const line = node.loc.start.line
    if ([lines[line - 1], lines[line - 2] ?? ''].some((l) => l.includes('not translated:'))) return
    found.push({ line, text: text.replace(/\s+/g, ' ').trim() })
  }
  const walk = (node, label) => {
    if (!node || typeof node.type !== 'string') return
    switch (node.type) {
      case 'ImportDeclaration':
      case 'TSTypeAnnotation':
      case 'TSTypeAliasDeclaration':
      case 'TSInterfaceDeclaration':
      case 'TSTypeParameterInstantiation':
        return
      case 'TaggedTemplateExpression':
        // t`...`: wrapped; its values may hold text of their own.
        return node.quasi.expressions.forEach((e) => walk(e, label))
      case 'CallExpression': {
        const name = node.callee.name ?? node.callee.property?.name
        if (['t', 'plural', 'select', 'msg'].includes(name)) return
        if (node.callee.object?.name === 'console') return
        // Reads, not shows: split(' · '), includes('…'), a storage key.
        const reads = ['split', 'includes', 'startsWith', 'endsWith', 'indexOf', 'getItem', 'setItem', 'querySelector', 'closest']
        walk(node.callee, false)
        return node.arguments.forEach((a) => (reads.includes(name) && a.type === 'StringLiteral' ? undefined : walk(a, false)))
      }
      case 'JSXElement':
        if (['Trans', 'Plural', 'code'].includes(node.openingElement.name.name)) return
        break
      case 'JSXAttribute': {
        const name = node.name.name?.name ?? node.name.name
        if (NEVER.test(name)) return
        return walk(node.value, LABELS.test(name))
      }
      case 'ObjectProperty': {
        const name = node.key.name ?? node.key.value ?? ''
        if (NEVER.test(name)) return
        if (node.computed) walk(node.key, false)
        return walk(node.value, LABELS.test(name))
      }
      case 'BinaryExpression':
        // A comparison reads a string.
        if (/^[!=]==?$/.test(node.operator)) return [node.left, node.right].forEach((n) => n.type !== 'StringLiteral' && walk(n, false))
        break
      case 'SwitchCase':
        return node.consequent.forEach((n) => walk(n, false))
      case 'MemberExpression':
        return walk(node.object, false)
      case 'JSXText':
        if (/\p{L}{2,}/u.test(node.value)) add(node, node.value)
        return
      case 'StringLiteral':
        if (WORDS.test(node.value) || WORD.test(node.value) || (label && /\p{L}{2,}/u.test(node.value))) add(node, node.value)
        return
      case 'TemplateLiteral': {
        const text = node.quasis.map((q) => q.value.cooked).join('{}')
        const plain = text.replaceAll('{}', ' ').trim()
        if (WORDS.test(text) || / \p{L}{2,}/u.test(text) || (label && /\p{L}{2,}/u.test(plain))) add(node, text)
        return node.expressions.forEach((e) => walk(e, label))
      }
    }
    for (const [name, value] of Object.entries(node)) {
      if (['loc', 'leadingComments', 'trailingComments', 'innerComments'].includes(name)) continue
      // A label's own branches are labels: title={open ? 'Close' : 'Open'}.
      const passes = ['ConditionalExpression', 'LogicalExpression', 'JSXExpressionContainer', 'BinaryExpression'].includes(node.type)
      if (Array.isArray(value)) value.forEach((v) => walk(v, passes && label))
      else if (value && typeof value === 'object') walk(value, passes && name !== 'test' && label)
    }
  }
  walk(parse(source, { sourceType: 'module', plugins: ['typescript', 'jsx'] }).program, false)
  return found
}

const list = process.argv.includes('--list')
const errors = []
let left = 0
for (const file of readdirSync(SRC, { recursive: true }).filter(
  (f) => /\.tsx?$/.test(f) && !/\.test\.|\.setup\./.test(f) && !EXEMPT.has(f),
)) {
  const found = unwrapped(readFileSync(SRC + file, 'utf8'))
  left += found.length
  if (list) for (const { line, text } of found) console.log(`src/${file}:${line} ${text}`)
  if (TO_CONVERT.has(file)) {
    if (!found.length) errors.push(`src/${file} is converted: take it off TO_CONVERT in scripts/check-text.mjs`)
  } else errors.push(...found.map(({ line, text }) => `src/${file}:${line} "${text}"`))
}
if (list) console.log(`${left} texts to wrap in ${TO_CONVERT.size} files`)
else if (errors.length) {
  console.error(`Text that is not wrapped for translation (t, Trans or plural from Lingui):\n  ${errors.join('\n  ')}`)
  process.exit(1)
}
