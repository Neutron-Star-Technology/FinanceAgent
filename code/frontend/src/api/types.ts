export interface Settings {
  sign_mode: 'center_out' | 'bidirectional'
  color_scheme: 'red_up' | 'green_up'
  scale_mode: 'fixed' | 'auto'
  simulated_mode: string
  deepseek_configured?: boolean
  deepseek_api_key?: string
}

export interface ThemeSub {
  theme_id: string
  theme_name: string
  display_order: number
  enabled: boolean
  core_count: number
  extended_count: number
}

export interface ThemeNode {
  theme_id: string
  theme_name: string
  description: string
  display_order: number
  enabled: boolean
  core_count: number
  sub_themes: ThemeSub[]
}

export interface RadarItem {
  id: string
  name: string
  value: number | null
  has_data: boolean
  has_row?: boolean
  status?: string
  status_reason?: string
  trend_score?: number | null
  trend_label?: string | null
  coverage?: number
  product_count?: number
  extended_count?: number
  note?: string
  notes?: string
  parent_id?: string
  ticker?: string
  is_proxy?: boolean
  benchmark_flag?: boolean
  theme_id?: string
  sub_theme_id?: string
}

export interface MetricMeta {
  key: string
  label: string
  unit: string
  fixed_scale: number
}

export interface RadarData {
  level: 'theme' | 'sub' | 'product'
  period: string
  metric: string
  theme: string | null
  market: string
  items: RadarItem[]
  metric_meta: MetricMeta
}
