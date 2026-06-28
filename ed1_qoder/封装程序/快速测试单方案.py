"""
快速测试单个方案的计算结果
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from 主程序_重构版 import *

# 测试最优方案630
print("测试方案630...")
data_dir = Path('输入数据/输入数据')

# 加载数据
seasonal_load = DataLoader.load_seasonal_load(str(data_dir / '四季典型日负荷曲线.xlsx'))
inflow_data = DataLoader.load_inflow_data(str(data_dir / '入库径流.xlsx'))

wind_df = DataLoader.load_renewable_power(str(data_dir / '风电小时尺度出力.xlsx'), 'ssp126')
solar_df = DataLoader.load_renewable_power(str(data_dir / '光伏小时尺度出力.xlsx'), 'ssp126')

# 只取第一年数据测试
wind_power = wind_df['P_风电_MW'].values[:8760]
solar_power = solar_df['P_光伏_MW'].values[:8760]
inflow_1year = inflow_data[:12]

# 方案630配置
config = {
    'hydro_capacity': 4200,
    'wind_capacity': 3500,
    'solar_capacity': 13000,
    'storage_capacity': 2000
}

# 水电SOP
hydro_config = {
    'Z_dead': 2950,
    'Z_normal': 2990,
    'Z_control': 2990,
    'Zstr': 2975,
    'K1': 8.5,
    'qmin': 113.4,
    'qmax': 6000,
    'Nfirm': 412.8,
    'Nmax': 4200,
    'V_lower': 26.38,
    'V_upper': 44.74,
    'lgZV_file': str(data_dir / '水位-库容曲线.txt'),
    'lgZQ_file': str(data_dir / '尾水位-流量曲线.txt')
}

hydro_sop = HydroSOP(hydro_config)
monthly_hydro_gen = hydro_sop.calculate_monthly_generation(inflow_1year)

# 生成负荷曲线
tc = TransmissionCurve(seasonal_load)
seasonal_curves = tc.generate_seasonal_curves()

# 扩展到全年
load_curve = np.zeros(8760)
season_hours = {
    '春季': seasonal_curves['春季'],
    '夏季': seasonal_curves['夏季'],
    '秋季': seasonal_curves['秋季'],
    '冬季': seasonal_curves['冬季']
}

for h in range(8760):
    day_of_year = h // 24
    hour_of_day = h % 24
    
    if day_of_year < 90:
        season = '春季'
    elif day_of_year < 181:
        season = '夏季'
    elif day_of_year < 273:
        season = '秋季'
    else:
        season = '冬季'
    
    load_curve[h] = season_hours[season][hour_of_day]

# 优化调度
optimizer = PowerSystemOptimizer(config)

# 按方案容量缩放风光出力
wind_scaled = wind_power * (config['wind_capacity'] / 1000)
solar_scaled = solar_power * (config['solar_capacity'] / 1000)

results = optimizer.optimize_dispatch(load_curve, monthly_hydro_gen, wind_scaled, solar_scaled)

print(f"\n结果:")
print(f"  弃电率: {results['curtailment_rate']*100:.2f}%")
print(f"  缺电率: {results['shortage_rate']*100:.2f}%")
print(f"  总弃电: {results['total_curtailment']/1e9:.2f} GWh")
print(f"  总缺电: {results['total_shortage']/1e9:.2f} GWh")

print(f"\n能源统计:")
print(f"  风电总出力: {np.sum(wind_scaled):.2f} MWh")
print(f"  光伏总出力: {np.sum(solar_scaled):.2f} MWh")
print(f"  水电总出力: {np.sum(results['hydro']):.2f} MWh")
print(f"  储能放电: {np.sum(results['storage_discharge']):.2f} MWh")
print(f"  储能充电: {np.sum(results['storage_charge']):.2f} MWh")
print(f"  总负荷: {np.sum(load_curve):.2f} MWh")
