import { expect, test } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const resultDir = fileURLToPath(
  new URL('../../../evaluation/results/', import.meta.url),
)

test('live research response is rendered consistently in the browser', async ({ page }, testInfo) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'AI 算力研究工作台' })).toBeVisible()

  await page.locator('#research-query').fill(
    '请比较 NVIDIA H100 和 NVIDIA H200 的显存容量、显存带宽和功耗，缺失项不要补 0。',
  )
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().includes('/api/v1/research/run')
      && response.request().method() === 'POST',
    { timeout: 190_000 },
  )
  await page.getByRole('button', { name: /开始研究/ }).click()

  const response = await responsePromise
  expect(response.status()).toBe(200)
  const body = await response.json()
  expect(['completed', 'partial']).toContain(body.status)
  expect(body.steps.length).toBeGreaterThan(0)
  expect(body.comparison.columns.length).toBeGreaterThanOrEqual(2)
  expect(body.comparison.rows.length).toBeGreaterThan(0)

  await expect(page.getByText('研究结果', { exact: true })).toBeVisible()
  await expect(page.locator('.report-summary')).toContainText(body.summary.slice(0, 30))
  await expect(page.locator('.report-header .tag')).toHaveText(
    body.status === 'completed' ? '已完成' : '部分完成',
  )

  for (const column of body.comparison.columns) {
    await expect(
      page.getByRole('columnheader').filter({ hasText: column.name }).first(),
    ).toBeVisible()
  }
  for (const row of body.comparison.rows) {
    await expect(
      page.getByRole('rowheader').filter({ hasText: row.display_name }).first(),
    ).toBeVisible()
  }

  const repeat = testInfo.repeatEachIndex + 1
  const resultPath = fileURLToPath(
    new URL(
      `../../../evaluation/results/e2e-browser-${repeat}.json`,
      import.meta.url,
    ),
  )
  mkdirSync(resultDir, { recursive: true })
  writeFileSync(
    resultPath,
    `${JSON.stringify({
      generated_at: new Date().toISOString(),
      cases: [
        {
          case_id: 'E2E-A',
          repeat,
          status: 'PASS',
          http_status: response.status(),
          agent_status: body.status,
          summary_prefix: body.summary.slice(0, 120),
          comparison_columns: body.comparison.columns.map(
            (column: { entity_id: string; name: string }) => column.entity_id,
          ),
          comparison_rows: body.comparison.rows.map(
            (row: { dimension: string }) => row.dimension,
          ),
          checks: [
            'response summary rendered',
            'research status rendered',
            'comparison columns rendered',
            'comparison dimensions rendered',
          ],
        },
      ],
    }, null, 2)}\n`,
    'utf8',
  )
})
