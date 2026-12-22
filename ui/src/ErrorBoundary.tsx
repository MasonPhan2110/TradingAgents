import { Component, type ReactNode } from "react";

/** Renders ``fallback`` when a child throws, so one bad chart cannot blank the page.
 * A new ``resetKey`` tries the children again without remounting a healthy screen. */
export default class ErrorBoundary extends Component<{ fallback: ReactNode; children: ReactNode; resetKey?: string }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: unknown) { console.warn("component failed", error); }
  componentDidUpdate(before: { resetKey?: string }) {
    if (this.state.failed && before.resetKey !== this.props.resetKey) this.setState({ failed: false });
  }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}
