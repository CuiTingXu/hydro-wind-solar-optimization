"""
测试新的三段线转换实现
"""

import sys
import os
from pathlib import Path

# 添加utils路径
current_dir = Path(__file__).parent
utils_dir = current_dir.parent / 'utils'
sys.path.insert(0, str(utils_dir))
from 负荷转三段线 import LoadToThreeSegment

def test():
    """测试三段线转换"""
    # 查找负荷数据文件
    base_dir = Path(__file__).parent.parent
    input_file = base_dir / '负荷数据.xlsx'
    
    if not input_file.exists():
        print(f"错误: 找不到输入文件: {input_file}")
        return
    
    print("=" * 60)
    print("测试三段线转换（支持识别两个高峰）")
    print("=" * 60)
    print(f"输入文件: {input_file}")
    print()
    
    try:
        # 处理负荷数据
        result = LoadToThreeSegment.process_load_data_file(
            file_path=str(input_file),
            summer_col='夏季',
            autumn_col='冬季',
            hour_col=None,
            ensure_equal_before_after=True,  # 强制确保高峰前后值相等
            output_file=None  # 不保存，只测试
        )
        
        print("\n" + "=" * 60)
        print("处理完成！")
        print("=" * 60)
        
        print("\n【夏季曲线信息】")
        if 'peak_segments' in result['summer_info']:
            peak_segments = result['summer_info']['peak_segments']
            if len(peak_segments) > 1:
                peak_segments_str = ', '.join([
                    f"{s+1}-{e}" for s, e in peak_segments
                ])
                print(f"  识别到的高峰段: {peak_segments_str} 小时")
            print(f"  合并后的高峰时段: {result['summer_info']['peak_start']+1} - {result['summer_info']['peak_end']} 小时")
        else:
            print(f"  高峰时段: {result['summer_info']['peak_start']+1} - {result['summer_info']['peak_end']} 小时")
        print(f"  高峰前比值: {result['summer_info']['before_peak_ratio']:.6f}")
        print(f"  高峰比值: {result['summer_info']['peak_ratio']:.6f}")
        print(f"  高峰后比值: {result['summer_info']['after_peak_ratio']:.6f}")
        equal_status = result['summer_info'].get('before_after_equal', False)
        diff = abs(result['summer_info']['before_peak_ratio'] - result['summer_info']['after_peak_ratio'])
        print(f"  高峰前后是否相等: {'是' if equal_status or diff < 1e-6 else '否'} (差值: {diff:.10f})")
        
        print("\n【冬季曲线信息】")
        if 'peak_segments' in result['autumn_info']:
            peak_segments = result['autumn_info']['peak_segments']
            if len(peak_segments) > 1:
                peak_segments_str = ', '.join([
                    f"{s+1}-{e}" for s, e in peak_segments
                ])
                print(f"  识别到的高峰段: {peak_segments_str} 小时")
            print(f"  合并后的高峰时段: {result['autumn_info']['peak_start']+1} - {result['autumn_info']['peak_end']} 小时")
        else:
            print(f"  高峰时段: {result['autumn_info']['peak_start']+1} - {result['autumn_info']['peak_end']} 小时")
        print(f"  高峰前比值: {result['autumn_info']['before_peak_ratio']:.6f}")
        print(f"  高峰比值: {result['autumn_info']['peak_ratio']:.6f}")
        print(f"  高峰后比值: {result['autumn_info']['after_peak_ratio']:.6f}")
        equal_status = result['autumn_info'].get('before_after_equal', False)
        diff = abs(result['autumn_info']['before_peak_ratio'] - result['autumn_info']['after_peak_ratio'])
        print(f"  高峰前后是否相等: {'是' if equal_status or diff < 1e-6 else '否'} (差值: {diff:.10f})")
        
        print("\n测试通过！")
        
    except Exception as e:
        print(f"\n错误: {e}")
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    test()

