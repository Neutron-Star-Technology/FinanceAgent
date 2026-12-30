# -*- coding: utf-8 -*-
"""生成 Phase 0 审计报告 Markdown（读取 code/audit/ 下审计 CSV/JSON，不访问数据库）。"""
import csv
import json
from pathlib import Path

AUDIT = Path(__file__).resolve().parent.parent / "audit"


def read_csv(name):
    with open(AUDIT / name, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    s = json.loads((AUDIT / "audit_summary.json").read_text(encoding="utf-8"))
    themes = read_csv("theme_coverage.csv")
    inv = read_csv("product_inventory.csv")
    probe = read_csv("overseas_us_candidate_probe.csv")
    dq = s["data_quality"]
    an = s["anomalies"]

    def names(key, max_n=99):
        return "、".join(f"{x['theme_id']} {x.get('theme_name', '')}".strip() for x in an.get(key, [])[:max_n]) or "无"

    lines = []
    A = lines.append
    A("# Global Market Radar · Phase 0 全球产业覆盖审计报告")
    A("")
    A(f"- 审计时间（行情截至）：{s['generated_at']}；数据库：`code/runtime/gmr.db`（只读，不修改生产数据/计算逻辑）")
    A("- 审计脚本：`code/scripts/audit_global_coverage.py`（可重复执行）；阈值与判定规则见文末与 `audit_summary.json`")
    A("- 重要声明：当前数据库**没有独立的 `region` 字段**，本报告同时给出两类区域归属：")
    A("  1. **交易所归属口径**（现有市场筛选所用）：按 `exchange` 映射（CN/US/HK/JP/EU/其他）；商品期货与在美上市全球 ETF 会被计入美国。")
    A("  2. **底层暴露初判口径（审计用，需人工复核）**：对全球商品期货、美国上市全球行业 ETF、外汇、加密资产、美国国债/公司债等做人工初判调整，用于评估真实区域覆盖。")
    A("")
    A("## 1. 核心结论摘要")
    A("")
    A(f"- 范围：{s['scope']['themes_l1']} 个一级主题、{s['scope']['sub_themes']} 个二级分类、活跃产品 {s['scope']['products_total_active']} 个（默认核心 **{s['scope']['core_products']}**，扩展观察 {s['scope']['extended_products']}）。")
    A(f"- 按**交易所归属**（核心产品）：{s['listing_region_counts_core']}；中国 105 个（68.6%）。")
    A(f"- 按**底层暴露初判**（核心产品）：{s['exposure_region_counts_core']}；中国仍 105 个（68.6%），**欧洲/日本/韩国/中国台湾/印度均为 0 个**，美国仅 14 个（且多为美国本土行业 ETF/个股，不含海外市场）。")
    A(f"- 中国权重：全部核心产品权重占比 **70.1%**；**24/31 个主题中国权重 >60%，19/31 >70%**（其中 8 个 100% 仅中国产品）。")
    A(f"- 按文档初始完整率规则：A={s['coverage_grade_distribution_doc_rule'].get('A',0)}、C={s['coverage_grade_distribution_doc_rule'].get('C',0)}（该规则只看有效产品数与完整率，**会把 5 个中国产品的主题评为 A，高估全球覆盖**）；建议增强版（纳入区域多样性）：A=3、B=18、C=10、D=0。")
    A(f"- 全球与中国结果：**8 个主题完全相同**（仅中国产品），**2 个高度相似**（T24 金融、T28 公用事业，1W/1M/3M 平均绝对差 <0.5pp）；3M 差值 ≥5pp 的仅 4 个主题（T02 +8.36pp、T03 −6.02pp、T13 −14.21pp、T16 −5.92pp）。")
    A(f"- 数据完整性：产品无行情 0 个；历史不足 20 根的 1 个（T31 比特币 BTC 仅 2 根快照，不满足 3M 评估）；无过期 >14 天产品；核心权重缺失 0；权重合计异常 {len(dq['weight_sum_issues'])} 个；缺失币种 0 个；T31 覆盖等级 C（BTC 无效）。")
    A(f"- 数据源集中：{len(an.get('source_concentrated', []))} 个主题单一主数据源占比 ≥80%；26 个核心产品（美国 ETF/个股）依赖 `sina_us`，A 股/ETF 76 个依赖 `sina_cn`，国内期货 28 个依赖 `sina_inner`。")
    A(f"- 区域标注问题：{dq['listing_vs_exposure_mismatch_count']} 个核心产品“交易所归属 ≠ 底层暴露初判”（商品期货/全球行业 ETF/外汇/加密/美债等），说明新模型必须显式引入 `region` 字段与人工审核。")
    A("")
    A("## 2. 交付物清单（code/audit/）")
    A("")
    A("| 交付物 | 文件 | 说明 |")
    A("|---|---|---|")
    A("| 1 全球产品清单 | `product_inventory.csv` | 158 个活跃产品（153 核心+5 扩展）：代码/交易所/交易所区域/暴露区域初判/币种/类型/权重/主数据源/行情根数/首末日/有效标记/备注 |")
    A("| 2 区域覆盖矩阵 | `region_matrix.csv`、`theme_coverage.csv` | 31 主题 × 区域（CN/US/EU/JP/KR/TW/IN/HK/GLOBAL/其他）产品数、权重占比、覆盖率、建议覆盖等级 |")
    A("| 3 中国权重占比报告 | `china_weight_report.csv` | 各主题中国/美国权重占比与异常标记 |")
    A("| 4 数据源分布报告 | `data_source_distribution.csv` | 主数据源产品数、覆盖主题数、区域分布、行情行数与起止日期 |")
    A("| 5 数据质量报告 | `data_quality_report.csv`、`audit_summary.json` | 完整率、3M 历史充足率、最新日期、最小样本、有效/过期/缺失统计 |")
    A("| 6 全球与中国差异报告 | `global_vs_cn_diff.csv`、`theme_coverage.csv` | 31 主题 × 1W/1M/3M：全球值、中国市场值、差值、相似分类 |")
    A("| 7 海外产品补充清单 | `overseas_supplement_candidates.csv`、`overseas_us_candidate_probe.csv` | 半导体试点候选 + 53 个美股上市候选按 `sina_us` 实测可取数（仅核验≥30 根日线，未审核入库） |")
    A("| 机器可读汇总 | `audit_summary.json` | 阈值、异常清单、数据质量、覆盖等级分布 |")
    A("")
    A("## 3. 31 个一级主题全球覆盖矩阵（底层暴露初判）")
    A("")
    A("| 主题 | 核心 | 有效 | 3M就绪 | CN | US | EU | JP | KR | TW | IN | HK | GLOBAL | 中国权重 | 美国权重 | 完整率 | 数据源最集中 | 建议等级 | 全球vs中国 | 标记 |")
    A("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|")
    rm = {(r["theme_id"]): r for r in read_csv("region_matrix.csv")}
    for r in themes:
        m = rm[r["theme_id"]]
        flags = (r["flags"] or "").replace(" | ", "；")
        if len(flags) > 70:
            flags = flags[:67] + "…"
        A(f"| {r['theme_id']} {r['theme_name']} | {r['core_total']} | {r['valid_products']} | {r['history_ready_3m']} | {m['CN']} | {m['US']} | {m['EU']} | {m['JP']} | {m['KR']} | {m['TW']} | {m['IN']} | {m['HK']} | {m['GLOBAL']} | {float(r['cn_weight_share'] or 0)*100:.1f}% | {float(r['us_weight_share'] or 0)*100:.1f}% | {float(r['data_completeness'])*100:.0f}% | {r['max_source_share']} | {r['global_coverage_grade_proposed']} | {r['global_cn_class']} | {flags} |")
    A("")
    A("> 注：区域权重占比仅统计默认核心产品权重；`GLOBAL` 包含全球定价商品期货、在美上市全球行业 ETF、外汇与加密资产；“建议等级”为在文档初始完整率规则上叠加区域多样性后的草案：A=有效≥3 且完整率≥95% 且覆盖≥3 个区域；B=有效≥2 且完整率≥90% 且覆盖≥2 个区域；C=其余；D=无有效或完整率<70%（阈值需配置化并允许人工审核记录原因）。")
    A("")
    A("## 4. 第二阶段问题回答（Phase 0 重点）")
    A("")
    A("1. **哪些主题完全由中国数据构成？** 8 个：" + names("themes_only_cn"))
    A("2. **哪些主题中国权重超过 70%？** 19 个：" + "、".join(f"{x['theme_id']} {x['theme_name']}（{x['cn_weight_share']*100:.1f}%）" for x in an.get("cn_weight_over_70", [])))
    A("   （中国权重 >60% 的还有 T09 软商品 66.7%、T14 人工智能 64.7%、T15 机器人与自动化 64.7%、T19 汽车与智能驾驶 66.7%、T25 房地产 64.7%，合计 24 个；美国权重 >60% 的为 T02 利率与债券 78.9%。）")
    A("3. **哪些主题缺少美国数据？** 20 个：" + names("missing_us"))
    A("4. **哪些主题缺少欧洲数据？** 全部 31 个（当前无任何 EU 交易所/欧洲暴露产品；欧洲敞口仅通过美国上市全球行业 ETF 间接且非纯欧洲）。")
    A("5. **哪些主题缺少日韩数据？** 全部 31 个均无日本/韩国/中国台湾/印度本地上市产品；仅 T22 纺织服装与轻工（申洲国际 HKEX）、T25 房地产（保利物业 HKEX）含港股。")
    A("6. **哪些主题数据源过于集中（单一主源 ≥80%）？** 18 个：" + names("source_concentrated", 20))
    A("7. **哪些主题没有可靠的全球代表性？** 建议增强版 C 级 10 个：" + "、".join(f"{r['theme_id']} {r['theme_name']}" for r in themes if r["global_coverage_grade_proposed"] == "C") +
      "（其中 T01 货币与外汇、T31 加密资产天然全球资产、非国家产业，需单独口径）；B 级 18 个为“有区域但代表性不足/偏单区域”；A 级仅 3 个：T16 航空航天、T19 汽车与智能驾驶、T25 房地产。")
    A("8. **哪些主题全球与中国的表现高度相似？** 完全相同 8 个：" + names("global_cn_identical") + "；高度相似（1W/1M/3M 平均绝对差 <0.5pp）2 个：" +
      "、".join(f"{x['theme_id']} {x['theme_name']}（平均差 {x['avg_abs_diff_pp']}pp）" for x in an.get("global_cn_similar", [])) +
      "；另有 3M 差值 <1pp 的 8 个（T11/T14/T19/T21/T23/T24/T28/T29）。3M 差值 ≥5pp 仅 T02 +8.36pp、T03 −6.02pp、T13 −14.21pp、T16 −5.92pp。")
    A("")
    A("## 5. 数据源分布与数据质量")
    A("")
    A("| 主数据源 | 核心产品数 | 覆盖主题数 | 交易所属区域分布 | 说明 |")
    A("|---|---:|---:|---|---|")
    src_desc = {"sina_cn": "新浪 A 股/ETF（含东财失败回退）", "sina_inner": "新浪国内期货", "sina_us": "新浪美股/ETF", "sina_hf": "新浪外盘期货（全球商品）", "eastmoney": "东财 push2his（美元指数/港股个股/碳板块等）", "sina_fx": "新浪外汇", "eastmoney_dc": "东财数据中心国债收益率", "sina_crypto": "新浪加密快照（仅快照）"}
    for d in read_csv("data_source_distribution.csv"):
        A(f"| `{d['source_id']}` | {d['primary_products']} | {d['themes_covered']} | {d['primary_products_by_region']} | {src_desc.get(d['source_id'],'')}；行情 {d['market_data_rows']} 行，{d['first_date']}~{d['last_date']} |")
    A("")
    A(f"- 角色分布（153 核心）：代理观察 104、核心产品 35、基准观察 11、宏观指标 3；资产类型：equity 97、commodity 42、fx 5、rates 5、crypto 4；币种：CNY 105、USD 44、HKD 2、CNH 1、JPY 1。")
    A(f"- 行情质量：无行情 0；历史 <20 根 1 个（`btc`，仅 2 根日线快照，T31 因此判定无效/C 级）；历史 <64 根仅 `btc`；其余核心产品最少 91 根、最多 425 根（整体约 400+ 根）；全部核心产品最新日期在 {min(r['latest_date_max'] for r in themes)} ~ {s['generated_at']} 内，无 >14 天过期产品。")
    A("- 交易所归属与底层暴露不一致 27 个（商品期货、全球行业 ETF、外汇、加密、美债/公司债等），说明“产品区域归属”必须作为独立字段维护并经审核。")
    A("- 数据源能力限制：当前免费适配器覆盖 A 股/ETF、国内期货、美股/ETF、外盘期货、外汇、加密快照、东财国债收益率；**未验证支持 KRX/TWSE/TSE/LSE/XETRA/EURONEXT 本地日线**，这是日韩台欧本地产品补充的关键前置依赖。")
    A("")
    A("## 6. 海外产品补充候选（Phase 2 预研，均未入库/未进入计算）")
    A("")
    ok = [p for p in probe if p["probe_status"] == "OK"]
    A(f"- 美股上市候选探针：共 {len(probe)} 个（半导体、软件/云、机器人、航空航天、生物科技、消费、金融、地产、公用事业、清洁能源、锂/稀有金属、能源、金属矿业、农业、软商品、运输、区域宽基 ETF 等），`sina_us` 实测 **{len(ok)}/{len(probe)} 可取数**（≥30 根日线），结果见 `overseas_us_candidate_probe.csv`。")
    A("- 半导体（T13 试点）候选清单见 `overseas_supplement_candidates.csv`：美国 SMH/NVDA/AMD/AVGO/MU/AMAT/LRCX/KLAC 等；台积电/阿斯麦可用美股 ADR（需明确“区域=公司所属 vs 交易所”口径）；台股 2330、韩股 005930/000660、日股 8035/6857、欧股 ASML 本地上市需先验证数据源（当前未确认支持）。")
    A("- 区域基准类候选（EWT/EWY/EWJ/EWG/EWU/EWQ/EWZ/EWA/EWC/EEM/INDA 等）均为美国上市宽基 ETF，不能冒充行业纯暴露；建议只作为 `区域基准产品/辅助观察` 或独立“区域市场基准”，不进入行业纯暴露权重（遵守约束 15：不得为了让覆盖率好看而凑产品）。")
    A("- 其余 30 个主题的逐主题海外候选池将在 Phase 2 按同一规则生成并逐只核验（代码/交易所/币种/代表性/历史长度/数据源稳定性/合法使用权限），审核通过后方可 `PUBLISHED`。")
    A("")
    A("## 7. 审计方法、阈值与待确认事项")
    A("")
    A("- 完整率 = 有效核心产品 / 核心产品总数；有效 = 行情根数 ≥20 且最新日期距全局行情日 ≤14 天；3M 就绪 = 有效且根数 ≥64。")
    A("- 阈值：中国权重偏高 >60%、过高 >70%；美国权重过高 >60%；单区域主导 >80%；数据源集中 ≥80%；全球与中国相似：1W/1M/3M 平均绝对差 <0.5pp；覆盖等级阈值见上文。全部在 `audit_summary.json.thresholds` 中，可配置。")
    A("- 待确认（进入 Phase 1/2 前）：① 新区域权重采用“模型观察权重（人工、有依据、版本化）”，还是等待外部市值/产量/贸易数据源？② 非美国市场本地日线数据源如何解决（新增付费/公开源，或先以美股 ADR/行业 ETF 代理并明确标注）？③ T01 货币与外汇、T31 加密资产是否作为独立全球资产型主题（不按国家区域拆分）？④ 是否允许对天然集中于少数国家的主题做人工覆盖等级调整并记录原因？")
    A("")
    (AUDIT / "PHASE0_AUDIT_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("report written", len(lines), "lines")


if __name__ == "__main__":
    main()
