/**
 * What the typed client (src/api/client.ts) builds on. The server answers a refusal as
 * {"error": "..."}.
 */
import type { Middleware } from 'openapi-fetch';

/** A refusal from the server ({"error": ...}), or the server not answering (status 0). */
export class ApiError extends Error {
  readonly status: number;
  readonly body: Record<string, unknown>;

  constructor(status: number, body: unknown) {
    const b = (body && typeof body === 'object' ? body : {}) as Record<string, unknown>;
    super(
      typeof b.error === 'string'
        ? b.error
        : status === 0
          ? 'Could not reach the server.'
          : `Something went wrong (${status}).`,
    );
    this.name = 'ApiError';
    this.status = status;
    this.body = b;
  }

  /** A child who may already be registered: send again with confirm_duplicate to go ahead. */
  get isDuplicate(): boolean {
    return this.status === 409 && this.body.needs_confirm === true;
  }
}

/**
 * The servers refuse a body that does not say it is JSON (a guard against cross-site forms),
 * including an empty one.
 */
export const jsonBodies: Middleware = {
  onRequest({ request }) {
    if (['POST', 'PUT', 'PATCH'].includes(request.method) && !request.headers.has('Content-Type')) {
      request.headers.set('Content-Type', 'application/json');
    }
    return request;
  },
};

type Result<T> = { data?: T; error?: unknown; response: Response };

/** The response's data, or an ApiError. */
export async function call<T>(request: Promise<Result<T>>): Promise<T> {
  let result: Result<T>;
  try {
    result = await request;
  } catch {
    throw new ApiError(0, null);
  }
  const { data, error, response } = result;
  if (!response.ok || error !== undefined) throw new ApiError(response.status, error);
  return data as T;
}
