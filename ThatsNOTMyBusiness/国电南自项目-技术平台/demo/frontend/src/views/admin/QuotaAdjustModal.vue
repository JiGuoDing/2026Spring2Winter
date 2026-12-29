<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import Modal from '../../components/common/Modal.vue'
import AppSelect from '../../components/common/AppSelect.vue'
import ProgressBar from '../../components/common/ProgressBar.vue'
import { apiFetch } from '../../api'
import { reasonLabel } from '../../utils'

const props = defineProps<{
  open: boolean
  mode: 'admin' | 'tenant'
  tenantId: string
  tenantName: string
  currentCpu: number
  currentWin: number
  currentTier: string
}>()

const emit = defineEmits<{
  close: []
  submitted: []
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const form = reactive({
  target_cpu_limit: 16,
  target_window_limit: 20,
  target_tier: 'L1',
  network_change_required: false,
  dedicated_db_requested: false
})

const targetTierOptions = [
  { value: 'L0', label: 'L0 · 配置隔离' },
  { value: 'L1', label: 'L1 · 逻辑隔离' },
  { value: 'L2', label: 'L2 · 强化隔离' },
  { value: 'L3', label: 'L3 · 强隔离' }
]

const preview = ref<any>(null)
const err = ref('')
const previewBusy = ref(false)
const submitBusy = ref(false)
let previewSeq = 0
let modalSession = 0

function handleClose() {
  if (submitBusy.value) return
  emit('close')
}

function formSnapshot(): string {
  return JSON.stringify([
    props.tenantId,
    form.target_cpu_limit,
    form.target_window_limit,
    form.target_tier,
    form.network_change_required,
    form.dedicated_db_requested
  ])
}

watch(
  () => [props.open, props.tenantId] as const,
  ([v]) => {
    modalSession++
    previewSeq++
    previewBusy.value = false
    submitBusy.value = false
    if (v) {
      form.target_cpu_limit = props.currentCpu
      form.target_window_limit = props.currentWin
      form.target_tier = props.currentTier
      form.network_change_required = false
      form.dedicated_db_requested = false
      preview.value = null
      err.value = ''
    }
  },
  { immediate: true }
)

watch(
  () => [form.target_cpu_limit, form.target_window_limit, form.target_tier, form.network_change_required, form.dedicated_db_requested],
  () => {
    previewSeq++
    previewBusy.value = false
    if (preview.value) {
      preview.value = null
    }
  }
)

async function doPreview() {
  if (props.mode !== 'tenant') return
  const seq = ++previewSeq
  const snap = formSnapshot()
  previewBusy.value = true
  err.value = ''
  const res = await apiFetch(`/t/${props.tenantId}/api/quota/preview`, {
    method: 'POST',
    body: JSON.stringify({ ...form })
  })
  if (seq !== previewSeq || !props.open || formSnapshot() !== snap) return
  previewBusy.value = false
  if (!res.ok) {
    err.value = res.data?.detail || '预检未通过'
    preview.value = null
    return
  }
  preview.value = res.data
}

async function submit() {
  if (submitBusy.value) return
  if (props.mode === 'tenant' && (!preview.value || previewBusy.value)) return
  const sess = modalSession
  const tid = props.tenantId
  submitBusy.value = true
  err.value = ''
  const url = props.mode === 'admin'
    ? `/admin/api/tenants/${tid}/quota`
    : `/t/${tid}/api/quota/changes`
  const res = await apiFetch(url, {
    method: 'POST',
    body: JSON.stringify({ ...form })
  })
  // 过滤过期响应，防止上一租户提交结果污染下一租户弹窗
  if (sess !== modalSession || !props.open || props.tenantId !== tid) return
  submitBusy.value = false
  if (!res.ok) {
    err.value = res.data?.detail || '提交失败'
    return
  }
  const msg = res.data.status === 'PendingOps'
    ? `判定为重量级变更，已生成运维工单 ${res.data.ops_ticket_no}（生效前保留原额度）`
    : res.data.status === 'Completed'
      ? '轻量级配额调整已生效'
      : `变更申请 ${res.data.request_id} 已提交审批`
  emit('notify', msg, res.data.decision_class === 'HEAVY' ? 'warning' : 'success')
  emit('submitted')
  emit('close')
}
</script>

<template>
  <Modal
    :open="open"
    :title="`${mode === 'admin' ? '调整配额与档位' : '申请配额调整'} · ${tenantName}`"
    size="md"
    :close-on-backdrop="!submitBusy"
    :close-on-escape="!submitBusy"
    @close="handleClose"
  >
    <div v-if="err" class="banner banner-danger">{{ err }}</div>

    <div class="form-row">
      <div class="form-group">
        <label class="form-label">目标 CPU 上限（核）</label>
        <input v-model.number="form.target_cpu_limit" type="number" step="0.5" min="1" max="200" class="input" />
        <span class="form-hint">当前 {{ currentCpu }} 核</span>
      </div>
      <div class="form-group">
        <label class="form-label">目标请求上限（次/10秒）</label>
        <input v-model.number="form.target_window_limit" type="number" min="5" max="300" class="input" />
        <span class="form-hint">当前 {{ currentWin }} 次/10秒</span>
      </div>
    </div>

    <div class="form-group">
      <label class="form-label">目标隔离档位</label>
      <AppSelect
        v-model="form.target_tier"
        :options="targetTierOptions"
        aria-label="目标隔离档位"
        data-select-id="quota-target-tier"
      />
    </div>

    <div class="flex-col gap-2 mb-4">
      <label style="display: flex; align-items: center; gap: 8px; font-size: 13px">
        <input v-model="form.dedicated_db_requested" type="checkbox" />
        同时申请独立数据库实例（需运维处理）
      </label>
      <label style="display: flex; align-items: center; gap: 8px; font-size: 13px">
        <input v-model="form.network_change_required" type="checkbox" />
        涉及网络策略/专线隔离变更（需运维处理）
      </label>
    </div>

    <div v-if="preview" class="card" style="background: var(--bg-subtle); padding: 14px 16px">
      <div class="flex justify-between items-center mb-3">
        <span class="fw-600">变更检查结果</span>
        <span class="badge" :class="preview.decision_class === 'HEAVY' ? 'badge-warning' : 'badge-success'">
          {{ preview.decision_class === 'HEAVY' ? '需运维处理' : '自动处理' }}
        </span>
      </div>
      <div class="flex-col gap-3">
        <ProgressBar
          :value="preview.parent_cpu_after"
          :max="preview.parent_cpu_limit"
          label="父级配额分配预测"
          :right-text="`${preview.parent_cpu_after} / ${preview.parent_cpu_limit} 核`"
        />
        <ProgressBar
          v-if="preview.pool_cpu_safe_limit"
          :value="preview.pool_cpu_after"
          :max="preview.pool_cpu_safe_limit"
          :label="`调整后的「${preview.pool_name || preview.pool_id}」分配情况`"
          :right-text="`${preview.pool_cpu_after} / ${preview.pool_cpu_safe_limit} 核`"
        />
      </div>
      <div v-if="preview.reason_codes?.length" class="text-warning mt-2" style="font-size: 12.5px">
        触发原因：{{ preview.reason_codes.map(reasonLabel).join('；') }}
      </div>
    </div>

    <template #footer>
      <button v-if="mode === 'tenant'" class="btn" :disabled="previewBusy || submitBusy" @click="doPreview">检查变更条件</button>
      <button class="btn" :disabled="submitBusy" @click="handleClose">取消</button>
      <button class="btn btn-primary" :disabled="submitBusy || previewBusy || (mode === 'tenant' && !preview)" @click="submit">
        {{ submitBusy ? '提交中…' : mode === 'admin' ? '确认调整' : '提交变更申请' }}
      </button>
    </template>
  </Modal>
</template>
