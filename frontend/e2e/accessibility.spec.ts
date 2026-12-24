import { expect, test } from '@playwright/test';

import { ACCOUNTS } from './accounts';
import { expectAccessible } from './axe';
import { close, settle, signIn, SIZES } from './helpers';

/**
 * WCAG 2.2 AA (and axe's best practices) on every page of the staff portal, on a computer and on a phone: axe-core finds nothing wrong. Checked as each page
 * first opens and with its main dialogs and tabs open. What axe cannot judge (whether the
 * wording is clear, the order makes sense) needs a person to check. A chatbot's own pages are checked
 * by its own tests (src/bots/<programme>/e2e).
 */

const STAFF_PAGES = [
  ['/admin', 'Triage Cases'],
  ['/families', 'Patient Registry'],
  ['/staff', 'Staff Accounts'],
  ['/access', 'Roles and permissions'],
  ['/announcements', 'Announcements'],
  ['/availability', 'Availability'],
  ['/audit', 'Audit Log'],
  ['/help', 'Help'],
] as const;

for (const [size, viewport] of Object.entries(SIZES)) {
  test.describe(`on a ${size}`, () => {
    test.use({ viewport });

    test('sign-in and missing pages', async ({ page }) => {
      await page.goto('/login');
      await expectAccessible(page, 'Staff sign-in');
      await page.getByRole('button', { name: 'Sign in' }).click();
      await expectAccessible(page, 'Staff sign-in, nothing filled in');
      await page.goto('/no-such-page');
      await expectAccessible(page, 'Page not found');
    });

    test('every staff page', async ({ page }) => {
      test.setTimeout(120_000);
      await signIn(page, 'admin', '/admin');
      for (const [path, name] of STAFF_PAGES) {
        await page.goto(path);
        await settle(page);
        // The page itself, not "You do not have access to this page".
        await expect(page.getByRole('heading', { name: /do not have access/ })).toHaveCount(0);
        await expectAccessible(page, name);
      }
    });

    test('menus, dialogs and form errors on the staff pages', async ({ page }) => {
      test.setTimeout(180_000);
      await signIn(page, 'admin', '/admin');
      await settle(page);

      await page.getByRole('button', { name: 'Account' }).click();
      await expectAccessible(page, 'Account menu');
      await close(page);
      await page.getByRole('button', { name: /Alerts/ }).click();
      await expectAccessible(page, 'Alerts');
      await close(page);
      // In the bar only when something needs looking at.
      const status = page.getByRole('button', { name: /System status/ });
      if (await status.count()) {
        await status.click();
        await expectAccessible(page, 'System status');
        await close(page);
      }

      // Staff Accounts: the empty form, a row's dialogs.
      await page.goto('/staff');
      await settle(page);
      await page.getByRole('button', { name: /^Add/ }).last().click();
      await expectAccessible(page, 'Add a staff member, nothing filled in');
      await page
        .getByRole('button', { name: `Change roles and programmes for ${ACCOUNTS.viewer.name}` })
        .click();
      await expectAccessible(page, 'Change roles and programmes');
      await close(page);

      // Roles and permissions: the editor and its dialogs.
      await page.goto('/access');
      await page.getByRole('tab', { name: 'Change permissions' }).click();
      await expectAccessible(page, 'Change permissions');
      await page.getByRole('button', { name: 'Add a role' }).click();
      await expectAccessible(page, 'Add a role');
      await close(page);
      await page.getByRole('button', { name: 'History' }).click();
      await expectAccessible(page, 'History');
      await close(page);
      await page.getByRole('checkbox').first().click();
      await page.getByRole('button', { name: 'Review and save' }).click();
      await expectAccessible(page, 'Save these changes?');
      await close(page);
      await page.getByRole('button', { name: 'Discard' }).click();

      // Announcements: the empty form.
      await page.goto('/announcements');
      await settle(page);
      await page.getByRole('button', { name: 'Send announcement' }).click();
      await expectAccessible(page, 'Announcement, nothing filled in');
    });
  });
}

// WCAG 1.4.10 Reflow: nothing scrolls sideways at 320px.
test.describe('at 320px', () => {
  test.use({ viewport: { width: 320, height: 700 } });

  test('no staff page scrolls sideways', async ({ page }) => {
    await signIn(page, 'admin', '/admin');
    for (const [path, name] of STAFF_PAGES) {
      await page.goto(path);
      await settle(page);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow, `${name} is ${String(overflow)}px wider than the screen`).toBeLessThanOrEqual(0);
    }
  });
});
