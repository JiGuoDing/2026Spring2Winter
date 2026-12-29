<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import Modal from '../../components/common/Modal.vue'
import AppSelect from '../../components/common/AppSelect.vue'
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
const previewState = ref<'idle' | 'loading' | 'passed' | 'blocked' | 'error'>('idle')
const submitting = ref(false)
const err = ref('')
const displayedPreview = ref<any>(null)
const displayedDiagnostics = ref<any>(null)
const passedSig = ref('')
const bdrsPreview = ref<any>(null)
const bdrsLoading = ref(false)
const progress = ref<any>(null)
const createdTid = ref('')
const createAuditRef = ref('')
const step3ServiceOrder = ref<string[]>([])
const step3Modes = ref<Record<string, string>>({})
const resetAborted = ref(false)
const isolationExpanded = ref(false)

let pollTimer: number | null = null
let pollSeq = 0
let bdrsTimer: number | null = null
let previewTimer: number | null = null
let bdrsSeq = 0
let previewSeq = 0
let wizardSession = 0
let submitIdemKey = ''
let submitIdemSig = ''
let emittedCreatedTid = ''
let pollRetries = 0
let pollCount = 0
const MAX_POLL_COUNT = 60
const POLL_INTERVAL_MS = 500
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

const industryOptions = [
  { value: 'NE', label: 'NE · 新能源（风电/综合）' },
  { value: 'TH', label: 'TH · 煤电/火电' },
  { value: 'HY', label: 'HY · 水电' },
  { value: 'PV', label: 'PV · 光伏' },
  { value: 'ES', label: 'ES · 储能' },
  { value: 'IP', label: 'IP · 独立电厂' }
]

const trustClassOptions = [
  { value: 'A', label: 'A 类（集团内部控股/所属单位）' },
  { value: 'B', label: 'B 类（外部合作/联营主体，最低 L2）' }
]

const parentOptions = computed(() =>
  props.l1Tenants.map((t) => ({
    value: t.tenant_id,
    label: `${t.tenant_name}（${t.tenant_id} · 基线 ${t.isolation_tier}）`
  }))
)

const templateOptions = computed(() => [
  { value: '', label: '自定义输入' },
  ...props.templates.map((tpl) => ({
    value: tpl.template_id,
    label: `${tpl.template_name}（${tpl.cpu_limit} 核 / ${tpl.api_window_limit ?? tpl.api_qps_limit} 次/10秒）`
  }))
])

const failureSimOptions = computed(() => [
  { value: '', label: '正常执行（不注入失败）' },
  ...form.service_ids.map((sid) => ({
    value: sid,
    label: `模拟「${serviceName(sid)}」失败（保留 Failed 供重试）`
  }))
])

const totalScore = computed(() => form.b_score + form.d_score + form.r_score + form.s_score)
const mandatoryIds = computed(() => props.catalog.filter((c) => c.is_mandatory).map((c) => c.service_id))
const optionalCatalog = computed(() => props.catalog.filter((c) => !c.is_mandatory))

const previewSig = computed(() =>
  JSON.stringify({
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
)

const canCreate = computed(() =>
  props.open &&
  step.value === 2 &&
  previewState.value === 'passed' &&
  passedSig.value === previewSig.value &&
  !submitting.value
)

const isPreviewStaleOrLoading = computed(() =>
  previewState.value === 'loading' || (step.value === 2 && passedSig.value !== previewSig.value && previewState.value === 'passed')
)

const tierReasonSummary = computed(() => {
  const reasons: string[] = bdrsPreview.value?.reasons || []
  if (!reasons.length) return ''
  return `升档说明：${reasons.join('；')}`
})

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

function schedulePreview(delay = 150) {
  if (previewTimer !== null) window.clearTimeout(previewTimer)
  previewState.value = 'loading'
  previewTimer = window.setTimeout(() => {
    previewTimer = null
    if (props.open && step.value === 2) runPreview()
  }, delay)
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
    previewState.value = 'idle'
    submitting.value = false
    err.value = ''
    displayedPreview.value = null
    displayedDiagnostics.value = null
    passedSig.value = ''
    bdrsPreview.value = null
    progress.value = null
    createdTid.value = ''
    createAuditRef.value = ''
    step3ServiceOrder.value = []
    step3Modes.value = {}
    resetAborted.value = false
    isolationExpanded.value = false
    submitIdemKey = ''
    submitIdemSig = ''
    emittedCreatedTid = ''
    pollRetries = 0
    pollCount = 0
    polling.value = false
    pollExhausted.value = false
    if (props.l1Tenants.length && !props.l1Tenants.some((t) => t.tenant_id === form.parent_id)) {
      form.parent_id = props.l1Tenants[0].tenant_id
    }
    fetchBdrsPreview()
  } else {
    previewSeq++
    bdrsSeq++
    previewState.value = 'idle'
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

// 单入口防抖预检：所有影响预检结果的参数变更统一在此触发，保留旧诊断视图不闪烁
watch(previewSig, (sig) => {
  if (!props.open || step.value !== 2 || submitting.value) return
  if (sig === passedSig.value && previewState.value === 'passed') return
  submitIdemKey = ''
  submitIdemSig = ''
  err.value = ''
  schedulePreview(150)
})

function applyTemplate(tplId: string | number) {
  if (submitting.value) return
  const id = String(tplId ?? '')
  form.template_id = id
  const tpl = props.templates.find((t) => t.template_id === id)
  if (tpl) {
    form.cpu_limit = Number(tpl.cpu_limit)
    form.api_qps_limit = Number(tpl.api_window_limit ?? tpl.api_qps_limit ?? 20)
    if (tpl.industry_code) form.industry_code = tpl.industry_code.toUpperCase()
  }
}

function toggleService(sid: string) {
  if (submitting.value) return
  const idx = form.service_ids.indexOf(sid)
  if (idx >= 0) form.service_ids.splice(idx, 1)
  else form.service_ids.push(sid)
  if (form.simulate_stage2_failure_service && !form.service_ids.includes(form.simulate_stage2_failure_service)) {
    form.simulate_stage2_failure_service = ''
  }
}

async function runPreview() {
  if (submitting.value) return
  if (previewTimer !== null) {
    window.clearTimeout(previewTimer)
    previewTimer = null
  }
  const sig = previewSig.value
  const seq = ++previewSeq
  const sess = wizardSession
  previewState.value = 'loading'
  err.value = ''
  const res = await apiFetch('/admin/api/tenants/preview', {
    method: 'POST',
    body: JSON.stringify({
      ...form,
      simulate_stage2_failure_service: form.simulate_stage2_failure_service || null,
      template_id: form.template_id || null
    })
  })
  if (seq !== previewSeq || sess !== wizardSession || !props.open || sig !== previewSig.value) return
  if (!res.ok) {
    previewState.value = res.data?.diagnostics ? 'blocked' : 'error'
    passedSig.value = ''
    err.value = res.data?.detail || '预检未通过'
    if (res.data?.diagnostics) displayedDiagnostics.value = res.data.diagnostics
    displayedPreview.value = null
    return
  }
  displayedPreview.value = res.data
  displayedDiagnostics.value = res.data?.diagnostics || null
  passedSig.value = sig
  previewState.value = 'passed'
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

function emitCreatedOnce(tid: string) {
  if (!tid || emittedCreatedTid === tid) return
  emittedCreatedTid = tid
  emit('created', tid)
}

async function submitCreate() {
  if (!canCreate.value || submitting.value) return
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
  const expanded: string[] = Array.isArray(res.data.expanded_services) ? res.data.expanded_services : []
  const modes: Record<string, string> = res.data.resolved_modes || {}
  createdTid.value = newTid
  createAuditRef.value = res.data.audit_ref || ''
  step3ServiceOrder.value = expanded
  step3Modes.value = modes
  resetAborted.value = false

  // 按创建响应的依赖顺序预填占位，防止首屏空白或按字母乱序重排
  const initSubs = expanded.map((sid) => {
    const cat = props.catalog.find((c) => c.service_id === sid)
    return {
      service_id: sid,
      service_name: cat?.service_name || sid,
      delivery_mode: modes[sid] || cat?.default_mode || 'A',
      status: cat?.is_mandatory ? 'Provisioning' : 'Pending',
      runtime_state: 'NotApplicable',
      last_error: null
    }
  })
  progress.value = {
    tenant: { tenant_id: newTid, tenant_name: form.tenant_name, status: 'Provisioning' },
    subscriptions: initSubs,
    events: [],
    db_verification: null
  }

  pollRetries = 0
  pollCount = 0
  pollExhausted.value = false
  step.value = 3
  emit('notify', `租户 ${newTid} 已建档，正在执行两阶段开通`, 'success')
  await pollProgress(sess, newTid)
}

const orderedStep3Subscriptions = computed(() => {
  const subs: any[] = progress.value?.subscriptions || []
  const byId = new Map(subs.map((s) => [s.service_id, s]))
  if (!step3ServiceOrder.value.length) return subs
  const ordered: any[] = []
  for (const sid of step3ServiceOrder.value) {
    if (byId.has(sid)) {
      ordered.push(byId.get(sid))
      byId.delete(sid)
    } else {
      const cat = props.catalog.find((c) => c.service_id === sid)
      ordered.push({
        service_id: sid,
        service_name: cat?.service_name || sid,
        delivery_mode: step3Modes.value[sid] || cat?.default_mode || 'A',
        status: 'Pending',
        runtime_state: 'NotApplicable',
        last_error: null
      })
    }
  }
  for (const rem of byId.values()) ordered.push(rem)
  return ordered
})

const hasReceivedProgress = ref(false)

const onboardingSettled = computed(() => {
  if (!hasReceivedProgress.value || !progress.value?.tenant) return false
  if (progress.value.tenant.status !== 'Active') return false
  const subs = progress.value.subscriptions || []
  const subMap = new Map(subs.map((s: any) => [s.service_id, s]))
  if (step3ServiceOrder.value.some((sid) => !subMap.has(sid))) return false
  return !subs.some((s: any) => s.status === 'Pending' || s.status === 'Provisioning')
})

watch(() => props.open, (v) => {
  if (v) hasReceivedProgress.value = false
})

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
  if (res.status === 404) {
    resetAborted.value = true
    pollExhausted.value = false
    err.value = '该演示租户已被重置，开通进度已停止追踪。'
    return
  }
  if (!res.ok || res.data?.tenant?.tenant_id !== expectedTid) {
    pollRetries++
    const statusText = !res.ok ? `HTTP ${res.status}` : '响应租户标识不匹配'
    if (pollRetries <= 10 && pollCount < MAX_POLL_COUNT) {
      pollExhausted.value = false
      err.value = `开通进度暂未刷新（${statusText}），正在自动重试（${pollRetries}/10）…`
      pollTimer = window.setTimeout(() => {
        pollTimer = null
        pollProgress(expectedSess, expectedTid)
      }, Math.min(2500, 600 + pollRetries * 250))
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
  hasReceivedProgress.value = true
  progress.value = res.data
  const subs = res.data.subscriptions || []
  const subMap = new Map(subs.map((s: any) => [s.service_id, s]))
  const settled =
    res.data.tenant?.status === 'Active' &&
    !step3ServiceOrder.value.some((sid) => !subMap.has(sid)) &&
    !subs.some((s: any) => s.status === 'Pending' || s.status === 'Provisioning')
  if (settled) {
    emitCreatedOnce(expectedTid)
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
  }, POLL_INTERVAL_MS)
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
  (displayedPreview.value?.score?.veto_flags || []).some((f: string) => f === 'reg_independent_cluster' || f === 'secret_data')
)

const plannedIsolationRows = computed(() => {
  const tier = displayedPreview.value?.score?.resulting_tier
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
  if (!dbv) return '正在核验 PostgreSQL 业务空间与强制 RLS 状态，阶段二按依赖顺序逐项分流激活。'
  if (dbv.state === 'initialized_force_rls') {
    return `已核验创建真实 PostgreSQL Schema ${dbv.schema_name}（双表已启用 FORCE RLS），阶段二按依赖顺序逐项激活。`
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
  if (createdTid.value && !resetAborted.value) emitCreatedOnce(createdTid.value)
  emit('close')
}
</script>

<template>
  <Modal
    :open="open"
    title="新建二级租户"
    size="xl"
    panel-class="tenant-wizard"
    :close-on-backdrop="step !== 3"
    @close="finishClose"
  >
    <!-- Stepper -->
    <div class="stepper mb-3">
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

    <div class="wizard-stage">
      <Transition name="step-fade" mode="out-in">
        <!-- Step 1 -->
        <div v-if="step === 1" key="step-1" class="wizard-step-pane wizard-step1">
          <div class="form-row wizard-form-row">
            <div class="form-group wizard-fg">
              <label class="form-label">二级租户名称</label>
              <input v-model="form.tenant_name" class="input" placeholder="例如：江苏盐城海上风电有限公司" />
            </div>
            <div class="form-group wizard-fg">
              <label class="form-label">所属一级省公司</label>
              <AppSelect
                v-model="form.parent_id"
                :options="parentOptions"
                aria-label="所属一级省公司"
                data-select-id="wizard-parent"
              />
            </div>
          </div>

          <div class="form-row wizard-form-row">
            <div class="form-group wizard-fg">
              <label class="form-label">业态代码</label>
              <AppSelect
                v-model="form.industry_code"
                :options="industryOptions"
                aria-label="业态代码"
                data-select-id="wizard-industry"
              />
            </div>
            <div class="form-group wizard-fg">
              <label class="form-label">信任分类</label>
              <AppSelect
                v-model="form.trust_class"
                :options="trustClassOptions"
                aria-label="信任分类"
                data-select-id="wizard-trust-class"
              />
            </div>
          </div>

          <div class="card wizard-bdrs-card">
            <div class="flex justify-between items-center wrap gap-2 mb-2">
              <span class="fw-600" style="font-size: 13.5px">B/D/R/S 隔离定档评分</span>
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
            <!-- 固定 3 行升档说明槽位，避免勾选强制 L3 条件时撑开弹窗出现竖向滚动条 -->
            <div
              class="wizard-tier-reasons"
              :class="tierReasonSummary ? 'text-warning' : 'text-muted'"
              :title="tierReasonSummary || undefined"
            >
              {{ tierReasonSummary || '当前按基础评分与默认规则定档；勾选下方任意强制条件后将自动升至 L3 隔离档位。' }}
            </div>
          </div>

          <div class="wizard-veto-section">
            <label class="form-label" style="display: block; margin-bottom: 6px">强制升至 L3（任一项命中）</label>
            <div class="grid-2 wizard-veto-grid">
              <label
                v-for="v in vetoOptions"
                :key="v.key"
                class="wizard-veto-item"
                :style="{ opacity: v.onlyB && form.trust_class === 'A' ? 0.48 : 1 }"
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

          <label class="wizard-self-managed">
            <input v-model="form.self_managed_enabled" type="checkbox" />
            启用独立自管（默认不纳入省公司代管）
          </label>
        </div>

        <!-- Step 2 -->
        <div v-else-if="step === 2" key="step-2" class="wizard-step-pane wizard-step2">
          <div class="wizard-step2-top">
            <div class="form-row wizard-form-row">
              <div class="form-group wizard-fg">
                <label class="form-label">参考配额模板（可选）</label>
                <AppSelect
                  :model-value="form.template_id"
                  :options="templateOptions"
                  :disabled="submitting"
                  aria-label="参考配额模板"
                  data-select-id="wizard-template"
                  @update:model-value="applyTemplate"
                />
              </div>
              <div class="form-group wizard-fg">
                <label class="form-label">阶段二故障演练（可选）</label>
                <AppSelect
                  v-model="form.simulate_stage2_failure_service"
                  :options="failureSimOptions"
                  :disabled="submitting"
                  aria-label="阶段二故障演练"
                  data-select-id="wizard-sim-fail"
                />
              </div>
            </div>

            <div class="form-row wizard-form-row">
              <div class="form-group wizard-fg">
                <label class="form-label">申请 CPU 上限（核）</label>
                <input v-model.number="form.cpu_limit" type="number" step="0.5" min="1" max="100" class="input" :disabled="submitting" />
              </div>
              <div class="form-group wizard-fg">
                <label class="form-label">滑动窗口限流（次/10秒）</label>
                <input v-model.number="form.api_qps_limit" type="number" min="5" max="200" class="input" :disabled="submitting" />
              </div>
            </div>
          </div>

          <div class="wizard-step2-split">
            <!-- 左栏：2 列服务卡片，独立滚动 -->
            <div class="wizard-services-col">
              <div class="flex justify-between items-center mb-2" style="flex-shrink: 0">
                <span class="form-label">选择订购服务（必选服务自动纳入）</span>
                <button class="btn btn-sm" :disabled="submitting || previewState === 'loading'" @click="runPreview">重新预检</button>
              </div>
              <div class="svc-grid">
                <button
                  v-for="s in optionalCatalog"
                  :key="s.service_id"
                  type="button"
                  class="svc-pick-card"
                  :class="{ selected: form.service_ids.includes(s.service_id) }"
                  :aria-pressed="form.service_ids.includes(s.service_id)"
                  :disabled="submitting"
                  @click="toggleService(s.service_id)"
                >
                  <div class="flex justify-between items-center gap-1">
                    <span class="fw-600" style="font-size: 12.5px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap">{{ s.service_name }}</span>
                    <span class="badge" :class="`badge-mode-${s.default_mode.toLowerCase()}`" style="font-size: 11px; padding: 1px 6px">模式 {{ s.default_mode }}</span>
                  </div>
                  <div class="flex items-center gap-2 wrap mt-1">
                    <span class="badge" :class="platformBadgeClass(s.provider_platform)" style="font-size: 10.5px; padding: 1px 5px">{{ s.provider_platform || '技术平台' }}</span>
                    <span class="text-muted" style="font-size: 11.5px">预占 {{ s.cpu_footprint }} 核</span>
                  </div>
                  <div v-if="s.dependencies?.length" class="text-muted mt-1" style="font-size: 11px">
                    依赖 {{ s.dependencies.map(serviceName).join('、') }}
                  </div>
                  <div v-if="s.provision_class === 'heavy_dedicated'" class="mt-1">
                    <span class="badge badge-warning" style="font-size: 10.5px; padding: 1px 6px">需独立库 / 运维工单</span>
                  </div>
                </button>
              </div>
            </div>

            <!-- 右栏：常驻紧凑双行诊断卡，不卸载、不闪烁 -->
            <div class="wizard-diag-col card">
              <div class="flex justify-between items-center gap-2" style="flex-shrink: 0">
                <div class="fw-600" style="font-size: 12.5px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap">
                  <template v-if="displayedPreview">
                    预检通过 · <span class="mono">{{ displayedPreview.predicted_tenant_id }}</span>
                  </template>
                  <template v-else-if="displayedDiagnostics">
                    开通条件检查
                  </template>
                  <template v-else>
                    正在计算配额与依赖…
                  </template>
                </div>
                <div class="flex items-center gap-1" style="flex-shrink: 0">
                  <span v-if="isPreviewStaleOrLoading" class="badge badge-info wizard-calc-badge">计算中…</span>
                  <span v-if="displayedPreview" class="badge badge-tier" style="font-size: 11px; padding: 1px 6px">定档 {{ displayedPreview.score.resulting_tier }}</span>
                  <span
                    class="badge"
                    style="font-size: 11px; padding: 1px 6px"
                    :class="previewState === 'passed' && passedSig === previewSig ? 'badge-success' : (previewState === 'blocked' || previewState === 'error' ? 'badge-danger' : 'badge-neutral')"
                  >
                    {{ previewState === 'passed' && passedSig === previewSig ? '可创建' : (previewState === 'blocked' || previewState === 'error' ? '未通过' : '核验中') }}
                  </span>
                </div>
              </div>

              <div v-if="displayedDiagnostics" class="wizard-diag-list">
                <div class="wizard-diag-item">
                  <div class="wizard-diag-head">
                    <span class="fw-600">省公司行政配额（{{ displayedDiagnostics.parent_name }}）</span>
                    <span class="badge" style="font-size: 11px; padding: 1px 6px" :class="displayedDiagnostics.parent_ok ? 'badge-success' : 'badge-danger'">
                      {{ displayedDiagnostics.parent_ok ? '通过' : displayedDiagnostics.parent_cpu_overflow > 0 ? `超 ${displayedDiagnostics.parent_cpu_overflow} 核` : '窗口超限' }}
                    </span>
                  </div>
                  <div class="wizard-diag-val mono">
                    当前 {{ displayedDiagnostics.parent_cpu_used }} / {{ displayedDiagnostics.parent_cpu_limit }} 核（余 {{ displayedDiagnostics.parent_cpu_remaining }}）→ 申请后 {{ displayedDiagnostics.parent_cpu_after }} / {{ displayedDiagnostics.parent_cpu_limit }} 核
                  </div>
                </div>

                <div class="wizard-diag-item">
                  <div class="wizard-diag-head">
                    <span class="fw-600">目标物理资源池（{{ displayedDiagnostics.pool_name || '待分配' }}）</span>
                    <span class="badge" style="font-size: 11px; padding: 1px 6px" :class="displayedDiagnostics.pool_ok ? 'badge-success' : 'badge-danger'">
                      {{ displayedDiagnostics.pool_ok ? '通过' : `超 ${displayedDiagnostics.pool_overflow_cpu} 核` }}
                    </span>
                  </div>
                  <div class="wizard-diag-val mono">
                    当前 {{ displayedDiagnostics.pool_allocated_cpu }} / {{ displayedDiagnostics.pool_safe_cpu_limit }} 核（余 {{ displayedDiagnostics.pool_remaining_cpu }}）→ 申请后 {{ displayedDiagnostics.pool_cpu_after }} / {{ displayedDiagnostics.pool_safe_cpu_limit }} 核
                  </div>
                </div>

                <div class="wizard-diag-item">
                  <div class="wizard-diag-head">
                    <span class="fw-600">服务与依赖预占</span>
                    <span class="badge" style="font-size: 11px; padding: 1px 6px" :class="displayedDiagnostics.service_ok ? 'badge-success' : 'badge-danger'">
                      {{ displayedDiagnostics.service_ok ? '通过' : `缺口 ${displayedDiagnostics.service_shortfall_cpu} 核` }}
                    </span>
                  </div>
                  <div class="wizard-diag-val mono">
                    选配 {{ displayedDiagnostics.selected_count }} + 依赖 {{ displayedDiagnostics.auto_dep_count }} + 必选 {{ displayedDiagnostics.mandatory_count }} = 预占 {{ displayedDiagnostics.reserved_cpu ?? '-' }} / 申请 {{ displayedDiagnostics.requested_cpu }} 核
                  </div>
                </div>
              </div>
              <div v-else class="wizard-diag-placeholder">
                <div class="wizard-diag-item skeleton-box" />
                <div class="wizard-diag-item skeleton-box" />
                <div class="wizard-diag-item skeleton-box" />
              </div>

              <div v-if="displayedDiagnostics" class="wizard-diag-notes">
                <div>必选基础服务：{{ mandatoryIds.map(serviceName).join('、') }}</div>
                <div v-if="displayedDiagnostics.auto_added_dependencies?.length" style="color: var(--info)">
                  自动展开依赖：{{ displayedDiagnostics.auto_added_dependencies.map(serviceName).join('、') }}
                </div>
                <div v-if="displayedPreview?.heavy_services?.length" style="color: var(--warning)">
                  重型独占项：{{ displayedPreview.heavy_services.map(serviceName).join('、') }}（转运维工单待回调）
                </div>
              </div>

              <div v-if="displayedPreview" class="wizard-iso-box">
                <button
                  type="button"
                  class="wizard-iso-summary"
                  :aria-expanded="isolationExpanded"
                  @click="isolationExpanded = !isolationExpanded"
                >
                  <span style="min-width: 0; text-align: left; line-height: 1.45">
                    预计隔离方案：{{ displayedPreview.score?.resulting_tier }} · {{ displayedPreview.score?.resulting_tier === 'L3' ? (requiresPhysicalL3 ? '独立物理集群（禁用 vCluster，须专项评审）' : '独立物理集群或 vCluster 0.37 LTS（须专项评审）') : (displayedPreview.pool_name || '待分配资源池') }}
                  </span>
                  <span class="wizard-iso-toggle">{{ isolationExpanded ? '收起' : '明细' }}</span>
                </button>
                <div class="collapse-shell" :class="{ 'is-open': isolationExpanded }" :inert="!isolationExpanded || undefined">
                  <div class="collapse-inner">
                    <div class="wizard-iso-grid">
                      <template v-for="row in plannedIsolationRows" :key="row.k">
                        <span class="text-muted">{{ row.k }}</span>
                        <span style="overflow-wrap: anywhere">{{ row.v }}</span>
                      </template>
                    </div>
                    <div class="text-muted mt-1" style="font-size: 11px">
                      缓存、消息及对象存储按设计方案展示；正式编码将在提交后统一生成。
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Step 3 -->
        <div v-else-if="step === 3" key="step-3" class="wizard-step-pane wizard-step3">
          <div v-if="createAuditRef === 'PENDING_COMPENSATION'" class="banner banner-warning mb-2">
            审计写入异常，已登记待补偿事件，请平台管理员在审计日志中复核。
          </div>
          <div class="banner mb-3" :class="resetAborted ? 'banner-warning' : (onboardingSettled ? 'banner-success' : 'banner-info')" style="flex-shrink: 0">
            <div>
              <div class="fw-600">
                租户 <span class="mono">{{ createdTid }}</span>（{{ form.tenant_name }}）· 当前状态：{{ resetAborted ? '已被重置' : statusLabel(progress?.tenant?.status || 'Provisioning') }}
              </div>
              <div style="font-size: 12.5px; margin-top: 2px">
                {{ resetAborted ? '演示数据已被重置，本次开通进度追踪已停止。' : step3DbSummary }}
              </div>
            </div>
          </div>

          <div v-if="progress" class="wizard-step3-grid">
            <div class="wizard-step3-col">
              <div class="fw-600 mb-2" style="font-size: 13.5px; flex-shrink: 0">服务开通状态</div>
              <div class="table-wrap wizard-step3-scroll">
                <table class="data-table">
                  <thead>
                    <tr><th>服务</th><th>模式</th><th>状态</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="s in orderedStep3Subscriptions" :key="s.service_id">
                      <td>
                        {{ s.service_name }}
                        <span v-if="s.last_error" class="text-danger" style="display: block; font-size: 11.5px">{{ s.last_error }}</span>
                      </td>
                      <td><span class="badge" :class="`badge-mode-${s.delivery_mode.toLowerCase()}`">{{ modeLabel(s.delivery_mode) }}</span></td>
                      <td><span class="badge" :class="statusBadgeClass(s.status)">{{ statusLabel(s.status) }}</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div class="wizard-step3-col">
              <div class="fw-600 mb-2" style="font-size: 13.5px; flex-shrink: 0">开通记录</div>
              <div class="flex-col gap-2 wizard-step3-scroll">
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
                  <div class="flex justify-between gap-2">
                    <span class="fw-600">{{ ev.step_name }}</span>
                    <span class="badge" :class="statusBadgeClass(ev.to_state)">{{ statusLabel(ev.to_state) }}</span>
                  </div>
                  <div class="text-muted mt-1">{{ ev.detail }}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </Transition>
    </div>

    <template #footer>
      <div class="wizard-footer-error" :title="err || undefined">
        <span v-if="err" class="text-danger">{{ err }}</span>
      </div>
      <div class="wizard-footer-actions">
        <template v-if="step === 1">
          <button class="btn" @click="finishClose">取消</button>
          <button class="btn btn-primary" @click="goStep2">下一步：配额与订购</button>
        </template>
        <template v-else-if="step === 2">
          <button class="btn" :disabled="submitting" @click="step = 1">上一步</button>
          <button class="btn btn-primary" :disabled="!canCreate" @click="submitCreate">
            {{ submitting ? '提交中…' : '创建并开通' }}
          </button>
        </template>
        <template v-else>
          <button
            v-if="pollExhausted && !onboardingSettled && !resetAborted"
            class="btn btn-primary"
            :disabled="polling"
            @click="manualRefreshProgress"
          >
            {{ polling ? '刷新中…' : '刷新进度' }}
          </button>
          <button
            v-else
            class="btn btn-primary"
            :disabled="!resetAborted && !onboardingSettled"
            @click="finishClose"
          >
            {{ resetAborted || onboardingSettled ? '完成' : '开通中…' }}
          </button>
        </template>
      </div>
    </template>
  </Modal>
</template>

<style scoped>
.stepper {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 14px;
  background: var(--bg-subtle);
  border: 1px solid var(--border);
  border-radius: 8px;
  flex-shrink: 0;
}
.step-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text-muted);
  font-weight: 500;
  white-space: nowrap;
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

.wizard-stage {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.wizard-step-pane {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.wizard-form-row {
  gap: 12px;
  margin-bottom: 8px;
  flex-shrink: 0;
}

.wizard-fg {
  margin-bottom: 0;
  gap: 4px;
}

.wizard-bdrs-card {
  background: var(--bg-subtle);
  padding: 10px 14px;
  margin-bottom: 10px;
  flex-shrink: 0;
}

.wizard-tier-reasons {
  margin-top: 8px;
  height: 54px;
  line-height: 18px;
  font-size: 12px;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  word-break: break-word;
}

.wizard-veto-section {
  margin-bottom: 10px;
  flex-shrink: 0;
}

.wizard-veto-grid {
  gap: 6px 8px;
}

.wizard-veto-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 12.5px;
  line-height: 1.35;
  cursor: pointer;
  background: #fff;
  transition: border-color var(--dur-fast) var(--ease-standard), background-color var(--dur-fast) var(--ease-standard);
}

.wizard-veto-item:hover {
  border-color: #93c5fd;
  background: #fbfdff;
}

.wizard-self-managed {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: var(--text-secondary);
  cursor: pointer;
  flex-shrink: 0;
}

/* Step 2 Compact Split */
.wizard-step2-top {
  flex-shrink: 0;
  margin-bottom: 4px;
}

.wizard-step2-split {
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.wizard-services-col {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.svc-grid {
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  overflow-y: auto;
  padding-right: 4px;
  align-content: start;
}

.svc-pick-card {
  width: 100%;
  text-align: left;
  font-family: inherit;
  color: inherit;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 9px;
  cursor: pointer;
  background: #fff;
  min-width: 0;
  transition: border-color var(--dur-fast) var(--ease-standard),
    background-color var(--dur-fast) var(--ease-standard),
    box-shadow var(--dur-fast) var(--ease-standard),
    transform var(--dur-fast) var(--ease-standard);
}

.svc-pick-card:focus-visible {
  outline: 2px solid var(--brand-blue);
  outline-offset: 1px;
}

.svc-pick-card:hover {
  border-color: #93c5fd;
  transform: translateY(-1px);
  box-shadow: 0 3px 10px rgba(15, 23, 42, 0.05);
}

.svc-pick-card:active {
  transform: translateY(0);
}

.svc-pick-card.selected {
  border-color: var(--brand-blue);
  background: var(--brand-blue-soft);
  box-shadow: inset 0 0 0 1px rgba(29, 78, 216, 0.14);
}

.wizard-diag-col {
  min-width: 0;
  min-height: 0;
  background: var(--bg-subtle);
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow-y: auto;
}

.wizard-calc-badge {
  font-size: 10.5px;
  padding: 1px 6px;
}

.wizard-diag-list,
.wizard-diag-placeholder {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex-shrink: 0;
}

.wizard-diag-item {
  min-height: 50px;
  padding: 5px 8px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 2px;
}

.wizard-diag-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 12px;
  line-height: 18px;
  min-width: 0;
}

.wizard-diag-head > span:first-child {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.wizard-diag-val {
  font-size: 11.5px;
  line-height: 18px;
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
  word-break: break-word;
}

.skeleton-box {
  background: linear-gradient(90deg, #f1f5f9 25%, #e2e8f0 50%, #f1f5f9 75%);
  background-size: 200% 100%;
  animation: wizard-shimmer 1.4s infinite linear;
}

@keyframes wizard-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}

.wizard-diag-notes {
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--text-muted);
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex-shrink: 0;
}

.wizard-iso-box {
  border: 1px dashed var(--border-strong);
  border-radius: 6px;
  background: #fff;
  padding: 6px 8px;
  font-size: 11.5px;
  flex-shrink: 0;
}

.wizard-iso-summary {
  width: 100%;
  border: none;
  background: transparent;
  padding: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--text-secondary);
  font-weight: 500;
  font-size: 11.5px;
  cursor: pointer;
}

.wizard-iso-toggle {
  flex-shrink: 0;
  color: var(--brand-blue);
  font-weight: 600;
}

.wizard-iso-grid {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr);
  gap: 3px 8px;
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px dashed var(--border);
  font-size: 11.5px;
}

/* Step 3 */
.wizard-step3-grid {
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.wizard-step3-col {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.wizard-step3-scroll {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  padding-right: 4px;
}

.wizard-footer-error {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 12.5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding-right: 12px;
}

.wizard-footer-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

@media (max-width: 920px) {
  .wizard-step2-split,
  .wizard-step3-grid {
    grid-template-columns: 1fr;
  }
}
</style>
