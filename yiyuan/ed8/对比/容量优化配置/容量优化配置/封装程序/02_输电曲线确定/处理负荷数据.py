"""
主程序：处理负荷数据转换为三段线形式

使用方法:
    python process_load_data.py [负荷数据文件路径] [输出文件路径]

如果不提供参数，将使用默认路径：
    - 输入文件: ../负荷数据.xlsx
    - 输出文件: output/三段线曲线.xlsx
"""

import sys
import os
from pathlib import Path
import argparse

# 添加utils路径
sys.path.insert(0, os.path.dirname(__file__))
from 负荷转三段线 import LoadToThreeSegment


def main():
    parser = argparse.ArgumentParser(
        description='将负荷数据转换为三段线形式的峰谷比曲线',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python process_load_data.py
  python process_load_data.py ../负荷数据.xlsx output/三段线曲线.xlsx
  python process_load_data.py ../负荷数据.xlsx --summer-col 夏季 --autumn-col 秋季
        """
    )
    
    parser.add_argument(
        'input_file',
        nargs='?',
        default=None,
        help='输入文件路径（负荷数据.xlsx），如果不提供则使用默认路径'
    )
    
    parser.add_argument(
        'output_file',
        nargs='?',
        default=None,
        help='输出文件路径，如果不提供则使用默认路径'
    )
    
    parser.add_argument(
        '--summer-col',
        default='夏季',
        help='夏季列名（默认：夏季）'
    )
    
    parser.add_argument(
        '--autumn-col',
        default='秋季',
        help='秋季列名（默认：秋季）'
    )
    
    parser.add_argument(
        '--hour-col',
        default=None,
        help='小时列名（如果不提供，则假设第一列为小时）'
    )
    
    parser.add_argument(
        '--no-equal-before-after',
        action='store_true',
        help='不确保高峰前后的值相等（默认：确保相等）'
    )
    
    args = parser.parse_args()
    
    # 确定输入文件路径
    if args.input_file:
        input_file = Path(args.input_file)
    else:
        # 默认路径：项目根目录下的负荷数据.xlsx
        base_dir = Path(__file__).parent.parent
        input_file = base_dir / '负荷数据.xlsx'
    
    if not input_file.exists():
        print(f"错误: 找不到输入文件: {input_file}")
        print("请提供正确的文件路径，或确保'负荷数据.xlsx'文件在项目根目录下")
        return 1
    
    # 确定输出文件路径
    if args.output_file:
        output_file = Path(args.output_file)
    else:
        # 默认路径：封装程序/output/三段线曲线.xlsx
        output_dir = Path(__file__).parent / 'output'
        output_dir.mkdir(exist_ok=True)
        output_file = output_dir / '三段线曲线.xlsx'
    
    print("=" * 60)
    print("负荷数据转换为三段线形式")
    print("=" * 60)
    print(f"输入文件: {input_file}")
    print(f"输出文件: {output_file}")
    print(f"夏季列名: {args.summer_col}")
    print(f"秋季列名: {args.autumn_col}")
    print(f"确保高峰前后值相等: {not args.no_equal_before_after}")
    print()
    
    try:
        # 处理负荷数据
        result = LoadToThreeSegment.process_load_data_file(
            file_path=str(input_file),
            summer_col=args.summer_col,
            autumn_col=args.autumn_col,
            hour_col=args.hour_col,
            ensure_equal_before_after=not args.no_equal_before_after,
            output_file=str(output_file)
        )
        
        print("\n" + "=" * 60)
        print("处理完成！")
        print("=" * 60)
        
        print("\n【夏季曲线信息】")
        # 显示识别到的高峰段
        if 'peak_segments' in result['summer_info'] and len(result['summer_info']['peak_segments']) > 1:
            peak_segments_str = ', '.join([
                f"{s+1}-{e}" for s, e in result['summer_info']['peak_segments']
            ])
            print(f"  识别到的高峰段: {peak_segments_str} 小时")
            print(f"  合并后的高峰时段: {result['summer_info']['peak_start']+1} - {result['summer_info']['peak_end']} 小时")
        else:
            print(f"  高峰时段: {result['summer_info']['peak_start']+1} - {result['summer_info']['peak_end']} 小时")
        print(f"  高峰前比值: {result['summer_info']['before_peak_ratio']:.4f}")
        print(f"  高峰比值: {result['summer_info']['peak_ratio']:.4f}")
        print(f"  高峰后比值: {result['summer_info']['after_peak_ratio']:.4f}")
        if not args.no_equal_before_after:
            diff = abs(result['summer_info']['before_peak_ratio'] - result['summer_info']['after_peak_ratio'])
            equal_status = result['summer_info'].get('before_after_equal', False)
            print(f"  高峰前后差值: {diff:.6f} {'✓' if diff < 1e-6 or equal_status else '✗'}")
        
        print("\n【秋季曲线信息】")
        # 显示识别到的高峰段
        if 'peak_segments' in result['autumn_info'] and len(result['autumn_info']['peak_segments']) > 1:
            peak_segments_str = ', '.join([
                f"{s+1}-{e}" for s, e in result['autumn_info']['peak_segments']
            ])
            print(f"  识别到的高峰段: {peak_segments_str} 小时")
            print(f"  合并后的高峰时段: {result['autumn_info']['peak_start']+1} - {result['autumn_info']['peak_end']} 小时")
        else:
            print(f"  高峰时段: {result['autumn_info']['peak_start']+1} - {result['autumn_info']['peak_end']} 小时")
        print(f"  高峰前比值: {result['autumn_info']['before_peak_ratio']:.4f}")
        print(f"  高峰比值: {result['autumn_info']['peak_ratio']:.4f}")
        print(f"  高峰后比值: {result['autumn_info']['after_peak_ratio']:.4f}")
        if not args.no_equal_before_after:
            diff = abs(result['autumn_info']['before_peak_ratio'] - result['autumn_info']['after_peak_ratio'])
            equal_status = result['autumn_info'].get('before_after_equal', False)
            print(f"  高峰前后差值: {diff:.6f} {'✓' if diff < 1e-6 or equal_status else '✗'}")
        
        print("\n【夏季曲线（峰谷比，24小时）】")
        for i, val in enumerate(result['summer'], 1):
            print(f"  {i:2d}时: {val:.4f}", end='  ')
            if i % 6 == 0:
                print()
        if len(result['summer']) % 6 != 0:
            print()
        
        print("\n【秋季曲线（峰谷比，24小时）】")
        for i, val in enumerate(result['autumn'], 1):
            print(f"  {i:2d}时: {val:.4f}", end='  ')
            if i % 6 == 0:
                print()
        if len(result['autumn']) % 6 != 0:
            print()
        
        print(f"\n结果已保存到: {output_file}")
        return 0
        
    except Exception as e:
        print(f"\n错误: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())



