import type { Value } from './types/contracts'

export const entityTypes = { industry: '产业', product: '产品', technology: '技术' }
export const entityStatuses = { draft: '草稿', pending_review: '待审核', published: '已发布', archived: '已归档' }
export const researchStatuses = { completed: '已完成', partial: '部分完成', failed: '研究失败' }
export const planStatuses = { planned: '已规划', in_progress: '执行中', completed: '已完成', skipped: '已跳过', failed: '失败' }
export const stepStatuses = { succeeded: '成功', failed: '失败', skipped: '已跳过' }
export const toolNames = {
  search_knowledge: '检索知识库', get_entity: '查询实体属性', get_evidence: '定位来源证据',
  compare_entities: '比较对象', recommend_entities: '需求筛选与推荐',
}

export function formatValue(value: Value | null | undefined): string {
  if (value == null) return '—'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

export function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return value
  return new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeZone: 'Asia/Shanghai' }).format(date)
}

export function webUrl(value: string | null | undefined): string | null {
  if (!value) return null
  try {
    const url = new URL(value)
    return ['https:', 'http:'].includes(url.protocol) ? url.href : null
  } catch {
    return null
  }
}
