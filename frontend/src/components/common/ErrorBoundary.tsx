"use client";

import React, { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
  fallback?: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export default class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("[ErrorBoundary]", error, errorInfo);
  }

  handleRetry = () => {
    this.setState({ hasError: false, error: null });
  };

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) {
        return this.props.fallback;
      }

      return (
        <div
          className="flex flex-col items-center justify-center gap-3 p-6"
          style={{
            background: "var(--color-surface-2)",
            borderRadius: "var(--radius-md)",
            height: "100%",
          }}
        >
          <span
            style={{
              color: "var(--color-error)",
              fontSize: "14px",
              fontWeight: 600,
            }}
          >
            Something went wrong
          </span>
          <span
            style={{
              color: "var(--color-text-muted)",
              fontSize: "12px",
              maxWidth: "400px",
              textAlign: "center",
              wordBreak: "break-word",
            }}
          >
            {this.state.error?.message || "An unexpected error occurred."}
          </span>
          <button
            onClick={this.handleRetry}
            className="mt-2 px-4 py-1.5 text-xs font-medium transition-colors"
            style={{
              background: "var(--color-primary-dim)",
              color: "var(--color-text-primary)",
              borderRadius: "var(--radius-sm)",
              border: "none",
              cursor: "pointer",
            }}
          >
            Retry
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}
