"""
测试三段线转换功能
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
from pathlib import Path

def main():
    # 查找负荷数据文件
    base_dir = Path(__file__).parent.parent
    load_file = base_dir / '负荷数据.xlsx'
    
    if not load_file.exists():
        print(f"错误: 找不到负荷数据文件: {load_file}")
        print("请确保'负荷数据.xlsx'文件在项目根目录下")
        return
    
    print("=" * 60)
    print("负荷数据转换为三段线形式")
    print("=" * 60)
    
    try:
        # 处理负荷数据
        result = LoadToThreeSegment.process_load_data_file(
            file_path=str(load_file),
            summer_col='夏季',
            autumn_col='秋季',
            hour_col=None,  # 假设第一列为小时
            ensure_equal_before_after=True,
            output_file=str(Path(__file__).parent / 'output' / '三段线曲线.xlsx')
        )
        
        print("\n处理完成！")
        print("\n夏季曲线信息:")
        print(f"  高峰时段: {result['summer_info']['peak_start']+1} - {result['summer_info']['peak_end']} 小时")
        print(f"  高峰前比值: {result['summer_info']['before_peak_ratio']:.4f}")
        print(f"  高峰比值: {result['summer_info']['peak_ratio']:.4f}")
        print(f"  高峰后比值: {result['summer_info']['after_peak_ratio']:.4f}")
        print(f"  高峰前后是否相等: {abs(result['summer_info']['before_peak_ratio'] - result['summer_info']['after_peak_ratio']) < 1e-6}")
        
        print("\n秋季曲线信息:")
        print(f"  高峰时段: {result['autumn_info']['peak_start']+1} - {result['autumn_info']['peak_end']} 小时")
        print(f"  高峰前比值: {result['autumn_info']['before_peak_ratio']:.4f}")
        print(f"  高峰比值: {result['autumn_info']['peak_ratio']:.4f}")
        print(f"  高峰后比值: {result['autumn_info']['after_peak_ratio']:.4f}")
        print(f"  高峰前后是否相等: {abs(result['autumn_info']['before_peak_ratio'] - result['autumn_info']['after_peak_ratio']) < 1e-6}")
        
        print("\n夏季曲线（峰谷比）:")
        print(result['summer'])
        
        print("\n秋季曲线（峰谷比）:")
        print(result['autumn'])
        
    except Exception as e:
        print(f"错误: {e}")
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    main()



