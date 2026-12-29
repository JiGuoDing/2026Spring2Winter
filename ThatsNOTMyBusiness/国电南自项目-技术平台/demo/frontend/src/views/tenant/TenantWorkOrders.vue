<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import Modal from '../../components/common/Modal.vue'
import AppSelect from '../../components/common/AppSelect.vue'
import StatCard from '../../components/common/StatCard.vue'
import Icon from '../../components/common/Icon.vue'
import { apiFetch } from '../../api'
import { fmtTime, roleLabel, statusLabel } from '../../utils'

const props = defineProps<{
  tenantId: string
  initialTab?: 'orders' | 'assets' | 'defects'
}>()

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
  openRlsCheck: []
  changeTab: [tab: 'orders' | 'assets' | 'defects']
}>()

const subTab = ref<'orders' | 'assets' | 'defects'>(props.initialTab || 'orders')
const loading = ref(true)
const defectsLoading = ref(false)
const ws = ref<any>(null)
const orders = ref<any[]>([])
const assets = ref<any[]>([])
const defects = ref<any>(null)
const woErr = ref('')
const assetErr = ref('')
const defErr = ref('')
const expandedOrderId = ref<string | null>(null)
const confirmTarget = ref<{ order: any; nextStatus: string } | null>(null)
const lastConfirmTarget = ref<{ order: any; nextStatus: string } | null>(null)
const transitionSubmitting = ref(false)
let loadSeq = 0
let defectsSeq = 0

const showWoModal = ref(false)
const showAssetModal = ref(false)
const busy = ref(false)

const woForm = reactive({
  org_id: '',
  asset_id: '',
  title: '',
  description: '',
  device_code: '',
  assignee: '值班人员',
  contact_phone: '13800008899',
  quote_amount: 12000
})

const assetForm = reactive({
  org_id: '',
  device_code: '',
  device_name: '',
  device_type: '风机',
  commissioned_at: '2026-01-15',
  responsible_person: '值班专工'
})

const STATUS_STEPS = ['待处理', '执行中', '待验收', '已完成']

const deviceTypeOptions = [
  { value: '风机', label: '风机' },
  { value: '升压变', label: '升压变' },
  { value: '逆变器', label: '逆变器' },
  { value: '汽轮机', label: '汽轮机' },
  { value: '储能舱', label: '储能舱' }
]

const allowedSet = computed(() => new Set<string>(ws.value?.allowed_services || []))
const defectsSub = computed(() => (ws.value?.subscriptions || []).find((s: any) => s.service_id === 'svc-defects') || null)
const defectsBlockedReason = computed(() => {
  if (!ws.value) return ''
  if (!defectsSub.value) return '本单位尚未订购「工单统计」，请联系租户管理员申请开通。'
  if (defectsSub.value.status !== 'Ready') return `「工单统计」当前状态为「${statusLabel(defectsSub.value.status)}」，暂不可用。`
  if (!allowedSet.value.has('svc-defects')) return '当前账号暂未获授「工单统计」访问权限，请联系租户管理员。'
  return ''
})

const scopeOrgSummary = computed(() => {
  if (!ws.value) return '-'
  if (ws.value.actor?.all_orgs) return '全部授权场站'
  const allow = new Set<string>(ws.value.actor?.org_ids || [])
  const names = (ws.value.orgs || []).filter((o: any) => allow.has(o.org_id)).map((o: any) => o.org_name)
  return names.length ? names.join('、') : '未分配场站'
})

const writableOrgs = computed(() => {
  if (!ws.value) return []
  if (ws.value.actor.all_orgs) return ws.value.orgs || []
  const allow = new Set(ws.value.actor.org_ids || [])
  return (ws.value.orgs || []).filter((o: any) => allow.has(o.org_id))
})

const writableOrgOptions = computed(() =>
  writableOrgs.value.map((o: any) => ({ value: o.org_id, label: o.org_name }))
)

const woAssetOptions = computed(() => [
  { value: '', label: '不关联' },
  ...assets.value
    .filter((x) => x.org_id === woForm.org_id)
    .map((a) => ({ value: a.asset_id, label: `${a.device_name}（${a.device_code}）` }))
])

// 切换所属场站时清空不匹配的已选关联设备
watch(() => woForm.org_id, (newOrg) => {
  if (!woForm.asset_id) return
  const matched = assets.value.find((a) => a.asset_id === woForm.asset_id)
  if (!matched || matched.org_id !== newOrg) woForm.asset_id = ''
})

function linkedAssetFor(o: any): any | null {
  if (o.asset_id) {
    const byId = assets.value.find((a) => a.asset_id === o.asset_id)
    if (byId) return byId
  }
  if (o.device_code) {
    return assets.value.find((a) => a.device_code === o.device_code && a.org_id === o.org_id) || null
  }
  return null
}

function canWriteOrder(o: any): boolean {
  if (!ws.value?.actor || !allowedSet.value.has('svc-maint')) return false
  if (ws.value.actor.all_orgs) return true
  return (ws.value.actor.org_ids || []).includes(o.org_id)
}

function stepIndexOf(status: string): number {
  const idx = STATUS_STEPS.indexOf(status)
  return idx >= 0 ? idx : 0
}

function transitionBtnLabel(nxt: string): string {
  if (nxt === '执行中') return '开始处理'
  if (nxt === '待验收') return '提交验收'
  if (nxt === '已完成') return '确认完成'
  return nxt
}

function statusBadgeCls(st: string): string {
  if (st === '已完成') return 'badge-success'
  if (st === '待处理') return 'badge-warning'
  return 'badge-info'
}

function toggleOrder(orderId: string) {
  expandedOrderId.value = expandedOrderId.value === orderId ? null : orderId
}

function requestTransition(order: any, nextStatus: string) {
  const payload = { order, nextStatus }
  lastConfirmTarget.value = payload
  confirmTarget.value = payload
}

function closeConfirmModal() {
  if (transitionSubmitting.value) return
  confirmTarget.value = null
}

async function loadDefects() {
  if (!ws.value) return
  if (defectsBlockedReason.value) {
    defects.value = null
    defErr.value = ''
    return
  }
  const seq = ++defectsSeq
  defectsLoading.value = true
  defErr.value = ''
  const defRes = await apiFetch(`/t/${props.tenantId}/api/mode-a/defects/summary`)
  if (seq !== defectsSeq) return
  defectsLoading.value = false
  if (defRes.ok) defects.value = defRes.data
  else {
    defects.value = null
    defErr.value = defRes.data?.detail || '暂不可访问工单统计'
  }
}

async function load(preserveExpanded = false) {
  const seq = ++loadSeq
  defectsSeq++
  defectsLoading.value = false
  const prevExpanded = preserveExpanded ? expandedOrderId.value : null
  loading.value = true
  // 无论是否保留展开编号，均立即清空旧业务数据，避免撤权或冻结后残留过期工单/设备信息
  orders.value = []
  assets.value = []
  defects.value = null
  woForm.asset_id = ''
  if (!preserveExpanded) {
    ws.value = null
    expandedOrderId.value = null
  }
  woErr.value = ''
  assetErr.value = ''
  defErr.value = ''

  const wsRes = await apiFetch(`/t/${props.tenantId}/api/workspace`)
  if (seq !== loadSeq) return
  if (!wsRes.ok) {
    ws.value = null
    orders.value = []
    assets.value = []
    defects.value = null
    expandedOrderId.value = null
    woForm.asset_id = ''
    const msg = wsRes.data?.detail || '暂不可访问当前租户工作空间'
    woErr.value = msg
    assetErr.value = msg
    defErr.value = msg
    loading.value = false
    return
  }
  ws.value = wsRes.data
  const firstOrg = wsRes.data.actor.all_orgs ? wsRes.data.orgs?.[0]?.org_id : wsRes.data.actor.org_ids?.[0]
  if (firstOrg) {
    if (!woForm.org_id || !writableOrgs.value.some((o: any) => o.org_id === woForm.org_id)) woForm.org_id = firstOrg
    if (!assetForm.org_id || !writableOrgs.value.some((o: any) => o.org_id === assetForm.org_id)) assetForm.org_id = firstOrg
  }

  const allowed = new Set<string>(wsRes.data.allowed_services || [])
  const tasks: Promise<void>[] = []

  if (allowed.has('svc-maint')) {
    tasks.push(
      apiFetch(`/t/${props.tenantId}/api/mode-a/work-orders`).then((woRes) => {
        if (seq !== loadSeq) return
        if (woRes.ok) {
          orders.value = woRes.data.items || []
          if (prevExpanded && orders.value.some((o) => o.order_id === prevExpanded)) {
            expandedOrderId.value = prevExpanded
          } else {
            expandedOrderId.value = null
          }
        } else {
          orders.value = []
          expandedOrderId.value = null
          woErr.value = woRes.data?.detail || '暂不可访问检修工单'
        }
      })
    )
  } else {
    orders.value = []
    expandedOrderId.value = null
    woErr.value = '当前单位或账号暂未获授「检修工单」服务'
  }

  if (allowed.has('svc-asset')) {
    tasks.push(
      apiFetch(`/t/${props.tenantId}/api/mode-a/assets`).then((astRes) => {
        if (seq !== loadSeq) return
        if (astRes.ok) assets.value = astRes.data.items || []
        else {
          assets.value = []
          woForm.asset_id = ''
          assetErr.value = astRes.data?.detail || '暂不可访问设备档案'
        }
      })
    )
  } else {
    assets.value = []
    woForm.asset_id = ''
    assetErr.value = '当前单位或账号暂未获授「设备档案」服务'
  }

  await Promise.all(tasks)
  if (seq !== loadSeq) return
  loading.value = false

  if (subTab.value === 'defects') {
    await loadDefects()
  }
}

function switchTab(tab: 'orders' | 'assets' | 'defects', emitRoute = true) {
  subTab.value = tab
  if (emitRoute) emit('changeTab', tab)
  if (tab === 'defects') loadDefects()
}

onMounted(() => load(false))
watch(() => props.tenantId, () => {
  subTab.value = props.initialTab || 'orders'
  load(false)
})
watch(() => props.initialTab, (val) => {
  if (val && val !== subTab.value) switchTab(val, false)
})

const nextStatusMap: Record<string, string[]> = {
  待处理: ['执行中'],
  执行中: ['待验收'],
  待验收: ['已完成'],
  已完成: []
}

async function createOrder() {
  if (!woForm.title.trim()) return emit('notify', '请填写工单标题', 'warning')
  if (woForm.description.length > 500) return emit('notify', '检修说明长度不能超过 500 字', 'warning')
  const reqTid = props.tenantId
  const reqLoadSeq = loadSeq
  busy.value = true
  const res = await apiFetch(`/t/${reqTid}/api/mode-a/work-orders`, {
    method: 'POST',
    body: JSON.stringify({
      ...woForm,
      description: woForm.description.trim(),
      asset_id: woForm.asset_id || null
    })
  })
  busy.value = false
  if (reqTid !== props.tenantId) return
  if (!res.ok) return emit('notify', res.data?.detail || '创建失败', 'error')
  emit('notify', '工单已创建', 'success')
  showWoModal.value = false
  woForm.title = ''
  woForm.description = ''
  // 若提交期间已发生刷新/撤权，放弃直接插入旧响应，改为以最新授权重拉
  if (reqLoadSeq !== loadSeq) {
    await load(true)
    return
  }
  if (res.data?.item) {
    orders.value = [res.data.item, ...orders.value]
    expandedOrderId.value = res.data.item.order_id
  } else {
    await load(true)
  }
}

async function confirmTransition() {
  if (!confirmTarget.value || transitionSubmitting.value) return
  const { order, nextStatus } = confirmTarget.value
  transitionSubmitting.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/mode-a/work-orders/${order.order_id}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status: nextStatus, expected_version: order.version })
  })
  transitionSubmitting.value = false
  if (!res.ok) {
    if (res.status === 409) {
      confirmTarget.value = null
      emit('notify', '该工单已被更新，已为您刷新最新状态', 'warning')
      await load(true)
      return
    }
    emit('notify', res.data?.detail || '状态流转失败', 'error')
    return
  }
  // 原地替换单条工单对象，保持展开状态不闪屏
  const updated = res.data?.item
  if (updated) {
    const idx = orders.value.findIndex((x) => x.order_id === order.order_id)
    if (idx >= 0) {
      const next = [...orders.value]
      next[idx] = updated
      orders.value = next
    }
    expandedOrderId.value = updated.order_id
  }
  confirmTarget.value = null
  emit('notify', `工单 ${order.order_id} 已流转至「${nextStatus}」`, 'success')
}

async function createAsset() {
  if (!assetForm.device_code.trim() || !assetForm.device_name.trim()) return emit('notify', '请填写设备编码与名称', 'warning')
  const reqTid = props.tenantId
  const reqLoadSeq = loadSeq
  busy.value = true
  const res = await apiFetch(`/t/${reqTid}/api/mode-a/assets`, {
    method: 'POST',
    body: JSON.stringify({ ...assetForm })
  })
  busy.value = false
  if (reqTid !== props.tenantId) return
  if (!res.ok) return emit('notify', res.data?.detail || '新增失败', 'error')
  emit('notify', '设备已登记', 'success')
  showAssetModal.value = false
  assetForm.device_code = ''
  assetForm.device_name = ''
  if (reqLoadSeq !== loadSeq) {
    await load(true)
    return
  }
  await load(true)
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">工单与设备</h1>
      <div class="page-actions">
        <button class="btn" :disabled="loading" @click="load(true)">刷新</button>
        <button v-if="subTab === 'orders' && !woErr" class="btn btn-primary" @click="showWoModal = true">
          <Icon name="plus" :size="15" /> 新建工单
        </button>
        <button v-if="subTab === 'assets' && !assetErr" class="btn btn-primary" @click="showAssetModal = true">
          <Icon name="plus" :size="15" /> 登记设备
        </button>
      </div>
    </div>

    <div
      v-if="ws"
      class="card mb-3"
      style="padding: 9px 14px; display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; background: var(--bg-subtle)"
    >
      <div class="flex items-center gap-2 wrap" style="font-size: 13px">
        <span class="fw-600" style="color: var(--brand-navy)">{{ ws.tenant.tenant_name }}</span>
        <span class="text-muted">/</span>
        <span>{{ ws.actor.display_name }} · {{ roleLabel(ws.actor.role_code) }}</span>
        <span class="badge badge-info">授权场站：{{ scopeOrgSummary }}</span>
        <span class="badge badge-neutral">工单 {{ orders.length }} 张 · 设备 {{ assets.length }} 台</span>
        <span class="badge" :class="ws.actor.can_view_sensitive ? 'badge-success' : 'badge-warning'">
          {{ ws.actor.can_view_sensitive ? 'FORCE RLS · 电话与报价明文' : 'FORCE RLS · 电话与报价已脱敏' }}
        </span>
      </div>
      <button v-if="allowedSet.has('svc-maint')" class="btn btn-sm" @click="emit('openRlsCheck')">
        验证数据隔离
      </button>
    </div>

    <div class="sub-tabs mb-4">
      <button class="sub-tab" :class="{ active: subTab === 'orders' }" @click="switchTab('orders')">
        检修工单 ({{ orders.length }})
      </button>
      <button class="sub-tab" :class="{ active: subTab === 'assets' }" @click="switchTab('assets')">
        设备档案 ({{ assets.length }})
      </button>
      <button class="sub-tab" :class="{ active: subTab === 'defects' }" @click="switchTab('defects')">
        工单统计
      </button>
    </div>

    <!-- Orders -->
    <div v-if="subTab === 'orders'" class="card">
      <div v-if="woErr" class="banner banner-warning" style="margin-bottom: 0">{{ woErr }}</div>
      <div v-else class="table-wrap">
        <table class="data-table wo-table">
          <colgroup>
            <col style="width: 12%" />
            <col style="width: 13.5%" />
            <col style="width: 21.5%" />
            <col style="width: 8%" />
            <col style="width: 12%" />
            <col style="width: 15%" />
            <col style="width: 9%" />
            <col style="width: 9%" />
          </colgroup>
          <thead>
            <tr>
              <th>工单编号</th>
              <th>场站</th>
              <th>工单标题 / 设备</th>
              <th>执行人</th>
              <th>联系电话</th>
              <th>估算报价</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="o in orders" :key="o.order_id">
              <tr
                class="wo-data-row"
                :class="{ 'is-expanded': expandedOrderId === o.order_id }"
                @click="toggleOrder(o.order_id)"
              >
                <td class="mono fw-600">{{ o.order_id }}</td>
                <td class="wo-ellipsis" :title="o.org_name">{{ o.org_name }}</td>
                <td>
                  <div class="fw-600 wo-ellipsis" :title="o.title">{{ o.title }}</div>
                  <div class="mono text-muted" style="font-size: 12px">{{ o.device_code }}</div>
                </td>
                <td class="wo-ellipsis">{{ o.assignee }}</td>
                <td class="mono">{{ o.contact_phone }}</td>
                <td class="mono">{{ o.masked ? '******（已脱敏）' : `¥${Number(o.quote_amount).toLocaleString()}` }}</td>
                <td><span class="badge" :class="statusBadgeCls(o.status)">{{ o.status }}</span></td>
                <td @click.stop>
                  <button
                    :id="`wo-toggle-${o.order_id}`"
                    type="button"
                    class="btn btn-sm wo-detail-btn"
                    :aria-expanded="expandedOrderId === o.order_id"
                    :aria-controls="`wo-detail-${o.order_id}`"
                    @click="toggleOrder(o.order_id)"
                  >
                    <span>{{ expandedOrderId === o.order_id ? '收起' : '详情' }}</span>
                    <span class="wo-chevron" :class="{ open: expandedOrderId === o.order_id }" aria-hidden="true">
                      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4">
                        <polyline points="6 9 12 15 18 9" />
                      </svg>
                    </span>
                  </button>
                </td>
              </tr>

              <tr class="order-detail-row" :class="{ 'is-open': expandedOrderId === o.order_id }">
                <td colspan="8" class="order-detail-cell">
                  <div
                    :id="`wo-detail-${o.order_id}`"
                    class="collapse-shell"
                    :class="{ 'is-open': expandedOrderId === o.order_id }"
                    :inert="expandedOrderId !== o.order_id || undefined"
                    role="region"
                    :aria-label="`${o.order_id} 工单详情`"
                  >
                    <div class="collapse-inner">
                      <div class="order-detail-panel">
                        <!-- 4-Step Progress Bar -->
                        <div class="wo-progress-bar">
                          <template v-for="(st, idx) in STATUS_STEPS" :key="st">
                            <div
                              class="wo-step"
                              :class="{
                                'is-done': idx < stepIndexOf(o.status),
                                'is-current': idx === stepIndexOf(o.status)
                              }"
                            >
                              <span class="wo-step-dot">{{ idx < stepIndexOf(o.status) ? '✓' : idx + 1 }}</span>
                              <span class="wo-step-label">{{ st }}</span>
                            </div>
                            <div
                              v-if="idx < STATUS_STEPS.length - 1"
                              class="wo-step-line"
                              :class="{ 'is-done': idx < stepIndexOf(o.status) }"
                            />
                          </template>
                        </div>

                        <!-- 2-Column Metadata + Linked Asset -->
                        <div class="wo-detail-grid">
                          <div class="wo-detail-card">
                            <div class="wo-detail-card-title">工单信息</div>
                            <div class="wo-kv-grid">
                              <span class="kv-key">工单编号</span>
                              <span class="kv-val mono">{{ o.order_id }}（<span class="text-muted">v{{ o.version || 1 }}</span>）</span>
                              <span class="kv-key">所属场站</span>
                              <span class="kv-val">{{ o.org_name }}</span>
                              <span class="kv-key">负责人员</span>
                              <span class="kv-val">{{ o.assignee }}</span>
                              <span class="kv-key">联系电话</span>
                              <span class="kv-val mono">{{ o.contact_phone }}</span>
                              <span class="kv-key">估算报价</span>
                              <span class="kv-val mono">{{ o.masked ? '******（已脱敏）' : `¥${Number(o.quote_amount).toLocaleString()}` }}</span>
                              <span class="kv-key">创建时间</span>
                              <span class="kv-val mono">{{ fmtTime(o.created_at) }}</span>
                            </div>
                            <div class="wo-desc-box">
                              <div class="wo-desc-label">检修说明 / 故障现象</div>
                              <div class="wo-desc-text" :class="{ 'text-muted': !o.description }">
                                {{ o.description || '暂无补充说明' }}
                              </div>
                            </div>
                          </div>

                          <div class="wo-detail-card">
                            <div class="wo-detail-card-title">关联设备</div>
                            <template v-if="linkedAssetFor(o)">
                              <div class="wo-kv-grid">
                                <span class="kv-key">设备编码</span>
                                <span class="kv-val mono fw-600">{{ linkedAssetFor(o).device_code }}</span>
                                <span class="kv-key">设备名称</span>
                                <span class="kv-val">{{ linkedAssetFor(o).device_name }}</span>
                                <span class="kv-key">设备类型</span>
                                <span class="kv-val"><span class="badge badge-neutral">{{ linkedAssetFor(o).device_type }}</span></span>
                                <span class="kv-key">健康状态</span>
                                <span class="kv-val">
                                  <span class="badge" :class="linkedAssetFor(o).health_status === '正常' ? 'badge-success' : 'badge-warning'">
                                    {{ linkedAssetFor(o).health_status }}
                                  </span>
                                </span>
                                <span class="kv-key">所属场站</span>
                                <span class="kv-val">{{ linkedAssetFor(o).org_name }}</span>
                                <span class="kv-key">责任人</span>
                                <span class="kv-val">{{ linkedAssetFor(o).responsible_person }}</span>
                              </div>
                            </template>
                            <template v-else>
                              <div class="text-muted" style="font-size: 12.5px; line-height: 1.6">
                                设备编码：<span class="mono">{{ o.device_code || '-' }}</span>
                                <div>未匹配到可查看的设备档案记录。</div>
                              </div>
                            </template>
                          </div>
                        </div>

                        <!-- Bottom Actions -->
                        <div class="wo-detail-actions">
                          <span class="text-muted" style="font-size: 12px">
                            {{ (nextStatusMap[o.status] || []).length ? '点击下方按钮将先弹出状态流转确认框' : '该工单已完成，无需继续流转' }}
                          </span>
                          <div class="flex items-center gap-2">
                            <template v-if="canWriteOrder(o)">
                              <button
                                v-for="nxt in (nextStatusMap[o.status] || [])"
                                :key="nxt"
                                type="button"
                                class="btn btn-sm btn-primary"
                                @click="requestTransition(o, nxt)"
                              >
                                {{ transitionBtnLabel(nxt) }}
                              </button>
                            </template>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </td>
              </tr>
            </template>
            <tr v-if="!orders.length && !loading">
              <td colspan="8" class="empty-state">当前场站权限范围内暂无工单。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Assets -->
    <div v-else-if="subTab === 'assets'" class="card">
      <div v-if="assetErr" class="banner banner-warning" style="margin-bottom: 0">{{ assetErr }}</div>
      <div v-else class="table-wrap">
        <table class="data-table">
          <thead>
            <tr><th>设备编码</th><th>设备名称</th><th>所属场站</th><th>类型</th><th>健康状态</th><th>责任人</th><th>投运日期</th></tr>
          </thead>
          <tbody>
            <tr v-for="a in assets" :key="a.asset_id">
              <td class="mono fw-600">{{ a.device_code }}</td>
              <td>{{ a.device_name }}</td>
              <td>{{ a.org_name }}</td>
              <td><span class="badge badge-neutral">{{ a.device_type }}</span></td>
              <td><span class="badge" :class="a.health_status === '正常' ? 'badge-success' : 'badge-warning'">{{ a.health_status }}</span></td>
              <td>{{ a.responsible_person }}</td>
              <td class="mono text-muted">{{ a.commissioned_at }}</td>
            </tr>
            <tr v-if="!assets.length && !loading">
              <td colspan="7" class="empty-state">当前场站权限范围内暂无设备记录。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Defects -->
    <div v-else>
      <div v-if="defectsBlockedReason" class="card">
        <div class="banner banner-info" style="margin-bottom: 0">{{ defectsBlockedReason }}</div>
      </div>
      <div v-else-if="defectsLoading" class="card empty-state" style="padding: 20px">正在加载工单统计…</div>
      <div v-else-if="defErr" class="card"><div class="banner banner-warning" style="margin-bottom: 0">{{ defErr }}</div></div>
      <template v-else-if="defects">
        <div class="grid-3 mb-4">
          <StatCard label="授权范围工单总数" :value="defects.total_orders" :sub="`Schema: ${defects.pg_schema}`" tone="primary" />
          <StatCard label="已完成工单" :value="defects.completed_orders" tone="success" />
          <StatCard label="完成率" :value="`${defects.closure_rate_pct}%`" />
        </div>
        <div class="card">
          <div class="card-header"><h2 class="card-title">各场站工单完成情况</h2></div>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>场站</th><th>工单总数</th><th>已完成</th><th>完成率</th></tr></thead>
              <tbody>
                <tr v-for="r in defects.by_org" :key="r.org_name">
                  <td class="fw-600">{{ r.org_name }}</td>
                  <td class="mono">{{ r.total }}</td>
                  <td class="mono">{{ r.done }}</td>
                  <td class="mono">{{ r.total ? Math.round((r.done / r.total) * 100) : 0 }}%</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </template>
    </div>

    <!-- Transition Confirmation Modal -->
    <Modal
      :open="!!confirmTarget"
      title="确认工单状态流转"
      size="sm"
      :close-on-backdrop="!transitionSubmitting"
      :close-on-escape="!transitionSubmitting"
      @close="closeConfirmModal"
    >
      <div v-if="confirmTarget || lastConfirmTarget" class="wo-confirm-body">
        <div class="wo-confirm-meta">
          <div class="mono fw-600">{{ (confirmTarget || lastConfirmTarget)?.order.order_id }}</div>
          <div class="mt-1">{{ (confirmTarget || lastConfirmTarget)?.order.title }}</div>
        </div>
        <div class="wo-confirm-arrow">
          <span class="badge" :class="statusBadgeCls((confirmTarget || lastConfirmTarget)?.order.status || '')">
            {{ (confirmTarget || lastConfirmTarget)?.order.status }}
          </span>
          <span aria-hidden="true" class="text-muted">→</span>
          <span class="badge" :class="statusBadgeCls((confirmTarget || lastConfirmTarget)?.nextStatus || '')">
            {{ (confirmTarget || lastConfirmTarget)?.nextStatus }}
          </span>
        </div>
        <p class="text-muted" style="margin: 0; font-size: 12.5px; line-height: 1.55">
          状态变更将记录版本号（当前 v{{ (confirmTarget || lastConfirmTarget)?.order.version || 1 }}）与操作审计，请确认现场信息核对无误后再继续。
        </p>
      </div>
      <template #footer>
        <button class="btn" :disabled="transitionSubmitting" @click="closeConfirmModal">取消</button>
        <button class="btn btn-primary" :disabled="transitionSubmitting" @click="confirmTransition">
          {{ transitionSubmitting ? '提交中…' : '确认流转' }}
        </button>
      </template>
    </Modal>

    <!-- Create Work Order Modal -->
    <Modal
      :open="showWoModal"
      title="新建检修工单"
      size="md"
      :close-on-backdrop="!busy"
      :close-on-escape="!busy"
      @close="!busy && (showWoModal = false)"
    >
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">所属场站</label>
          <AppSelect
            v-model="woForm.org_id"
            :options="writableOrgOptions"
            aria-label="所属场站"
            data-select-id="wo-create-org"
          />
        </div>
        <div class="form-group">
          <label class="form-label">关联设备（可选）</label>
          <AppSelect
            v-model="woForm.asset_id"
            :options="woAssetOptions"
            aria-label="关联设备"
            data-select-id="wo-create-asset"
          />
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">工单标题</label>
        <input v-model="woForm.title" class="input" placeholder="例如：#3 风机主轴振动传感器例行校验" />
      </div>
      <div class="form-group">
        <div class="flex justify-between items-center">
          <label class="form-label">检修说明 / 故障现象（可选）</label>
          <span class="text-muted mono" style="font-size: 11.5px">{{ woForm.description.length }} / 500</span>
        </div>
        <textarea
          v-model="woForm.description"
          class="textarea"
          rows="3"
          maxlength="500"
          placeholder="填写现场异常现象、初步排查要点或检修注意事项"
        />
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">设备编码</label>
          <input v-model="woForm.device_code" class="input" placeholder="例如：WTG-03" />
        </div>
        <div class="form-group">
          <label class="form-label">负责人</label>
          <input v-model="woForm.assignee" class="input" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">联系电话（非敏感授权角色自动脱敏）</label>
          <input v-model="woForm.contact_phone" class="input" />
        </div>
        <div class="form-group">
          <label class="form-label">预估报价（元）</label>
          <input v-model.number="woForm.quote_amount" type="number" min="0" class="input" />
        </div>
      </div>
      <template #footer>
        <button class="btn" :disabled="busy" @click="!busy && (showWoModal = false)">取消</button>
        <button class="btn btn-primary" :disabled="busy" @click="createOrder">确认创建</button>
      </template>
    </Modal>

    <!-- Create Asset Modal -->
    <Modal
      :open="showAssetModal"
      title="登记设备资产"
      size="md"
      :close-on-backdrop="!busy"
      :close-on-escape="!busy"
      @close="!busy && (showAssetModal = false)"
    >
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">所属场站</label>
          <AppSelect
            v-model="assetForm.org_id"
            :options="writableOrgOptions"
            aria-label="设备所属场站"
            data-select-id="asset-create-org"
          />
        </div>
        <div class="form-group">
          <label class="form-label">设备类型</label>
          <AppSelect
            v-model="assetForm.device_type"
            :options="deviceTypeOptions"
            aria-label="设备类型"
            data-select-id="asset-create-type"
          />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">设备编码</label>
          <input v-model="assetForm.device_code" class="input" placeholder="例如：WTG-09" />
        </div>
        <div class="form-group">
          <label class="form-label">设备名称</label>
          <input v-model="assetForm.device_name" class="input" placeholder="例如：9号海上风电机组" />
        </div>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">投运日期</label>
          <input v-model="assetForm.commissioned_at" class="input" placeholder="YYYY-MM-DD" />
        </div>
        <div class="form-group">
          <label class="form-label">责任人</label>
          <input v-model="assetForm.responsible_person" class="input" />
        </div>
      </div>
      <template #footer>
        <button class="btn" :disabled="busy" @click="!busy && (showAssetModal = false)">取消</button>
        <button class="btn btn-primary" :disabled="busy" @click="createAsset">确认登记</button>
      </template>
    </Modal>
  </div>
</template>

<style scoped>
.wo-table {
  table-layout: fixed;
  width: 100%;
}

.wo-ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.wo-data-row {
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-standard);
}

.wo-data-row:hover td {
  background: #f8fbff;
}

.wo-data-row.is-expanded td {
  background: #eff6ff;
  border-bottom-color: transparent;
}

.wo-detail-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
}

.wo-chevron {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: transform 200ms var(--ease-standard);
}

.wo-chevron.open {
  transform: rotate(180deg);
}

.order-detail-row td.order-detail-cell {
  padding: 0;
  border-bottom: none;
  background: var(--bg-subtle);
}

.order-detail-row.is-open td.order-detail-cell {
  border-bottom: 1px solid var(--border);
}

.order-detail-panel {
  padding: 14px 18px 16px;
  background: var(--bg-subtle);
  border-top: 1px dashed #cbd5e1;
}

.wo-progress-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  padding: 8px 12px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
}

.wo-step {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--text-muted);
  white-space: nowrap;
}

.wo-step-dot {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #e2e8f0;
  color: #475569;
  font-size: 11px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.wo-step.is-current {
  color: var(--brand-blue);
  font-weight: 700;
}

.wo-step.is-current .wo-step-dot {
  background: var(--brand-blue);
  color: #fff;
}

.wo-step.is-done {
  color: var(--success);
  font-weight: 600;
}

.wo-step.is-done .wo-step-dot {
  background: var(--success);
  color: #fff;
}

.wo-step-line {
  flex: 1;
  height: 2px;
  background: #e2e8f0;
  border-radius: 2px;
}

.wo-step-line.is-done {
  background: var(--success);
}

.wo-detail-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  gap: 12px;
}

@media (max-width: 980px) {
  .wo-detail-grid {
    grid-template-columns: 1fr;
  }
}

.wo-detail-card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 14px;
  min-width: 0;
}

.wo-detail-card-title {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--brand-navy);
  margin-bottom: 8px;
}

.wo-kv-grid {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  gap: 5px 10px;
  font-size: 12.5px;
}

.wo-desc-box {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--border);
}

.wo-desc-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 4px;
}

.wo-desc-text {
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-primary);
  white-space: pre-wrap;
  word-break: break-word;
}

.wo-detail-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
}

.wo-confirm-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.wo-confirm-meta {
  padding: 10px 12px;
  background: var(--bg-subtle);
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 13px;
}

.wo-confirm-arrow {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 8px 0;
}
</style>
