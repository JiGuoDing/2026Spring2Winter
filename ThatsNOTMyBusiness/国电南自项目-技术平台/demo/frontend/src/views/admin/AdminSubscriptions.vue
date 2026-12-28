<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import Modal from '../../components/common/Modal.vue'
import { apiFetch } from '../../api'
import { actionTypeLabel, fmtTime, modeLabel, platformBadgeClass, reasonLabel, statusBadgeClass, statusLabel } from '../../utils'

const props = defineProps<{
  isSuperAdmin: boolean
}>()

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const tab = ref<'approvals' | 'subs' | 'modeb'>('approvals')
const loading = ref(true)
const overview = ref<any>(null)
const approvals = ref<any[]>([])
const busy = ref('')

const decisionTarget = ref<{ item: any; approved: boolean } | null>(null)
const decisionNote = ref('')
const stopConfirm = ref<{ tenantId: string | null; tenantName: string; pid: number | null } | null>(null)

function tenantNameOf(tid: string | null | undefined): string {
  if (!tid) return '-'
  return (overview.value?.tenants || []).find((t: any) => t.tenant_id === tid)?.tenant_name || tid
}

async function load() {
  loading.value = true
  const [ovRes, apRes] = await Promise.all([apiFetch('/admin/api/overview'), apiFetch('/admin/api/approvals')])
  loading.value = false
  if (ovRes.ok) overview.value = ovRes.data
  if (apRes.ok) approvals.value = apRes.data.items || []
}

onMounted(load)

function svcName(sid: string): string {
  return (overview.value?.catalog || []).find((c: any) => c.service_id === sid)?.service_name || sid
}

function svcPlatform(sid: string): string {
  return (overview.value?.catalog || []).find((c: any) => c.service_id === sid)?.provider_platform || '技术平台'
}

const allSubs = computed(() => {
  const out: any[] = []
  for (const t of overview.value?.tenants || []) {
    for (const s of t.subscriptions || []) {
      if (s.status !== 'Unsubscribed') {
        out.push({ ...s, tenant_name: t.tenant_name, isolation_tier: t.isolation_tier })
      }
    }
  }
  return out
})

const pendingCount = computed(() => approvals.value.filter((a) => a.status === 'PendingApproval').length)
const opsCount = computed(() => approvals.value.filter((a) => a.status === 'PendingOps').length)

async function submitDecision() {
  if (!decisionTarget.value) return
  busy.value = decisionTarget.value.item.request_id
  const res = await apiFetch(`/admin/api/approvals/${decisionTarget.value.item.request_id}/decision`, {
    method: 'POST',
    body: JSON.stringify({ approved: decisionTarget.value.approved, note: decisionNote.value || (decisionTarget.value.approved ? '审批通过' : '审批驳回') })
  })
  busy.value = ''
  if (!res.ok) {
    emit('notify', res.data?.detail || '审批执行失败', 'error')
    return
  }
  emit('notify', `审批已处理：${statusLabel(res.data.status)}${res.data.ops_ticket_no ? `（派发工单 ${res.data.ops_ticket_no}）` : ''}`, 'success')
  decisionTarget.value = null
  decisionNote.value = ''
  await load()
}

async function retrySub(tenantId: string, serviceId: string) {
  busy.value = `${tenantId}-${serviceId}`
  const res = await apiFetch(`/admin/api/tenants/${tenantId}/subscriptions/${serviceId}/retry`, { method: 'POST' })
  busy.value = ''
  if (!res.ok) {
    emit('notify', res.data?.detail || '重试失败', 'error')
    return
  }
  const msg = res.data.status === 'PendingOps'
    ? `${tenantId} / ${svcName(serviceId)} 已转入运维协同（工单 ${res.data.ops_ticket_no || '-'}）`
    : `${tenantId} / ${svcName(serviceId)} 已恢复就绪`
  emit('notify', msg, res.data.status === 'PendingOps' ? 'warning' : 'success')
  await load()
}

async function completeOpsTicket(reqId: string) {
  busy.value = reqId
  const res = await apiFetch(`/admin/api/ops-tickets/${reqId}/complete`, { method: 'POST' })
  busy.value = ''
  if (!res.ok) {
    emit('notify', res.data?.detail || '运维回调失败', 'error')
    return
  }
  emit('notify', `运维工单 ${res.data.ops_ticket_no || reqId} 回调完成`, 'success')
  await load()
}

function openStopConfirm() {
  const mb = overview.value?.mode_b
  if (!mb?.running || !mb.bound_tenant_id || !mb.worker_pid) return
  stopConfirm.value = {
    tenantId: mb.bound_tenant_id,
    tenantName: tenantNameOf(mb.bound_tenant_id),
    pid: mb.worker_pid
  }
}

async function confirmStopModeB() {
  if (!stopConfirm.value) return
  busy.value = 'reclaim'
  const res = await apiFetch('/admin/api/mode-b/stop', {
    method: 'POST',
    body: JSON.stringify({
      expected_tenant_id: stopConfirm.value.tenantId,
      expected_pid: stopConfirm.value.pid
    })
  })
  busy.value = ''
  stopConfirm.value = null
  if (!res.ok) {
    emit('notify', res.data?.detail || '停止失败', res.status === 409 ? 'warning' : 'error')
    await load()
    return
  }
  emit('notify', '复算实例已停止并释放', 'success')
  await load()
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">订购与审批</h1>
      <button class="btn" :disabled="loading" @click="load">刷新</button>
    </div>

    <div class="sub-tabs mb-4">
      <button class="sub-tab" :class="{ active: tab === 'approvals' }" @click="tab = 'approvals'">
        变更申请与工单 (待审批 {{ pendingCount }} / 待运维 {{ opsCount }})
      </button>
      <button class="sub-tab" :class="{ active: tab === 'subs' }" @click="tab = 'subs'">
        租户订购明细 ({{ allSubs.length }})
      </button>
      <button class="sub-tab" :class="{ active: tab === 'modeb' }" @click="tab = 'modeb'">
        复算实例运行状态
      </button>
    </div>

    <div v-if="tab === 'approvals'" class="card">
      <div v-if="!approvals.length" class="empty-state">暂无变更申请或运维工单。</div>
      <div v-else class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>变更单 / 运维单</th>
              <th>租户</th>
              <th>类型与判定</th>
              <th>变更摘要</th>
              <th>状态</th>
              <th>申请时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in approvals" :key="r.request_id">
              <td>
                <div class="mono fw-600">{{ r.request_id }}</div>
                <div v-if="r.ops_ticket_no" class="mono text-warning" style="font-size: 12px">{{ r.ops_ticket_no }}</div>
              </td>
              <td>
                <div class="fw-600">{{ r.tenant_name }}</div>
                <div class="mono text-muted" style="font-size: 12px">{{ r.tenant_id }}</div>
              </td>
              <td>
                <div>{{ actionTypeLabel(r.action_type) }}</div>
                <span class="badge" :class="r.decision_class === 'HEAVY' ? 'badge-warning' : 'badge-info'" style="margin-top: 4px">
                  {{ r.decision_class === 'HEAVY' ? '需运维处理' : '自动处理' }}
                </span>
              </td>
              <td style="max-width: 280px; font-size: 12.5px">
                <template v-if="r.action_type === 'quota_change'">
                  CPU → {{ r.payload_json?.target_cpu_limit }} 核，窗口 → {{ r.payload_json?.target_window_limit }} 次/10秒
                  <span v-if="r.payload_json?.target_tier">，档位 → {{ r.payload_json.target_tier }}</span>
                </template>
                <template v-else>
                  服务：{{ svcName(r.payload_json?.service_id) }}
                </template>
                <div v-if="r.reason_codes?.length" class="text-muted mt-1">
                  {{ r.reason_codes.map(reasonLabel).join('；') }}
                </div>
              </td>
              <td><span class="badge" :class="statusBadgeClass(r.status)">{{ statusLabel(r.status) }}</span></td>
              <td class="text-muted">{{ fmtTime(r.created_at) }}</td>
              <td>
                <div v-if="isSuperAdmin" class="flex gap-2">
                  <template v-if="r.status === 'PendingApproval'">
                    <button class="btn btn-sm btn-primary" @click="decisionTarget = { item: r, approved: true }">通过</button>
                    <button class="btn btn-sm btn-danger" @click="decisionTarget = { item: r, approved: false }">驳回</button>
                  </template>
                  <button
                    v-else-if="r.status === 'PendingOps'"
                    class="btn btn-sm btn-success"
                    :disabled="busy === r.request_id"
                    @click="completeOpsTicket(r.request_id)"
                  >
                    模拟完成工单
                  </button>
                  <span v-else class="text-muted">已完结</span>
                </div>
                <span v-else class="text-muted">只读</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-else-if="tab === 'subs'" class="card">
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr><th>租户</th><th>服务</th><th>交付模式</th><th>订购状态</th><th>运行状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="s in allSubs" :key="`${s.tenant_id}-${s.service_id}`">
              <td>
                <div class="fw-600">{{ s.tenant_name }}</div>
                <div class="mono text-muted" style="font-size: 12px">{{ s.tenant_id }} · {{ s.isolation_tier }}</div>
              </td>
              <td>
                <div class="flex items-center gap-2 wrap">
                  <span>{{ svcName(s.service_id) }}</span>
                  <span class="badge" :class="platformBadgeClass(svcPlatform(s.service_id))" style="font-size: 10.5px; padding: 1px 6px">{{ svcPlatform(s.service_id) }}</span>
                </div>
                <div class="mono text-muted" style="font-size: 12px">{{ s.service_id }}</div>
                <div v-if="s.last_error" class="text-danger" style="font-size: 12px">{{ s.last_error }}</div>
              </td>
              <td><span class="badge" :class="`badge-mode-${s.delivery_mode.toLowerCase()}`">{{ modeLabel(s.delivery_mode) }}</span></td>
              <td><span class="badge" :class="statusBadgeClass(s.status)">{{ statusLabel(s.status) }}</span></td>
              <td class="text-muted">{{ statusLabel(s.runtime_state) }}</td>
              <td>
                <button
                  v-if="s.status === 'Failed' && isSuperAdmin"
                  class="btn btn-sm btn-primary"
                  :disabled="busy === `${s.tenant_id}-${s.service_id}`"
                  @click="retrySub(s.tenant_id, s.service_id)"
                >
                  重试开通
                </button>
                <span v-else class="text-muted">-</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-else class="card">
      <div class="banner banner-info">
        <div>
          演示环境仅允许一个单位同时使用（<span class="badge badge-mode-b" style="padding: 1px 6px; font-size: 11px">模式 B · 独占部署</span>）。首次复算自动启动，停止实例保留订购。
        </div>
      </div>
      <div class="kv-grid mb-4" v-if="overview?.mode_b">
        <span class="kv-key">实例状态</span>
        <span class="kv-val">
          <span class="badge" :class="overview.mode_b.running ? 'badge-success' : 'badge-neutral'">
            {{ overview.mode_b.running ? '运行中' : '空闲' }}
          </span>
        </span>
        <span class="kv-key">当前使用单位</span>
        <span class="kv-val">
          <template v-if="overview.mode_b.running">
            <strong>{{ tenantNameOf(overview.mode_b.bound_tenant_id) }}</strong>
            <span class="mono text-muted" style="margin-left: 6px">{{ overview.mode_b.bound_tenant_id }}</span>
          </template>
          <span v-else class="text-muted">当前无使用单位</span>
        </span>
        <span class="kv-key">计算进程 PID</span>
        <span class="kv-val mono">{{ overview.mode_b.worker_pid || '未启动' }}</span>
        <span class="kv-key">主服务 PID</span>
        <span class="kv-val mono">{{ overview.mode_b.main_pid }}</span>
        <span class="kv-key">已运行时长</span>
        <span class="kv-val mono">{{ overview.mode_b.uptime_sec || 0 }} 秒</span>
      </div>
      <button
        v-if="isSuperAdmin && overview?.mode_b?.running"
        class="btn btn-danger"
        :disabled="busy === 'reclaim'"
        @click="openStopConfirm"
      >
        停止并释放实例
      </button>
    </div>

    <Modal
      :open="!!stopConfirm"
      title="确认停止复算实例"
      size="sm"
      @close="stopConfirm = null"
    >
      <p v-if="stopConfirm" style="margin: 0; line-height: 1.65">
        确认停止 <strong>{{ stopConfirm.tenantName }}</strong> 正在使用的测点复算实例（PID <span class="mono">{{ stopConfirm.pid ?? '-' }}</span>）？停止后该单位的服务订购将保留，下次复算时重新启动。
      </p>
      <template #footer>
        <button class="btn" @click="stopConfirm = null">取消</button>
        <button class="btn btn-danger" :disabled="busy === 'reclaim'" @click="confirmStopModeB">确认停止</button>
      </template>
    </Modal>

    <Modal
      :open="!!decisionTarget"
      :title="decisionTarget?.approved ? '确认审批通过' : '确认驳回申请'"
      size="sm"
      @close="decisionTarget = null"
    >
      <div v-if="decisionTarget">
        <p style="margin: 0 0 12px">
          单号 <span class="mono fw-600">{{ decisionTarget.item.request_id }}</span>（{{ decisionTarget.item.tenant_name }} · {{ actionTypeLabel(decisionTarget.item.action_type) }}）
        </p>
        <div class="form-group" style="margin-bottom: 0">
          <label class="form-label">审批意见</label>
          <textarea v-model="decisionNote" class="textarea" rows="3" placeholder="请输入审批备注（选填）" />
        </div>
      </div>
      <template #footer>
        <button class="btn" @click="decisionTarget = null">取消</button>
        <button
          class="btn"
          :class="decisionTarget?.approved ? 'btn-primary' : 'btn-danger'"
          :disabled="!!busy"
          @click="submitDecision"
        >
          确认{{ decisionTarget?.approved ? '通过' : '驳回' }}
        </button>
      </template>
    </Modal>
  </div>
</template>
