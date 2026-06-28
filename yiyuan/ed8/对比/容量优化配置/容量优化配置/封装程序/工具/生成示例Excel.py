# -*- coding: utf-8 -*-
"""
生成示例xlsx表格：峰谷比格式和能量分配系数格式
直接运行此脚本即可生成两个示例文件
"""

import pandas as pd
import numpy as np
import os

# 获取脚本所在目录的父目录（项目根目录）
script_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(script_dir)

print("=" * 60)
print("生成示例xlsx表格")
print("=" * 60)

# 生成峰谷比格式表格
print("\n1. 生成峰谷比格式表格...")
summer_peak_valley = np.array([0.7] * 11 + [1.0] * 11 + [0.7] * 2)
winter_peak_valley = np.array([1.0] * 22 + [0.7] * 1 + [1.0] * 1)

df_peak_valley = pd.DataFrame({
    '小时': range(1, 25),
    '夏季': summer_peak_valley,
    '冬季': winter_peak_valley
})

output_path1 = os.path.join(project_root, '典型日曲线_峰谷比格式.xlsx')
df_peak_valley.to_excel(output_path1, index=False, engine='openpyxl', float_format='%.4f')
print(f"✅ 已生成：典型日曲线_峰谷比格式.xlsx")
print(f"   夏季曲线总和: {np.sum(summer_peak_valley):.2f}, 平均值: {np.mean(summer_peak_valley):.4f}")
print(f"   冬季曲线总和: {np.sum(winter_peak_valley):.2f}, 平均值: {np.mean(winter_peak_valley):.4f}")

# 生成能量分配系数格式表格
print("\n2. 生成能量分配系数格式表格...")
summer_allocation = summer_peak_valley / np.sum(summer_peak_valley)
winter_allocation = winter_peak_valley / np.sum(winter_peak_valley)

df_allocation = pd.DataFrame({
    '小时': range(1, 25),
    '夏季': summer_allocation,
    '冬季': winter_allocation
})

output_path2 = os.path.join(project_root, '典型日曲线_能量分配系数格式.xlsx')
df_allocation.to_excel(output_path2, index=False, engine='openpyxl', float_format='%.6f')
print(f"✅ 已生成：典型日曲线_能量分配系数格式.xlsx")
print(f"   夏季曲线总和: {np.sum(summer_allocation):.6f}")
print(f"   冬季曲线总和: {np.sum(winter_allocation):.6f}")
print(f"   夏季曲线范围: [{np.min(summer_allocation):.6f}, {np.max(summer_allocation):.6f}]")
print(f"   冬季曲线范围: [{np.min(winter_allocation):.6f}, {np.max(winter_allocation):.6f}]")

print("\n" + "=" * 60)
print("生成完成！")
print("=" * 60)
print("\n文件说明：")
print("- 典型日曲线_峰谷比格式.xlsx: 使用峰谷比格式（数值范围 0.7~1.0）")
print("- 典型日曲线_能量分配系数格式.xlsx: 使用能量分配系数格式（总和=1.0）")
print("\n两种格式的数值可以相互转换，物理意义相同。")
print(f"\n文件保存在：{project_root}")

