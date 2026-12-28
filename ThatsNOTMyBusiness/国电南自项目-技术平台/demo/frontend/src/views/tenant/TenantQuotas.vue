<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import StatCard from '../../components/common/StatCard.vue'
import ProgressBar from '../../components/common/ProgressBar.vue'
import Modal from '../../components/common/Modal.vue'
import QuotaAdjustModal from '../admin/QuotaAdjustModal.vue'
import { apiFetch } from '../../api'
import { fmtTime, reasonLabel, statusBadgeClass, statusLabel } from '../../utils'

const props = defineProps<{
  tenantId: string
  burstRunning: boolean
}>()

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
  setBurst: [running: boolean]
}>()

const loading = ref(true)
const data = ref<any>(null)
const hasMaint = ref(false)
const showAdjust = ref(false)
const showBurst = ref(false)
const burstOut = ref<any>(null)

async function load() {
  loading.value = true
  const [res, wsRes] = await Promise.all([
    apiFetch(`/t/${props.tenantId}/api/quota`),
    apiFetch(`/t/${props.tenantId}/api/workspace`)
  ])
  loading.value = false
  if (res.ok) data.value = res.data
  if (wsRes.ok) hasMaint.value = (wsRes.data.allowed_services || []).includes('svc-maint')
}

onMounted(load)
watch(() => props.tenantId, load)

async function runBurst() {
  if (props.burstRunning) return
  emit('setBurst', true)
  showBurst.value = true
  burstOut.value = { running: true, okCount: 0, limitCount: 0, codes: [] as number[] }
  const count = (data.value?.quota?.api_qps_limit || 20) + 6
  const tasks = Array.from({ length: count }, () => apiFetch(`/t/${props.tenantId}/api/mode-a/work-orders`))
  const results = await Promise.all(tasks)
  const okCount = results.filter((r) => r.status === 200).length
  const limitCount = results.filter((r) => r.status === 429).length
  burstOut.value = { running: false, total: count, okCount, limitCount, codes: results.map((r) => r.status) }
  emit('setBurst', false)
  await load()
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">配额与用量</h1>
      <div class="page-actions">
        <button class="btn" :disabled="loading" @click="load">刷新</button>
        <button class="btn" :disabled="burstRunning || !hasMaint" :title="hasMaint ? '' : '当前单位未开通或无权访问检修工单服务'" @click="runBurst">测试请求限流</button>
        <button v-if="data?.is_admin && data?.tenant?.level === 2" class="btn btn-primary" @click="showAdjust = true">
          申请配额调整
        </button>
      </div>
    </div>

    <div v-if="loading && !data" class="card empty-state">正在加载配额信息…</div>

    <template v-else-if="data?.quota">
      <div class="grid-4 mb-4">
        <StatCard label="核定 CPU 上限" :value="`${data.quota.cpu_limit} 核`" :sub="`模板：${data.quota.template_id || '自定义'} · v${data.quota.version}`" tone="primary" />
        <StatCard label="服务预占 CPU" :value="`${data.quota.reserved_cpu} 核`" sub="含已订购服务与必选服务" />
        <StatCard label="CPU 用量（样例）" :value="`${data.quota.cpu_usage_sample} 核`" tone="success" />
        <StatCard label="近 10 秒请求数" :value="`${data.quota.window_used} / ${data.quota.api_qps_limit}`" sub="单位：次/10秒" :tone="data.quota.window_used >= data.quota.api_qps_limit ? 'danger' : 'default'" />
      </div>

      <div class="card mb-4">
        <div class="card-header"><h2 class="card-title">配额使用情况</h2></div>
        <div class="flex-col gap-4">
          <ProgressBar
            :value="data.quota.reserved_cpu"
            :max="data.quota.cpu_limit"
            :height="10"
            label="已订购预占 CPU / 核定上限"
            :right-text="`${data.quota.reserved_cpu} / ${data.quota.cpu_limit} 核`"
          />
          <ProgressBar
            :value="data.quota.window_used"
            :max="data.quota.api_qps_limit"
            :height="10"
            label="近 10 秒请求数"
            :right-text="`${data.quota.window_used} / ${data.quota.api_qps_limit} 次/10秒`"
          />
        </div>
        <div v-if="data.pool" class="text-muted mt-3">
          绑定物理资源池：<strong>{{ data.pool.pool_name }}</strong>（<span class="mono">{{ data.pool.pool_id }}</span> · 安全上限 {{ data.pool.safe_cpu_limit }} 核）
        </div>
      </div>

      <div class="card">
        <div class="card-header"><h2 class="card-title">配额与档位变更历史</h2></div>
        <div v-if="!data.changes?.length" class="empty-state" style="padding: 18px">暂无配额调整申请记录。</div>
        <div v-else class="table-wrap">
          <table class="data-table">
            <thead><tr><th>变更单号</th><th>目标配额</th><th>处理方式 / 原因</th><th>运维单号</th><th>状态</th><th>提交时间</th></tr></thead>
            <tbody>
              <tr v-for="c in data.changes" :key="c.request_id">
                <td class="mono fw-600">{{ c.request_id }}</td>
                <td class="mono">{{ c.payload_json?.target_cpu_limit }} 核 / {{ c.payload_json?.target_window_limit }} 次/10秒</td>
                <td style="font-size: 12.5px">
                  <span class="badge" :class="c.decision_class === 'HEAVY' ? 'badge-warning' : 'badge-info'">
                    {{ c.decision_class === 'HEAVY' ? '需运维处理' : '自动处理' }}
                  </span>
                  <div v-if="c.reason_codes?.length" class="text-muted mt-1">{{ c.reason_codes.map(reasonLabel).join('；') }}</div>
                </td>
                <td class="mono text-muted">{{ c.ops_ticket_no || '-' }}</td>
                <td><span class="badge" :class="statusBadgeClass(c.status)">{{ statusLabel(c.status) }}</span></td>
                <td class="text-muted">{{ fmtTime(c.created_at) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <QuotaAdjustModal
        :open="showAdjust"
        mode="tenant"
        :tenant-id="tenantId"
        :tenant-name="data.tenant.tenant_name"
        :current-cpu="data.quota.cpu_limit"
        :current-win="data.quota.api_qps_limit"
        :current-tier="data.tenant.isolation_tier"
        @close="showAdjust = false"
        @submitted="load"
        @notify="(m, t) => emit('notify', m, t)"
      />
    </template>

    <Modal :open="showBurst" title="请求限流测试" size="md" @close="showBurst = false">
      <div v-if="burstOut?.running" class="empty-state" style="padding: 24px">正在并发发送超出请求上限的测试请求…</div>
      <div v-else-if="burstOut">
        <div class="banner" :class="burstOut.limitCount > 0 ? 'banner-success' : 'banner-warning'">
          本次共发送 {{ burstOut.total }} 次请求，<strong>{{ burstOut.okCount }}</strong> 次正常返回（HTTP 200），<strong>{{ burstOut.limitCount }}</strong> 次触发限流（HTTP 429）。
        </div>
        <p class="text-muted" style="margin-top: 0">
          测试范围：当前租户 <code>{{ tenantId }}</code>
        </p>
        <div class="code-box">状态码序列：{{ burstOut.codes.join(', ') }}</div>
      </div>
      <template #footer>
        <button class="btn btn-primary" @click="showBurst = false">关闭</button>
      </template>
    </Modal>
  </div>
</template>
