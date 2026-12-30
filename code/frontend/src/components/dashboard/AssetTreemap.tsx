import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import EChart from '../EChart'

function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]
}

export function scoreTint(score: number | null | undefined, redUp: boolean): string {
  if (score === null || score === undefined || Number.isNaN(Number(score))) return '#CBD5E1'
  const n = Number(score)
  const base = (n >= 0) === redUp ? [229, 72, 77] : [18, 165, 148]
  const strength = Math.min(1, Math.abs(n) / 60)
  const factor = 0.12 + 0.68 * strength
  const mix = base.map((c) => Math.round(255 + (c - 255) * factor))
  return `rgb(${mix[0]},${mix[1]},${mix[2]})`
}

export default function AssetTreemap({ data, loading, error, redUp, colorUp, colorDown, onRetry }: {
  data: any; loading?: boolean; error?: string | null; redUp: boolean; colorUp: string; colorDown: string; onRetry?: () => void
}) {
  const navigate = useNavigate()
  const [viewFilter, setViewFilter] = useState<'all' | 'strong' | 'weak'>('all')
  const [expandedClass, setExpandedClass] = useState<string | null>(null)

  const classes = useMemo(() => {
    const list = data?.classes || []
    if (viewFilter === 'all') return list
    return list.map((c: any) => ({
      ...c,
      children: c.children.filter((ch: any) => (viewFilter === 'strong' ? (ch.score ?? -1) > 0 : (ch.score ?? 1) < 0)),
    })).filter((c: any) => c.children.length > 0)
  }, [data, viewFilter])

  const option = useMemo(() => {
    if (!data) return null
    if (!classes.length) {
      return {
        animation: false,
        title: { text: '当前筛选条件下暂无资产数据（不绘制虚假数值）', left: 'center', top: 'middle', textStyle: { fontSize: 12, color: '#64748B', fontWeight: 'normal' } },
      }
    }
    const nodes = classes.map((c: any) => {
      if (!c.children.length) {
        return {
          name: c.name, value: 1, id: c.id, isEmpty: true, empty_reason: c.empty_reason || '暂无标的',
          itemStyle: { color: '#E2E8F0', borderColor: '#fff', borderWidth: 2, gapWidth: 2 },
          label: { show: true, formatter: `{b}\n待接入/数据不足`, fontSize: 10, color: '#475569', lineHeight: 14 },
        }
      }
      return {
        name: c.name, id: c.id, score: c.score, data_status: c.data_status, isEmpty: false,
        itemStyle: { color: scoreTint(c.score, redUp), borderColor: '#fff', borderWidth: 3, gapWidth: 3 },
        upperLabel: { show: true, height: 22, formatter: `{b}  ${c.score !== null ? (c.score >= 0 ? '+' : '') + c.score : '—'}（${c.valid_count}/${c.total_count}）`, fontSize: 10, color: '#0F172A' },
        children: c.children.map((ch: any) => ({
          name: ch.name, value: 1, id: ch.id, detail_url: ch.detail_url,
          score: ch.score, raw_text: ch.raw_text, raw_unit: ch.raw_unit, has_data: ch.has_data,
          data_status: ch.data_status, indicator_type: ch.indicator_type, region: ch.region,
          currency: ch.currency, unit: ch.unit, last_date: ch.last_date, source: ch.source,
          percentile: ch.percentile, latest_close: ch.latest_close, status: ch.status,
          is_proxy: ch.is_proxy, proxy_description: ch.proxy_description, direction_text: ch.direction_text,
          itemStyle: { color: ch.has_data ? scoreTint(ch.score, redUp) : '#E2E8F0', borderColor: '#fff', borderWidth: 1.5, gapWidth: 1.5 },
          label: {
            show: true, fontSize: 10, lineHeight: 13, color: ch.has_data ? '#0F172A' : '#64748B',
            formatter: ch.has_data
              ? `{n|${ch.name}}\n{s|评分 ${ch.score >= 0 ? '+' : ''}${ch.score} · ${ch.raw_text || '—'}}`
              : `{n|${ch.name}}\n{s|${ch.status}}`,
            rich: { n: { fontSize: 10, fontWeight: 600, color: ch.has_data ? '#0F172A' : '#64748B' }, s: { fontSize: 9, color: ch.has_data ? '#334155' : '#94A3B8' } },
          },
        })),
      }
    })
    return {
      animation: false,
      tooltip: {
        formatter: (p: any) => {
          const d = p.data || {}
          if (d.isEmpty) return `<b>${d.name}</b><br/>待接入/数据不足：${d.empty_reason || ''}<br/>不按 0 处理`
          if (d.detail_url || d.id && !d.children) {
            return `<b>${d.name}</b> ${d.direction_text ? `（${d.direction_text}）` : ''}<br/>标准化评分：<b>${d.has_data ? `${d.score >= 0 ? '+' : ''}${d.score}` : '—'}</b>（-100~+100）`
              + `<br/>原始变化：<b>${d.raw_text || '—'}</b>（${d.unit || ''}，类型 ${d.indicator_type}）`
              + `<br/>历史分位：${d.percentile !== null && d.percentile !== undefined ? `${d.percentile}%` : '—'} · 最新价/值：${d.latest_close ?? '—'}`
              + `<br/>数据状态：${d.data_status} · 数据至 ${d.last_date || '—'} · 来源 ${d.source || '—'}`
              + (d.is_proxy ? `<br/>代理：${d.proxy_description || '是'}` : '')
              + `<br/><span style="color:#64748B">点击打开资产详情 · 面积=标的数量（非市值）</span>`
          }
          return `<b>${d.name || p.name}</b><br/>标准化评分均值：${d.score ?? '—'} · 标的数：${d.value ?? '—'}（面积口径）`
        },
      },
      series: [{
        type: 'treemap', roam: false, nodeClick: 'zoomToNode', breadcrumb: {
          show: true, bottom: 4, height: 16, itemStyle: { color: '#F1F5F9', borderColor: '#CBD5E1', textStyle: { fontSize: 10, color: '#334155' } },
        },
        top: 4, left: 4, right: 4, bottom: 26,
        leafDepth: 2,
        label: { show: true },
        upperLabel: { show: true },
        itemStyle: { borderColor: '#fff', borderWidth: 2, gapWidth: 2 },
        levels: [{ itemStyle: { borderColor: '#fff', borderWidth: 3, gapWidth: 3 } }],
        data: nodes,
      }],
    }
  }, [data, classes, redUp])

  const allItems = useMemo(() => {
    const list: any[] = []
    ;(data?.classes || []).forEach((c: any) => c.children.forEach((ch: any) => list.push({ ...ch, class_name: c.name })))
    return list
  }, [data])

  return (
    <div className="card p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-bold text-slate-800">资产价格强弱地图（Treemap）</h2>
        <span className="badge border border-slate-200 bg-slate-50 text-slate-600">标准化评分着色</span>
        <span className="text-[11px] text-slate-500">面积=已配置标的数量（不代表市值/权重）· 点击大类色块展开子标的，点击标的进入原资产详情页</span>
        <div className="ml-auto flex items-center gap-2 text-xs">
          <div className="seg">
            <button className={viewFilter === 'all' ? 'active' : ''} onClick={() => setViewFilter('all')}>全部</button>
            <button className={viewFilter === 'strong' ? 'active' : ''} onClick={() => setViewFilter('strong')}>最强（评分&gt;0）</button>
            <button className={viewFilter === 'weak' ? 'active' : ''} onClick={() => setViewFilter('weak')}>最弱（评分&lt;0）</button>
          </div>
          <button className="btn btn-xs" onClick={() => { setViewFilter('all'); setExpandedClass(null); onRetry?.() }} title="仅重置本模块（最强/最弱筛选与展开状态；不影响顶部全局筛选）">重置本模块</button>
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
        <span>图例：颜色 = 标准化评分（-100~+100）</span>
        <span className="inline-flex items-center gap-1">
          <span className="inline-block h-2.5 w-8 rounded" style={{ background: `linear-gradient(90deg, ${colorDown} 0%, #F1F5F9 50%, ${colorUp} 100%)` }} />
          <span>{redUp ? '绿=偏弱' : '红=偏弱'} · 灰=近零 · {redUp ? '红=偏强' : '绿=偏强'}</span>
        </span>
        <span className="inline-flex items-center gap-1"><span className="inline-block h-3 w-3 rounded-sm bg-slate-300" /> 缺失/样本不足（不按 0 着色）</span>
        {data && <span>共 {data.totals?.classes} 个大类 · {data.totals?.instruments} 个标的 · 有效评分 {data.totals?.valid} · 缺失/不足 {data.totals?.missing_or_insufficient}</span>}
        {loading && <span className="text-blue-500">更新中…</span>}
      </div>
      {data?.filters && (data.filters.region !== '全部' || data.filters.class_id !== '全部' || data.filters.indicator_type !== '全部' || (data.filters.data_status && data.filters.data_status !== 'all')) && (
        <div className="mt-1 text-[11px] text-blue-700">
          顶部筛选生效：地区 {data.filters.region} · 大类 {data.filters.class_id} · 指标类型 {data.filters.indicator_type} · 数据状态 {data.filters.data_status}
        </div>
      )}

      {error ? (
        <div className="flex h-[360px] flex-col items-center justify-center gap-2 text-xs text-red-600">
          <div>资产地图加载失败：{error}</div>
          <button className="btn btn-xs" onClick={onRetry}>重试</button>
        </div>
      ) : !option ? (
        <div className="flex h-[360px] items-center justify-center text-xs text-slate-400">加载资产地图中…</div>
      ) : (
        <div className="relative">
          {loading && <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/50 text-xs text-slate-500">更新中…</div>}
          <EChart
            option={option}
            height={470}
            onClick={(p: any) => {
              const d = p?.data
              if (d?.detail_url) navigate(d.detail_url)
            }}
          />
        </div>
      )}

      <div className="mt-1 grid gap-1.5 text-[10.5px] leading-relaxed text-slate-500 md:grid-cols-2">
        <div>评分口径：{data?.legend?.score || '原始变化相对自身近 250 期同口径波动 Z 分数映射 tanh(Z/2)×100；收益率上行按反向评分；样本不足留空'}（版本 {data?.method_version || 'score_v1'}）</div>
        <div>原始单位保留：利率类为 bp（收益率变动）、商品/ETF 为 %；详见悬停与资产详情，不混算原始值。</div>
      </div>

      <details className="mt-2 rounded-lg border border-slate-200 bg-slate-50/50 p-2 text-[11px] text-slate-600">
        <summary className="cursor-pointer font-semibold text-slate-700">可访问性数据列表 / 全部标的一览（{allItems.length} 个；点击展开表格）</summary>
        <div className="mt-2 max-h-[260px] overflow-auto">
          <table className="table-base w-full">
            <thead><tr><th>大类</th><th>标的</th><th>评分</th><th>原始变化</th><th>类型</th><th>地区</th><th>数据状态</th><th>数据至</th></tr></thead>
            <tbody>
              {allItems.map((x) => (
                <tr key={x.id}>
                  <td className="text-xs text-slate-500">{x.class_name}</td>
                  <td><Link className="text-blue-700 hover:underline" to={x.detail_url}>{x.name}</Link></td>
                  <td>{x.has_data ? `${x.score >= 0 ? '+' : ''}${x.score}` : '—'}</td>
                  <td>{x.raw_text || '—'}</td>
                  <td>{x.indicator_type}</td>
                  <td>{x.region}</td>
                  <td>{x.status}</td>
                  <td>{x.last_date || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      {expandedClass && <div className="sr-only">{expandedClass}</div>}
    </div>
  )
}
