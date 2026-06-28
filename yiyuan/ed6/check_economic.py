"""
检查经济指标计算
"""
import pandas as pd
import numpy as np

# 读取优化结果
output_file = 'output/optimization_results.xlsx'
if pd.__version__ >= '2.0':
    df = pd.read_excel(output_file, sheet_name='详细结果', engine='openpyxl')
else:
    df = pd.read_excel(output_file, sheet_name='详细结果')

print("=" * 80)
print("检查优化结果")
print("=" * 80)
print(f"\n优化结果行数: {len(df)}")
print(f"列名: {list(df.columns)}")
print(f"\n数据预览:")
print(df.head(5).to_string())

print(f"\n各电源总发电量:")
print(f"  风电: {df['风电出力(万kW)'].sum():.2f} 万kWh")
print(f"  光伏: {df['光伏出力(万kW)'].sum():.2f} 万kWh")
print(f"  火电: {df['火电出力(万kW)'].sum():.2f} 万kWh")
print(f"  总出力: {df['总出力(万kW)'].sum():.2f} 万kWh")

# 计算总投资
print(f"\n计算总投资:")
wind_capacity = 300
solar_capacity = 800
thermal_capacity = 396

wind_capex = 3300
solar_capex = 3000
thermal_capex = 4000

total_wind_capex = wind_capex * wind_capacity / 10000
total_solar_capex = solar_capex * solar_capacity / 10000
total_thermal_capex = thermal_capex * thermal_capacity / 10000

print(f"  风电: {wind_capex} * {wind_capacity} / 10000 = {total_wind_capex:.2f} 亿元")
print(f"  光伏: {solar_capex} * {solar_capacity} / 10000 = {total_solar_capex:.2f} 亿元")
print(f"  火电: {thermal_capex} * {thermal_capacity} / 10000 = {total_thermal_capex:.2f} 亿元")
print(f"  总计: {total_wind_capex + total_solar_capex + total_thermal_capex:.2f} 亿元")

# 计算年发电量
print(f"\n计算年发电量:")
total_annual_generation = df['总出力(万kW)'].sum()
print(f"  年发电量: {total_annual_generation:.2f} 万kWh = {total_annual_generation/10000:.2f} 亿kWh")

# 计算年收入
tariff = 0.30
total_revenue = total_annual_generation * tariff / 10000
print(f"  年收入: {total_annual_generation:.2f} * {tariff} / 10000 = {total_revenue:.2f} 亿元")

# 计算IRR
total_investment = total_wind_capex + total_solar_capex + total_thermal_capex
cashflow = total_revenue
cashflows = [-total_investment] + [cashflow] * 30

try:
    irr = np.irr(cashflows)
    print(f"  IRR: {irr*100:.2f}%")
except:
    print(f"  IRR: 计算失败")

print("\n" + "=" * 80)
print("结论:")
print("=" * 80)
print(f"总投资应该为: {total_investment:.2f} 亿元")
print(f"但程序输出为: 99.00 亿元")
print(f"说明只计算了风电的投资,没有计算光伏和火电的投资")
