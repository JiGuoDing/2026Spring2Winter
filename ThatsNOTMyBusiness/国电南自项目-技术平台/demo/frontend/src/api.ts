let csrfToken = ''

export function setCsrf(val: string) {
  if (val) csrfToken = val
}

function getCookieCsrf(): string {
  const m = document.cookie.match(/(?:^|;\s*)rs_csrf_token=([^;]+)/)
  return m ? decodeURIComponent(m[1]) : csrfToken
}

export async function apiFetch<T = any>(
  url: string,
  opts: RequestInit = {},
  timeoutMs = 15000
): Promise<{ ok: boolean; status: number; data: T; requestId: string }> {
  const method = (opts.method || 'GET').toUpperCase()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((opts.headers as Record<string, string>) || {})
  }
  if (method !== 'GET' && method !== 'HEAD') {
    const token = getCookieCsrf()
    if (token) headers['X-CSRF-Token'] = token
  }
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const resp = await fetch(url, {
      ...opts,
      method,
      headers,
      credentials: 'same-origin',
      signal: controller.signal
    })
    const requestId = resp.headers.get('X-Request-Id') || ''
    let data: any = null
    try {
      data = await resp.json()
    } catch {
      return {
        ok: false,
        status: resp.status,
        data: { detail: '响应体解析失败或传输中断，本次结果无效' } as any,
        requestId
      }
    }
    return { ok: resp.ok, status: resp.status, data, requestId }
  } catch (err: any) {
    const isAbort = err?.name === 'AbortError'
    return {
      ok: false,
      status: 0,
      data: { detail: isAbort ? '请求超时（15 秒），请检查 SSH 隧道或服务状态' : '网络请求异常，请检查 SSH 隧道连接' } as any,
      requestId: ''
    }
  } finally {
    clearTimeout(timer)
  }
}
