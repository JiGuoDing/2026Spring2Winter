<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import ProgressBar from '../../components/common/ProgressBar.vue'
import QuotaAdjustModal from './QuotaAdjustModal.vue'
import { apiFetch } from '../../api'
import { fmtTime, reasonLabel, statusBadgeClass, statusLabel } from '../../utils'

const props = defineProps<{
  isSuperAdmin: boolean
}>()

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const loading = ref(true)
const err = ref('')
const ticketsErr = ref('')
const ticketsLoaded = ref(false)
const overview = ref<any>(null)
const tickets = ref<any[]>([])
const adjustTarget = ref<any | null>(null)
const lastAdjustTarget = ref<any | null>(null)
const selectedPoolId = ref<string | null>(null)

function openAdjust(t: any) {
  lastAdjustTarget.value = t
  adjustTarget.value = t
}
const quotaTableCard = ref<HTMLElement | null>(null)
const busy = ref('')
let loadSeq = 0

async function load() {
  const seq = ++loadSeq
  loading.value = true
  err.value = ''
  ticketsErr.value = ''
  const [ov, tk] = await Promise.all([apiFetch('/admin/api/overview'), apiFetch('/admin/api/ops-tickets')])
  if (seq !== loadSeq) return
  loading.value = false
  if (ov.ok) {
    overview.value = ov.data
    if (selectedPoolId.value && !(ov.data.pools || []).some((p: any) => p.pool_id === selectedPoolId.value)) {
      selectedPoolId.value = null
    }
  } else {
    err.value = overview.value ? '刷新失败，当前显示上次成功加载的数据' : (ov.data?.detail || '加载配额与资源池失败')
  }
  if (tk.ok) {
    tickets.value = tk.data.items || []
    ticketsLoaded.value = true
  } else {
    ticketsErr.value = ticketsLoaded.value ? '刷新失败，当前显示上次成功加载的运维工单' : (tk.data?.detail || '加载运维工单失败')
  }
}

onMounted(load)

const allTenants = computed<any[]>(() => overview.value?.tenants || [])
const pools = computed<any[]>(() => overview.value?.pools || [])

function poolOccupantCount(poolId: string): number {
  return allTenants.value.filter((t: any) => t.pool_id === poolId && t.status !== 'Archived').length
}

const selectedPool = computed(() =>
  selectedPoolId.value ? pools.value.find((p: any) => p.pool_id === selectedPoolId.value) || null : null
)

const l2Tenants = computed(() => {
  const base = allTenants.value.filter((t: any) => t.level === 2)
  if (!selectedPoolId.value) return base
  return base.filter((t: any) => t.pool_id === selectedPoolId.value && t.status !== 'Archived')
})

function selectPool(poolId: string) {
  if (selectedPoolId.value === poolId) {
    selectedPoolId.value = null
    return
  }
  selectedPoolId.value = poolId
  quotaTableCard.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}

async function clearPoolFilter() {
  const prevId = selectedPoolId.value
  selectedPoolId.value = null
  if (prevId) {
    await nextTick()
    document.getElementById(`pool-filter-btn-${prevId}`)?.focus()
  }
}

async function completeTicket(reqId: string) {
  busy.value = reqId
  const res = await apiFetch(`/admin/api/ops-tickets/${reqId}/complete`, { method: 'POST' })
  busy.value = ''
  if (!res.ok) {
    emit('notify', res.data?.detail || '运维回调失败', 'error')
    return
  }
  emit('notify', `工单 ${res.data.ops_ticket_no} 已回调生效`, 'success')
  await load()
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">配额与资源池</h1>
      <button class="btn" :disabled="loading" @click="load">刷新</button>
    </div>

    <div v-if="err" class="banner" :class="overview ? 'banner-warning' : 'banner-danger'">{{ err }}</div>

    <div class="card mb-4">
      <div class="card-header">
        <h2 class="card-title">资源池容量与分配</h2>
        <span class="card-desc">演示容量 · 超出池容量时，新建拦截，存量调额经审批转运维</span>
      </div>
      <div class="grid-2">
        <div
          v-for="p in pools"
          :key="p.pool_id"
          class="pool-card-select"
          :class="{ active: selectedPoolId === p.pool_id }"
          @click="selectPool(p.pool_id)"
        >
          <ProgressBar
            :value="p.allocated_cpu"
            :max="p.safe_cpu_limit"
            :height="10"
            :label="`${p.pool_name}（${p.tier_scope}）`"
            :right-text="`${p.allocated_cpu} / ${p.safe_cpu_limit} 核`"
          />
          <div class="flex justify-between items-center wrap gap-2 mt-2">
            <div class="text-muted" style="font-size: 12px">
              余 <strong class="mono">{{ p.remaining_cpu }}</strong> 核 · <span class="mono">{{ p.pool_id }}</span>
            </div>
            <button
              :id="`pool-filter-btn-${p.pool_id}`"
              type="button"
              class="badge pool-filter-btn"
              :class="selectedPoolId === p.pool_id ? 'badge-info' : 'badge-neutral'"
              :aria-pressed="selectedPoolId === p.pool_id"
              :aria-label="`${selectedPoolId === p.pool_id ? '取消筛选' : '筛选'}${p.pool_name}`"
              @click.stop="selectPool(p.pool_id)"
            >
              {{ poolOccupantCount(p.pool_id) ? `查看 ${poolOccupantCount(p.pool_id)} 家单位` : '当前无入驻单位' }}
            </button>
          </div>
          <div class="text-muted mt-1" style="font-size: 12px">
            {{ p.tier_scope === 'L1' ? '共享集群，按命名空间与配额隔离' : '独占物理节点池，核心应用独立部署' }}
          </div>
        </div>
      </div>
    </div>

    <div ref="quotaTableCard" class="card mb-4">
      <div class="card-header">
        <div class="flex items-center gap-2 wrap">
          <h2 class="card-title">二级租户配额明细</h2>
          <span v-if="selectedPool" class="badge badge-info">已筛选：{{ selectedPool.pool_name }}</span>
        </div>
        <button v-if="selectedPool" type="button" class="btn btn-sm" @click="clearPoolFilter">清除筛选</button>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>二级租户</th>
              <th>档位 / 资源池</th>
              <th>预占 / 核定 CPU</th>
              <th>CPU 用量（样例）</th>
              <th>近 10 秒请求数</th>
              <th>版本</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in l2Tenants" :key="t.tenant_id">
              <td>
                <div class="fw-600">{{ t.tenant_name }}</div>
                <div class="mono text-muted" style="font-size: 12px">{{ t.tenant_id }}</div>
              </td>
              <td>
                <span class="badge badge-tier">{{ t.isolation_tier }}</span>
                <div class="mono text-muted" style="font-size: 11.5px; margin-top: 2px">{{ t.pool_id || '-' }}</div>
              </td>
              <td class="mono">{{ t.reserved_cpu }} / {{ t.cpu_limit }} 核</td>
              <td class="mono">{{ t.cpu_usage_sample }} 核</td>
              <td class="mono">{{ t.window_used }} / {{ t.api_qps_limit }} 次/10秒</td>
              <td class="mono">v{{ t.quota_version || 1 }}</td>
              <td>
                <button v-if="isSuperAdmin && t.status === 'Active'" class="btn btn-sm btn-primary" @click="openAdjust(t)">
                  调整配额
                </button>
                <span v-else class="text-muted">-</span>
              </td>
            </tr>
            <tr v-if="selectedPool && !l2Tenants.length">
              <td colspan="7" class="empty-state">当前资源池暂无入驻单位</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header">
          <h2 class="card-title">运维工单</h2>
        </div>
        <div v-if="ticketsErr" class="banner" :class="ticketsLoaded ? 'banner-warning' : 'banner-danger'" style="margin-bottom: 12px">
          {{ ticketsErr }}
        </div>
        <div v-if="!ticketsLoaded && !ticketsErr && loading" class="empty-state" style="padding: 18px">正在加载运维工单…</div>
        <div v-else-if="ticketsLoaded && !tickets.length" class="empty-state" style="padding: 18px">暂无运维工单。</div>
        <div v-else-if="tickets.length" class="table-wrap">
          <table class="data-table">
            <thead><tr><th>工单号</th><th>租户</th><th>原因</th><th>状态</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="tk in tickets" :key="tk.request_id">
                <td class="mono fw-600">{{ tk.ops_ticket_no || tk.request_id }}</td>
                <td>{{ tk.tenant_name }}</td>
                <td style="font-size: 12px">{{ (tk.reason_codes || []).map(reasonLabel).join('；') || '-' }}</td>
                <td><span class="badge" :class="statusBadgeClass(tk.status)">{{ statusLabel(tk.status) }}</span></td>
                <td>
                  <button
                    v-if="tk.status === 'PendingOps' && isSuperAdmin"
                    class="btn btn-sm btn-success"
                    :disabled="busy === tk.request_id"
                    @click="completeTicket(tk.request_id)"
                  >
                    模拟完成
                  </button>
                  <span v-else class="text-muted">{{ fmtTime(tk.completed_at) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h2 class="card-title">标准配额模板（12 套）</h2>
        </div>
        <div class="table-wrap" style="max-height: 360px; overflow-y: auto">
          <table class="data-table">
            <thead><tr><th>模板名</th><th>档位</th><th>业态</th><th>CPU / 窗口</th></tr></thead>
            <tbody>
              <tr v-for="tpl in (overview?.templates || [])" :key="tpl.template_id">
                <td>
                  <div class="fw-600" style="font-size: 13px">{{ tpl.template_name }}</div>
                  <div class="mono text-muted" style="font-size: 11.5px">{{ tpl.template_id }}</div>
                </td>
                <td><span class="badge badge-tier">{{ tpl.tier_ref }}</span></td>
                <td class="mono">{{ tpl.industry_code }}</td>
                <td class="mono">{{ tpl.cpu_limit }} 核 / {{ tpl.api_window_limit ?? tpl.api_qps_limit }} 次/10秒</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <QuotaAdjustModal
      :open="!!adjustTarget"
      mode="admin"
      :tenant-id="(adjustTarget || lastAdjustTarget)?.tenant_id || ''"
      :tenant-name="(adjustTarget || lastAdjustTarget)?.tenant_name || ''"
      :current-cpu="(adjustTarget || lastAdjustTarget)?.cpu_limit || 16"
      :current-win="(adjustTarget || lastAdjustTarget)?.api_qps_limit || 20"
      :current-tier="(adjustTarget || lastAdjustTarget)?.isolation_tier || 'L1'"
      @close="adjustTarget = null"
      @submitted="load"
      @notify="(m, t) => emit('notify', m, t)"
    />
  </div>
</template>
