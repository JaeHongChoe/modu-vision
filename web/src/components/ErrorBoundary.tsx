import { Component, type ErrorInfo, type ReactNode } from 'react';
import { app as M, common } from '../messages';

interface State {
  error: Error | null;
}

/**
 * 화면 코드가 예기치 않게 실패해도 흰 화면 대신 안내와 다시 불러오기를 보여 준다.
 * 주소가 바뀌면(key) 다시 그려 본다.
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error(error, info.componentStack);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return (
      <section className="screen">
        <div className="err" role="alert">
          <span className="x" aria-hidden="true">
            !
          </span>
          <div>
            <h1 className="err-title">{M.crashTitle}</h1>
            <p>{M.crashBody}</p>
            <div className="err-acts">
              <button
                type="button"
                className="btn primary"
                onClick={() => window.location.reload()}
              >
                {M.reload}
              </button>
              <a className="btn" href="/">
                {common.home}
              </a>
            </div>
            {error.message && (
              <details className="err-details small">
                <summary>{M.crashDetails}</summary>
                <p className="mono">{error.message}</p>
              </details>
            )}
          </div>
        </div>
      </section>
    );
  }
}
