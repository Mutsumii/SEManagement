import Papa from 'papaparse'
import type { Dataset, Entity } from './types/contracts'

function parseJsonObject(text: string, label: string): Record<string, unknown> {
  let value: unknown
  try {
    value = JSON.parse(text.replace(/^\uFEFF/, ''))
  } catch {
    throw new Error(`${label}的 JSON 无法解析，请检查引号和括号。`)
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error(`${label}必须是一个 JSON 对象。`)
  }
  return value as Record<string, unknown>
}

export function parseEntity(text: string): Entity {
  return parseJsonObject(text, '实体数据') as unknown as Entity
}

export async function parseImport(file: File): Promise<Dataset> {
  const content = await file.text()
  if (/\.json$/i.test(file.name)) return parseJsonObject(content, '文件') as unknown as Dataset
  if (!/\.csv$/i.test(file.name)) throw new Error('请选择 .csv 或 .json 格式的文件。')

  const data = Papa.parse<Record<string, string>>(content, { header: true, skipEmptyLines: 'greedy', delimiter: ',' })
  if (data.errors.length) {
    const issue = data.errors[0]
    throw new Error(`CSV 第 ${issue.row === undefined ? '未知' : issue.row + 2} 行解析失败（${issue.code}）。`)
  }
  if (!data.meta.fields?.includes('record_type') || !data.meta.fields.includes('data')) {
    throw new Error('CSV 表头需要包含 record_type 和 data。请参考模板。')
  }
  const records: Record<string, Record<string, unknown>[]> = { entity: [], source: [], evidence: [] }
  data.data.forEach((row, index) => {
    const kind = row.record_type.trim()
    if (!Object.hasOwn(records, kind)) throw new Error(`CSV 第 ${index + 2} 行的 record_type 必须为 entity、source 或 evidence。`)
    records[kind].push(parseJsonObject(row.data, `CSV 第 ${index + 2} 行 data`))
  })
  return { dataset_version: '1.0', entities: records.entity, sources: records.source, evidence: records.evidence } as unknown as Dataset
}
