import { i18n } from '@lingui/core'
import { I18nProvider } from '@lingui/react'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Styles: tokens, shared components, then each page's own. The order is the cascade's.
import './styles/theme.css'
import './styles/components.css'
import './styles/numberformat.css'
import './styles/setup.css'
import './styles/preview.css'
import './styles/publish.css'
import './styles/sheet.css'
import './styles/capacity.css'
import './styles/status.css'
import './styles/review.css'
import './styles/changelog.css'
import './styles/masterdata.css'
import './styles/responsibilities.css'
import './styles/users.css'
import './styles/notes.css'
import './styles/itemlists.css'
import './styles/forwarding.css'
import './styles/settings.css'
import './styles/login.css'
import './styles/workforce.css'
import './styles/personnel.css'
import './styles/transfers.css'
import './styles/home.css'
import './styles/capex.css'
import './styles/goals.css'
import './styles/sales.css'
import './styles/checks.css'
import { installFocusTrap } from './focusTrap.ts'
import { language, loadLanguage } from './i18n.ts'

installFocusTrap()

// The language before the app's modules: their constants hold translated labels (ADR 0045).
await loadLanguage(language())
const { default: App } = await import('./App.tsx')
const { default: ErrorBoundary } = await import('./ErrorBoundary.tsx')

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <I18nProvider i18n={i18n}>
      <ErrorBoundary>
        <App />
      </ErrorBoundary>
    </I18nProvider>
  </StrictMode>,
)
