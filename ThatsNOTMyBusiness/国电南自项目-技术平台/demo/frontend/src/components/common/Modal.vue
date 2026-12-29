<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import Icon from './Icon.vue'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    size?: 'sm' | 'md' | 'lg' | 'xl'
    panelClass?: string
    closeOnBackdrop?: boolean
    closeOnEscape?: boolean
  }>(),
  {
    size: 'md',
    panelClass: undefined,
    closeOnBackdrop: true,
    closeOnEscape: true
  }
)

const emit = defineEmits<{
  close: []
}>()

const dialogRef = ref<HTMLElement | null>(null)
let prevFocus: HTMLElement | null = null

const FOCUSABLE_SEL =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

function isTopmostDialog(): boolean {
  if (!dialogRef.value) return false
  const all = document.querySelectorAll('[role="dialog"]')
  return all.length > 0 && all[all.length - 1] === dialogRef.value
}

function getFocusable(): HTMLElement[] {
  if (!dialogRef.value) return []
  return [...dialogRef.value.querySelectorAll<HTMLElement>(FOCUSABLE_SEL)].filter(
    (el) => el.offsetParent !== null && !el.closest('[inert]')
  )
}

function restoreFocus() {
  if (prevFocus && prevFocus.isConnected) {
    try { prevFocus.focus() } catch {}
  }
  prevFocus = null
}

watch(
  () => props.open,
  (open, oldOpen) => {
    if (open && !oldOpen) {
      prevFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
      nextTick(() => {
        if (!props.open || !dialogRef.value) return
        const items = getFocusable()
        const bodyItem = items.find((el) => el.closest('.modal-body'))
        ;(bodyItem || items[0] || dialogRef.value).focus()
      })
    } else if (!open && oldOpen) {
      nextTick(restoreFocus)
    }
  }
)

function onKey(e: KeyboardEvent) {
  if (!props.open || !isTopmostDialog()) return
  if (e.key === 'Escape' && props.closeOnEscape) {
    e.preventDefault()
    emit('close')
    return
  }
  if (e.key === 'Tab') {
    const items = getFocusable()
    if (!items.length) {
      e.preventDefault()
      dialogRef.value?.focus()
      return
    }
    const first = items[0]
    const last = items[items.length - 1]
    const active = document.activeElement as HTMLElement | null
    if (!dialogRef.value?.contains(active) || active === dialogRef.value) {
      e.preventDefault()
      ;(e.shiftKey ? last : first).focus()
    } else if (e.shiftKey && active === first) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && active === last) {
      e.preventDefault()
      first.focus()
    }
  }
}

onMounted(() => window.addEventListener('keydown', onKey))
onUnmounted(() => {
  window.removeEventListener('keydown', onKey)
  restoreFocus()
})
</script>

<template>
  <Teleport to="body">
    <Transition name="modal" :duration="{ enter: 220, leave: 160 }">
      <div
        v-if="open"
        class="overlay-backdrop"
        @mousedown.self="closeOnBackdrop && emit('close')"
      >
        <div
          ref="dialogRef"
          class="modal-box"
          :class="[`modal-${size}`, panelClass]"
          role="dialog"
          aria-modal="true"
          tabindex="-1"
        >
          <div class="modal-header">
            <h3 class="modal-title">{{ title }}</h3>
            <button type="button" class="btn btn-ghost btn-sm" @click="emit('close')" aria-label="关闭弹窗">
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
    </Transition>
  </Teleport>
</template>
