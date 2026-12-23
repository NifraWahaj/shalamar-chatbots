import type { Route } from '@/features/path/flow';

import type { CaseDetail } from './api';
import { OUTCOME_OF } from './colours';

/** The child's way through the IMNCI chart. A home-care finding counts only where nothing worse was found. */
export function routeOf(path: CaseDetail): Route {
  return {
    steps: path.steps,
    finished: path.finished,
    outcome: OUTCOME_OF[path.outcome],
    findings: path.findings
      .filter((f) => f.colour !== 'green' || path.outcome === 'green')
      .map((f) => ({ name: f.name, outcome: OUTCOME_OF[f.colour], certain: f.certain })),
  };
}
