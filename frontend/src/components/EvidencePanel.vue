<template>
  <div v-if="open" class="modal-backdrop" data-testid="evidence-modal">
    <section class="modal evidence-modal">
      <header class="evidence-head">
        <div>
          <h3>持力层测试凭据 · 分析 #{{ analysis.id }}</h3>
          <p class="page-desc">{{ analysis['分析对象'] }}（当前状态：{{ analysis.status }}）</p>
        </div>
        <button class="btn ghost" type="button" data-testid="evidence-close" @click="emit('close')">关闭</button>
      </header>

      <div v-if="receipt?.frozen" class="frozen-banner" data-testid="frozen-banner">
        分析已受理，以下为提交当时冻结采用的测试，不受后续筛选条件或候选变化影响。
      </div>

      <form v-if="!receipt?.frozen" class="filter-bar evidence-query" @submit.prevent="runQuery">
        <label class="filter-item">
          <span>所属项目</span>
          <input v-model="form['所属项目']" data-testid="ev-project" required placeholder="如 PROJ-A" />
        </label>
        <label class="filter-item">
          <span>测试钻孔</span>
          <input v-model="form['测试钻孔']" data-testid="ev-borehole" required placeholder="如 ZK-A" />
        </label>
        <label class="filter-item">
          <span>测试类型</span>
          <input v-model="form['测试类型']" data-testid="ev-type" required placeholder="如 静力触探" />
        </label>
        <label class="filter-item">
          <span>深度下限(m)</span>
          <input v-model="form['深度下限']" data-testid="ev-low" required inputmode="decimal" />
        </label>
        <label class="filter-item">
          <span>深度上限(m，不含)</span>
          <input v-model="form['深度上限']" data-testid="ev-high" required inputmode="decimal" />
        </label>
        <button class="btn primary" type="submit" data-testid="ev-query" :disabled="loading">
          {{ loading ? '检索中…' : '检索测试' }}
        </button>
      </form>

      <div v-if="receipt?.criteria" class="receipt-meta" data-testid="receipt-meta">
        <span>本次实际引用范围：<strong>{{ receipt.criteria['区间表达式'] }}</strong></span>
        <span v-if="receipt.queried_at">回执 #{{ receipt.receipt_no }} · {{ receipt.queried_at }}</span>
      </div>

      <div class="table-scroll">
        <table class="data-table evidence-table">
          <thead>
            <tr>
              <th v-if="!receipt?.frozen">选择</th>
              <th>测试编号</th>
              <th>测试深度(m)</th>
              <th>测试类型</th>
              <th>测试结果</th>
              <th>复核状态</th>
              <th>凭据资格</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in receipt?.items ?? []" :key="item.id" :data-testid="`ev-row-${item.id}`">
              <td v-if="!receipt?.frozen">
                <input
                  v-model="selected"
                  type="checkbox"
                  :value="item.id"
                  :disabled="!item.qualified"
                  :data-testid="`ev-check-${item.id}`"
                />
              </td>
              <td>{{ item['测试编号'] }}</td>
              <td>{{ item['测试深度'] }}</td>
              <td>{{ item['测试类型'] }}</td>
              <td>{{ item['测试结果'] || '—' }}</td>
              <td>
                <span v-if="receipt?.frozen" class="badge badge-muted">已冻结</span>
                <span v-else :class="['badge', item.review_state === '已复核' ? 'badge-ok' : 'badge-new']">
                  {{ item.review_state ?? '新增' }}
                </span>
              </td>
              <td>
                <span v-if="item.qualified" class="badge badge-ok">可用</span>
                <span v-else class="badge badge-bad" :title="item.ineligible_reason">失去资格</span>
                <p v-if="!item.qualified" class="reason-text">{{ item.ineligible_reason }}</p>
              </td>
            </tr>
            <tr v-if="receipt && !receipt.items.length">
              <td :colspan="receipt.frozen ? 6 : 7" class="empty-state">该区间暂无候选测试</td>
            </tr>
          </tbody>
        </table>
      </div>

      <ul v-if="receipt?.right_boundary_excluded?.length" class="boundary-list" data-testid="boundary-list">
        <li v-for="row in receipt.right_boundary_excluded" :key="row['测试编号']">
          {{ row['测试编号'] }}（{{ row['测试深度'] }} m）：{{ row['说明'] }}
        </li>
      </ul>

      <p v-if="errorMessage" class="error-text" data-testid="ev-error">{{ errorMessage }}</p>

      <footer v-if="!receipt?.frozen" class="modal-actions">
        <button
          class="btn"
          type="button"
          data-testid="ev-review"
          :disabled="loading || !receipt?.items.length"
          @click="runReview"
        >
          复核本页候选
        </button>
        <button
          class="btn primary"
          type="button"
          data-testid="ev-submit"
          :disabled="loading || !selected.length"
          @click="runSubmit"
        >
          提交结果并关联凭据（{{ selected.length }}）
        </button>
      </footer>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import {
  loadEvidence,
  queryEvidence,
  reviewEvidence,
  runAction,
} from '@/api/backend-service'
import type { EntryRow, EvidenceQuery, EvidenceReceipt } from '@/data/types'

const props = defineProps<{ open: boolean; analysis: EntryRow }>()
const emit = defineEmits<{ close: []; submitted: [] }>()

const emptyForm: EvidenceQuery = {
  所属项目: '',
  测试钻孔: '',
  测试类型: '',
  深度下限: '',
  深度上限: '',
}

const form = ref<EvidenceQuery>({ ...emptyForm })
const receipt = ref<EvidenceReceipt | null>(null)
const selected = ref<number[]>([])
const loading = ref(false)
const errorMessage = ref('')

watch(
  () => props.open,
  async (open) => {
    if (!open) return
    errorMessage.value = ''
    await refresh()
  },
  { immediate: true },
)

function prefillFromReceipt() {
  const criteria = receipt.value?.criteria
  if (!criteria) return
  form.value = {
    所属项目: criteria.所属项目,
    测试钻孔: criteria.测试钻孔,
    测试类型: criteria.测试类型,
    深度下限: criteria.深度下限,
    深度上限: criteria.深度上限,
  }
}

async function refresh() {
  try {
    receipt.value = await loadEvidence(Number(props.analysis.id))
    prefillFromReceipt()
    selected.value = (receipt.value.items ?? [])
      .filter((item) => item.qualified)
      .map((item) => item.id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '凭据回取失败'
  }
}

async function runQuery() {
  loading.value = true
  errorMessage.value = ''
  try {
    const record = await queryEvidence(Number(props.analysis.id), form.value)
    receipt.value = { ...record, frozen: false }
    selected.value = record.items.filter((item) => item.qualified).map((item) => item.id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '凭据检索失败'
  } finally {
    loading.value = false
  }
}

async function runReview() {
  loading.value = true
  errorMessage.value = ''
  try {
    const record = await reviewEvidence(Number(props.analysis.id))
    receipt.value = { ...record, frozen: false }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核失败'
  } finally {
    loading.value = false
  }
}

async function runSubmit() {
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await runAction(
      'bearing_capacity',
      Number(props.analysis.id),
      '提交结果',
      selected.value,
    )
    if (!result.ok) {
      // 被拒通常是检索后发生了补录冲突：按当前条件重查，让失去资格的记录即时可见。
      errorMessage.value = result.message
      await runQuery()
      return
    }
    emit('submitted')
    emit('close')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '提交失败'
  } finally {
    loading.value = false
  }
}
</script>
