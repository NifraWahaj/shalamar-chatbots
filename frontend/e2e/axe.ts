import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

import { expect, type Page } from '@playwright/test';

// Run through evaluate, not a script tag: the pages' content security policy stays on.
const AXE = readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf8');

/** WCAG 2.0, 2.1 and 2.2, levels A and AA, plus axe's best practices. */
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'];

type Violation = {
  id: string;
  impact: string | null;
  help: string;
  nodes: { target: string[]; failureSummary?: string }[];
};

/**
 * Rules about the page as a whole. While a dialog or menu is open the page behind it is hidden
 * from screen readers on purpose (the WAI-ARIA modal pattern), so these are checked on the page
 * at rest, and the open dialog or menu is checked with every other rule.
 */
const PAGE_RULES = ['region', 'landmark-one-main', 'page-has-heading-one', 'bypass'];

/** Run axe on the page as it is now; "" if nothing is wrong, else one line per problem and where. */
export async function axeProblems(page: Page): Promise<string> {
  // Animations finish first, so a half-faded dialog is not read as low contrast.
  await page.waitForTimeout(400);
  await page.evaluate(AXE);
  const violations = await page.evaluate(
    async ({ tags, pageRules }) => {
      const layers = Array.from(
        document.querySelectorAll<HTMLElement>('[role=dialog],[role=alertdialog],[role=menu]'),
      ).filter((e) => e.offsetParent !== null || getComputedStyle(e).position === 'fixed');
      const axe = (
        window as unknown as {
          axe: { run: (c: unknown, o: object) => Promise<{ violations: Violation[] }> };
        }
      ).axe;
      const options = {
        runOnly: { type: 'tag', values: tags },
        resultTypes: ['violations'],
        rules: layers.length ? Object.fromEntries(pageRules.map((r) => [r, { enabled: false }])) : {},
      };
      return (await axe.run(layers.length ? { include: layers } : document, options)).violations;
    },
    { tags: TAGS, pageRules: PAGE_RULES },
  );
  return violations
    .map(
      (v) =>
        `${v.impact ?? ''} ${v.id}: ${v.help}\n` +
        v.nodes
          .slice(0, 6)
          .map(
            (n) =>
              `    ${n.target.join(' ')}  ${(n.failureSummary ?? '').split('\n').slice(1, 2).join('').trim()}`,
          )
          .join('\n'),
    )
    .join('\n');
}

/** axe finds nothing on the page as it is now; `where` names the state in the report. */
export async function expectAccessible(page: Page, where: string) {
  const problems = await axeProblems(page);
  expect.soft(problems, `${where} (${page.url()})`).toBe('');
}
