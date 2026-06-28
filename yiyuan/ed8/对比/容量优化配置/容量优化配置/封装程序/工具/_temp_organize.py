# -*- coding: utf-8 -*-
"""
临时整理脚本（已执行完毕，保留作为历史记录）
用于重命名和移动文件，更新导入路径
"""
import os
import shutil
import re
from pathlib import Path

base_dir = Path(__file__).parent.parent.resolve()
print(f"工作目录: {base_dir}")

# 创建文件夹
for d in ['测试', '工具']:
    (base_dir / d).mkdir(exist_ok=True)
    print(f"✓ 创建文件夹: {d}")

# 导入路径更新映射
import_updates = {
    'from utils.seasonal_power_generation': 'from utils.季节发电量处理',
    'from utils.daily_to_hourly_curve': 'from utils.日到小时曲线转换',
    'from utils.curve_converter': 'from utils.曲线转换器',
    'from utils.process_load_to_three_segment': 'from utils.负荷转三段线',
    'from utils.load_data_module': 'from utils.负荷数据模块',
    'from utils.peak_detector_module': 'from utils.峰值检测模块',
    'from utils.segment_converter_module': 'from utils.段转换模块',
    'from utils.result_saver_module': 'from utils.结果保存模块',
    'from utils.daily_allocation_from_transmission_curve': 'from utils.从输电曲线日分配',
    'from utils.load_to_transmission_curve': 'from utils.负荷转输电曲线',
    'from .seasonal_power_generation': 'from .季节发电量处理',
    'from .daily_to_hourly_curve': 'from .日到小时曲线转换',
    'from .curve_converter': 'from .曲线转换器',
    'from .process_load_to_three_segment': 'from .负荷转三段线',
    'from .load_data_module': 'from .负荷数据模块',
    'from .peak_detector_module': 'from .峰值检测模块',
    'from .segment_converter_module': 'from .段转换模块',
    'from .result_saver_module': 'from .结果保存模块',
}

# 重命名和移动文件
moves = [
    ('integrated_main.py', '主程序.py'),
    ('process_seasonal_generation.py', '处理季节发电量.py'),
    ('process_load_data.py', '处理负荷数据.py'),
    ('prepare_typical_curve.py', '准备典型曲线.py'),
    ('test_three_segment.py', '测试/测试三段线.py'),
    ('test_three_segment_new.py', '测试/测试三段线新版.py'),
    ('test_typical_curve.py', '测试/测试典型曲线.py'),
    ('test_daily_allocation.py', '测试/测试日分配.py'),
    ('config_editor.py', '工具/配置编辑器.py'),
    ('generate_sample_excel.py', '工具/生成示例Excel.py'),
    ('utils/seasonal_power_generation.py', 'utils/季节发电量处理.py'),
    ('utils/daily_to_hourly_curve.py', 'utils/日到小时曲线转换.py'),
    ('utils/curve_converter.py', 'utils/曲线转换器.py'),
    ('utils/process_load_to_three_segment.py', 'utils/负荷转三段线.py'),
    ('utils/load_data_module.py', 'utils/负荷数据模块.py'),
    ('utils/peak_detector_module.py', 'utils/峰值检测模块.py'),
    ('utils/segment_converter_module.py', 'utils/段转换模块.py'),
    ('utils/result_saver_module.py', 'utils/结果保存模块.py'),
    ('utils/daily_allocation_from_transmission_curve.py', 'utils/从输电曲线日分配.py'),
    ('utils/load_to_transmission_curve.py', 'utils/负荷转输电曲线.py'),
]

print("\n开始重命名文件...")
for old, new in moves:
    old_path = base_dir / old
    new_path = base_dir / new
    if old_path.exists():
        new_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old_path), str(new_path))
        print(f"✓ {old} -> {new}")

print("\n开始更新导入路径...")
# 更新所有Python文件中的导入
for py_file in base_dir.rglob('*.py'):
    if '__pycache__' in str(py_file) or py_file.name.startswith('_temp'):
        continue
    try:
        with open(py_file, 'r', encoding='utf-8') as f:
            content = f.read()
        original = content
        for old_import, new_import in import_updates.items():
            content = content.replace(old_import, new_import)
        if content != original:
            with open(py_file, 'w', encoding='utf-8') as f:
                f.write(content)
            print(f"✓ 更新: {py_file.relative_to(base_dir)}")
    except Exception as e:
        print(f"⚠ 跳过 {py_file}: {e}")

print("\n整理完成！")


