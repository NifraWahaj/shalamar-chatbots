import { expect, test } from '@playwright/test';

import { PASSWORD } from './accounts';
import { signIn } from './helpers';

test('an administrator adds a staff member, who can then sign in', async ({ page, browser }) => {
  const username = `omar${Date.now() % 100000}`;
  await signIn(page, 'admin', '/staff');
  await page.getByLabel('Full name').fill('Omar Officer');
  await page.getByLabel('Username', { exact: true }).fill(username);
  await page.getByRole('combobox', { name: 'Job title', exact: true }).click();
  await page.getByRole('option', { name: 'Medical Officer / PG Trainee' }).click();
  // No programme is ticked to start: the account is given its own.
  const programme = page.getByRole('group', { name: 'Programmes' }).getByRole('checkbox').first();
  await expect(programme).not.toBeChecked();
  await programme.check();
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await page.getByRole('button', { name: 'Add staff member' }).click();
  await expect(page.getByText('Added Omar Officer.')).toBeVisible();
  const row = page.getByRole('row', { name: new RegExp(username) });
  await expect(row.getByRole('combobox', { name: 'Job title for Omar Officer' })).toHaveText(
    'Medical Officer / PG Trainee',
  );
  await expect(row.getByText('Doctor')).toBeVisible();

  const other = await browser.newPage();
  await other.goto('/login?next=/admin');
  await other.getByLabel('Username', { exact: true }).fill(username);
  await other.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await other.getByRole('button', { name: 'Sign in' }).click();
  await expect(other.getByRole('complementary', { name: 'Conversations' })).toBeVisible();
  await other.close();

  // Deactivated: confirmed first, and shown as such.
  await row.getByRole('button', { name: 'Deactivate' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Deactivate' }).click();
  await expect(row.getByText('Deactivated')).toBeVisible();
});

test('a short password is refused with the reason', async ({ page }) => {
  await signIn(page, 'admin', '/staff');
  await page
    .getByRole('row', { name: /Vania Viewer/ })
    .getByRole('button', { name: 'Reset password' })
    .click();
  const dialog = page.getByRole('dialog', { name: 'Reset password for Vania Viewer' });
  await dialog.getByLabel('New password').fill('short');
  await dialog.getByRole('button', { name: 'Set password' }).click();
  await expect(dialog.getByRole('alert')).toHaveText('Use at least 10 characters.');
});
