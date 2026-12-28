<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import Drawer from '../../components/common/Drawer.vue'
import { apiFetch } from '../../api'
import { modeLabel, platformBadgeClass, PROVIDER_PLATFORM_ORDER } from '../../utils'

const props = defineProps<{
  initialProvider?: string
}>()

const emit = defineEmits<{
  changeProvider: [provider: string]
}>()

const loading = ref(true)
const items = ref<any[]>([])
const filterMode = ref('all')
const filterProvider = ref(props.initialProvider || 'all')
const activeItem = ref<any | null>(null)

watch(() => props.initialProvider, (val) => {
  filterProvider.value = val || 'all'
})

function selectProvider(p: string) {
  filterProvider.value = p
  emit('changeProvider', p)
}

async function load() {
  loading.value = true
  const res = await apiFetch('/admin/api/catalog')
  loading.value = false
  if (res.ok) items.value = res.data.items || []
}

onMounted(load)

function countByProvider(p: string): number {
  return items.value.filter((i) => (i.provider_platform || '技术平台') === p).length
}

const filtered = computed(() => {
  return items.value.filter((i) => {
    const okMode = filterMode.value === 'all' || i.default_mode === filterMode.value
    const okProv = filterProvider.value === 'all' || (i.provider_platform || '技术平台') === filterProvider.value
    return okMode && okProv
  })
})

function nameOf(sid: string): string {
  return items.value.find((x) => x.service_id === sid)?.service_name || sid
}

function shortMode(m: string): string {
  if (m === 'A') return '模式 A'
  if (m === 'B') return '模式 B'
  if (m === 'C') return '模式 C'
  return m
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">服务目录</h1>
      <div class="sub-tabs">
        <button class="sub-tab" :class="{ active: filterMode === 'all' }" @click="filterMode = 'all'">全部 ({{ items.length }})</button>
        <button class="sub-tab" :class="{ active: filterMode === 'A' }" @click="filterMode = 'A'">模式 A · 共享</button>
        <button class="sub-tab" :class="{ active: filterMode === 'B' }" @click="filterMode = 'B'">模式 B · 独占</button>
        <button class="sub-tab" :class="{ active: filterMode === 'C' }" @click="filterMode = 'C'">模式 C · 外部</button>
      </div>
    </div>

    <div class="flex items-center gap-2 wrap mb-4">
      <span class="text-muted" style="font-size: 12.5px">提供平台：</span>
      <button class="btn btn-sm" :class="filterProvider === 'all' ? 'btn-primary' : ''" @click="selectProvider('all')">
        全部 ({{ items.length }})
      </button>
      <button
        v-for="p in PROVIDER_PLATFORM_ORDER"
        :key="p"
        class="btn btn-sm"
        :class="filterProvider === p ? 'btn-primary' : ''"
        @click="selectProvider(p)"
      >
        {{ p }} ({{ countByProvider(p) }})
      </button>
    </div>

    <div v-if="loading && !items.length" class="card empty-state">正在加载服务目录…</div>
    <div v-else-if="!filtered.length" class="card empty-state">当前筛选条件下无匹配服务。</div>

    <div v-else class="grid-3">
      <div
        v-for="s in filtered"
        :key="s.service_id"
        class="card"
        style="cursor: pointer; display: flex; flex-direction: column; justify-content: space-between"
        @click="activeItem = s"
      >
        <div>
          <div class="catalog-card-head mb-2">
            <div class="catalog-card-name">
              <div class="fw-700" style="font-size: 15px">{{ s.service_name }}</div>
              <div class="mono text-muted" style="font-size: 12px">{{ s.service_id }}</div>
            </div>
            <span class="badge" :class="`badge-mode-${s.default_mode.toLowerCase()}`">{{ shortMode(s.default_mode) }}</span>
          </div>
          <p class="text-secondary" style="font-size: 13px; margin: 8px 0 12px; min-height: 40px">{{ s.description }}</p>
        </div>

        <div style="margin-top: auto">
          <div class="flex items-center gap-2 wrap mb-2">
            <span class="badge" :class="platformBadgeClass(s.provider_platform)" style="font-weight: 500">{{ s.provider_platform || '技术平台' }}</span>
            <span class="meta-label">最低 {{ s.min_isolation_tier }}</span>
            <span v-if="s.is_mandatory" class="meta-label">· 默认必选</span>
            <span v-if="s.provision_class === 'heavy_dedicated'" class="badge badge-warning" style="font-weight: 500">需运维准备资源</span>
          </div>
          <div class="flex justify-between items-center text-muted" style="font-size: 12.5px; border-top: 1px solid var(--border); padding-top: 10px">
            <span>预占 <strong class="mono">{{ s.cpu_footprint }}</strong> 核</span>
            <span>{{ s.dependencies?.length ? `依赖 ${s.dependencies.length} 项` : '无前置依赖' }}</span>
          </div>
        </div>
      </div>
    </div>

    <Drawer
      :open="!!activeItem"
      :title="activeItem?.service_name || '服务详情'"
      :subtitle="activeItem?.service_id"
      width="540px"
      @close="activeItem = null"
    >
      <template v-if="activeItem">
        <div class="kv-grid mb-4">
          <span class="kv-key">提供平台</span>
          <span class="kv-val"><span class="badge" :class="platformBadgeClass(activeItem.provider_platform)">{{ activeItem.provider_platform || '技术平台' }}</span></span>
          <span class="kv-key">交付模式</span>
          <span class="kv-val"><span class="badge" :class="`badge-mode-${activeItem.default_mode.toLowerCase()}`">{{ modeLabel(activeItem.default_mode) }}</span></span>
          <span class="kv-key">可选模式</span>
          <span class="kv-val mono">{{ (activeItem.available_modes || [activeItem.default_mode]).join(', ') }}</span>
          <span class="kv-key">所属类别</span>
          <span class="kv-val">{{ activeItem.category }}</span>
          <span class="kv-key">服务属性</span>
          <span class="kv-val">{{ activeItem.is_mandatory ? '默认必选服务' : '按需选配服务' }}</span>
          <span class="kv-key">最低档位</span>
          <span class="kv-val"><span class="badge badge-tier">{{ activeItem.min_isolation_tier }}</span></span>
          <span class="kv-key">CPU 预占</span>
          <span class="kv-val mono">{{ activeItem.cpu_footprint }} 核</span>
          <span class="kv-key">开通分类</span>
          <span class="kv-val">{{ activeItem.provision_class === 'heavy_dedicated' ? '需运维准备独立数据库' : '自动开通' }}</span>
          <span class="kv-key">实现形态</span>
          <span class="kv-val">{{ activeItem.implementation_type }}</span>
          <span class="kv-key">敏感数据</span>
          <span class="kv-val">{{ activeItem.is_sensitive ? '含敏感字段（支持脱敏）' : '常规业务数据' }}</span>
          <span class="kv-key">前置依赖</span>
          <span class="kv-val">
            <span v-if="!activeItem.dependencies?.length">无</span>
            <div v-else class="flex gap-2 wrap">
              <span v-for="dep in activeItem.dependencies" :key="dep" class="badge badge-neutral">{{ nameOf(dep) }}</span>
            </div>
          </span>
        </div>
        <div class="card" style="background: var(--bg-subtle); padding: 14px 16px">
          <div class="fw-600 mb-2">服务说明</div>
          <p style="margin: 0; font-size: 13.5px; line-height: 1.65">{{ activeItem.description }}</p>
        </div>
        <div v-if="activeItem.quota_footprint && Object.keys(activeItem.quota_footprint).length" class="card mt-3" style="background: var(--bg-subtle); padding: 14px 16px">
          <div class="fw-600 mb-2">资源需求</div>
          <div class="code-box">{{ JSON.stringify(activeItem.quota_footprint, null, 2) }}</div>
        </div>
      </template>
    </Drawer>
  </div>
</template>

<style scoped>
.catalog-card-head {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: start;
  gap: 8px;
}
.catalog-card-name {
  min-width: 0;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.catalog-card-head > .badge {
  align-self: start;
  flex-shrink: 0;
}
</style>
