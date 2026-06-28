"""
数据加载模块

功能：从 Excel文件加载负荷数据（支持两季节或四季节）
"""

import numpy as np
import pandas as pd
from typing import Dict, Optional
import os


class LoadDataModule:
    """数据加载模块"""
    
    @staticmethod
    def load_load_data(
        file_path: str, 
        summer_col: str = '夏季',
        autumn_col: str = '冬季',
        hour_col: Optional[str] = None
    ) -> Dict:
        """
        从Excel文件加载负荷数据
        
        参数:
        - file_path: Excel文件路径
        - summer_col: 夏季列名（默认'夏季'）
        - autumn_col: 第二季节列名（默认'冬季'，也可以是'秋季'等）
        - hour_col: 小时列名（如果为None，则假设第一列为小时）
        
        返回:
        - 包含夏季和第二季节负荷数据的字典
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        # 读取Excel文件
        df = pd.read_excel(file_path)
        
        # 查找列名
        if hour_col is None:
            # 假设第一列为小时
            hour_col = df.columns[0]
        
        # 检查列是否存在，提供更友好的错误提示
        if summer_col not in df.columns:
            available_cols = df.columns.tolist()
            raise ValueError(
                f"找不到夏季列: '{summer_col}'。\n"
                f"可用列: {available_cols}\n"
                f"提示: 请使用 --summer-col 参数指定正确的列名"
            )
        if autumn_col not in df.columns:
            available_cols = df.columns.tolist()
            raise ValueError(
                f"找不到第二季节列: '{autumn_col}'。\n"
                f"可用列: {available_cols}\n"
                f"提示: 请使用 --autumn-col 参数指定正确的列名"
            )
        
        # 读取数据
        hours = df[hour_col].values
        summer_data = df[summer_col]
        autumn_data = df[autumn_col]
        
        # 转换为数值类型并处理NaN值
        summer_data = pd.to_numeric(summer_data, errors='coerce')
        autumn_data = pd.to_numeric(autumn_data, errors='coerce')
        
        # 确保是numpy数组
        summer_data = np.array(summer_data)
        autumn_data = np.array(autumn_data)
        
        # 检查数据长度
        if len(summer_data) != 24:
            raise ValueError(f"夏季数据必须为24小时，实际为{len(summer_data)}小时")
        if len(autumn_data) != 24:
            raise ValueError(f"第二季节数据必须为24小时，实际为{len(autumn_data)}小时")
        
        # 检查是否有缺失值
        if pd.isna(summer_data).any():
            missing_indices = np.where(pd.isna(summer_data))[0]
            raise ValueError(f"夏季数据存在缺失值，位置: {missing_indices}")
        if pd.isna(autumn_data).any():
            missing_indices = np.where(pd.isna(autumn_data))[0]
            raise ValueError(f"第二季节数据存在缺失值，位置: {missing_indices}")
        
        return {
            'hours': hours,
            'summer': summer_data,
            'autumn': autumn_data
        }
    
    @staticmethod
    def load_load_data_four_seasons(
        file_path: str,
        spring_col: str = '春季',
        summer_col: str = '夏季',
        autumn_col: str = '秋季',
        winter_col: str = '冬季',
        hour_col: Optional[str] = None
    ) -> Dict:
        """
        从 Excel 文件加载四个季节的负荷数据
        
        参数:
        - file_path: Excel文件路径
        - spring_col: 春季列名（默认'春季'）
        - summer_col: 夏季列名（默认'夏季'）
        - autumn_col: 秋季列名（默认'秋季'）
        - winter_col: 冬季列名（默认'冬季'）
        - hour_col: 小时列名（如果为None，则假设第一列为小时）
        
        返回:
        - 包含四个季节负荷数据的字典
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        # 读取Excel文件
        df = pd.read_excel(file_path)
        
        # 查找列名
        if hour_col is None:
            # 假设第一列为小时
            hour_col = df.columns[0]
        
        # 检查列是否存在
        season_cols = {
            '春季': spring_col,
            '夏季': summer_col,
            '秋季': autumn_col,
            '冬季': winter_col
        }
        
        available_cols = df.columns.tolist()
        for season_name, col_name in season_cols.items():
            if col_name not in df.columns:
                raise ValueError(
                    f"找不到{season_name}列: '{col_name}'\n"
                    f"可用列: {available_cols}"
                )
        
        # 读取数据
        hours = df[hour_col].values
        result = {'hours': hours}
        
        for season_key, col_name in [('spring', spring_col), ('summer', summer_col),
                                       ('autumn', autumn_col), ('winter', winter_col)]:
            season_data = df[col_name]
            
            # 转换为数值类型并处理NaN值
            season_data = pd.to_numeric(season_data, errors='coerce')
            season_data = np.array(season_data)
            
            # 检查数据长度
            if len(season_data) != 24:
                raise ValueError(f"{col_name}数据必须为24小时，实际为{len(season_data)}小时")
            
            # 检查是否有缺失值
            if pd.isna(season_data).any():
                missing_indices = np.where(pd.isna(season_data))[0]
                raise ValueError(f"{col_name}数据存在缺失值，位置: {missing_indices}")
            
            result[season_key] = season_data
        
        return result

