import { t } from '@lingui/core/macro'
import { Component, type ErrorInfo, type ReactNode } from 'react'

/** Catches an error thrown while rendering, so one broken page shows a message instead of an empty
 * window. The error is logged; reloading starts the app afresh. */
export default class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="center">
        <section className="login-card" role="alert">
          <h1>{t`Something went wrong`}</h1>
          <p>{t`The page failed to display. Reload to continue; changes not yet saved are lost.`}</p>
          <button className="su-btn primary" onClick={() => window.location.reload()}>
            {t`Reload`}
          </button>
        </section>
      </div>
    )
  }
}
