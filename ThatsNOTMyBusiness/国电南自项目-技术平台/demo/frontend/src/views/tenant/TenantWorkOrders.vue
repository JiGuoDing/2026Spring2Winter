<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import Modal from '../../components/common/Modal.vue'
import StatCard from '../../components/common/StatCard.vue'
import Icon from '../../components/common/Icon.vue'
import { apiFetch } from '../../api'
import { roleLabel, statusLabel } from '../../utils'

const props = defineProps<{
  tenantId: string
  initialTab?: 'orders' | 'assets' | 'defects'
}>()

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
  openRlsCheck: []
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
let loadSeq = 0
let defectsSeq = 0

const showWoModal = ref(false)
const showAssetModal = ref(false)
const busy = ref(false)

const woForm = reactive({
  org_id: '',
  asset_id: '',
  title: '',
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

async function load() {
  const seq = ++loadSeq
  defectsSeq++
  defectsLoading.value = false
  loading.value = true
  ws.value = null
  orders.value = []
  assets.value = []
  defects.value = null
  woErr.value = ''
  assetErr.value = ''
  defErr.value = ''

  const wsRes = await apiFetch(`/t/${props.tenantId}/api/workspace`)
  if (seq !== loadSeq) return
  if (!wsRes.ok) {
    ws.value = null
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
    woForm.org_id = firstOrg
    assetForm.org_id = firstOrg
  }

  const allowed = new Set<string>(wsRes.data.allowed_services || [])
  const tasks: Promise<void>[] = []

  if (allowed.has('svc-maint')) {
    tasks.push(
      apiFetch(`/t/${props.tenantId}/api/mode-a/work-orders`).then((woRes) => {
        if (seq !== loadSeq) return
        if (woRes.ok) orders.value = woRes.data.items || []
        else {
          orders.value = []
          woErr.value = woRes.data?.detail || '暂不可访问检修工单'
        }
      })
    )
  } else {
    woErr.value = '当前单位或账号暂未获授「检修工单」服务'
  }

  if (allowed.has('svc-asset')) {
    tasks.push(
      apiFetch(`/t/${props.tenantId}/api/mode-a/assets`).then((astRes) => {
        if (seq !== loadSeq) return
        if (astRes.ok) assets.value = astRes.data.items || []
        else {
          assets.value = []
          assetErr.value = astRes.data?.detail || '暂不可访问设备档案'
        }
      })
    )
  } else {
    assetErr.value = '当前单位或账号暂未获授「设备档案」服务'
  }

  await Promise.all(tasks)
  if (seq !== loadSeq) return
  loading.value = false

  if (subTab.value === 'defects') {
    await loadDefects()
  }
}

function switchTab(tab: 'orders' | 'assets' | 'defects') {
  subTab.value = tab
  if (tab === 'defects') loadDefects()
}

onMounted(load)
watch(() => props.tenantId, () => {
  subTab.value = props.initialTab || 'orders'
  load()
})
watch(() => props.initialTab, (val) => {
  if (val && val !== subTab.value) switchTab(val)
})

const writableOrgs = computed(() => {
  if (!ws.value) return []
  if (ws.value.actor.all_orgs) return ws.value.orgs || []
  const allow = new Set(ws.value.actor.org_ids || [])
  return (ws.value.orgs || []).filter((o: any) => allow.has(o.org_id))
})

const nextStatusMap: Record<string, string[]> = {
  待处理: ['执行中'],
  执行中: ['待验收'],
  待验收: ['已完成'],
  已完成: []
}

async function createOrder() {
  if (!woForm.title.trim()) return emit('notify', '请填写工单标题', 'warning')
  busy.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/mode-a/work-orders`, {
    method: 'POST',
    body: JSON.stringify({ ...woForm, asset_id: woForm.asset_id || null })
  })
  busy.value = false
  if (!res.ok) return emit('notify', res.data?.detail || '创建失败', 'error')
  emit('notify', '工单已创建', 'success')
  showWoModal.value = false
  woForm.title = ''
  await load()
}

async function advanceOrder(orderId: string, nextSt: string) {
  const res = await apiFetch(`/t/${props.tenantId}/api/mode-a/work-orders/${orderId}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status: nextSt })
  })
  if (!res.ok) return emit('notify', res.data?.detail || '状态流转失败', 'error')
  emit('notify', `工单 ${orderId} 已流转至「${nextSt}」`, 'success')
  await load()
}

async function createAsset() {
  if (!assetForm.device_code.trim() || !assetForm.device_name.trim()) return emit('notify', '请填写设备编码与名称', 'warning')
  busy.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/mode-a/assets`, {
    method: 'POST',
    body: JSON.stringify({ ...assetForm })
  })
  busy.value = false
  if (!res.ok) return emit('notify', res.data?.detail || '新增失败', 'error')
  emit('notify', '设备已登记', 'success')
  showAssetModal.value = false
  assetForm.device_code = ''
  assetForm.device_name = ''
  await load()
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">工单与设备</h1>
      <div class="page-actions">
        <button class="btn" :disabled="loading" @click="load">刷新</button>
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
        <table class="data-table">
          <thead>
            <tr>
              <th>工单编号</th>
              <th>场站</th>
              <th>工单标题 / 设备</th>
              <th>执行人</th>
              <th>联系电话</th>
              <th>估算报价</th>
              <th>状态</th>
              <th>流转</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="o in orders" :key="o.order_id">
              <td class="mono fw-600">{{ o.order_id }}</td>
              <td>{{ o.org_name }}</td>
              <td>
                <div class="fw-600">{{ o.title }}</div>
                <div class="mono text-muted" style="font-size: 12px">{{ o.device_code }}</div>
              </td>
              <td>{{ o.assignee }}</td>
              <td class="mono">{{ o.contact_phone }}</td>
              <td class="mono">{{ o.masked ? '******（已脱敏）' : `¥${Number(o.quote_amount).toLocaleString()}` }}</td>
              <td><span class="badge" :class="o.status === '已完成' ? 'badge-success' : o.status === '待处理' ? 'badge-warning' : 'badge-info'">{{ o.status }}</span></td>
              <td>
                <button
                  v-for="nxt in (nextStatusMap[o.status] || [])"
                  :key="nxt"
                  class="btn btn-sm"
                  @click="advanceOrder(o.order_id, nxt)"
                >
                  {{ nxt === '执行中' ? '开始处理' : nxt === '待验收' ? '提交验收' : nxt === '已完成' ? '确认完成' : nxt }}
                </button>
                <span v-if="!(nextStatusMap[o.status] || []).length" class="text-muted">—</span>
              </td>
            </tr>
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

    <!-- Create Work Order Modal -->
    <Modal :open="showWoModal" title="新建检修工单" size="md" @close="showWoModal = false">
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">所属场站</label>
          <select v-model="woForm.org_id" class="select">
            <option v-for="o in writableOrgs" :key="o.org_id" :value="o.org_id">{{ o.org_name }}</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">关联设备（可选）</label>
          <select v-model="woForm.asset_id" class="select">
            <option value="">不关联</option>
            <option v-for="a in assets.filter((x) => x.org_id === woForm.org_id)" :key="a.asset_id" :value="a.asset_id">
              {{ a.device_name }}（{{ a.device_code }}）
            </option>
          </select>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">工单标题</label>
        <input v-model="woForm.title" class="input" placeholder="例如：#3 风机主轴振动传感器例行校验" />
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
        <button class="btn" @click="showWoModal = false">取消</button>
        <button class="btn btn-primary" :disabled="busy" @click="createOrder">确认创建</button>
      </template>
    </Modal>

    <!-- Create Asset Modal -->
    <Modal :open="showAssetModal" title="登记设备资产" size="md" @close="showAssetModal = false">
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">所属场站</label>
          <select v-model="assetForm.org_id" class="select">
            <option v-for="o in writableOrgs" :key="o.org_id" :value="o.org_id">{{ o.org_name }}</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">设备类型</label>
          <select v-model="assetForm.device_type" class="select">
            <option value="风机">风机</option>
            <option value="升压变">升压变</option>
            <option value="逆变器">逆变器</option>
            <option value="汽轮机">汽轮机</option>
            <option value="储能舱">储能舱</option>
          </select>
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
        <button class="btn" @click="showAssetModal = false">取消</button>
        <button class="btn btn-primary" :disabled="busy" @click="createAsset">确认登记</button>
      </template>
    </Modal>
  </div>
</template>
