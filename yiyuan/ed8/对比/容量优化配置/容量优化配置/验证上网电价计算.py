# -*- coding: utf-8 -*-
"""
验证脚本：比较1215.py和封装程序中的上网电价计算是否一致
"""

import sys
import numpy as np
import numpy_financial as nf

# 导入1215.py的计算逻辑
sys.path.insert(0, '.')
from 封装程序.04_经济计算.economic_analysis.tariff_calculator import TariffCalculator

# ==============================================================================
# 从1215.py提取的核心计算逻辑（简化版，用于对比）
# ==============================================================================

class ExternalModelAdapter_1215:
    """从1215.py提取的计算逻辑"""
    
    VAT_RATE = 0.13
    VAT_SURCHARGE = 0.12
    INCOME_TAX_RATE = 0.25
    EQUITY_RATIO = 0.20
    LOAN_YEARS = 20
    LOAN_RATE = 0.045
    N_YEARS = 30
    RESIDUAL_RATE = 0.05
    TARGET_IRR = 0.065
    
    @staticmethod
    def _loan_schedule(total_invest):
        if total_invest <= 0: 
            return [(0, 0)] * ExternalModelAdapter_1215.LOAN_YEARS
        
        loan_amount = total_invest * (1 - ExternalModelAdapter_1215.EQUITY_RATIO)
        annuity = -nf.pmt(ExternalModelAdapter_1215.LOAN_RATE, 
                          ExternalModelAdapter_1215.LOAN_YEARS, loan_amount)
        
        schedule = []
        remaining = loan_amount
        for _ in range(ExternalModelAdapter_1215.LOAN_YEARS):
            interest = remaining * ExternalModelAdapter_1215.LOAN_RATE
            principal = annuity - interest
            remaining -= principal
            schedule.append((principal, interest))
        return schedule
    
    @staticmethod
    def call_model_1215(caps, gens, capex_unit, opex_unit, fuel_cost_unit, 
                        coal_price_recv, initial_tariff):
        """
        1215.py的核心计算逻辑
        注意：gens字典使用的是中文键名，且直接使用sum(gens.values())作为总发电量
        """
        p_max = coal_price_recv * 1.20
        
        # 计算总指标
        total_investment = sum(caps.get(k, 0) * capex_unit.get(k, 0) for k in caps)
        total_opex = sum(caps.get(k, 0) * opex_unit.get(k, 0) for k in caps)
        # 关键差异点：1215.py直接使用sum(gens.values())，没有考虑弃电率
        total_gen_kwh = sum(gens.values())
        
        total_fuel_cost = 0.0
        if "火电" in gens: 
            total_fuel_cost += gens["火电"] * fuel_cost_unit["火电"]
        if "气电" in gens: 
            total_fuel_cost += gens["气电"] * fuel_cost_unit["气电"]
        
        if total_gen_kwh <= 0: 
            return 0.0
        
        schedule = ExternalModelAdapter_1215._loan_schedule(total_investment)
        
        def calculate_irr_for_price(test_price):
            equity_outflow = -total_investment * ExternalModelAdapter_1215.EQUITY_RATIO
            cf_stream = [equity_outflow]
            
            for yr in range(1, ExternalModelAdapter_1215.N_YEARS + 1):
                revenue = test_price * total_gen_kwh
                
                vat_out = revenue * ExternalModelAdapter_1215.VAT_RATE
                vat_in = total_fuel_cost * ExternalModelAdapter_1215.VAT_RATE
                vat_pay = max(vat_out - vat_in, 0)
                surcharge = vat_pay * ExternalModelAdapter_1215.VAT_SURCHARGE
                
                if yr <= ExternalModelAdapter_1215.LOAN_YEARS:
                    principal, interest = schedule[yr - 1]
                else:
                    principal, interest = 0, 0
                
                profit_bt = revenue - total_opex - total_fuel_cost - interest
                income_tax = max(profit_bt, 0) * ExternalModelAdapter_1215.INCOME_TAX_RATE
                
                net_cf = (revenue - total_opex - total_fuel_cost -
                          vat_pay - surcharge - income_tax -
                          principal - interest)
                cf_stream.append(net_cf)
            
            cf_stream[-1] += total_investment * ExternalModelAdapter_1215.RESIDUAL_RATE
            
            try:
                res = nf.irr(cf_stream)
                return -1.0 if (res is None or np.isnan(res)) else res
            except:
                return -1.0
        
        # 二分法求解
        low = 0.0
        high = min(initial_tariff * 5.0, p_max)
        target = ExternalModelAdapter_1215.TARGET_IRR
        
        if calculate_irr_for_price(high) < target:
            return high
        
        for _ in range(50):
            mid = (low + high) / 2
            irr_mid = calculate_irr_for_price(mid)
            if irr_mid < target:
                low = mid
            else:
                high = mid
        
        return high


# ==============================================================================
# 测试用例：使用相同的发电量数据
# ==============================================================================

def test_comparison():
    """对比测试两个程序的计算结果"""
    
    print("=" * 80)
    print("上网电价计算验证测试")
    print("=" * 80)
    
    # 测试参数
    coal_price_recv = 0.45
    initial_tariff = 0.30
    
    # 测试用例1：使用1215.py的格式（中文键名，不考虑弃电率）
    print("\n【测试用例1】1215.py格式（中文键名，发电量直接求和）")
    caps_1215 = {
        "水电": 1000000,   # 100万kW = 1000000 kW
        "风电": 2000000,   # 200万kW = 2000000 kW
        "光伏": 3000000,   # 300万kW = 3000000 kW
    }
    
    gens_1215 = {
        "水电": 3000000000,  # 30亿kWh = 3000000000 kWh
        "风电": 4000000000,  # 40亿kWh = 4000000000 kWh
        "光伏": 4500000000,  # 45亿kWh = 4500000000 kWh
    }
    # 注意：1215.py中gens.values()直接求和，不包含"curtail"键
    
    # 1215.py使用的参数（默认值）
    capex_unit_1215 = {
        "光伏": 3000, "风电": 3300, "气电": 2500, "储能": 3200,
        "抽蓄": 6300, "火电": 4000, "光热": 12000, "水电": 8000,
    }
    
    opex_unit_1215 = {
        "水电": 80.0, "风电": 120.0, "光伏": 70.0, "储能": 30.0,
        "火电": 200.0, "气电": 100.0, "抽蓄": 40.0, "光热": 200.0,
    }
    
    fuel_cost_unit_1215 = {
        "火电": 0.10184,
        "气电": 0.2304
    }
    
    # 调用1215.py的计算逻辑
    tariff_1215 = ExternalModelAdapter_1215.call_model_1215(
        caps_1215, gens_1215, capex_unit_1215, opex_unit_1215, 
        fuel_cost_unit_1215, coal_price_recv, initial_tariff
    )
    
    print(f"1215.py计算的上网电价: {tariff_1215:.6f} 元/kWh")
    print(f"总发电量: {sum(gens_1215.values())/1e8:.2f} 亿kWh")
    
    # 测试用例2：转换为封装程序的格式（英文键名，考虑弃电率=0）
    print("\n【测试用例2】封装程序格式（英文键名，弃电率=0，与1215.py应该一致）")
    caps_encap = {
        "hydro": 1000000,
        "wind": 2000000,
        "pv": 3000000,
    }
    
    gens_encap = {
        "hydro": 3000000000,
        "wind": 4000000000,
        "pv": 4500000000,
        "curtail": 0.0  # 弃电率为0，应该与1215.py一致
    }
    
    # 封装程序使用的参数（默认值）
    capex_encap = {
        "hydro": 8000, "wind": 3300, "pv": 3000, "stor": 3200,
        "coal": 4000, "gas": 2500, "psp": 6300, "csp": 12000
    }
    
    opex_encap = {
        "hydro": 80, "wind": 120, "pv": 70, "stor": 30,
        "coal": 200, "gas": 100, "psp": 40, "csp": 200
    }
    
    # 注意：封装程序默认值是0.40和0.45，但1215.py使用的是0.10184和0.2304
    # 为了公平对比，我们需要使用1215.py的值
    fuel_encap = {
        "coal": 0.10184,  # 1215.py使用的值
        "gas": 0.2304     # 1215.py使用的值
    }
    
    # 使用封装程序的计算逻辑
    calculator = TariffCalculator(
        coal_price_recv=coal_price_recv,
        initial_tariff=initial_tariff,
        irr_target=0.065,
        capex=capex_encap,
        opex=opex_encap,
        fuel=fuel_encap
    )
    
    tariff_encap, table_encap, payback_encap = calculator.solve_tariff(caps_encap, gens_encap)
    
    print(f"封装程序计算的上网电价: {tariff_encap:.6f} 元/kWh")
    rawE = sum(gens_encap[k] for k in gens_encap if k != "curtail")
    E = rawE * (1 - gens_encap["curtail"])
    print(f"上网电量（考虑弃电率后）: {E/1e8:.2f} 亿kWh")
    
    # 对比结果
    print("\n" + "=" * 80)
    print("【对比结果】")
    print("=" * 80)
    diff = abs(tariff_1215 - tariff_encap) if tariff_encap else float('inf')
    diff_pct = (diff / tariff_1215 * 100) if tariff_1215 > 0 else 0
    
    print(f"1215.py结果: {tariff_1215:.6f} 元/kWh")
    print(f"封装程序结果: {tariff_encap:.6f} 元/kWh" if tariff_encap else "封装程序结果: None")
    print(f"差异: {diff:.6f} 元/kWh ({diff_pct:.4f}%)")
    
    if diff < 0.0001:  # 允许小的浮点误差
        print("✅ 计算结果一致！")
    else:
        print("❌ 计算结果不一致！")
        print("\n可能的原因：")
        print("1. 1215.py使用 sum(gens.values()) 直接求和，不排除'curtail'键")
        print("2. 封装程序使用 rawE * (1 - curtail) 计算上网电量")
        print("3. 如果gens字典中包含'curtail'键，会导致计算差异")
    
    # 测试用例3：如果1215.py的gens中不包含'curtail'，那么两个应该一致
    print("\n" + "=" * 80)
    print("【测试用例3】验证关键差异：弃电率处理")
    print("=" * 80)
    
    # 假设总发电量相同，但封装程序考虑了10%弃电率
    gens_encap_with_curtail = gens_encap.copy()
    gens_encap_with_curtail["curtail"] = 0.10  # 10%弃电率
    
    rawE_curtail = sum(gens_encap_with_curtail[k] for k in gens_encap_with_curtail if k != "curtail")
    E_curtail = rawE_curtail * (1 - gens_encap_with_curtail["curtail"])
    
    print(f"总发电量: {rawE_curtail/1e8:.2f} 亿kWh")
    print(f"弃电率: {gens_encap_with_curtail['curtail']*100:.1f}%")
    print(f"上网电量（扣除弃电）: {E_curtail/1e8:.2f} 亿kWh")
    
    tariff_encap_curtail, _, _ = calculator.solve_tariff(caps_encap, gens_encap_with_curtail)
    print(f"封装程序计算的上网电价（有弃电）: {tariff_encap_curtail:.6f} 元/kWh")
    
    print("\n结论：")
    print("- 如果1215.py的gens字典中不包含'curtail'键，且弃电率为0，则结果应该一致")
    print("- 如果1215.py需要考虑弃电，应该在计算total_gen_kwh时排除'curtail'键")


if __name__ == "__main__":
    test_comparison()

