"""
从负荷数据计算输电曲线工具

功能：
1. 从最大负荷和24小时负荷系数计算每小时的绝对功率需求（万kW）
2. 将连续24小时负荷曲线转换为分段曲线（三段线或五段线）
3. 转换为峰谷比格式（用于优化模型）
"""

import numpy as np
from typing import Dict, Tuple, Optional, List
import pandas as pd


class LoadToTransmissionCurve:
    """从负荷数据生成输电曲线的工具类"""
    
    @staticmethod
    def calculate_hourly_power_demand(
        max_load: float,
        hourly_load_factors: np.ndarray,
        unit: str = '万kW'
    ) -> np.ndarray:
        """
        从最大负荷和24小时负荷系数计算每小时的绝对功率需求
        
        参数:
        - max_load: 最大负荷值（单位：万kW或GW，取决于unit参数）
        - hourly_load_factors: 24小时负荷系数数组（相对于最大负荷的比值，0-1之间）
        - unit: 最大负荷的单位，'万kW' 或 'GW'（默认'万kW'）
        
        返回:
        - 24小时的绝对功率需求数组（单位：万kW）
        
        示例:
        >>> max_load = 760  # 万kW
        >>> load_factors = np.array([0.925, 0.87, ..., 0.95])  # 24个值
        >>> hourly_demand = LoadToTransmissionCurve.calculate_hourly_power_demand(
        ...     max_load, load_factors, unit='万kW')
        >>> # 返回：[703, 661.2, ..., 722] 万kW
        """
        if len(hourly_load_factors) != 24:
            raise ValueError(f"负荷系数必须为24小时，实际为{len(hourly_load_factors)}小时")
        
        # 如果是GW单位，转换为万kW (1 GW = 100 万kW)
        if unit.upper() == 'GW':
            max_load_10kw = max_load * 100
        else:
            max_load_10kw = max_load
        
        # 计算每小时绝对功率需求
        hourly_demand = max_load_10kw * hourly_load_factors
        
        return hourly_demand
    
    @staticmethod
    def convert_to_segment_curve(
        hourly_demand: np.ndarray,
        segment_type: str = 'three_segment',
        method: str = 'kmeans'
    ) -> Tuple[np.ndarray, Dict]:
        """
        将连续的24小时负荷曲线转换为分段曲线（三段线或五段线）
        
        参数:
        - hourly_demand: 24小时的绝对功率需求数组（万kW）
        - segment_type: 分段类型，'three_segment'（三段线）或 'five_segment'（五段线）
        - method: 分段方法
                  - 'kmeans': 使用K-means聚类（默认）
                  - 'equal_range': 按功率范围等分
                  - 'manual': 根据负荷特征手动分段（仅三段线）
        
        返回:
        - (segmented_curve, info): 分段后的曲线数组和分段信息字典
          - segmented_curve: 24小时的分段曲线（绝对功率值，万kW）
          - info: 包含分段点的详细信息
        """
        if len(hourly_demand) != 24:
            raise ValueError(f"功率需求必须为24小时，实际为{len(hourly_demand)}小时")
        
        if segment_type == 'three_segment':
            return LoadToTransmissionCurve._convert_to_three_segment(hourly_demand, method)
        elif segment_type == 'five_segment':
            return LoadToTransmissionCurve._convert_to_five_segment(hourly_demand, method)
        else:
            raise ValueError(f"不支持的分段类型: {segment_type}，应使用'three_segment'或'five_segment'")
    
    @staticmethod
    def _convert_to_three_segment(
        hourly_demand: np.ndarray,
        method: str = 'manual'
    ) -> Tuple[np.ndarray, Dict]:
        """
        转换为三段线
        
        三段线逻辑：
        - 低谷时段（load_factor < threshold_low）：使用平均低值
        - 高峰时段（load_factor > threshold_high）：使用平均高值
        - 平时段：使用平均中值
        """
        if method == 'manual':
            # 手动方法：根据负荷特征分段
            # 1. 识别峰、谷、平时段
            avg_demand = np.mean(hourly_demand)
            std_demand = np.std(hourly_demand)
            
            # 定义阈值
            threshold_high = avg_demand + 0.5 * std_demand  # 高峰
            threshold_low = avg_demand - 0.5 * std_demand   # 低谷
            
            # 分类
            peak_hours = hourly_demand > threshold_high
            valley_hours = hourly_demand < threshold_low
            normal_hours = ~(peak_hours | valley_hours)
            
            # 计算各段的平均值
            peak_avg = np.mean(hourly_demand[peak_hours]) if np.any(peak_hours) else avg_demand
            valley_avg = np.mean(hourly_demand[valley_hours]) if np.any(valley_hours) else avg_demand
            normal_avg = np.mean(hourly_demand[normal_hours]) if np.any(normal_hours) else avg_demand
            
            # 生成分段曲线
            segmented = np.zeros(24)
            segmented[peak_hours] = peak_avg
            segmented[valley_hours] = valley_avg
            segmented[normal_hours] = normal_avg
            
            info = {
                'method': 'manual',
                'threshold_high': threshold_high,
                'threshold_low': threshold_low,
                'peak_avg': peak_avg,
                'valley_avg': valley_avg,
                'normal_avg': normal_avg,
                'peak_hours': np.where(peak_hours)[0].tolist(),
                'valley_hours': np.where(valley_hours)[0].tolist(),
                'normal_hours': np.where(normal_hours)[0].tolist()
            }
            
        elif method == 'kmeans':
            # K-means聚类方法（需要sklearn，如果没有安装则使用manual方法）
            try:
                from sklearn.cluster import KMeans
                
                # 重塑数据为2D（24小时，1个特征）
                X = hourly_demand.reshape(-1, 1)
                
                # 3个聚类中心
                kmeans = KMeans(n_clusters=3, random_state=42, n_init=10)
                labels = kmeans.fit_predict(X)
                
                # 获取聚类中心并排序（从小到大）
                centers = kmeans.cluster_centers_.flatten()
                sorted_indices = np.argsort(centers)
                sorted_centers = centers[sorted_indices]
                
                # 生成分段曲线（使用聚类中心值）
                segmented = np.zeros(24)
                for i, label in enumerate(labels):
                    # 找到label对应的排序后的索引
                    sorted_label_idx = np.where(sorted_indices == label)[0][0]
                    segmented[i] = sorted_centers[sorted_label_idx]
                
                info = {
                    'method': 'kmeans',
                    'cluster_centers': sorted_centers.tolist(),
                    'cluster_labels': labels.tolist(),
                    'valley_value': float(sorted_centers[0]),
                    'normal_value': float(sorted_centers[1]),
                    'peak_value': float(sorted_centers[2])
                }
            except ImportError:
                print("警告: sklearn未安装，使用manual方法替代kmeans")
                return LoadToTransmissionCurve._convert_to_three_segment(hourly_demand, 'manual')
            
        else:  # equal_range
            # 按功率范围等分
            min_demand = np.min(hourly_demand)
            max_demand = np.max(hourly_demand)
            
            # 三等分
            range_low = min_demand + (max_demand - min_demand) / 3
            range_high = min_demand + 2 * (max_demand - min_demand) / 3
            
            # 分类
            peak_hours = hourly_demand > range_high
            valley_hours = hourly_demand < range_low
            normal_hours = ~(peak_hours | valley_hours)
            
            # 计算各段的平均值
            peak_avg = np.mean(hourly_demand[peak_hours]) if np.any(peak_hours) else np.mean(hourly_demand[hourly_demand > range_high])
            valley_avg = np.mean(hourly_demand[valley_hours]) if np.any(valley_hours) else np.mean(hourly_demand[hourly_demand < range_low])
            normal_avg = np.mean(hourly_demand[normal_hours]) if np.any(normal_hours) else np.mean(hourly_demand[(hourly_demand >= range_low) & (hourly_demand <= range_high)])
            
            # 生成分段曲线
            segmented = np.zeros(24)
            segmented[peak_hours] = peak_avg
            segmented[valley_hours] = valley_avg
            segmented[normal_hours] = normal_avg
            
            info = {
                'method': 'equal_range',
                'range_low': range_low,
                'range_high': range_high,
                'peak_avg': peak_avg,
                'valley_avg': valley_avg,
                'normal_avg': normal_avg
            }
        
        return segmented, info
    
    @staticmethod
    def _convert_to_five_segment(
        hourly_demand: np.ndarray,
        method: str = 'kmeans'
    ) -> Tuple[np.ndarray, Dict]:
        """
        转换为五段线
        """
        if method == 'kmeans':
            try:
                from sklearn.cluster import KMeans
                
                # 5个聚类中心
                X = hourly_demand.reshape(-1, 1)
                kmeans = KMeans(n_clusters=5, random_state=42, n_init=10)
                labels = kmeans.fit_predict(X)
                
                # 获取聚类中心并排序
                centers = kmeans.cluster_centers_.flatten()
                sorted_indices = np.argsort(centers)
                sorted_centers = centers[sorted_indices]
                
                # 生成分段曲线
                segmented = np.zeros(24)
                for i, label in enumerate(labels):
                    sorted_label_idx = np.where(sorted_indices == label)[0][0]
                    segmented[i] = sorted_centers[sorted_label_idx]
                
                info = {
                    'method': 'kmeans',
                    'cluster_centers': sorted_centers.tolist(),
                    'segment_values': {
                        'valley_low': float(sorted_centers[0]),
                        'valley': float(sorted_centers[1]),
                        'normal': float(sorted_centers[2]),
                        'peak': float(sorted_centers[3]),
                        'peak_high': float(sorted_centers[4])
                    }
                }
            except ImportError:
                print("警告: sklearn未安装，使用equal_range方法替代kmeans")
                method = 'equal_range'
                # 继续执行equal_range方法
            
        else:  # equal_range
            # 按功率范围五等分
            min_demand = np.min(hourly_demand)
            max_demand = np.max(hourly_demand)
            
            ranges = [min_demand + i * (max_demand - min_demand) / 5 for i in range(6)]
            
            segmented = np.zeros(24)
            for i in range(24):
                if hourly_demand[i] < ranges[1]:
                    segmented[i] = np.mean(hourly_demand[hourly_demand < ranges[1]])
                elif hourly_demand[i] < ranges[2]:
                    segmented[i] = np.mean(hourly_demand[(hourly_demand >= ranges[1]) & (hourly_demand < ranges[2])])
                elif hourly_demand[i] < ranges[3]:
                    segmented[i] = np.mean(hourly_demand[(hourly_demand >= ranges[2]) & (hourly_demand < ranges[3])])
                elif hourly_demand[i] < ranges[4]:
                    segmented[i] = np.mean(hourly_demand[(hourly_demand >= ranges[3]) & (hourly_demand < ranges[4])])
                else:
                    segmented[i] = np.mean(hourly_demand[hourly_demand >= ranges[4]])
            
            info = {
                'method': 'equal_range',
                'ranges': ranges
            }
        
        return segmented, info
    
    @staticmethod
    def absolute_to_peak_valley_ratio(
        absolute_curve: np.ndarray
    ) -> np.ndarray:
        """
        将绝对功率曲线转换为峰谷比格式（相对平均值）
        
        参数:
        - absolute_curve: 24小时的绝对功率曲线（万kW）
        
        返回:
        - 24小时的峰谷比曲线（平均值归一化为1.0）
        """
        if len(absolute_curve) != 24:
            raise ValueError(f"曲线必须为24小时，实际为{len(absolute_curve)}小时")
        
        # 计算平均值
        mean_value = np.mean(absolute_curve)
        
        # 归一化（使平均值为1.0）
        peak_valley_ratio = absolute_curve / mean_value
        
        return peak_valley_ratio
    
    @staticmethod
    def process_load_data_to_transmission_curve(
        max_load: float,
        summer_load_factors: np.ndarray,
        winter_load_factors: np.ndarray,
        unit: str = '万kW',
        segment_type: Optional[str] = None,
        convert_to_ratio: bool = True
    ) -> Dict:
        """
        完整处理流程：从负荷数据到输电曲线
        
        参数:
        - max_load: 最大负荷值
        - summer_load_factors: 夏季24小时负荷系数
        - winter_load_factors: 冬季24小时负荷系数
        - unit: 最大负荷单位，'万kW' 或 'GW'
        - segment_type: 是否分段，None（不分段，使用原始曲线）、'three_segment' 或 'five_segment'
        - convert_to_ratio: 是否转换为峰谷比格式（默认True）
        
        返回:
        - 字典，包含：
          - 'summer': 夏季曲线（24小时）
          - 'winter': 冬季曲线（24小时）
          - 'summer_absolute': 夏季绝对功率（如果convert_to_ratio=True）
          - 'winter_absolute': 冬季绝对功率（如果convert_to_ratio=True）
          - 'info': 处理信息
        """
        # 1. 计算绝对功率需求
        summer_absolute = LoadToTransmissionCurve.calculate_hourly_power_demand(
            max_load, summer_load_factors, unit)
        winter_absolute = LoadToTransmissionCurve.calculate_hourly_power_demand(
            max_load, winter_load_factors, unit)
        
        result = {
            'summer_absolute': summer_absolute,
            'winter_absolute': winter_absolute,
            'info': {
                'max_load': max_load,
                'unit': unit,
                'summer_max': float(np.max(summer_absolute)),
                'summer_min': float(np.min(summer_absolute)),
                'summer_avg': float(np.mean(summer_absolute)),
                'winter_max': float(np.max(winter_absolute)),
                'winter_min': float(np.min(winter_absolute)),
                'winter_avg': float(np.mean(winter_absolute))
            }
        }
        
        # 2. 可选：分段处理
        if segment_type is not None:
            summer_seg, summer_seg_info = LoadToTransmissionCurve.convert_to_segment_curve(
                summer_absolute, segment_type)
            winter_seg, winter_seg_info = LoadToTransmissionCurve.convert_to_segment_curve(
                winter_absolute, segment_type)
            
            summer_absolute = summer_seg
            winter_absolute = winter_seg
            
            result['info']['summer_segment'] = summer_seg_info
            result['info']['winter_segment'] = winter_seg_info
        
        # 3. 可选：转换为峰谷比格式
        if convert_to_ratio:
            summer_ratio = LoadToTransmissionCurve.absolute_to_peak_valley_ratio(summer_absolute)
            winter_ratio = LoadToTransmissionCurve.absolute_to_peak_valley_ratio(winter_absolute)
            
            result['summer'] = summer_ratio
            result['winter'] = winter_ratio
        else:
            result['summer'] = summer_absolute
            result['winter'] = winter_absolute
        
        return result
    
    @staticmethod
    def load_from_excel(
        file_path: str,
        max_load_col: str = '2030年',
        max_load_row: int = 1,
        summer_start_row: int = 16,
        winter_start_row: int = 16,
        hour_col: int = 0,
        summer_col: int = 1,
        winter_col: int = 2
    ) -> Dict:
        """
        从Excel文件加载负荷数据并生成输电曲线
        
        参数:
        - file_path: Excel文件路径
        - max_load_col: 最大负荷所在的列名
        - max_load_row: 最大负荷所在的行号（0-based索引，通常为第2行=索引1）
        - summer_start_row: 夏季负荷系数起始行（0-based索引）
        - winter_start_row: 冬季负荷系数起始行（通常与夏季相同）
        - hour_col: 小时列索引（通常为0）
        - summer_col: 夏季负荷系数列索引（通常为1）
        - winter_col: 冬季负荷系数列索引（通常为2）
        
        返回:
        - 处理后的输电曲线字典
        """
        df = pd.read_excel(file_path)
        
        # 读取最大负荷
        max_load = df.iloc[max_load_row, df.columns.get_loc(max_load_col)]
        
        # 读取夏季和冬季负荷系数
        summer_load_factors = df.iloc[summer_start_row:summer_start_row+24, summer_col].values
        winter_load_factors = df.iloc[winter_start_row:winter_start_row+24, winter_col].values
        
        # 处理数据（去除NaN等）
        summer_load_factors = pd.to_numeric(summer_load_factors, errors='coerce')
        winter_load_factors = pd.to_numeric(winter_load_factors, errors='coerce')
        
        # 检查是否有缺失值
        if summer_load_factors.isna().any():
            print(f"警告：夏季负荷系数存在缺失值，位置：{np.where(summer_load_factors.isna())[0]}")
        if winter_load_factors.isna().any():
            print(f"警告：冬季负荷系数存在缺失值，位置：{np.where(winter_load_factors.isna())[0]}")
        
        summer_load_factors = summer_load_factors.values
        winter_load_factors = winter_load_factors.values
        
        # 转换为numpy数组并处理
        summer_load_factors = np.array(summer_load_factors, dtype=float)
        winter_load_factors = np.array(winter_load_factors, dtype=float)
        
        return {
            'max_load': float(max_load),
            'summer_load_factors': summer_load_factors,
            'winter_load_factors': winter_load_factors
        }


# 便捷函数
def calculate_transmission_curve_from_load(
    max_load: float,
    summer_load_factors: np.ndarray,
    winter_load_factors: np.ndarray,
    unit: str = '万kW',
    segment_type: Optional[str] = None,
    convert_to_ratio: bool = True
) -> Dict:
    """
    便捷函数：从负荷数据计算输电曲线
    
    参数:
    - max_load: 最大负荷（万kW或GW）
    - summer_load_factors: 夏季24小时负荷系数
    - winter_load_factors: 冬季24小时负荷系数
    - unit: 最大负荷单位（'万kW'或'GW'）
    - segment_type: 分段类型（None/'three_segment'/'five_segment'）
    - convert_to_ratio: 是否转换为峰谷比格式
    
    返回:
    - 输电曲线字典
    """
    return LoadToTransmissionCurve.process_load_data_to_transmission_curve(
        max_load, summer_load_factors, winter_load_factors,
        unit, segment_type, convert_to_ratio
    )

