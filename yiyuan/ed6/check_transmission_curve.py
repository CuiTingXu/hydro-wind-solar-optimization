"""
检查输电曲线生成方法
"""
import pandas as pd
import numpy as np

print("=" * 80)
print("检查输电曲线生成方法")
print("=" * 80)

# 检查之前运行的输电曲线
output_file = 'output/方案_2_方案2/optimization_results.xlsx'
if pd.__version__ >= '2.0':
    df = pd.read_excel(output_file, sheet_name='最终输电曲线', engine='openpyxl')
else:
    df = pd.read_excel(output_file, sheet_name='最终输电曲线')

print(f"\n之前运行的输电曲线:")
print(f"  行数: {len(df)}")
print(f"  列数: {len(df.columns)}")
print(f"  列名: {list(df.columns)[:10]}...")
print(f"\n数据预览:")
print(df.head(5).to_string())

# 检查负荷数据
load_file = 'data/负荷数据.xlsx'
if pd.__version__ >= '2.0':
    load_df = pd.read_excel(load_file, engine='openpyxl')
else:
    load_df = pd.read_excel(load_file)

print(f"\n负荷数据:")
print(f"  行数: {len(load_df)}")
print(f"  列数: {len(load_df.columns)}")
print(f"  列名: {list(load_df.columns)}")
print(f"\n数据预览:")
print(load_df.head(5).to_string())

print("\n" + "=" * 80)
print("结论:")
print("=" * 80)
print("需要实现load_to_transmission_curve和generate_seasonal_curves函数")
print("或者使用简化的输电曲线生成方法")
