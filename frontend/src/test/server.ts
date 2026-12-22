import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';

import type { Schemas } from '@/api/client';

import { adminMe, families, healthy, staffList, staffOptions } from './fixtures';

const V2 = '/api/v2';

/** The API as a healthy server answers it, signed in as an administrator; tests override per case. */
export const handlers = [
  http.get(`${V2}/auth/me`, () => HttpResponse.json(adminMe)),
  http.get(`${V2}/system/status`, () => HttpResponse.json(healthy)),
  http.get(`${V2}/alerts`, () => HttpResponse.json<Schemas['AlertList']>({ unseen: 0, alerts: [] })),
  http.get(`${V2}/staff`, () => HttpResponse.json(staffList)),
  http.get(`${V2}/staff/options`, () => HttpResponse.json(staffOptions)),
  http.get(`${V2}/registry/families`, () => HttpResponse.json(families)),
  http.get(`${V2}/programmes`, () =>
    HttpResponse.json<Schemas['ProgrammeInfo'][]>([
      { id: 'paediatrics', name: "Child's illness", case_prefix: 'P' },
    ]),
  ),
];

export const server = setupServer(...handlers);

export const refuse = (status: number, error: string, extra: Record<string, unknown> = {}) =>
  HttpResponse.json({ error, ...extra }, { status });
