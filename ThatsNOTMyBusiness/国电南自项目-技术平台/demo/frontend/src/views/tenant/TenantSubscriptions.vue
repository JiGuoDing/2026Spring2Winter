<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import Modal from '../../components/common/Modal.vue'
import ProgressBar from '../../components/common/ProgressBar.vue'
import { apiFetch } from '../../api'
import { actionTypeLabel, fmtTime, modeLabel, platformBadgeClass, statusBadgeClass, statusLabel } from '../../utils'

const props = defineProps<{
  tenantId: string
}>()

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
  navigate: [path: string]
}>()

const loading = ref(true)
const catalog = ref<any[]>([])
const requests = ref<any[]>([])
const isAdmin = ref(false)

const showBuyModal = ref(false)
const buyTarget = ref<any | null>(null)
const buyPreview = ref<any>(null)
const buyErr = ref('')

const unsubTarget = ref<any | null>(null)
const unsubPreview = ref<any>(null)
const unsubErr = ref('')
const busy = ref(false)

async function load() {
  loading.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/catalog`)
  loading.value = false
  if (res.ok) {
    catalog.value = res.data.items || []
    requests.value = res.data.requests || []
    isAdmin.value = !!res.data.is_admin
  }
}

onMounted(load)
watch(() => props.tenantId, load)

const subscribedList = computed(() => catalog.value.filter((i) => i.subscribed))
const availableList = computed(() => catalog.value.filter((i) => !i.subscribed))

function svcName(sid: string): string {
  return catalog.value.find((i) => i.service_id === sid)?.service_name || sid
}

async function openBuy(item: any) {
  buyTarget.value = item
  buyPreview.value = null
  buyErr.value = ''
  showBuyModal.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/subscriptions/preview`, {
    method: 'POST',
    body: JSON.stringify({ action: 'subscribe', service_id: item.service_id })
  })
  if (!res.ok) buyErr.value = res.data?.detail || '增购预检未通过'
  else buyPreview.value = res.data
}

async function submitBuy() {
  if (!buyTarget.value) return
  busy.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/subscriptions/${buyTarget.value.service_id}/subscribe`, { method: 'POST' })
  busy.value = false
  if (!res.ok) return emit('notify', res.data?.detail || '提交失败', 'error')
  emit('notify', `增购申请 ${res.data.request_id} 已提交审批`, 'success')
  showBuyModal.value = false
  await load()
}

async function openUnsub(item: any) {
  unsubTarget.value = item
  unsubPreview.value = null
  unsubErr.value = ''
  const res = await apiFetch(`/t/${props.tenantId}/api/subscriptions/preview`, {
    method: 'POST',
    body: JSON.stringify({ action: 'unsubscribe', service_id: item.service_id })
  })
  if (!res.ok) unsubErr.value = res.data?.detail || '退订校验未通过'
  else unsubPreview.value = res.data
}

async function submitUnsub() {
  if (!unsubTarget.value) return
  busy.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/subscriptions/${unsubTarget.value.service_id}/unsubscribe`, { method: 'POST' })
  busy.value = false
  if (!res.ok) return emit('notify', res.data?.detail || '提交失败', 'error')
  emit('notify', `退订申请 ${res.data.request_id} 已提交审批`, 'success')
  unsubTarget.value = null
  await load()
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">服务订购</h1>
      <button class="btn" :disabled="loading" @click="load">刷新</button>
    </div>

    <div class="card mb-4">
      <div class="card-header">
        <h2 class="card-title">已订购服务（{{ subscribedList.length }}）</h2>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr><th>服务</th><th>提供平台</th><th>交付模式</th><th>CPU 预占</th><th>订购状态</th><th>访问权限</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="s in subscribedList" :key="s.service_id">
              <td>
                <div class="fw-600">{{ s.service_name }}</div>
                <div class="mono text-muted" style="font-size: 12px">{{ s.service_id }}</div>
              </td>
              <td><span class="badge" :class="platformBadgeClass(s.provider_platform)">{{ s.provider_platform || '技术平台' }}</span></td>
              <td><span class="badge" :class="`badge-mode-${s.default_mode.toLowerCase()}`">{{ modeLabel(s.default_mode) }}</span></td>
              <td class="mono">{{ s.cpu_footprint }} 核</td>
              <td><span class="badge" :class="statusBadgeClass(s.sub_status)">{{ statusLabel(s.sub_status) }}</span></td>
              <td>
                <span class="badge" :class="s.can_launch ? 'badge-success' : 'badge-neutral'">
                  {{ s.can_launch ? '已授权' : '未授权' }}
                </span>
              </td>
              <td>
                <span v-if="s.is_mandatory" class="badge badge-neutral">必选锁定</span>
                <button v-else-if="isAdmin" class="btn btn-sm btn-danger" @click="openUnsub(s)">退订</button>
                <span v-else class="text-muted">仅管理员</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="card mb-4">
      <div class="card-header">
        <h2 class="card-title">可选服务（{{ availableList.length }}）</h2>
      </div>
      <div v-if="!availableList.length" class="empty-state" style="padding: 18px">当前已订购全部目录服务。</div>
      <div v-else class="grid-3">
        <div v-for="s in availableList" :key="s.service_id" style="border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; display: flex; flex-direction: column; justify-content: space-between">
          <div>
            <div class="flex justify-between items-center gap-2 mb-1">
              <span class="fw-600">{{ s.service_name }}</span>
              <span class="badge" :class="`badge-mode-${s.default_mode.toLowerCase()}`">模式 {{ s.default_mode }}</span>
            </div>
            <p class="text-muted" style="margin: 6px 0 10px; font-size: 12.5px">{{ s.description }}</p>
            <div class="flex gap-2 wrap mb-2">
              <span class="badge" :class="platformBadgeClass(s.provider_platform)">{{ s.provider_platform || '技术平台' }}</span>
              <span class="badge badge-neutral">预占 {{ s.cpu_footprint }} 核</span>
              <span v-if="s.provision_class === 'heavy_dedicated'" class="badge badge-warning">需运维准备资源</span>
            </div>
          </div>
          <button v-if="isAdmin" class="btn btn-sm btn-primary" @click="openBuy(s)">申请增购</button>
          <span v-else class="text-muted">需租户管理员发起</span>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-header"><h2 class="card-title">近期申请</h2></div>
      <div v-if="!requests.length" class="empty-state" style="padding: 18px">暂无申请记录。</div>
      <div v-else class="table-wrap">
        <table class="data-table">
          <thead><tr><th>单号</th><th>类型</th><th>处理方式</th><th>运维单</th><th>状态</th><th>提交时间</th></tr></thead>
          <tbody>
            <tr v-for="r in requests" :key="r.request_id">
              <td class="mono fw-600">{{ r.request_id }}</td>
              <td>{{ actionTypeLabel(r.action_type) }}</td>
              <td><span class="badge" :class="r.decision_class === 'HEAVY' ? 'badge-warning' : 'badge-info'">{{ r.decision_class === 'HEAVY' ? '需运维处理' : '自动处理' }}</span></td>
              <td class="mono text-muted">{{ r.ops_ticket_no || '-' }}</td>
              <td><span class="badge" :class="statusBadgeClass(r.status)">{{ statusLabel(r.status) }}</span></td>
              <td class="text-muted">{{ fmtTime(r.created_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Buy Modal -->
    <Modal :open="showBuyModal" :title="`确认增购 · ${buyTarget?.service_name || ''}`" size="md" @close="showBuyModal = false">
      <div v-if="buyErr" class="banner banner-danger">{{ buyErr }}</div>
      <div v-else-if="!buyPreview" class="empty-state" style="padding: 20px">正在检查关联服务和剩余配额…</div>
      <template v-else>
        <div class="banner" :class="buyPreview.decision_class === 'HEAVY' ? 'banner-warning' : 'banner-success'">
          {{ buyPreview.decision_class === 'HEAVY' ? '需独立数据库，审批后转运维工单。' : '审批通过后自动开通。' }}
        </div>
        <ProgressBar
          :value="buyPreview.after_reserved_cpu"
          :max="buyPreview.cpu_limit"
          label="增购后预占 CPU / 核定上限"
          :right-text="`${buyPreview.after_reserved_cpu} / ${buyPreview.cpu_limit} 核（+${buyPreview.additional_cpu} 核）`"
        />
        <div class="mt-3" style="font-size: 13px">
          <div>本次开通服务：{{ buyPreview.added_services.map(svcName).join('、') }}</div>
          <div v-if="buyPreview.auto_added_dependencies?.length" class="text-muted mt-1">
            自动添加以下必需服务：{{ buyPreview.auto_added_dependencies.map(svcName).join('、') }}
          </div>
        </div>
      </template>
      <template #footer>
        <button class="btn" @click="showBuyModal = false">取消</button>
        <button class="btn btn-primary" :disabled="busy || !buyPreview" @click="submitBuy">提交增购申请</button>
      </template>
    </Modal>

    <!-- Unsubscribe Modal -->
    <Modal :open="!!unsubTarget" :title="`退订服务确认 · ${unsubTarget?.service_name || ''}`" size="sm" @close="unsubTarget = null">
      <div v-if="unsubErr" class="banner banner-danger" style="margin-bottom: 0">{{ unsubErr }}</div>
      <div v-else-if="unsubPreview">
        <p style="margin-top: 0">
          确认申请退订 <strong>{{ unsubTarget?.service_name }}</strong>？退订审批通过后将停止路由并释放 <strong>{{ unsubPreview.released_cpu }}</strong> 核预占额度。
        </p>
      </div>
      <div v-else class="empty-state" style="padding: 16px">正在检查其他服务是否仍需使用该服务…</div>
      <template #footer>
        <button class="btn" @click="unsubTarget = null">关闭</button>
        <button class="btn btn-danger" :disabled="busy || !unsubPreview" @click="submitUnsub">确认提交退订</button>
      </template>
    </Modal>
  </div>
</template>
