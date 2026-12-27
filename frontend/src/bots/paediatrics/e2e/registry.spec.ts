import { expect, test } from '@playwright/test';

import { openRegister, signIn, uniquePhone } from '../../../../e2e/helpers';

test('staff register a family and give the number its one-time code', async ({ page }) => {
  const mother = uniquePhone();
  await signIn(page, 'frontdesk');
  await openRegister(page);
  await page.getByLabel('Mobile number').fill(mother);
  await page.getByLabel('Child 1: name').fill('Areeba Test');
  await page.getByLabel('Child 1: date of birth').fill('2025-03-01');
  await page.getByRole('button', { name: 'Register and issue code' }).click();

  const dialog = page.getByRole('dialog', { name: 'Family registered' });
  await expect(dialog.getByRole('listitem')).toHaveCount(1);
  await expect(dialog.getByRole('listitem').first()).toContainText(/\d{6}/);
  await dialog.getByRole('button', { name: 'Done' }).click();
  await expect(dialog).toBeHidden();

  await page.getByRole('searchbox', { name: 'Search families' }).fill(mother);
  const family = page.getByRole('listitem').filter({ hasText: 'Areeba Test' });
  // The child's code is given; nobody has used it yet.
  await expect(family).toContainText('Waiting for code');
});

test('a child who may already be registered is caught, and staff decide', async ({ page }) => {
  const first = uniquePhone();
  await signIn(page, 'frontdesk');
  await openRegister(page);
  await page.getByLabel('Mobile number').fill(first);
  await page.getByLabel('Child 1: name').fill('Mahnoor Duplicate');
  await page.getByLabel('Child 1: date of birth').fill('2024-06-15');
  await page.getByRole('button', { name: 'Register and issue code' }).click();
  await page.getByRole('dialog', { name: 'Family registered' }).getByRole('button', { name: 'Done' }).click();

  await openRegister(page);
  await page.getByLabel('Mobile number').fill(uniquePhone());
  await page.getByLabel('Child 1: name').fill('Mahnur Duplicate');
  await page.getByLabel('Child 1: date of birth').fill('2024-06-15');
  await page.getByRole('button', { name: 'Register and issue code' }).click();
  const ask = page.getByRole('alertdialog', { name: 'Possibly already registered' });
  await expect(ask).toContainText('Mahnoor Duplicate');
  await ask.getByRole('button', { name: 'Show me that family' }).click();
  await expect(
    page
      .getByRole('status')
      .getByText('Not registered: showing the family that may already have Mahnoor Duplicate.'),
  ).toBeVisible();
  const family = page.getByRole('region', { name: /^Family of/ });
  await expect(family.getByRole('listitem').filter({ hasText: 'Mahnoor Duplicate' })).toBeVisible();
});

test("a child's new code, switching a number off, and removal by an administrator", async ({ page }) => {
  const phone = uniquePhone();
  await signIn(page, 'admin');
  await openRegister(page);
  await page.getByLabel('Mobile number').fill(phone);
  await page.getByLabel('Child 1: name').fill('Rayyan Remove');
  await page.getByLabel('Child 1: date of birth').fill('2023-01-20');
  await page.getByRole('button', { name: 'Register and issue code' }).click();
  await page.getByRole('dialog', { name: 'Family registered' }).getByRole('button', { name: 'Done' }).click();
  await page.getByRole('searchbox', { name: 'Search families' }).fill(phone);
  await page.getByRole('listitem').filter({ hasText: 'Rayyan Remove' }).getByRole('button').click();
  const family = page.getByRole('region', { name: /^Family of/ });

  await family.getByRole('button', { name: 'Actions for Rayyan Remove' }).click();
  await page.getByRole('menuitem', { name: 'New code' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Issue new code' }).click();
  const code = page.getByRole('dialog', { name: 'New code for Rayyan Remove' });
  await expect(code).toContainText(/\d{6}/);
  await code.getByRole('button', { name: 'Done' }).click();

  await family.getByRole('button', { name: /^Actions for 0345/ }).click();
  await page.getByRole('menuitem', { name: 'Switch off' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Switch off' }).click();
  await expect(family).toContainText('Switched off');

  await family.getByRole('button', { name: 'Remove family' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Remove family' }).click();
  await expect(page.getByText('No families match.')).toBeVisible();
});
