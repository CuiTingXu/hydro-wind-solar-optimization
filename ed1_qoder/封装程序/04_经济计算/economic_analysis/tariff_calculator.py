"""
上网电价计算模块
基于优化结果计算经济指标和上网电价
"""

import numpy as np
import numpy_financial as nf
import pandas as pd
from typing import Dict, Optional, Tuple


# ================================================================
# 1. 基础参数设置
# ================================================================

# 各类电源单位静态投资成本（元/kW）
CAPEX = {
    "hydro": 8000,     # 水电
    "wind":  3300,     # 风电
    "pv":    3000,     # 光伏
    "stor":  3200,     # 储能
    "coal":  4000,     # 煤电
    "gas":   2500,     # 气电
    "psp":   6300,     # 抽水蓄能
    "csp":   12000     # 光热
}

# 各类电源单位运维成本（元/kW·年）
OPEX = {
    "hydro": 80,
    "wind":  120,
    "pv":    70,
    "stor":  30,
    "coal":  200,
    "gas":   100,
    "psp":   40,
    "csp":   200
}

# 燃料成本（元/kWh）
# 风、光、水、储能、抽蓄、光热不计燃料
FUEL = {
    "coal": 0.40,
    "gas":  0.45
}

# 税费参数
VAT_rate = 0.13          # 增值税税率
VAT_surcharge = 0.12     # 附加税率
income_tax_rate = 0.25   # 企业所得税税率

# 融资与财务参数
equity_ratio = 0.20      # 资本金比例
loan_years = 20          # 贷款年限
loan_rate = 0.045        # 贷款利率
N_years = 30             # 财务测算期
residual_rate = 0.05     # 固定资产残值率（期末）


class TariffCalculator:
    """上网电价计算器"""
    
    def __init__(self, 
                 coal_price_recv: float = 0.45,
                 initial_tariff: float = 0.30,
                 irr_target: float = 0.065,
                 vat_rate: float = 0.13,
                 vat_surcharge: float = 0.12,
                 income_tax_rate: float = 0.25,
                 equity_ratio: float = 0.20,
                 loan_years: int = 20,
                 loan_rate: float = 0.045,
                 n_years: int = 30,
                 residual_rate: float = 0.05,
                 capex: Dict[str, float] = None,
                 opex: Dict[str, float] = None,
                 fuel: Dict[str, float] = None):
        """
        初始化电价计算器
        
        参数:
        - coal_price_recv: 受端燃煤基准电价（元/kWh）
        - initial_tariff: 初始上网电价（元/kWh）
        - irr_target: 目标IRR（内部收益率）
        - vat_rate: 增值税税率
        - vat_surcharge: 附加税率
        - income_tax_rate: 企业所得税税率
        - equity_ratio: 资本金比例
        - loan_years: 贷款年限
        - loan_rate: 贷款利率
        - n_years: 财务测算期
        - residual_rate: 固定资产残值率
        - capex: 各类电源单位静态投资成本（元/kW），如果为None则使用默认值
        - opex: 各类电源单位运维成本（元/kW·年），如果为None则使用默认值
        - fuel: 燃料成本（元/kWh），如果为None则使用默认值
        """
        self.coal_price_recv = coal_price_recv
        self.initial_tariff = initial_tariff
        self.irr_target = irr_target
        self.vat_rate = vat_rate
        self.vat_surcharge = vat_surcharge
        self.income_tax_rate = income_tax_rate
        self.equity_ratio = equity_ratio
        self.loan_years = loan_years
        self.loan_rate = loan_rate
        self.n_years = n_years
        self.residual_rate = residual_rate
        
        # 使用传入的参数或默认值
        self.capex = capex if capex is not None else CAPEX.copy()
        self.opex = opex if opex is not None else OPEX.copy()
        self.fuel = fuel if fuel is not None else FUEL.copy()
    
    def loan_schedule(self, total_invest: float) -> list:
        """
        贷款摊销表（等额本息）
        """
        if total_invest <= 0:
            return [(0, 0)] * self.loan_years

        loan_amount = total_invest * (1 - self.equity_ratio)
        annuity = -nf.pmt(self.loan_rate, self.loan_years, loan_amount)

        schedule = []
        remaining = loan_amount

        for _ in range(self.loan_years):
            interest = remaining * self.loan_rate
            principal = annuity - interest
            remaining -= principal
            schedule.append((principal, interest))

        return schedule
    
    def build_cashflow_table(self, p: float, cap: Dict[str, float], gen: Dict[str, float]) -> pd.DataFrame:
        """
        构建【完整】现金流量表（含累计净现金流）
        
        参数:
        - p: 上网电价（元/kWh）
        - cap: 装机容量字典，键为电源类型，值为容量（kW）
        - gen: 发电量字典，键为电源类型，值为年发电量（kWh），包含"curtail"键（但计算时排除，与1215.py一致）
        
        返回:
        - DataFrame: 现金流量表
        """
        # ---- 总投资 ----
        capex = sum(cap[k] * self.capex[k] for k in cap)

        # ---- 上网电量 ----
        # 与1215.py一致：直接使用总发电量，不考虑弃电率
        # 排除"curtail"键后求和（因为gen字典中包含"curtail"键）
        E = sum(gen[k] for k in gen if k != "curtail")

        # ---- 成本 ----
        opex = sum(cap[k] * self.opex[k] for k in cap)
        fuel = gen["coal"] * self.fuel["coal"] + gen["gas"] * self.fuel["gas"]

        schedule = self.loan_schedule(capex)
        rows = []

        # ===== 年 0：资本金投入 =====
        rows.append({
            "年": 0,
            "上网电量(亿kWh)": 0,
            "电价(元/kWh)": 0,
            "收入(亿元)": 0,
            "运维成本(亿元)": 0,
            "燃料成本(亿元)": 0,
            "增值税(亿元)": 0,
            "附加税(亿元)": 0,
            "所得税(亿元)": 0,
            "利息(亿元)": 0,
            "本金(亿元)": 0,
            "净现金流(亿元)": -capex * self.equity_ratio / 1e8,
            "累计净现金流(亿元)": -capex * self.equity_ratio / 1e8
        })

        cumulative = rows[0]["累计净现金流(亿元)"]

        # ===== 运营期 =====
        for yr in range(1, self.n_years + 1):

            revenue = p * E
            VAT_out = revenue * self.vat_rate
            VAT_in = fuel * self.vat_rate
            VAT_pay = max(VAT_out - VAT_in, 0)
            surcharge = VAT_pay * self.vat_surcharge

            principal = schedule[yr - 1][0] if yr <= self.loan_years else 0
            interest = schedule[yr - 1][1] if yr <= self.loan_years else 0

            profit_bt = revenue - opex - fuel - interest
            income_tax = max(profit_bt, 0) * self.income_tax_rate

            CF = (revenue - opex - fuel -
                  VAT_pay - surcharge - income_tax -
                  principal - interest)

            cumulative += CF / 1e8

            rows.append({
                "年": yr,
                "上网电量(亿kWh)": E / 1e8,
                "电价(元/kWh)": p,
                "收入(亿元)": revenue / 1e8,
                "运维成本(亿元)": opex / 1e8,
                "燃料成本(亿元)": fuel / 1e8,
                "增值税(亿元)": VAT_pay / 1e8,
                "附加税(亿元)": surcharge / 1e8,
                "所得税(亿元)": income_tax / 1e8,
                "利息(亿元)": interest / 1e8,
                "本金(亿元)": principal / 1e8,
                "净现金流(亿元)": CF / 1e8,
                "累计净现金流(亿元)": cumulative
            })

        # ---- 期末残值 ----
        rows[-1]["净现金流(亿元)"] += capex * self.residual_rate / 1e8
        rows[-1]["累计净现金流(亿元)"] += capex * self.residual_rate / 1e8

        return pd.DataFrame(rows)
    
    def irr_of_table(self, df: pd.DataFrame) -> float:
        """
        IRR 与投资回收期
        """
        cf = df["净现金流(亿元)"].values.astype(float)
        irr = nf.irr(cf)
        return -1 if irr is None or np.isnan(irr) else irr
    
    def payback_period(self, df: pd.DataFrame) -> Optional[float]:
        """
        投资回收期
        """
        cum = df["累计净现金流(亿元)"].values

        for i in range(1, len(cum)):
            if cum[i] >= 0:
                return (i - 1) + (-cum[i - 1]) / (cum[i] - cum[i - 1])
        return None
    
    def solve_tariff(self, cap: Dict[str, float], gen: Dict[str, float]) -> Tuple[Optional[float], pd.DataFrame, Optional[float]]:
        """
        反算上网电价（含电价上限约束）
        电价上限 = 受端燃煤基准电价 × 1.2
        目标：找到 IRR = 6.5% 的最小上网电价
        """
        p_max = self.coal_price_recv * 1.20

        table_max = self.build_cashflow_table(p_max, cap, gen)
        irr_max = self.irr_of_table(table_max)

        # 在电价上限下仍达不到 IRR 目标
        if irr_max < self.irr_target:
            return None, table_max, None

        low = 0.0
        high = min(self.initial_tariff * 5.0, p_max)

        for _ in range(80):
            mid = (low + high) / 2
            irr_mid = self.irr_of_table(self.build_cashflow_table(mid, cap, gen))
            if irr_mid < self.irr_target:
                low = mid
            else:
                high = mid

        final_p = high
        final_table = self.build_cashflow_table(final_p, cap, gen)
        payback = self.payback_period(final_table)

        return final_p, final_table, payback


def extract_capacity_and_generation(power_sources_config: Dict, results_df: pd.DataFrame) -> Tuple[Dict[str, float], Dict[str, float]]:
    """
    从优化结果中提取装机容量和发电量数据
    
    参数:
    - power_sources_config: 电源配置字典
    - results_df: 优化结果DataFrame（8760小时数据）
    
    返回:
    - (cap, gen): 装机容量字典和发电量字典
    """
    # 电源名称映射（从优化结果到电价计算程序的映射）
    source_map = {
        'hydro': 'hydro',
        'wind': 'wind',
        'solar': 'pv',      # 光伏在电价计算中为pv
        'thermal': 'coal',  # 火电在电价计算中为coal
        'battery': 'stor',  # 储能在电价计算中为stor
        'pumped_storage': 'psp',
        'gas': 'gas',
        'csp': 'csp'
    }
    
    # 出力列名映射
    power_column_map = {
        'hydro': '水电出力(万kW)',
        'wind': '风电出力(万kW)',
        'solar': '光伏出力(万kW)',
        'thermal': '火电出力(万kW)',
        'battery': '储能出力(万kW)',
        'pumped_storage': '抽水蓄能出力(万kW)',
        'gas': '气电出力(万kW)',
        'csp': '光热出力(万kW)'
    }
    
    cap = {}
    gen = {}
    
    # 提取装机容量（单位：kW）
    # 只处理启用的电源，且容量必须大于0
    # 注意：配置中的installed_capacity单位是"万kW"，需要转换为kW
    for source_key, config in power_sources_config.items():
        if config.get('enabled', False):
            installed_capacity_10kw = config.get('installed_capacity', 0)  # 单位：万kW
            # 只添加容量大于0的电源，关闭的电源（容量=0）不参与成本计算
            if installed_capacity_10kw > 0:
                installed_capacity_kw = installed_capacity_10kw * 10000  # 万kW转kW (1万kW = 10000 kW)
                
                # 映射到电价计算程序的电源类型
                tariff_source = source_map.get(source_key)
                if tariff_source:
                    cap[tariff_source] = installed_capacity_kw
    
    # 提取发电量（单位：kWh）
    # 与标准版一致：确保所有电源类型键都存在（即使值为0），与标准程序的read_gen函数行为一致
    # 初始化所有电源类型的发电量为0
    for tariff_source in source_map.values():
        gen[tariff_source] = 0.0
    
    # 然后根据实际数据更新已启用且容量>0的电源的发电量
    for source_key, tariff_source in source_map.items():
        if tariff_source in cap:  # 只处理已启用且容量>0的电源
            power_col = power_column_map.get(source_key)
            if power_col and power_col in results_df.columns:
                # 总发电量 = 出力(万kW) * 小时数，单位万kWH，再转kWh
                generation_10kw = results_df[power_col].sum()  # 万kWH
                generation_kwh = generation_10kw * 10000  # 万kWH转kWh (1万kWH = 10000 kWh)
                gen[tariff_source] = generation_kwh
    
    # 计算弃电率
    if '弃电(万kW)' in results_df.columns and '总出力(万kW)' in results_df.columns:
        total_curtailment_10kw = results_df['弃电(万kW)'].sum()  # 万kWh
        total_generation_10kw = results_df['总出力(万kW)'].sum()  # 万kWh
        if total_generation_10kw > 0:
            curtail_rate = total_curtailment_10kw / total_generation_10kw
        else:
            curtail_rate = 0
    else:
        curtail_rate = 0
    
    gen['curtail'] = curtail_rate
    
    return cap, gen


def calculate_economic_indicators(power_sources_config: Dict,
                                  results_df: pd.DataFrame,
                                  coal_price_recv: float = 0.45,
                                  initial_tariff: float = 0.30,
                                  irr_target: float = 0.065,
                                  capex: Dict[str, float] = None,
                                  opex: Dict[str, float] = None,
                                  fuel: Dict[str, float] = None,
                                  **kwargs) -> Dict:
    """
    计算经济指标
    
    参数:
    - power_sources_config: 电源配置字典
    - results_df: 优化结果DataFrame（8760小时数据）
    - coal_price_recv: 受端燃煤基准电价（元/kWh）
    - initial_tariff: 初始上网电价（元/kWh）
    - irr_target: 目标IRR（内部收益率）
    - **kwargs: 其他电价计算器参数
    
    返回:
    - 包含经济指标的字典：
      {
          'tariff': 最终上网电价（元/kWh）,
          'irr': 内部收益率,
          'payback_period': 投资回收期（年）,
          'cashflow_table': 现金流量表DataFrame,
          'capacity': 装机容量字典,
          'generation': 发电量字典,
          'total_investment': 总投资（亿元）,
          'annual_generation': 年上网电量（亿kWh）,
          'curtailment_rate': 弃电率
      }
    """
    # 提取装机容量和发电量
    cap, gen = extract_capacity_and_generation(power_sources_config, results_df)
    
    # 创建电价计算器
    calculator = TariffCalculator(
        coal_price_recv=coal_price_recv,
        initial_tariff=initial_tariff,
        irr_target=irr_target,
        capex=capex,
        opex=opex,
        fuel=fuel,
        **kwargs
    )
    
    # 计算上网电价（与标准版一致：返回3个值）
    tariff, cashflow_table, payback = calculator.solve_tariff(cap, gen)
    
    # 计算IRR
    irr = calculator.irr_of_table(cashflow_table)
    
    # 判断是否达到目标IRR（与标准版一致：tariff为None表示未达到）
    irr_target_achieved = tariff is not None
    
    # 计算总投资（使用计算器中的capex参数）
    total_investment = sum(cap.get(k, 0) * calculator.capex.get(k, 0) for k in cap) / 1e8  # 亿元
    
    # 计算年上网电量
    # 与1215.py一致：直接使用总发电量，不考虑弃电率
    # 排除"curtail"键后求和（因为gen字典中包含"curtail"键）
    annual_generation = sum(gen.get(k, 0) for k in gen if k != "curtail") / 1e8  # 亿kWh
    curtail_rate = gen.get("curtail", 0)
    
    return {
        'tariff': tariff,
        'irr': irr,
        'payback_period': payback,
        'cashflow_table': cashflow_table,
        'capacity': cap,
        'generation': gen,
        'total_investment': total_investment,
        'annual_generation': annual_generation,
        'curtailment_rate': curtail_rate,
        'irr_target_achieved': irr_target_achieved  # 是否达到目标IRR
    }

