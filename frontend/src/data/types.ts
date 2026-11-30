/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type EvidenceCriteria = {
  所属项目: string
  测试钻孔: string
  测试类型: string
  深度下限: number
  深度上限: number
  区间表达式: string
}

export type EvidenceItem = {
  id: number
  测试编号: string
  所属项目: string
  测试钻孔: string
  测试类型: string
  测试深度: number
  测试结果: string
  操作人: string
  测试日期: string
  status: string
  qualified: boolean
  ineligible_reason: string
  review_state?: '新增' | '已复核'
}

export type BoundaryExclusion = {
  测试编号: string
  测试深度: number
  说明: string
}

export type EvidenceReceipt = {
  frozen: boolean
  message?: string
  receipt_no?: number
  criteria: EvidenceCriteria | null
  items: EvidenceItem[]
  total?: number
  item_ids?: number[]
  right_boundary_excluded?: BoundaryExclusion[]
  queried_at?: string
}

export type EvidenceQuery = {
  所属项目: string
  测试钻孔: string
  测试类型: string
  深度下限: number | string
  深度上限: number | string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
