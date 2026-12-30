export interface ApiEnvelope<T> {
  data: T
  timestamp: string
  source: string
  status: string
  metadata: Record<string, any>
}

function authHeaders(): Record<string, string> {
  let token = ''
  try { token = (localStorage.getItem('gmr_api_token') || '').trim() } catch { token = '' }
  const env = (import.meta as any).env?.VITE_GMR_API_TOKEN
  if (!token && typeof env === 'string') token = env.trim()
  return token ? { 'X-GMR-Token': token } : {}
}

async function handle<T>(res: Response): Promise<T> {
  let body: any = null
  try {
    body = await res.json()
  } catch {
    body = null
  }
  if (!res.ok) {
    const msg = body?.detail || (res.status === 401 ? '未授权：请在系统设置填写 API 访问令牌（GMR_API_TOKEN）' : `请求失败（HTTP ${res.status}）`)
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg))
  }
  return (body?.data !== undefined ? body.data : body) as T
}

export async function apiGet<T = any>(path: string, opts?: { signal?: AbortSignal }): Promise<T> {
  const res = await fetch(path, { headers: authHeaders(), signal: opts?.signal })
  return handle<T>(res)
}

export async function apiSend<T = any>(path: string, method: string, body?: any): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  return handle<T>(res)
}

export const apiPut = <T = any>(p: string, b?: any) => apiSend<T>(p, 'PUT', b)
export const apiPost = <T = any>(p: string, b?: any) => apiSend<T>(p, 'POST', b)
export const apiDelete = <T = any>(p: string) => apiSend<T>(p, 'DELETE')
