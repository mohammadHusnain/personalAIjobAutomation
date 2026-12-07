export class ApiError extends Error {
  status: number;
  details: string[];

  constructor(message: string, status: number, details: string[] = []) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

export function isAbort(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
}

async function request<T>(
  method: string, path: string, body?: unknown, opts: { keepalive?: boolean; signal?: AbortSignal } = {},
): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: { "Content-Type": "application/json", "X-Jobsearch": "1" },
      body: body === undefined ? undefined : JSON.stringify(body),
      keepalive: opts.keepalive ?? false,
      signal: opts.signal,
    });
  } catch (err) {
    if (isAbort(err)) throw err;
    throw new ApiError("Can't reach the local server. Is `python -m jobsearch ui` still running?", 0);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new ApiError(data.error || res.statusText || "Request failed", res.status, data.details || []);
  }
  return data as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>("GET", path, undefined, { signal }),
  post: <T>(path: string, body: unknown = {}) => request<T>("POST", path, body),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
  del: <T>(path: string) => request<T>("DELETE", path),
  /** POST that the browser finishes even if the page is closed (used when opening a posting). */
  postKeepalive: <T>(path: string, body: unknown = {}) => request<T>("POST", path, body, { keepalive: true }),
};

export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}
