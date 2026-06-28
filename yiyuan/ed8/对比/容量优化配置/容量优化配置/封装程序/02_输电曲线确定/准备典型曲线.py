"""
准备典型发电曲线.xlsx文件
如果示例数据/典型发电曲线.xlsx不存在，则从典型输电曲线.xlsx复制
"""
import os
import shutil
import pandas as pd

# 工作目录
work_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sample_data_dir = os.path.join(work_dir, "示例数据")

# 源文件和目标文件
source_file = os.path.join(sample_data_dir, "典型输电曲线.xlsx")
target_file = os.path.join(sample_data_dir, "典型发电曲线.xlsx")

print(f"工作目录: {work_dir}")
print(f"示例数据目录: {sample_data_dir}")

# 检查目标文件是否存在
if os.path.exists(target_file):
    print(f"✓ 目标文件已存在: {target_file}")
    # 检查文件格式
    try:
        df = pd.read_excel(target_file)
        print(f"  列名: {df.columns.tolist()}")
        print(f"  数据形状: {df.shape}")
        if '夏季' in df.columns and '冬季' in df.columns:
            print("  ✓ 文件格式正确（包含夏季和冬季列）")
        else:
            print("  ⚠ 警告：文件格式可能不正确（未找到夏季和冬季列）")
    except Exception as e:
        print(f"  ⚠ 无法读取文件: {e}")
else:
    # 检查源文件是否存在
    if os.path.exists(source_file):
        print(f"源文件存在: {source_file}")
        try:
            # 复制文件
            shutil.copy2(source_file, target_file)
            print(f"✓ 已复制文件: {source_file} -> {target_file}")
            
            # 验证复制的文件
            df = pd.read_excel(target_file)
            print(f"  列名: {df.columns.tolist()}")
            print(f"  数据形状: {df.shape}")
            if '夏季' in df.columns and '冬季' in df.columns:
                print("  ✓ 文件格式正确（包含夏季和冬季列）")
        except Exception as e:
            print(f"  ✗ 复制文件失败: {e}")
    else:
        print(f"✗ 源文件不存在: {source_file}")
        print("  请手动创建典型发电曲线.xlsx文件，确保包含'夏季'和'冬季'两列，每列24个数值")

