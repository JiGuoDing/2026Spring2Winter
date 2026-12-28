<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  value: number
  max: number
  height?: number
  label?: string
  rightText?: string
}>()

const pct = computed(() => {
  if (!props.max || props.max <= 0) return 0
  return (props.value / props.max) * 100
})

const widthPct = computed(() => Math.min(100, Math.max(0, pct.value)))

const barColor = computed(() => {
  if (pct.value > 100) return '#991b1b'
  if (pct.value >= 90) return '#dc2626'
  if (pct.value >= 70) return '#d97706'
  return '#1d4ed8'
})
</script>

<template>
  <div class="progress-bar-root">
    <div v-if="label || rightText" class="flex justify-between items-center mb-2" style="font-size: 12.5px">
      <span class="text-secondary">{{ label }}</span>
      <span class="mono fw-600" :style="{ color: pct > 100 ? '#991b1b' : '#334155' }">{{ rightText || `${Math.round(pct)}%` }}</span>
    </div>
    <div
      style="width: 100%; background: #e2e8f0; border-radius: 999px; overflow: hidden"
      :style="{ height: `${height || 8}px` }"
    >
      <div
        style="height: 100%; border-radius: 999px; transition: width 0.25s ease, background 0.25s ease"
        :style="{ width: `${widthPct}%`, background: barColor }"
      />
    </div>
  </div>
</template>
