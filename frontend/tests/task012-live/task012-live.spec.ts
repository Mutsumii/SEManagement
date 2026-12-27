import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type APIResponse, type Page } from '@playwright/test'

interface Trace {
  requests: Array<{
    number: number
    query: string
    roles: Record<string, number>
    actions: Record<string, number>
    status: string
  }>
  counts: Record<string, number>
  candidate_statuses: Record<string, number>
  source_version: string
}

interface Candidate {
  candidate_id: string
  candidate_type: string
  review_status: string
  payload: {
    entity?: { entity_id: string; name: string; attributes: Array<{ value: number }> }
    evidence?: { evidence_id: string }
    value?: number
  }
}

const tracePath = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  '../../test-results/task012-trace.json',
)
const traceRows: Array<Record<string, unknown>> = []

function writeTrace(): void {
  fs.mkdirSync(path.dirname(tracePath), { recursive: true })
  fs.writeFileSync(tracePath, JSON.stringify(traceRows, null, 2))
}

function countDelta(
  before: Record<string, number>,
  after: Record<string, number>,
) {
  return Object.fromEntries(
    Object.keys(after).map((key) => [key, (after[key] ?? 0) - (before[key] ?? 0)]),
  )
}

async function readTrace(page: Page): Promise<Trace> {
  const response = await page.request.get('http://127.0.0.1:8101/trace')
  expect(response.ok()).toBeTruthy()
  return (await response.json()) as Trace
}

async function runResearch(page: Page, label: string, query: string) {
  const before = await readTrace(page)
  await page.locator('#research-query').fill(query)
  const responsePromise = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' &&
      response.url().endsWith('/api/v1/research/run'),
  )
  await page.getByRole('button', { name: /开始研究|提交追问/ }).click()
  const response = await responsePromise
  const body = await response.json()
  await expect(page.getByRole('button', { name: /提交追问/ })).toBeVisible()
  const after = await readTrace(page)
  const modelRequest = after.requests[after.requests.length - 1]
  const row = {
    kind: 'research',
    label,
    query,
    http_status: response.status(),
    response_status: body.status,
    summary: body.summary,
    section_titles: (body.sections ?? []).map(
      (section: { title: string }) => section.title,
    ),
    warnings_count: (body.warnings ?? []).length,
    citations_count: (body.citations ?? []).length,
    public_steps: (body.steps ?? []).length,
    roles: modelRequest?.roles ?? {},
    actions: modelRequest?.actions ?? {},
    db_delta: countDelta(before.counts, after.counts),
    candidate_statuses: after.candidate_statuses,
  }
  traceRows.push(row)
  writeTrace()
  return { body, row }
}

async function reviewPost(
  page: Page,
  label: string,
  url: string,
  data: Record<string, unknown>,
): Promise<APIResponse> {
  const before = await readTrace(page)
  const response = await page.request.post(url, { data })
  const after = await readTrace(page)
  traceRows.push({
    kind: 'review',
    label,
    method: 'POST',
    path: url,
    http_status: response.status(),
    ok: response.ok(),
    roles: {},
    actions: { review_request: 1 },
    db_delta: countDelta(before.counts, after.counts),
    candidate_statuses: after.candidate_statuses,
  })
  writeTrace()
  return response
}

async function newResearch(page: Page): Promise<void> {
  const link = page.getByRole('link', { name: '新建研究' })
  if (await link.isVisible()) {
    await link.click()
    await expect(
      page.getByRole('heading', { name: 'AI 算力研究工作台' }),
    ).toBeVisible()
  }
}

async function pendingCandidates(page: Page): Promise<Candidate[]> {
  const response = await page.request.get(
    '/api/v1/admin/knowledge-candidates?status=pending',
  )
  expect(response.ok()).toBeTruthy()
  return ((await response.json()).data.items ?? []) as Candidate[]
}

test('one collected report is reviewed, versioned, calculated and withdrawn', async ({
  page,
}) => {
  await page.goto('/')
  const first = await runResearch(page, 'initial-collection', '补齐同一报告里的容量观察')
  expect(first.row.db_delta.document_snapshots).toBe(1)
  expect(first.row.db_delta.knowledge_candidates).toBeGreaterThanOrEqual(4)
  expect(first.row.roles.planner).toBe(1)
  expect(first.row.roles.collector).toBe(4)
  await expect(page.getByText(/待审候选/).first()).toBeVisible()

  let candidates = await pendingCandidates(page)
  const context = candidates.filter((item) => item.candidate_type === 'context')
  expect(context.length).toBeGreaterThanOrEqual(2)
  const entities = candidates.filter(
    (item) =>
      item.candidate_type === 'entity' &&
      /Collected Device [ABC]$/.test(item.payload.entity?.name ?? ''),
  )
  expect(entities).toHaveLength(3)
  const rejected = entities.find(
    (item) => item.payload.entity?.name === 'Task011 Collected Device C',
  )!
  const rejectedResponse = await reviewPost(
    page,
    'reject-candidate-c',
    `/api/v1/admin/knowledge-candidates/${rejected.candidate_id}/reject`,
    { reviewed_by: 'task012-reviewer', reason: 'synthetic rejection case' },
  )
  expect(rejectedResponse.ok()).toBeTruthy()
  const pendingAfterReject = await pendingCandidates(page)

  await newResearch(page)
  const retry = await runResearch(
    page,
    'same-content-retry',
    '同一报告重试不重复入库',
  )
  expect(retry.body.summary).toContain('未形成新增候选')
  expect(retry.row.db_delta.knowledge_candidates).toBe(0)
  expect(retry.row.db_delta.document_snapshots).toBe(0)
  expect(retry.row.db_delta.material_action_receipts).toBe(1)
  candidates = await pendingCandidates(page)
  expect(candidates).toHaveLength(pendingAfterReject.length)
  const rejectedAfter = await page.request.get(
    `/api/v1/admin/knowledge-candidates/${rejected.candidate_id}`,
  )
  expect((await rejectedAfter.json()).data.review_status).toBe('rejected')

  for (const item of candidates.filter(
    (candidate) => candidate.candidate_type === 'context',
  )) {
    const accepted = await reviewPost(
      page,
      `accept-context-${item.candidate_id.slice(-8)}`,
      `/api/v1/admin/knowledge-candidates/${item.candidate_id}/accept`,
      { reviewed_by: 'task012-reviewer' },
    )
    expect(accepted.ok()).toBeTruthy()
  }
  for (const item of entities.filter(
    (candidate) =>
      candidate.payload.entity?.name !== 'Task011 Collected Device C',
  )) {
    const entityId = item.payload.entity!.entity_id
    const accepted = await reviewPost(
      page,
      `accept-${entityId}`,
      `/api/v1/admin/knowledge-candidates/${item.candidate_id}/accept`,
      { reviewed_by: 'task012-reviewer' },
    )
    expect(accepted.ok()).toBeTruthy()
    const published = await reviewPost(
      page,
      `publish-${entityId}-v1`,
      `/api/v1/admin/entities/${entityId}/publish`,
      {
        reviewed_by: 'task012-reviewer',
        review_note: 'same snapshot and locator reviewed',
      },
    )
    expect(published.ok()).toBeTruthy()
  }

  await newResearch(page)
  const initialValue = await runResearch(
    page,
    'calculate-v1',
    '计算同一报告两款设备的容量差',
  )
  expect(initialValue.body.summary).toContain('difference = 16 GB')
  await expect(page.getByText(/difference = 16 GB/)).toBeVisible()
  await expect(page.getByText('WRONG_TEXT_SHOULD_NOT_SURVIVE')).toHaveCount(0)

  const sourceChange = await page.request.post('http://127.0.0.1:8101/source', {
    data: { version: 'offline-v2' },
  })
  expect(sourceChange.ok()).toBeTruthy()
  const collectedV2 = await runResearch(
    page,
    'collect-v2',
    '来源更新后形成新候选',
  )
  expect(collectedV2.row.db_delta.document_snapshots).toBe(1)
  expect(collectedV2.row.db_delta.knowledge_candidates).toBeGreaterThanOrEqual(2)
  await expect(page.getByText(/待审候选/).first()).toBeVisible()

  candidates = await pendingCandidates(page)
  const candidateB = candidates.find(
    (item) =>
      item.candidate_type === 'entity' &&
      item.payload.entity?.name === 'Task011 Collected Device B',
  )!
  expect(candidateB).toBeTruthy()
  expect(candidateB.payload.entity!.attributes[0].value).toBe(84)
  const newEvidenceId = candidateB.payload.evidence!.evidence_id
  const publicBefore = await page.request.get(
    '/api/v1/knowledge/entities/product-task011-collected-device-b',
  )
  const publicBeforeBody = await publicBefore.json()
  expect(publicBeforeBody.data.version).toBe(1)
  expect(publicBeforeBody.data.attributes[0].value).toBe(96)
  expect(
    (await page.request.get(`/api/v1/evidence/${newEvidenceId}`)).status(),
  ).toBe(404)

  const beforePublish = await runResearch(
    page,
    'calculate-before-v2-publish',
    '更新发布前旧结论不变',
  )
  expect(beforePublish.body.summary).toContain('difference = 16 GB')

  for (const item of candidates.filter(
    (candidate) => candidate.candidate_type === 'context',
  )) {
    const accepted = await reviewPost(
      page,
      `accept-context-v2-${item.candidate_id.slice(-8)}`,
      `/api/v1/admin/knowledge-candidates/${item.candidate_id}/accept`,
      { reviewed_by: 'task012-reviewer' },
    )
    expect(accepted.ok()).toBeTruthy()
  }
  const acceptedB = await reviewPost(
    page,
    'accept-device-b-v2',
    `/api/v1/admin/knowledge-candidates/${candidateB.candidate_id}/accept`,
    { reviewed_by: 'task012-reviewer' },
  )
  expect(acceptedB.ok()).toBeTruthy()
  expect(
    (
      await (
        await page.request.get(
          '/api/v1/knowledge/entities/product-task011-collected-device-b',
        )
      ).json()
    ).data.attributes[0].value,
  ).toBe(96)
  const publishedB = await reviewPost(
    page,
    'publish-device-b-v2',
    '/api/v1/admin/entities/product-task011-collected-device-b/publish',
    {
      reviewed_by: 'task012-reviewer',
      review_note: 'publish reviewed source v2 candidate',
    },
  )
  expect(publishedB.ok()).toBeTruthy()
  const publicAfter = await page.request.get(
    '/api/v1/knowledge/entities/product-task011-collected-device-b',
  )
  const publicAfterBody = await publicAfter.json()
  expect(publicAfterBody.data.version).toBe(2)
  expect(publicAfterBody.data.attributes[0].value).toBe(84)
  expect(
    (await page.request.get(`/api/v1/evidence/${newEvidenceId}`)).status(),
  ).toBe(200)

  const afterPublish = await runResearch(
    page,
    'calculate-after-v2-publish',
    '更新发布后重新计算',
  )
  expect(afterPublish.body.summary).toContain('difference = 4 GB')
  await expect(page.getByText(/difference = 4 GB/)).toBeVisible()

  const deliveryWithdrawal = await runResearch(
    page,
    'delivery-time-withdrawal',
    '交付前撤回复核',
  )
  const deliveryText =
    deliveryWithdrawal.body.summary +
    '\n' +
    deliveryWithdrawal.body.sections
      .map(
        (section: { title: string; content: string }) =>
          `${section.title}\n${section.content}`,
      )
      .join('\n')
  expect(deliveryText).toContain('原派生数值已撤回')
  expect(deliveryText).toContain('仍有效的独立观察')
  expect(deliveryText).toContain(
    'Task011 Collected Device A.memory_capacity_gb = 80 GB',
  )
  expect(deliveryText).not.toContain('4 GB')
  expect(deliveryText).not.toContain('STALE_DIFFERENCE_MUST_NOT_SURVIVE')
  expect(deliveryWithdrawal.row.response_status).toBe('partial')
  const deliveryTurn = page.locator('.conversation-turn').last()
  await expect(deliveryTurn).toContainText('仍有效的独立观察')
  await expect(deliveryTurn).toContainText('80 GB')
  await expect(deliveryTurn).not.toContainText('4 GB')

  const followUp = await runResearch(
    page,
    'follow-up-after-withdrawal',
    '撤回后下一轮追问',
  )
  const followUpText =
    followUp.body.summary +
    '\n' +
    followUp.body.sections
      .map(
        (section: { title: string; content: string }) =>
          `${section.title}\n${section.content}`,
      )
      .join('\n')
  expect(followUpText).toContain('受控计算未完成')
  expect(followUpText).toContain('独立已核实观察')
  expect(followUpText).toContain(
    'Task011 Collected Device A.memory_capacity_gb = 80 GB',
  )
  expect(followUpText).not.toContain('4 GB')
  expect(followUpText).not.toContain('STALE_DIFFERENCE_MUST_NOT_SURVIVE')
  expect(followUp.row.response_status).toBe('partial')
  const latestTurn = page.locator('.conversation-turn').last()
  await expect(latestTurn).toContainText('独立已核实观察')
  await expect(latestTurn).toContainText('80 GB')
  await expect(latestTurn).not.toContainText('4 GB')
  await expect(
    page.locator('.conversation-turn').filter({ hasText: 'difference = 4 GB' }),
  ).toHaveCount(1)

  expect(traceRows.filter((row) => row.kind === 'research')).toHaveLength(8)
  expect(
    traceRows.filter((row) => row.kind === 'review').length,
  ).toBeGreaterThanOrEqual(8)
})
