<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import Modal from '../../components/common/Modal.vue'
import AppSelect from '../../components/common/AppSelect.vue'
import Icon from '../../components/common/Icon.vue'
import { apiFetch } from '../../api'
import { platformBadgeClass, roleLabel } from '../../utils'

const props = defineProps<{
  tenantId: string
}>()

const emit = defineEmits<{
  notify: [msg: string, type?: 'info' | 'success' | 'warning' | 'error']
}>()

const loading = ref(true)
const err = ref('')
const orgs = ref<any[]>([])
const members = ref<any[]>([])
const roleOptions = ref<Record<string, string>>({})
const readyServices = ref<any[]>([])
const roleAllowedServices = ref<Record<string, string[]>>({})
const iamDir = ref<any[]>([])
const selectedOrg = ref('all')

const showAdd = ref(false)
const editMember = ref<any | null>(null)
const disableTarget = ref<any | null>(null)
const busy = ref(false)

const form = reactive({
  user_id: '',
  role_code: 'field_operator',
  org_ids: [] as string[],
  service_ids: [] as string[]
})

async function load() {
  loading.value = true
  err.value = ''
  const [mRes, dRes] = await Promise.all([
    apiFetch(`/t/${props.tenantId}/api/members`),
    apiFetch(`/t/${props.tenantId}/api/iam-directory`)
  ])
  loading.value = false
  if (!mRes.ok) {
    err.value = mRes.data?.detail || '仅租户管理员可管理组织与成员'
    return
  }
  orgs.value = mRes.data.orgs || []
  members.value = mRes.data.members || []
  roleOptions.value = mRes.data.role_options || {}
  readyServices.value = mRes.data.ready_services || []
  roleAllowedServices.value = mRes.data.role_allowed_services || {}
  if (dRes.ok) iamDir.value = dRes.data.items || []
}

function isServiceAllowedForRole(sid: string, rc: string): boolean {
  const allow = roleAllowedServices.value[rc]
  if (!allow) return true
  return allow.includes(sid)
}

watch(() => form.role_code, (rc) => {
  const allow = roleAllowedServices.value[rc]
  if (!allow) return
  const allowSet = new Set(allow)
  form.service_ids = form.service_ids.filter((sid) => allowSet.has(sid))
})

onMounted(load)
watch(() => props.tenantId, load)

const iamOptions = computed(() =>
  iamDir.value.map((u) => ({
    value: u.user_id,
    label: `${u.display_name}（${u.department} · ${u.title}）`
  }))
)

const roleSelectOptions = computed(() =>
  Object.entries(roleOptions.value).map(([code, label]) => ({
    value: code,
    label: String(label)
  }))
)

const filteredMembers = computed(() => {
  if (selectedOrg.value === 'all') return members.value
  return members.value.filter((m) => m.all_orgs || (m.org_ids || []).includes(selectedOrg.value))
})

function orgName(oid: string): string {
  return orgs.value.find((o) => o.org_id === oid)?.org_name || oid
}

function isAdminRole(rc: string): boolean {
  return rc === 'l1_tenant_admin' || rc === 'l2_tenant_admin'
}

function openAdd() {
  form.user_id = iamDir.value[0]?.user_id || ''
  form.role_code = 'field_operator'
  form.org_ids = orgs.value[0] ? [orgs.value[0].org_id] : []
  form.service_ids = readyServices.value.filter((s) => ['svc-portal', 'svc-todo', 'svc-maint'].includes(s.service_id)).map((s) => s.service_id)
  showAdd.value = true
}

function openEdit(m: any) {
  editMember.value = m
  form.user_id = m.user_id
  form.role_code = m.role_code
  form.org_ids = [...(m.org_ids || [])]
  const readySet = new Set(readyServices.value.map((s) => s.service_id))
  form.service_ids = (m.service_ids || []).filter((sid: string) => readySet.has(sid))
}

async function saveAdd() {
  if (!form.user_id) return emit('notify', '请选择 IAM 人员', 'warning')
  busy.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/members`, {
    method: 'POST',
    body: JSON.stringify({ ...form })
  })
  busy.value = false
  if (!res.ok) return emit('notify', res.data?.detail || '添加失败', 'error')
  emit('notify', '成员已加入并即时生效（免重登）', 'success')
  showAdd.value = false
  await load()
}

async function saveEdit() {
  if (!editMember.value) return
  busy.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/members/${editMember.value.user_id}`, {
    method: 'PATCH',
    body: JSON.stringify({ role_code: form.role_code, org_ids: form.org_ids, service_ids: form.service_ids })
  })
  busy.value = false
  if (!res.ok) return emit('notify', res.data?.detail || '保存失败', 'error')
  emit('notify', `已更新「${editMember.value.display_name}」授权范围，即时生效（无需对方重登）`, 'success')
  editMember.value = null
  await load()
}

async function confirmDisable() {
  if (!disableTarget.value) return
  busy.value = true
  const res = await apiFetch(`/t/${props.tenantId}/api/members/${disableTarget.value.user_id}/disable`, { method: 'POST' })
  busy.value = false
  if (!res.ok) return emit('notify', res.data?.detail || '停用失败', 'error')
  emit('notify', `已停用「${disableTarget.value.display_name}」，后续请求即时拦截 403`, 'success')
  disableTarget.value = null
  await load()
}
</script>

<template>
  <div>
    <div class="page-head">
      <h1 class="page-title">组织与成员</h1>
      <div class="page-actions">
        <button class="btn" :disabled="loading" @click="load">刷新</button>
        <button v-if="!err" class="btn btn-primary" :disabled="!iamDir.length" @click="openAdd">
          <Icon name="plus" :size="15" /> 添加成员
        </button>
      </div>
    </div>

    <div v-if="err" class="card"><div class="banner banner-warning" style="margin-bottom: 0">{{ err }}</div></div>

    <div v-else class="mem-layout">
      <!-- Left Org Tree -->
      <div class="card" style="padding: 14px">
        <div class="fw-600 mb-3" style="font-size: 13.5px">场站组织树</div>
        <div class="flex-col gap-1">
          <button
            class="org-item"
            :class="{ active: selectedOrg === 'all' }"
            @click="selectedOrg = 'all'"
          >
            全部成员 ({{ members.length }})
          </button>
          <button
            v-for="o in orgs"
            :key="o.org_id"
            class="org-item"
            :class="{ active: selectedOrg === o.org_id }"
            @click="selectedOrg = o.org_id"
          >
            <span>└ {{ o.org_name }}</span>
            <span class="mono text-muted" style="font-size: 11px">{{ o.org_id }}</span>
          </button>
        </div>
      </div>

      <!-- Right Member Table -->
      <div class="card">
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>成员</th><th>角色</th><th>场站范围</th><th>授权服务数</th><th>敏感字段</th><th>状态</th><th>操作</th></tr>
            </thead>
            <tbody>
              <tr v-for="m in filteredMembers" :key="m.user_id">
                <td>
                  <div class="fw-600">{{ m.display_name }} <span v-if="!m.is_demo_preset" class="badge badge-neutral" style="font-size: 11px">目录成员</span></div>
                  <div class="text-muted" style="font-size: 12px">{{ m.department }} · {{ m.title }}</div>
                </td>
                <td><span class="badge badge-info">{{ roleLabel(m.role_code) }}</span></td>
                <td style="max-width: 220px; font-size: 12.5px">
                  <span v-if="m.all_orgs" class="badge badge-tier">全部场站</span>
                  <div v-else class="flex gap-1 wrap">
                    <span v-for="oid in m.org_ids" :key="oid" class="badge badge-neutral">{{ orgName(oid) }}</span>
                    <span v-if="!m.org_ids?.length" class="text-muted">未分配</span>
                  </div>
                </td>
                <td class="mono">{{ m.service_ids?.length || 0 }} 项</td>
                <td>
                  <span class="badge" :class="m.can_view_sensitive ? 'badge-success' : 'badge-neutral'">
                    {{ m.can_view_sensitive ? '可见明文' : '自动脱敏' }}
                  </span>
                </td>
                <td>
                  <span class="badge" :class="m.enabled ? 'badge-success' : 'badge-danger'">
                    {{ m.enabled ? '正常' : '已停用' }}
                  </span>
                </td>
                <td>
                  <div v-if="m.enabled && !isAdminRole(m.role_code)" class="flex gap-2">
                    <button class="btn btn-sm btn-primary" @click="openEdit(m)">编辑权限</button>
                    <button class="btn btn-sm btn-danger" @click="disableTarget = m">停用</button>
                  </div>
                  <span v-else-if="!m.enabled" class="text-muted">已停用</span>
                  <span v-else class="text-muted">管理员受保护</span>
                </td>
              </tr>
              <tr v-if="!filteredMembers.length && !loading">
                <td colspan="7" class="empty-state">当前组织节点下暂无成员。</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- Add Member Modal -->
    <Modal :open="showAdd" title="添加租户成员（来自 IAM 目录）" size="md" @close="showAdd = false">
      <div class="form-group">
        <label class="form-label">选择 IAM 人员</label>
        <AppSelect
          v-model="form.user_id"
          :options="iamOptions"
          placeholder="请选择 IAM 人员"
          aria-label="选择 IAM 人员"
          data-select-id="member-add-user"
        />
      </div>
      <div class="form-group">
        <label class="form-label">1. 赋予租户角色</label>
        <AppSelect
          v-model="form.role_code"
          :options="roleSelectOptions"
          aria-label="赋予租户角色"
          data-select-id="member-add-role"
        />
      </div>
      <div class="form-group">
        <label class="form-label">2. 授权场站范围</label>
        <div class="grid-2" style="gap: 8px">
          <label v-for="o in orgs" :key="o.org_id" style="display: flex; align-items: center; gap: 8px; padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px">
            <input v-model="form.org_ids" type="checkbox" :value="o.org_id" />
            <span>{{ o.org_name }}</span>
          </label>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">3. 授权服务（受角色限制）</label>
        <div class="grid-2" style="gap: 8px">
          <label
            v-for="s in readyServices"
            :key="s.service_id"
            style="display: flex; align-items: center; gap: 6px; padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px"
            :style="{ opacity: isServiceAllowedForRole(s.service_id, form.role_code) ? 1 : 0.45 }"
          >
            <input
              v-model="form.service_ids"
              type="checkbox"
              :value="s.service_id"
              :disabled="!isServiceAllowedForRole(s.service_id, form.role_code)"
            />
            <span>{{ s.service_name }}</span>
            <span class="badge" :class="platformBadgeClass(s.provider_platform)" style="font-size: 10.5px; padding: 1px 5px; margin-left: auto">{{ s.provider_platform || '技术平台' }}</span>
          </label>
        </div>
      </div>
      <template #footer>
        <button class="btn" @click="showAdd = false">取消</button>
        <button class="btn btn-primary" :disabled="busy" @click="saveAdd">确认添加</button>
      </template>
    </Modal>

    <!-- Edit Member Modal -->
    <Modal :open="!!editMember" :title="`编辑成员权限 · ${editMember?.display_name || ''}`" size="md" @close="editMember = null">
      <div class="banner banner-info">
        保存后立即生效，对方无需重新登录。
      </div>
      <div class="form-group">
        <label class="form-label">一、角色（决定敏感字段脱敏策略）</label>
        <AppSelect
          v-model="form.role_code"
          :options="roleSelectOptions"
          aria-label="编辑成员角色"
          data-select-id="member-edit-role"
        />
      </div>
      <div class="form-group">
        <label class="form-label">二、场站数据范围（已勾选 {{ form.org_ids.length }} 个）</label>
        <div class="grid-2" style="gap: 8px">
          <label v-for="o in orgs" :key="o.org_id" style="display: flex; align-items: center; gap: 8px; padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px">
            <input v-model="form.org_ids" type="checkbox" :value="o.org_id" />
            <span>{{ o.org_name }}</span>
          </label>
        </div>
      </div>
      <div class="form-group">
        <label class="form-label">三、服务入口授权（已勾选 {{ form.service_ids.length }} 项 · 受角色白名单约束）</label>
        <div class="grid-2" style="gap: 8px">
          <label
            v-for="s in readyServices"
            :key="s.service_id"
            style="display: flex; align-items: center; gap: 6px; padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px"
            :style="{ opacity: isServiceAllowedForRole(s.service_id, form.role_code) ? 1 : 0.45 }"
          >
            <input
              v-model="form.service_ids"
              type="checkbox"
              :value="s.service_id"
              :disabled="!isServiceAllowedForRole(s.service_id, form.role_code)"
            />
            <span>{{ s.service_name }}</span>
            <span class="badge" :class="platformBadgeClass(s.provider_platform)" style="font-size: 10.5px; padding: 1px 5px; margin-left: auto">{{ s.provider_platform || '技术平台' }}</span>
          </label>
        </div>
      </div>
      <template #footer>
        <button class="btn" @click="editMember = null">取消</button>
        <button class="btn btn-primary" :disabled="busy" @click="saveEdit">保存并即时生效</button>
      </template>
    </Modal>

    <!-- Disable Confirm -->
    <Modal :open="!!disableTarget" title="确认停用成员" size="sm" @close="disableTarget = null">
      <p style="margin: 0">
        确定停用成员 <strong>{{ disableTarget?.display_name }}</strong> 在本租户的访问权限？停用后其下一次请求将被网关即时拦截（403）。
      </p>
      <template #footer>
        <button class="btn" @click="disableTarget = null">取消</button>
        <button class="btn btn-danger" :disabled="busy" @click="confirmDisable">确认停用</button>
      </template>
    </Modal>
  </div>
</template>

<style scoped>
.mem-layout {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.mem-layout > .card {
  min-width: 0;
}
@media (max-width: 1000px) {
  .mem-layout { grid-template-columns: 1fr; }
}
.org-item {
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  padding: 8px 10px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  cursor: pointer;
  text-align: left;
}
.org-item:hover { background: var(--bg-subtle); color: var(--text-primary); }
.org-item.active { background: var(--brand-blue-soft); color: var(--brand-blue); font-weight: 600; }
</style>
