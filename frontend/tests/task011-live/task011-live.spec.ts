import { expect, test } from '@playwright/test'

test('real HTTP collection chain and deterministic goodput delivery stay separated', async ({
  page,
}) => {
  await page.goto('/')

  await page.locator('#research-query').fill('还缺什么公开材料才能判断？')
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByRole('button', { name: /提交追问/ })).toBeVisible()
  await expect(page.getByText(/待审候选/)).toBeVisible()
  await expect(page.getByText('UNREVIEWED_MARKER_TASK011_LIVE')).toHaveCount(0)

  await page.getByRole('link', { name: '新建研究' }).click()
  await expect(page.getByRole('heading', { name: 'AI 算力研究工作台' })).toBeVisible()

  await page.locator('#research-query').fill(
    '这次实际达标速率是多少，能证明达到最大容量吗？另说明两项门槛的含义。',
  )
  await page.getByRole('button', { name: /开始研究/ }).click()
  await expect(page.getByRole('button', { name: /提交追问/ })).toBeVisible()
  await expect(page.getByText(/goodput_v1 = 8\.2 request\/s/)).toBeVisible()
  await expect(page.getByText(/仅凭边际计数可推得的界限：7\.5–8\.5 request\/s/)).toBeVisible()
  await expect(page.getByText(/门槛A：请求时延与交付质量同时达标/)).toBeVisible()
  await expect(page.getByText(/门槛B：吞吐门槛与质量门槛同时达标/)).toBeVisible()
  await expect(page.getByText('WRONG_TEXT_SHOULD_NOT_SURVIVE')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: '受控计算 · goodput_v1' }).first()).toBeVisible()
  await expect(page.getByText(/joint_successes \/ duration_seconds/)).toBeVisible()
})
