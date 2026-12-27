import { expect, test, type Page } from '@playwright/test';

import { signIn } from '../../../../e2e/helpers';

// The test families (bots/paediatrics/tools/e2e.py), one per test, each with a conversation the
// test server starts with: a stopped one would change what the next test sees.
const FAMILY = {
  path: { phone: '923000000101', child: 'Sara' },
  stop: { phone: '923000000111', child: 'Ahmed' },
  take: { phone: '923000000131', child: 'Usman' },
  viewer: { phone: '923000000141', child: 'Musa' },
};
type Family = (typeof FAMILY)[keyof typeof FAMILY];

async function openCase(page: Page, family: Family) {
  await page.goto('/admin');
  await page
    .getByRole('complementary', { name: 'Conversations' })
    .getByRole('button')
    // The list shows a case number, initials and the number's last four digits (no names).
    .filter({ hasText: `•••${family.phone.slice(-4)}` })
    .first()
    .click();
  // A case is named by its case number in the address (src/shalamar/cases.py).
  await expect(page).toHaveURL(/\/admin\?id=P-\d{4}/);
}

test('a family’s conversation appears in Triage Cases, with its path', async ({ page }) => {
  await signIn(page, 'doctor', '/admin');
  await openCase(page, FAMILY.path);
  await expect(page.getByRole('log', { name: 'Conversation' }).getByText('he has a cough')).toBeVisible();
  await page.getByRole('tab', { name: 'Path' }).click();
  await expect(page).toHaveURL(/tab=path/);
  await expect(page.locator('.react-flow')).toBeVisible();
});

test('a doctor stops the chatbot for a family, then resumes it', async ({ page }) => {
  await signIn(page, 'doctor', '/admin');
  await openCase(page, FAMILY.stop);
  await page.getByRole('button', { name: 'Stop chatbot' }).click();
  await expect(
    page.getByText('Chatbot stopped. The family has been told it is not available.'),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Confirm' }).click();
  await expect(page.getByText(/Chatbot stopped by staff/)).toBeVisible();
  await page.getByRole('button', { name: 'Resume' }).click();
  await expect(page.getByRole('button', { name: 'Stop chatbot' })).toBeVisible();
});

test('a doctor takes a case', async ({ page }) => {
  await signIn(page, 'doctor', '/admin');
  await openCase(page, FAMILY.take);
  const bar = page.getByRole('region', { name: 'Case assignment' });
  await bar.getByRole('button', { name: /^Take (over )?case$/ }).click();
  await expect(bar).toContainText('Dr Saad Consultant');
});

test('a viewer reads cases but cannot act on them', async ({ page }) => {
  await signIn(page, 'viewer', '/admin');
  await openCase(page, FAMILY.viewer);
  await expect(page.getByRole('log', { name: 'Conversation' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Stop chatbot' })).toHaveCount(0);
});

test('a programme lead downloads the case data, de-identified, from Triage Cases', async ({ page }) => {
  await signIn(page, 'lead', '/admin');
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Study data' }).click();
  await page.getByRole('menuitem', { name: 'Paediatrics: case data, de-identified (CSV)' }).click();
  expect((await download).suggestedFilename()).toMatch(
    /^case-data-deidentified-paediatrics-\d{4}-\d{2}-\d{2}\.csv$/,
  );
});
