"""
测试典型发电曲线.xlsx文件的读取功能
"""
import os
import sys
import pandas as pd
from pathlib import Path

# 添加路径
current_dir = Path(__file__).parent
base_dir = current_dir.parent.parent
sys.path.insert(0, str(base_dir / '03_模拟运行'))

from data_loader import DataLoader

# 测试文件路径
work_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
test_file = os.path.join(work_dir, "示例数据", "典型发电曲线.xlsx")

print("=" * 60)
print("测试典型发电曲线.xlsx文件读取")
print("=" * 60)
print(f"\n工作目录: {work_dir}")
print(f"测试文件: {test_file}")
print(f"文件存在: {os.path.exists(test_file)}")
print()

if not os.path.exists(test_file):
    print("❌ 文件不存在！")
    print("\n请运行 '准备典型发电曲线.py' 脚本，或手动创建该文件。")
    print("文件应包含'夏季'和'冬季'两列，每列24个数值。")
    sys.exit(1)

try:
    # 测试读取季节性曲线
    print("尝试加载季节性曲线...")
    seasonal_curves = DataLoader.load_seasonal_curves(
        file_path=test_file,
        auto_detect_format=True,
        normalize_to_peak_valley=True
    )
    
    print("\n✓ 成功加载季节性曲线！")
    print(f"\n夏季曲线:")
    print(f"  长度: {len(seasonal_curves['summer'])} 小时")
    print(f"  范围: {seasonal_curves['summer'].min():.4f} - {seasonal_curves['summer'].max():.4f}")
    print(f"  平均值: {seasonal_curves['summer'].mean():.4f}")
    print(f"  前5个值: {seasonal_curves['summer'][:5]}")
    
    print(f"\n冬季曲线:")
    print(f"  长度: {len(seasonal_curves['winter'])} 小时")
    print(f"  范围: {seasonal_curves['winter'].min():.4f} - {seasonal_curves['winter'].max():.4f}")
    print(f"  平均值: {seasonal_curves['winter'].mean():.4f}")
    print(f"  前5个值: {seasonal_curves['winter'][:5]}")
    
    if 'format_info' in seasonal_curves:
        print(f"\n格式信息:")
        for key, value in seasonal_curves['format_info'].items():
            print(f"  {key}: {value}")
    
    print("\n" + "=" * 60)
    print("✓ 测试通过！典型发电曲线.xlsx文件可以正常读取。")
    print("=" * 60)
    
except Exception as e:
    print(f"\n❌ 测试失败: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

