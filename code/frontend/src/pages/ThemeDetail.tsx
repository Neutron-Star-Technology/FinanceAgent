import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api/client'
import ReplayBar from '../components/ReplayBar'
import EChart from '../components/EChart'
import PeriodChangesChart from '../components/PeriodChangesChart'
import { useSettings } from '../store/settings'
import { useDataRefresh } from '../store/refresh'
import { formatPlain, formatValue, signClass } from '../utils/radar'

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']
const TF_LABEL: Record<string, string> = { day: '按日', week: '按周', month: '按月' }

export default function ThemeDetail() {
  const { themeId } = useParams()
  const navigate = useNavigate()
  const [sp, setSp] = useSearchParams()
  const period = sp.get('period') || '1W'
  const asOf = sp.get('as_of') || ''
  const setAsOf = (v: string | null) => {
    const next = new URLSearchParams(sp)
    if (v) next.set('as_of', v); else next.delete('as_of')
    setSp(next, { replace: true })
  }
  const { settings } = useSettings()
  const dataVersion = useDataRefresh((s) => s.version)
  const redUp = settings.color_scheme !== 'green_up'
  const colorUp = redUp ? '#E5484D' : '#12A594'
  const colorDown = redUp ? '#12A594' : '#E5484D'
  const [data, setData] = useState<any>(null)
  const [timeframe, setTimeframe] = useState<'day' | 'week' | 'month'>('day')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!themeId) return
    let alive = true
    setLoading(true)
    setError(null)
    apiGet(`/api/themes/${themeId}?period=${period}&timeframe=${timeframe}${asOf ? `&as_of=${encodeURIComponent(asOf)}` : ''}`)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e?.message || '加载失败'))
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [themeId, period, timeframe, asOf, settings.simulated_mode, dataVersion])

  const indexOption = useMemo(() => {
    const idx = data?.theme_index || []
    if (!idx.length) return null
    return {
      animation: false,
      tooltip: { trigger: 'axis' },
      grid: { left: 52, right: 20, top: 24, bottom: 34 },
      xAxis: { type: 'category', data: idx.map((x: any) => x.date), axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', scale: true, axisLabel: { fontSize: 10 } },
      series: [{
        type: 'line', data: idx.map((x: any) => x.value), smooth: true, showSymbol: false,
        lineStyle: { color: colorUp, width: 2 }, areaStyle: { color: colorUp, opacity: 0.08 },
      }],
    }
  }, [data, colorUp])

  const barOption = useMemo(() => {
    const list = (data?.ranking || []).filter((p: any) => p.value !== null)
    if (!list.length) return null
    return {
      animation: false,
      tooltip: { trigger: 'axis' },
      grid: { left: 90, right: 30, top: 16, bottom: 24 },
      xAxis: { type: 'value', axisLabel: { fontSize: 10, formatter: '{value}%' } },
      yAxis: { type: 'category', data: list.map((p: any) => p.product_name).reverse(), axisLabel: { fontSize: 11 } },
      series: [{
        type: 'bar', barMaxWidth: 18,
        data: list.map((p: any) => ({
          value: p.value,
          itemStyle: { color: p.value > 0 ? colorUp : p.value < 0 ? colorDown : '#94A3B8', borderRadius: 3 },
        })).reverse(),
      }],
    }
  }, [data, colorUp, colorDown])

  if (loading && !data) return <div className="p-8 text-center text-sm text-slate-500">加载中…</div>
  if (error) return <div className="p-8 text-center text-sm text-red-600">加载失败：{error}</div>
  if (!data) return null

  const statusColor: Record<string, string> = {
    强势上涨: 'text-red-600', 温和上涨: 'text-red-500', 震荡: 'text-slate-600',
    温和下跌: 'text-teal-600', 强势下跌: 'text-teal-700', 趋势反转: 'text-violet-600',
    异常波动: 'text-amber-600', 数据不足: 'text-slate-400',
  }

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-4">
      <ReplayBar asOf={asOf || null} onChange={setAsOf} />
      <div className="mb-3 flex flex-wrap items-center gap-3 text-xs text-slate-500">
        <Link to="/industry" className="hover:underline">← 返回产业雷达</Link>
        <span>/</span>
        <span>主题详情</span>
        <span>{data.theme_id}</span>
        <span className="ml-auto flex flex-wrap items-center gap-2">
          <Link to={`/network?center=theme:${data.theme_id}`} className="btn btn-xs">查看关联观察 →</Link>
          <span className="text-[11px] text-slate-400">涨跌幅为价格表现，不代表经济景气度改善；主题为产业集合，非可交易标的。</span>
        </span>
      </div>

      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-2xl font-extrabold text-slate-900">{data.theme_name}</h1>
              <span className="badge bg-slate-100 text-slate-500 border border-slate-200">{data.theme_id}</span>
              <span className={`badge ${statusColor[data.status] || ''} bg-slate-50 border border-slate-200`}>{data.status}</span>
              {settings.simulated_mode === 'true' && <span className="badge badge-sim">模拟数据</span>}
            </div>
            <p className="mt-1 text-sm text-slate-500">{data.description}</p>
            <p className="mt-1 text-xs text-slate-400">{data.status_reason}</p>
          </div>
          <div className="seg">
            {PERIODS.map((p) => (
              <button key={p} className={period === p ? 'active' : ''} onClick={() => setSp({ period: p })}>{p}</button>
            ))}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-6">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">涨跌幅（{period}）</div>
            <div className={`mt-1 text-xl font-extrabold ${signClass(data.value, redUp) === 'up' ? 'text-up' : signClass(data.value, redUp) === 'down' ? 'text-down' : ''}`}>
              {formatValue(data.value, '%')}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">趋势评分 / 标签</div>
            <div className="mt-1 text-xl font-extrabold">{data.trend_score !== null ? Number(data.trend_score).toFixed(2) : '—'}</div>
            <div className="text-xs text-slate-500">{data.trend_label || '数据不足'}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">覆盖率 / 产品数</div>
            <div className="mt-1 text-xl font-extrabold">{Math.round((data.coverage || 0) * 100)}%</div>
            <div className="text-xs text-slate-500">{data.product_count} 个核心产品</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">20日年化波动率</div>
            <div className="mt-1 text-xl font-extrabold">{data.volatility !== null ? `${Number(data.volatility).toFixed(2)}%` : '—'}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">1M / 3M 表现</div>
            <div className="mt-1 flex items-baseline gap-2 text-sm font-bold">
              <span className={signClass(data.ret_1m, redUp) === 'up' ? 'text-up' : 'text-down'}>{formatValue(data.ret_1m, '%')}</span>
              <span className="text-slate-300">/</span>
              <span className={signClass(data.ret_3m, redUp) === 'up' ? 'text-up' : 'text-down'}>{formatValue(data.ret_3m, '%')}</span>
            </div>
            <div className="text-[11px] text-slate-400">近 / 中长期</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">产品表现极差（{period}）</div>
            <div className="mt-1 text-xl font-extrabold">{data.dispersion !== null ? `${Number(data.dispersion).toFixed(2)}pct` : '—'}</div>
          </div>
        </div>
      </div>

      <div className="grid gap-3 lg:grid-cols-3">
        <div className="card p-4 lg:col-span-2">
          <div className="mb-2 flex items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-700">主题综合走势（{TF_LABEL[timeframe]}回看 · 加权归一化，起点=100）</h2>
            <div className="flex items-center gap-2">
              <span className="text-xs text-slate-500">回看粒度</span>
              <div className="seg">
                {(['day', 'week', 'month'] as const).map((tf) => (
                  <button key={tf} className={timeframe === tf ? 'active' : ''} onClick={() => setTimeframe(tf)}>{TF_LABEL[tf]}</button>
                ))}
              </div>
            </div>
          </div>
          {indexOption ? <EChart option={indexOption} height={260} /> : <div className="py-10 text-center text-xs text-slate-400">暂无走势数据</div>}
        </div>
        <div className="card p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-700">核心产品排名（{period} 涨跌幅）</h2>
          {barOption ? <EChart option={barOption} height={260} /> : <div className="py-10 text-center text-xs text-slate-400">暂无数据</div>}
        </div>
      </div>

      <div className="card mt-3 p-4">
        <PeriodChangesChart level="theme" id={themeId || ''} period={period} />
      </div>

      <div className="card mt-3 overflow-x-auto p-4">
        <h2 className="mb-2 text-sm font-bold text-slate-700">默认核心产品明细</h2>
        <table className="table-base w-full">
          <thead>
            <tr>
              <th>产品</th><th>二级分类</th><th>权重</th><th>{period}</th>
              <th>1D</th><th>1W</th><th>1M</th><th>3M</th><th>6M</th><th>1Y</th>
              <th>趋势</th><th>Z-score</th><th>波动率</th><th>最新价</th>
            </tr>
          </thead>
          <tbody>
            {(data.products || []).map((p: any) => (
              <tr key={p.product_id}>
                <td>
                  <Link to={`/products/${p.product_id}`} className="font-medium text-slate-800 hover:text-blue-600 hover:underline">
                    {p.product_name}
                  </Link>
                  <span className="ml-1 text-xs text-slate-400">{p.ticker}</span>
                  {p.is_proxy && <span className="badge badge-proxy ml-1">代理</span>}
                  {p.benchmark_flag && <span className="badge ml-1 border border-blue-200 bg-blue-50 text-blue-600">基准</span>}
                </td>
                <td className="text-slate-500">{p.sub_theme_name}</td>
                <td>{p.weight.toFixed(2)}%</td>
                <td className={`font-bold ${signClass(p.value, redUp) === 'up' ? 'text-up' : signClass(p.value, redUp) === 'down' ? 'text-down' : ''}`}>{formatValue(p.value, '%')}</td>
                {PERIODS.map((k) => (
                  <td key={k} className={signClass(p.returns?.[k], redUp) === 'up' ? 'text-up' : signClass(p.returns?.[k], redUp) === 'down' ? 'text-down' : 'text-slate-400'}>
                    {formatValue(p.returns?.[k], '%')}
                  </td>
                ))}
                <td>{p.trend_label || '数据不足'}</td>
                <td>{p.z_score !== null && p.z_score !== undefined ? Number(p.z_score).toFixed(2) : '—'}</td>
                <td>{p.volatility !== null && p.volatility !== undefined ? `${Number(p.volatility).toFixed(1)}%` : '—'}</td>
                <td>{formatPlain(p.latest_close)}</td>
              </tr>
            ))}
            {(data.products || []).length === 0 && (
              <tr><td colSpan={14} className="py-6 text-center text-slate-400">该主题暂无默认核心产品</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="mt-3 grid gap-3 lg:grid-cols-3">
        <div className="card p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-700">异常信号</h2>
          {(data.anomalies || []).length ? (
            <ul className="space-y-1 text-sm">
              {data.anomalies.map((a: any) => (
                <li key={a.product_id} className="text-slate-700">
                  <Link to={`/products/${a.product_id}`} className="font-medium hover:underline">{a.product_name}</Link>
                  <span className="ml-2 text-xs text-amber-600">{a.reason}</span>
                </li>
              ))}
            </ul>
          ) : <div className="text-xs text-slate-400">暂无异常波动信号</div>}
        </div>
        <div className="card p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-700">相关主题</h2>
          {(data.related_themes || []).length ? (
            <ul className="space-y-1 text-sm">
              {data.related_themes.map((r: any) => (
                <li key={r.theme_id} className="text-slate-700">
                  <Link to={`/themes/${r.theme_id}`} className="font-medium hover:underline">{r.theme_name}</Link>
                  <span className="ml-2 text-xs text-slate-400">{r.label}（{r.relation_type}）</span>
                </li>
              ))}
            </ul>
          ) : <div className="text-xs text-slate-400">暂无关联主题</div>}
        </div>
        <div className="card p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-700">扩展观察产品 / 结构</h2>
          <div className="mb-2 text-xs text-slate-500">二级分类：{data.sub_themes?.map((s: any) => s.theme_name).join('、') || '—'}</div>
          {(data.extended_products || []).length ? (
            <ul className="space-y-1 text-sm">
              {data.extended_products.map((p: any) => (
                <li key={p.product_id}>
                  <Link to={`/products/${p.product_id}`} className="text-slate-700 hover:underline">{p.product_name}</Link>
                  <span className="ml-1 text-xs text-slate-400">{p.ticker}</span>
                </li>
              ))}
            </ul>
          ) : <div className="text-xs text-slate-400">无扩展观察产品</div>}
        </div>
      </div>
      <div className="mt-3 text-right text-xs">
        <button className="btn btn-xs" onClick={() => navigate('/themes')}>前往主题管理</button>
      </div>
    </div>
  )
}
