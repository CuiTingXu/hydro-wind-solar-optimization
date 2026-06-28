"""
从输电曲线生成每日发电量分配工具

功能：
1. 从负荷数据计算输电曲线（每小时的绝对功率需求）
2. 将输电曲线转换为能量分配系数（用于分配每日发电量）
3. 完整的从负荷数据到每日分配流程
"""

import numpy as np
from typing import Dict, Tuple, Optional
import pandas as pd
try:
    from .负荷转输电曲线 import LoadToTransmissionCurve
    from .曲线转换器 import peak_valley_to_allocation_coefficient
except ImportError:
    from 负荷转输电曲线 import LoadToTransmissionCurve
    from 曲线转换器 import peak_valley_to_allocation_coefficient


class DailyAllocationFromTransmissionCurve:
    """从输电曲线生成每日发电量分配工具类"""
    
    @staticmethod
    def calculate_transmission_curve_absolute(
        max_load: float,
        hourly_load_factors: np.ndarray,
        unit: str = 'MW'
    ) -> np.ndarray:
        """
        从负荷数据计算输电曲线每小时的绝对功率需求（MW）
        
        这是第二步的核心：根据负荷数据求得输电曲线每小时的出力大小
        
        参数:
        - max_load: 最大负荷值（单位：MW或GW）
        - hourly_load_factors: 24小时负荷系数（相对于最大负荷的比值）
        - unit: 最大负荷单位，'MW' 或 'GW'
        
        返回:
        - 24小时的绝对功率需求（MW）
        """
        return LoadToTransmissionCurve.calculate_hourly_power_demand(
            max_load, hourly_load_factors, unit)
    
    @staticmethod
    def transmission_curve_to_allocation_coefficient(
        transmission_curve: np.ndarray,
        method: str = 'direct'
    ) -> np.ndarray:
        """
        将输电曲线（绝对功率或峰谷比）转换为能量分配系数
        
        能量分配系数：各时段能量占日内总能量的比例（总和=1.0）
        用于将每日总发电量分配到每小时
        
        参数:
        - transmission_curve: 24小时输电曲线
            - 如果method='direct'：假设输入是绝对功率（MW），直接按比例计算分配系数
            - 如果method='peak_valley'：假设输入是峰谷比格式（平均值=1.0），转换为分配系数
        - method: 转换方法
            - 'direct': 直接按绝对功率比例计算（默认）
            - 'peak_valley': 从峰谷比转换为分配系数
        
        返回:
        - 24小时能量分配系数（总和=1.0）
        """
        if len(transmission_curve) != 24:
            raise ValueError(f"输电曲线必须为24小时，实际为{len(transmission_curve)}小时")
        
        if method == 'direct':
            # 直接按绝对功率比例计算
            # 假设输电曲线表示每小时需要的功率（MW）
            # 分配系数 = 每小时功率 / 24小时功率总和
            total_power = np.sum(transmission_curve)
            if total_power <= 0:
                # 如果总和为0或负数，返回均匀分布
                allocation_coefficient = np.ones(24) / 24
            else:
                allocation_coefficient = transmission_curve / total_power
        elif method == 'peak_valley':
            # 从峰谷比格式转换为分配系数
            allocation_coefficient = peak_valley_to_allocation_coefficient(transmission_curve)
        else:
            raise ValueError(f"不支持的方法: {method}，应使用'direct'或'peak_valley'")
        
        return allocation_coefficient
    
    @staticmethod
    def allocate_daily_generation_to_hourly(
        daily_total_generation: float,
        allocation_coefficient: np.ndarray
    ) -> np.ndarray:
        """
        按照能量分配系数将每日总发电量分配到每小时
        
        这是第三步的核心：按照输电曲线将系统每日发电量分配到每小时
        
        参数:
        - daily_total_generation: 每日总发电量（MWh）
        - allocation_coefficient: 24小时能量分配系数（总和=1.0）
        
        返回:
        - 24小时每小时分配的发电量（MWh）
        
        说明:
        - 每小时分配的能量 = 每日总发电量 × 分配系数[该小时]
        - 由于时间间隔是1小时，所以MWh数值上等于MW（功率）
        - 返回值的物理意义：每小时的功率需求（MW），但单位为MWh
        """
        if len(allocation_coefficient) != 24:
            raise ValueError(f"分配系数必须为24小时，实际为{len(allocation_coefficient)}小时")
        
        # 验证分配系数总和
        coefficient_sum = np.sum(allocation_coefficient)
        if abs(coefficient_sum - 1.0) > 1e-6:
            print(f"警告：分配系数总和为{coefficient_sum:.6f}，不等于1.0，将进行归一化")
            allocation_coefficient = allocation_coefficient / coefficient_sum
        
        # 分配到每小时
        hourly_allocation = daily_total_generation * allocation_coefficient
        
        return hourly_allocation
    
    @staticmethod
    def complete_workflow(
        max_load: float,
        summer_load_factors: np.ndarray,
        winter_load_factors: np.ndarray,
        unit: str = 'MW',
        daily_hydro_generation: Optional[float] = None,
        daily_renewable_generation: Optional[float] = None,
        season: str = 'summer'
    ) -> Dict:
        """
        完整工作流程：从负荷数据到每小时发电量分配
        
        整合三步：
        1. 从负荷数据计算输电曲线（绝对功率，MW）
        2. 转换为能量分配系数
        3. 分配每日发电量到每小时
        
        参数:
        - max_load: 最大负荷值
        - summer_load_factors: 夏季24小时负荷系数
        - winter_load_factors: 冬季24小时负荷系数
        - unit: 最大负荷单位，'MW' 或 'GW'
        - daily_hydro_generation: 每日水电发电量（MWh），可选
        - daily_renewable_generation: 每日风光发电量（MWh），可选
        - season: 季节，'summer' 或 'winter'
        
        返回:
        - 字典，包含：
          - 'transmission_curve_absolute': 输电曲线绝对功率（MW，24小时）
          - 'allocation_coefficient': 能量分配系数（24小时，总和=1.0）
          - 'hourly_allocation': 每小时分配的发电量（MWh，24小时），如果提供了每日发电量
          - 'daily_total_generation': 每日总发电量（MWh），如果提供了
          - 'info': 处理信息
        """
        # 选择季节对应的负荷系数
        if season.lower() == 'summer':
            load_factors = summer_load_factors
        elif season.lower() == 'winter':
            load_factors = winter_load_factors
        else:
            raise ValueError(f"季节必须为'summer'或'winter'，实际为{season}")
        
        # 第一步：从负荷数据计算输电曲线（绝对功率，MW）
        transmission_curve_absolute = DailyAllocationFromTransmissionCurve.calculate_transmission_curve_absolute(
            max_load, load_factors, unit)
        
        # 第二步：转换为能量分配系数
        allocation_coefficient = DailyAllocationFromTransmissionCurve.transmission_curve_to_allocation_coefficient(
            transmission_curve_absolute, method='direct')
        
        result = {
            'transmission_curve_absolute': transmission_curve_absolute,
            'allocation_coefficient': allocation_coefficient,
            'info': {
                'season': season,
                'max_load': max_load,
                'unit': unit,
                'transmission_curve_max': float(np.max(transmission_curve_absolute)),
                'transmission_curve_min': float(np.min(transmission_curve_absolute)),
                'transmission_curve_avg': float(np.mean(transmission_curve_absolute)),
                'allocation_coefficient_sum': float(np.sum(allocation_coefficient))
            }
        }
        
        # 第三步（可选）：如果有每日发电量，分配到每小时
        if daily_hydro_generation is not None or daily_renewable_generation is not None:
            # 计算每日总发电量
            daily_total = 0.0
            if daily_hydro_generation is not None:
                daily_total += daily_hydro_generation
            if daily_renewable_generation is not None:
                daily_total += daily_renewable_generation
            
            if daily_total > 0:
                # 分配到每小时
                hourly_allocation = DailyAllocationFromTransmissionCurve.allocate_daily_generation_to_hourly(
                    daily_total, allocation_coefficient)
                
                result['daily_total_generation'] = daily_total
                result['hourly_allocation'] = hourly_allocation
                result['info']['hourly_allocation_sum'] = float(np.sum(hourly_allocation))
                result['info']['hourly_allocation_max'] = float(np.max(hourly_allocation))
                result['info']['hourly_allocation_min'] = float(np.min(hourly_allocation))
        
        return result
    
    @staticmethod
    def process_monthly_to_daily_to_hourly(
        monthly_hydro_generation: np.ndarray,
        hourly_wind_power: np.ndarray,
        hourly_solar_power: np.ndarray,
        max_load: float,
        spring_load_factors: np.ndarray,
        summer_load_factors: np.ndarray,
        autumn_load_factors: np.ndarray,
        winter_load_factors: np.ndarray,
        unit: str = 'MW',
        segment_type: Optional[str] = None
    ) -> Dict:
        """
        完整处理流程：从月尺度水电发电量和小时尺度风光发电量到每小时分配
        
        参数:
        - monthly_hydro_generation: 12个月的水电发电量（MWh）
        - hourly_wind_power: 8760小时的风电出力（MW）
        - hourly_solar_power: 8760小时的光伏出力（MW）
        - max_load: 最大负荷值
        - spring_load_factors: 春季24小时负荷系数
        - summer_load_factors: 夏季24小时负荷系数
        - autumn_load_factors: 秋季24小时负荷系数
        - winter_load_factors: 冬季24小时负荷系数
        - unit: 最大负荷单位，'MW' 或 'GW'
        - segment_type: 是否分段，None/'three_segment'/'five_segment'
        
        返回:
        - 字典，包含每小时分配结果和处理信息
        """
        # 计算每月天数（365天）
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        monthly_hours = [d * 24 for d in monthly_days]
        
        # 确定每个月的季节
        month_seasons = ['winter', 'winter', 'winter', 'spring', 'spring', 'summer',
                        'summer', 'summer', 'autumn', 'autumn', 'autumn', 'winter']
        
        # 为每个季节预计算输电曲线和分配系数
        season_curves = {}
        for season in ['spring', 'summer', 'autumn', 'winter']:
            if season == 'spring':
                load_factors = spring_load_factors
            elif season == 'summer':
                load_factors = summer_load_factors
            elif season == 'autumn':
                load_factors = autumn_load_factors
            else:  # winter
                load_factors = winter_load_factors
            
            # 计算输电曲线
            transmission_curve = DailyAllocationFromTransmissionCurve.calculate_transmission_curve_absolute(
                max_load, load_factors, unit)
            
            # 可选：分段处理
            if segment_type is not None:
                transmission_curve, _ = LoadToTransmissionCurve.convert_to_segment_curve(
                    transmission_curve, segment_type)
            
            # 转换为分配系数
            allocation_coefficient = DailyAllocationFromTransmissionCurve.transmission_curve_to_allocation_coefficient(
                transmission_curve, method='direct')
            
            season_curves[season] = {
                'transmission_curve': transmission_curve,
                'allocation_coefficient': allocation_coefficient
            }
        
        # 逐月、逐日处理
        hourly_allocation = np.zeros(8760)  # 每小时分配的发电量（MWh）
        hourly_demand = np.zeros(8760)  # 每小时的总需求（MWh，相当于功率需求MW）
        
        hour_idx = 0
        for month in range(12):
            # 步骤1：月尺度水电发电量 → 日尺度水电发电量（平均）
            month_days = monthly_days[month]
            daily_hydro_generation = monthly_hydro_generation[month] / month_days  # MWh/天
            
            # 获取该月的季节和分配系数
            month_season = month_seasons[month]
            season = month_season  # 直接使用四个季节
            
            allocation_coefficient = season_curves[season]['allocation_coefficient']
            
            # 逐日处理
            for day in range(month_days):
                day_start_hour = hour_idx
                day_end_hour = min(hour_idx + 24, 8760)
                
                if day_start_hour >= 8760:
                    break
                
                # 计算该日的风光发电量（24小时总和，MWh）
                day_renewable_generation = np.sum(
                    hourly_wind_power[day_start_hour:day_end_hour] + 
                    hourly_solar_power[day_start_hour:day_end_hour]
                )  # MWh/天
                
                # 每日总发电量 = 日水电发电量 + 日风光发电量
                daily_total_generation = daily_hydro_generation + day_renewable_generation  # MWh/天
                
                # 按照输电曲线分配到每小时
                day_allocation = DailyAllocationFromTransmissionCurve.allocate_daily_generation_to_hourly(
                    daily_total_generation, allocation_coefficient)
                
                # 存储结果
                day_hours = day_end_hour - day_start_hour
                hourly_allocation[day_start_hour:day_end_hour] = day_allocation[:day_hours]
                hourly_demand[day_start_hour:day_end_hour] = day_allocation[:day_hours]  # 需求等于分配
                
                hour_idx += 24
                if hour_idx >= 8760:
                    break
        
        return {
            'hourly_allocation': hourly_allocation,  # 每小时分配的发电量（MWh）
            'hourly_demand': hourly_demand,  # 每小时的总需求（MWh，相当于功率需求MW）
            'season_curves': season_curves,
            'info': {
                'total_annual_allocation': float(np.sum(hourly_allocation)),
                'max_hourly_allocation': float(np.max(hourly_allocation)),
                'min_hourly_allocation': float(np.min(hourly_allocation)),
                'avg_hourly_allocation': float(np.mean(hourly_allocation))
            }
        }


# 便捷函数
def calculate_daily_allocation_from_load_data(
    max_load: float,
    load_factors: np.ndarray,
    daily_total_generation: float,
    unit: str = 'MW'
) -> np.ndarray:
    """
    便捷函数：从负荷数据计算每日发电量的小时分配
    
    参数:
    - max_load: 最大负荷值
    - load_factors: 24小时负荷系数
    - daily_total_generation: 每日总发电量（MWh）
    - unit: 最大负荷单位，'MW' 或 'GW'
    
    返回:
    - 24小时每小时分配的发电量（MWh）
    """
    # 计算输电曲线
    transmission_curve = DailyAllocationFromTransmissionCurve.calculate_transmission_curve_absolute(
        max_load, load_factors, unit)
    
    # 转换为分配系数
    allocation_coefficient = DailyAllocationFromTransmissionCurve.transmission_curve_to_allocation_coefficient(
        transmission_curve, method='direct')
    
    # 分配到每小时
    hourly_allocation = DailyAllocationFromTransmissionCurve.allocate_daily_generation_to_hourly(
        daily_total_generation, allocation_coefficient)
    
    return hourly_allocation

