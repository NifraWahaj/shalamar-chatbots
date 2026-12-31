import { expect, test } from '@playwright/test';

import { signIn } from './helpers';

test('the Audit Log is intact, lists sign-ins, and cannot be downloaded', async ({ page }) => {
  await signIn(page, 'admin', '/audit');
  await expect(page.getByText(/Log verified \([\d,]+ entries\)/)).toBeVisible();
  await expect(page.getByRole('cell', { name: 'Signed in' }).first()).toBeVisible();
  await page.getByRole('combobox', { name: 'Kind of event' }).click();
  await page.getByRole('option', { name: 'Sign-ins' }).click();
  await expect(page.getByRole('cell', { name: 'Signed in' }).first()).toBeVisible();
  await expect(page.getByRole('button', { name: /Export/ })).toHaveCount(0);
  expect((await page.request.get('/api/v2/audit/export.csv')).ok()).toBe(false);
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
