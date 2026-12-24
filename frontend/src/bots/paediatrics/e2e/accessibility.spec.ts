import { expect, test } from '@playwright/test';

import { expectAccessible } from '../../../../e2e/axe';
import { close, openRegister, settle, signIn, SIZES, uniquePhone } from '../../../../e2e/helpers';

/** The Paediatrics pages, checked as the shared ones are (e2e/accessibility.spec.ts). */
for (const [size, viewport] of Object.entries(SIZES)) {
  test.describe(`Paediatrics on a ${size}`, () => {
    test.use({ viewport });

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

    test('registering a child, and the family’s menus', async ({ page }) => {
      test.setTimeout(120_000);
      await signIn(page, 'admin', '/families');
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
    });

    test('the study data menu', async ({ page }) => {
      await signIn(page, 'admin', '/admin');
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
      // Zainab's conversation is this test's alone (bots/paediatrics/tools/e2e.py).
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
