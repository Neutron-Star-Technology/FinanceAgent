import { useEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import TopBar from './components/TopBar'
import Dashboard from './pages/Dashboard'
import FundAllocation from './pages/FundAllocation'
import FundFlows from './pages/FundFlows'
import HistoryTrend from './pages/HistoryTrend'
import InstrumentDetail from './pages/InstrumentDetail'
import Liquidity from './pages/Liquidity'
import MarketDashboard from './pages/MarketDashboard'
import Network from './pages/Network'
import Overview from './pages/Overview'
import ProductDetail from './pages/ProductDetail'
import Review from './pages/Review'
import Settings from './pages/Settings'
import ThemeDetail from './pages/ThemeDetail'
import ThemesAdmin from './pages/ThemesAdmin'
import { useSettings } from './store/settings'

export default function App() {
  const load = useSettings((s) => s.load)
  useEffect(() => {
    load()
  }, [load])
  return (
    <div className="min-h-full">
      <TopBar />
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/dashboard" element={<MarketDashboard />} />
        <Route path="/industry" element={<Dashboard />} />
        <Route path="/fund-flows" element={<FundFlows />} />
        <Route path="/fund-allocation" element={<FundAllocation />} />
        <Route path="/liquidity" element={<Liquidity />} />
        <Route path="/asset-radar" element={<Navigate to="/liquidity" replace />} />
        <Route path="/asset-radar/instruments/:instrumentId" element={<InstrumentDetail />} />
        <Route path="/macro" element={<Navigate to="/liquidity" replace />} />
        <Route path="/network" element={<Network />} />
        <Route path="/themes" element={<ThemesAdmin />} />
        <Route path="/themes/:themeId" element={<ThemeDetail />} />
        <Route path="/products/:productId" element={<ProductDetail />} />
        <Route path="/review" element={<Review />} />
        <Route path="/history" element={<HistoryTrend />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  )
}
