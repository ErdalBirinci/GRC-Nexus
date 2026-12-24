import { Component, type ErrorInfo, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(_error: Error, info: ErrorInfo) {
    console.error("The interface stopped unexpectedly.", info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="fatal-error" role="alert">
          <div className="fatal-error-card">
            <p className="eyebrow">Interface error</p>
            <h1>This screen could not be displayed.</h1>
            <p>
              Reload the page to try again. If the problem continues, report the issue and include
              the time it occurred.
            </p>
            <button
              type="button"
              className="btn btn-primary btn-md"
              onClick={() => window.location.reload()}
            >
              Reload page
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
