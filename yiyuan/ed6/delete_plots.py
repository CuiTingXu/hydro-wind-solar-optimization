"""
删除output目录下的所有图表文件
"""
import os
import glob

output_dir = 'output'

# 删除所有PNG文件
png_files = glob.glob(os.path.join(output_dir, '*.png'))
for file in png_files:
    try:
        os.remove(file)
        print(f"已删除: {file}")
    except Exception as e:
        print(f"删除失败: {file}, 错误: {e}")

print(f"共删除了 {len(png_files)} 个图表文件")
