import { RotateCw, TriangleAlert } from "lucide-react";
import { Component, type ErrorInfo, type ReactNode } from "react";
import { Button, EmptyState } from "./ui";

function isChunkError(error: unknown): boolean {
  const msg = error instanceof Error ? `${error.name} ${error.message}` : String(error);
  return /dynamically imported module|Importing a module script failed|ChunkLoadError|Loading chunk|error loading dynamically/i.test(msg);
}

/**
 * Catches a page that fails to load or render, so the shell (navigation, header) stays usable.
 * The usual cause is an app rebuild while a tab is open: the old page files no longer exist.
 * Resets when you navigate to another page.
 */
export class RouteErrorBoundary extends Component<{ resetKey: string; children: ReactNode }, { error: unknown }> {
  state: { error: unknown } = { error: null };

  static getDerivedStateFromError(error: unknown) {
    return { error };
  }

  componentDidUpdate(prev: { resetKey: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error("Page failed to load", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    const chunk = isChunkError(this.state.error);
    return (
      <div role="alert">
        <EmptyState
          icon={<TriangleAlert />}
          title={chunk ? "This page couldn't be loaded" : "Something went wrong on this page"}
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button variant="primary" icon={<RotateCw className="size-4" aria-hidden />} onClick={() => window.location.reload()}>
                Reload the app
              </Button>
              {!chunk && <Button onClick={() => this.setState({ error: null })}>Try again</Button>}
            </div>
          }
        >
          {chunk
            ? "The app was probably updated or the local server restarted. Reloading fetches the current version; nothing you saved is lost."
            : "Your data is safe. Try again, or reload the app."}
        </EmptyState>
      </div>
    );
  }
}
