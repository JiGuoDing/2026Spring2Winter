<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import Modal from '../../components/common/Modal.vue'
import Icon from '../../components/common/Icon.vue'
import AppSelect from '../../components/common/AppSelect.vue'
import CreateTenantWizardModal from './CreateTenantWizardModal.vue'
import TenantDetailDrawer from './TenantDetailDrawer.vue'
import { apiFetch } from '../../api'
import { statusBadgeClass, statusLabel } from '../../utils'

const props = defineProps<{
  isSuperAdmin: boolean
}>()

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const loading = ref(true)
const err = ref('')
const data = ref<any>(null)
const keyword = ref('')
const filterStatus = ref('all')
const filterTier = ref('all')

const tierFilterOptions = [
  { value: 'all', label: '全部隔离档位' },
  { value: 'L0', label: 'L0' },
  { value: 'L1', label: 'L1' },
  { value: 'L2', label: 'L2' },
  { value: 'L3', label: 'L3' }
]
const statusFilterOptions = [
  { value: 'all', label: '全部状态' },
  { value: 'Active', label: '运行中' },
  { value: 'Frozen', label: '已冻结' },
  { value: 'Provisioning', label: '开通中' }
]

const showWizard = ref(false)
const detailTenant = ref<any | null>(null)
const statusTarget = ref<{ tenant: any; nextStatus: 'Active' | 'Frozen' } | null>(null)
const busy = ref(false)
const collapsedProvinceIds = ref<Set<string>>(new Set())
let loadSeq = 0
const pendingRevealIds = new Set<string>()

async function load(revealTenantId?: string) {
  if (revealTenantId) pendingRevealIds.add(revealTenantId)
  const seq = ++loadSeq
  loading.value = true
  err.value = ''
  const res = await apiFetch('/admin/api/overview')
  if (seq !== loadSeq) return
  loading.value = false
  if (!res.ok) {
    err.value = data.value ? '刷新失败，当前显示上次成功加载的数据' : (res.data?.detail || '加载租户列表失败')
    return
  }
  data.value = res.data
  const tenants: any[] = res.data.tenants || []
  if (pendingRevealIds.size) {
    let next: Set<string> | null = null
    for (const rid of [...pendingRevealIds]) {
      const created = tenants.find((t: any) => t.tenant_id === rid)
      if (created) {
        if (created.parent_id && collapsedProvinceIds.value.has(created.parent_id)) {
          if (!next) next = new Set(collapsedProvinceIds.value)
          next.delete(created.parent_id)
        }
        pendingRevealIds.delete(rid)
      }
    }
    if (next) collapsedProvinceIds.value = next
  }
  if (detailTenant.value) {
    detailTenant.value = tenants.find((t: any) => t.tenant_id === detailTenant.value.tenant_id) || null
  }
}

onMounted(() => load())

const allTenants = computed<any[]>(() => data.value?.tenants || [])
const l1Tenants = computed(() => allTenants.value.filter((t: any) => t.level === 1))
const isFiltering = computed(() => Boolean(keyword.value.trim() || filterTier.value !== 'all' || filterStatus.value !== 'all'))

function matchesFilter(t: any): boolean {
  const kw = keyword.value.trim().toLowerCase()
  if (filterStatus.value !== 'all' && t.status !== filterStatus.value) return false
  if (filterTier.value !== 'all' && t.isolation_tier !== filterTier.value) return false
  if (kw && !`${t.tenant_id} ${t.tenant_name} ${t.cost_center}`.toLowerCase().includes(kw)) return false
  return true
}

function childCountOf(l1Id: string): number {
  return allTenants.value.filter((t: any) => t.level === 2 && t.parent_id === l1Id).length
}

function toggleProvince(l1Id: string) {
  if (isFiltering.value || !childCountOf(l1Id)) return
  const next = new Set(collapsedProvinceIds.value)
  if (next.has(l1Id)) next.delete(l1Id)
  else next.add(l1Id)
  collapsedProvinceIds.value = next
}

const matchedIds = computed(() => {
  const set = new Set<string>()
  for (const t of allTenants.value) {
    if (matchesFilter(t)) set.add(t.tenant_id)
  }
  return set
})

const displayRows = computed(() => {
  const all = allTenants.value
  const matched = matchedIds.value
  const filtering = isFiltering.value
  const ordered: Array<{ tenant: any; contextOnly: boolean; childCount: number }> = []
  const used = new Set<string>()

  for (const l1 of all.filter((x) => x.level === 1)) {
    const allChildren = all.filter((x) => x.level === 2 && x.parent_id === l1.tenant_id)
    const matchingChildren = filtering ? allChildren.filter((c) => matched.has(c.tenant_id)) : allChildren
    const l1Matched = !filtering || matched.has(l1.tenant_id)
    used.add(l1.tenant_id)
    for (const c of allChildren) used.add(c.tenant_id)
    if (!l1Matched && !matchingChildren.length) continue

    ordered.push({ tenant: l1, contextOnly: filtering && !matched.has(l1.tenant_id), childCount: allChildren.length })

    const shouldShowChildren = filtering || !collapsedProvinceIds.value.has(l1.tenant_id)
    if (shouldShowChildren) {
      for (const c of matchingChildren) {
        ordered.push({ tenant: c, contextOnly: false, childCount: 0 })
      }
    }
  }

  for (const t of all) {
    if (used.has(t.tenant_id)) continue
    if (!filtering || matched.has(t.tenant_id)) {
      ordered.push({ tenant: t, contextOnly: false, childCount: 0 })
    }
  }
  return ordered
})

const countText = computed(() => {
  if (isFiltering.value) return `匹配 ${matchedIds.value.size} 条`
  if (displayRows.value.length < allTenants.value.length) {
    return `共 ${allTenants.value.length} 条 · 当前显示 ${displayRows.value.length} 条`
  }
  return `共 ${allTenants.value.length} 条`
})

function onTenantCreated(tenantId?: string) {
  load(tenantId)
}

async function confirmStatusChange() {
  if (!statusTarget.value) return
  busy.value = true
  const { tenant, nextStatus } = statusTarget.value
  const res = await apiFetch(`/admin/api/tenants/${tenant.tenant_id}/status`, {
    method: 'POST',
    body: JSON.stringify({ status: nextStatus })
  })
  busy.value = false
  if (!res.ok) {
    emit('notify', res.data?.detail || '状态变更失败', 'error')
    return
  }
  emit('notify', `租户「${tenant.tenant_name}」已${nextStatus === 'Frozen' ? '冻结' : '解冻'}`, 'success')
  statusTarget.value = null
  await load()
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">租户管理</h1>
      <div class="page-actions">
        <button class="btn" :disabled="loading" @click="load()">
          <Icon name="refresh" :size="15" /> 刷新
        </button>
        <button v-if="isSuperAdmin" class="btn btn-primary" @click="showWizard = true">
          <Icon name="plus" :size="16" /> 新建租户
        </button>
      </div>
    </div>

    <div v-if="err" class="banner" :class="data ? 'banner-warning' : 'banner-danger'">{{ err }}</div>

    <div class="card">
      <div class="filter-bar">
        <input v-model="keyword" class="input" style="width: 260px" placeholder="搜索租户编码 / 名称 / 成本中心" />
        <AppSelect
          v-model="filterTier"
          :options="tierFilterOptions"
          aria-label="筛选隔离档位"
          data-select-id="admin-tenants-tier"
          style="width: 148px"
        />
        <AppSelect
          v-model="filterStatus"
          :options="statusFilterOptions"
          aria-label="筛选租户状态"
          data-select-id="admin-tenants-status"
          style="width: 136px"
        />
        <span class="text-muted" style="margin-left: auto">{{ countText }}</span>
      </div>

      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>租户名称 / 编码</th>
              <th>层级与模式</th>
              <th>隔离档位</th>
              <th>CPU 配额（预占 / 上限）</th>
              <th>窗口限额</th>
              <th>订购 / 成员</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in displayRows" :key="row.tenant.tenant_id">
              <td>
                <div :style="{ paddingLeft: row.tenant.level === 2 ? '24px' : '0' }">
                  <div class="fw-600 flex items-center gap-1" style="min-width: 0">
                    <template v-if="row.tenant.level === 1 && row.childCount > 0">
                      <button
                        type="button"
                        class="tree-toggle"
                        :disabled="isFiltering"
                        :aria-expanded="isFiltering || !collapsedProvinceIds.has(row.tenant.tenant_id)"
                        :aria-label="`${!isFiltering && collapsedProvinceIds.has(row.tenant.tenant_id) ? '展开' : '收起'}${row.tenant.tenant_name}`"
                        @click="toggleProvince(row.tenant.tenant_id)"
                      >
                        <span
                          class="expand-chevron"
                          :class="{ open: isFiltering || !collapsedProvinceIds.has(row.tenant.tenant_id) }"
                          aria-hidden="true"
                        >
                          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="9 18 15 12 9 6" /></svg>
                        </span>
                      </button>
                    </template>
                    <span v-else-if="row.tenant.level === 2" class="text-muted" style="margin-right: 4px">└</span>
                    <span>{{ row.tenant.tenant_name }}</span>
                    <span v-if="row.tenant.level === 1 && row.childCount > 0" class="text-muted" style="font-size: 12px; font-weight: 400">（{{ row.childCount }}）</span>
                    <span v-if="row.contextOnly" class="badge badge-neutral" style="font-size: 10.5px; padding: 1px 6px">上级归属</span>
                  </div>
                  <div class="mono text-muted" style="font-size: 12px" :style="{ paddingLeft: row.tenant.level === 1 && row.childCount > 0 ? '26px' : '0' }">{{ row.tenant.tenant_id }}</div>
                </div>
              </td>
              <td>
                <span class="badge badge-neutral">{{ row.tenant.level === 1 ? '一级省公司' : '二级单位' }}</span>
                <div v-if="row.tenant.level === 2 && row.tenant.self_managed_enabled" class="mt-1">
                  <span class="badge badge-info">独立自管</span>
                </div>
              </td>
              <td><span class="badge badge-tier">{{ row.tenant.isolation_tier }}</span></td>
              <td class="mono">{{ row.tenant.reserved_cpu }} / {{ row.tenant.cpu_limit }} 核</td>
              <td class="mono">{{ row.tenant.api_qps_limit }} 次/10秒</td>
              <td class="tabular">
                {{ (row.tenant.subscriptions || []).filter((s: any) => s.status !== 'Unsubscribed').length }} 项 / {{ row.tenant.member_count }} 人
              </td>
              <td><span class="badge" :class="statusBadgeClass(row.tenant.status)">{{ statusLabel(row.tenant.status) }}</span></td>
              <td>
                <div class="flex gap-2">
                  <button class="btn btn-sm" @click="detailTenant = row.tenant">详情</button>
                  <template v-if="isSuperAdmin && row.tenant.level === 2">
                    <button
                      v-if="row.tenant.status === 'Active'"
                      class="btn btn-sm btn-danger"
                      @click="statusTarget = { tenant: row.tenant, nextStatus: 'Frozen' }"
                    >
                      冻结
                    </button>
                    <button
                      v-else-if="row.tenant.status === 'Frozen'"
                      class="btn btn-sm btn-success"
                      @click="statusTarget = { tenant: row.tenant, nextStatus: 'Active' }"
                    >
                      解冻
                    </button>
                  </template>
                </div>
              </td>
            </tr>
            <tr v-if="!displayRows.length && !loading">
              <td colspan="8" class="empty-state">未匹配到符合筛选条件的租户。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <CreateTenantWizardModal
      :open="showWizard"
      :l1-tenants="l1Tenants"
      :catalog="data?.catalog || []"
      :templates="data?.templates || []"
      @close="showWizard = false"
      @created="onTenantCreated"
      @notify="(m, t) => emit('notify', m, t)"
    />

    <TenantDetailDrawer
      :open="!!detailTenant"
      :tenant="detailTenant"
      :catalog="data?.catalog || []"
      :is-super-admin="isSuperAdmin"
      @close="detailTenant = null"
      @changed="load()"
      @notify="(m, t) => emit('notify', m, t)"
    />

    <Modal
      :open="!!statusTarget"
      :title="statusTarget?.nextStatus === 'Frozen' ? '确认冻结租户' : '确认解冻租户'"
      size="sm"
      @close="statusTarget = null"
    >
      <p v-if="statusTarget" style="margin: 0; line-height: 1.6">
        确定将租户 <strong>{{ statusTarget.tenant.tenant_name }}</strong>（<span class="mono">{{ statusTarget.tenant.tenant_id }}</span>）变更为
        <strong>{{ statusTarget.nextStatus === 'Frozen' ? '冻结' : '运行中' }}</strong>？
      </p>
      <p v-if="statusTarget?.nextStatus === 'Frozen'" class="text-muted mt-2" style="margin-bottom: 0">
        冻结后将拦截业务访问并停止其模式 B 独占实例，全部业务数据与失败订购状态完整保留。
      </p>
      <template #footer>
        <button class="btn" @click="statusTarget = null">取消</button>
        <button
          class="btn"
          :class="statusTarget?.nextStatus === 'Frozen' ? 'btn-danger' : 'btn-primary'"
          :disabled="busy"
          @click="confirmStatusChange"
        >
          {{ busy ? '处理中…' : '确认执行' }}
        </button>
      </template>
    </Modal>
  </div>
</template>
