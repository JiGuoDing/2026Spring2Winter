<script setup lang="ts">
import { ref, watch } from 'vue'
import Drawer from './common/Drawer.vue'
import { apiFetch } from '../api'
import { platformBadgeClass } from '../utils'

const props = defineProps<{
  open: boolean
  identityKey: string
  audience: string
}>()

const emit = defineEmits<{
  close: []
}>()

const loading = ref(false)
const items = ref<any[]>([])
const mainPid = ref<number | null>(null)
const modeB = ref<any>(null)
const err = ref('')
let loadSeq = 0

async function load() {
  const seq = ++loadSeq
  loading.value = true
  err.value = ''
  const qs = props.audience === 'tenant' ? '?audience=portal' : props.audience === 'admin' ? '?audience=admin' : ''
  const res = await apiFetch(`/api/xray${qs}`)
  if (seq !== loadSeq || !props.open) return
  loading.value = false
  if (!res.ok) {
    items.value = []
    mainPid.value = null
    modeB.value = null
    err.value = res.data?.detail || '暂无法读取透视轨迹'
    return
  }
  items.value = res.data.items || []
  mainPid.value = res.data.main_pid
  modeB.value = res.data.mode_b
}

watch(() => [props.identityKey, props.audience], () => {
  loadSeq++
  items.value = []
  mainPid.value = null
  modeB.value = null
  err.value = ''
  loading.value = false
  if (props.open) load()
})

watch(() => props.open, (v) => {
  if (v) {
    items.value = []
    err.value = ''
    load()
  } else {
    loadSeq++
    loading.value = false
    items.value = []
    mainPid.value = null
    modeB.value = null
    err.value = ''
  }
})
</script>

<template>
  <Drawer :open="open" title="请求追踪" width="600px" @close="emit('close')">
    <div class="flex justify-between items-center mb-2">
      <div class="text-muted">
        主服务 PID：<span class="mono fw-600">{{ mainPid ?? '-' }}</span>
        <span v-if="modeB?.running" style="margin-left: 12px">
          计算进程：<span class="badge badge-mode-b mono">{{ modeB.worker_pid ? `PID ${modeB.worker_pid}` : (modeB.occupied_by_other ? '其他单位使用中' : '运行中（当前身份无复算查看权限）') }}</span>
        </span>
      </div>
      <button class="btn btn-sm" :disabled="loading" @click="load">刷新</button>
    </div>
    <div class="text-muted mb-3" style="font-size: 12px">
      原型运行底座：FastAPI + PostgreSQL 16.4（生产方案对应 APISIX 3.17 与国产数据库及中间件）
    </div>

    <div v-if="err" class="banner banner-warning">{{ err }}</div>
    <div v-else-if="!items.length" class="empty-state">暂无请求轨迹，请先执行一次页面浏览或接口操作。</div>

    <div v-else class="flex-col gap-3">
      <div
        v-for="it in items"
        :key="it.request_id + it.path"
        style="border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; background: var(--bg-subtle)"
      >
        <div class="flex justify-between items-center mb-2 wrap gap-2">
          <div class="flex items-center gap-2" style="min-width: 0">
            <span class="badge" :class="it.status >= 400 ? 'badge-danger' : 'badge-success'">{{ it.status }}</span>
            <span class="mono fw-600" style="font-size: 12.5px; overflow-wrap: anywhere">{{ it.method }} {{ it.path }}</span>
          </div>
          <span class="mono text-muted">{{ it.tenant_id }}</span>
        </div>
        <div class="kv-grid" style="grid-template-columns: 92px 1fr; font-size: 12.5px; gap: 4px 10px">
          <span class="kv-key">操作身份</span>
          <span class="kv-val">{{ it.actor }}（{{ it.role }}）</span>
          <span class="kv-key">交付模式</span>
          <span class="kv-val">{{ it.delivery_mode }} · PID {{ it.service_pid }}</span>
          <template v-if="it.provider_platform">
            <span class="kv-key">提供平台</span>
            <span class="kv-val"><span class="badge" :class="platformBadgeClass(it.provider_platform)" style="font-size: 11px">{{ it.provider_platform }}</span></span>
          </template>
          <span class="kv-key">请求 ID</span>
          <span class="kv-val mono">{{ it.request_id }}</span>
          <span class="kv-key">网关核验</span>
          <span class="kv-val">{{ it.gateway_check }}</span>
          <span class="kv-key">数据隔离层</span>
          <span class="kv-val">{{ it.db_layer }}</span>
          <span class="kv-key">关联审计记录</span>
          <span class="kv-val mono">{{ it.audit_ref }}</span>
        </div>
        <div v-if="it.notes?.length" class="mt-2 text-muted" style="font-size: 12px">
          {{ it.notes.join('；') }}
        </div>
      </div>
    </div>
  </Drawer>
</template>
