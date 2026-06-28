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
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'utils'))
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
        '--spring-col',
        default='春季',
        help='春季列名（默认：春季）'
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
        '--winter-col',
        default='冬季',
        help='冬季列名（默认：冬季）'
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
    print("负荷数据转换为三段线形式（四季）")
    print("=" * 60)
    print(f"输入文件: {input_file}")
    print(f"输出文件: {output_file}")
    print(f"春季列名: {args.spring_col}")
    print(f"夏季列名: {args.summer_col}")
    print(f"秋季列名: {args.autumn_col}")
    print(f"冬季列名: {args.winter_col}")
    print(f"确保高峰前后值相等: {not args.no_equal_before_after}")
    print()
    
    try:
        # 处理负荷数据
        result = LoadToThreeSegment.process_load_data_file(
            file_path=str(input_file),
            spring_col=args.spring_col,
            summer_col=args.summer_col,
            autumn_col=args.autumn_col,
            winter_col=args.winter_col,
            hour_col=args.hour_col,
            ensure_equal_before_after=not args.no_equal_before_after,
            output_file=str(output_file)
        )
        
        print("\n" + "=" * 60)
        print("处理完成！")
        print("=" * 60)
        
        # 输出四个季节的信息
        seasons = [('春季', 'spring'), ('夏季', 'summer'), ('秋季', 'autumn'), ('冬季', 'winter')]
        
        for season_name, season_key in seasons:
            info_key = f'{season_key}_info'
            print(f"\n【{season_name}曲线信息】")
            
            # 显示识别到的高峰段
            if 'peak_segments' in result[info_key] and len(result[info_key]['peak_segments']) > 1:
                peak_segments_str = ', '.join([
                    f"{s+1}-{e}" for s, e in result[info_key]['peak_segments']
                ])
                print(f"  识别到的高峰段: {peak_segments_str} 小时")
                print(f"  合并后的高峰时段: {result[info_key]['peak_start']+1} - {result[info_key]['peak_end']} 小时")
            else:
                print(f"  高峰时段: {result[info_key]['peak_start']+1} - {result[info_key]['peak_end']} 小时")
            print(f"  高峰前比值: {result[info_key]['before_peak_ratio']:.4f}")
            print(f"  高峰比值: {result[info_key]['peak_ratio']:.4f}")
            print(f"  高峰后比值: {result[info_key]['after_peak_ratio']:.4f}")
            if not args.no_equal_before_after:
                diff = abs(result[info_key]['before_peak_ratio'] - result[info_key]['after_peak_ratio'])
                equal_status = result[info_key].get('before_after_equal', False)
                print(f"  高峰前后差值: {diff:.6f} {'✓' if diff < 1e-6 or equal_status else '✗'}")
        
        # 输出曲线数据
        for season_name, season_key in seasons:
            print(f"\n【{season_name}曲线（峰谷比，24小时）】")
            for i, val in enumerate(result[season_key], 1):
                print(f"  {i:2d}时: {val:.4f}", end='  ')
                if i % 6 == 0:
                    print()
            if len(result[season_key]) % 6 != 0:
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



