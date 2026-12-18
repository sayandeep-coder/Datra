"use client";

import { Component, type ReactNode } from "react";

/** A broken artifact must never take down the whole transcript. */
export class ArtifactBoundary extends Component<{ children: ReactNode; label: string }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) {
      return (
        <div role="alert" className="rounded-md bg-surface-container p-gutter-lg text-label-sm text-on-surface-variant">
          {this.props.label} could not be displayed.
        </div>
      );
    }
    return this.props.children;
  }
}
