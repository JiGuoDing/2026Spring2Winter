<script setup lang="ts">
import { onMounted, ref } from 'vue'
import Drawer from '../../components/common/Drawer.vue'
import Modal from '../../components/common/Modal.vue'
import { apiFetch } from '../../api'
import { fmtTime, shortHash, statusBadgeClass } from '../../utils'

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const props = defineProps<{
  burstRunning: boolean
}>()

const scope = ref<'all' | 'current' | 'historical' | 'platform'>('all')
const requestIdQuery = ref('')
const appliedRequestId = ref('')
const auditErr = ref('')
const events = ref<any[]>([])
const loading = ref(true)
const activeEvent = ref<any | null>(null)
let auditSeq = 0
let verifySeq = 0

const verifyResult = ref<any>(null)
const permProbe = ref<any>(null)
const busy = ref('')

const showBurstModal = ref(false)
const burstResults = ref<any>(null)

async function loadAudit() {
  const seq = ++auditSeq
  const reqId = requestIdQuery.value.trim()
  loading.value = true
  auditErr.value = ''
  events.value = []
  activeEvent.value = null
  appliedRequestId.value = ''
  const qs = new URLSearchParams({ scope: scope.value, limit: '100' })
  if (reqId) qs.set('request_id', reqId)
  const res = await apiFetch(`/admin/api/audit?${qs.toString()}`)
  if (seq !== auditSeq) return
  loading.value = false
  if (!res.ok) {
    auditErr.value = res.data?.detail || `审计记录查询失败（HTTP ${res.status}）`
    return
  }
  const rows: any[] = res.data.items || []
  if (reqId && rows.some((r) => r.request_id !== reqId)) {
    auditErr.value = '返回记录的请求 ID 与查询条件不一致，已拒绝展示'
    return
  }
  events.value = rows
  appliedRequestId.value = reqId
}

function clearRequestIdSearch() {
  requestIdQuery.value = ''
  appliedRequestId.value = ''
  auditErr.value = ''
  loadAudit()
}

onMounted(loadAudit)

async function runVerify(tamper: boolean) {
  const seq = ++verifySeq
  busy.value = tamper ? 'tamper' : 'verify'
  verifyResult.value = null
  const res = await apiFetch(`/admin/api/audit/verify?tamper_simulation=${tamper}`, { method: 'POST' })
  if (seq !== verifySeq) return
  busy.value = ''
  if (!res.ok) {
    emit('notify', res.data?.detail || `审计链校验失败（HTTP ${res.status}）`, 'error')
    return
  }
  verifyResult.value = res.data
  if (res.data.valid === true) emit('notify', `哈希链完整：已核验 ${res.data.checked_events} 条事件（${res.data.chains} 条分链）`, 'success')
  else if (res.data.valid === false) {
    const suffix = res.data.tamper_simulation ? '（仅内存模拟，未改动真实库）' : '（真实审计链存在异常，请立即排查）'
    emit('notify', `检测到篡改告警：${res.data.failures?.length} 处异常${suffix}`, res.data.tamper_simulation ? 'warning' : 'error')
  }
}

async function runPermProbe() {
  busy.value = 'perm'
  const res = await apiFetch('/admin/api/audit/permission-probe')
  busy.value = ''
  if (res.ok) permProbe.value = res.data
}

function openBurstGuide() {
  burstResults.value = null
  showBurstModal.value = true
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">审计日志</h1>
      <div class="page-actions">
        <button class="btn" :disabled="!!busy" @click="runPermProbe">检查审计库权限</button>
        <button class="btn btn-primary" :disabled="!!busy" @click="runVerify(false)">校验全部审计链</button>
        <button class="btn btn-danger" :disabled="!!busy" @click="runVerify(true)">模拟篡改审计记录</button>
        <button class="btn" @click="openBurstGuide">限流验证说明</button>
      </div>
    </div>

    <div v-if="verifyResult" class="banner" :class="verifyResult.valid === true ? 'banner-success' : verifyResult.valid === false ? 'banner-danger' : 'banner-warning'">
      <div style="width: 100%">
        <div class="fw-600">
          <template v-if="verifyResult.valid === true">审计链校验通过，未发现记录异常</template>
          <template v-else-if="verifyResult.valid === false">
            校验告警：发现 {{ verifyResult.failures.length }} 处哈希不匹配{{ verifyResult.tamper_simulation ? '（内存副本模拟篡改，真实库未变动）' : '' }}
          </template>
          <template v-else>{{ verifyResult.message || '无可验证事件' }}</template>
        </div>
        <div style="font-size: 12.5px; margin-top: 3px">
          核验条数：{{ verifyResult.checked_events }} · 分链数：{{ verifyResult.chains }} · 时间：{{ fmtTime(verifyResult.verified_at) }}
        </div>
        <div v-if="verifyResult.failures?.length" class="mono mt-2" style="font-size: 12px">
          异常定位：{{ verifyResult.failures[0].tenant_id }} #{{ verifyResult.failures[0].seq_no }} — {{ verifyResult.failures[0].reason }}
          （存证 {{ verifyResult.failures[0].stored_hash }} ≠ 重算 {{ verifyResult.failures[0].recalc_hash }}）
        </div>
      </div>
    </div>

    <div v-if="permProbe" class="card mb-4">
      <div class="card-header">
        <h2 class="card-title">审计写入账号权限检查</h2>
        <span class="card-desc">UPDATE、DELETE 试执行，TRUNCATE 仅查权限</span>
      </div>
      <div class="grid-3">
        <div style="padding: 12px; border: 1px solid var(--border); border-radius: 8px">
          <div class="flex justify-between items-center mb-1">
            <span class="fw-600">UPDATE</span>
            <span class="badge" :class="permProbe.update?.blocked ? 'badge-success' : 'badge-danger'">
              {{ permProbe.update?.blocked ? '已拦截' : '风险' }}
            </span>
          </div>
          <div class="mono text-muted" style="font-size: 12px">SQLSTATE: {{ permProbe.update?.sqlstate }}</div>
          <div class="text-muted" style="font-size: 12px">{{ permProbe.update?.error }}</div>
        </div>
        <div style="padding: 12px; border: 1px solid var(--border); border-radius: 8px">
          <div class="flex justify-between items-center mb-1">
            <span class="fw-600">DELETE</span>
            <span class="badge" :class="permProbe.delete?.blocked ? 'badge-success' : 'badge-danger'">
              {{ permProbe.delete?.blocked ? '已拦截' : '风险' }}
            </span>
          </div>
          <div class="mono text-muted" style="font-size: 12px">SQLSTATE: {{ permProbe.delete?.sqlstate }}</div>
          <div class="text-muted" style="font-size: 12px">{{ permProbe.delete?.error }}</div>
        </div>
        <div style="padding: 12px; border: 1px solid var(--border); border-radius: 8px">
          <div class="flex justify-between items-center mb-1">
            <span class="fw-600">TRUNCATE</span>
            <span class="badge" :class="permProbe.truncate?.blocked ? 'badge-success' : 'badge-danger'">
              {{ permProbe.truncate?.blocked ? '无权限' : '风险' }}
            </span>
          </div>
          <div class="mono text-muted" style="font-size: 12px">{{ permProbe.truncate?.error }}</div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="filter-bar audit-filter" style="flex-wrap: wrap">
        <div class="sub-tabs">
          <button class="sub-tab" :class="{ active: scope === 'all' }" @click="scope = 'all'; loadAudit()">全部记录</button>
          <button class="sub-tab" :class="{ active: scope === 'current' }" @click="scope = 'current'; loadAudit()">当前租户</button>
          <button class="sub-tab" :class="{ active: scope === 'historical' }" @click="scope = 'historical'; loadAudit()">历史归档</button>
          <button class="sub-tab" :class="{ active: scope === 'platform' }" @click="scope = 'platform'; loadAudit()">平台事件</button>
        </div>
        <form class="flex items-center gap-2" style="margin-left: auto; min-width: 0; flex-wrap: wrap" @submit.prevent="loadAudit">
          <input
            v-model="requestIdQuery"
            class="input mono"
            style="width: 205px; font-size: 12.5px"
            placeholder="输入请求 ID"
          />
          <button type="submit" class="btn btn-sm btn-primary" :disabled="loading">查询</button>
          <button v-if="requestIdQuery || appliedRequestId" type="button" class="btn btn-sm" @click="clearRequestIdSearch">清空</button>
          <button type="button" class="btn btn-sm" :disabled="loading" @click="loadAudit">刷新日志</button>
        </form>
      </div>

      <div v-if="auditErr" class="banner banner-danger" style="margin-bottom: 12px">{{ auditErr }}</div>
      <div v-else-if="appliedRequestId" class="banner" :class="events.length ? 'banner-success' : 'banner-warning'" style="margin-bottom: 12px">
        <div v-if="events.length" class="flex justify-between items-center wrap gap-2" style="width: 100%">
          <div style="font-size: 13px">
            <strong>找到 {{ events.length }} 条审计记录：</strong>
            请求 ID <code class="mono">{{ appliedRequestId }}</code> ·
            首条：{{ events[0].actor_name }} · <code class="mono">{{ events[0].action }}</code> ·
            链 <code class="mono">{{ events[0].tenant_id }} #{{ events[0].seq_no }}</code>
          </div>
          <button class="btn btn-sm" @click="activeEvent = events[0]">查看详情</button>
        </div>
        <div v-else style="font-size: 13px">
          未在当前筛选范围（{{ scope === 'all' ? '全部记录' : scope }}）内找到请求 ID <code class="mono">{{ appliedRequestId }}</code> 对应的审计记录；可切换「全部记录」重试。
        </div>
      </div>

      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>序号</th>
              <th>租户链</th>
              <th>操作人</th>
              <th>动作 / 目标</th>
              <th>结果</th>
              <th>事件哈希</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="ev in events" :key="ev.event_id" style="cursor: pointer" @click="activeEvent = ev">
              <td class="mono">#{{ ev.seq_no }}</td>
              <td class="mono">{{ ev.tenant_id }}</td>
              <td>{{ ev.actor_name }}</td>
              <td>
                <div class="fw-600" style="font-size: 13px">{{ ev.action }}</div>
                <div class="text-muted mono" style="font-size: 11.5px">{{ ev.target }}</div>
              </td>
              <td><span class="badge" :class="statusBadgeClass(ev.outcome)">{{ ev.outcome }}</span></td>
              <td class="mono text-muted">{{ shortHash(ev.event_hash, 12) }}</td>
              <td class="text-muted">{{ fmtTime(ev.created_at) }}</td>
            </tr>
            <tr v-if="!events.length && !loading">
              <td colspan="7" class="empty-state">当前筛选范围暂无审计事件。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <Drawer
      :open="!!activeEvent"
      title="审计记录详情"
      :subtitle="activeEvent ? `链 ${activeEvent.tenant_id} · #${activeEvent.seq_no}` : ''"
      width="560px"
      @close="activeEvent = null"
    >
      <template v-if="activeEvent">
        <div class="kv-grid mb-4">
          <span class="kv-key">租户链</span><span class="kv-val mono">{{ activeEvent.tenant_id }}</span>
          <span class="kv-key">链内序号</span><span class="kv-val mono">#{{ activeEvent.seq_no }}</span>
          <span class="kv-key">操作人</span><span class="kv-val">{{ activeEvent.actor_name }}（{{ activeEvent.actor_id }}）</span>
          <span class="kv-key">动作</span><span class="kv-val mono">{{ activeEvent.action }}</span>
          <span class="kv-key">目标对象</span><span class="kv-val mono">{{ activeEvent.target }}</span>
          <span class="kv-key">执行结果</span><span class="kv-val"><span class="badge" :class="statusBadgeClass(activeEvent.outcome)">{{ activeEvent.outcome }}</span></span>
          <span class="kv-key">请求 ID</span><span class="kv-val mono">{{ activeEvent.request_id }}</span>
          <span class="kv-key">时间戳</span><span class="kv-val mono">{{ fmtTime(activeEvent.created_at) }}</span>
          <span class="kv-key">前序哈希</span><span class="kv-val mono" style="font-size: 12px">{{ activeEvent.prev_hash }}</span>
          <span class="kv-key">当前哈希</span><span class="kv-val mono" style="font-size: 12px">{{ activeEvent.event_hash }}</span>
        </div>
        <div class="card" style="background: var(--bg-subtle); padding: 14px 16px">
          <div class="fw-600 mb-2">事件明细</div>
          <p style="margin: 0; font-size: 13.5px; line-height: 1.65">{{ activeEvent.detail }}</p>
        </div>
      </template>
    </Drawer>

    <Modal :open="showBurstModal" title="租户限流验证说明" size="md" @close="showBurstModal = false">
      <p style="margin-top: 0; line-height: 1.65">
        管理门户与业务门户使用独立登录凭证，管理端不可直接调用业务接口。如需验证 <strong>HTTP 429</strong> 限流效果，可选用以下方式：
      </p>
      <ul style="line-height: 1.8; padding-left: 20px; margin-bottom: 12px">
        <li>切换至管理员B，进入江苏新能源板块，在「配额与用量」中执行限流测试。</li>
      </ul>
      <div class="banner banner-info" style="margin-bottom: 0">
        当前测试状态：{{ props.burstRunning ? '执行中' : '空闲' }}。
      </div>
      <template #footer>
        <button class="btn btn-primary" @click="showBurstModal = false">知道了</button>
      </template>
    </Modal>
  </div>
</template>

<style scoped>
.audit-filter .input,
.audit-filter .btn {
  height: 32px;
}
.audit-filter .sub-tabs {
  height: 32px;
  padding: 2px;
  align-items: center;
}
.audit-filter .sub-tab {
  height: 28px;
  padding: 0 12px;
  display: inline-flex;
  align-items: center;
}
</style>
