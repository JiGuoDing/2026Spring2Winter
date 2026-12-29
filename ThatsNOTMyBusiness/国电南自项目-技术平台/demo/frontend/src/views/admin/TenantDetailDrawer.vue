<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Drawer from '../../components/common/Drawer.vue'
import ProgressBar from '../../components/common/ProgressBar.vue'
import { apiFetch } from '../../api'
import { fmtTime, modeLabel, platformBadgeClass, statusBadgeClass, statusLabel } from '../../utils'

const props = defineProps<{
  open: boolean
  tenant: any | null
  catalog: any[]
  isSuperAdmin: boolean
}>()

const emit = defineEmits<{
  close: []
  changed: []
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const tab = ref<'info' | 'subs' | 'resources' | 'events'>('info')
const progress = ref<any>(null)
const progressErr = ref('')
const bindings = ref<any>(null)
const bindingsLoading = ref(false)
const bindingsErr = ref('')
const busy = ref('')
let loadSeq = 0
let bindSeq = 0

function managementLabel(t: any): string {
  if (!t) return '-'
  if (t.level === 1) return '一级统筹管理'
  return t.self_managed_enabled ? '二级独立自管' : '所属一级代管'
}

function resetState() {
  loadSeq++
  bindSeq++
  progress.value = null
  progressErr.value = ''
  bindings.value = null
  bindingsLoading.value = false
  bindingsErr.value = ''
  busy.value = ''
}

async function loadProgress() {
  const tid = props.tenant?.tenant_id
  if (!tid || !props.open) return
  const seq = ++loadSeq
  progressErr.value = ''
  const res = await apiFetch(`/admin/api/tenants/${tid}/progress`)
  if (seq !== loadSeq || !props.open || props.tenant?.tenant_id !== tid) return
  if (!res.ok) {
    // 若已持有同一租户的有效进度快照，刷新失败时保留最近一次成功结果，避免回退至旧列表隐藏重试入口
    if (progress.value?.tenant?.tenant_id !== tid) progress.value = null
    progressErr.value = res.data?.detail || '暂无法刷新最新开通进度，当前保留上次成功加载的数据'
    return
  }
  if (res.data?.tenant?.tenant_id !== tid) {
    if (progress.value?.tenant?.tenant_id !== tid) progress.value = null
    progressErr.value = '响应租户标识不一致，已忽略'
    return
  }
  progress.value = res.data
}

async function loadBindings() {
  const tid = props.tenant?.tenant_id
  if (!tid || !props.open) return
  const seq = ++bindSeq
  bindingsLoading.value = true
  bindingsErr.value = ''
  const res = await apiFetch(`/admin/api/tenants/${tid}/resource-bindings`)
  if (seq !== bindSeq || !props.open || props.tenant?.tenant_id !== tid) return
  bindingsLoading.value = false
  if (!res.ok) {
    bindings.value = null
    bindingsErr.value = res.data?.detail || '暂无法核验基础资源与隔离状态'
    return
  }
  if (res.data?.tenant_id !== tid) {
    bindings.value = null
    bindingsErr.value = '响应租户标识不一致，已忽略'
    return
  }
  bindings.value = res.data
}

watch(
  () => [props.open, props.tenant?.tenant_id] as const,
  ([open, tid], [oldOpen, oldTid]) => {
    // 父组件刷新同租户对象时不清空有效快照，也不重置当前所在页签
    if (open === oldOpen && tid === oldTid) return
    resetState()
    tab.value = 'info'
    if (open && tid) {
      loadProgress()
    }
  }
)

watch(tab, (t) => {
  if (!props.open || !props.tenant?.tenant_id) return
  if (t === 'subs' || t === 'events') loadProgress()
  if (t === 'resources' && !bindings.value && !bindingsLoading.value) {
    loadBindings()
  }
})

function serviceName(sid: string): string {
  return props.catalog.find((c) => c.service_id === sid)?.service_name || sid
}

function servicePlatform(sid: string): string {
  return props.catalog.find((c) => c.service_id === sid)?.provider_platform || '技术平台'
}

const effectiveStatus = computed(() => progress.value?.tenant?.status || props.tenant?.status || '')

const activeSubs = computed(() => {
  const src = progress.value?.subscriptions ?? props.tenant?.subscriptions ?? []
  return src.filter((s: any) => s.status !== 'Unsubscribed')
})

function dbBadgeClass(state: string): string {
  if (state === 'initialized_force_rls') return 'badge-success'
  if (state === 'not_applicable') return 'badge-neutral'
  if (state === 'provisioning' || state === 'frozen_preserved') return 'badge-info'
  if (state === 'incomplete' || state === 'policy_abnormal' || state === 'unexpected_schema') return 'badge-warning'
  return 'badge-danger'
}

function componentBadgeClass(evidence: string): string {
  if (evidence === 'pg_substituted') return 'badge-info'
  if (evidence === 'simulation') return 'badge-neutral'
  return 'badge-neutral'
}

function isSimulatedEvent(ev: any): boolean {
  const st = String(ev?.stage || '')
  const dt = String(ev?.detail || '')
  return st === '阶段一·底座创建' || st === '运维回调完成' || dt.includes('模拟')
}

async function retrySub(serviceId: string) {
  const tid = props.tenant?.tenant_id
  if (!tid) return
  busy.value = serviceId
  const res = await apiFetch(`/admin/api/tenants/${tid}/subscriptions/${serviceId}/retry`, { method: 'POST' })
  const stillSame = props.open && props.tenant?.tenant_id === tid
  if (stillSame) busy.value = ''
  if (!res.ok) {
    if (stillSame) emit('notify', res.data?.detail || '重试失败', 'error')
    return
  }
  const msg = res.data.status === 'PendingOps'
    ? `重型服务 ${serviceId} 已转入运维协同（工单 ${res.data.ops_ticket_no || '-'}）`
    : `服务 ${serviceId} 已重试恢复就绪`
  emit('notify', msg, res.data.status === 'PendingOps' ? 'warning' : 'success')
  emit('changed')
  if (!stillSame) return
  await loadProgress()
  if (tab.value === 'resources') await loadBindings()
}
</script>

<template>
  <Drawer
    :open="open"
    :title="tenant ? tenant.tenant_name : '租户详情'"
    :subtitle="tenant ? `${tenant.tenant_id} · ${tenant.isolation_tier} · ${tenant.level === 1 ? '一级省公司' : '二级业务单位'}` : ''"
    width="640px"
    @close="emit('close')"
  >
    <template v-if="tenant">
      <div class="sub-tabs mb-4" style="flex-wrap: wrap">
        <button class="sub-tab" :class="{ active: tab === 'info' }" @click="tab = 'info'">基本信息与配额</button>
        <button class="sub-tab" :class="{ active: tab === 'subs' }" @click="tab = 'subs'">已订购服务 ({{ activeSubs.length }})</button>
        <button class="sub-tab" :class="{ active: tab === 'resources' }" @click="tab = 'resources'">基础资源与隔离</button>
        <button class="sub-tab" :class="{ active: tab === 'events' }" @click="tab = 'events'">生命周期事件</button>
      </div>

      <div v-if="tab === 'info'">
        <div class="kv-grid mb-4">
          <span class="kv-key">租户编码</span><span class="kv-val mono">{{ tenant.tenant_id }}</span>
          <span class="kv-key">运行状态</span><span class="kv-val"><span class="badge" :class="statusBadgeClass(effectiveStatus)">{{ statusLabel(effectiveStatus) }}</span></span>
          <span class="kv-key">隔离档位</span><span class="kv-val"><span class="badge badge-tier">{{ tenant.isolation_tier }}</span></span>
          <span class="kv-key">所属父级</span><span class="kv-val mono">{{ tenant.parent_id || '集团根节点' }}</span>
          <span class="kv-key">管理模式</span><span class="kv-val">{{ managementLabel(tenant) }}</span>
          <span class="kv-key">资源池</span><span class="kv-val mono">{{ tenant.pool_id || '-' }}</span>
          <span class="kv-key">成本中心</span><span class="kv-val mono">{{ tenant.cost_center || '-' }}</span>
          <span class="kv-key">有效成员</span><span class="kv-val">{{ tenant.member_count ?? 0 }} 人</span>
          <span class="kv-key">信任分类</span><span class="kv-val">{{ tenant.trust_class }} 类</span>
          <span class="kv-key">创建时间</span><span class="kv-val">{{ fmtTime(tenant.created_at) }}</span>
        </div>

        <div class="card" style="background: var(--bg-subtle); padding: 14px 16px">
          <div class="fw-600 mb-3">当前配额（v{{ tenant.quota_version || 1 }}）</div>
          <div class="flex-col gap-3">
            <ProgressBar
              :value="tenant.reserved_cpu || 0"
              :max="tenant.cpu_limit || 1"
              label="服务预占 CPU / 核定上限"
              :right-text="`${tenant.reserved_cpu || 0} / ${tenant.cpu_limit || 0} 核`"
            />
            <ProgressBar
              :value="tenant.cpu_usage_sample || 0"
              :max="tenant.cpu_limit || 1"
              label="CPU 用量（样例） / 核定上限"
              :right-text="`${tenant.cpu_usage_sample || 0} / ${tenant.cpu_limit || 0} 核`"
            />
            <ProgressBar
              :value="tenant.window_used || 0"
              :max="tenant.api_qps_limit || 20"
              label="近 10 秒请求数"
              :right-text="`${tenant.window_used || 0} / ${tenant.api_qps_limit || 20} 次/10秒`"
            />
          </div>
        </div>
      </div>

      <div v-else-if="tab === 'subs'">
        <div v-if="progressErr" class="banner banner-warning mb-3">{{ progressErr }}</div>
        <div class="flex justify-between items-center mb-3 wrap gap-2">
          <span class="text-muted" style="font-size: 12.5px">以最新开通进度为准（提前关闭向导后可在此刷新并重试失败项）</span>
          <button type="button" class="btn btn-sm" @click="loadProgress">刷新状态</button>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>服务</th><th>交付模式</th><th>状态</th><th>运行状态</th><th>操作</th></tr>
            </thead>
            <tbody>
              <tr v-for="s in activeSubs" :key="s.service_id">
                <td>
                  <div class="flex items-center gap-2 wrap">
                    <span class="fw-600">{{ serviceName(s.service_id) }}</span>
                    <span class="badge" :class="platformBadgeClass(servicePlatform(s.service_id))" style="font-size: 10.5px; padding: 1px 6px">{{ servicePlatform(s.service_id) }}</span>
                  </div>
                  <div class="mono text-muted">{{ s.service_id }}</div>
                  <div v-if="s.last_error" class="text-danger" style="font-size: 12px">{{ s.last_error }}</div>
                </td>
                <td><span class="badge" :class="`badge-mode-${s.delivery_mode.toLowerCase()}`">{{ modeLabel(s.delivery_mode) }}</span></td>
                <td><span class="badge" :class="statusBadgeClass(s.status)">{{ statusLabel(s.status) }}</span></td>
                <td class="text-muted">{{ statusLabel(s.runtime_state) }}</td>
                <td>
                  <button
                    v-if="s.status === 'Failed' && isSuperAdmin"
                    class="btn btn-sm btn-primary"
                    :disabled="busy === s.service_id"
                    @click="retrySub(s.service_id)"
                  >
                    重试恢复
                  </button>
                  <span v-else class="text-muted">-</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-else-if="tab === 'resources'">
        <div class="flex justify-between items-center mb-3 wrap gap-2">
          <span class="text-muted" style="font-size: 12.5px">
            <template v-if="bindings?.checked_at">核验时间：{{ fmtTime(bindings.checked_at) }}</template>
            <template v-else>只读核验 PostgreSQL 系统目录，不读取业务数据</template>
          </span>
          <button class="btn btn-sm" :disabled="bindingsLoading" @click="loadBindings">
            {{ bindingsLoading ? '核验中…' : '重新核验' }}
          </button>
        </div>

        <div v-if="bindingsErr" class="banner banner-warning">{{ bindingsErr }}</div>
        <div v-else-if="bindingsLoading && !bindings" class="empty-state" style="padding: 20px">正在核验基础资源与隔离状态…</div>

        <!-- 一级省公司 -->
        <template v-else-if="bindings && bindings.level === 1">
          <div class="card mb-3" style="background: var(--bg-subtle); padding: 14px 16px">
            <div class="flex justify-between items-center mb-3 wrap gap-2">
              <span class="fw-600">省内资源分配</span>
              <span class="badge badge-neutral">一级统筹管理</span>
            </div>
            <div class="res-kv">
              <span class="kv-key">核定总额</span>
              <span class="kv-val mono">{{ bindings.provincial_allocation.total_cpu_limit }} 核</span>
              <span class="kv-key">下属单位已分配</span>
              <span class="kv-val mono">{{ bindings.provincial_allocation.children_allocated_cpu }} 核（{{ bindings.provincial_allocation.child_count }} 家二级单位）</span>
              <span class="kv-key">剩余可分配</span>
              <span class="kv-val mono">{{ bindings.provincial_allocation.remaining_cpu }} 核</span>
              <span class="kv-key">共享资源池占用</span>
              <span class="kv-val mono">{{ bindings.provincial_allocation.shared_pool_cpu }} 核</span>
              <span class="kv-key">独占节点池占用</span>
              <span class="kv-val mono">{{ bindings.provincial_allocation.dedicated_pool_cpu }} 核</span>
            </div>
          </div>

          <div class="card" style="padding: 14px 16px">
            <div class="flex justify-between items-center mb-2 wrap gap-2">
              <span class="fw-600">业务数据库空间</span>
              <span class="badge" :class="dbBadgeClass(bindings.database.state)">{{ bindings.database.label }}</span>
            </div>
            <p class="text-muted" style="margin: 0; font-size: 13px; line-height: 1.6">
              {{ bindings.database.detail }}
            </p>
          </div>
        </template>

        <!-- 二级业务租户 -->
        <template v-else-if="bindings">
          <div class="card mb-3" style="background: var(--bg-subtle); padding: 14px 16px">
            <div class="flex justify-between items-center mb-3 wrap gap-2">
              <span class="fw-600">原型实时核验（PostgreSQL 目录）</span>
              <span class="badge" :class="dbBadgeClass(bindings.database.state)">{{ bindings.database.label }}</span>
            </div>
            <div class="res-kv">
              <span class="kv-key">验证数据库</span>
              <span class="kv-val">{{ bindings.database.engine }}</span>
              <span class="kv-key">业务 Schema</span>
              <span class="kv-val mono">{{ bindings.database.state === 'error' ? '未知（暂无法核验）' : (bindings.database.schema_name || '-') }}</span>
              <span class="kv-key">双表存在性</span>
              <span class="kv-val mono">{{ bindings.database.state === 'error' ? '未知（暂无法核验）' : `${bindings.database.existing_tables} / ${bindings.database.expected_tables} 张` }}</span>
              <span class="kv-key">强制 RLS 与策略</span>
              <span class="kv-val mono">{{ bindings.database.state === 'error' ? '未知（暂无法核验）' : `${bindings.database.policy_ok_tables} / ${bindings.database.expected_tables} 张（p_tenant_org_iso）` }}</span>
              <span class="kv-key">工单与设备订购</span>
              <span class="kv-val">
                {{ bindings.database.work_orders_sub_label }} · {{ bindings.database.assets_sub_label }}
              </span>
              <span class="kv-key">关联计算资源池</span>
              <span class="kv-val">
                <template v-if="bindings.pool">
                  {{ bindings.pool.pool_name }}（<span class="mono">{{ bindings.pool.pool_id }}</span>）
                  <div class="text-muted" style="font-size: 12px; margin-top: 2px">{{ bindings.pool.compute_note }}</div>
                </template>
                <span v-else class="text-muted">未分配</span>
              </span>
            </div>
            <div v-if="bindings.database.state === 'error'" class="banner banner-warning mt-3" style="margin-bottom: 0; font-size: 12.5px">
              {{ bindings.database.detail }}
            </div>
            <div class="text-muted mt-3" style="font-size: 12.5px; line-height: 1.55">
              {{ bindings.database.sample_note }}
            </div>
            <div v-if="bindings.l3_disclosure" class="banner banner-warning mt-3" style="margin-bottom: 0; font-size: 12.5px">
              {{ bindings.l3_disclosure }}
            </div>
          </div>

          <div class="card" style="padding: 14px 16px">
            <div class="flex justify-between items-center mb-3 wrap gap-2">
              <span class="fw-600">设计方案隔离映射（{{ bindings.isolation_tier }}）</span>
            </div>
            <div class="flex-col gap-2">
              <div
                v-for="c in bindings.design_components"
                :key="c.kind"
                style="border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; background: #fff"
              >
                <div class="flex justify-between items-center wrap gap-2 mb-1">
                  <span class="fw-600" style="font-size: 13px">{{ c.label }}</span>
                  <span class="badge" :class="componentBadgeClass(c.evidence)">{{ c.badge_text }}</span>
                </div>
                <div class="res-kv" style="font-size: 12.5px; gap: 4px 10px">
                  <span class="kv-key">方案选型</span>
                  <span class="kv-val">{{ c.component }}</span>
                  <span class="kv-key">隔离方式</span>
                  <span class="kv-val">{{ c.isolation_mode }}</span>
                  <span class="kv-key">派生示例</span>
                  <span class="kv-val mono">{{ c.naming_example }}</span>
                </div>
                <div class="text-muted mt-1" style="font-size: 12px; line-height: 1.5">{{ c.note }}</div>
              </div>
            </div>
            <div class="text-muted mt-3" style="font-size: 12px; line-height: 1.55">
              {{ bindings.naming_disclaimer }}
            </div>
          </div>
        </template>
      </div>

      <div v-else>
        <div v-if="progressErr" class="banner banner-warning">{{ progressErr }}</div>
        <div v-else-if="!progress?.events?.length" class="empty-state">基线预置租户，无本次编排记录。</div>
        <div v-else class="flex-col gap-2">
          <div
            v-for="ev in progress.events"
            :key="ev.event_id"
            style="border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px"
          >
            <div class="flex justify-between items-center wrap gap-2">
              <span class="fw-600">{{ ev.stage }} · {{ ev.step_name }}</span>
              <div class="flex gap-1 items-center">
                <span v-if="isSimulatedEvent(ev)" class="badge badge-neutral">模拟</span>
                <span class="badge" :class="statusBadgeClass(ev.to_state)">{{ statusLabel(ev.to_state) }}</span>
              </div>
            </div>
            <div class="text-secondary mt-1" style="font-size: 13px; overflow-wrap: anywhere">{{ ev.detail }}</div>
            <div class="text-muted mt-1" style="font-size: 12px">{{ fmtTime(ev.created_at) }}</div>
          </div>
        </div>
      </div>
    </template>
  </Drawer>
</template>

<style scoped>
.res-kv {
  display: grid;
  grid-template-columns: 112px minmax(0, 1fr);
  gap: 6px 12px;
  font-size: 13px;
}
.res-kv .kv-val {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
