import { expect, test } from '@playwright/test';

import { ACCOUNTS, PASSWORD } from './accounts';
import { signIn } from './helpers';

test('a signed-out visitor is sent to sign in, then brought back', async ({ page }) => {
  await page.goto('/staff');
  await expect(page).toHaveURL(/\/login\?next=\/staff$/);
  await signIn(page, 'admin', '/staff');
  await expect(page.getByRole('heading', { name: 'Staff Accounts' })).toBeVisible();
  await expect(page).toHaveTitle('Staff Accounts · Paediatric Triage');
});

test('a wrong password gets one vague message', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Username', { exact: true }).fill('admin');
  await page.getByLabel('Password', { exact: true }).fill('not the password');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('alert')).toHaveText('Wrong username or password.');
  await expect(page).toHaveURL(/\/login$/);
});

test('signing out ends the session', async ({ page }) => {
  await signIn(page, 'doctor');
  await page.getByRole('button', { name: 'Account' }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto('/families');
  await expect(page).toHaveURL(/\/login\?next=/);
});

test('the server refuses a page the account may not open', async ({ page }) => {
  await signIn(page, 'viewer', '/admin');
  const response = await page.goto('/families');
  expect(response?.status()).toBe(403);
  await expect(page.getByText(`You are signed in as ${ACCOUNTS.viewer.name} (Viewer).`)).toBeVisible();
});

test('the front desk has the Patient Registry only', async ({ page }) => {
  await signIn(page, 'frontdesk');
  await expect(page.getByRole('button', { name: 'Register a family' })).toBeVisible();
  // Triage Cases is the portal's first page: the front desk is sent to its own instead.
  await page.goto('/admin');
  await expect(page).toHaveURL(/\/families$/);
  expect((await page.goto('/audit'))?.status()).toBe(403);
});

test('every page is the one app: moving between them does not reload', async ({ page }) => {
  await signIn(page, 'admin');
  await page.evaluate(() => ((window as unknown as { marker: number }).marker = 1));
  await page.getByRole('link', { name: 'Triage Cases' }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page).toHaveTitle('Triage Cases · Paediatric Triage');
  await page.getByRole('link', { name: 'Patient Registry' }).click();
  await expect(page.getByRole('button', { name: 'Register a family' })).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { marker?: number }).marker)).toBe(1);
});

test('the pages are sent with a content security policy', async ({ page }) => {
  const response = await page.goto('/login');
  expect(response?.headers()['content-security-policy']).toContain("script-src 'self'");
  expect(response?.headers()['x-frame-options']).toBe('DENY');
});

test('the portal’s own address opens on Triage Cases once signed in', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/\/login\?next=%2Fadmin$|\/login\?next=\/admin$/);
  await page.getByLabel('Username', { exact: true }).fill(ACCOUNTS.doctor.username);
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page).toHaveTitle('Triage Cases · Paediatric Triage');
});
