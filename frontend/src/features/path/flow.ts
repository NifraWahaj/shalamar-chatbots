import { MarkerType, type Edge, type Node } from '@xyflow/react';

import type { Schemas } from '@/api/client';

export type Flowchart = Schemas['Flowchart'];
/** One case's way through its chatbot's chart. */
export type Route = Pick<Schemas['CaseRoute'], 'steps' | 'findings'> & {
  finished: boolean;
  outcome: string | null;
};

export type BoxData = {
  kind: string;
  label: string;
  colour: Flowchart['nodes'][number]['colour'];
  classes: string[];
  answer: string | null;
  answerTone: '' | 'bad' | 'unsure';
  step: number | null;
  title: string;
};
export type BoxNode = Node<BoxData, 'box'>;

const BRAND = '#0B6E4F';

/**
 * A chatbot's chart, with this case drawn over it: each question asked in order (numbered,
 * with the answer), the findings, and the outcome reached; everything not needed dimmed.
 * Without a case, the bare chart.
 */
export function buildFlow(chart: Flowchart, path: Route | null, focusId: string | null) {
  const byId = new Map(chart.nodes.map((n) => [n.id, n]));
  const visited = new Map<string, Route['steps'][number] & { step: number }>();
  const order: string[] = [];
  const found = new Map<string, Route['findings'][number]>();
  const reached = new Set<string>();
  if (path) {
    path.steps.forEach((s, i) => {
      visited.set(`q:${s.sign}`, { ...s, step: i + 1 });
      order.push(`q:${s.sign}`);
    });
    if (path.finished) {
      for (const f of path.findings) found.set(`c:${f.name}`, f);
      reached.add(`t:${path.outcome}`);
    }
  }

  const nodes: BoxNode[] = chart.nodes.map((n) => {
    const classes: string[] = [];
    let answer: string | null = null;
    let answerTone: BoxData['answerTone'] = '';
    let step: number | null = null;
    const v = visited.get(n.id);
    if (n.kind === 'question' && n.gate) classes.push('gate');
    if (path) {
      if (v) {
        classes.push('visited');
        if (v.unsure) classes.push('unsure');
        answer = v.answer;
        step = v.step;
        answerTone = v.unsure ? 'unsure' : v.present ? 'bad' : '';
      } else if (
        n.kind === 'question' ||
        (n.kind === 'class' && !found.has(n.id)) ||
        (n.kind === 'tier' && !reached.has(n.id))
      ) {
        classes.push('dim');
      }
      const f = found.get(n.id);
      if (f) {
        classes.push('found');
        if (!f.certain) classes.push('possible');
      }
      if (reached.has(n.id)) classes.push('reached');
    }
    if (n.id === focusId) classes.push('focus');
    return {
      id: n.id,
      type: 'box',
      position: { x: n.x, y: n.y },
      draggable: false,
      selectable: n.kind !== 'area',
      data: {
        kind: n.kind,
        label: n.label,
        colour: n.colour,
        classes,
        answer,
        answerTone,
        step,
        title: n.page || n.clinical,
      },
    };
  });

  const sameCol = (a: string, b: string) => byId.get(a)?.x === byId.get(b)?.x;
  const handles = (a: string, b: string) =>
    sameCol(a, b)
      ? { sourceHandle: 'bottom', targetHandle: 'top' }
      : { sourceHandle: 'right', targetHandle: 'left' };

  const edges: Edge[] = chart.edges.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    ...handles(e.source, e.target),
    label: path ? '' : e.label,
    type: 'smoothstep',
    style: {
      stroke: '#d1d5db',
      strokeWidth: 1.2,
      opacity: path ? 0.35 : 1,
      strokeDasharray: e.kind === 'skip' ? '5 4' : undefined,
    },
    labelStyle: { fontSize: 11, fill: '#6b7280' },
  }));

  // The route, drawn over the chart. Each area's finding sits straight after that area's
  // questions, so the line reads as the rules do: ask, classify, move on.
  if (path) {
    const colOf = (id: string) => byId.get(id)?.x;
    const seq = ['start'];
    order.forEach((id, i) => {
      seq.push(id);
      const next = order[i + 1];
      if (next === undefined || colOf(next) !== colOf(id)) {
        for (const f of found.keys()) if (colOf(f) === colOf(id)) seq.push(f);
      }
    });
    const decider = path.finished
      ? [...found.entries()].find(([, f]) => f.outcome === path.outcome)?.[0]
      : undefined;
    const pairs: [string, string][] = seq.slice(1).map((b, i) => [seq[i] ?? 'start', b]);
    // A finding leads on to the next area from where the questions ended.
    pairs.forEach(([a, b], i) => {
      if (found.has(a) && !found.has(b)) {
        const lastQ = seq
          .slice(0, seq.indexOf(a))
          .reverse()
          .find((x) => !found.has(x));
        if (lastQ) pairs[i] = [lastQ, b];
      }
    });
    if (path.finished) pairs.push([decider ?? seq.at(-1) ?? 'start', `t:${path.outcome}`]);
    pairs.forEach(([a, b], i) => {
      if (!byId.has(a) || !byId.has(b) || a === b) return;
      edges.push({
        id: `p${String(i)}`,
        source: a,
        target: b,
        ...handles(a, b),
        type: 'smoothstep',
        animated: true,
        zIndex: 10,
        markerEnd: { type: MarkerType.ArrowClosed, color: BRAND },
        style: { stroke: BRAND, strokeWidth: 2.6 },
      });
    });
  }
  return { nodes, edges };
}

/** The nodes of this case's route, to zoom to rather than the whole chart. */
export function routeIds(path: Route | null): string[] {
  if (!path) return [];
  return ['start', ...path.steps.map((s) => `q:${s.sign}`), ...(path.finished ? [`t:${path.outcome}`] : [])];
}
