import { expect, test } from '@playwright/test';

import { signIn } from './helpers';

test('the Audit Log is intact, lists sign-ins, and an administrator exports it', async ({ page }) => {
  await signIn(page, 'admin', '/audit');
  await expect(page.getByText(/Log verified \([\d,]+ entries\)/)).toBeVisible();
  await expect(page.getByRole('cell', { name: 'Signed in' }).first()).toBeVisible();
  await page.getByRole('combobox', { name: 'Kind of event' }).click();
  await page.getByRole('option', { name: 'Sign-ins' }).click();
  await expect(page.getByRole('cell', { name: 'Signed in' }).first()).toBeVisible();
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export (CSV)' }).click();
  expect((await download).suggestedFilename()).toMatch(/^audit-log-\d{4}-\d{2}-\d{2}\.csv$/);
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

test('a Viewer is refused the Audit Log', async ({ page }) => {
  await signIn(page, 'viewer', '/admin');
  expect((await page.goto('/audit'))?.status()).toBe(403);
});

test('staff without the audit permission are refused the page', async ({ page }) => {
  await signIn(page, 'doctor', '/admin');
  const response = await page.goto('/audit');
  expect(response?.status()).toBe(403);
});
