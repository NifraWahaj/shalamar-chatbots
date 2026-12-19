/**
 * The typed client for the staff API (/api/v2, src/shalamar/api_v2.py). Paths, request bodies and
 * responses are checked against `schema.d.ts`, generated from frontend/openapi.json.
 */
import createClient from 'openapi-fetch';

import { jsonBodies } from './core';
import type { components, paths } from './schema';

export { ApiError, call } from './core';

export type Schemas = components['schemas'];

export const api = createClient<paths>({
  // Absolute, so the same code runs in the browser and under Node in the tests.
  baseUrl: window.location.origin,
  credentials: 'same-origin',
  // Looked up on each request, not once at start-up, so a test's mock server is used.
  fetch: (request) => globalThis.fetch(request),
});
api.use(jsonBodies);
