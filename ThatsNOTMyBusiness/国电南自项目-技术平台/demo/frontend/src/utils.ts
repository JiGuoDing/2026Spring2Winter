export function statusLabel(s: string | null | undefined): string {
  const map: Record<string, string> = {
    Active: '运行中',
    Frozen: '已冻结',
    Provisioning: '开通中',
    Archived: '已归档',
    Ready: '已就绪',
    Pending: '待执行',
    PendingApproval: '待审批',
    PendingOps: '待运维处理',
    Completed: '已完成',
    Rejected: '已驳回',
    Cancelled: '已作废',
    Failed: '开通失败',
    Suspended: '已暂停',
    Unsubscribed: '已退订',
    Running: '运行中',
    Stopped: '已休眠',
    External: '外部接入',
    WaitingOps: '等待运维',
    Error: '异常'
  }
  return s ? map[s] || s : '-'
}

export function statusBadgeClass(s: string | null | undefined): string {
  if (!s) return 'badge-neutral'
  if (['Active', 'Ready', 'Completed', 'Running', 'SUCCESS', 'PROXIED_OK', 'READY', 'VERIFIED_NO_DOWNSTREAM'].includes(s)) return 'badge-success'
  if (['Pending', 'PendingApproval', 'PendingOps', 'Provisioning', 'Suspended', 'WaitingOps', 'HANDOFF', 'SUBMITTED'].includes(s)) return 'badge-warning'
  if (['Failed', 'Frozen', 'Rejected', 'Error', 'DENIED', 'FAILED_503', 'FAILED_409'].includes(s)) return 'badge-danger'
  return 'badge-neutral'
}

export function roleLabel(role: string | null | undefined): string {
  const map: Record<string, string> = {
    platform_super_admin: '平台超级管理员',
    security_auditor: '安全审计员',
    l1_tenant_admin: '一级租户管理员',
    l2_tenant_admin: '二级租户管理员',
    field_operator: '场站运维员',
    group_expert: '业务专家',
    tenant_member: '普通成员'
  }
  return role ? map[role] || role : '未知角色'
}

export function actionTypeLabel(t: string | null | undefined): string {
  const map: Record<string, string> = {
    subscribe: '增购服务',
    unsubscribe: '退订服务',
    quota_change: '配额/档位调整'
  }
  return t ? map[t] || t : '-'
}

export function reasonLabel(code: string): string {
  const map: Record<string, string> = {
    TIER_CHANGED: '涉及隔离档位变更',
    POOL_CAPACITY_INSUFFICIENT: '共享池物理余量不足',
    DEDICATED_INFRA_REQUIRED: '需独立数据库/独占基础设施',
    NETWORK_CHANGE_REQUIRED: '需网络隔离或专线变更'
  }
  return map[code] || code
}

export function modeLabel(m: string | null | undefined): string {
  if (m === 'A') return '模式 A · 共享激活'
  if (m === 'B') return '模式 B · 独占部署'
  if (m === 'C') return '模式 C · 外部接入'
  return m || '-'
}

export function platformBadgeClass(p: string | null | undefined): string {
  if (p === '数据平台') return 'badge-plat-data'
  if (p === '人工智能平台') return 'badge-plat-ai'
  if (p === '既有及外部系统') return 'badge-plat-ext'
  return 'badge-plat-tech'
}

export const PROVIDER_PLATFORM_ORDER = ['技术平台', '数据平台', '人工智能平台', '既有及外部系统']

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return '-'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

export function shortHash(h: string | null | undefined, n = 12): string {
  if (!h) return '-'
  return h.length > n ? h.slice(0, n) + '…' : h
}
