"""
从负荷数据转换为三段线形式的工具（主处理类）

功能：
1. 读取负荷数据.xlsx文件（包含春、夏、秋、冬四个季节）
2. 识别高峰时段并合并为一个高峰段
3. 将负荷曲线处理成三段线形式
4. 可选确保高峰前后的值相等
5. 输出为峰谷比格式
"""

import numpy as np
from typing import Dict, Tuple, Optional
import os

# 导入各个子模块
try:
    from .负荷数据模块 import LoadDataModule
    from .峰值检测模块 import PeakDetectorModule
    from .段转换模块 import SegmentConverterModule
    from .结果保存模块 import ResultSaverModule
except ImportError:
    from 负荷数据模块 import LoadDataModule
    from 峰值检测模块 import PeakDetectorModule
    from 段转换模块 import SegmentConverterModule
    from 结果保存模块 import ResultSaverModule


class LoadToThreeSegment:
    """将负荷数据转换为三段线形式的工具类（主处理类）"""
    
    @staticmethod
    def process_load_data_file(
        file_path: str,
        spring_col: str = '春季',
        summer_col: str = '夏季',
        autumn_col: str = '秋季',
        winter_col: str = '冬季',
        hour_col: Optional[str] = None,
        ensure_equal_before_after: bool = False,
        output_file: Optional[str] = None
    ) -> Dict:
        """
        完整处理流程：从负荷数据文件到四季三段线形式的峰谷比曲线
        
        参数:
        - file_path: 负荷数据Excel文件路径
        - spring_col: 春季列名
        - summer_col: 夏季列名
        - autumn_col: 秋季列名
        - winter_col: 冬季列名
        - hour_col: 小时列名（如果为None，则假设第一列为小时）
        - ensure_equal_before_after: 是否确保高峰前后的值相等（默认False，允许三条水平线高度不同）
        - output_file: 输出文件路径（可选，如果提供则保存结果）
        
        返回:
        - 字典，包含：
          - 'spring': 春季三段线曲线（24小时，峰谷比格式）
          - 'summer': 夏季三段线曲线（24小时，峰谷比格式）
          - 'autumn': 秋季三段线曲线（24小时，峰谷比格式）
          - 'winter': 冬季三段线曲线（24小时，峰谷比格式）
          - 'spring_info': 春季分段信息
          - 'summer_info': 夏季分段信息
          - 'autumn_info': 秋季分段信息
          - 'winter_info': 冬季分段信息
        """
        # 步骤1: 加载数据
        print(f"正在加载负荷数据文件: {file_path}")
        load_data = LoadDataModule.load_load_data_four_seasons(
            file_path, spring_col, summer_col, autumn_col, winter_col, hour_col
        )
        
        # 步骤2: 识别高峰并转换为三段线形式
        result = {}
        seasons = [
            ('spring', '春季', load_data['spring']),
            ('summer', '夏季', load_data['summer']),
            ('autumn', '秋季', load_data['autumn']),
            ('winter', '冬季', load_data['winter'])
        ]
        
        for season_key, season_name, season_data in seasons:
            print(f"正在处理{season_name}曲线...")
            peak_info = PeakDetectorModule.detect_peaks(season_data)
            segmented, info = SegmentConverterModule.convert_to_three_segment(
                season_data,
                ensure_equal_before_after=ensure_equal_before_after,
                peak_info=peak_info
            )
            result[season_key] = segmented
            result[f'{season_key}_info'] = info
        
        # 步骤3: 保存结果（如果提供了输出文件）
        if output_file:
            ResultSaverModule.save_results_four_seasons(result, output_file)
        
        return result


# 便捷函数
def process_load_to_three_segment(
    file_path: str,
    summer_col: str = '夏季',
    autumn_col: str = '冬季',
    hour_col: Optional[str] = None,
    ensure_equal_before_after: bool = True,
    output_file: Optional[str] = None
) -> Dict:
    """
    便捷函数：从负荷数据文件生成三段线形式的峰谷比曲线
    
    参数:
    - file_path: 负荷数据Excel文件路径
    - summer_col: 夏季列名
    - autumn_col: 第二季节列名（默认'冬季'，也可以是'秋季'等）
    - hour_col: 小时列名（如果为None，则假设第一列为小时）
    - ensure_equal_before_after: 是否确保高峰前后的值相等（默认True，强制相等）
    - output_file: 输出文件路径（可选）
    
    返回:
    - 处理结果字典
    """
    return LoadToThreeSegment.process_load_data_file(
        file_path, summer_col, autumn_col, hour_col,
        ensure_equal_before_after, output_file
    )
