"""
结果保存模块

功能：将处理结果保存到Excel文件
"""

import pandas as pd
from typing import Dict
from pathlib import Path


class ResultSaverModule:
    """结果保存模块"""
    
    @staticmethod
    def save_results(
        result: Dict,
        output_file: str,
        season2_col_name: str = '冬季'
    ):
        """
        保存处理结果到Excel文件
        
        参数:
        - result: 处理结果字典，包含：
          - 'summer': 夏季三段线曲线（24小时，峰谷比格式）
          - 'autumn': 第二季节三段线曲线（24小时，峰谷比格式）
          - 'summer_info': 夏季分段信息
          - 'autumn_info': 第二季节分段信息
        - output_file: 输出文件路径
        - season2_col_name: 第二季节的列名（用于显示，默认'冬季'）
        """
        # 确保输出目录存在
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 创建DataFrame
        df = pd.DataFrame({
            '小时': range(1, 25),
            '夏季': result['summer'],
            season2_col_name: result['autumn']
        })
        
        # 保存到Excel
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            # 保存曲线数据
            df.to_excel(writer, sheet_name='三段线曲线', index=False)
            
            # 保存分段信息
            info_data = {
                '季节': ['夏季', season2_col_name],
                '高峰起始小时': [
                    result['summer_info']['peak_start'] + 1, 
                    result['autumn_info']['peak_start'] + 1
                ],
                '高峰结束小时': [
                    result['summer_info']['peak_end'], 
                    result['autumn_info']['peak_end']
                ],
                '高峰前比值': [
                    result['summer_info']['before_peak_ratio'], 
                    result['autumn_info']['before_peak_ratio']
                ],
                '高峰比值': [
                    result['summer_info']['peak_ratio'], 
                    result['autumn_info']['peak_ratio']
                ],
                '高峰后比值': [
                    result['summer_info']['after_peak_ratio'], 
                    result['autumn_info']['after_peak_ratio']
                ],
                '高峰前后是否相等': [
                    '是' if result['summer_info'].get('before_after_equal', False) else '否',
                    '是' if result['autumn_info'].get('before_after_equal', False) else '否'
                ]
            }
            
            # 如果有多个高峰段，添加详细信息
            if 'peak_segments' in result['summer_info']:
                summer_segments = result['summer_info']['peak_segments']
                autumn_segments = result['autumn_info'].get('peak_segments', [])
                
                if len(summer_segments) > 1 or len(autumn_segments) > 1:
                    # 添加高峰段详细信息
                    summer_segments_str = ', '.join([
                        f"{s+1}-{e}" for s, e in summer_segments
                    ])
                    autumn_segments_str = ', '.join([
                        f"{s+1}-{e}" for s, e in autumn_segments
                    ])
                    info_data['识别的高峰段'] = [summer_segments_str, autumn_segments_str]
            
            df_info = pd.DataFrame(info_data)
            df_info.to_excel(writer, sheet_name='分段信息', index=False)
        
        print(f"结果已保存到: {output_file}")
    
    @staticmethod
    def save_results_four_seasons(
        result: Dict,
        output_file: str
    ):
        """
        保存四个季节的处理结果到Excel文件
        
        参数:
        - result: 处理结果字典，包含：
          - 'spring': 春季三段线曲线
          - 'summer': 夏季三段线曲线
          - 'autumn': 秋季三段线曲线
          - 'winter': 冬季三段线曲线
          - 'spring_info': 春季分段信息
          - 'summer_info': 夏季分段信息
          - 'autumn_info': 秋季分段信息
          - 'winter_info': 冬季分段信息
        - output_file: 输出文件路径
        """
        # 确保输出目录存在
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 创建DataFrame
        df = pd.DataFrame({
            '小时': range(1, 25),
            '春季': result['spring'],
            '夏季': result['summer'],
            '秋季': result['autumn'],
            '冬季': result['winter']
        })
        
        # 保存到Excel
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            # 保存曲线数据
            df.to_excel(writer, sheet_name='三段线曲线', index=False)
            
            # 保存分段信息
            seasons = [('春季', 'spring'), ('夏季', 'summer'), ('秋季', 'autumn'), ('冬季', 'winter')]
            
            info_data = {
                '季节': [],
                '高峰起始小时': [],
                '高峰结束小时': [],
                '高峰前比值': [],
                '高峰比值': [],
                '高峰后比值': [],
                '高峰前后是否相等': []
            }
            
            for season_name, season_key in seasons:
                info_key = f'{season_key}_info'
                info_data['季节'].append(season_name)
                info_data['高峰起始小时'].append(result[info_key]['peak_start'] + 1)
                info_data['高峰结束小时'].append(result[info_key]['peak_end'])
                info_data['高峰前比值'].append(result[info_key]['before_peak_ratio'])
                info_data['高峰比值'].append(result[info_key]['peak_ratio'])
                info_data['高峰后比值'].append(result[info_key]['after_peak_ratio'])
                info_data['高峰前后是否相等'].append(
                    '是' if result[info_key].get('before_after_equal', False) else '否'
                )
            
            df_info = pd.DataFrame(info_data)
            df_info.to_excel(writer, sheet_name='分段信息', index=False)
        
        print(f"结果已保存到: {output_file}")

