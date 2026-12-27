import { expect, test } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'

function latestPlannerLog(logPath: string): Record<string, unknown> {
  const entries = readFileSync(logPath, 'utf8')
    .trim()
    .split(/\r?\n/)
    .filter(Boolean)
    .map((line) => JSON.parse(line) as Record<string, unknown>)
  const planner = entries.filter((entry) => entry.stage === 'planner')
  return planner[planner.length - 1]
}

test('real browser -> proxy -> FastAPI preserves and resets the verified result', async ({
  page,
  context,
  browser,
}) => {
  const probeLog = process.env.TASK003A_PROBE_LOG
  const refFile = process.env.TASK003A_REF_FILE
  expect(probeLog).toBeTruthy()
  expect(refFile).toBeTruthy()
  const requests: Record<string, unknown>[] = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().includes('/api/v1/research/run')) {
      requests.push(request.postDataJSON() as Record<string, unknown>)
    }
  })

  await page.goto('/')
  await page.locator('#research-query').fill(
    '请根据显存至少80GB、功耗优先和价格优先推荐候选。',
  )
  const firstResponsePromise = page.waitForResponse(
    (response) => response.url().includes('/api/v1/research/run') && response.status() === 200,
  )
  await page.getByRole('button', { name: /开始研究/ }).click()
  const firstResponse = await firstResponsePromise
  const firstBody = await firstResponse.json()
  const resultRef = firstBody.result_ref as string
  writeFileSync(refFile!, resultRef, 'utf8')
  expect(resultRef).toMatch(/^result_/)
  expect(
    firstBody.recommendation.candidates.map(
      (item: { rank: number; name: string }) => [item.rank, item.name],
    ),
  ).toEqual([
    [1, 'Task003A A'],
    [2, 'Task003A B'],
    [2, 'Task003A C'],
    [4, 'Task003A D'],
  ])

  const cards = page.locator('.recommendation-card')
  await expect(cards).toHaveCount(4)
  await expect(cards.nth(0)).toContainText('Task003A A')
  await expect(cards.nth(1)).toContainText('Task003A B')
  await expect(cards.nth(1)).toContainText('并列推荐')
  await expect(cards.nth(2)).toContainText('Task003A C')
  await expect(cards.nth(2)).toContainText('并列推荐')
  await expect(cards.nth(3)).toContainText('Task003A D')

  for (const query of ['列表第二个', '并列第二的两个']) {
    await page.locator('#research-query').fill(query)
    const responsePromise = page.waitForResponse(
      (response) => response.url().includes('/api/v1/research/run') && response.status() === 200,
    )
    await page.getByRole('button', { name: /提交追问/ }).click()
    await responsePromise
    expect(requests[requests.length - 1].previous_result_ref).toBe(resultRef)
    const planner = latestPlannerLog(probeLog!)
    expect(planner.query).toBe(query)
    expect(planner.history_present).toBe(true)
    expect(
      (planner.history as { display_order: Array<Record<string, unknown>> }).display_order.map(
        (item) => [item.position, item.rank, item.name],
      ),
    ).toEqual([
      [1, 1, 'Task003A A'],
      [2, 2, 'Task003A B'],
      [3, 2, 'Task003A C'],
      [4, 4, 'Task003A D'],
    ])
  }

  const explicitResponse = await context.request.post('/api/v1/recommendations/run', {
    data: {
      query: '显式推荐入口续接',
      recommendation_context: {
        session_id: 'task003a-browser-explicit',
        target_entity_type: 'product',
        ask_if_underspecified: false,
        candidate_limit: 10,
        hard_constraints: [
          {
            attribute_key: 'memory_capacity_gb',
            operator: 'gte',
            value: 80,
            unit: 'GB',
          },
        ],
      },
    },
  })
  expect(explicitResponse.status()).toBe(200)
  const explicitBody = await explicitResponse.json()
  const explicitRef = explicitBody.result_ref as string
  expect(explicitRef).toMatch(/^result_/)
  const explicitContinuation = await context.request.post('/api/v1/research/run', {
    data: {
      query: '继续显式入口的榜单',
      conversation_history: [],
      previous_result_ref: explicitRef,
    },
  })
  expect(explicitContinuation.status()).toBe(200)
  expect(latestPlannerLog(probeLog!).history_present).toBe(true)

  const resetPromise = page.waitForResponse((response) =>
    response.url().includes('/api/v1/research/session/reset')
  )
  await page.getByRole('link', { name: '新建研究' }).click()
  expect((await resetPromise).status()).toBe(200)
  await expect(page.getByRole('heading', { name: 'AI 算力研究工作台' })).toBeVisible()

  const replayBody = {
    query: '重置后重放旧线索',
    conversation_history: [],
    constraints: { must_include_evidence: true },
    previous_result_ref: resultRef,
  }
  const replay = await context.request.post('/api/v1/research/run', { data: replayBody })
  expect(replay.status()).toBe(200)
  expect(latestPlannerLog(probeLog!).history_present).toBe(false)

  const independent = await browser.newContext({ baseURL: 'http://127.0.0.1:5173' })
  try {
    const isolated = await independent.request.post('/api/v1/research/run', {
      data: replayBody,
    })
    expect(isolated.status()).toBe(200)
    expect(latestPlannerLog(probeLog!).history_present).toBe(false)
  } finally {
    await independent.close()
  }
})
