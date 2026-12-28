<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Modal from './common/Modal.vue'
import { apiFetch } from '../api'

const props = defineProps<{
  open: boolean
  me: any
  activeTenantId: string
  identityKey: string
  autoAction?: 'none' | 'rls'
}>()

const emit = defineEmits<{
  close: []
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
  resetDone: []
}>()

const busy = ref('')
const result = ref<any | null>(null)
const confirmReset = ref(false)
const modeARecheck = ref<{ loading: boolean; ok: boolean; status: number; count: number | null; detail: string } | null>(null)
let reqSeq = 0

const EXACT_AUDIENCE_DENIED_MESSAGES = new Set([
  '禁止使用业务门户令牌访问平台管理端',
  '禁止使用平台管理端令牌访问租户业务门户',
  '令牌受众不匹配（管理端与业务端令牌严格分离）'
])

const hasPortalSession = computed(() => Boolean(props.activeTenantId && props.me?.portal))
const hasSingleAudience = computed(() => Boolean(props.me?.portal) !== Boolean(props.me?.admin))

function clearState() {
  reqSeq++
  busy.value = ''
  result.value = null
  confirmReset.value = false
  modeARecheck.value = null
}

watch(() => props.identityKey, clearState)

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) {
      clearState()
      return
    }
    if (props.autoAction === 'rls' && props.activeTenantId && props.me?.portal) {
      runRlsSelfCheck()
    }
  }
)

async function copyRequestId(text: string) {
  if (!text) return
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text)
      emit('notify', `已复制请求 ID：${text}`, 'success')
      return
    }
  } catch {
    // Fallback below for non-HTTPS origins
  }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    if (ok) emit('notify', `已复制请求 ID：${text}`, 'success')
    else emit('notify', `请手动选中复制请求 ID：${text}`, 'warning')
  } catch {
    emit('notify', `请手动选中复制请求 ID：${text}`, 'warning')
  }
}

async function runCrossTenantProbe() {
  if (!hasPortalSession.value) return
  const tokenTid = props.me?.portal?.active_tenant || ''
  if (!tokenTid || tokenTid !== props.activeTenantId) {
    result.value = {
      kind: 'cross',
      title: '路径租户与当前凭证归属不一致，未完成核验',
      status: 0,
      ok: false,
      tone: 'warning',
      currentTid: tokenTid || '未知',
      targetTid: props.activeTenantId || '未知',
      detail: '可能因浏览器后退导致页面路径与当前会话令牌不一致，请刷新页面或重新切换身份后再探测。',
      requestId: '',
      body: { detail: 'path_token_mismatch' }
    }
    return
  }
  const seq = ++reqSeq
  const currentTid = tokenTid
  const target = currentTid === 'sd02ne0001' ? 'js01ne0001' : 'sd02ne0001'
  busy.value = 'cross'
  modeARecheck.value = null
  const res = await apiFetch(`/t/${target}/api/mode-a/work-orders`)
  if (seq !== reqSeq || !props.open) return
  busy.value = ''
  const rawDetail = res.data?.detail
  const expectedCrossDetail = `跨租户访问已拦截：请求路径属于 ${target}，当前令牌属于 ${currentTid}`
  const isCrossTenant403 = res.status === 403 && typeof rawDetail === 'string' && rawDetail === expectedCrossDetail
  const detail = typeof rawDetail === 'string' ? rawDetail : (rawDetail == null ? '' : String(rawDetail))
  const isAuth401 = res.status === 401
  result.value = {
    kind: 'cross',
    title: isCrossTenant403
      ? 'HTTP 403 · 跨租户拦截生效'
      : isAuth401
        ? 'HTTP 401 · 会话未登录或已失效，未完成跨租户核验'
        : `HTTP ${res.status} · 拒绝原因或来源租户未匹配，未确认为跨租户拦截`,
    status: res.status,
    ok: isCrossTenant403,
    tone: isCrossTenant403 ? 'success' : isAuth401 ? 'warning' : 'danger',
    currentTid,
    targetTid: target,
    detail,
    requestId: res.requestId || '',
    body: res.data
  }
}

async function runAdminAudienceProbe() {
  const seq = ++reqSeq
  if (!hasSingleAudience.value) {
    result.value = {
      kind: 'aud',
      title: '当前为双会话状态，未完成单向受众探测',
      status: 0,
      ok: false,
      tone: 'warning',
      directionLabel: '请先切换为单一管理端或单一业务端会话后再执行受众探测',
      detail: '避免双 Cookie 并存时误把其他拒绝原因判作受众隔离',
      requestId: '',
      body: { detail: '双会话状态未执行探测' }
    }
    return
  }
  const isPortalOnly = Boolean(props.me?.portal && !props.me?.admin)
  const targetPath = isPortalOnly ? '/admin/api/overview' : '/t/js01ne0001/api/workspace'
  const directionLabel = isPortalOnly
    ? '业务门户会话 → 尝试访问管理端 /admin/api/overview'
    : '管理端会话 → 尝试访问业务门户 /t/js01ne0001/api/workspace'
  busy.value = 'aud'
  modeARecheck.value = null
  const res = await apiFetch(targetPath)
  if (seq !== reqSeq || !props.open) return
  busy.value = ''
  const rawDetail = res.data?.detail
  const isAudienceDenied403 = res.status === 403 && typeof rawDetail === 'string' && EXACT_AUDIENCE_DENIED_MESSAGES.has(rawDetail)
  const detail = typeof rawDetail === 'string' ? rawDetail : (rawDetail == null ? '' : String(rawDetail))
  const isAuth401 = res.status === 401
  result.value = {
    kind: 'aud',
    title: isAudienceDenied403
      ? 'HTTP 403 · 跨门户受众拦截生效'
      : isAuth401
        ? 'HTTP 401 · 会话失效，未完成受众核验'
        : `HTTP ${res.status} · 未确认为受众拦截，请核查原因`,
    status: res.status,
    ok: isAudienceDenied403,
    tone: isAudienceDenied403 ? 'success' : isAuth401 ? 'warning' : 'danger',
    directionLabel,
    detail,
    requestId: res.requestId || '',
    body: res.data
  }
}

async function runRlsSelfCheck() {
  if (!hasPortalSession.value) return
  const seq = ++reqSeq
  const tid = props.activeTenantId
  busy.value = 'rls'
  modeARecheck.value = null
  const res = await apiFetch(`/t/${tid}/api/mode-a/rls-check`)
  if (seq !== reqSeq || !props.open) return
  busy.value = ''
  const body = res.data
  const tableRows = Array.isArray(body?.tables) ? body.tables : []
  const roleOk = Boolean(
    body?.role_info &&
    typeof body.role_info.name === 'string' &&
    body.role_info.name.trim().length > 0 &&
    typeof body.role_info.is_superuser === 'boolean' &&
    typeof body.role_info.bypass_rls === 'boolean'
  )
  const tableNames = new Set(tableRows.map((t: any) => t?.table))
  const tablesOk = Boolean(
    tableRows.length === 2 &&
    tableNames.has('work_orders') &&
    tableNames.has('equipment_assets') &&
    tableRows.every(
      (t: any) =>
        typeof t.label === 'string' &&
        typeof t.rls_enabled === 'boolean' &&
        typeof t.force_rls === 'boolean' &&
        typeof t.org_scope_match === 'boolean' &&
        Number.isFinite(t.expected) &&
        Number.isFinite(t.visible_with_context) &&
        Number.isFinite(t.visible_without_context)
    )
  )
  const evidencePassed = Boolean(
    roleOk &&
    tablesOk &&
    !body.role_info.is_superuser &&
    !body.role_info.bypass_rls &&
    tableRows.every(
      (t: any) =>
        t.rls_enabled &&
        t.force_rls &&
        t.org_scope_match &&
        t.expected > 0 &&
        t.visible_with_context === t.expected &&
        t.visible_without_context === 0
    )
  )
  const validShape = Boolean(
    res.ok &&
    body &&
    typeof body === 'object' &&
    typeof body.passed === 'boolean' &&
    roleOk &&
    tablesOk &&
    (body.passed === false || evidencePassed)
  )
  if (!validShape) {
    const isAuthBlocked = res.status === 401 || res.status === 403
    result.value = {
      kind: 'rls_unverified',
      title: isAuthBlocked ? `双表 FORCE RLS 自检未执行（HTTP ${res.status}）` : `双表 FORCE RLS 核验异常（HTTP ${res.status}）`,
      status: res.status,
      ok: false,
      unexecuted: isAuthBlocked,
      tone: isAuthBlocked ? 'warning' : 'danger',
      detail: String(body?.detail || '响应结构不完整或传输中断，无法确认行级隔离核验结果'),
      requestId: res.requestId || '',
      body
    }
    return
  }
  const insufficient = body.sample_status === 'insufficient'
  const passed = Boolean(body.passed)
  result.value = {
    kind: 'rls',
    title: `双表 FORCE RLS 实测（${tid}）`,
    status: res.status,
    ok: passed,
    insufficient,
    tone: passed ? 'success' : insufficient ? 'warning' : 'danger',
    requestId: res.requestId || '',
    body
  }
}

async function runModeBFaultInject() {
  if (!hasPortalSession.value) return
  const seq = ++reqSeq
  const tid = props.activeTenantId
  busy.value = 'fault'
  modeARecheck.value = null
  const res = await apiFetch(`/t/${tid}/api/mode-b/start`, {
    method: 'POST',
    body: JSON.stringify({ simulate_fail: true })
  })
  if (seq !== reqSeq || !props.open) return
  busy.value = ''
  const detail = String(res.data?.detail || '')
  const isConfirmedFault503 = res.status === 503 && detail.includes('已回收子进程')
  result.value = {
    kind: 'fault',
    title: isConfirmedFault503
      ? 'HTTP 503 · 模式 B 模拟故障已隔离并回收'
      : `HTTP ${res.status} · 未触发预期故障隔离`,
    status: res.status,
    ok: isConfirmedFault503,
    canRecheckModeA: isConfirmedFault503,
    boundSeq: seq,
    tone: isConfirmedFault503 ? 'warning' : 'danger',
    tid,
    detail,
    requestId: res.requestId || '',
    body: res.data
  }
}

async function recheckModeA() {
  if (!hasPortalSession.value || !result.value?.canRecheckModeA || result.value.boundSeq !== reqSeq) return
  const boundSeq = result.value.boundSeq
  const faultTid = result.value.tid
  const snapIdentity = props.identityKey
  modeARecheck.value = { loading: true, ok: false, status: 0, count: null, detail: '' }
  const res = await apiFetch(`/t/${faultTid}/api/mode-a/work-orders`)
  if (!props.open || boundSeq !== reqSeq || props.identityKey !== snapIdentity || props.activeTenantId !== faultTid) return
  if (res.status === 200 && res.ok && Array.isArray(res.data?.items)) {
    modeARecheck.value = { loading: false, ok: true, status: res.status, count: res.data.items.length, detail: '模式 A 共享工单查询正常，未受本次模式 B 故障影响' }
  } else if (res.ok) {
    modeARecheck.value = { loading: false, ok: false, status: res.status, count: null, detail: `返回状态 HTTP ${res.status} 或结构异常，未完成模式 A 隔离复核` }
  } else {
    modeARecheck.value = { loading: false, ok: false, status: res.status, count: null, detail: String(res.data?.detail || '复核请求未通过') }
  }
}

async function doReset() {
  const seq = ++reqSeq
  busy.value = 'reset'
  modeARecheck.value = null
  const res = await apiFetch('/api/demo/reset', { method: 'POST' })
  if (seq !== reqSeq || !props.open) return
  busy.value = ''
  confirmReset.value = false
  if (!res.ok) {
    emit('notify', res.data?.detail || '重置失败（需平台超级管理员权限）', 'error')
    return
  }
  result.value = {
    kind: 'reset',
    title: '基线重置完成（独立审计链完整保留）',
    status: 200,
    ok: true,
    tone: 'success',
    requestId: res.requestId || '',
    body: res.data
  }
  emit('notify', '演示业务数据已恢复为真实省份基线（审计库历史保留）', 'success')
  emit('resetDone')
}

const rlsTables = computed(() => {
  if (result.value?.kind !== 'rls') return []
  const b = result.value.body || {}
  if (Array.isArray(b.tables) && b.tables.length) return b.tables
  return [
    {
      table: 'work_orders',
      label: '检修工单',
      rls_enabled: Boolean(b.relrowsecurity),
      force_rls: Boolean(b.relforcerowsecurity),
      expected: b.expected_with_context,
      visible_with_context: b.visible_with_valid_context,
      visible_without_context: b.visible_without_context
    },
    {
      table: 'equipment_assets',
      label: '设备档案',
      rls_enabled: Boolean(b.relrowsecurity),
      force_rls: Boolean(b.relforcerowsecurity),
      expected: b.assets_expected_with_context,
      visible_with_context: b.assets_visible_with_context,
      visible_without_context: b.assets_visible_without_context
    }
  ]
})
</script>

<template>
  <Modal :open="open" title="演示工具" size="lg" @close="emit('close')">
    <div class="grid-2">
      <div class="card" style="padding: 14px 16px; display: flex; flex-direction: column">
        <div class="fw-600 mb-2">访问权限验证</div>
        <p class="text-muted" style="margin: 0 0 12px">
          跨租户或跨门户请求预期返回 HTTP 403。
        </p>
        <div class="flex gap-2 wrap" style="margin-top: auto">
          <button class="btn btn-sm" :disabled="!!busy || !hasPortalSession" @click="runCrossTenantProbe">验证跨租户访问限制</button>
          <button class="btn btn-sm" :disabled="!!busy || (!me?.admin && !me?.portal)" @click="runAdminAudienceProbe">验证门户访问限制</button>
        </div>
      </div>

      <div class="card" style="padding: 14px 16px; display: flex; flex-direction: column">
        <div class="fw-600 mb-2">数据隔离与故障模拟</div>
        <p class="text-muted" style="margin: 0 0 12px">
          验证工单表与设备表行级安全，或模拟复算实例启动失败。
        </p>
        <div class="banner banner-warning" style="padding: 7px 10px; font-size: 12px; margin-bottom: 10px">
          模拟启动失败将先停止本单位正在运行的复算实例（HTTP 503）。
        </div>
        <div class="flex gap-2 wrap" style="margin-top: auto">
          <button class="btn btn-sm" :disabled="!!busy || !hasPortalSession" @click="runRlsSelfCheck">验证数据隔离</button>
          <button class="btn btn-sm btn-danger" :disabled="!!busy || !hasPortalSession" @click="runModeBFaultInject">模拟复算启动失败</button>
        </div>
      </div>
    </div>
    <div v-if="!hasPortalSession" class="text-muted mt-2" style="font-size: 12px">
      请切换至业务身份后执行跨租户、数据隔离或故障验证。
    </div>

    <div class="card mt-3" style="padding: 14px 16px">
      <div class="flex justify-between items-center wrap gap-3">
        <div>
          <div class="fw-600">恢复初始演示数据</div>
          <div class="text-muted">仅重置 <code>tenant_platform_v2</code> 业务数据；审计历史与已登记编码永久保留。</div>
        </div>
        <template v-if="!confirmReset">
          <button class="btn btn-danger btn-sm" :disabled="!!busy || me?.admin?.role !== 'platform_super_admin'" @click="confirmReset = true">
            {{ me?.admin?.role === 'platform_super_admin' ? '重置演示数据' : '需平台超管身份' }}
          </button>
        </template>
        <template v-else>
          <div class="flex gap-2">
            <button class="btn btn-sm" @click="confirmReset = false">取消</button>
            <button class="btn btn-danger btn-sm" :disabled="!!busy" @click="doReset">确认重置</button>
          </div>
        </template>
      </div>
    </div>

    <!-- Structured Evidence Result Cards -->
    <div v-if="result" class="mt-4">
      <!-- P0-2 / P1-09: Unexecuted RLS Check Card -->
      <div v-if="result.kind === 'rls_unverified'" class="card" style="padding: 14px 16px; background: var(--bg-subtle)">
        <div class="flex items-center gap-2 mb-2">
          <span class="badge" :class="`badge-${result.tone}`">HTTP {{ result.status }}</span>
          <span class="fw-600" style="font-size: 13.5px">{{ result.title }}</span>
        </div>
        <div class="text-secondary" style="font-size: 13px">{{ result.detail }}</div>
        <div class="text-muted mt-1" style="font-size: 12px">
          {{ result.unexecuted ? '本次未执行数据库查询，未生成行级隔离结论。' : '请求异常或响应不完整，无法确认核验结果。' }}
        </div>
      </div>

      <!-- P0-2: Dual-table FORCE RLS Proof Card -->
      <div v-else-if="result.kind === 'rls'" class="card" style="padding: 14px 16px; background: var(--bg-subtle)">
        <div class="flex justify-between items-center wrap gap-2 mb-3">
          <div class="flex items-center gap-2">
            <span class="badge" :class="`badge-${result.tone}`">{{ result.ok ? '校验通过' : result.insufficient ? '证据不足' : '存在异常' }}</span>
            <span class="fw-600" style="font-size: 13.5px">{{ result.title }}</span>
            <span class="badge badge-info">【实测】</span>
          </div>
          <span class="text-muted" style="font-size: 12px">
            授权范围：{{ me?.portal?.all_orgs ? '全部授权场站' : '指定场站范围' }}
          </span>
        </div>

        <div class="table-wrap mb-2">
          <table class="data-table" style="font-size: 13px; background: #fff">
            <thead>
              <tr>
                <th>查询对象</th>
                <th>授权范围预期</th>
                <th>带上下文实际返回</th>
                <th>空上下文（显式空串）</th>
                <th>结论</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rlsTables" :key="row.table">
                <td class="fw-600">{{ row.label }}</td>
                <td class="mono">{{ row.expected ?? '-' }}</td>
                <td class="mono fw-600">{{ row.visible_with_context ?? '-' }}</td>
                <td class="mono fw-600">{{ row.visible_without_context ?? '-' }}</td>
                <td>
                  <span class="badge" :class="row.visible_with_context === row.expected && row.visible_without_context === 0 && row.force_rls && row.rls_enabled && row.expected > 0 && row.org_scope_match !== false ? 'badge-success' : row.expected === 0 ? 'badge-warning' : 'badge-danger'">
                    {{ row.visible_with_context === row.expected && row.visible_without_context === 0 && row.force_rls && row.rls_enabled && row.expected > 0 && row.org_scope_match !== false ? '一致' : row.expected === 0 ? '样本不足' : '异常' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="text-secondary" style="font-size: 12.5px; line-height: 1.55">
          {{ result.body?.conclusion }}
        </div>

        <details class="mt-2">
          <summary style="cursor: pointer; font-size: 12.5px; color: var(--text-muted)">查看技术详情（受限账号、SQL 与原始 JSON）</summary>
          <div class="text-muted mt-2" style="font-size: 12px">
            执行账号：<code class="mono">{{ result.body?.role_info?.name || '未知' }}</code> ·
            超级用户：{{ result.body?.role_info?.is_superuser ? '是' : '否' }} ·
            可绕过 RLS：{{ result.body?.role_info?.bypass_rls ? '是' : '否' }}
          </div>
          <div class="code-box mt-2">{{ JSON.stringify(result.body, null, 2) }}</div>
        </details>
      </div>

      <!-- P0-3: Cross-tenant 403 Proof Card -->
      <div v-else-if="result.kind === 'cross'" class="card" style="padding: 14px 16px; background: var(--bg-subtle)">
        <div class="flex justify-between items-center wrap gap-2 mb-3">
          <div class="flex items-center gap-2">
            <span class="badge" :class="`badge-${result.tone}`">HTTP {{ result.status }}</span>
            <span class="fw-600" style="font-size: 13.5px">{{ result.title }}</span>
            <span class="badge badge-info">【实测】</span>
          </div>
        </div>

        <div class="kv-grid" style="grid-template-columns: 112px 1fr; font-size: 13px; gap: 6px 12px">
          <span class="kv-key">当前凭证归属</span>
          <span class="kv-val mono">{{ result.currentTid }}</span>
          <span class="kv-key">尝试请求目标</span>
          <span class="kv-val mono">{{ result.targetTid }}</span>
          <span class="kv-key">网关处置结论</span>
          <span class="kv-val">{{ result.detail || '未返回原因' }}</span>
          <span class="kv-key">目标业务表</span>
          <span class="kv-val">{{ result.ok ? '未进入目标租户业务查询（先写审计再拒绝）' : '请按状态码核查' }}</span>
          <span class="kv-key">本次请求 ID</span>
          <span class="kv-val flex items-center gap-2 wrap">
            <code class="mono fw-600" style="user-select: all; padding: 2px 6px; background: #fff; border: 1px solid var(--border); border-radius: 4px">{{ result.requestId || '未获取' }}</code>
            <button v-if="result.requestId" class="btn btn-sm" @click="copyRequestId(result.requestId)">复制请求 ID</button>
          </span>
        </div>

        <details class="mt-2">
          <summary style="cursor: pointer; font-size: 12.5px; color: var(--text-muted)">查看原始 JSON</summary>
          <div class="code-box mt-2">{{ JSON.stringify(result.body, null, 2) }}</div>
        </details>
      </div>

      <!-- Mode B 503 Fault Isolation Card -->
      <div v-else-if="result.kind === 'fault'" class="card" style="padding: 14px 16px; background: var(--bg-subtle)">
        <div class="flex justify-between items-center wrap gap-2 mb-2">
          <div class="flex items-center gap-2">
            <span class="badge" :class="`badge-${result.tone}`">HTTP {{ result.status }}</span>
            <span class="fw-600" style="font-size: 13.5px">{{ result.title }}</span>
            <span class="badge badge-info">【实测】</span>
          </div>
          <button v-if="hasPortalSession && result.canRecheckModeA" class="btn btn-sm btn-primary" :disabled="modeARecheck?.loading" @click="recheckModeA">
            {{ modeARecheck?.loading ? '验证中…' : '验证工单服务' }}
          </button>
        </div>
        <div class="text-secondary" style="font-size: 13px; line-height: 1.55">{{ result.detail }}</div>
        <div v-if="modeARecheck && !modeARecheck.loading" class="banner mt-2" :class="modeARecheck.ok ? 'banner-success' : 'banner-danger'" style="margin-bottom: 0">
          HTTP {{ modeARecheck.status }}：{{ modeARecheck.detail }}
          <span v-if="modeARecheck.count !== null">（实测返回 {{ modeARecheck.count }} 张工单）</span>
        </div>
        <details class="mt-2">
          <summary style="cursor: pointer; font-size: 12.5px; color: var(--text-muted)">查看原始 JSON</summary>
          <div class="code-box mt-2">{{ JSON.stringify(result.body, null, 2) }}</div>
        </details>
      </div>

      <!-- Audience / Reset Card -->
      <div v-else>
        <div class="flex items-center gap-2 mb-2">
          <span class="badge" :class="`badge-${result.tone}`">HTTP {{ result.status }}</span>
          <span class="fw-600" style="font-size: 13px">{{ result.title }}</span>
        </div>
        <div v-if="result.directionLabel" class="text-muted mb-2" style="font-size: 12.5px">{{ result.directionLabel }}</div>
        <div class="code-box">{{ JSON.stringify(result.body, null, 2) }}</div>
      </div>
    </div>

    <template #footer>
      <button class="btn" @click="emit('close')">关闭</button>
    </template>
  </Modal>
</template>
