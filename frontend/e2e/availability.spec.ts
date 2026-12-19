import { expect, test } from '@playwright/test';

import { signIn } from './helpers';

// Pauses the one shared server: it is turned back on before the test ends (tests run one at a time).
test('an administrator pauses the chatbot for everyone, staff see the red strip, then it is back on', async ({
  page,
  browser,
}) => {
  await signIn(page, 'admin', '/availability');
  await page.getByRole('radio', { name: 'Other' }).check();
  await page.getByRole('button', { name: 'Pause for everyone' }).click();
  await expect(page.getByRole('alert')).toHaveText('Say why the chatbot is being paused.');
  await page.getByLabel('Note (required)').fill('End-to-end test');
  await page.getByRole('button', { name: 'Pause for everyone' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Pause for everyone' }).click();
  await expect(page.getByRole('heading', { name: 'Paused for all families' })).toBeVisible();

  // A doctor, on another page, is told too: the strip, but no way to turn it back on.
  const doctor = await (await browser.newContext()).newPage();
  await signIn(doctor, 'doctor', '/families');
  const strip = doctor.getByRole('region', { name: 'Chatbot paused' });
  await expect(strip).toContainText('by Ayesha Admin: Other (End-to-end test)');
  await expect(strip.getByRole('link')).toHaveCount(0);
  await expect(doctor.getByRole('button', { name: 'Chatbot paused for all families' })).toBeVisible();

  await page.getByRole('button', { name: 'Turn back on for everyone' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Turn back on' }).click();
  await expect(page.getByRole('heading', { name: 'Running for all families' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Chatbot paused' })).toHaveCount(0);
});

test('the page is for administrators only', async ({ page }) => {
  await signIn(page, 'doctor', '/admin');
  const response = await page.goto('/availability');
  expect(response?.status()).toBe(403);
});
