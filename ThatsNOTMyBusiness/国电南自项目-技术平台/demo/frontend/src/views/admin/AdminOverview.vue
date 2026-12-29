<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import StatCard from '../../components/common/StatCard.vue'
import ProgressBar from '../../components/common/ProgressBar.vue'
import TenantDetailDrawer from './TenantDetailDrawer.vue'
import { apiFetch } from '../../api'
import { actionTypeLabel, fmtTime, platformBadgeClass, PROVIDER_PLATFORM_ORDER, statusBadgeClass, statusLabel } from '../../utils'

const emit = defineEmits<{
  navigate: [path: string]
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const loading = ref(true)
const err = ref('')
const data = ref<any>(null)
const expandedProvinceId = ref<string | null>(null)
const expandedPoolId = ref<string | null>(null)
const detailTenant = ref<any | null>(null)
let loadSeq = 0

async function load() {
  const seq = ++loadSeq
  loading.value = true
  err.value = ''
  const res = await apiFetch('/admin/api/overview')
  if (seq !== loadSeq) return
  loading.value = false
  if (!res.ok) {
    err.value = data.value ? '刷新失败，当前显示上次成功加载的数据' : (res.data?.detail || '加载总览数据失败')
    return
  }
  data.value = res.data
  const tenants: any[] = res.data?.tenants || []
  const pools: any[] = res.data?.pools || []
  if (expandedProvinceId.value && !tenants.some((t: any) => t.level === 1 && t.tenant_id === expandedProvinceId.value)) {
    expandedProvinceId.value = null
  }
  if (expandedPoolId.value && !pools.some((p: any) => p.pool_id === expandedPoolId.value)) {
    expandedPoolId.value = null
  }
  if (detailTenant.value) {
    detailTenant.value = tenants.find((t: any) => t.tenant_id === detailTenant.value.tenant_id) || null
  }
}

onMounted(load)

const l1Tenants = computed(() => (data.value?.tenants || []).filter((t: any) => t.level === 1))
const l2Tenants = computed(() => (data.value?.tenants || []).filter((t: any) => t.level === 2))
const activeL2 = computed(() => l2Tenants.value.filter((t: any) => t.status === 'Active').length)
const nonArchivedL2 = computed(() => l2Tenants.value.filter((t: any) => t.status !== 'Archived'))
const pendingApprovals = computed(() =>
  (data.value?.change_requests || []).filter((r: any) => r.status === 'PendingApproval' || r.status === 'PendingOps')
)
const failedSubs = computed(() => {
  const out: any[] = []
  for (const t of data.value?.tenants || []) {
    for (const s of t.subscriptions || []) {
      if (s.status === 'Failed') out.push({ ...s, tenant_name: t.tenant_name })
    }
  }
  return out
})

function round2(n: number): number {
  return Math.round(n * 100) / 100
}

const totalL1Cpu = computed(() => round2(l1Tenants.value.reduce((a: number, b: any) => a + (b.cpu_limit || 0), 0)))
const totalL2Cpu = computed(() => round2(nonArchivedL2.value.reduce((a: number, b: any) => a + (b.cpu_limit || 0), 0)))

const platformStats = computed(() => {
  const counts: Record<string, number> = {}
  for (const c of data.value?.catalog || []) {
    const p = c.provider_platform || '技术平台'
    counts[p] = (counts[p] || 0) + 1
  }
  return PROVIDER_PLATFORM_ORDER.map((name) => ({ name, count: counts[name] || 0 }))
})

function tenantNameOf(tid: string | null | undefined): string {
  if (!tid) return '-'
  return (data.value?.tenants || []).find((t: any) => t.tenant_id === tid)?.tenant_name || tid
}

function poolNameOf(poolId: string | null | undefined): string {
  if (!poolId) return '-'
  return (data.value?.pools || []).find((p: any) => p.pool_id === poolId)?.pool_name || poolId
}

function provinceChildren(provId: string): any[] {
  return nonArchivedL2.value.filter((t: any) => t.parent_id === provId)
}

function l1Allocated(l1Id: string): number {
  return round2(provinceChildren(l1Id).reduce((a: number, b: any) => a + (b.cpu_limit || 0), 0))
}

function poolOccupants(poolId: string): any[] {
  return (data.value?.tenants || []).filter((t: any) => t.pool_id === poolId && t.status !== 'Archived')
}

function mgmtModeLabel(t: any): string {
  if (t.level === 1) return '一级省公司'
  return t.self_managed_enabled ? '独立自管' : '一级代管'
}

async function toggleProvince(provId: string) {
  if (!provinceChildren(provId).length) return
  if (expandedProvinceId.value === provId) {
    const panel = document.getElementById(`province-detail-${provId}`)
    const shouldRefocus = Boolean(panel && panel.contains(document.activeElement))
    expandedProvinceId.value = null
    if (shouldRefocus) {
      await nextTick()
      document.getElementById(`province-toggle-${provId}`)?.focus()
    }
  } else {
    expandedProvinceId.value = provId
  }
}

async function togglePool(poolId: string) {
  if (expandedPoolId.value === poolId) {
    const panel = document.getElementById(`pool-detail-${poolId}`)
    const shouldRefocus = Boolean(panel && panel.contains(document.activeElement))
    expandedPoolId.value = null
    if (shouldRefocus) {
      await nextTick()
      document.getElementById(`pool-toggle-${poolId}`)?.focus()
    }
  } else {
    expandedPoolId.value = poolId
  }
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">平台总览</h1>
      <div class="page-actions">
        <button class="btn" :disabled="loading" @click="load">刷新</button>
        <button class="btn btn-primary" @click="emit('navigate', '/admin/tenants')">管理租户</button>
      </div>
    </div>

    <div v-if="err" class="banner" :class="data ? 'banner-warning' : 'banner-danger'">{{ err }}</div>
    <div v-if="loading && !data" class="card empty-state">正在加载平台运行指标…</div>

    <template v-else-if="data">
      <div class="grid-4 mb-3">
        <StatCard label="在管租户总数" :value="data.tenants.length" :sub="`一级 ${l1Tenants.length} · 二级 ${l2Tenants.length}（运行 ${activeL2}）`" tone="primary" />
        <StatCard label="CPU 配额总量" :value="`${totalL1Cpu} 核`" :sub="`二级已分 ${totalL2Cpu} 核 · 余量 ${round2(totalL1Cpu - totalL2Cpu)} 核`" tone="success" />
        <StatCard label="服务目录与待处理" :value="`${data.catalog.length} 项`" :sub="`待审批/运维 ${pendingApprovals.length} · 失败项 ${failedSubs.length}`" :tone="pendingApprovals.length || failedSubs.length ? 'warning' : 'default'" />
        <StatCard
          label="测点复算实例"
          :value="data.mode_b?.running ? '使用中' : '空闲'"
          :sub="data.mode_b?.running ? `${tenantNameOf(data.mode_b.bound_tenant_id)} · 已运行 ${data.mode_b.uptime_sec || 0} 秒` : '首次复算时自动启动'"
          :tone="data.mode_b?.running ? 'primary' : 'default'"
        />
      </div>

      <div class="card mb-3" style="padding: 9px 14px; display: flex; align-items: center; gap: 12px; flex-wrap: wrap">
        <div class="flex items-center gap-2 wrap">
          <span class="fw-600" style="font-size: 12.5px; color: var(--brand-navy)">跨平台服务分布</span>
          <button
            v-for="ps in platformStats"
            :key="ps.name"
            class="badge"
            :class="platformBadgeClass(ps.name)"
            style="cursor: pointer; padding: 3px 10px"
            :style="ps.name === '既有及外部系统' ? { opacity: 0.78 } : {}"
            @click="emit('navigate', `/admin/catalog?provider=${encodeURIComponent(ps.name)}`)"
          >
            {{ ps.name }} <strong class="mono">{{ ps.count }}</strong>
          </button>
        </div>
      </div>

      <div class="grid-2 paired-cards mb-4">
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">省公司 CPU 配额分配进度</h2>
            <button class="btn btn-ghost btn-sm" @click="emit('navigate', '/admin/quotas')">查看资源池 →</button>
          </div>
          <div class="flex-col">
            <div v-for="p in l1Tenants" :key="p.tenant_id" class="expand-block">
              <div
                class="expand-row-click"
                :style="{ cursor: provinceChildren(p.tenant_id).length ? 'pointer' : 'default' }"
                @click="toggleProvince(p.tenant_id)"
              >
                <div class="expand-row-head">
                  <button
                    :id="`province-toggle-${p.tenant_id}`"
                    type="button"
                    class="expand-toggle"
                    :disabled="!provinceChildren(p.tenant_id).length"
                    :aria-expanded="expandedProvinceId === p.tenant_id"
                    :aria-controls="expandedProvinceId === p.tenant_id ? `province-detail-${p.tenant_id}` : undefined"
                    @click.stop="toggleProvince(p.tenant_id)"
                  >
                    <span
                      v-if="provinceChildren(p.tenant_id).length"
                      class="expand-chevron"
                      :class="{ open: expandedProvinceId === p.tenant_id }"
                      aria-hidden="true"
                    >
                      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="9 18 15 12 9 6" /></svg>
                    </span>
                    <span class="expand-title">{{ p.tenant_name }}（<span class="mono" style="font-weight: 500; font-size: 12px">{{ p.tenant_id }}</span> · {{ p.isolation_tier }}）</span>
                  </button>
                  <span class="mono fw-600" style="font-size: 12.5px; white-space: nowrap; flex-shrink: 0">{{ l1Allocated(p.tenant_id) }} / {{ p.cpu_limit }} 核</span>
                </div>
                <ProgressBar
                  :value="l1Allocated(p.tenant_id)"
                  :max="p.cpu_limit"
                  :height="10"
                />
                <div class="text-muted mt-1" style="font-size: 12px">
                  {{ provinceChildren(p.tenant_id).length }} 家二级单位 · 余 {{ round2(p.cpu_limit - l1Allocated(p.tenant_id)) }} 核 · {{ p.api_qps_limit }} 次/10秒
                </div>
              </div>
              <div
                :id="`province-detail-${p.tenant_id}`"
                class="collapse-shell"
                :class="{ 'is-open': expandedProvinceId === p.tenant_id }"
                :inert="expandedProvinceId !== p.tenant_id || undefined"
                role="region"
                :aria-label="`${p.tenant_name}下属二级单位`"
              >
                <div class="collapse-inner">
                  <div class="expand-panel">
                    <div v-for="ch in provinceChildren(p.tenant_id)" :key="ch.tenant_id" class="expand-detail-row">
                      <div class="expand-detail-line">
                        <div class="flex items-center gap-1 wrap" style="min-width: 0">
                          <span class="expand-detail-name">{{ ch.tenant_name }}</span>
                          <span class="badge badge-tier" style="font-size: 11px; padding: 1px 6px">{{ ch.isolation_tier }}</span>
                          <span class="badge badge-neutral" style="font-size: 11px; padding: 1px 6px">{{ mgmtModeLabel(ch) }}</span>
                        </div>
                        <span class="badge" :class="statusBadgeClass(ch.status)" style="font-size: 11px; padding: 1px 6px">{{ statusLabel(ch.status) }}</span>
                      </div>
                      <div class="expand-detail-line mt-1">
                        <span class="expand-detail-meta tabular">预占 {{ ch.reserved_cpu }} / 核定 {{ ch.cpu_limit }} 核 · {{ poolNameOf(ch.pool_id) }}</span>
                        <button type="button" class="link-btn" @click="detailTenant = ch">详情</button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h2 class="card-title">资源池容量与分配</h2>
          </div>
          <div class="flex-col">
            <div v-for="pool in data.pools" :key="pool.pool_id" class="expand-block">
              <div class="expand-row-click" style="cursor: pointer" @click="togglePool(pool.pool_id)">
                <div class="expand-row-head">
                  <button
                    :id="`pool-toggle-${pool.pool_id}`"
                    type="button"
                    class="expand-toggle"
                    :aria-expanded="expandedPoolId === pool.pool_id"
                    :aria-controls="expandedPoolId === pool.pool_id ? `pool-detail-${pool.pool_id}` : undefined"
                    @click.stop="togglePool(pool.pool_id)"
                  >
                    <span
                      class="expand-chevron"
                      :class="{ open: expandedPoolId === pool.pool_id }"
                      aria-hidden="true"
                    >
                      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="9 18 15 12 9 6" /></svg>
                    </span>
                    <span class="expand-title">{{ pool.pool_name }}（{{ pool.tier_scope }}）</span>
                  </button>
                  <span class="mono fw-600" style="font-size: 12.5px; white-space: nowrap; flex-shrink: 0">{{ pool.allocated_cpu }} / {{ pool.safe_cpu_limit }} 核</span>
                </div>
                <ProgressBar
                  :value="pool.allocated_cpu"
                  :max="pool.safe_cpu_limit"
                  :height="10"
                />
                <div class="text-muted mt-1" style="font-size: 12px">
                  余 {{ pool.remaining_cpu }} 核 · {{ poolOccupants(pool.pool_id).length }} 家单位 · <span class="mono">{{ pool.pool_id }}</span>
                </div>
              </div>
              <div
                :id="`pool-detail-${pool.pool_id}`"
                class="collapse-shell"
                :class="{ 'is-open': expandedPoolId === pool.pool_id }"
                :inert="expandedPoolId !== pool.pool_id || undefined"
                role="region"
                :aria-label="`${pool.pool_name}占用单位`"
              >
                <div class="collapse-inner">
                  <div class="expand-panel">
                    <div v-if="!poolOccupants(pool.pool_id).length" class="expand-empty">当前无租户占用</div>
                    <div v-for="occ in poolOccupants(pool.pool_id)" :key="occ.tenant_id" class="expand-detail-row">
                      <div class="expand-detail-line">
                        <div class="flex items-center gap-1 wrap" style="min-width: 0">
                          <span class="expand-detail-name">{{ occ.tenant_name }}</span>
                          <span class="badge badge-tier" style="font-size: 11px; padding: 1px 6px">{{ occ.isolation_tier }}</span>
                          <span v-if="occ.status !== 'Active'" class="badge" :class="statusBadgeClass(occ.status)" style="font-size: 11px; padding: 1px 6px">{{ statusLabel(occ.status) }}</span>
                        </div>
                        <span class="expand-detail-meta tabular">已分 {{ occ.cpu_limit }} 核 · 预占 {{ occ.reserved_cpu }} 核</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="grid-2 paired-cards">
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">待处理申请与工单</h2>
            <button class="btn btn-ghost btn-sm" @click="emit('navigate', '/admin/subscriptions')">进入处理 →</button>
          </div>
          <div v-if="!pendingApprovals.length && !failedSubs.length" class="empty-state" style="padding: 20px">
            暂无待处理的申请或工单。
          </div>
          <div v-else class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>单号 / 对象</th>
                  <th>类型</th>
                  <th>状态</th>
                  <th>时间 / 说明</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in pendingApprovals.slice(0, 6)" :key="r.request_id">
                  <td>
                    <div class="fw-600">{{ r.tenant_name }}</div>
                    <div class="mono text-muted">{{ r.ops_ticket_no || r.request_id }}</div>
                  </td>
                  <td>{{ actionTypeLabel(r.action_type) }}</td>
                  <td><span class="badge" :class="statusBadgeClass(r.status)">{{ statusLabel(r.status) }}</span></td>
                  <td class="text-muted">{{ fmtTime(r.created_at) }}</td>
                </tr>
                <tr v-for="f in failedSubs" :key="`${f.tenant_id}-${f.service_id}`">
                  <td>
                    <div class="fw-600">{{ f.tenant_name }}</div>
                    <div class="mono text-muted">{{ f.service_id }}</div>
                  </td>
                  <td>阶段二失败项</td>
                  <td><span class="badge badge-danger">开通失败</span></td>
                  <td class="text-muted">{{ f.last_error || '-' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h2 class="card-title">近期租户动态</h2>
            <button class="btn btn-ghost btn-sm" @click="emit('navigate', '/admin/governance')">查看审计日志 →</button>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>租户</th>
                  <th>阶段 / 动作</th>
                  <th>变更</th>
                  <th>时间</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="ev in (data.lifecycle_events || []).slice(0, 6)" :key="ev.event_id">
                  <td class="mono">{{ ev.tenant_id }}</td>
                  <td>
                    <div class="fw-600" style="font-size: 13px">{{ ev.step_name }}</div>
                    <div class="text-muted">{{ ev.stage }}</div>
                  </td>
                  <td>
                    <span class="badge" :class="statusBadgeClass(ev.to_state)">{{ statusLabel(ev.to_state) }}</span>
                  </td>
                  <td class="text-muted">{{ fmtTime(ev.created_at) }}</td>
                </tr>
                <tr v-if="!(data.lifecycle_events || []).length">
                  <td colspan="4" class="empty-state" style="padding: 20px">暂无动态记录。</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <TenantDetailDrawer
        :open="!!detailTenant"
        :tenant="detailTenant"
        :catalog="data?.catalog || []"
        :is-super-admin="false"
        @close="detailTenant = null"
        @changed="load"
        @notify="(m, t) => emit('notify', m, t)"
      />
    </template>
  </div>
</template>
