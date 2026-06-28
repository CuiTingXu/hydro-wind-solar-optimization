"""
测试改进后的季节识别系统

验证：
1. 夏季：高峰后时段为23、24时（高峰段在22时或之前结束）
2. 冬季：高峰后时段为21~24时（高峰段在20时或之前结束）
"""

import sys
import os
from pathlib import Path

current_dir = Path(__file__).parent
utils_dir = current_dir.parent / 'utils'
sys.path.insert(0, str(utils_dir))

from 负荷转三段线 import LoadToThreeSegment
import numpy as np
import pandas as pd

def main():
    # 查找负荷数据文件
    base_dir = Path(__file__).parent.parent.parent.parent
    load_file = base_dir / '负荷数据.xlsx'
    
    # 如果找不到，尝试其他位置
    if not load_file.exists():
        load_file = base_dir / '封装程序' / '02_输电曲线确定' / '负荷数据.xlsx'
    
    if not load_file.exists():
        print(f"错误: 找不到负荷数据文件")
        print("请确保'负荷数据.xlsx'文件存在")
        return
    
    print("=" * 60)
    print("测试改进后的季节识别系统")
    print("=" * 60)
    
    try:
        # 处理负荷数据
        result = LoadToThreeSegment.process_load_data_file(
            file_path=str(load_file),
            summer_col='夏季',
            autumn_col='冬季',
            hour_col=None,
            ensure_equal_before_after=False,
            output_file=None
        )
        
        print("\n" + "=" * 60)
        print("夏季曲线识别结果")
        print("=" * 60)
        summer_info = result['summer_info']
        peak_start = summer_info['peak_start']
        peak_end = summer_info['peak_end']
        after_peak_start = peak_end
        
        print(f"高峰时段: {peak_start+1} - {peak_end} 小时")
        print(f"高峰后时段: {after_peak_start+1} - 24 小时")
        print(f"高峰后时段长度: {24 - after_peak_start} 小时")
        
        # 验证夏季：高峰后时段应该是23-24时（2小时）
        if after_peak_start == 22:
            print("✅ 夏季识别正确：高峰后时段为23-24时（2小时）")
        else:
            print(f"⚠️  夏季识别异常：高峰后时段为{after_peak_start+1}-24时（{24 - after_peak_start}小时），期望为23-24时（2小时）")
        
        print(f"\n高峰前比值: {summer_info['before_peak_ratio']:.4f}")
        print(f"高峰比值: {summer_info['peak_ratio']:.4f}")
        print(f"高峰后比值: {summer_info['after_peak_ratio']:.4f}")
        
        print("\n" + "=" * 60)
        print("冬季曲线识别结果")
        print("=" * 60)
        autumn_info = result['autumn_info']
        peak_start = autumn_info['peak_start']
        peak_end = autumn_info['peak_end']
        after_peak_start = peak_end
        
        print(f"高峰时段: {peak_start+1} - {peak_end} 小时")
        print(f"高峰后时段: {after_peak_start+1} - 24 小时")
        print(f"高峰后时段长度: {24 - after_peak_start} 小时")
        
        # 验证冬季：高峰后时段应该是21-24时（4小时）
        if after_peak_start == 20:
            print("✅ 冬季识别正确：高峰后时段为21-24时（4小时）")
        else:
            print(f"⚠️  冬季识别异常：高峰后时段为{after_peak_start+1}-24时（{24 - after_peak_start}小时），期望为21-24时（4小时）")
        
        print(f"\n高峰前比值: {autumn_info['before_peak_ratio']:.4f}")
        print(f"高峰比值: {autumn_info['peak_ratio']:.4f}")
        print(f"高峰后比值: {autumn_info['after_peak_ratio']:.4f}")
        
        # 显示曲线数据
        print("\n" + "=" * 60)
        print("夏季曲线（峰谷比，24小时）")
        print("=" * 60)
        for i, val in enumerate(result['summer'], 1):
            marker = ""
            if i == peak_start + 1:
                marker = " [高峰开始]"
            elif i == peak_end + 1:
                marker = " [高峰后开始]"
            print(f"  {i:2d}时: {val:.4f}{marker}")
        
        print("\n" + "=" * 60)
        print("冬季曲线（峰谷比，24小时）")
        print("=" * 60)
        peak_start = autumn_info['peak_start']
        peak_end = autumn_info['peak_end']
        for i, val in enumerate(result['autumn'], 1):
            marker = ""
            if i == peak_start + 1:
                marker = " [高峰开始]"
            elif i == peak_end + 1:
                marker = " [高峰后开始]"
            print(f"  {i:2d}时: {val:.4f}{marker}")
        
        print("\n" + "=" * 60)
        print("测试完成！")
        print("=" * 60)
        
    except Exception as e:
        print(f"错误: {e}")
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    main()

