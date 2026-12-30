#!/usr/bin/env node
/**
 * 探测本机 GMR 后端及插件所需的三个接口。
 * 后端未启动时报告 backend down；已启动但接口缺失时报告 endpoint missing。
 */
const BASE = process.env.GMR_BASE_URL || 'http://127.0.0.1:8000'
const PERIOD = process.env.GMR_PERIOD || '1W'
const TOKEN = String(process.env.GMR_API_TOKEN || '').trim()

const endpoints = [
  { name: 'snapshot', path: `/api/snapshot?period=${encodeURIComponent(PERIOD)}` },
  { name: 'liquidity', path: `/api/liquidity/radar?period=${encodeURIComponent(PERIOD)}` },
  { name: 'conclusion', path: `/api/overview/conclusion?period=${encodeURIComponent(PERIOD)}&use_ai=false` },
]

function headers() {
  return {
    Accept: 'application/json',
    ...(TOKEN ? { 'X-GMR-Token': TOKEN } : {}),
  }
}

async function get(path) {
  const response = await fetch(`${BASE}${path}`, { headers: headers() })
  const text = await response.text()
  let json = null
  try { json = text ? JSON.parse(text) : null } catch { json = null }
  return { status: response.status, bytes: Buffer.byteLength(text), json, text }
}

async function main() {
  let health
  try {
    health = await get('/api/health')
  } catch (error) {
    console.log(JSON.stringify({
      ok: false,
      backend: 'down',
      base: BASE,
      error: error instanceof Error ? error.message : String(error),
    }))
    process.exitCode = 2
    return
  }

  if (health.status !== 200) {
    console.log(JSON.stringify({
      ok: false,
      backend: 'down',
      base: BASE,
      healthStatus: health.status,
    }))
    process.exitCode = 2
    return
  }

  const results = []
  let failed = false
  for (const endpoint of endpoints) {
    try {
      const result = await get(endpoint.path)
      const item = {
        name: endpoint.name,
        path: endpoint.path,
        status: result.status,
        bytes: result.bytes,
        ok: result.status === 200,
      }
      if (result.status !== 200) {
        failed = true
        item.detail = result.json?.detail || result.text.slice(0, 200)
      }
      results.push(item)
    } catch (error) {
      failed = true
      results.push({
        name: endpoint.name,
        path: endpoint.path,
        ok: false,
        error: error instanceof Error ? error.message : String(error),
      })
    }
  }

  console.log(JSON.stringify({
    ok: !failed,
    backend: 'up',
    base: BASE,
    period: PERIOD,
    health: health.json,
    results,
  }, null, 2))
  process.exitCode = failed ? 1 : 0
}

await main()
