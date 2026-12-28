<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import Modal from '../../components/common/Modal.vue'
import StatCard from '../../components/common/StatCard.vue'
import Icon from '../../components/common/Icon.vue'
import { apiFetch } from '../../api'
import { modeLabel, platformBadgeClass, roleLabel, statusBadgeClass, statusLabel } from '../../utils'

const props = defineProps<{
  tenantId: string
}>()

const emit = defineEmits<{
  navigate: [path: string]
  switchTenant: [targetTenantId: string]
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const loading = ref(true)
const ws = ref<any>(null)
const todos = ref<any[]>([])
const err = ref('')

// Mode B modal
const showModeB = ref(false)
const modeBState = ref<any>(null)
const modeBResult = ref<any>(null)
const modeBBusy = ref(false)
const modeBErr = ref('')
const modeBPoints = ref(18000)

// Mode C modals
const modeCModal = ref<{ title: string; kind: 'oa' | 'fin'; data: any } | null>(null)
// Cross-platform governance contract modal (data platform / AI platform)
const crossPlatModal = ref<any | null>(null)

let unmounted = false
let loadSeq = 0
onUnmounted(() => {
  unmounted = true
})

async function load() {
  const seq = ++loadSeq
  const tid = props.tenantId
  loading.value = true
  err.value = ''
  const [wsRes, tdRes] = await Promise.all([
    apiFetch(`/t/${tid}/api/workspace`),
    apiFetch(`/t/${tid}/api/todos`)
  ])
  if (unmounted || seq !== loadSeq || props.tenantId !== tid) return
  loading.value = false
  if (!wsRes.ok) {
    err.value = wsRes.data?.detail || '加载工作台失败'
    return
  }
  ws.value = wsRes.data
  modeBState.value = wsRes.data.mode_b
  if (tdRes.ok) todos.value = tdRes.data.items || []
  else todos.value = []
}

onMounted(load)
watch(() => props.tenantId, () => {
  showModeB.value = false
  modeBResult.value = null
  modeBErr.value = ''
  load()
})

const allowedSet = computed(() => new Set<string>(ws.value?.allowed_services || []))
const readySubs = computed(() => (ws.value?.subscriptions || []).filter((s: any) => s.status === 'Ready'))
const launcherItems = computed(() => readySubs.value.filter((s: any) => !s.is_mandatory && allowedSet.value.has(s.service_id)))

async function launchService(sub: any) {
  if (sub.service_id === 'svc-maint') {
    emit('navigate', `/t/${props.tenantId}/work-orders?tab=orders`)
    return
  }
  if (sub.service_id === 'svc-asset') {
    emit('navigate', `/t/${props.tenantId}/work-orders?tab=assets`)
    return
  }
  if (sub.service_id === 'svc-defects') {
    emit('navigate', `/t/${props.tenantId}/work-orders?tab=defects`)
    return
  }
  if (sub.service_id === 'svc-recalc') {
    modeBResult.value = null
    modeBErr.value = ''
    showModeB.value = true
    await load()
    return
  }
  if (sub.service_id === 'svc-oa') {
    const res = await apiFetch(`/t/${props.tenantId}/api/mode-c/oa-redirect`, { method: 'POST' })
    if (!res.ok) return emit('notify', res.data?.detail || '调用失败', 'error')
    modeCModal.value = { title: '模式 C · 集团 OA 单点跳转（原型模拟）', kind: 'oa', data: res.data }
    return
  }
  if (sub.service_id === 'svc-fin') {
    const res = await apiFetch(`/t/${props.tenantId}/api/mode-c/finance-proxy`)
    if (!res.ok) return emit('notify', res.data?.detail || '调用失败', 'error')
    modeCModal.value = { title: '模式 C · 财务接口受控代理（原型模拟）', kind: 'fin', data: res.data }
    return
  }
  if (sub.service_id === 'svc-data-query' || sub.service_id === 'svc-ai-assist') {
    const ep = sub.service_id === 'svc-data-query' ? 'data-platform' : 'ai-platform'
    const res = await apiFetch(`/t/${props.tenantId}/api/mode-c/${ep}`)
    if (!res.ok) return emit('notify', res.data?.detail || '调用失败', 'error')
    crossPlatModal.value = res.data
    await load()
    return
  }
  emit('notify', `「${sub.service_name}」为演示目录扩展项（${sub.implementation_type}），当前以目录状态展示`, 'info')
}

async function runModeBRecalc() {
  loadSeq++
  modeBBusy.value = true
  modeBErr.value = ''
  modeBResult.value = null
  const res = await apiFetch(`/t/${props.tenantId}/api/mode-b/recalc`, {
    method: 'POST',
    body: JSON.stringify({ points: modeBPoints.value })
  })
  if (unmounted) return
  modeBBusy.value = false
  if (!res.ok) {
    modeBResult.value = null
    modeBErr.value = res.data?.detail || '复算执行失败'
    await load()
    return
  }
  modeBResult.value = res.data
  await load()
  if (unmounted) return
  emit('notify', `模式 B 独立进程复算完成（PID ${res.data.worker_pid}）`, 'success')
}

async function injectModeBFail() {
  loadSeq++
  modeBBusy.value = true
  modeBErr.value = ''
  modeBResult.value = null
  const res = await apiFetch(`/t/${props.tenantId}/api/mode-b/start`, {
    method: 'POST',
    body: JSON.stringify({ simulate_fail: true })
  })
  if (unmounted) return
  modeBBusy.value = false
  modeBErr.value = `HTTP ${res.status}：${res.data?.detail || '模拟故障已隔离'}`
  await load()
}

async function stopModeB() {
  loadSeq++
  modeBBusy.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/mode-b/stop`, { method: 'POST' })
  if (unmounted) return
  modeBBusy.value = false
  if (!res.ok) {
    modeBErr.value = res.data?.detail || '停止失败'
    modeBResult.value = null
    await load()
    return
  }
  modeBResult.value = null
  emit('notify', '复算实例已停止并释放', 'success')
  await load()
}

function passiveTag(serviceId: string): string | null {
  if (serviceId === 'svc-flow') return '随检修工单使用'
  if (serviceId === 'svc-legacy') return '仅展示服务信息'
  if (serviceId === 'svc-scenario') return '仅演示开通流程'
  return null
}
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <h1 class="page-title">{{ ws?.tenant?.tenant_name || '租户工作台' }}</h1>
        <p class="page-subtitle" v-if="ws">
          <span class="mono">{{ ws.tenant.tenant_id }}</span> · {{ roleLabel(ws.actor.role_code) }} · 隔离档位 {{ ws.tenant.isolation_tier }}
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" :disabled="loading" @click="load">刷新</button>
      </div>
    </div>

    <div v-if="err" class="banner banner-danger">{{ err }}</div>
    <div v-else-if="loading && !ws" class="card empty-state">正在加载租户工作台…</div>

    <template v-else-if="ws">
      <div v-if="ws.tenant.level === 2 && ws.tenant.self_managed_enabled" class="banner banner-info">
        二级单位独立自管，默认不纳入省公司代管范围。
      </div>

      <div class="grid-4 mb-4">
        <StatCard label="已开通服务" :value="readySubs.length" :sub="`当前账号可访问 ${launcherItems.length} 项`" tone="primary" />
        <StatCard label="待办事项" :value="todos.length" sub="工单与变更申请" :tone="todos.length ? 'warning' : 'success'" />
        <StatCard label="核定 CPU 配额" :value="`${ws.quota?.cpu_limit ?? 0} 核`" :sub="`已预占 ${ws.quota?.reserved_cpu ?? 0} 核`" />
        <StatCard label="近 10 秒请求数" :value="`${ws.quota?.window_used ?? 0} / ${ws.quota?.api_qps_limit ?? 20}`" sub="单位：次/10秒" />
      </div>

      <!-- Multi-tenant Expert Switcher -->
      <div v-if="ws.tenant.level === 2 && (ws.my_tenants || []).length > 1" class="card mb-4">
        <div class="card-header">
          <h2 class="card-title">切换单位</h2>
        </div>
        <div class="flex gap-2 wrap">
          <button
            v-for="mt in ws.my_tenants"
            :key="mt.tenant_id"
            class="btn btn-sm"
            :class="mt.tenant_id === tenantId ? 'btn-primary' : ''"
            :disabled="mt.tenant_id === tenantId"
            @click="emit('switchTenant', mt.tenant_id)"
          >
            {{ mt.tenant_name }}（{{ mt.tenant_id }} · {{ mt.isolation_tier }}）
          </button>
        </div>
      </div>

      <!-- L1 Children Switcher -->
      <div v-if="ws.tenant.level === 1 && ws.children?.length" class="card mb-4">
        <div class="card-header">
          <h2 class="card-title">下属单位</h2>
        </div>
        <div class="grid-3">
          <div
            v-for="ch in ws.children"
            :key="ch.tenant_id"
            style="border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; display: flex; flex-direction: column; gap: 8px"
            :style="{ opacity: ch.accessible ? 1 : 0.72, background: ch.accessible ? '#fff' : '#f8fafc' }"
          >
            <div class="flex justify-between items-center gap-2">
              <span class="fw-600">{{ ch.tenant_name }}</span>
              <span class="badge badge-tier">{{ ch.isolation_tier }}</span>
            </div>
            <div class="flex justify-between items-center text-muted" style="font-size: 12px">
              <span class="mono">{{ ch.tenant_id }}</span>
              <span class="badge" :class="statusBadgeClass(ch.status)">{{ statusLabel(ch.status) }}</span>
            </div>
            <button
              class="btn btn-sm"
              style="margin-top: auto"
              :class="ch.accessible ? 'btn-primary' : ''"
              :disabled="!ch.accessible"
              @click="emit('switchTenant', ch.tenant_id)"
            >
              {{ ch.accessible ? '进入工作台' : ch.status !== 'Active' ? `${statusLabel(ch.status)}，暂不可进入` : ch.self_managed_enabled ? '独立自管，暂无访问权限' : (ch.access_note || '暂无访问权限') }}
            </button>
          </div>
        </div>
      </div>

      <div class="grid-2 paired-cards">
        <!-- App Launcher -->
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">我的应用</h2>
            <button class="btn btn-ghost btn-sm" @click="emit('navigate', `/t/${tenantId}/subscriptions`)">查看订购 →</button>
          </div>
          <div v-if="!launcherItems.length" class="empty-state" style="padding: 20px">
            暂无可用应用，请联系租户管理员。
          </div>
          <div v-else class="flex-col gap-2">
            <div
              v-for="s in launcherItems"
              :key="s.service_id"
              class="launcher-row"
              @click="launchService(s)"
            >
              <div style="min-width: 0">
                <div class="flex items-center gap-2 wrap">
                  <span class="fw-600">{{ s.service_name }}</span>
                  <span class="meta-label">{{ s.provider_platform || '技术平台' }}</span>
                  <span v-if="s.service_id === 'svc-recalc'" class="badge" :class="modeBState?.running && !modeBState?.occupied_by_other ? 'badge-success' : modeBState?.occupied_by_other ? 'badge-warning' : 'badge-neutral'">
                    {{ modeBState?.occupied_by_other ? '其他单位使用中' : modeBState?.running ? '运行中' : '未启动' }}
                  </span>
                </div>
                <div class="text-muted mt-1" style="font-size: 12.5px">{{ s.description }}</div>
              </div>
              <span v-if="passiveTag(s.service_id)" class="meta-label" style="white-space: nowrap">{{ passiveTag(s.service_id) }}</span>
              <Icon v-else name="external" :size="15" style="color: var(--text-muted); flex-shrink: 0" />
            </div>
          </div>
        </div>

        <!-- Unified Todos -->
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">待办事项</h2>
          </div>
          <div v-if="!todos.length" class="empty-state" style="padding: 20px">暂无待办事项。</div>
          <div v-else class="flex-col gap-2">
            <div
              v-for="td in todos"
              :key="td.ref_id"
              class="launcher-row"
              @click="emit('navigate', td.target_route)"
            >
              <div>
                <div class="flex items-center gap-2">
                  <span class="badge badge-info">{{ td.kind }}</span>
                  <span class="fw-600">{{ td.title }}</span>
                </div>
                <div class="text-muted mt-1" style="font-size: 12px">{{ td.sub }} · <span class="mono">{{ td.ref_id }}</span></div>
              </div>
              <span class="badge" :class="statusBadgeClass(td.status)">{{ statusLabel(td.status) }}</span>
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- Mode B Execution Modal -->
    <Modal :open="showModeB" title="测点批量复算" size="lg" @close="showModeB = false">
      <div class="banner banner-info">
        首次复算自动启动独立实例，停止后释放资源。
      </div>
      <div v-if="modeBErr" class="banner banner-danger">{{ modeBErr }}</div>

      <div class="kv-grid mb-4" v-if="modeBState">
        <span class="kv-key">实例状态</span>
        <span class="kv-val">
          <span class="badge" :class="modeBState.occupied_by_other ? 'badge-warning' : modeBState.running ? 'badge-success' : 'badge-neutral'">
            {{ modeBState.occupied_by_other ? '其他单位正在使用，请稍后重试' : modeBState.running ? '本单位正在使用' : '首次复算时自动启动' }}
          </span>
        </span>
        <span class="kv-key">主服务 PID</span>
        <span class="kv-val mono">{{ modeBState.main_pid }}</span>
        <span class="kv-key">计算进程 PID</span>
        <span class="kv-val mono">{{ modeBState.worker_pid || (modeBState.occupied_by_other ? '—' : '尚未启动') }}</span>
      </div>

      <div class="recalc-form mb-3">
        <div class="form-group">
          <label class="form-label">模拟测点数量</label>
          <input v-model.number="modeBPoints" type="number" min="1000" max="50000" step="1000" class="input" />
        </div>
        <div class="recalc-actions">
          <button class="btn btn-primary" :disabled="modeBBusy" @click="runModeBRecalc">
            {{ modeBBusy ? '计算中…' : '开始复算' }}
          </button>
          <button v-if="modeBState?.bound_to_current" class="btn" :disabled="modeBBusy" @click="stopModeB">停止实例</button>
        </div>
      </div>

      <details class="mb-3" style="padding: 8px 12px; border: 1px dashed var(--border-strong); border-radius: 6px; background: var(--bg-subtle)">
        <summary style="cursor: pointer; font-size: 12.5px; color: var(--text-secondary); font-weight: 500">故障演练选项（演示用）</summary>
        <div class="flex justify-between items-center wrap gap-2 mt-2">
          <span class="text-muted" style="font-size: 12px">触发 HTTP 503 模拟启动失败（会先停止本单位当前已运行的复算实例）。</span>
          <button class="btn btn-sm btn-danger" :disabled="modeBBusy" @click="injectModeBFail">模拟启动失败</button>
        </div>
      </details>

      <div v-if="modeBResult" class="card" style="background: var(--bg-subtle); padding: 14px 16px">
        <div class="flex justify-between items-center wrap gap-2 mb-3">
          <div class="flex items-center gap-2">
            <span class="badge badge-success">复算完成</span>
            <span class="meta-label">独立进程 · 实测</span>
          </div>
          <span class="text-muted" style="font-size: 12px">{{ modeBResult.lazy_started ? '本次新启动' : '使用现有实例' }}</span>
        </div>
        <div class="kv-grid" style="grid-template-columns: 112px 1fr; font-size: 13px; gap: 6px 12px">
          <span class="kv-key">主服务 PID</span>
          <span class="kv-val mono">{{ modeBResult.main_pid }}</span>
          <span class="kv-key">计算进程 PID</span>
          <span class="kv-val mono fw-600">{{ modeBResult.worker_pid }}</span>
          <span class="kv-key">模拟测点数量</span>
          <span class="kv-val">{{ Number(modeBResult.result?.points_processed || 0).toLocaleString() }} 点</span>
          <span class="kv-key">异常测点 / 耗时</span>
          <span class="kv-val mono">{{ modeBResult.result?.anomaly_points ?? '-' }} 个异常 · {{ modeBResult.result?.elapsed_ms ?? '-' }} ms</span>
        </div>
        <details class="mt-3">
          <summary style="cursor: pointer; font-size: 12.5px; color: var(--text-secondary)">查看技术详情</summary>
          <div class="code-box mt-2">{{ JSON.stringify(modeBResult, null, 2) }}</div>
        </details>
      </div>

      <template #footer>
        <button class="btn" @click="showModeB = false">关闭</button>
      </template>
    </Modal>

    <!-- Mode C Comparison Modal -->
    <Modal :open="!!modeCModal" :title="modeCModal?.title || ''" size="md" @close="modeCModal = null">
      <template v-if="modeCModal">
        <div class="banner" :class="modeCModal.kind === 'oa' ? 'banner-warning' : 'banner-success'">
          {{ modeCModal.data.platform_audit_scope }}
        </div>
        <div class="kv-grid mb-3">
          <span class="kv-key">接入方式</span><span class="kv-val">{{ modeCModal.data.access_type }}</span>
          <span class="kv-key">是否经平台网关</span>
          <span class="kv-val">
            <span class="badge" :class="modeCModal.data.passes_platform_gateway ? 'badge-success' : 'badge-warning'">
              {{ modeCModal.data.passes_platform_gateway ? '经统一网关核验与限流' : '仅单点交接，后续绕过网关' }}
            </span>
          </span>
          <span class="kv-key">审计链引用</span><span class="kv-val mono">{{ modeCModal.data.audit_ref }}</span>
        </div>
        <div v-if="modeCModal.kind === 'fin' && modeCModal.data.summary_data" class="table-wrap mb-3">
          <table class="data-table">
            <thead><tr><th>周期</th><th>科目</th><th>金额（万元）</th><th>说明</th></tr></thead>
            <tbody>
              <tr v-for="row in modeCModal.data.summary_data" :key="row.item">
                <td class="mono">{{ row.period }}</td>
                <td>{{ row.item }}</td>
                <td class="mono fw-600">{{ row.amount_wan }}</td>
                <td class="text-muted">{{ row.note }}</td>
              </tr>
            </tbody>
          </table>
          <div v-if="modeCModal.data.masked" class="text-muted mt-2">当前身份无敏感字段权限，金额已服务端脱敏。</div>
        </div>
        <div v-else class="code-box">{{ modeCModal.data.target_url_preview }}</div>
      </template>
      <template #footer>
        <button class="btn btn-primary" @click="modeCModal = null">关闭</button>
      </template>
    </Modal>

    <!-- Cross-Platform Governance Contract Modal -->
    <Modal
      :open="!!crossPlatModal"
      :title="crossPlatModal ? `${crossPlatModal.service_name} · 服务接入检查` : '服务接入检查'"
      size="lg"
      @close="crossPlatModal = null"
    >
      <template v-if="crossPlatModal">
        <div class="card mb-3" style="padding: 12px 14px; background: var(--bg-subtle)">
          <div class="flex justify-between items-center mb-1">
            <span class="fw-600" style="font-size: 13px">一、平台分工</span>
            <span class="meta-label">未调用下游引擎</span>
          </div>
          <div class="kv-grid" style="grid-template-columns: 112px 1fr; font-size: 12.5px; gap: 4px 10px">
            <span class="kv-key">提供平台</span>
            <span class="kv-val"><span class="badge" :class="platformBadgeClass(crossPlatModal.provider_platform)">{{ crossPlatModal.provider_platform }}</span></span>
            <span class="kv-key">技术平台职责</span>
            <span class="kv-val">{{ crossPlatModal.boundary.platform_role }}</span>
            <span class="kv-key">对方平台职责</span>
            <span class="kv-val">{{ crossPlatModal.boundary.peer_platform_role }}</span>
          </div>
        </div>

        <div class="card mb-3" style="padding: 12px 14px">
          <div class="flex justify-between items-center mb-1">
            <span class="fw-600" style="font-size: 13px">二、本次访问检查</span>
            <span class="badge badge-success">通过</span>
          </div>
          <div class="table-wrap">
            <table class="data-table" style="font-size: 12.5px">
              <thead><tr><th style="padding: 6px 10px">检查项</th><th style="padding: 6px 10px">结果</th><th style="padding: 6px 10px">详情</th></tr></thead>
              <tbody>
                <tr v-for="chk in crossPlatModal.verified_checks" :key="chk.item">
                  <td class="fw-600" style="padding: 5px 10px">{{ chk.item }}</td>
                  <td style="padding: 5px 10px"><span class="badge badge-success">{{ chk.status }}</span></td>
                  <td class="text-secondary" style="padding: 5px 10px">{{ chk.detail }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="card mb-3" style="padding: 12px 14px; background: var(--bg-subtle)">
          <div class="flex justify-between items-center mb-1">
            <span class="fw-600" style="font-size: 13px">三、拟传递的授权信息</span>
            <span class="badge badge-warning">仅作预览，尚未发送</span>
          </div>
          <div class="kv-grid" style="grid-template-columns: 112px 1fr; font-size: 12.5px; gap: 4px 10px">
            <span class="kv-key">租户 / 档位</span>
            <span class="kv-val mono">{{ crossPlatModal.context_preview.tenant_id }} · {{ crossPlatModal.context_preview.isolation_tier }}</span>
            <span class="kv-key">角色 / 场站范围</span>
            <span class="kv-val">{{ roleLabel(crossPlatModal.context_preview.role_code) }} · <strong>{{ crossPlatModal.context_preview.org_scope_label }}</strong></span>
            <span class="kv-key">数据访问范围</span>
            <span class="kv-val">{{ crossPlatModal.context_preview.data_boundary_contract }}</span>
            <template v-if="crossPlatModal.context_preview.token_metering_contract">
              <span class="kv-key">Token 用量限制</span>
              <span class="kv-val">{{ crossPlatModal.context_preview.token_metering_contract }}</span>
            </template>
          </div>
          <div class="text-muted mt-1" style="font-size: 11.5px">{{ crossPlatModal.context_preview.note }}</div>
        </div>

        <div class="card" style="padding: 12px 14px; background: var(--bg-subtle)">
          <div class="flex justify-between items-center mb-1">
            <span class="fw-600" style="font-size: 13px">四、审计与用量记录</span>
            <span class="meta-label">实测</span>
          </div>
          <div class="kv-grid" style="grid-template-columns: 112px 1fr; font-size: 12.5px; gap: 4px 10px">
            <span class="kv-key">请求 ID</span>
            <span class="kv-val mono">{{ crossPlatModal.audit_and_metering.request_id }}</span>
            <span class="kv-key">审计事件 / 序号</span>
            <span class="kv-val mono">{{ crossPlatModal.audit_and_metering.audit_action }} · {{ crossPlatModal.audit_and_metering.audit_ref }}</span>
            <span class="kv-key">调用结论</span>
            <span class="kv-val">{{ crossPlatModal.audit_and_metering.audit_outcome }}</span>
            <span class="kv-key">用量说明</span>
            <span class="kv-val">{{ crossPlatModal.audit_and_metering.showback_note }}</span>
          </div>
        </div>
      </template>
      <template #footer>
        <button class="btn btn-primary" @click="crossPlatModal = null">关闭</button>
      </template>
    </Modal>
  </div>
</template>

<style scoped>
.launcher-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 13px;
  border: 1px solid var(--border);
  border-radius: 8px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.launcher-row:hover {
  border-color: #93c5fd;
  background: var(--bg-subtle);
}
.recalc-form {
  display: grid;
  grid-template-columns: minmax(160px, 1fr) max-content;
  align-items: end;
  gap: 12px;
}
.recalc-form .form-group {
  margin-bottom: 0;
  min-width: 0;
}
.recalc-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
.recalc-actions .btn {
  height: 36px;
}
@media (max-width: 640px) {
  .recalc-form {
    grid-template-columns: 1fr;
  }
}
</style>
