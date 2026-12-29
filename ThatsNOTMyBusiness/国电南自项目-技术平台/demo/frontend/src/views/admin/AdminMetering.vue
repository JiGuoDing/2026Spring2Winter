<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'
import StatCard from '../../components/common/StatCard.vue'
import ProgressBar from '../../components/common/ProgressBar.vue'
import { apiFetch } from '../../api'

const loading = ref(true)
const err = ref('')
const report = ref<any>(null)
const expandedTenantId = ref<string | null>(null)
let loadSeq = 0

async function load() {
  const seq = ++loadSeq
  loading.value = true
  err.value = ''
  const res = await apiFetch('/admin/api/metering')
  if (seq !== loadSeq) return
  loading.value = false
  if (!res.ok) {
    err.value = report.value ? '刷新失败，当前显示上次成功加载的数据' : (res.data?.detail || '加载用量与成本报表失败')
    return
  }
  report.value = res.data
  if (expandedTenantId.value && !(res.data?.items || []).some((it: any) => it.tenant_id === expandedTenantId.value)) {
    expandedTenantId.value = null
  }
}

async function toggleTenant(tid: string) {
  if (expandedTenantId.value === tid) {
    const panel = document.getElementById(`metering-detail-${tid}`)
    const shouldRefocus = Boolean(panel && panel.contains(document.activeElement))
    expandedTenantId.value = null
    if (shouldRefocus) {
      await nextTick()
      document.getElementById(`metering-toggle-${tid}`)?.focus()
    }
  } else {
    expandedTenantId.value = tid
  }
}

function fmtMoney(v: unknown): string {
  const n = Number(v ?? 0)
  return Number.isFinite(n) ? n.toFixed(2) : '0.00'
}

onMounted(load)
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">用量与成本</h1>
      <button class="btn" :disabled="loading" @click="load">刷新</button>
    </div>

    <div v-if="err" class="banner" :class="report ? 'banner-warning' : 'banner-danger'">{{ err }}</div>
    <div v-if="loading && !report" class="card empty-state">正在计算用量与成本报表…</div>

    <template v-else-if="report">
      <div class="banner banner-info">
        <div>
          <strong>计算说明：</strong>{{ report.formula }}。{{ report.mode }}。
        </div>
      </div>

      <div class="grid-3 mb-4">
        <StatCard label="预估总成本" :value="`¥${report.grand_total_demo.toLocaleString()}`" tone="primary" />
        <StatCard label="统计二级租户数" :value="report.items.length" />
        <StatCard label="累计接口调用" :value="report.items.reduce((a: number, b: any) => a + b.total_api_calls, 0)" tone="success" />
      </div>

      <div class="card mb-4">
        <div class="card-header">
          <h2 class="card-title">各单位成本占比</h2>
        </div>
        <div class="flex-col">
          <div v-for="it in report.items" :key="it.tenant_id" class="expand-block">
            <div class="expand-row-click" style="cursor: pointer" @click="toggleTenant(it.tenant_id)">
              <div class="expand-row-head">
                <button
                  :id="`metering-toggle-${it.tenant_id}`"
                  type="button"
                  class="expand-toggle"
                  :aria-expanded="expandedTenantId === it.tenant_id"
                  :aria-controls="expandedTenantId === it.tenant_id ? `metering-detail-${it.tenant_id}` : undefined"
                  @click.stop="toggleTenant(it.tenant_id)"
                >
                  <span
                    class="expand-chevron"
                    :class="{ open: expandedTenantId === it.tenant_id }"
                    aria-hidden="true"
                  >
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="9 18 15 12 9 6" /></svg>
                  </span>
                  <span class="expand-title">{{ it.tenant_name }}（<span class="mono" style="font-weight: 500; font-size: 12px">{{ it.cost_center }}</span> · {{ it.isolation_tier }}）</span>
                </button>
                <span class="mono fw-600" style="font-size: 12.5px; white-space: nowrap; flex-shrink: 0">¥{{ fmtMoney(it.showback_amount) }}（{{ it.share_pct }}%）</span>
              </div>
              <ProgressBar
                :value="it.share_pct"
                :max="100"
                :height="10"
              />
            </div>
            <div
              :id="`metering-detail-${it.tenant_id}`"
              class="collapse-shell"
              :class="{ 'is-open': expandedTenantId === it.tenant_id }"
              :inert="expandedTenantId !== it.tenant_id || undefined"
              role="region"
              :aria-label="`${it.tenant_name}费用构成`"
            >
              <div class="collapse-inner">
                <div class="expand-panel">
                  <div class="expand-breakdown-row">
                    <span class="expand-breakdown-label">
                      CPU 折算 · <span class="mono">{{ it.billed_cpu_max }} 核 × {{ report.unit_prices?.cpu_core ?? 120 }} 元/核</span>
                    </span>
                    <span class="mono">¥{{ fmtMoney(it.cpu_cost) }}</span>
                  </div>
                  <div class="expand-breakdown-row">
                    <span class="expand-breakdown-label">
                      接口调用 · <span class="mono">{{ it.total_api_calls }} 次 ÷ 100 × {{ report.unit_prices?.api_per_100 ?? 1.5 }} 元</span>
                    </span>
                    <span class="mono">¥{{ fmtMoney(it.api_cost) }}</span>
                  </div>
                  <div class="expand-breakdown-row">
                    <span class="expand-breakdown-label">
                      独占实例时长 · <span class="mono">{{ it.total_mode_b_seconds }} 秒 ÷ 60 × {{ report.unit_prices?.mode_b_per_minute ?? 0.8 }} 元</span>
                    </span>
                    <span class="mono">¥{{ fmtMoney(it.mode_b_cost) }}</span>
                  </div>
                  <div class="expand-breakdown-row total">
                    <span class="expand-breakdown-label">预估成本合计</span>
                    <span class="mono">¥{{ fmtMoney(it.showback_amount) }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h2 class="card-title">各单位用量明细</h2>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>二级租户</th>
                <th>成本中心</th>
                <th>档位</th>
                <th class="numeric">核定上限</th>
                <th class="numeric">申请量</th>
                <th class="numeric">CPU 用量（样例）</th>
                <th class="numeric">CPU 折算量（核）</th>
                <th class="numeric">请求上限</th>
                <th class="numeric">接口调用</th>
                <th class="numeric">独占实例运行时长</th>
                <th class="numeric">预估成本 / 占比</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="it in report.items" :key="it.tenant_id">
                <td>
                  <div class="fw-600">{{ it.tenant_name }}</div>
                  <div class="mono text-muted" style="font-size: 12px">{{ it.tenant_id }}</div>
                </td>
                <td class="mono">{{ it.cost_center }}</td>
                <td><span class="badge badge-tier">{{ it.isolation_tier }}</span></td>
                <td class="mono numeric">{{ it.cpu_limit }}</td>
                <td class="mono numeric">{{ it.cpu_request }}</td>
                <td class="mono numeric">{{ it.cpu_usage_sample }}</td>
                <td class="mono fw-600 numeric">{{ it.billed_cpu_max }}</td>
                <td class="mono numeric">{{ it.api_qps_limit }} 次/10秒</td>
                <td class="mono numeric">{{ it.total_api_calls }}</td>
                <td class="mono numeric">{{ it.total_mode_b_seconds }}s</td>
                <td class="mono fw-600 numeric">¥{{ it.showback_amount.toFixed(2) }} ({{ it.share_pct }}%)</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
