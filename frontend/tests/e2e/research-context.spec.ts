import { expect, test } from '@playwright/test'
import responseFixture from '../../../contracts/examples/agent-response.json' with { type: 'json' }

test('research requests carry and reset the server-issued result reference', async ({ page }) => {
  const requests: Record<string, unknown>[] = []
  let resetCalls = 0

  await page.route('**/api/v1/research/run', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    requests.push(body)
    const resultRef = requests.length === 1 ? 'result_frontend_1' : null
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ...responseFixture,
        task_id: `task_frontend_${requests.length}`,
        query: body.query,
        result_ref: resultRef,
      }),
    })
  })

  await page.route('**/api/v1/research/session/reset', async (route) => {
    resetCalls += 1
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ok: true,
        data: { reset: true },
        request_id: 'req_frontend_reset',
      }),
    })
  })

  await page.goto('/')
  await page.locator('#research-query').fill('第一次研究')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByRole('button', { name: /提交追问/ })).toBeVisible()

  await page.locator('#research-query').fill('第二次追问')
  await page.getByRole('button', { name: /提交追问/ }).click()
  await expect.poll(() => requests.length).toBe(2)
  await expect(page.getByRole('button', { name: /提交追问/ })).toBeVisible()

  await page.locator('#research-query').fill('一个无关的新话题')
  await page.getByRole('button', { name: /提交追问/ }).click()
  await expect.poll(() => requests.length).toBe(3)

  expect(requests[0].recommendation_context).toBeUndefined()
  expect(requests[0].previous_result_ref).toBeUndefined()
  expect(requests[1].previous_result_ref).toBe('result_frontend_1')
  expect(requests[2].previous_result_ref).toBe('result_frontend_1')

  await page.getByRole('link', { name: '新建研究' }).click()
  await expect.poll(() => resetCalls).toBe(1)
  await expect(page.getByRole('heading', { name: 'AI 算力研究工作台' })).toBeVisible()

  await page.locator('#research-query').fill('重置后的新问题')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect.poll(() => requests.length).toBe(4)
  expect(requests[3].previous_result_ref).toBeUndefined()
})

test('failed reset keeps the old ref visible with retry instead of claiming success', async ({ page }) => {
  const requests: Record<string, unknown>[] = []
  let resetAttempts = 0

  await page.route('**/api/v1/research/run', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    requests.push(body)
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ...responseFixture,
        task_id: `task_retry_${requests.length}`,
        query: body.query,
        result_ref: requests.length === 1 ? 'result_retry_1' : null,
      }),
    })
  })

  await page.route('**/api/v1/research/session/reset', async (route) => {
    resetAttempts += 1
    if (resetAttempts === 1) {
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({
          ok: false,
          error: {
            code: 'RESET_UNAVAILABLE',
            message: '会话重置失败，请重试',
            details: [],
          },
          request_id: 'req_reset_fail',
        }),
      })
      return
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ok: true,
        data: { reset: true },
        request_id: 'req_reset_ok',
      }),
    })
  })

  await page.goto('/')
  await page.locator('#research-query').fill('保留中的旧问题')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByRole('button', { name: /提交追问/ })).toBeVisible()

  await page.getByRole('link', { name: '新建研究' }).click()
  await expect.poll(() => resetAttempts).toBe(1)
  await expect(page.getByText('会话重置失败，请重试')).toBeVisible()
  await expect(page.getByText('保留中的旧问题').first()).toBeVisible()

  await page.getByRole('link', { name: '新建研究' }).click()
  await expect.poll(() => resetAttempts).toBe(2)
  await expect(page.getByRole('heading', { name: 'AI 算力研究工作台' })).toBeVisible()

  await page.locator('#research-query').fill('重试成功后的新问题')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect.poll(() => requests.length).toBe(2)
  expect(requests[1].previous_result_ref).toBeUndefined()
})

test('a late response after a successful reset cannot restore old content or overwrite the new ref', async ({
  page,
}) => {
  type ProbeWindow = Window & {
    __researchRequests: Record<string, unknown>[]
    __resetCalls: number
    __releaseOld: () => void
    __oldFetchSettled: boolean
  }
  await page.addInitScript(({ fixture }) => {
    const probe = window as unknown as ProbeWindow
    const nativeFetch = window.fetch.bind(window)
    const jsonResponse = (payload: unknown) =>
      new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    probe.__researchRequests = []
    probe.__resetCalls = 0
    probe.__oldFetchSettled = false
    window.fetch = async (input, init) => {
      const url =
        typeof input === 'string'
          ? input
          : input instanceof Request
            ? input.url
            : String(input)
      if (url.includes('/api/v1/research/session/reset')) {
        probe.__resetCalls += 1
        return jsonResponse({
          ok: true,
          data: { reset: true },
          request_id: 'req_reset_during_request',
        })
      }
      if (!url.includes('/api/v1/research/run')) return nativeFetch(input, init)
      const body = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>
      probe.__researchRequests.push(body)
      const sequence = probe.__researchRequests.length
      if (sequence === 1) {
        return new Promise<Response>((resolve) => {
          probe.__releaseOld = () =>
            resolve(
              jsonResponse({
                ...fixture,
                task_id: 'task_old_late',
                query: body.query,
                summary: '旧请求的迟到结果',
                sections: [],
                result_ref: 'result_old_late',
              }),
            )
        }).finally(() => {
          probe.__oldFetchSettled = true
        })
      }
      return jsonResponse({
        ...fixture,
        task_id: `task_after_reset_${sequence}`,
        query: body.query,
        summary: '重置后的新结果',
        sections: [],
        result_ref: sequence === 2 ? 'result_after_reset' : null,
      })
    }
  }, { fixture: responseFixture })

  const requests = () =>
    page.evaluate(
      () => (window as unknown as ProbeWindow).__researchRequests,
    )
  const resetCalls = () =>
    page.evaluate(() => (window as unknown as ProbeWindow).__resetCalls)

  await page.goto('/')
  await page.locator('#research-query').fill('尚未返回的旧问题')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect.poll(async () => (await requests()).length).toBe(1)

  const newResearch = page.getByRole('link', { name: '新建研究' })
  await expect(newResearch).not.toHaveAttribute('aria-disabled', 'true')
  await newResearch.click()
  await expect.poll(resetCalls).toBe(1)
  await expect(page.getByRole('heading', { name: 'AI 算力研究工作台' })).toBeVisible()

  await page.locator('#research-query').fill('重置后的新问题')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect.poll(async () => (await requests()).length).toBe(2)
  await expect(page.getByText('重置后的新结果')).toBeVisible()

  await page.evaluate(() => {
    ;(window as unknown as ProbeWindow).__releaseOld()
  })
  await page.waitForFunction(
    () => (window as unknown as ProbeWindow).__oldFetchSettled,
  )
  await page.evaluate(
    () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())),
  )
  await expect(page.getByText('旧请求的迟到结果')).toHaveCount(0)
  await expect(page.getByText('重置后的新结果')).toBeVisible()

  await page.locator('#research-query').fill('验证新引用未被覆盖')
  await page.getByRole('button', { name: /提交追问/ }).click()
  await expect.poll(async () => (await requests()).length).toBe(3)
  const sent = await requests()
  expect(sent[2].previous_result_ref).toBe('result_after_reset')
})

test('shows real elapsed time while waiting and the completed request duration', async ({ page }) => {
  await page.route('**/api/v1/research/run', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>
    await new Promise((resolve) => setTimeout(resolve, 1200))
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ...responseFixture,
        task_id: 'task_elapsed',
        query: body.query,
        result_ref: 'result_elapsed',
      }),
    })
  })

  await page.goto('/')
  await page.locator('#research-query').fill('测试真实等待时间')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByText(/已等待 .*秒/)).toBeVisible()
  await expect(page.getByText(/上一次研究请求实际耗时/)).toBeVisible({ timeout: 5000 })
  const durationText = await page.getByText(/上一次研究请求实际耗时/).textContent()
  expect(durationText).toMatch(/1\.[0-9] 秒/)
  await expect(page.getByText('这是用于接口校验的合成示例', { exact: false })).toBeVisible()
})

test('preserves the failed query and exposes an explicit retry entry', async ({ page }) => {
  let attempts = 0
  await page.route('**/api/v1/research/run', async (route) => {
    attempts += 1
    if (attempts === 1) {
      await new Promise((resolve) => setTimeout(resolve, 250))
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({
          ok: false,
          error: {
            code: 'SERVICE_UNAVAILABLE',
            message: '研究服务暂时不可用',
            details: [],
          },
          request_id: 'req_retry_probe',
        }),
      })
      return
    }
    const body = route.request().postDataJSON() as Record<string, unknown>
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        ...responseFixture,
        task_id: 'task_retry_success',
        query: body.query,
        result_ref: 'result_retry_success',
      }),
    })
  })

  await page.goto('/')
  await page.locator('#research-query').fill('失败后保留的问题')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByText('研究服务暂时不可用')).toBeVisible()
  await expect(page.locator('#research-query')).toHaveValue('失败后保留的问题')
  const retry = page.getByRole('button', { name: '重试本次研究' })
  await expect(retry).toBeVisible()
  await retry.click()
  await expect.poll(() => attempts).toBe(2)
  await expect(page.getByRole('button', { name: /提交追问/ })).toBeVisible()
  await expect(page.getByText('研究服务暂时不可用')).toHaveCount(0)
})
