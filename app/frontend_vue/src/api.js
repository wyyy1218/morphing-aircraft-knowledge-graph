import axios from 'axios'

const envBaseUrl = import.meta.env.VITE_API_BASE_URL || ''
const baseURL = envBaseUrl || 'http://localhost:8000'
const fallbackBaseURL = envBaseUrl ? '' : 'http://localhost:8001'

export const api = axios.create({
  baseURL,
  timeout: 15000,
})

async function getWithFallback(url, config = {}) {
  try {
    return await api.get(url, config)
  } catch (err) {
    // 503 表示后端已启动但 Neo4j 不可用，不应再请求备用端口（否则会掩盖真实原因并出现 Connection refused）
    const primaryUnreachable = Boolean(!err?.response && fallbackBaseURL)
    const shouldFallback =
      primaryUnreachable && typeof url === 'string' && url.startsWith('/')
    if (!shouldFallback) throw err
    try {
      return await axios.get(`${fallbackBaseURL}${url}`, { ...config, timeout: 15000 })
    } catch {
      throw err
    }
  }
}

function unwrap(res) {
  if (res?.data?.ok) return res.data.data
  throw new Error(res?.data?.detail || 'API 返回异常')
}

export async function getStats() {
  const res = await getWithFallback('/stats')
  return unwrap(res)
}

export async function searchEntity(name, limit = 20) {
  const res = await getWithFallback('/entity/search', { params: { name, limit } })
  return unwrap(res)
}

export async function getNeighbors(name, limit = 80) {
  const res = await getWithFallback(`/entity/${encodeURIComponent(name)}/neighbors`, { params: { limit } })
  return unwrap(res)
}

export async function getPath(entity, limit = 120) {
  const res = await getWithFallback('/path', { params: { entity, limit } })
  return unwrap(res)
}

export async function getEvidence(head, tail, relation = null, limit = 50) {
  const params = { head, tail, limit }
  if (relation) params.relation = relation
  const res = await getWithFallback('/evidence', { params })
  return unwrap(res)
}

