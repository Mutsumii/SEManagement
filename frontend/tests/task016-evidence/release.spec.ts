import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import responseFixture from '../../../contracts/examples/agent-response.json' with { type: 'json' }

const screenshotDir = fileURLToPath(
  new URL('../../../../evidence/TASK-016/screenshots/', import.meta.url),
)

test.beforeAll(() => {
  mkdirSync(screenshotDir, { recursive: true })
})

test('capture full-stack scripted-model evidence screens', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'AI 算力研究工作台' })).toBeVisible()
  await page.screenshot({
    path: `${screenshotDir}/01-home.png`,
    fullPage: true,
  })

  await page.locator('#research-query').fill('还缺什么公开材料才能判断？')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByRole('button', { name: /提交追问/ })).toBeVisible()
  await expect(page.getByText(/待审候选/)).toBeVisible()
  await expect(page.getByText('UNREVIEWED_MARKER_TASK011_LIVE')).toHaveCount(0)
  await page.screenshot({
    path: `${screenshotDir}/02-controlled-collection-pending.png`,
    fullPage: true,
  })

  await page.getByRole('link', { name: '新建研究' }).click()
  await expect(
    page.getByRole('heading', { name: 'AI 算力研究工作台' }),
  ).toBeVisible()
  await page.locator('#research-query').fill(
    '这次实际达标速率是多少，能证明达到最大容量吗？另说明两项门槛的含义。',
  )
  await expect(page.getByRole('button', { name: /开始研究/ })).toBeEnabled()
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByText(/goodput_v1 = 8\.2 request\/s/)).toBeVisible()
  await page.screenshot({
    path: `${screenshotDir}/03-goodput-result.png`,
    fullPage: true,
  })

  await page.locator('.citation-button').first().click()
  await expect(page.locator('#evidence-title')).toBeVisible()
  await page.screenshot({
    path: `${screenshotDir}/04-evidence-drawer.png`,
    fullPage: true,
  })
})

test('capture narrow comparison table from frozen response fixture', async ({ page }) => {
  await page.route('**/api/v1/research/run', async (route) => {
    const request = route.request().postDataJSON() as Record<string, unknown>
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ...responseFixture,
        task_id: 'task_task016_narrow',
        query: request.query,
        result_ref: 'result_task016_narrow',
      }),
    })
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.locator('#research-query').fill('窄屏比较表验证')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByRole('heading', { name: '对象比较' })).toBeVisible()
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  )
  expect(overflow).toBeLessThanOrEqual(1)
  await page.screenshot({
    path: `${screenshotDir}/05-narrow-comparison.png`,
    fullPage: true,
  })
})
