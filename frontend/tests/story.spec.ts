import { test, expect } from '@playwright/test';

test('anchored story visits healthy and failing services without skipping shared timestamps', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('/');
  await expect(page.locator('.cloud-node')).toHaveCount(6);
  await page.getByRole('button', { name: 'Templates', exact: true }).click();
  await page.getByRole('button', { name: /Elastic web tier/ }).click();
  await page.getByRole('button', { name: /Traffic surge/ }).click();
  await page.getByRole('button', { name: 'Run simulation' }).click();
  const bubble = page.locator('.story-bubble');
  await expect(bubble).toHaveCount(1);
  await page.getByRole('button', { name: 'Pause story', exact: true }).click();
  await expect(bubble).toContainText('Before the fault');
  await page.getByRole('button', { name: 'Next service', exact: true }).click();
  await expect(bubble).toContainText('Traffic surge hits here');
  await expect(bubble).toContainText('EC2 autoscaling group');
  await expect(bubble).toContainText('FAILING');
  await expect(bubble).toContainText('Capacity is starting');
  await expect(page.locator('[data-id="n2"] .node-status')).toHaveCSS('background-color', 'rgb(254, 226, 226)');
  await page.waitForTimeout(750);
  const box = await bubble.boundingBox();
  expect(box!.x).toBeGreaterThan(0); expect(box!.x + box!.width).toBeLessThan(1440);
  await page.screenshot({path:'../artifacts/story-bubble.png',fullPage:true});
  const visited = new Set<string>();
  for (let i=0; i<12; i++) {
    visited.add(await bubble.locator('.story-service').innerText());
    await page.getByRole('button', { name: 'Next service', exact: true }).click();
  }
  expect(visited.size).toBe(6);
  await page.getByLabel('Simulation timeline').fill('33');
  await expect(bubble).toContainText('Checking recovery');
  await page.getByLabel('Follow story').uncheck();
  await expect(bubble).toHaveCount(0);
  await page.getByLabel('Follow story').check();
  await expect(bubble).toHaveCount(1);
  await page.setViewportSize({width:390,height:844});
  await page.getByLabel('Simulation timeline').fill('3');
  await page.waitForTimeout(750);
  const mobile = await bubble.boundingBox();
  expect(mobile!.x).toBeGreaterThanOrEqual(0);
  expect(mobile!.x + mobile!.width).toBeLessThanOrEqual(390);
  expect(mobile!.y).toBeGreaterThanOrEqual(0);
  await page.screenshot({path:'../artifacts/story-mobile.png',fullPage:true});
  expect(errors).toEqual([]);
});
