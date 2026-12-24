import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';

import type { Schemas } from '@/api/client';

import { paediatrics } from './cases-fixtures';
import { adminMe, childForm, families, found, healthy, opened, staffList, staffOptions } from './fixtures';

const V2 = '/api/v2';

/** The API as a healthy server answers it, signed in as an administrator; tests override per case. */
export const handlers = [
  http.get(`${V2}/auth/me`, () => HttpResponse.json(adminMe)),
  http.get(`${V2}/system/status`, () => HttpResponse.json(healthy)),
  http.get(`${V2}/alerts`, () => HttpResponse.json<Schemas['AlertList']>({ unseen: 0, alerts: [] })),
  http.get(`${V2}/staff`, () => HttpResponse.json(staffList)),
  http.get(`${V2}/staff/options`, () => HttpResponse.json(staffOptions)),
  http.get(`${V2}/registry/programmes`, () => HttpResponse.json([childForm])),
  http.post(`${V2}/registry/find`, () => HttpResponse.json(found)),
  http.post(`${V2}/registry/numbers/open`, async ({ request }) => {
    const { phone } = (await request.json()) as Schemas['PhoneIn'];
    const here = families.some((f) => f.phone === phone);
    return HttpResponse.json(
      here ? opened({ phone }) : { ...opened({ phone }), registered: false, programmes: [] },
    );
  }),
  http.post(`${V2}/registry/children/family`, async ({ request }) => {
    const { phone } = (await request.json()) as Schemas['PhoneIn'];
    return HttpResponse.json(families.find((f) => f.phone === phone));
  }),
  http.get(`${V2}/cases/:id/chatbots`, () => HttpResponse.json<Schemas['FamilyChatbot'][]>([])),
  http.get(`${V2}/parts`, () => HttpResponse.json<Schemas['BotPart'][]>([])),
  http.get(`${V2}/programmes`, () => HttpResponse.json([paediatrics])),
];

export const server = setupServer(...handlers);

export const refuse = (status: number, error: string, extra: Record<string, unknown> = {}) =>
  HttpResponse.json({ error, ...extra }, { status });
