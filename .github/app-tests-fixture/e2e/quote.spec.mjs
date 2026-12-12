import { test, expect } from '@playwright/test';

test('a supplier quote shows its total', async ({ page }) => {
  await page.setContent(`
    <label>Rolls <input id="rolls" type="number" value="0"></label>
    <output id="total">0</output>
    <script>
      document.getElementById('rolls').addEventListener('input', (e) => {
        document.getElementById('total').textContent = String(Number(e.target.value) * 12);
      });
    </script>
  `);
  await page.getByLabel('Rolls').fill('3');
  await expect(page.locator('#total')).toHaveText('36');
});
