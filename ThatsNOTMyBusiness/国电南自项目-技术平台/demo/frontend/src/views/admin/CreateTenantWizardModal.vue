<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import Modal from '../../components/common/Modal.vue'
import ProgressBar from '../../components/common/ProgressBar.vue'
import { apiFetch } from '../../api'
import { modeLabel, platformBadgeClass, statusBadgeClass, statusLabel } from '../../utils'

const props = defineProps<{
  open: boolean
  l1Tenants: any[]
  catalog: any[]
  templates: any[]
}>()

const emit = defineEmits<{
  close: []
  created: [tenantId: string]
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const step = ref(1)
const previewing = ref(false)
const submitting = ref(false)
const busy = computed(() => previewing.value || submitting.value)
const err = ref('')
const preview = ref<any>(null)
const diagnostics = ref<any>(null)
const bdrsPreview = ref<any>(null)
const bdrsLoading = ref(false)
const progress = ref<any>(null)
const createdTid = ref('')
const createAuditRef = ref('')
let pollTimer: number | null = null
let pollSeq = 0
let bdrsTimer: number | null = null
let previewTimer: number | null = null
let bdrsSeq = 0
let previewSeq = 0
let wizardSession = 0
let lastPreviewSig = ''
let submitIdemKey = ''
let submitIdemSig = ''
let pollRetries = 0
let pollCount = 0
const MAX_POLL_COUNT = 30
const polling = ref(false)
const pollExhausted = ref(false)

const form = reactive({
  tenant_name: '江苏盐城海上风电有限公司',
  parent_id: 'js01000000',
  industry_code: 'NE',
  trust_class: 'A',
  template_id: '',
  cpu_limit: 6,
  api_qps_limit: 20,
  b_score: 2,
  d_score: 2,
  r_score: 3,
  s_score: 2,
  veto_flags: [] as string[],
  service_ids: ['svc-maint', 'svc-recalc'] as string[],
  simulate_stage2_failure_service: '',
  self_managed_enabled: false
})

const vetoOptions = [
  { key: 'external_crd', label: 'B 类外部主体且需运行自定义控制器/CRD', onlyB: true },
  { key: 'reg_independent_cluster', label: '法规或集团要求独立物理集群与独立等保边界', onlyB: false },
  { key: 'secret_data', label: '承载涉密或极高敏感数据', onlyB: false },
  { key: 'unreviewed_compute', label: '运行未经安全审查的高风险不可控算力负载', onlyB: false },
  { key: 'special_approval', label: '经集团主管部门安全评审特批独立部署', onlyB: false }
]

const totalScore = computed(() => form.b_score + form.d_score + form.r_score + form.s_score)
const mandatoryIds = computed(() => props.catalog.filter((c) => c.is_mandatory).map((c) => c.service_id))
const optionalCatalog = computed(() => props.catalog.filter((c) => !c.is_mandatory))

function stopTimers() {
  pollSeq++
  polling.value = false
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer)
    pollTimer = null
  }
  if (bdrsTimer !== null) {
    window.clearTimeout(bdrsTimer)
    bdrsTimer = null
  }
  if (previewTimer !== null) {
    window.clearTimeout(previewTimer)
    previewTimer = null
  }
}

function getPreviewSig(): string {
  return JSON.stringify({
    parent_id: form.parent_id,
    industry_code: form.industry_code,
    cpu_limit: form.cpu_limit,
    api_qps_limit: form.api_qps_limit,
    b_score: form.b_score,
    d_score: form.d_score,
    r_score: form.r_score,
    s_score: form.s_score,
    trust_class: form.trust_class,
    veto_flags: [...form.veto_flags].sort(),
    service_ids: [...form.service_ids].sort()
  })
}

function getFullSubmitSig(): string {
  return JSON.stringify({
    tenant_name: form.tenant_name,
    parent_id: form.parent_id,
    industry_code: form.industry_code,
    cpu_limit: form.cpu_limit,
    api_qps_limit: form.api_qps_limit,
    b_score: form.b_score,
    d_score: form.d_score,
    r_score: form.r_score,
    s_score: form.s_score,
    trust_class: form.trust_class,
    veto_flags: [...form.veto_flags].sort(),
    service_ids: [...form.service_ids].sort(),
    simulate_stage2_failure_service: form.simulate_stage2_failure_service || null,
    template_id: form.template_id || null,
    self_managed_enabled: Boolean(form.self_managed_enabled)
  })
}

function invalidatePreview() {
  previewSeq++
  if (previewTimer !== null) {
    window.clearTimeout(previewTimer)
    previewTimer = null
  }
  lastPreviewSig = ''
  submitIdemKey = ''
  submitIdemSig = ''
  preview.value = null
  diagnostics.value = null
  err.value = ''
}

function schedulePreview() {
  if (previewTimer !== null) window.clearTimeout(previewTimer)
  previewTimer = window.setTimeout(() => {
    previewTimer = null
    if (props.open && step.value === 2) runPreview()
  }, 150)
}

async function fetchBdrsPreview(): Promise<boolean> {
  const seq = ++bdrsSeq
  bdrsLoading.value = true
  const res = await apiFetch('/admin/api/bdrs/preview', {
    method: 'POST',
    body: JSON.stringify({
      b_score: form.b_score,
      d_score: form.d_score,
      r_score: form.r_score,
      s_score: form.s_score,
      veto_flags: form.veto_flags,
      trust_class: form.trust_class
    })
  })
  if (seq !== bdrsSeq || !props.open) return false
  bdrsLoading.value = false
  if (res.ok) {
    bdrsPreview.value = res.data
    return true
  }
  err.value = res.data?.detail || '隔离定档校验未通过'
  return false
}

function scheduleBdrsPreview() {
  if (bdrsTimer !== null) window.clearTimeout(bdrsTimer)
  bdrsTimer = window.setTimeout(() => {
    bdrsTimer = null
    if (props.open && step.value === 1) fetchBdrsPreview()
  }, 150)
}

watch(() => props.open, (v) => {
  wizardSession++
  if (v) {
    step.value = 1
    previewing.value = false
    submitting.value = false
    err.value = ''
    preview.value = null
    diagnostics.value = null
    bdrsPreview.value = null
    progress.value = null
    createdTid.value = ''
    createAuditRef.value = ''
    lastPreviewSig = ''
    submitIdemKey = ''
    submitIdemSig = ''
    pollRetries = 0
    polling.value = false
    pollExhausted.value = false
    if (props.l1Tenants.length && !props.l1Tenants.some((t) => t.tenant_id === form.parent_id)) {
      form.parent_id = props.l1Tenants[0].tenant_id
    }
    fetchBdrsPreview()
  } else {
    previewSeq++
    bdrsSeq++
    previewing.value = false
    submitting.value = false
    pollRetries = 0
    pollExhausted.value = false
    polling.value = false
    stopTimers()
  }
})

watch(() => form.trust_class, (tc) => {
  if (tc === 'A') form.veto_flags = form.veto_flags.filter((f) => f !== 'external_crd')
})

watch(
  () => [form.b_score, form.d_score, form.r_score, form.s_score, form.trust_class, form.veto_flags.join(',')],
  () => {
    if (props.open && step.value === 1) scheduleBdrsPreview()
  }
)

watch(
  () => [form.cpu_limit, form.api_qps_limit, form.parent_id, form.industry_code],
  () => {
    if (props.open && step.value === 2 && getPreviewSig() !== lastPreviewSig) {
      invalidatePreview()
      schedulePreview()
    }
  }
)

function applyTemplate(tplId: string) {
  if (submitting.value) return
  form.template_id = tplId
  const tpl = props.templates.find((t) => t.template_id === tplId)
  invalidatePreview()
  if (tpl) {
    form.cpu_limit = Number(tpl.cpu_limit)
    form.api_qps_limit = Number(tpl.api_window_limit ?? tpl.api_qps_limit ?? 20)
    if (tpl.industry_code) form.industry_code = tpl.industry_code.toUpperCase()
  }
  runPreview()
}

function toggleService(sid: string) {
  if (submitting.value) return
  const idx = form.service_ids.indexOf(sid)
  if (idx >= 0) form.service_ids.splice(idx, 1)
  else form.service_ids.push(sid)
  if (form.simulate_stage2_failure_service && !form.service_ids.includes(form.simulate_stage2_failure_service)) {
    form.simulate_stage2_failure_service = ''
  }
  invalidatePreview()
}

async function runPreview() {
  if (submitting.value) return
  if (previewTimer !== null) {
    window.clearTimeout(previewTimer)
    previewTimer = null
  }
  const sig = getPreviewSig()
  lastPreviewSig = sig
  const seq = ++previewSeq
  const sess = wizardSession
  previewing.value = true
  err.value = ''
  preview.value = null
  const res = await apiFetch('/admin/api/tenants/preview', {
    method: 'POST',
    body: JSON.stringify({
      ...form,
      simulate_stage2_failure_service: form.simulate_stage2_failure_service || null,
      template_id: form.template_id || null
    })
  })
  if (seq !== previewSeq || sess !== wizardSession || !props.open || sig !== getPreviewSig()) return
  previewing.value = false
  if (!res.ok) {
    err.value = res.data?.detail || '预检未通过'
    preview.value = null
    diagnostics.value = res.data?.diagnostics || null
    return
  }
  preview.value = res.data
  diagnostics.value = res.data?.diagnostics || null
  if (!submitIdemKey) {
    submitIdemKey = `idem-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  }
}

async function goStep2() {
  if (!form.tenant_name.trim()) {
    err.value = '请填写租户名称'
    return
  }
  if (bdrsTimer !== null) {
    window.clearTimeout(bdrsTimer)
    bdrsTimer = null
  }
  err.value = ''
  const bdrsOk = await fetchBdrsPreview()
  if (!bdrsOk) return
  step.value = 2
  await runPreview()
}

async function submitCreate() {
  if (!preview.value || submitting.value || previewing.value) return
  if (form.simulate_stage2_failure_service && !form.service_ids.includes(form.simulate_stage2_failure_service)) {
    form.simulate_stage2_failure_service = ''
  }
  if (previewTimer !== null) {
    window.clearTimeout(previewTimer)
    previewTimer = null
  }
  const sess = wizardSession
  const fullSig = getFullSubmitSig()
  if (!submitIdemKey || submitIdemSig !== fullSig) {
    submitIdemKey = `idem-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
    submitIdemSig = fullSig
  }
  const snapshot = {
    ...form,
    veto_flags: [...form.veto_flags],
    service_ids: [...form.service_ids],
    simulate_stage2_failure_service: form.simulate_stage2_failure_service || null,
    template_id: form.template_id || null,
    idempotency_key: submitIdemKey
  }
  submitting.value = true
  err.value = ''
  const res = await apiFetch('/admin/api/tenants', {
    method: 'POST',
    body: JSON.stringify(snapshot)
  })
  if (sess !== wizardSession || !props.open) return
  submitting.value = false
  if (!res.ok) {
    err.value = res.data?.detail || '建档提交失败'
    return
  }
  const newTid = res.data.tenant_id
  createdTid.value = newTid
  createAuditRef.value = res.data.audit_ref || ''
  pollRetries = 0
  pollCount = 0
  pollExhausted.value = false
  step.value = 3
  emit('notify', `租户 ${newTid} 已建档，正在执行两阶段开通`, 'success')
  await pollProgress(sess, newTid)
}

async function pollProgress(expectedSess = wizardSession, expectedTid = createdTid.value) {
  if (!expectedTid || expectedSess !== wizardSession || !props.open) return
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer)
    pollTimer = null
  }
  const seq = ++pollSeq
  pollCount++
  polling.value = true
  const res = await apiFetch(`/admin/api/tenants/${expectedTid}/progress`)
  if (seq !== pollSeq || expectedSess !== wizardSession || createdTid.value !== expectedTid || !props.open) return
  polling.value = false
  if (!res.ok || res.data?.tenant?.tenant_id !== expectedTid) {
    pollRetries++
    const statusText = !res.ok ? `HTTP ${res.status}` : '响应租户标识不匹配'
    if (pollRetries <= 10 && pollCount < MAX_POLL_COUNT) {
      pollExhausted.value = false
      err.value = `开通进度暂未刷新（${statusText}），正在自动重试（${pollRetries}/10）…`
      pollTimer = window.setTimeout(() => {
        pollTimer = null
        pollProgress(expectedSess, expectedTid)
      }, Math.min(3000, 900 + pollRetries * 300))
    } else {
      pollExhausted.value = true
      err.value = pollCount >= MAX_POLL_COUNT
        ? '两阶段开通轮询已达上限，已停止自动重试；请点击「刷新进度」或关闭后在租户详情中查看。'
        : `开通进度连续刷新失败（${statusText}），请点击「刷新进度」或关闭后在租户列表查看详情。`
    }
    return
  }
  pollRetries = 0
  pollExhausted.value = false
  err.value = ''
  const curSettled = progress.value && progress.value.tenant?.status !== 'Provisioning' && !(progress.value.subscriptions || []).some((s: any) => s.status === 'Pending' || s.status === 'Provisioning')
  const nextSettled = res.data.tenant?.status !== 'Provisioning' && !(res.data.subscriptions || []).some((s: any) => s.status === 'Pending' || s.status === 'Provisioning')
  if (curSettled && !nextSettled) return
  progress.value = res.data
  if (nextSettled) {
    emit('created', expectedTid)
    return
  }
  if (pollCount >= MAX_POLL_COUNT) {
    pollExhausted.value = true
    err.value = '两阶段开通等待时间较长，已暂停自动轮询；请点击「刷新进度」或关闭后在租户详情中查看。'
    return
  }
  pollTimer = window.setTimeout(() => {
    pollTimer = null
    pollProgress(expectedSess, expectedTid)
  }, 900)
}

function manualRefreshProgress() {
  if (!pollExhausted.value || polling.value || pollTimer !== null || !createdTid.value || !props.open) return
  pollRetries = 0
  pollCount = 0
  pollExhausted.value = false
  err.value = ''
  pollProgress(wizardSession, createdTid.value)
}

const requiresPhysicalL3 = computed(() =>
  (preview.value?.score?.veto_flags || []).some((f: string) => f === 'reg_independent_cluster' || f === 'secret_data')
)

const plannedIsolationRows = computed(() => {
  const tier = preview.value?.score?.resulting_tier
  if (!tier) return []
  if (tier === 'L0') {
    return [
      { k: '计算', v: '共享命名空间与共享入口（低敏试点）' },
      { k: '数据库', v: '共享库共享表 + 应用层行过滤（原型用 PG 验证）' },
      { k: '缓存与消息', v: '同实例逻辑键前缀与主题前缀区分' },
      { k: '对象存储', v: 'Ceph RGW 共享桶 + 租户目录前缀' },
    ]
  }
  if (tier === 'L2') {
    return [
      { k: '计算', v: '独占物理节点池，核心应用独占部署' },
      { k: '数据库', v: '独立实例或独占 Schema + 独占连接池（原型为独立 Schema）' },
      { k: '缓存与消息', v: '独立缓存实例与独立消息实例 + ACL' },
      { k: '对象存储', v: 'Ceph RGW 独立加密存储桶与配额' },
    ]
  }
  if (tier === 'L3') {
    return [
      {
        k: '计算',
        v: requiresPhysicalL3.value
          ? '仅限独立物理集群，禁止共享内核或使用 vCluster（当前未接入强隔离集群）'
          : '独立物理集群或 vCluster 0.37 LTS（涉及法规物理隔离或涉密禁用 vCluster；当前未接入强隔离集群）',
      },
      { k: '数据库', v: '独立数据库集群与独立备份域（须专项评审）' },
      { k: '缓存与消息', v: '独立缓存集群与独立消息集群' },
      { k: '对象存储', v: 'Ceph RGW 独立存储桶与独立备份恢复策略' },
    ]
  }
  return [
    { k: '计算', v: '共享集群内独立命名空间、ResourceQuota 与默认拒绝网络' },
    { k: '数据库', v: '分板块库实例 + 独立 Schema + FORCE RLS（原型用 PG 验证）' },
    { k: '缓存与消息', v: '独立逻辑库/键前缀、独立 Vhost/Topic 与 ACL' },
    { k: '对象存储', v: 'Ceph RGW 独立存储桶或前缀与配额' },
  ]
})

const step3DbSummary = computed(() => {
  const dbv = progress.value?.db_verification
  if (!dbv) return '正在核验 PostgreSQL 业务空间与强制 RLS 状态，阶段二按拓扑依赖逐项分流激活。'
  if (dbv.state === 'initialized_force_rls') {
    return `已核验创建真实 PostgreSQL Schema ${dbv.schema_name}（双表已启用 FORCE RLS），阶段二按拓扑依赖逐项分流激活。`
  }
  if (dbv.state === 'provisioning') {
    return '正在初始化 PostgreSQL 业务空间与双表强制 RLS，完成后自动推进阶段二服务开通。'
  }
  if (dbv.state === 'incomplete' || dbv.state === 'policy_abnormal' || dbv.state === 'error') {
    return `业务空间核验提示：${dbv.label}（${dbv.detail}）。`
  }
  return `${dbv.label}。`
})

const simulatedStage1Events = computed(() =>
  (progress.value?.events || []).filter((ev: any) => ev.stage === '阶段一·底座创建')
)
const coreEvents = computed(() =>
  (progress.value?.events || []).filter((ev: any) => ev.stage !== '阶段一·底座创建')
)

function serviceName(sid: string): string {
  return props.catalog.find((c) => c.service_id === sid)?.service_name || sid
}

function finishClose() {
  if (submitting.value) return
  wizardSession++
  previewSeq++
  bdrsSeq++
  stopTimers()
  if (createdTid.value) emit('created', createdTid.value)
  emit('close')
}
</script>

<template>
  <Modal :open="open" title="新建二级租户" size="xl" :close-on-backdrop="step !== 3" @close="finishClose">
    <!-- Stepper -->
    <div class="stepper mb-4">
      <div class="step-item" :class="{ active: step === 1, done: step > 1 }">
        <span class="step-num">1</span> 基本信息与隔离等级
      </div>
      <div class="step-line" />
      <div class="step-item" :class="{ active: step === 2, done: step > 2 }">
        <span class="step-num">2</span> 配额与服务订购
      </div>
      <div class="step-line" />
      <div class="step-item" :class="{ active: step === 3 }">
        <span class="step-num">3</span> 服务开通进度
      </div>
    </div>

    <div v-if="err" class="banner banner-danger">{{ err }}</div>

    <!-- Step 1 -->
    <div v-if="step === 1">
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">二级租户名称</label>
          <input v-model="form.tenant_name" class="input" placeholder="例如：江苏盐城海上风电有限公司" />
        </div>
        <div class="form-group">
          <label class="form-label">所属一级省公司</label>
          <select v-model="form.parent_id" class="select">
            <option v-for="t in l1Tenants" :key="t.tenant_id" :value="t.tenant_id">
              {{ t.tenant_name }}（{{ t.tenant_id }} · 基线 {{ t.isolation_tier }}）
            </option>
          </select>
        </div>
      </div>

      <div class="form-row">
        <div class="form-group">
          <label class="form-label">业态代码</label>
          <select v-model="form.industry_code" class="select">
            <option value="NE">NE · 新能源（风电/综合）</option>
            <option value="TH">TH · 煤电/火电</option>
            <option value="HY">HY · 水电</option>
            <option value="PV">PV · 光伏</option>
            <option value="ES">ES · 储能</option>
            <option value="IP">IP · 独立电厂</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">信任分类</label>
          <select v-model="form.trust_class" class="select">
            <option value="A">A 类（集团内部控股/所属单位）</option>
            <option value="B">B 类（外部合作/联营主体，最低 L2）</option>
          </select>
        </div>
      </div>

      <div class="card" style="background: var(--bg-subtle); padding: 14px 16px; margin-bottom: 14px">
        <div class="flex justify-between items-center wrap gap-2 mb-3">
          <span class="fw-600">B/D/R/S 隔离定档评分</span>
          <div class="flex items-center gap-2 wrap">
            <span class="badge badge-neutral">基础 {{ bdrsPreview?.total_score ?? totalScore }} 分 → {{ bdrsPreview?.base_tier ?? (totalScore <= 6 ? 'L0' : totalScore <= 9 ? 'L1' : totalScore <= 13 ? 'L2' : 'L3') }}</span>
            <span class="badge badge-tier">最终定档 {{ bdrsPreview?.resulting_tier ?? (totalScore <= 6 ? 'L0' : totalScore <= 9 ? 'L1' : totalScore <= 13 ? 'L2' : 'L3') }}{{ bdrsLoading ? '…' : '' }}</span>
          </div>
        </div>
        <div class="grid-4">
          <div class="form-group" style="margin-bottom: 0">
            <label class="form-label">B 业务类型 ({{ form.b_score }})</label>
            <input v-model.number="form.b_score" type="range" min="1" max="5" />
          </div>
          <div class="form-group" style="margin-bottom: 0">
            <label class="form-label">D 数据敏感度 ({{ form.d_score }})</label>
            <input v-model.number="form.d_score" type="range" min="1" max="5" />
          </div>
          <div class="form-group" style="margin-bottom: 0">
            <label class="form-label">R 监管合规要求 ({{ form.r_score }})</label>
            <input v-model.number="form.r_score" type="range" min="1" max="5" />
          </div>
          <div class="form-group" style="margin-bottom: 0">
            <label class="form-label">S SLA 等级 ({{ form.s_score }})</label>
            <input v-model.number="form.s_score" type="range" min="1" max="5" />
          </div>
        </div>
        <div v-if="bdrsPreview?.reasons?.length" class="text-warning mt-2" style="font-size: 12px">
          升档说明：{{ bdrsPreview.reasons.join('；') }}
        </div>
      </div>

      <div class="form-group">
        <label class="form-label">强制升至 L3（任一项命中）</label>
        <div class="grid-2" style="gap: 8px">
          <label
            v-for="v in vetoOptions"
            :key="v.key"
            style="display: flex; align-items: center; gap: 8px; padding: 8px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px"
            :style="{ opacity: v.onlyB && form.trust_class === 'A' ? 0.45 : 1 }"
          >
            <input
              v-model="form.veto_flags"
              type="checkbox"
              :value="v.key"
              :disabled="v.onlyB && form.trust_class === 'A'"
            />
            <span>{{ v.label }}</span>
          </label>
        </div>
      </div>

      <label style="display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--text-secondary)">
        <input v-model="form.self_managed_enabled" type="checkbox" />
        启用独立自管（默认不纳入省公司代管）
      </label>
    </div>

    <!-- Step 2 -->
    <div v-else-if="step === 2">
      <div class="form-row">
        <div class="form-group">
          <label class="form-label">参考配额模板（可选）</label>
          <select v-model="form.template_id" class="select" :disabled="submitting" @change="applyTemplate(form.template_id)">
            <option value="">自定义输入</option>
            <option v-for="tpl in templates" :key="tpl.template_id" :value="tpl.template_id">
              {{ tpl.template_name }}（{{ tpl.cpu_limit }} 核 / {{ tpl.api_window_limit ?? tpl.api_qps_limit }} 次/10秒）
            </option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">阶段二故障演练（可选）</label>
          <select v-model="form.simulate_stage2_failure_service" class="select" :disabled="submitting">
            <option value="">正常执行（不注入失败）</option>
            <option v-for="sid in form.service_ids" :key="sid" :value="sid">
              模拟「{{ serviceName(sid) }}」失败（保留 Failed 供重试）
            </option>
          </select>
        </div>
      </div>

      <div class="form-row">
        <div class="form-group">
          <label class="form-label">申请 CPU 上限（核）</label>
          <input v-model.number="form.cpu_limit" type="number" step="0.5" min="1" max="100" class="input" :disabled="submitting" @change="runPreview" />
        </div>
        <div class="form-group">
          <label class="form-label">滑动窗口限流（次/10秒）</label>
          <input v-model.number="form.api_qps_limit" type="number" min="5" max="200" class="input" :disabled="submitting" @change="runPreview" />
        </div>
      </div>

      <div class="mb-3">
        <div class="flex justify-between items-center mb-2">
          <span class="form-label">选择订购服务（必选共性服务自动纳入）</span>
          <button class="btn btn-sm" :disabled="busy" @click="runPreview">重新预检依赖与额度</button>
        </div>
        <div class="svc-grid">
          <div
            v-for="s in optionalCatalog"
            :key="s.service_id"
            class="svc-pick-card"
            :class="{ selected: form.service_ids.includes(s.service_id) }"
            @click="toggleService(s.service_id); runPreview()"
          >
            <div class="flex justify-between items-center gap-1">
              <span class="fw-600" style="font-size: 13px">{{ s.service_name }}</span>
              <span class="badge" :class="`badge-mode-${s.default_mode.toLowerCase()}`">模式 {{ s.default_mode }}</span>
            </div>
            <div class="flex items-center gap-2 wrap mt-1">
              <span class="badge" :class="platformBadgeClass(s.provider_platform)" style="font-size: 11px; padding: 1px 6px">{{ s.provider_platform || '技术平台' }}</span>
              <span class="text-muted" style="font-size: 12px">预占 {{ s.cpu_footprint }} 核</span>
            </div>
            <div v-if="s.dependencies?.length" class="text-muted mt-1" style="font-size: 11.5px">
              依赖 {{ s.dependencies.map(serviceName).join('、') }}
            </div>
            <div v-if="s.provision_class === 'heavy_dedicated'" class="mt-2">
              <span class="badge badge-warning">需独立数据库 / 运维工单</span>
            </div>
          </div>
        </div>
      </div>

      <div v-if="diagnostics" class="card" style="background: var(--bg-subtle); padding: 10px 14px">
        <div class="flex justify-between items-center wrap gap-2 mb-2">
          <div class="fw-600" style="font-size: 13px">
            <template v-if="preview">
              预检通过 · 预计编码 <span class="mono">{{ preview.predicted_tenant_id }}</span>
            </template>
            <template v-else>
              开通条件检查（未通过，暂不能创建）
            </template>
          </div>
          <div class="flex gap-2">
            <span v-if="preview" class="badge badge-tier">定档 {{ preview.score.resulting_tier }}</span>
            <span class="badge" :class="preview ? 'badge-success' : 'badge-danger'">
              {{ preview ? '可以创建' : '暂不能创建' }}
            </span>
          </div>
        </div>

        <div class="flex-col gap-1 mb-2">
          <div class="flex justify-between items-center wrap gap-2" style="padding: 5px 10px; background: #fff; border: 1px solid var(--border); border-radius: 6px; font-size: 12.5px">
            <span class="fw-600">省公司行政配额（{{ diagnostics.parent_name }}）</span>
            <div class="flex items-center gap-2">
              <span class="mono">当前 {{ diagnostics.parent_cpu_used }} / {{ diagnostics.parent_cpu_limit }} 核（余 {{ diagnostics.parent_cpu_remaining }}）→ 申请后 {{ diagnostics.parent_cpu_after }} / {{ diagnostics.parent_cpu_limit }} 核</span>
              <span class="badge" :class="diagnostics.parent_ok ? 'badge-success' : 'badge-danger'">
                {{ diagnostics.parent_ok ? '通过' : diagnostics.parent_cpu_overflow > 0 ? `超 ${diagnostics.parent_cpu_overflow} 核` : '窗口超限' }}
              </span>
            </div>
          </div>

          <div class="flex justify-between items-center wrap gap-2" style="padding: 5px 10px; background: #fff; border: 1px solid var(--border); border-radius: 6px; font-size: 12.5px">
            <span class="fw-600">目标物理资源池（{{ diagnostics.pool_name || '待分配' }}）</span>
            <div class="flex items-center gap-2">
              <span class="mono">当前 {{ diagnostics.pool_allocated_cpu }} / {{ diagnostics.pool_safe_cpu_limit }} 核（余 {{ diagnostics.pool_remaining_cpu }}）→ 申请后 {{ diagnostics.pool_cpu_after }} / {{ diagnostics.pool_safe_cpu_limit }} 核</span>
              <span class="badge" :class="diagnostics.pool_ok ? 'badge-success' : 'badge-danger'">
                {{ diagnostics.pool_ok ? '通过' : `超 ${diagnostics.pool_overflow_cpu} 核` }}
              </span>
            </div>
          </div>

          <div class="flex justify-between items-center wrap gap-2" style="padding: 5px 10px; background: #fff; border: 1px solid var(--border); border-radius: 6px; font-size: 12.5px">
            <span class="fw-600">服务与依赖预占</span>
            <div class="flex items-center gap-2">
              <span class="mono">选配 {{ diagnostics.selected_count }} + 自动依赖 {{ diagnostics.auto_dep_count }} + 必选 {{ diagnostics.mandatory_count }} = 预占 {{ diagnostics.reserved_cpu ?? '-' }} / 申请 {{ diagnostics.requested_cpu }} 核</span>
              <span class="badge" :class="diagnostics.service_ok ? 'badge-success' : 'badge-danger'">
                {{ diagnostics.service_ok ? '通过' : `缺口 ${diagnostics.service_shortfall_cpu} 核` }}
              </span>
            </div>
          </div>
        </div>

        <div class="text-muted mt-2" style="font-size: 12.5px">
          <div>含必选基础服务：{{ mandatoryIds.map(serviceName).join('、') }}</div>
          <div v-if="diagnostics.auto_added_dependencies?.length" style="color: var(--info)">
            自动展开前置依赖：{{ diagnostics.auto_added_dependencies.map(serviceName).join('、') }}
          </div>
          <div v-if="preview?.heavy_services?.length" style="color: var(--warning)">
            含重型独占项：{{ preview.heavy_services.map(serviceName).join('、') }}（阶段二将生成运维工单并置 PendingOps）
          </div>
        </div>

        <details v-if="preview" class="mt-2" style="padding: 6px 10px; border: 1px dashed var(--border-strong); border-radius: 6px; background: #fff; font-size: 12.5px">
          <summary style="cursor: pointer; font-weight: 500; color: var(--text-secondary)">
            预计隔离方案：{{ preview.score?.resulting_tier }} · {{ preview.score?.resulting_tier === 'L3' ? (requiresPhysicalL3 ? '独立物理集群（禁用 vCluster，须专项评审）' : '独立物理集群或 vCluster 0.37 LTS（须专项评审）') : (preview.pool_name || '待分配资源池') }} · 查看明细
          </summary>
          <div style="display: grid; grid-template-columns: 84px minmax(0, 1fr); gap: 4px 10px; margin-top: 8px; font-size: 12px">
            <template v-for="row in plannedIsolationRows" :key="row.k">
              <span class="text-muted">{{ row.k }}</span>
              <span style="overflow-wrap: anywhere">{{ row.v }}</span>
            </template>
          </div>
          <div class="text-muted mt-1" style="font-size: 11.5px">
            缓存、消息及对象存储按设计方案展示；正式编码将在提交后统一生成。
          </div>
        </details>
      </div>
    </div>

    <!-- Step 3 -->
    <div v-else-if="step === 3">
      <div v-if="createAuditRef === 'PENDING_COMPENSATION'" class="banner banner-warning mb-2">
        审计写入异常，已登记待补偿事件，请平台管理员在审计日志中复核。
      </div>
      <div class="banner" :class="progress?.tenant?.status === 'Active' ? 'banner-success' : 'banner-info'">
        <div>
          <div class="fw-600">
            租户 <span class="mono">{{ createdTid }}</span>（{{ form.tenant_name }}）· 当前状态：{{ statusLabel(progress?.tenant?.status || 'Provisioning') }}
          </div>
          <div style="font-size: 12.5px; margin-top: 2px">
            {{ step3DbSummary }}
          </div>
        </div>
      </div>

      <div v-if="progress" class="grid-2">
        <div>
          <div class="fw-600 mb-2">服务开通状态</div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr><th>服务</th><th>模式</th><th>状态</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in progress.subscriptions" :key="s.service_id">
                  <td>
                    {{ s.service_name }}
                    <span v-if="s.last_error" class="text-danger" style="display: block; font-size: 12px">{{ s.last_error }}</span>
                  </td>
                  <td><span class="badge" :class="`badge-mode-${s.delivery_mode.toLowerCase()}`">{{ modeLabel(s.delivery_mode) }}</span></td>
                  <td><span class="badge" :class="statusBadgeClass(s.status)">{{ statusLabel(s.status) }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div>
          <div class="fw-600 mb-2">开通记录</div>
          <div class="flex-col gap-2" style="max-height: 320px; overflow-y: auto">
            <details v-if="simulatedStage1Events.length" style="padding: 8px 10px; border: 1px dashed var(--border-strong); border-radius: 6px; background: var(--bg-subtle); font-size: 12.5px">
              <summary style="cursor: pointer; font-weight: 600; color: var(--text-secondary)">
                基础资源编排演示：{{ simulatedStage1Events.length }}/6 步完成【模拟】
              </summary>
              <div class="flex-col gap-1 mt-2">
                <div v-for="ev in simulatedStage1Events" :key="ev.event_id" style="padding: 5px 8px; background: #fff; border: 1px solid var(--border); border-radius: 4px">
                  <div class="flex justify-between">
                    <span class="fw-600">{{ ev.step_name }}</span>
                    <span class="badge badge-neutral">模拟</span>
                  </div>
                  <div class="text-muted">{{ ev.detail }}</div>
                </div>
              </div>
            </details>
            <div
              v-for="ev in coreEvents"
              :key="ev.event_id"
              style="padding: 8px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 12.5px"
            >
              <div class="flex justify-between">
                <span class="fw-600">{{ ev.step_name }}</span>
                <span class="badge" :class="statusBadgeClass(ev.to_state)">{{ statusLabel(ev.to_state) }}</span>
              </div>
              <div class="text-muted mt-1">{{ ev.detail }}</div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <template #footer>
      <template v-if="step === 1">
        <button class="btn" @click="finishClose">取消</button>
        <button class="btn btn-primary" @click="goStep2">下一步：配额与订购</button>
      </template>
      <template v-else-if="step === 2">
        <button class="btn" :disabled="submitting" @click="step = 1">上一步</button>
        <button class="btn btn-primary" :disabled="busy || !preview" @click="submitCreate">
          {{ submitting ? '提交中…' : '创建并开通' }}
        </button>
      </template>
      <template v-else>
        <button v-if="pollExhausted" class="btn" :disabled="polling" @click="manualRefreshProgress">刷新进度</button>
        <button class="btn btn-primary" @click="finishClose">完成并关闭</button>
      </template>
    </template>
  </Modal>
</template>

<style scoped>
.stepper {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  background: var(--bg-subtle);
  border: 1px solid var(--border);
  border-radius: 8px;
}
.step-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text-muted);
  font-weight: 500;
}
.step-item.active { color: var(--brand-blue); font-weight: 700; }
.step-item.done { color: var(--success); }
.step-num {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #e2e8f0;
  color: #475569;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
}
.step-item.active .step-num { background: var(--brand-blue); color: #fff; }
.step-item.done .step-num { background: var(--success); color: #fff; }
.step-line { flex: 1; height: 1px; background: var(--border-strong); }

.svc-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  max-height: 185px;
  overflow-y: auto;
  padding-right: 4px;
}
@media (max-width: 900px) {
  .svc-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.svc-pick-card {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
  cursor: pointer;
  background: #fff;
  transition: border-color 0.15s, background 0.15s;
}
.svc-pick-card:hover { border-color: #93c5fd; }
.svc-pick-card.selected {
  border-color: var(--brand-blue);
  background: var(--brand-blue-soft);
}
</style>
