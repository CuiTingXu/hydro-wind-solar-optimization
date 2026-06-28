"""
删除output目录下的sop_results.xlsx文件
"""
import os

output_dir = 'output'
sop_file = os.path.join(output_dir, 'sop_results.xlsx')

if os.path.exists(sop_file):
    try:
        os.remove(sop_file)
        print(f"已删除: {sop_file}")
    except Exception as e:
        print(f"删除失败: {sop_file}, 错误: {e}")
else:
    print(f"文件不存在: {sop_file}")
