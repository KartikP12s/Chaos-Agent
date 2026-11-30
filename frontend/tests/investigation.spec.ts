import {test,expect} from '@playwright/test';
test('clothing architecture groups compute and investigates real application paths',async({page})=>{
 await page.goto('/');await expect(page.locator('.cloud-node')).toHaveCount(6);
 await page.getByRole('button',{name:'Clothing store',exact:true}).click();
 await page.getByRole('button',{name:'Load project architecture'}).click();
 const api=page.locator('[data-id="threadline-3"]');
 await expect(api.locator('.replica-instance.running')).toHaveCount(2);
 await api.getByRole('button',{name:/Investigate application/}).click();
 const dialog=page.getByRole('dialog',{name:'Service investigation'});
 await expect(dialog).toContainText('/api/login');
 await expect(dialog).toContainText('/api/checkout');
 await expect(dialog).toContainText('Database call inside a loop');
 await expect(dialog).toContainText('password');
 await page.screenshot({path:'../artifacts/application-investigation.png',fullPage:true});
});
