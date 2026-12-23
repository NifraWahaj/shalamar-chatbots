import { chart, detail } from '@/test/cases-fixtures';

import { buildFlow, routeIds } from './flow';

describe('the chart with a case drawn over it', () => {
  const { nodes, edges } = buildFlow(chart, detail, null);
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
    expect(node('t:yellow').classes).toContain('reached');
    expect(node('t:pink').classes).toContain('dim');
  });
  it('draws the route: start, the questions, the finding, the outcome', () => {
    const route = edges.filter((e) => e.id.startsWith('p')).map((e) => [e.source, e.target]);
    expect(route).toEqual([
      ['start', 'q:cough'],
      ['q:cough', 'q:fast_breathing'],
      ['q:fast_breathing', 'c:PNEUMONIA'],
      ['c:PNEUMONIA', 't:yellow'],
    ]);
  });
  it('zooms to the route', () => {
    expect(routeIds(detail)).toEqual(['start', 'q:cough', 'q:fast_breathing', 't:yellow']);
  });
});

it('without a case, the bare chart with its labels', () => {
  const { nodes, edges } = buildFlow(chart, null, null);
  expect(nodes.every((n) => !n.data.classes.includes('dim'))).toBe(true);
  expect(edges.some((e) => e.id.startsWith('p'))).toBe(false);
});
