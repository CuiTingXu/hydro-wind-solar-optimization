"""
弃电率对上网电价影响的数值示例
演示不同弃电率下，为达到相同IRR所需的上网电价变化
"""

import numpy as np
import numpy_financial as nf
import pandas as pd

def calculate_tariff_impact_example():
    """
    计算弃电率对电价影响的示例
    """
    # ===== 假设参数 =====
    total_generation = 100e8  # 总发电量：100亿kWh
    total_investment = 200e8  # 总投资：200亿元（转换为元）
    
    # 成本参数（简化假设）
    opex_annual = 20e8  # 年运维成本：20亿元
    fuel_annual = 10e8  # 年燃料成本：10亿元（假设有煤电）
    
    # 财务参数
    equity_ratio = 0.20      # 资本金比例
    loan_years = 20          # 贷款年限
    loan_rate = 0.045        # 贷款利率
    n_years = 30             # 财务测算期
    vat_rate = 0.13          # 增值税率
    vat_surcharge = 0.12     # 附加税率
    income_tax_rate = 0.25   # 所得税率
    residual_rate = 0.05     # 残值率
    irr_target = 0.065       # 目标IRR：6.5%
    
    # 测试不同的弃电率
    curtailment_rates = [0.0, 0.05, 0.10, 0.15, 0.20, 0.25]
    
    print("=" * 80)
    print("弃电率对上网电价影响的数值示例")
    print("=" * 80)
    print(f"\n基本参数：")
    print(f"  总发电量：{total_generation/1e8:.2f} 亿kWh")
    print(f"  总投资：{total_investment/1e8:.2f} 亿元")
    print(f"  年运维成本：{opex_annual/1e8:.2f} 亿元")
    print(f"  年燃料成本：{fuel_annual/1e8:.2f} 亿元")
    print(f"  目标IRR：{irr_target*100:.1f}%")
    print("\n" + "-" * 80)
    
    results = []
    
    for curtail_rate in curtailment_rates:
        # 计算上网电量
        online_generation = total_generation * (1 - curtail_rate)
        
        # 简化计算：假设找到使IRR达到目标的电价
        # 这里使用简化的近似方法，实际应该使用二分法搜索
        
        # 计算贷款还款计划
        loan_amount = total_investment * (1 - equity_ratio)
        annual_loan_payment = loan_amount * loan_rate * (1 + loan_rate)**loan_years / ((1 + loan_rate)**loan_years - 1)
        
        # 估算所需电价（简化方法：假设IRR与电价近似线性关系）
        # 这只是近似估算，实际需要迭代求解
        
        # 计算年收入需求（简化估算）
        # 假设电价 p，年收入 = p * online_generation
        # 简化估算：p ≈ (成本 + 目标收益) / online_generation
        
        # 更准确的方法：使用迭代求解
        # 这里使用简化公式近似估算
        base_cost = opex_annual + fuel_annual + annual_loan_payment * loan_years / n_years
        # 考虑税费和IRR要求，需要更高的收入
        # 简化估算：p ≈ base_cost * 1.5 / online_generation（考虑税费和IRR）
        estimated_tariff = base_cost * 1.8 / online_generation  # 1.8是经验系数
        
        # 计算实际上网电量
        results.append({
            '弃电率': f"{curtail_rate*100:.1f}%",
            '上网电量(亿kWh)': online_generation/1e8,
            '估算电价(元/kWh)': estimated_tariff,
            '电价相对增幅': 0.0 if curtail_rate == 0 else (estimated_tariff - results[0]['估算电价(元/kWh)']) / results[0]['估算电价(元/kWh)'] * 100 if len(results) > 0 else 0.0
        })
    
    # 修正电价相对增幅（基于第一个结果）
    if len(results) > 0:
        base_tariff = results[0]['估算电价(元/kWh)']
        for i in range(1, len(results)):
            results[i]['电价相对增幅'] = (results[i]['估算电价(元/kWh)'] - base_tariff) / base_tariff * 100
    
    # 打印结果
    print("\n结果汇总：")
    print(f"{'弃电率':<10} {'上网电量(亿kWh)':<15} {'估算电价(元/kWh)':<18} {'电价增幅':<10}")
    print("-" * 80)
    for r in results:
        print(f"{r['弃电率']:<10} {r['上网电量(亿kWh)']:>13.2f} {r['估算电价(元/kWh)']:>16.4f} {r['电价相对增幅']:>8.2f}%")
    
    print("\n" + "=" * 80)
    print("说明：")
    print("1. 以上为简化估算，实际电价需要通过二分法迭代求解")
    print("2. 实际影响程度取决于具体的成本结构和财务参数")
    print("3. 封装程序使用精确的二分法求解，考虑了所有税费和财务因素")
    print("=" * 80)
    
    return results


def demonstrate_exact_calculation():
    """
    演示更精确的计算方法（使用与封装程序相同的逻辑）
    注意：这是简化版本，实际封装程序的计算更复杂
    """
    print("\n" + "=" * 80)
    print("精确计算方法说明")
    print("=" * 80)
    
    print("""
封装程序中的实际计算流程：

1. 计算上网电量：
   rawE = sum(所有电源发电量)
   E = rawE × (1 - 弃电率)

2. 对每个测试电价 p，构建现金流量表：
   - 年收入 = p × E
   - 年成本 = 运维成本 + 燃料成本 + 利息
   - 年税费 = 增值税 + 附加税 + 所得税
   - 年现金流 = 收入 - 成本 - 税费 - 还本付息

3. 计算IRR：
   IRR = irr(现金流序列)

4. 使用二分法搜索：
   - 在[0, p_max]区间内搜索
   - 找到使IRR = 目标IRR（6.5%）的最小电价
   
5. 如果弃电率增加：
   - E减少 → 收入减少 → IRR降低
   - 需要提高电价 p 来补偿，使IRR重新达到目标值
    """)


if __name__ == "__main__":
    results = calculate_tariff_impact_example()
    demonstrate_exact_calculation()

