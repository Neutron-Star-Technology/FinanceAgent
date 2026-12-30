import { useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { apiGet } from '../api/client'
import EChart from '../components/EChart'
import PeriodChangesChart from '../components/PeriodChangesChart'
import { useSettings } from '../store/settings'
import { useDataRefresh } from '../store/refresh'
import { formatPlain, formatValue, signClass } from '../utils/radar'

const PERIODS = ['1D', '1W', '1M', '3M', '6M', '1Y']
const ROLE_LABEL: Record<string, string> = { benchmark: '基准观察', core: '核心产品', proxy: '代理观察', macro: '宏观指标' }
const TF_LABEL: Record<string, string> = { day: '日K', week: '周K', month: '月K' }

export default function ProductDetail() {
  const { productId } = useParams()
  const [sp, setSp] = useSearchParams()
  const period = sp.get('period') || '1W'
  const { settings } = useSettings()
  const dataVersion = useDataRefresh((s) => s.version)
  const redUp = settings.color_scheme !== 'green_up'
  const colorUp = redUp ? '#E5484D' : '#12A594'
  const colorDown = redUp ? '#12A594' : '#E5484D'
  const [detail, setDetail] = useState<any>(null)
  const [hist, setHist] = useState<any>(null)
  const [timeframe, setTimeframe] = useState<'day' | 'week' | 'month'>('day')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!productId) return
    let alive = true
    setError(null)
    Promise.all([
      apiGet(`/api/products/${productId}?period=${period}`),
      apiGet(`/api/products/${productId}/history?limit=${timeframe === 'day' ? 260 : timeframe === 'week' ? 140 : 60}&timeframe=${timeframe}`),
    ])
      .then(([d, h]) => {
        if (alive) {
          setDetail(d)
          setHist(h)
        }
      })
      .catch((e) => alive && setError(e?.message || '加载失败'))
    return () => {
      alive = false
    }
  }, [productId, period, timeframe, settings.simulated_mode, dataVersion])

  const klineOption = useMemo(() => {
    if (!hist?.bars?.length) return null
    const bars = hist.bars
    const series = hist.series || {}
    const dates = bars.map((b: any) => b.date)
    const kdata = bars.map((b: any) => [b.open, b.close, b.low, b.high])
    const vol = bars.map((b: any) => ({
      value: b.volume || 0,
      itemStyle: { color: (b.close ?? 0) >= (b.open ?? 0) ? colorUp : colorDown },
    }))
    const macdBars = (series.hist || []).map((v: number) => ({
      value: v,
      itemStyle: { color: (v || 0) >= 0 ? colorUp : colorDown },
    }))
    return {
      animation: false,
      tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      legend: { top: 0, textStyle: { fontSize: 10 }, data: ['MA5', 'MA20', 'MA60'] },
      grid: [
        { left: 58, right: 18, top: 30, height: 250 },
        { left: 58, right: 18, top: 300, height: 66 },
        { left: 58, right: 18, top: 388, height: 64 },
      ],
      xAxis: [
        { type: 'category', data: dates, gridIndex: 0, axisLabel: { show: false } },
        { type: 'category', data: dates, gridIndex: 1, axisLabel: { show: false } },
        { type: 'category', data: dates, gridIndex: 2, axisLabel: { fontSize: 10, interval: Math.max(0, Math.floor(dates.length / 10)) } },
      ],
      yAxis: [
        { scale: true, gridIndex: 0, axisLabel: { fontSize: 10 } },
        { gridIndex: 1, axisLabel: { fontSize: 9 } },
        { gridIndex: 2, axisLabel: { fontSize: 9 } },
      ],
      series: [
        {
          name: 'K线', type: 'candlestick', data: kdata, xAxisIndex: 0, yAxisIndex: 0,
          itemStyle: { color: colorUp, color0: colorDown, borderColor: colorUp, borderColor0: colorDown },
        },
        { name: 'MA5', type: 'line', data: series.ma5, showSymbol: false, lineStyle: { width: 1, color: '#F59E0B' } },
        { name: 'MA20', type: 'line', data: series.ma20, showSymbol: false, lineStyle: { width: 1, color: '#3B82F6' } },
        { name: 'MA60', type: 'line', data: series.ma60, showSymbol: false, lineStyle: { width: 1, color: '#8B5CF6' } },
        { name: '成交量', type: 'bar', data: vol, xAxisIndex: 1, yAxisIndex: 1 },
        { name: 'MACD', type: 'bar', data: macdBars, xAxisIndex: 2, yAxisIndex: 2 },
        { name: 'DIF', type: 'line', data: series.dif, showSymbol: false, xAxisIndex: 2, yAxisIndex: 2, lineStyle: { width: 1, color: '#F59E0B' } },
        { name: 'DEA', type: 'line', data: series.dea, showSymbol: false, xAxisIndex: 2, yAxisIndex: 2, lineStyle: { width: 1, color: '#3B82F6' } },
      ],
    }
  }, [hist, colorUp, colorDown])

  if (error) return <div className="p-8 text-center text-sm text-red-600">加载失败：{error}</div>
  if (!detail) return <div className="p-8 text-center text-sm text-slate-500">加载中…</div>

  const lb = detail.latest || {}
  const tech = detail.technical || {}
  const macd = tech.macd || {}
  const upCls = (v: any) => (signClass(v, redUp) === 'up' ? 'text-up' : signClass(v, redUp) === 'down' ? 'text-down' : 'text-slate-500')

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-4">
      <div className="mb-3 flex flex-wrap items-center gap-3 text-xs text-slate-500">
        <Link to="/industry" className="hover:underline">← 返回产业雷达</Link>
        <span>/</span>
        <Link to={`/themes/${detail.theme_id}`} className="hover:underline">{detail.theme_name}</Link>
        <span>/</span>
        <span>{detail.product_name}</span>
        <span className="ml-auto flex flex-wrap items-center gap-2">
          <Link to={`/network?center=theme:${detail.theme_id}`} className="btn btn-xs">关联观察（按主题）→</Link>
          <span className="text-[11px] text-slate-400">产品=可观察标的；区间涨跌为价格表现，不等同于产业景气改善。</span>
        </span>
      </div>

      <div className="card mb-3 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-extrabold text-slate-900">{detail.product_name}</h1>
              <span className="text-sm text-slate-400">{detail.ticker}</span>
              <span className="badge bg-slate-100 text-slate-500 border border-slate-200">{detail.exchange} · {detail.market_type}</span>
              {detail.is_proxy && <span className="badge badge-proxy">代理观察</span>}
              {detail.benchmark_flag && <span className="badge border border-blue-200 bg-blue-50 text-blue-600">基准观察</span>}
              <span className="badge bg-indigo-50 text-indigo-600 border border-indigo-200">{ROLE_LABEL[detail.product_role] || detail.product_role}</span>
              {detail.product_tier === 'extended' && <span className="badge bg-violet-50 text-violet-600 border border-violet-200">扩展观察</span>}
              {detail.data_status === 'simulated' && <span className="badge badge-sim">模拟数据</span>}
              {detail.data_status === 'missing' && <span className="badge bg-red-50 text-red-600 border border-red-200">数据缺失</span>}
            </div>
            <p className="mt-1 text-sm text-slate-500">
              {detail.theme_name} / {detail.sub_theme_name} · 币种 {detail.currency} · 单位 {detail.quote_unit}
              {detail.weight !== null && detail.weight !== undefined && <> · 权重 {Number(detail.weight).toFixed(2)}%</>}
            </p>
            {detail.notes && <p className="mt-1 text-xs text-orange-600">{detail.notes}</p>}
          </div>
          <div className="seg">
            {PERIODS.map((p) => (
              <button key={p} className={period === p ? 'active' : ''} onClick={() => setSp({ period: p })}>{p}</button>
            ))}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-6">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">最新价（{lb.date || '—'}）</div>
            <div className="mt-1 text-xl font-extrabold">{lb.close !== null && lb.close !== undefined ? formatPlain(lb.close) : '—'}</div>
            <div className={`text-xs ${upCls(lb.pct_chg)}`}>当日 {formatValue(lb.pct_chg, '%')}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">涨跌幅（{period}）</div>
            <div className={`mt-1 text-xl font-extrabold ${upCls(detail.return_rate)}`}>{formatValue(detail.return_rate, '%')}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">趋势状态</div>
            <div className="mt-1 text-xl font-extrabold">{detail.trend_label || '数据不足'}</div>
            <div className="text-xs text-slate-500">评分 {detail.trend_score !== null && detail.trend_score !== undefined ? Number(detail.trend_score).toFixed(2) : '—'}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">20日年化波动率</div>
            <div className="mt-1 text-xl font-extrabold">{detail.volatility !== null && detail.volatility !== undefined ? `${Number(detail.volatility).toFixed(2)}%` : '—'}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">Z-score（{period}）</div>
            <div className="mt-1 text-xl font-extrabold">{detail.z_score !== null && detail.z_score !== undefined ? Number(detail.z_score).toFixed(2) : '—'}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">成交量变化 / 持仓变化</div>
            <div className="mt-1 text-sm font-bold">{formatValue(detail.volume_change, '%')}</div>
            <div className="text-xs text-slate-500">持仓：{detail.open_interest_change !== null && detail.open_interest_change !== undefined ? formatValue(detail.open_interest_change, '%') : '数据不可用/不适用'}</div>
          </div>
        </div>
      </div>

      <div className="card mb-3 p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-700">K 线 / 成交量 / MACD（{TF_LABEL[timeframe]} · 近 {hist?.bars?.length || 0} 根）</h2>
          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-500">K线周期</span>
            <div className="seg">
              {(['day', 'week', 'month'] as const).map((tf) => (
                <button key={tf} className={timeframe === tf ? 'active' : ''} onClick={() => setTimeframe(tf)}>{TF_LABEL[tf]}</button>
              ))}
            </div>
            <span className="text-[11px] text-slate-400">数据源：{(detail.sources || []).map((s: any) => `${s.source_id}:${s.source_symbol}`).join('、') || '—'}</span>
          </div>
        </div>
        {klineOption ? <EChart option={klineOption} height={480} /> : <div className="py-16 text-center text-xs text-slate-400">暂无 K 线数据（可能为快照累积型标的或数据缺失）</div>}
      </div>

      <div className="card mb-3 p-4">
        <PeriodChangesChart level="product" id={productId || ''} period={period} />
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <div className="card p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-700">区间涨跌幅</h2>
          <table className="table-base w-full">
            <thead><tr>{PERIODS.map((k) => <th key={k}>{k}</th>)}</tr></thead>
            <tbody>
              <tr>
                {PERIODS.map((k) => (
                  <td key={k} className={`text-base font-bold ${upCls(detail.returns?.[k])}`}>{formatValue(detail.returns?.[k], '%')}</td>
                ))}
              </tr>
            </tbody>
          </table>
          <h2 className="mb-2 mt-4 text-sm font-bold text-slate-700">技术指标</h2>
          <div className="grid grid-cols-3 gap-2 text-xs text-slate-600">
            <div className="rounded border border-slate-200 p-2">MA5<br /><b>{tech.ma5 !== null && tech.ma5 !== undefined ? Number(tech.ma5).toFixed(2) : '—'}</b></div>
            <div className="rounded border border-slate-200 p-2">MA20<br /><b>{tech.ma20 !== null && tech.ma20 !== undefined ? Number(tech.ma20).toFixed(2) : '—'}</b></div>
            <div className="rounded border border-slate-200 p-2">MA60<br /><b>{tech.ma60 !== null && tech.ma60 !== undefined ? Number(tech.ma60).toFixed(2) : '—'}</b></div>
            <div className="rounded border border-slate-200 p-2">RSI14<br /><b>{tech.rsi14 !== null && tech.rsi14 !== undefined ? Number(tech.rsi14).toFixed(2) : '—'}</b></div>
            <div className="rounded border border-slate-200 p-2">MACD DIF/DEA<br /><b>{macd.dif ?? '—'} / {macd.dea ?? '—'}</b></div>
            <div className="rounded border border-slate-200 p-2">MACD 柱<br /><b>{macd.hist ?? '—'}</b></div>
          </div>
        </div>

        <div className="card p-4">
          <h2 className="mb-2 text-sm font-bold text-slate-700">基本信息与数据状态</h2>
          <table className="w-full text-sm">
            <tbody>
              {[
                ['所属主题', `${detail.theme_name}（${detail.theme_id}） / ${detail.sub_theme_name}`],
                ['资产类型', `${detail.market_type} / ${detail.asset_type}`],
                ['数据状态', detail.data_status === 'simulated' ? '模拟数据（simulated）' : detail.data_status === 'missing' ? '数据缺失' : '真实公开延迟源（delayed）'],
                ['成交量 / 持仓量', `${lb.volume ?? '—'} / ${lb.open_interest ?? '—'}`],
                ['样本数', `${detail.bars_count} 个交易日`],
                ['备注', detail.notes || '—'],
              ].map(([k, v]) => (
                <tr key={k as string}><th className="w-28 py-1 text-left text-xs font-medium text-slate-400">{k}</th><td className="py-1 text-slate-700">{v}</td></tr>
              ))}
            </tbody>
          </table>
          <h2 className="mb-1 mt-3 text-sm font-bold text-slate-700">相关产品</h2>
          <div className="flex flex-wrap gap-1.5">
            {(detail.related_products || []).map((r: any) => (
              <Link key={r.product_id} to={`/products/${r.product_id}`} className="rounded-md border border-slate-200 px-2 py-1 text-xs hover:bg-slate-50">
                {r.product_name}
              </Link>
            ))}
            {(detail.related_products || []).length === 0 && <span className="text-xs text-slate-400">暂无</span>}
          </div>
          {(detail.industry_chain || []).length > 0 && (
            <>
              <h2 className="mb-1 mt-3 text-sm font-bold text-slate-700">产业链关联主题</h2>
              <ul className="space-y-1 text-xs text-slate-600">
                {detail.industry_chain.map((c: any, i: number) => (
                  <li key={i}><Link to={`/themes/${c.theme_id}`} className="font-medium text-slate-800 hover:underline">{c.theme_name}</Link>：{c.label}（{c.relation_type}）</li>
                ))}
              </ul>
            </>
          )}
          {(detail.cross_theme_links || []).length > 0 && (
            <div className="mt-2 text-xs text-violet-600">
              跨主题关联：{(detail.cross_theme_links || []).map((l: any) => `${l.theme_name}/${l.sub_name}`).join('、')}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
