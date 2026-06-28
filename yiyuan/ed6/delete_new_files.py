"""
删除output目录下的新增文件
"""
import os

output_dir = 'output'

# 需要删除的新增文件
new_files = [
    'temp_三段线曲线.xlsx',
    '增幅前后的输电曲线对比表.xlsx',
    '最终发电曲线.xlsx',
    '最终抬升通道出力.xlsx'
]

print("正在删除新增文件...")
for file in new_files:
    file_path = os.path.join(output_dir, file)
    if os.path.exists(file_path):
        try:
            os.remove(file_path)
            print(f"  ✓ 已删除: {file}")
        except Exception as e:
            print(f"  ✗ 删除失败: {file}, 错误: {e}")
    else:
        print(f"  - 文件不存在: {file}")

print("\n删除完成!")
