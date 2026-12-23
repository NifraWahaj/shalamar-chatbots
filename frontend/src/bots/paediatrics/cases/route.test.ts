import { detail } from '@/test/cases-fixtures';

import { routeOf } from './route';

const home = { name: 'COUGH', colour: 'green', certain: true } as const;

it('gives the platform the outcome and the findings by the ids the chatbot declares', () => {
  const route = routeOf(detail);
  expect(route.outcome).toBe('seen_today');
  expect(route.findings).toEqual([{ name: 'PNEUMONIA', outcome: 'seen_today', certain: true }]);
});

it('leaves out a home-care finding, unless nothing worse was found', () => {
  expect(routeOf({ ...detail, findings: [...detail.findings, home] }).findings).toHaveLength(1);
  expect(routeOf({ ...detail, outcome: 'green', findings: [home] }).findings).toHaveLength(1);
});
