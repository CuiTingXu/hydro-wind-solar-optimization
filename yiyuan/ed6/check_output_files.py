"""
检查整合后的输出文件
"""
import os

output_dir = 'output'

# 整合前应该生成的文件
expected_files = [
    '季节发电量统计.xlsx',
    '最终输电曲线.xlsx',
    '通道出力抬升对比.xlsx',
    'optimization_results.xlsx'
]

# 整合后实际生成的文件
actual_files = os.listdir(output_dir)

print("=" * 80)
print("整合前后输出文件对比")
print("=" * 80)

print("\n整合前应该生成的文件:")
for file in expected_files:
    print(f"  ✓ {file}")

print("\n整合后实际生成的文件:")
for file in sorted(actual_files):
    print(f"  - {file}")

print("\n整合后新增的文件:")
for file in sorted(actual_files):
    if file not in expected_files and not os.path.isdir(os.path.join(output_dir, file)):
        print(f"  + {file} (新增)")

print("\n整合后缺失的文件:")
for file in expected_files:
    if file not in actual_files:
        print(f"  - {file} (缺失)")

print("\n" + "=" * 80)
print("结论:")
print("=" * 80)

if all(file in actual_files for file in expected_files):
    print("✓ 整合后生成了所有整合前应该生成的文件")
else:
    print("✗ 整合后缺少某些整合前应该生成的文件")

new_files = [file for file in actual_files if file not in expected_files and not os.path.isdir(os.path.join(output_dir, file))]
if new_files:
    print(f"✗ 整合后新增了 {len(new_files)} 个文件: {new_files}")
else:
    print("✓ 整合后没有新增文件")

print("\n" + "=" * 80)
