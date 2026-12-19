import { expect, test } from '@playwright/test';

import { signIn } from './helpers';

// Changes the one shared server's permissions: put back before the test ends (tests run one at a time).
test('an administrator lets the front desk view cases; it applies at once; then back to the default', async ({
  page,
  browser,
}) => {
  const desk = await (await browser.newContext()).newPage();
  await signIn(desk, 'frontdesk');
  // Without the permission, the portal's first page sends the front desk to its own.
  await desk.goto('/admin');
  await expect(desk).toHaveURL(/\/families$/);

  await signIn(page, 'admin', '/access');
  await page.getByRole('tab', { name: 'Change permissions' }).click();
  await page.getByRole('button', { name: /^Front desk/ }).click();
  await page.getByRole('checkbox', { name: /View triage cases/ }).check();
  await page.getByRole('button', { name: 'Review and save' }).click();
  const review = page.getByRole('dialog', { name: 'Save these changes?' });
  await expect(review).toContainText('Front desk');
  await expect(review).toContainText('Will be able to: View triage cases');
  await review.getByLabel(/Reason/).fill('End-to-end test');
  await review.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText(/Current version: \d+, saved by Ayesha Admin/)).toBeVisible();
  await desk.goto('/admin');
  await expect(desk).toHaveURL(/\/admin$/);

  await page.getByRole('button', { name: 'Restore default' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Restore default' }).click();
  await expect(page.getByText('Default configuration restored.')).toBeVisible();
  await desk.goto('/admin');
  await expect(desk).toHaveURL(/\/families$/);
});

test('staff without the permission are refused the page', async ({ page }) => {
  await signIn(page, 'doctor', '/admin');
  expect((await page.goto('/access'))?.status()).toBe(403);
});
