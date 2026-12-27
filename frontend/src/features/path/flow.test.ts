import { chart } from '@/test/cases-fixtures';
import { step } from '@/test/factories';

import { buildFlow, routeIds, type Route } from './flow';

const path: Route = {
  steps: [
    step({ sign: 'cough', answer: 'Yes', present: true }),
    step({ sign: 'fast_breathing', answer: '55', present: true }),
  ],
  finished: true,
  outcome: 'seen_today',
  findings: [{ name: 'PNEUMONIA', outcome: 'seen_today', certain: true }],
};

describe('the chart with a case drawn over it', () => {
  const { nodes, edges } = buildFlow(chart, path, null);
  const node = (id: string) => nodes.find((n) => n.id === id)!.data;

  it('numbers each question asked, with its answer', () => {
    expect([node('q:cough').step, node('q:cough').answer, node('q:cough').answerTone]).toEqual([
      1,
      'Yes',
      'bad',
    ]);
    expect(node('q:fast_breathing').step).toBe(2);
  });
  it('dims what was not needed, and marks the finding and the outcome', () => {
    expect(node('q:diarrhoea').classes).toContain('dim');
    expect(node('c:PNEUMONIA').classes).toContain('found');
    expect(node('t:seen_today').classes).toContain('reached');
    expect(node('t:emergency').classes).toContain('dim');
  });
  it('draws the route: start, the questions, the finding, the outcome', () => {
    const route = edges.filter((e) => e.id.startsWith('p')).map((e) => [e.source, e.target]);
    expect(route).toEqual([
      ['start', 'q:cough'],
      ['q:cough', 'q:fast_breathing'],
      ['q:fast_breathing', 'c:PNEUMONIA'],
      ['c:PNEUMONIA', 't:seen_today'],
    ]);
  });
  it('zooms to the route', () => {
    expect(routeIds(path)).toEqual(['start', 'q:cough', 'q:fast_breathing', 't:seen_today']);
  });
});

it('without a case, the bare chart with its labels', () => {
  const { nodes, edges } = buildFlow(chart, null, null);
  expect(nodes.every((n) => !n.data.classes.includes('dim'))).toBe(true);
  expect(edges.some((e) => e.id.startsWith('p'))).toBe(false);
});
