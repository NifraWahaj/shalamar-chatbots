import { expect, test, type Page } from '@playwright/test';

import { ACCOUNTS } from './accounts';
import { expectAccessible } from './axe';
import { openRegister, signIn, uniquePhone } from './helpers';

/**
 * WCAG 2.2 AA (and axe's best practices) on every page of the staff portal, on a computer and on a phone: axe-core finds nothing wrong. Checked as each page
 * first opens and with its main dialogs and tabs open. What axe cannot judge (whether the
 * wording is clear, the order makes sense) needs a person to check.
 */

const SIZES = {
  computer: { width: 1360, height: 900 },
  phone: { width: 390, height: 844 },
};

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

async function settle(page: Page) {
  await expect(page.getByText('Loading…')).toHaveCount(0);
}

/** Close whatever dialog or menu is open. */
async function close(page: Page) {
  await page.keyboard.press('Escape');
  await expect(page.locator('[role=dialog],[role=alertdialog],[role=menu]')).toHaveCount(0);
}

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
        // The page itself, not "This page needs a different role".
        await expect(page.getByRole('heading', { name: /needs a different role/ })).toHaveCount(0);
        await expectAccessible(page, name);
      }
    });

    test('a case, its conversation and its path', async ({ page }) => {
      await signIn(page, 'admin', '/admin');
      await page
        .getByRole('complementary', { name: 'Conversations' })
        .getByRole('button')
        .filter({ hasText: '•••0101' }) // Sara's family: the list shows no names
        .first()
        .click();
      await expect(page.getByRole('log', { name: 'Conversation' })).toBeVisible();
      await expectAccessible(page, 'A case: Conversation');
      await page.getByRole('tab', { name: 'Path' }).click();
      await expect(page.locator('.react-flow')).toBeVisible();
      await expectAccessible(page, 'A case: Path');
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

      // Patient Registry: the empty form, a family registered, its menus.
      await page.goto('/families');
      await openRegister(page, false);
      await expect(page.getByRole('button', { name: 'Register and issue code' })).toBeDisabled();
      await expectAccessible(page, 'Register a family, before the parent agrees');
      await page.getByRole('checkbox', { name: /^The family agreed/ }).check();
      await page.getByRole('button', { name: 'Register and issue code' }).click();
      await expectAccessible(page, 'Register a family, nothing filled in');
      const phone = uniquePhone();
      await page.getByLabel('Mobile number').fill(phone);
      await page.getByLabel('Child 1: name').fill(size === 'phone' ? 'Mehwish Phone' : 'Axe Test');
      // A child of its own on each size: the same child twice is caught as a possible duplicate.
      await page.getByLabel('Child 1: date of birth').fill(size === 'phone' ? '2022-07-19' : '2024-02-01');
      await page.getByRole('button', { name: 'Register and issue code' }).click();
      await expect(page.getByRole('dialog', { name: 'Family registered' })).toBeVisible();
      await expectAccessible(page, 'Family registered');
      await page.getByRole('dialog').getByRole('button', { name: 'Done' }).click();
      await page.getByRole('searchbox', { name: 'Search families' }).fill(phone);
      const child = size === 'phone' ? 'Mehwish Phone' : 'Axe Test';
      await page.getByRole('listitem').filter({ hasText: child }).getByRole('button').click();
      const panel = page.getByRole('region', { name: /^Family of/ });
      await expectAccessible(page, 'A family in the panel');
      await panel.getByRole('button', { name: `Actions for ${child}` }).click();
      await expectAccessible(page, 'Child menu');
      await page.getByRole('menuitem', { name: 'New code' }).click();
      await expectAccessible(page, 'New code: are you sure');
      await close(page);
      await panel.getByRole('button', { name: /^Actions for 0/ }).click();
      await expectAccessible(page, 'Number menu');
      await close(page);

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

      // Triage Cases: the study data menu.
      await page.goto('/admin');
      await settle(page);
      await page.getByRole('button', { name: 'Study data' }).click();
      await expectAccessible(page, 'Triage Cases: study data menu');
      await close(page);
    });

    test('the doctor’s own triage and the outcome at the hospital', async ({ page }) => {
      await signIn(page, 'doctor', '/admin');
      // Looked at, not saved, so it does not change the case other tests use.
      await page
        .getByRole('complementary', { name: 'Conversations' })
        .getByRole('button')
        .filter({ hasText: '•••0111' }) // Ahmed's family
        .first()
        .click();
      await expect(page.getByRole('log', { name: 'Conversation' })).toBeVisible();
      await page.getByRole('button', { name: /Record clinician triage|Edit clinician triage/ }).click();
      await expect(page.getByRole('radiogroup', { name: 'Outcome at the hospital' })).toBeVisible();
      await expectAccessible(page, 'Clinician triage and outcome');
    });

    test('a case’s own controls, and a stopped case', async ({ page }) => {
      // Zainab's conversation is this test's alone (tools/e2e_server.py).
      await signIn(page, 'admin', '/admin');
      await page
        .getByRole('complementary', { name: 'Conversations' })
        .getByRole('button')
        .filter({ hasText: '•••0121' }) // Zainab's family
        .first()
        .click();
      await expect(page.getByRole('log', { name: 'Conversation' })).toBeVisible();
      await page.getByRole('button', { name: 'Stop chatbot' }).click();
      await expectAccessible(page, 'Stop chatbot: the message to send');
      await page.getByRole('button', { name: 'Confirm' }).click();
      await expect(page.getByText(/Chatbot stopped by staff/)).toBeVisible();
      await expectAccessible(page, 'A stopped case');
      await page.getByRole('button', { name: 'Resume' }).click();
      await expect(page.getByRole('button', { name: 'Stop chatbot' })).toBeVisible();
      await page.getByRole('tab', { name: 'Conversation' }).click();
      const where = page
        .getByRole('button', { name: 'Where this question comes from' })
        .filter({ visible: true })
        .first();
      if (await where.count()) {
        await where.click();
        await expectAccessible(page, 'Where this question comes from');
        await close(page);
      }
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
