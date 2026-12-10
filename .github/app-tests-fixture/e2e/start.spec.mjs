import { test, expect } from '@playwright/test';

test('a press job starts', async ({ page }) => {
  await page.setContent(`
    <p id="state">Waiting</p>
    <button onclick="document.getElementById('state').textContent = 'Running'">Start press job</button>
  `);
  await page.getByRole('button', { name: 'Start press job' }).click();
  await expect(page.locator('#state')).toHaveText('Running');
});
