"""
检查整合前后的输出结果对比
"""
import pandas as pd
import os

output_dir = 'output'

print("=" * 80)
print("整合前后输出结果对比检查")
print("=" * 80)

# 1. 检查季节发电量统计.xlsx
print("\n1. 检查季节发电量统计.xlsx")
print("-" * 80)
if os.path.exists(os.path.join(output_dir, '季节发电量统计.xlsx')):
    df = pd.read_excel(os.path.join(output_dir, '季节发电量统计.xlsx'))
    print(f"✅ 文件存在")
    print(f"   行数: {len(df)}")
    print(f"   列数: {len(df.columns)}")
    print(f"\n   数据预览:")
    print(df.to_string())
else:
    print(f"❌ 文件不存在")

# 2. 检查optimization_results.xlsx
print("\n2. 检查optimization_results.xlsx")
print("-" * 80)
if os.path.exists(os.path.join(output_dir, 'optimization_results.xlsx')):
    df = pd.read_excel(os.path.join(output_dir, 'optimization_results.xlsx'))
    print(f"✅ 文件存在")
    print(f"   行数: {len(df)}")
    print(f"   列数: {len(df.columns)}")
    print(f"\n   数据预览:")
    print(df.head(10).to_string())
else:
    print(f"❌ 文件不存在")

# 3. 检查之前运行的结果文件
print("\n3. 检查之前运行的结果文件")
print("-" * 80)
schemes = ['方案_1_方案1', '方案_2_方案2', '方案_3_方案3']
for scheme in schemes:
    scheme_dir = os.path.join(output_dir, scheme)
    if os.path.exists(scheme_dir):
        print(f"\n✅ {scheme}/ 存在")
        files = os.listdir(scheme_dir)
        print(f"   包含文件: {len(files)}个")
        for file in files:
            print(f"     - {file}")
    else:
        print(f"\n❌ {scheme}/ 不存在")

# 4. 检查SOP结果
print("\n4. 检查sop_results.xlsx")
print("-" * 80)
if os.path.exists(os.path.join(output_dir, 'sop_results.xlsx')):
    df = pd.read_excel(os.path.join(output_dir, 'sop_results.xlsx'), sheet_name=None)
    print(f"✅ 文件存在")
    print(f"   包含的工作表: {list(df.keys())}")
    for sheet_name, sheet_df in df.items():
        print(f"\n   工作表: {sheet_name}")
        print(f"   行数: {len(sheet_df)}")
        print(f"   列数: {len(sheet_df.columns)}")
        print(f"\n   数据预览:")
        print(sheet_df.head(10).to_string())
else:
    print(f"❌ 文件不存在")

print("\n" + "=" * 80)
print("检查完成!")
print("=" * 80)
