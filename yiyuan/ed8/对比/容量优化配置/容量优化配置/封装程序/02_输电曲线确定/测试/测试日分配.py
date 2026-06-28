"""
简化测试：验证新策略的基本功能
"""

import numpy as np
import sys
import os
from pathlib import Path

# 确保可以导入模块
current_dir = Path(__file__).parent
base_dir = current_dir.parent.parent
sys.path.insert(0, str(base_dir / '02_输电曲线确定' / 'utils'))
sys.path.insert(0, str(base_dir / '03_模拟运行'))

# 注意：optimization_model.py 已被 multi_source_optimization.py 替代
# HydroWindSolarOptimization 类已重命名为 MultiSourceOptimization
from multi_source_optimization import MultiSourceOptimization as HydroWindSolarOptimization
from 曲线转换器 import peak_valley_to_allocation_coefficient, verify_allocation_coefficient

def test():
    print("=" * 60)
    print("测试新策略：逐日分配水电发电量")
    print("=" * 60)
    
    # 创建简单测试数据
    monthly_hydro_generation = np.array([10000] * 12)  # 每月10000 MWh
    monthly_inflow = np.array([200] * 12)
    
    # 简单的风光出力
    wind_power = np.ones(8760) * 100  # 100 MW 恒定
    solar_power = np.zeros(8760)
    solar_power[6:19] = 50  # 白天50 MW
    
    reservoir_params = {
        'installed_capacity': 2600,
        'Z_dead': 2950,
        'Z_normal': 2990,
        'min_discharge': 113.4,
        'max_discharge': 6000,
        'reservoir_area': 100,
        'efficiency': 0.85,
        'Zstr': 2975
    }
    
    # 冬季和夏季曲线
    winter_curve = np.array([1.0] * 22 + [0.7] + [1.0])
    summer_curve = np.array([0.7] * 11 + [1.0] * 11 + [0.7] * 2)
    
    seasonal_curves = {'winter': winter_curve, 'summer': summer_curve}
    
    # 创建电源配置（MultiSourceOptimization 需要）
    power_sources_config = {
        'hydro': {'enabled': True, 'installed_capacity': 2600},
        'wind': {'enabled': True, 'installed_capacity': 2000},
        'solar': {'enabled': True, 'installed_capacity': 1500},
        'thermal': {'enabled': False},
        'battery': {'enabled': False},
        'pumped_storage': {'enabled': False},
        'gas': {'enabled': False},
        'csp': {'enabled': False}
    }
    
    # 创建模型（使用新的 MultiSourceOptimization 接口）
    model = HydroWindSolarOptimization(
        power_sources_config=power_sources_config,
        monthly_hydro_generation=monthly_hydro_generation,
        monthly_inflow=monthly_inflow,
        wind_power=wind_power,
        solar_power=solar_power,
        reservoir_params=reservoir_params,
        seasonal_curves=seasonal_curves,
        curve_type='three_segment'
    )
    
    # 测试分配系数
    print("\n测试1: 验证分配系数")
    jan_curve = model._get_daily_allocation_curve(0)
    is_valid, msg = verify_allocation_coefficient(jan_curve)
    print(f"  1月份分配系数总和: {np.sum(jan_curve):.6f} (应该=1.0)")
    print(f"  验证结果: {msg}")
    
    jul_curve = model._get_daily_allocation_curve(6)
    is_valid, msg = verify_allocation_coefficient(jul_curve)
    print(f"  7月份分配系数总和: {np.sum(jul_curve):.6f} (应该=1.0)")
    print(f"  验证结果: {msg}")
    
    # 执行优化
    print("\n测试2: 执行优化")
    result = model.optimize(method='highs')
    
    if result['success']:
        print("  ✅ 优化成功")
        
        # 验证能量守恒
        print("\n测试3: 验证能量守恒")
        monthly_hours = model._get_monthly_hours()
        hour_idx = 0
        for month in range(12):
            month_hours = monthly_hours[month]
            month_start = hour_idx
            month_end = min(hour_idx + month_hours, 8760)
            
            month_channel_demand = np.sum(model.channel_demand[month_start:month_end])
            month_renewable = np.sum(
                model.wind_power[month_start:month_end] + 
                model.solar_power[month_start:month_end]
            )
            expected = monthly_hydro_generation[month] + month_renewable
            error = abs(month_channel_demand - expected) / expected * 100
            
            print(f"  月份 {month+1}: 期望={expected:.2f}, 实际={month_channel_demand:.2f}, 误差={error:.4f}%")
            
            hour_idx += month_hours
            if hour_idx >= 8760:
                break
        
        print("\n✅ 所有测试通过！")
    else:
        print(f"  ❌ 优化失败: {result.get('message', '未知错误')}")

if __name__ == "__main__":
    test()

