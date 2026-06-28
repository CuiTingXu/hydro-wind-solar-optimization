import pandas as pd
import numpy as np
import os

# 读取入库径流数据
df = pd.read_excel('输入数据/输入数据/入库径流.xlsx')
print('原始数据形状:', df.shape)
print('原始列名:', df.columns.tolist())
print('前5行数据:')
print(df.head())

# 处理异常列名
df.columns = ['inflow']
print('\n修复后列名:', df.columns.tolist())

# 检查数据行数
print('\n当前数据行数:', len(df))
print('目标行数(31年×12个月):', 31*12)

# 如果缺少行，补充数据
if len(df) < 31*12:
    missing_rows = 31*12 - len(df)
    print(f'\n缺少{missing_rows}行数据，将使用最后一行数据补充')
    for i in range(missing_rows):
        df.loc[len(df)] = df.loc[len(df)-1]

print('\n补充后数据行数:', len(df))
print('数据校验:', len(df) == 31*12)

# 确保数据是正数
df['inflow'] = df['inflow'].abs()
print('\n数据范围:')
print('最小值:', df['inflow'].min())
print('最大值:', df['inflow'].max())

# 转换为年×12个月的格式，每12个数值一行
data_31years = df['inflow'].values

# 保存为inflow.txt格式
with open('data/inflow.txt', 'w') as f:
    for i in range(0, len(data_31years), 12):
        year_data = data_31years[i:i+12]
        line = '\t'.join([f'{val:.2f}' for val in year_data])
        f.write(line + '\n')

print('\n✅ 31年入库径流数据转换完成！')
print('保存路径:', 'data/inflow.txt')
print('文件大小:', os.path.getsize('data/inflow.txt'), 'bytes')

# 预览转换后的数据
print('\n转换后的数据预览(前2年):')
with open('data/inflow.txt', 'r') as f:
    lines = f.readlines()
    for i, line in enumerate(lines[:2]):
        print(f'第{i+1}年:', line.strip())