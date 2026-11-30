import {test,expect} from '@playwright/test';
test('runtime picker excludes CDN/database and project assigns artifact roles',async({page})=>{
 await page.goto('/');await expect(page.locator('.cloud-node')).toHaveCount(6);
 await page.getByRole('button',{name:'Code lab',exact:true}).click();
 const options=page.getByLabel('Code service').locator('option');
 await expect(options).toHaveCount(1);await expect(options).toHaveText(['ECS / Fargate']);
 await page.getByRole('button',{name:'Close',exact:true}).click();
 await page.getByRole('button',{name:'Clothing store',exact:true}).click();
 await expect(page.getByLabel('Clothing store project')).toContainText('PostgreSQL schema and seed data');
 await page.getByLabel('Project file').selectOption('db/001_schema.sql');
 await expect(page.locator('.code-lab pre')).toContainText('CREATE TABLE orders');
 await page.getByRole('button',{name:'Load project architecture'}).click();
 await expect(page.locator('.cloud-node')).toHaveCount(5);
 await expect(page.locator('[data-id="threadline-3"]')).toContainText('Application runtime');
 await expect(page.locator('[data-id="threadline-4"]')).toContainText('PostgreSQL schema');
 await page.getByRole('button',{name:'Code lab',exact:true}).click();
 await expect(page.getByLabel('Code service').locator('option')).toHaveText(['Threadline API · EC2 autoscaling']);
});
