<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { apiFetch, setCsrf } from './api'
import { roleLabel } from './utils'
import Icon from './components/common/Icon.vue'
import Modal from './components/common/Modal.vue'
import XrayDrawer from './components/XrayDrawer.vue'
import DemoToolsModal from './components/DemoToolsModal.vue'

import AdminOverview from './views/admin/AdminOverview.vue'
import AdminTenants from './views/admin/AdminTenants.vue'
import AdminCatalog from './views/admin/AdminCatalog.vue'
import AdminSubscriptions from './views/admin/AdminSubscriptions.vue'
import AdminQuotas from './views/admin/AdminQuotas.vue'
import AdminMetering from './views/admin/AdminMetering.vue'
import AdminGovernance from './views/admin/AdminGovernance.vue'

import TenantHome from './views/tenant/TenantHome.vue'
import TenantWorkOrders from './views/tenant/TenantWorkOrders.vue'
import TenantSubscriptions from './views/tenant/TenantSubscriptions.vue'
import TenantMembers from './views/tenant/TenantMembers.vue'
import TenantQuotas from './views/tenant/TenantQuotas.vue'

const booting = ref(true)
const routePath = ref(window.location.pathname || '/')
const routeSearch = ref(window.location.search || '')
const me = ref<any>({ presenter_authorized: false, admin: null, portal: null })
const demoUsers = ref<any[]>([])
const unlockKey = ref('')
const unlockErr = ref('')
const switching = ref(false)
const viewKey = ref(0)

const showXray = ref(false)
const showTools = ref(false)
const toolsAutoAction = ref<'none' | 'rls'>('none')
const showRolePicker = ref(false)
const burstRunning = ref(false)

function openTools(action: 'none' | 'rls' = 'none') {
  showXray.value = false
  toolsAutoAction.value = action
  showTools.value = true
}

function toggleXray() {
  if (!showXray.value) showTools.value = false
  showXray.value = !showXray.value
}

function closeTools() {
  showTools.value = false
  toolsAutoAction.value = 'none'
}

const toasts = ref<{ id: number; msg: string; type: string }[]>([])
let toastSeq = 0
let authSeq = 0
let meSeq = 0

function notify(msg: string, type: 'info' | 'success' | 'warning' | 'error' = 'info') {
  const id = ++toastSeq
  toasts.value.push({ id, msg, type })
  window.setTimeout(() => {
    toasts.value = toasts.value.filter((t) => t.id !== id)
  }, 4000)
}

function notifyFromView(msg: string, type: 'info' | 'success' | 'warning' | 'error' = 'info') {
  if (switching.value) return
  notify(msg, type)
}

function normalizePath(p: string): string {
  if (!p) return '/'
  const cleaned = p.replace(/\/+$/, '')
  return cleaned === '' ? '/' : cleaned
}

function navigate(path: string, replace = false) {
  const u = new URL(path, window.location.origin)
  const targetPath = normalizePath(u.pathname)
  const targetSearch = u.search || ''
  const full = targetPath + targetSearch
  if (replace) window.history.replaceState({}, '', full)
  else window.history.pushState({}, '', full)
  routePath.value = targetPath
  routeSearch.value = targetSearch
}

function onPopState() {
  routePath.value = normalizePath(window.location.pathname)
  routeSearch.value = window.location.search || ''
}

const queryProvider = computed(() => {
  const sp = new URLSearchParams(routeSearch.value)
  return sp.get('provider') || 'all'
})

const queryWorkOrderTab = computed<'orders' | 'assets' | 'defects'>(() => {
  const sp = new URLSearchParams(routeSearch.value)
  const t = sp.get('tab')
  if (t === 'assets' || t === 'defects') return t
  return 'orders'
})

function setCatalogProvider(provider: string) {
  const sp = new URLSearchParams(routeSearch.value)
  if (!provider || provider === 'all') sp.delete('provider')
  else sp.set('provider', provider)
  const qs = sp.toString()
  navigate(`/admin/catalog${qs ? `?${qs}` : ''}`, true)
}

// Parse current route
const parsedRoute = computed(() => {
  const p = normalizePath(routePath.value)
  if (p === '/admin') return { portal: 'admin' as const, section: 'overview', tid: '' }
  if (p.startsWith('/admin/')) {
    const seg = p.slice('/admin/'.length).split('/')[0]
    if (['tenants', 'catalog', 'subscriptions', 'quotas', 'metering', 'governance'].includes(seg)) {
      return { portal: 'admin' as const, section: seg, tid: '' }
    }
    return { portal: 'admin' as const, section: 'overview', tid: '' }
  }
  const m = p.match(/^\/t\/([a-zA-Z0-9_-]+)(?:\/([a-z-]+))?$/)
  if (m) {
    const tid = m[1]
    const seg = m[2] || 'home'
    if (['home', 'work-orders', 'subscriptions', 'members', 'quotas'].includes(seg)) {
      return { portal: 'tenant' as const, section: seg, tid }
    }
    return { portal: 'tenant' as const, section: 'home', tid }
  }
  return { portal: 'root' as const, section: '', tid: '' }
})

const currentIdentity = computed(() => {
  if (parsedRoute.value.portal === 'admin' && me.value.admin) {
    return { audience: 'admin', name: me.value.admin.name, role: me.value.admin.role, tid: '' }
  }
  if (parsedRoute.value.portal === 'tenant' && me.value.portal) {
    return { audience: 'portal', name: me.value.portal.name, role: me.value.portal.role, tid: me.value.portal.active_tenant }
  }
  if (me.value.admin) return { audience: 'admin', name: me.value.admin.name, role: me.value.admin.role, tid: '' }
  if (me.value.portal) return { audience: 'portal', name: me.value.portal.name, role: me.value.portal.role, tid: me.value.portal.active_tenant }
  return null
})

const isSuperAdmin = computed(() => me.value?.admin?.role === 'platform_super_admin')
const activeTenantId = computed(() => parsedRoute.value.tid || me.value?.portal?.active_tenant || '')
const identityKey = computed(() => `${me.value?.admin?.sub || ''}|${me.value?.portal?.sub || ''}|${me.value?.portal?.active_tenant || ''}`)

const adminUsers = computed(() => demoUsers.value.filter((u) => u.audience === 'admin'))
const portalUsers = computed(() => demoUsers.value.filter((u) => u.audience === 'portal'))

const adminNavGroups = [
  {
    label: '平台运营',
    items: [
      { key: 'overview', label: '平台总览', path: '/admin', icon: 'overview' },
      { key: 'tenants', label: '租户管理', path: '/admin/tenants', icon: 'tenants' },
      { key: 'catalog', label: '服务目录', path: '/admin/catalog', icon: 'catalog' },
      { key: 'subscriptions', label: '订购与审批', path: '/admin/subscriptions', icon: 'subs' }
    ]
  },
  {
    label: '资源与成本',
    items: [
      { key: 'quotas', label: '配额与资源池', path: '/admin/quotas', icon: 'quotas' },
      { key: 'metering', label: '用量与成本', path: '/admin/metering', icon: 'metering' }
    ]
  },
  {
    label: '安全合规',
    items: [
      { key: 'governance', label: '审计日志', path: '/admin/governance', icon: 'audit' }
    ]
  }
]

const tenantNavItems = computed(() => {
  const tid = activeTenantId.value
  const role = me.value?.portal?.role || ''
  const isTenantAdmin = role === 'l1_tenant_admin' || role === 'l2_tenant_admin'
  const items = [
    { key: 'home', label: '工作台', path: `/t/${tid}`, icon: 'overview', show: true },
    { key: 'work-orders', label: '工单与设备', path: `/t/${tid}/work-orders`, icon: 'workorder', show: true },
    { key: 'subscriptions', label: '服务订购', path: `/t/${tid}/subscriptions`, icon: 'subs', show: true },
    { key: 'members', label: '组织与成员', path: `/t/${tid}/members`, icon: 'members', show: isTenantAdmin },
    { key: 'quotas', label: '配额与用量', path: `/t/${tid}/quotas`, icon: 'quotas', show: true }
  ]
  return items.filter((i) => i.show)
})

const needsLogin = computed(() => {
  if (!me.value.presenter_authorized) return false
  if (parsedRoute.value.portal === 'admin') return !me.value.admin
  if (parsedRoute.value.portal === 'tenant') {
    return !me.value.portal || me.value.portal.active_tenant !== parsedRoute.value.tid
  }
  return !me.value.admin && !me.value.portal
})

async function refreshMe(expectedAuthSeq = authSeq): Promise<boolean> {
  const seq = ++meSeq
  const res = await apiFetch('/api/auth/me')
  if (seq !== meSeq || expectedAuthSeq !== authSeq) return false
  if (res.ok) {
    me.value = res.data
    if (res.data.csrf_token) setCsrf(res.data.csrf_token)
    return true
  }
  return false
}

async function loadDemoUsers() {
  const res = await apiFetch('/api/demo/users')
  if (res.ok) demoUsers.value = res.data.users || []
}

async function submitUnlock() {
  unlockErr.value = ''
  const res = await apiFetch('/api/demo/unlock', {
    method: 'POST',
    body: JSON.stringify({ key: unlockKey.value })
  })
  if (!res.ok) {
    unlockErr.value = res.data?.detail || '演示口令不正确'
    return
  }
  unlockKey.value = ''
  await refreshMe()
  await loadDemoUsers()
}

async function loginAs(userId: string) {
  const seq = ++authSeq
  meSeq++
  switching.value = true
  showRolePicker.value = false
  showTools.value = false
  showXray.value = false
  toolsAutoAction.value = 'none'
  toasts.value = []
  const res = await apiFetch('/api/auth/login-as', {
    method: 'POST',
    body: JSON.stringify({ user_id: userId })
  })
  if (seq !== authSeq) return
  if (!res.ok) {
    if (res.status === 0 || String(res.data?.detail || '').includes('响应体解析失败')) {
      meSeq++
      me.value = { presenter_authorized: me.value.presenter_authorized, admin: null, portal: null }
      switching.value = false
      notify('身份切换响应异常，会话状态不确定，请重新选择身份', 'error')
      return
    }
    switching.value = false
    notify(res.data?.detail || '身份切换失败', 'error')
    return
  }
  if (res.data.csrf_token) setCsrf(res.data.csrf_token)
  toasts.value = []
  const okMe = await refreshMe(seq)
  if (seq !== authSeq) return
  const expectedAud = res.data.audience || (String(res.data.target_path || '').startsWith('/admin') ? 'admin' : 'portal')
  const expectedTid = res.data.active_tenant || res.data.tenant_id || ''
  const matched = expectedAud === 'admin'
    ? me.value?.admin?.sub === userId && !me.value?.portal
    : me.value?.portal?.sub === userId && !me.value?.admin && (!expectedTid || me.value?.portal?.active_tenant === expectedTid)
  if (!okMe || !matched) {
    meSeq++
    me.value = { presenter_authorized: me.value.presenter_authorized, admin: null, portal: null }
    switching.value = false
    notify('身份切换后会话校验未通过，请重新选择登录身份', 'error')
    return
  }
  navigate(res.data.target_path, false)
  viewKey.value++
  switching.value = false
  notify(`已切换为「${res.data.display_name}」（${roleLabel(res.data.role_code)}）`, 'success')
}

async function switchTenant(targetTid: string) {
  const seq = ++authSeq
  meSeq++
  const prevSub = me.value?.portal?.sub || ''
  switching.value = true
  showTools.value = false
  showXray.value = false
  toolsAutoAction.value = 'none'
  toasts.value = []
  const res = await apiFetch('/api/auth/switch-tenant', {
    method: 'POST',
    body: JSON.stringify({ target_tenant_id: targetTid })
  })
  if (seq !== authSeq) return
  if (!res.ok) {
    if (res.status === 0 || String(res.data?.detail || '').includes('响应体解析失败')) {
      meSeq++
      me.value = { presenter_authorized: me.value.presenter_authorized, admin: null, portal: null }
      switching.value = false
      notify('租户换签响应异常，会话状态不确定，请重新选择身份', 'error')
      return
    }
    switching.value = false
    notify(res.data?.detail || '切换租户失败', 'error')
    return
  }
  if (res.data.csrf_token) setCsrf(res.data.csrf_token)
  toasts.value = []
  const okMe = await refreshMe(seq)
  if (seq !== authSeq) return
  const matched = me.value?.portal?.active_tenant === targetTid && (!prevSub || me.value?.portal?.sub === prevSub) && !me.value?.admin
  if (!okMe || !matched) {
    meSeq++
    me.value = { presenter_authorized: me.value.presenter_authorized, admin: null, portal: null }
    switching.value = false
    notify('租户换签后会话校验未通过，请重新选择登录身份', 'error')
    return
  }
  navigate(res.data.target_path, false)
  viewKey.value++
  switching.value = false
  notify(`已切换至「${res.data.tenant_name}」`, 'success')
}

function onResetDone() {
  viewKey.value++
  refreshMe()
}

onMounted(async () => {
  window.addEventListener('popstate', onPopState)
  routePath.value = normalizePath(window.location.pathname)
  await refreshMe()
  if (me.value.presenter_authorized) {
    await loadDemoUsers()
    // If user lands on / with an active session, route cleanly to their portal
    if (parsedRoute.value.portal === 'root') {
      if (me.value.admin) navigate('/admin', true)
      else if (me.value.portal) navigate(`/t/${me.value.portal.active_tenant}`, true)
    }
  }
  booting.value = false
})

onUnmounted(() => {
  window.removeEventListener('popstate', onPopState)
})
</script>

<template>
  <div class="app-shell">
    <!-- Top Brand Bar -->
    <header class="topbar">
      <div class="topbar-left">
        <div class="brand-mark">
          <span class="brand-logo">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2">
              <path d="M12 2L3 7l9 5 9-5-9-5z" />
              <path d="M3 12l9 5 9-5" />
              <path d="M3 17l9 5 9-5" />
            </svg>
          </span>
          <span>睿思数智底座</span>
          <span class="badge" style="background: rgba(255,255,255,0.16); color: #e2e8f0; border: 1px solid rgba(255,255,255,0.28); font-size: 11px; padding: 1px 7px">演示样例</span>
        </div>
        <span class="topbar-sep" />
        <span class="topbar-crumb">
          <template v-if="parsedRoute.portal === 'admin'">平台管理门户 · <code>/admin/</code></template>
          <template v-else-if="parsedRoute.portal === 'tenant'">租户业务门户 · <code>/t/{{ parsedRoute.tid }}/</code></template>
          <template v-else>多租户平台企业控制台 v2</template>
        </span>
      </div>

      <div v-if="me.presenter_authorized" class="topbar-right">
        <button v-if="currentIdentity" class="topbar-btn" @click="showRolePicker = true">
          <Icon name="user" :size="15" />
          <span>{{ currentIdentity.name }} · {{ roleLabel(currentIdentity.role) }}</span>
        </button>
        <button class="topbar-btn" :class="{ active: showTools }" @click="openTools('none')">
          <Icon name="tools" :size="15" />
          <span>演示工具</span>
        </button>
        <button class="topbar-btn" :class="{ active: showXray }" @click="toggleXray">
          <Icon name="xray" :size="15" />
          <span>请求追踪</span>
        </button>
      </div>
    </header>

    <!-- Booting -->
    <div v-if="booting" style="flex: 1; display: flex; align-items: center; justify-content: center; color: var(--text-muted)">
      正在连接多租户控制台…
    </div>

    <!-- Unlock Screen -->
    <div v-else-if="!me.presenter_authorized" class="auth-stage">
      <div class="auth-card" style="max-width: 430px">
        <div class="flex items-center gap-3 mb-3">
          <span class="brand-logo" style="width: 38px; height: 38px">
            <Icon name="lock" :size="18" />
          </span>
          <div>
            <h1 style="margin: 0; font-size: 19px">登录演示系统</h1>
          </div>
        </div>
        <div v-if="unlockErr" class="banner banner-danger">{{ unlockErr }}</div>
        <form @submit.prevent="submitUnlock">
          <div class="form-group">
            <label class="form-label">演示访问口令</label>
            <input v-model="unlockKey" type="password" class="input" placeholder="请输入演示口令" autofocus />
          </div>
          <button type="submit" class="btn btn-primary" style="width: 100%; height: 38px">解锁进入系统</button>
        </form>
      </div>
    </div>

    <!-- Role Selection Screen (explicit, NO auto-login) -->
    <div v-else-if="needsLogin" class="auth-stage">
      <div class="auth-card" style="max-width: 880px">
        <div class="flex justify-between items-center wrap gap-2 mb-4">
          <div>
            <h1 style="margin: 0; font-size: 20px">选择演示登录身份</h1>
            <div class="text-muted mt-1">
              管理门户和业务门户使用独立的登录凭证
            </div>
          </div>
          <span v-if="parsedRoute.portal === 'tenant' && me.portal" class="badge badge-warning">
            当前登录单位为 {{ me.portal.active_tenant }}，请重新选择目标身份
          </span>
        </div>

        <div class="role-section-label">平台管理门户（<code>/admin/</code>）</div>
        <div class="grid-2 mb-4">
          <button v-for="u in adminUsers" :key="u.user_id" class="role-card" :disabled="switching" @click="loginAs(u.user_id)">
            <div class="flex justify-between items-center">
              <span class="fw-700" style="font-size: 15px">{{ u.display_name }}</span>
              <span class="badge badge-info">{{ roleLabel(u.role_code) }}</span>
            </div>
            <div class="text-muted mt-1">{{ u.department }} · {{ u.title }}</div>
          </button>
        </div>

        <div class="role-section-label">租户业务门户（<code>/t/{tenant_id}/</code>）</div>
        <div class="grid-2">
          <button v-for="u in portalUsers" :key="u.user_id" class="role-card" :disabled="switching" @click="loginAs(u.user_id)">
            <div class="flex justify-between items-center gap-2">
              <span class="fw-700" style="font-size: 15px">{{ u.display_name }}</span>
              <span class="badge badge-success">{{ roleLabel(u.role_code) }}</span>
            </div>
            <div class="text-muted mt-1">{{ u.department }} · {{ u.title }}</div>
            <div class="mono text-muted mt-2" style="font-size: 12px">/t/{{ u.default_tenant }}/</div>
          </button>
        </div>
      </div>
    </div>

    <!-- Main Dual-Portal Enterprise Shell -->
    <div v-else class="shell-body">
      <aside class="sidebar">
        <template v-if="parsedRoute.portal === 'admin'">
          <div v-for="grp in adminNavGroups" :key="grp.label">
            <div class="sidebar-group-label">{{ grp.label }}</div>
            <button
              v-for="item in grp.items"
              :key="item.key"
              class="sidebar-nav-item"
              :class="{ active: parsedRoute.section === item.key }"
              @click="navigate(item.path)"
            >
              <Icon :name="item.icon" :size="17" />
              <span>{{ item.label }}</span>
            </button>
          </div>
        </template>

        <template v-else-if="parsedRoute.portal === 'tenant'">
          <div class="sidebar-group-label">业务空间</div>
          <button
            v-for="item in tenantNavItems"
            :key="item.key"
            class="sidebar-nav-item"
            :class="{ active: parsedRoute.section === item.key }"
            @click="navigate(item.path)"
          >
            <Icon :name="item.icon" :size="17" />
            <span>{{ item.label }}</span>
          </button>
        </template>
      </aside>

      <main v-if="switching" class="main-content" style="display: flex; align-items: center; justify-content: center; color: var(--text-muted)">
        正在核验并切换身份…
      </main>
      <main v-else class="main-content" :key="viewKey">
        <!-- Admin Views -->
        <template v-if="parsedRoute.portal === 'admin'">
          <AdminOverview v-if="parsedRoute.section === 'overview'" @navigate="navigate" @notify="notifyFromView" />
          <AdminTenants v-else-if="parsedRoute.section === 'tenants'" :is-super-admin="isSuperAdmin" @notify="notifyFromView" />
          <AdminCatalog
            v-else-if="parsedRoute.section === 'catalog'"
            :initial-provider="queryProvider"
            @change-provider="setCatalogProvider"
          />
          <AdminSubscriptions v-else-if="parsedRoute.section === 'subscriptions'" :is-super-admin="isSuperAdmin" @notify="notifyFromView" />
          <AdminQuotas v-else-if="parsedRoute.section === 'quotas'" :is-super-admin="isSuperAdmin" @notify="notifyFromView" />
          <AdminMetering v-else-if="parsedRoute.section === 'metering'" />
          <AdminGovernance v-else-if="parsedRoute.section === 'governance'" :burst-running="burstRunning" @notify="notifyFromView" />
        </template>

        <!-- Tenant Views -->
        <template v-else-if="parsedRoute.portal === 'tenant'">
          <TenantHome
            v-if="parsedRoute.section === 'home'"
            :tenant-id="parsedRoute.tid"
            @navigate="navigate"
            @switch-tenant="switchTenant"
            @notify="notifyFromView"
          />
          <TenantWorkOrders
            v-else-if="parsedRoute.section === 'work-orders'"
            :tenant-id="parsedRoute.tid"
            :initial-tab="queryWorkOrderTab"
            @open-rls-check="openTools('rls')"
            @notify="notifyFromView"
          />
          <TenantSubscriptions
            v-else-if="parsedRoute.section === 'subscriptions'"
            :tenant-id="parsedRoute.tid"
            @notify="notifyFromView"
          />
          <TenantMembers
            v-else-if="parsedRoute.section === 'members'"
            :tenant-id="parsedRoute.tid"
            @notify="notifyFromView"
          />
          <TenantQuotas
            v-else-if="parsedRoute.section === 'quotas'"
            :tenant-id="parsedRoute.tid"
            :burst-running="burstRunning"
            @set-burst="(v) => (burstRunning = v)"
            @notify="notifyFromView"
          />
        </template>
      </main>
    </div>

    <!-- Role Switcher Modal -->
    <Modal :open="showRolePicker" title="切换演示身份" size="lg" @close="showRolePicker = false">
      <div class="role-section-label">平台管理门户（/admin/）</div>
      <div class="grid-2 mb-4">
        <button
          v-for="u in adminUsers"
          :key="u.user_id"
          class="role-card"
          :class="{ current: currentIdentity?.name === u.display_name }"
          :disabled="switching"
          @click="loginAs(u.user_id)"
        >
          <div class="flex justify-between items-center">
            <span class="fw-700">{{ u.display_name }}</span>
            <span class="badge badge-info">{{ roleLabel(u.role_code) }}</span>
          </div>
          <div class="text-muted mt-1">{{ u.department }} · {{ u.title }}</div>
        </button>
      </div>

      <div class="role-section-label">租户业务门户（/t/{tenant_id}/）</div>
      <div class="grid-2">
        <button
          v-for="u in portalUsers"
          :key="u.user_id"
          class="role-card"
          :class="{ current: currentIdentity?.name === u.display_name }"
          :disabled="switching"
          @click="loginAs(u.user_id)"
        >
          <div class="flex justify-between items-center gap-2">
            <span class="fw-700">{{ u.display_name }}</span>
            <span class="badge badge-success">{{ roleLabel(u.role_code) }}</span>
          </div>
          <div class="text-muted mt-1">{{ u.department }} · {{ u.title }}</div>
          <div class="mono text-muted mt-1" style="font-size: 12px">/t/{{ u.default_tenant }}/</div>
        </button>
      </div>
    </Modal>

    <XrayDrawer :open="showXray" :identity-key="identityKey" :audience="parsedRoute.portal" @close="showXray = false" />

    <DemoToolsModal
      :open="showTools"
      :me="me"
      :active-tenant-id="activeTenantId"
      :identity-key="identityKey"
      :auto-action="toolsAutoAction"
      @close="closeTools"
      @notify="notify"
      @reset-done="onResetDone"
    />

    <!-- Toast Stack -->
    <div class="toast-container">
      <div v-for="t in toasts" :key="t.id" class="toast-item" :class="t.type">
        {{ t.msg }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.auth-stage {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 28px 18px;
}
.auth-card {
  width: 100%;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 28px 30px;
  box-shadow: var(--shadow-md);
}
.role-section-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--text-muted);
  margin-bottom: 10px;
  letter-spacing: 0.04em;
}
.role-card {
  display: flex;
  flex-direction: column;
  text-align: left;
  padding: 13px 15px;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: var(--bg-surface);
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s, box-shadow 0.15s;
}
.role-card:hover:not(:disabled) {
  border-color: var(--brand-blue);
  background: var(--brand-blue-soft);
}
.role-card.current {
  border-color: var(--brand-blue);
  box-shadow: 0 0 0 2px var(--brand-blue-ring);
}
</style>
