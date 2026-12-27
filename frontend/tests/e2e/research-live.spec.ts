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

test('recommendation mode renders structured requirement results', async ({ page }) => {
  await page.goto('/')
  await page.locator('#research-query').fill(
    '为70B大模型推理选择显存至少80GB、功耗不超过750W、优先低功耗的方案。',
  )
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().includes('/api/v1/research/run')
      && response.request().method() === 'POST',
    { timeout: 120_000 },
  )
  await page.getByRole('button', { name: /开始研究/ }).click()
  const response = await responsePromise
  expect(response.status()).toBe(200)
  const body = await response.json()
  expect(body.recommendation.status).toBe('ranked')
  expect(body.recommendation.candidates.length).toBeGreaterThan(0)
  expect(body.result_ref).toMatch(/^result_/)
  await expect(page.getByRole('heading', { name: '智能推荐' })).toBeVisible()
  await expect(page.getByText(body.recommendation.candidates[0].name, { exact: true }).first()).toBeVisible()
  await expect(page.getByText('显存容量不低于 80 GB')).toBeVisible()
  await expect(page.getByText('并列推荐', { exact: true })).toHaveCount(2)
  await expect(page.getByRole('button', { name: '更重视显存' })).toBeVisible()
  await expect(page.getByRole('button', { name: '更重视低功耗' })).toBeVisible()
  const feedbackPromise = page.waitForResponse(
    (feedback) =>
      feedback.url().includes('/api/v1/research/feedback')
      && feedback.request().method() === 'POST',
    { timeout: 30_000 },
  )
  await page.getByRole('button', { name: '更重视低功耗' }).click()
  expect((await feedbackPromise).status()).toBe(200)
  await expect(page.getByText('会话偏好已更新，下一轮推荐会应用该偏好。')).toBeVisible()
  const memoryRow = page.getByRole('row', { name: /memory_capacity_gb/ })
  await expect(memoryRow).toContainText('80')
  await expect(memoryRow).not.toContainText('未找到可靠数据')
  await expect(page.getByText('信息缺口与警告')).toHaveCount(0)

  await page.locator('#research-query').fill('列表第二个')
  const followupPromise = page.waitForResponse(
    (response) =>
      response.url().includes('/api/v1/research/run')
      && response.request().method() === 'POST',
    { timeout: 30_000 },
  )
  await page.getByRole('button', { name: /提交追问/ }).click()
  const followupResponse = await followupPromise
  expect(followupResponse.status()).toBe(200)
  const followupRequest = followupResponse.request().postDataJSON()
  expect(followupRequest.previous_result_ref).toBe(body.result_ref)
  expect(followupRequest.query).toBe('列表第二个')
})

test('natural language explanation is handled by agent research', async ({ page }) => {
  await page.goto('/')
  await page.locator('#research-query').fill('为什么选择 NVIDIA H100 SXM？')
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().includes('/api/v1/research/run')
      && response.request().method() === 'POST',
    { timeout: 120_000 },
  )
  await page.getByRole('button', { name: /开始研究/ }).click()
  const response = await responsePromise
  expect(response.status()).toBe(200)
  const body = await response.json()
  expect(body.recommendation ?? null).toBeNull()
  expect(body.summary.length).toBeGreaterThan(20)
  await expect(page.getByRole('heading', { name: '研究结果' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '智能推荐' })).toHaveCount(0)
  await expect(page.getByText('工具执行记录')).toHaveCount(0)
})

test('knowledge page exposes controlled data source update tab', async ({ page }) => {
  await page.goto('/#/knowledge')
  await page.getByRole('button', { name: '数据源更新' }).click()
  await expect(page.getByRole('heading', { name: '受控数据源更新' })).toBeVisible()
  await expect(page.getByText('NVIDIA Dynamo Documentation', { exact: false }).first()).toBeVisible()
})
