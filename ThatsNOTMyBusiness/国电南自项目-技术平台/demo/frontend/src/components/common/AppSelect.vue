<script lang="ts">
let activeCloseFn: (() => void) | null = null
let uidSeq = 0
</script>

<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'

export interface SelectOption {
  value: string | number
  label: string
  disabled?: boolean
  hint?: string
}

const props = withDefaults(
  defineProps<{
    modelValue: string | number | null | undefined
    options: SelectOption[]
    placeholder?: string
    disabled?: boolean
    size?: 'sm' | 'md'
    ariaLabel?: string
    id?: string
    dataSelectId?: string
  }>(),
  {
    placeholder: '请选择',
    disabled: false,
    size: 'md',
    ariaLabel: undefined,
    id: undefined,
    dataSelectId: undefined
  }
)

const emit = defineEmits<{
  'update:modelValue': [val: string | number]
  change: [val: string | number]
}>()

const instanceId = ++uidSeq
const listboxId = `app-select-list-${instanceId}`
const open = ref(false)
const activeIdx = ref(-1)
const placement = ref<'bottom' | 'top'>('bottom')
const triggerRef = ref<HTMLButtonElement | null>(null)
const menuRef = ref<HTMLDivElement | null>(null)
const menuStyle = ref<Record<string, string>>({})

const selectedOption = computed(() =>
  props.options.find((opt) => opt.value === props.modelValue) || null
)

const displayLabel = computed(() => selectedOption.value?.label ?? props.placeholder)

function findNextEnabled(start: number, step: 1 | -1): number {
  const len = props.options.length
  if (!len) return -1
  let idx = start
  for (let i = 0; i < len; i++) {
    idx = (idx + step + len) % len
    if (!props.options[idx]?.disabled) return idx
  }
  return -1
}

function updateMenuPosition() {
  const el = triggerRef.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const vw = window.innerWidth
  const vh = window.innerHeight
  const gap = 6
  const estHeight = Math.min(268, Math.max(44, props.options.length * 36 + 10))
  const spaceBelow = vh - rect.bottom - 12
  const spaceAbove = rect.top - 12

  const openUp = spaceBelow < Math.min(220, estHeight) && spaceAbove > spaceBelow
  placement.value = openUp ? 'top' : 'bottom'

  const maxH = Math.max(120, Math.min(268, openUp ? spaceAbove - gap : spaceBelow - gap))
  const width = Math.min(Math.max(rect.width, 160), vw - 24)
  let left = rect.left
  if (left + width > vw - 12) left = vw - 12 - width
  if (left < 12) left = 12

  const style: Record<string, string> = {
    position: 'fixed',
    left: `${Math.round(left)}px`,
    width: `${Math.round(rect.width)}px`,
    minWidth: `${Math.min(Math.round(Math.max(rect.width, 160)), vw - 24)}px`,
    maxWidth: `${Math.round(vw - 24)}px`,
    maxHeight: `${Math.round(maxH)}px`,
    zIndex: '120'
  }
  if (openUp) {
    style.bottom = `${Math.round(vh - rect.top + gap)}px`
    style.top = 'auto'
  } else {
    style.top = `${Math.round(rect.bottom + gap)}px`
    style.bottom = 'auto'
  }
  menuStyle.value = style
}

function scrollActiveIntoView() {
  nextTick(() => {
    const menu = menuRef.value
    if (!menu || activeIdx.value < 0) return
    const item = menu.querySelector(`[data-opt-idx="${activeIdx.value}"]`) as HTMLElement | null
    item?.scrollIntoView({ block: 'nearest' })
  })
}

function openMenu() {
  if (props.disabled || open.value) return
  if (activeCloseFn && activeCloseFn !== closeMenu) activeCloseFn()
  activeCloseFn = closeMenu
  open.value = true
  const curIdx = props.options.findIndex((o) => o.value === props.modelValue && !o.disabled)
  activeIdx.value = curIdx >= 0 ? curIdx : findNextEnabled(-1, 1)
  updateMenuPosition()
  bindGlobalListeners()
  nextTick(() => {
    updateMenuPosition()
    scrollActiveIntoView()
  })
}

function closeMenu(refocus = false) {
  if (!open.value) return
  open.value = false
  if (activeCloseFn === closeMenu) activeCloseFn = null
  unbindGlobalListeners()
  if (refocus) triggerRef.value?.focus()
}

function toggleMenu() {
  if (open.value) closeMenu(false)
  else openMenu()
}

function selectIndex(idx: number) {
  const opt = props.options[idx]
  if (!opt || opt.disabled) return
  const changed = opt.value !== props.modelValue
  emit('update:modelValue', opt.value)
  if (changed) emit('change', opt.value)
  closeMenu(true)
}

function onTriggerKeydown(e: KeyboardEvent) {
  if (props.disabled) return
  if (e.key === 'ArrowDown') {
    e.preventDefault()
    if (!open.value) openMenu()
    else {
      activeIdx.value = findNextEnabled(activeIdx.value, 1)
      scrollActiveIntoView()
    }
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    if (!open.value) openMenu()
    else {
      activeIdx.value = findNextEnabled(activeIdx.value < 0 ? 0 : activeIdx.value, -1)
      scrollActiveIntoView()
    }
  } else if (e.key === 'Home') {
    if (!open.value) return
    e.preventDefault()
    activeIdx.value = findNextEnabled(-1, 1)
    scrollActiveIntoView()
  } else if (e.key === 'End') {
    if (!open.value) return
    e.preventDefault()
    activeIdx.value = findNextEnabled(0, -1)
    scrollActiveIntoView()
  } else if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault()
    if (!open.value) openMenu()
    else if (activeIdx.value >= 0) selectIndex(activeIdx.value)
  } else if (e.key === 'Tab') {
    closeMenu(false)
  }
}

function onOutsidePointer(e: PointerEvent) {
  const path = typeof e.composedPath === 'function' ? e.composedPath() : []
  if (triggerRef.value && path.includes(triggerRef.value)) return
  if (menuRef.value && path.includes(menuRef.value)) return
  closeMenu(false)
}

function onWindowScroll(e: Event) {
  if (menuRef.value && e.target instanceof Node && menuRef.value.contains(e.target)) return
  closeMenu(false)
}

function onWindowResize() {
  closeMenu(false)
}

function onCaptureKeydown(e: KeyboardEvent) {
  if (!open.value) return
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopPropagation()
    closeMenu(true)
  }
}

let listenersBound = false
function bindGlobalListeners() {
  if (listenersBound) return
  listenersBound = true
  document.addEventListener('pointerdown', onOutsidePointer, true)
  window.addEventListener('scroll', onWindowScroll, true)
  window.addEventListener('resize', onWindowResize)
  window.addEventListener('keydown', onCaptureKeydown, true)
}

function unbindGlobalListeners() {
  if (!listenersBound) return
  listenersBound = false
  document.removeEventListener('pointerdown', onOutsidePointer, true)
  window.removeEventListener('scroll', onWindowScroll, true)
  window.removeEventListener('resize', onWindowResize)
  window.removeEventListener('keydown', onCaptureKeydown, true)
}

watch(() => props.disabled, (d) => {
  if (d && open.value) closeMenu(false)
})

watch(() => props.options, () => {
  if (open.value) nextTick(updateMenuPosition)
})

onUnmounted(() => {
  if (activeCloseFn === closeMenu) activeCloseFn = null
  unbindGlobalListeners()
})
</script>

<template>
  <button
    :id="id"
    ref="triggerRef"
    type="button"
    class="app-select-trigger"
    :class="[`size-${size}`, { 'is-open': open, 'is-placeholder': !selectedOption }]"
    :disabled="disabled"
    role="combobox"
    aria-haspopup="listbox"
    :aria-expanded="open"
    :aria-controls="listboxId"
    :aria-label="ariaLabel"
    :aria-activedescendant="open && activeIdx >= 0 ? `${listboxId}-opt-${activeIdx}` : undefined"
    :data-select-id="dataSelectId"
    @click="toggleMenu"
    @keydown="onTriggerKeydown"
  >
    <span class="app-select-value">{{ displayLabel }}</span>
    <span class="app-select-caret" :class="{ open }" aria-hidden="true">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="6 9 12 15 18 9" />
      </svg>
    </span>
  </button>

  <Teleport to="body">
    <Transition name="select-pop">
      <div
        v-if="open"
        :id="listboxId"
        ref="menuRef"
        class="app-select-menu"
        :class="{ 'select-pop-top': placement === 'top' }"
        :style="menuStyle"
        role="listbox"
        :aria-label="ariaLabel"
        :data-select-menu="dataSelectId"
      >
        <div v-if="!options.length" class="app-select-empty">暂无可选项</div>
        <button
          v-for="(opt, idx) in options"
          :id="`${listboxId}-opt-${idx}`"
          :key="`${String(opt.value)}-${idx}`"
          type="button"
          role="option"
          class="app-select-option"
          :class="{
            'is-selected': opt.value === modelValue,
            'is-active': idx === activeIdx,
            'is-disabled': opt.disabled
          }"
          :aria-selected="opt.value === modelValue"
          :disabled="opt.disabled"
          :data-opt-idx="idx"
          :data-opt-value="String(opt.value)"
          @mouseenter="!opt.disabled && (activeIdx = idx)"
          @mousedown.prevent
          @click="selectIndex(idx)"
        >
          <span class="app-select-opt-label">{{ opt.label }}</span>
          <span v-if="opt.hint" class="app-select-opt-hint">{{ opt.hint }}</span>
          <svg
            v-if="opt.value === modelValue"
            class="app-select-check"
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2.5"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <polyline points="20 6 9 17 4 12" />
          </svg>
        </button>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.app-select-trigger {
  width: 100%;
  height: 36px;
  padding: 0 10px 0 11px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-family: inherit;
  font-size: 13.5px;
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  text-align: left;
  cursor: pointer;
  outline: none;
  transition: border-color var(--dur-fast) var(--ease-standard),
    box-shadow var(--dur-fast) var(--ease-standard),
    background-color var(--dur-fast) var(--ease-standard);
}

.app-select-trigger.size-sm {
  height: 31px;
  font-size: 12.5px;
  padding: 0 8px 0 9px;
}

.app-select-trigger:hover:not(:disabled) {
  border-color: #93c5fd;
}

.app-select-trigger:focus-visible,
.app-select-trigger.is-open {
  border-color: var(--brand-blue);
  box-shadow: 0 0 0 3px var(--brand-blue-ring);
}

.app-select-trigger:disabled {
  opacity: 0.55;
  background: var(--bg-subtle);
  cursor: not-allowed;
}

.app-select-trigger.is-placeholder .app-select-value {
  color: var(--text-muted);
}

.app-select-value {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app-select-caret {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-muted);
  transition: transform 180ms var(--ease-standard), color var(--dur-fast) var(--ease-standard);
}

.app-select-caret.open {
  transform: rotate(180deg);
  color: var(--brand-blue);
}
</style>

<style>
.app-select-menu {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 8px;
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.14), 0 2px 6px rgba(15, 23, 42, 0.06);
  padding: 4px;
  overflow-y: auto;
  transform-origin: top center;
}

.app-select-menu.select-pop-top {
  transform-origin: bottom center;
}

.app-select-option {
  width: 100%;
  min-height: 33px;
  padding: 6px 10px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-primary);
  font-family: inherit;
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 8px;
  text-align: left;
  cursor: pointer;
  transition: background-color 120ms ease, color 120ms ease;
}

.app-select-option.is-active {
  background: var(--bg-subtle);
}

.app-select-option.is-selected {
  background: var(--brand-blue-soft);
  color: var(--brand-blue);
  font-weight: 600;
}

.app-select-option.is-disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.app-select-opt-label {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app-select-opt-hint {
  font-size: 11.5px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.app-select-check {
  flex-shrink: 0;
  color: var(--brand-blue);
}

.app-select-empty {
  padding: 12px;
  text-align: center;
  font-size: 12.5px;
  color: var(--text-muted);
}
</style>
