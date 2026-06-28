"""
详细对比整合前后的输出结果
"""
import pandas as pd
import os

output_dir = 'output'

print("=" * 100)
print("整合前后输出结果详细对比")
print("=" * 100)

# 1. 对比季节发电量统计
print("\n" + "=" * 100)
print("1. 季节发电量统计.xlsx 对比")
print("=" * 100)

# 检查是否有备份文件
backup_files = [f for f in os.listdir(output_dir) if f.startswith('季节发电量') and f.endswith('.xlsx') and '统计' in f]
print(f"\n找到的统计文件: {backup_files}")

if os.path.exists(os.path.join(output_dir, '季节发电量统计.xlsx')):
    df_new = pd.read_excel(os.path.join(output_dir, '季节发电量统计.xlsx'))
    print(f"\n✅ 新生成的文件存在")
    print(f"   行数: {len(df_new)}")
    print(f"   列数: {len(df_new.columns)}")
    print(f"\n   数据内容:")
    print(df_new.to_string(index=False))
else:
    print(f"\n❌ 新生成的文件不存在")

# 2. 对比optimization_results.xlsx
print("\n" + "=" * 100)
print("2. optimization_results.xlsx 对比")
print("=" * 100)

# 检查之前运行的结果
old_results = []
for scheme in ['方案_1_方案1', '方案_2_方案2', '方案_3_方案3']:
    scheme_dir = os.path.join(output_dir, scheme)
    if os.path.exists(scheme_dir):
        opt_file = os.path.join(scheme_dir, 'optimization_results.xlsx')
        if os.path.exists(opt_file):
            print(f"\n✅ {scheme}/optimization_results.xlsx 存在")
            df_old = pd.read_excel(opt_file, sheet_name=None)
            print(f"   工作表: {list(df_old.keys())}")
            for sheet_name, sheet_df in df_old.items():
                print(f"\n   工作表 '{sheet_name}':")
                print(f"     行数: {len(sheet_df)}")
                print(f"     列数: {len(sheet_df.columns)}")
                if len(sheet_df) > 0:
                    print(f"     列名: {list(sheet_df.columns)}")
                    print(f"     数据预览:")
                    print(sheet_df.head(5).to_string(index=False))
            old_results.append((scheme, df_old))

# 检查新生成的文件
if os.path.exists(os.path.join(output_dir, 'optimization_results.xlsx')):
    print(f"\n" + "-" * 100)
    print(f"✅ 新生成的 optimization_results.xlsx 存在")
    df_new = pd.read_excel(os.path.join(output_dir, 'optimization_results.xlsx'), sheet_name=None)
    print(f"   工作表: {list(df_new.keys())}")
    for sheet_name, sheet_df in df_new.items():
        print(f"\n   工作表 '{sheet_name}':")
        print(f"     行数: {len(sheet_df)}")
        print(f"     列数: {len(sheet_df.columns)}")
        if len(sheet_df) > 0:
            print(f"     列名: {list(sheet_df.columns)}")
            print(f"     数据预览:")
            print(sheet_df.head(5).to_string(index=False))
else:
    print(f"\n❌ 新生成的 optimization_results.xlsx 不存在")

# 3. 检查SOP结果
print("\n" + "=" * 100)
print("3. SOP结果对比")
print("=" * 100)

if os.path.exists(os.path.join(output_dir, 'sop_results.xlsx')):
    print(f"\n✅ sop_results.xlsx 存在 (之前运行的结果)")
    df_sop = pd.read_excel(os.path.join(output_dir, 'sop_results.xlsx'), sheet_name=None)
    print(f"   工作表: {list(df_sop.keys())}")
    for sheet_name, sheet_df in df_sop.items():
        print(f"\n   工作表 '{sheet_name}':")
        print(f"     行数: {len(sheet_df)}")
        print(f"     列数: {len(sheet_df.columns)}")
        print(f"     列名: {list(sheet_df.columns)}")
        print(f"     数据预览:")
        print(sheet_df.head(5).to_string(index=False))
else:
    print(f"\n❌ sop_results.xlsx 不存在")

# 4. 检查图表文件
print("\n" + "=" * 100)
print("4. 图表文件对比")
print("=" * 100)

image_files = [f for f in os.listdir(output_dir) if f.endswith('.png')]
print(f"\n根目录下的图表文件 ({len(image_files)}个):")
for img in sorted(image_files):
    print(f"  - {img}")

print("\n各方案目录下的图表文件:")
for scheme in ['方案_1_方案1', '方案_2_方案2', '方案_3_方案3']:
    scheme_dir = os.path.join(output_dir, scheme)
    if os.path.exists(scheme_dir):
        img_files = [f for f in os.listdir(scheme_dir) if f.endswith('.png')]
        print(f"\n{scheme}/ ({len(img_files)}个图表):")
        for img in sorted(img_files):
            print(f"  - {img}")

print("\n" + "=" * 100)
print("对比完成!")
print("=" * 100)
