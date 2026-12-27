import { expect, type Page } from '@playwright/test';

import { ACCOUNTS, PASSWORD, type Who } from './accounts';

/** Sign in through the sign-in page, asking for `next`, and wait to arrive there. */
export async function signIn(page: Page, who: Who, next = '/families') {
  await page.goto(`/login?next=${encodeURIComponent(next)}`);
  await page.getByLabel('Username', { exact: true }).fill(ACCOUNTS[who].username);
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(new RegExp(`${next.replace(/[?]/g, '\\?')}$`));
}

/** A mobile number no other test uses: 03XX followed by seven digits. */
export function uniquePhone(): string {
  const n = String(Date.now() * 1000 + Math.floor(Math.random() * 1000)).slice(-7);
  return `0345 ${n}`;
}

/** The Register a family popup, with the family's agreement ticked (read out to them first). */
export async function openRegister(page: Page, agreed = true) {
  await page.getByRole('button', { name: 'Register a family' }).click();
  if (agreed) await page.getByRole('checkbox', { name: /^The family agreed/ }).check();
}

/** The two screens every page is checked on. */
export const SIZES = {
  computer: { width: 1360, height: 900 },
  phone: { width: 390, height: 844 },
};

/** Everything on the page has loaded. */
export async function settle(page: Page) {
  await expect(page.getByText('Loading…')).toHaveCount(0);
}

/** Close whatever dialog or menu is open. */
export async function close(page: Page) {
  await page.keyboard.press('Escape');
  await expect(page.locator('[role=dialog],[role=alertdialog],[role=menu]')).toHaveCount(0);
}
