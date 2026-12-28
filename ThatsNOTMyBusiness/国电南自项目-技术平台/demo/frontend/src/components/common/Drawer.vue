<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import Icon from './Icon.vue'

const props = defineProps<{
  open: boolean
  title: string
  subtitle?: string
  width?: string
}>()

const emit = defineEmits<{
  close: []
}>()

function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape' && props.open) emit('close')
}

onMounted(() => window.addEventListener('keydown', onKey))
onUnmounted(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="drawer-backdrop" @mousedown.self="emit('close')">
      <div class="drawer-panel" :style="{ maxWidth: width || '580px' }" role="dialog" aria-modal="true">
        <div class="modal-header">
          <div>
            <h3 class="modal-title">{{ title }}</h3>
            <div v-if="subtitle" class="text-muted" style="margin-top: 2px">{{ subtitle }}</div>
          </div>
          <button class="btn btn-ghost btn-sm" @click="emit('close')" aria-label="关闭抽屉">
            <Icon name="close" :size="18" />
          </button>
        </div>
        <div class="modal-body">
          <slot />
        </div>
        <div v-if="$slots.footer" class="modal-footer">
          <slot name="footer" />
        </div>
      </div>
    </div>
  </Teleport>
</template>
