<script setup lang="ts">
defineProps<{
  label: string
  value: string | number
  sub?: string
  tone?: 'default' | 'primary' | 'success' | 'warning' | 'danger'
}>()
</script>

<template>
  <div class="stat-card" :class="`tone-${tone || 'default'}`">
    <div class="stat-label">{{ label }}</div>
    <div class="stat-value tabular">{{ value }}</div>
    <div v-if="sub" class="stat-sub">{{ sub }}</div>
  </div>
</template>

<style scoped>
.stat-card {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 15px 18px;
  box-shadow: var(--shadow-sm);
  border-top: 3px solid var(--border-strong);
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.stat-card.tone-primary { border-top-color: var(--brand-blue); }
.stat-card.tone-success { border-top-color: var(--success); }
.stat-card.tone-warning { border-top-color: var(--warning); }
.stat-card.tone-danger { border-top-color: var(--danger); }
.stat-label {
  font-size: 12.5px;
  color: var(--text-muted);
  font-weight: 500;
  min-height: 19px;
}
.stat-value {
  font-size: 26px;
  font-weight: 700;
  color: var(--text-primary);
  margin: 6px 0 4px;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
}
.stat-sub {
  font-size: 12px;
  color: var(--text-secondary);
  margin-top: auto;
  line-height: 18px;
  overflow-wrap: anywhere;
}
</style>
