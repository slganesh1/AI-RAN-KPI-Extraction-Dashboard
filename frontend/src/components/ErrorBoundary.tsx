import React from "react";
import { AlertOctagon } from "lucide-react";

interface State { error: Error | null }

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error("[ErrorBoundary]", error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="p-8 flex flex-col items-center justify-center min-h-64 text-center">
          <AlertOctagon className="w-10 h-10 text-ran-danger mb-4 opacity-70" />
          <p className="text-ran-text font-semibold mb-1">Page crashed</p>
          <p className="text-ran-muted text-sm mb-4 max-w-md font-mono">
            {this.state.error.message}
          </p>
          <button
            onClick={() => this.setState({ error: null })}
            className="px-4 py-2 text-xs rounded-lg bg-ran-accent/20 border border-ran-accent/30 text-ran-accent hover:bg-ran-accent/30 transition-colors"
          >
            Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
