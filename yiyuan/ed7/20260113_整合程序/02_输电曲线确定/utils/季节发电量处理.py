"""
季节发电量计算工具
将SOP计算的每月水电发电量、风、光每小时出力过程，按季节划分并计算平均每日发电量
"""

import numpy as np
import pandas as pd
from typing import Dict, Optional, Tuple
import json
import os


class SeasonalPowerGeneration:
    """季节发电量计算类"""
    
    # 季节划分：月份索引（0=1月, 1=2月, ..., 11=12月）
    # 春季(3-5月): month=2,3,4
    # 夏季(6-8月): month=5,6,7
    # 秋季(9-11月): month=8,9,10
    # 冬季(12-2月): month=11,0,1
    SEASON_MONTHS = {
        'spring': [2, 3, 4],      # 3-5月
        'summer': [5, 6, 7],      # 6-8月
        'autumn': [8, 9, 10],     # 9-11月
        'winter': [11, 0, 1]      # 12-2月
    }
    
    # 每月天数（365天）
    MONTHLY_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    
    @staticmethod
    def calculate_seasonal_hydro_generation(
        monthly_hydro_generation: np.ndarray,
        season_type: str = 'summer_winter'
    ) -> Dict[str, float]:
        """
        将SOP计算的每月水电发电量按季节划分，计算各季节的平均每日水电发电量
        
        参数:
        - monthly_hydro_generation: 水电发电量（MWh），可以是12个月或多年数据
        - season_type: 季节类型，'summer_winter'（夏冬两季）或 'four_seasons'（四季）
        
        返回:
        - 字典，包含各季节的平均每日水电发电量（MWh/天）
        """
        # 处理多年数据，计算每年的季节发电量，然后取平均值
        years = len(monthly_hydro_generation) // 12
        if years < 1:
            raise ValueError(f"水电发电量数据不足一年，实际为{len(monthly_hydro_generation)}个月")
            
        # 存储每年的季节发电量
        yearly_seasonal_results = []
        
        for year in range(years):
            # 获取当年12个月的数据
            year_data = monthly_hydro_generation[year*12 : (year+1)*12]
            
            year_result = {}
            
            if season_type == 'summer_winter':
                # 夏冬两季模式
                summer_months = [5, 6, 7]  # 6-8月
                winter_months = [11, 0, 1, 2, 3, 4, 8, 9, 10]  # 12-5月, 9-11月
                
                summer_total = 0
                summer_days = 0
                winter_total = 0
                winter_days = 0
                
                for month in range(12):
                    month_generation = year_data[month]
                    month_days = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                    
                    if month in summer_months:
                        summer_total += month_generation
                        summer_days += month_days
                    else:
                        winter_total += month_generation
                        winter_days += month_days
                
                year_result = {
                    'summer': summer_total / summer_days if summer_days > 0 else 0,
                    'winter': winter_total / winter_days if winter_days > 0 else 0
                }
                
            else:  # four_seasons
                # 四季模式
                for season, months in SeasonalPowerGeneration.SEASON_MONTHS.items():
                    season_total = 0
                    season_days = 0
                    for month in months:
                        season_total += year_data[month]
                        season_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
                    year_result[season] = season_total / season_days if season_days > 0 else 0
            
            yearly_seasonal_results.append(year_result)
        
        # 计算所有年份的平均值
        final_result = {}
        seasons = yearly_seasonal_results[0].keys()
        
        for season in seasons:
            season_values = [year_result[season] for year_result in yearly_seasonal_results]
            final_result[season] = np.mean(season_values)
        
        return final_result
    
    @staticmethod
    def calculate_seasonal_renewable_generation(
        hourly_wind_power: np.ndarray,
        hourly_solar_power: np.ndarray,
        season_type: str = 'summer_winter'
    ) -> Dict[str, Dict[str, float]]:
        """
        由风、光每小时出力过程，得到各季节的风、光每日平均发电量
        
        注意：此函数直接基于原始输入的小时级别风电/光伏数据计算，用于判断清洁能源出力高低，
              与输电曲线无关。输电曲线是后续步骤根据这些数据生成的。
        
        参数:
        - hourly_wind_power: 风电出力（MW），可以是8760小时或多年数据
        - hourly_solar_power: 光伏出力（MW），可以是8760小时或多年数据
        - season_type: 季节类型，'summer_winter'（夏冬两季）或 'four_seasons'（四季）
        
        返回:
        - 字典，包含各季节的风、光每日平均发电量（MWh/天）
        """
        # 处理多年数据，计算每年的季节发电量，然后取平均值
        years = len(hourly_wind_power) // 8760
        if years < 1:
            raise ValueError(f"风电出力数据不足一年，实际为{len(hourly_wind_power)}小时")
        if len(hourly_solar_power) != len(hourly_wind_power):
            raise ValueError(f"风电和光伏出力数据长度不一致，风电: {len(hourly_wind_power)}小时, 光伏: {len(hourly_solar_power)}小时")
        
        # 计算每月小时数
        monthly_hours = [d * 24 for d in SeasonalPowerGeneration.MONTHLY_DAYS]
        
        # 存储每年的季节发电量
        yearly_seasonal_results = []
        
        for year in range(years):
            # 获取当年8760小时的数据
            year_wind = hourly_wind_power[year*8760 : (year+1)*8760]
            year_solar = hourly_solar_power[year*8760 : (year+1)*8760]
            
            year_result = {}
            
            if season_type == 'summer_winter':
                # 夏冬两季模式
                summer_months = [5, 6, 7]  # 6-8月
                winter_months = [11, 0, 1, 2, 3, 4, 8, 9, 10]  # 12-5月, 9-11月
                
                summer_wind_total = 0
                summer_solar_total = 0
                summer_days = 0
                winter_wind_total = 0
                winter_solar_total = 0
                winter_days = 0
                
                hour_idx = 0
                for month in range(12):
                    month_hours = monthly_hours[month]
                    month_days = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                    month_end = min(hour_idx + month_hours, 8760)
                    
                    # 提取该月的小时级别数据（原始输入数据）
                    month_wind = year_wind[hour_idx:month_end]
                    month_solar = year_solar[hour_idx:month_end]
                    
                    # 计算该月的总发电量（MWh），直接基于小时级别原始数据
                    month_wind_total = np.sum(month_wind)
                    month_solar_total = np.sum(month_solar)
                    
                    if month in summer_months:
                        summer_wind_total += month_wind_total
                        summer_solar_total += month_solar_total
                        summer_days += month_days
                    else:
                        winter_wind_total += month_wind_total
                        winter_solar_total += month_solar_total
                        winter_days += month_days
                    
                    hour_idx += month_hours
                
                year_result = {
                    'summer': {
                        'wind': summer_wind_total / summer_days if summer_days > 0 else 0,
                        'solar': summer_solar_total / summer_days if summer_days > 0 else 0
                    },
                    'winter': {
                        'wind': winter_wind_total / winter_days if winter_days > 0 else 0,
                        'solar': winter_solar_total / winter_days if winter_days > 0 else 0
                    }
                }
                
            else:  # four_seasons
                # 四季模式
                year_result = {}
                for season, months in SeasonalPowerGeneration.SEASON_MONTHS.items():
                    season_wind_total = 0
                    season_solar_total = 0
                    season_days = 0
                    
                    hour_idx = 0
                    for month in range(12):
                        month_hours = monthly_hours[month]
                        month_days = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                        month_end = min(hour_idx + month_hours, 8760)
                        
                        if month in months:
                            # 提取该月的小时级别数据（原始输入数据）
                            month_wind = year_wind[hour_idx:month_end]
                            month_solar = year_solar[hour_idx:month_end]
                            
                            # 计算该月的总发电量（MWh），直接基于小时级别原始数据
                            season_wind_total += np.sum(month_wind)
                            season_solar_total += np.sum(month_solar)
                            season_days += month_days
                        
                        hour_idx += month_hours
                    
                    year_result[season] = {
                        'wind': season_wind_total / season_days if season_days > 0 else 0,
                        'solar': season_solar_total / season_days if season_days > 0 else 0
                    }
            
            yearly_seasonal_results.append(year_result)
        
        # 计算所有年份的平均值
        final_result = {}
        seasons = yearly_seasonal_results[0].keys()
        
        for season in seasons:
            season_wind_values = []
            season_solar_values = []
            
            for year_result in yearly_seasonal_results:
                season_wind_values.append(year_result[season]['wind'])
                season_solar_values.append(year_result[season]['solar'])
            
            final_result[season] = {
                'wind': np.mean(season_wind_values),
                'solar': np.mean(season_solar_values)
            }
        
        return final_result
    
    @staticmethod
    def calculate_thermal_daily_generation(
        thermal_installed_capacity: float,
        utilization_rate: float = 0.32
    ) -> float:
        """
        计算火电每日发电量
        
        参数:
        - thermal_installed_capacity: 火电装机容量（MW）
        - utilization_rate: 利用率，默认32%（0.32）
        
        返回:
        - 火电每日发电量（MWh/天）
        """
        # 理论火电每日发电量 = 装机容量 * 利用率 * 24小时
        daily_generation = thermal_installed_capacity * utilization_rate * 24
        return daily_generation
    
    @staticmethod
    def calculate_seasonal_csp_generation(
        hourly_csp_power: np.ndarray,
        season_type: str = 'summer_winter'
    ) -> Dict[str, float]:
        """
        由光热每小时出力过程，得到各季节的光热每日平均发电量
        
        参数:
        - hourly_csp_power: 8760小时的光热出力（MW）
        - season_type: 季节类型，'summer_winter'（夏冬两季）或 'four_seasons'（四季）
        
        返回:
        - 字典，包含各季节的光热每日平均发电量（MWh/天）
        """
        if len(hourly_csp_power) != 8760:
            raise ValueError(f"光热出力必须为8760小时，实际为{len(hourly_csp_power)}小时")
        
        if season_type == 'summer_winter':
            # 夏冬两季模式
            # 夏季：6-8月（month=5,6,7）
            # 冬季：12-2月（month=11,0,1）
            # 春季和秋季归入冬季
            summer_months = [5, 6, 7]  # 6-8月
            winter_months = [11, 0, 1, 2, 3, 4, 8, 9, 10]  # 12-5月, 9-11月
            
            # 计算各月的总发电量
            hour_idx = 0
            monthly_generation = np.zeros(12)
            for month in range(12):
                month_days = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                month_hours = month_days * 24
                month_generation = np.sum(hourly_csp_power[hour_idx:hour_idx + month_hours])
                monthly_generation[month] = month_generation
                hour_idx += month_hours
            
            # 按季节汇总
            summer_total = 0
            summer_days = 0
            winter_total = 0
            winter_days = 0
            
            for month in range(12):
                if month in summer_months:
                    summer_total += monthly_generation[month]
                    summer_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
                else:
                    winter_total += monthly_generation[month]
                    winter_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
            
            result = {
                'summer': summer_total / summer_days if summer_days > 0 else 0,
                'winter': winter_total / winter_days if winter_days > 0 else 0
            }
        else:  # four_seasons
            # 四季模式
            result = {}
            hour_idx = 0
            monthly_generation = np.zeros(12)
            for month in range(12):
                month_days = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                month_hours = month_days * 24
                month_generation = np.sum(hourly_csp_power[hour_idx:hour_idx + month_hours])
                monthly_generation[month] = month_generation
                hour_idx += month_hours
            
            for season, months in SeasonalPowerGeneration.SEASON_MONTHS.items():
                season_total = 0
                season_days = 0
                for month in months:
                    season_total += monthly_generation[month]
                    season_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
                result[season] = season_total / season_days if season_days > 0 else 0
        
        return result
    
    @staticmethod
    def process_all_sources(
        monthly_hydro_generation: np.ndarray,
        hourly_wind_power: np.ndarray,
        hourly_solar_power: np.ndarray,
        thermal_installed_capacity: float,
        power_sources_config: Dict,
        season_type: str = 'summer_winter',
        thermal_utilization_rate: float = 0.32,
        hourly_csp_power: Optional[np.ndarray] = None,
        hourly_gas_power: Optional[np.ndarray] = None
    ) -> Dict:
        """
        处理所有电源的季节发电量，考虑电源开启/关闭状态
        
        参数:
        - monthly_hydro_generation: 12个月的水电发电量（MWh）
        - hourly_wind_power: 8760小时的风电出力（MW）
        - hourly_solar_power: 8760小时的光伏出力（MW）
        - thermal_installed_capacity: 火电装机容量（MW）
        - power_sources_config: 电源配置字典，包含各电源的enabled状态
        - season_type: 季节类型，'summer_winter'（夏冬两季）或 'four_seasons'（四季）
        - thermal_utilization_rate: 火电利用率，默认32%
        - hourly_csp_power: 8760小时的光热出力（MW），可选
        - hourly_gas_power: 8760小时的气电出力（MW），可选。如果提供，将从8760小时数据计算每日发电量
        
        返回:
        - 字典，包含各季节各电源的平均每日发电量（MWh/天）
        """
        result = {}
        seasons = ['summer', 'winter'] if season_type == 'summer_winter' else ['spring', 'summer', 'autumn', 'winter']
        
        # 1. 水电发电量（按季节平均）
        hydro_enabled = power_sources_config.get('hydro', {}).get('enabled', False)
        if hydro_enabled:
            seasonal_hydro = SeasonalPowerGeneration.calculate_seasonal_hydro_generation(
                monthly_hydro_generation, season_type
            )
        else:
            seasonal_hydro = {season: 0.0 for season in seasons}
        
        # 2. 风、光发电量（按季节平均）
        wind_enabled = power_sources_config.get('wind', {}).get('enabled', False)
        solar_enabled = power_sources_config.get('solar', {}).get('enabled', False)
        
        if wind_enabled or solar_enabled:
            seasonal_renewable = SeasonalPowerGeneration.calculate_seasonal_renewable_generation(
                hourly_wind_power, hourly_solar_power, season_type
            )
        else:
            seasonal_renewable = {}
            for season in seasons:
                seasonal_renewable[season] = {'wind': 0.0, 'solar': 0.0}
        
        # 3. 光热发电量（按季节平均）
        csp_enabled = power_sources_config.get('csp', {}).get('enabled', False)
        if csp_enabled and hourly_csp_power is not None:
            seasonal_csp = SeasonalPowerGeneration.calculate_seasonal_csp_generation(
                hourly_csp_power, season_type
            )
        else:
            seasonal_csp = {season: 0.0 for season in seasons}
        
        # 4. 火电每日发电量（所有季节都一样）
        thermal_enabled = power_sources_config.get('thermal', {}).get('enabled', False)
        if thermal_enabled:
            thermal_daily = SeasonalPowerGeneration.calculate_thermal_daily_generation(
                thermal_installed_capacity, thermal_utilization_rate
            )
        else:
            thermal_daily = 0.0
        
        # 5. 气电发电量（按季节平均，从8760小时数据计算）
        gas_enabled = power_sources_config.get('gas', {}).get('enabled', False)
        if gas_enabled and hourly_gas_power is not None:
            seasonal_gas = SeasonalPowerGeneration.calculate_seasonal_csp_generation(
                hourly_gas_power, season_type
            )
        else:
            seasonal_gas = {season: 0.0 for season in seasons}
        
        # 整合结果
        for season in seasons:
            result[season] = {
                'hydro': seasonal_hydro.get(season, 0.0) if hydro_enabled else 0.0,
                'wind': seasonal_renewable.get(season, {}).get('wind', 0.0) if wind_enabled else 0.0,
                'solar': seasonal_renewable.get(season, {}).get('solar', 0.0) if solar_enabled else 0.0,
                'csp': seasonal_csp.get(season, 0.0) if csp_enabled else 0.0,
                'thermal': thermal_daily if thermal_enabled else 0.0,
                'gas': seasonal_gas.get(season, 0.0) if gas_enabled else 0.0
            }
        
        return result
    
    @staticmethod
    def save_to_excel(
        result: Dict,
        output_file: str,
        season_type: str = 'summer_winter'
    ):
        """
        将结果保存到Excel文件
        
        参数:
        - result: 处理结果字典
        - output_file: 输出文件路径
        - season_type: 季节类型
        """
        # 准备数据
        seasons = ['summer', 'winter'] if season_type == 'summer_winter' else ['spring', 'summer', 'autumn', 'winter']
        season_names = {
            'spring': '春季',
            'summer': '夏季',
            'autumn': '秋季',
            'winter': '冬季'
        }
        
        data = {
            '季节': [season_names.get(s, s) for s in seasons],
            '水电平均每日发电量(MWh/天)': [result[s].get('hydro', 0.0) for s in seasons],
            '风电平均每日发电量(MWh/天)': [result[s].get('wind', 0.0) for s in seasons],
            '光伏平均每日发电量(MWh/天)': [result[s].get('solar', 0.0) for s in seasons]
        }
        
        # 计算每日总发电量（只包含实际产生能量的电源，不包括储能和抽水蓄能）
        data['每日总发电量(MWh/天)'] = [
            data['水电平均每日发电量(MWh/天)'][i] +
            data['风电平均每日发电量(MWh/天)'][i] +
            data['光伏平均每日发电量(MWh/天)'][i]
            for i in range(len(seasons))
        ]
        
        # 计算清洁能源（水+风+光）总出力
        # 注意：此值用于判断清洁能源出力高低，完全基于原始输入数据：
        #       - 水电：从月度水电发电量数据计算
        #       - 风电：从8760小时风电出力数据计算
        #       - 光伏：从8760小时光伏出力数据计算
        #       与输电曲线无关，输电曲线是后续步骤根据这些数据生成的
        data['清洁能源总出力(MWh/天)'] = [
            data['水电平均每日发电量(MWh/天)'][i] +
            data['风电平均每日发电量(MWh/天)'][i] +
            data['光伏平均每日发电量(MWh/天)'][i]
            for i in range(len(seasons))
        ]
        
        df = pd.DataFrame(data)
        
        # 保存到Excel
        os.makedirs(os.path.dirname(output_file) if os.path.dirname(output_file) else '.', exist_ok=True)
        
        # 创建Excel writer对象，以便写入多个sheet
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='季节发电量')
            
            # 如果有清洁能源识别结果，保存到单独的sheet
            if '_clean_energy_high_seasons' in result:
                clean_energy_seasons = result['_clean_energy_high_seasons']
                season_names = {
                    'spring': '春季',
                    'summer': '夏季',
                    'autumn': '秋季',
                    'winter': '冬季'
                }
                clean_energy_df = pd.DataFrame({
                    '清洁能源出力高的季节': [season_names.get(s, s) for s in clean_energy_seasons]
                })
                clean_energy_df.to_excel(writer, index=False, sheet_name='清洁能源识别')
        
        print(f"\n结果已保存到: {output_file}")
        print("\n各季节平均每日发电量:")
        print(df.to_string(index=False))



