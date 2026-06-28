# -*- coding: utf-8 -*-
"""
水风光储互补能源系统优化调度程序
包含多电源优化、数据加载、结果可视化等功能的完整单文件实�?
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta
from typing import Optional, Tuple, Dict, List, Union
import json
from pathlib import Path
import warnings
warnings.filterwarnings('ignore')

def allocation_coefficient_to_peak_valley(allocation_curve: np.ndarray, normalize: bool = True) -> np.ndarray:
    """
    将能量分配系数转换为峰谷比格�?
    
    参数:
    - allocation_curve: 能量分配系数数组�?4小时），总和应为1.0
    - normalize: 是否标准化使平均值为1.0
    
    返回:
    - 峰谷比格式的数组
    """
    # 首先将能量分配系数转换为相对比例
    # 假设一�?4小时的平均值为 1/24 �?0.0417
    avg_allocation = 1.0 / 24  # 平均分配系数
    
    # 转换为峰谷比：将分配系数相对于平均分配系数的比例作为峰谷�?
    peak_valley_curve = allocation_curve / avg_allocation
    
    if normalize:
        # 确保平均值为1.0
        mean_value = np.mean(peak_valley_curve)
        if mean_value > 0:
            peak_valley_curve = peak_valley_curve / mean_value
    
    return peak_valley_curve


class MultiSourceOptimization:
    """多电源优化调度模�?""
    
    def __init__(self, hydro_capacity: float, wind_capacity: float, solar_capacity: float, 
                 battery_capacity: float, battery_power: float, hours_per_year: int = 8760):
        """
        初始化多电源优化模型
        
        参数:
        - hydro_capacity: 水电装机容量 (MW)
        - wind_capacity: 风电装机容量 (MW)  
        - solar_capacity: 光伏装机容量 (MW)
        - battery_capacity: 储能容量 (MWh)
        - battery_power: 储能功率 (MW)
        - hours_per_year: 一年的小时�?(默认8760)
        """
        self.hydro_capacity = hydro_capacity
        self.wind_capacity = wind_capacity
        self.solar_capacity = solar_capacity
        self.battery_capacity = battery_capacity
        self.battery_power = battery_power
        self.hours_per_year = hours_per_year
        
        # 初始化结果存�?
        self.results = {}
        
    def optimize_dispatch(self, 
                         wind_power: np.ndarray,
                         solar_power: np.ndarray,
                         hydro_power: np.ndarray,
                         load_demand: np.ndarray,
                         transmission_limit: np.ndarray,
                         battery_efficiency: float = 0.9,
                         max_charge_discharge_cycles: int = 3000) -> Dict[str, np.ndarray]:
        """
        优化调度计算
        
        参数:
        - wind_power: 风电出力序列 (MW)
        - solar_power: 光伏出力序列 (MW)
        - hydro_power: 水电出力序列 (MW)
        - load_demand: 负荷需求序�?(MW)
        - transmission_limit: 通道传输限制序列 (MW)
        - battery_efficiency: 储能效率 (默认0.9)
        - max_charge_discharge_cycles: 最大充放电次数 (默认3000)
        
        返回:
        - 包含各电源出力、储能状态等信息的字�?
        """
        # 验证输入数据长度
        assert len(wind_power) == self.hours_per_year, f"风电数据长度应为{self.hours_per_year}，实际为{len(wind_power)}"
        assert len(solar_power) == self.hours_per_year, f"光伏数据长度应为{self.hours_per_year}，实际为{len(solar_power)}"
        assert len(hydro_power) == self.hours_per_year, f"水电数据长度应为{self.hours_per_year}，实际为{len(hydro_power)}"
        assert len(load_demand) == self.hours_per_year, f"负荷数据长度应为{self.hours_per_year}，实际为{len(load_demand)}"
        assert len(transmission_limit) == self.hours_per_year, f"通道限制数据长度应为{self.hours_per_year}，实际为{len(transmission_limit)}"
        
        # 初始化变�?
        battery_energy = np.zeros(self.hours_per_year)  # 储能电量 (MWh)
        battery_charge = np.zeros(self.hours_per_year)  # 储能充电功率 (MW)
        battery_discharge = np.zeros(self.hours_per_year)  # 储能放电功率 (MW)
        wind_output = np.zeros(self.hours_per_year)  # 风电实际出力 (MW)
        solar_output = np.zeros(self.hours_per_year)  # 光伏实际出力 (MW)
        hydro_output = np.zeros(self.hours_per_year)  # 水电实际出力 (MW)
        curtailment = np.zeros(self.hours_per_year)  # 弃电 (MW)
        load_loss = np.zeros(self.hours_per_year)  # 失负�?(MW)
        total_power = np.zeros(self.hours_per_year)  # 总出�?(MW)
        channel_demand = np.zeros(self.hours_per_year)  # 通道需�?(MW)
        
        # 储能初始状态（假设初始电量为容量的50%�?
        initial_energy = self.battery_capacity * 0.5
        
        # 按小时进行优化调�?
        for t in range(self.hours_per_year):
            # 当前时刻可用资源
            available_wind = wind_power[t]
            available_solar = solar_power[t]
            available_hydro = hydro_power[t]
            
            # 通道传输限制
            channel_limit = transmission_limit[t]
            
            # 负荷需�?
            demand = load_demand[t]
            
            # 当前时刻的储能状�?
            current_energy = initial_energy if t == 0 else battery_energy[t-1]
            
            # 计算当前时刻的优化调�?
            # 首先满足负荷需求，然后利用多余电力充电，若仍有多余则弃�?
            
            # 按优先级调度：水电、风电、光伏、储�?
            # 这里采用简化的调度策略
            total_available = available_hydro + available_wind + available_solar
            
            # 首先保证负荷需�?
            if total_available >= demand:
                # 可用电量充足
                power_for_demand = demand
                
                # 计算剩余电量用于充电
                remaining_power = total_available - demand
                
                # 计算储能充放电能�?
                max_charge = min(self.battery_power, 
                                (self.battery_capacity - current_energy) / battery_efficiency)  # 最大充电量
                max_discharge = min(self.battery_power, 
                                   current_energy * battery_efficiency)  # 最大放电量
                
                # 如果有剩余电量，优先用于充电
                if remaining_power > 0 and max_charge > 0:
                    charge_amount = min(remaining_power, max_charge)
                    actual_charge = min(charge_amount, max_charge)
                    
                    # 更新储能状�?
                    battery_energy[t] = current_energy + actual_charge * battery_efficiency
                    battery_charge[t] = actual_charge
                    
                    # 重新计算可用于负荷的电量
                    power_after_charge = remaining_power - actual_charge
                    if power_after_charge < 0:
                        power_after_charge = 0
                        
                    total_dispatch = power_for_demand + power_after_charge
                else:
                    total_dispatch = min(total_available, channel_limit)
                    battery_energy[t] = current_energy
            else:
                # 可用电量不足，需要失负荷
                total_dispatch = total_available
                load_loss[t] = max(0, demand - total_available)
                
                # 在电量不足的情况下，也要考虑储能放电
                max_discharge = min(self.battery_power, 
                                   current_energy * battery_efficiency)  # 最大放电量
                if max_discharge > 0:
                    discharge_amount = min(max_discharge, 
                                         max(0, demand - total_available))
                    actual_discharge = discharge_amount
                    
                    # 更新储能状�?
                    battery_energy[t] = current_energy - actual_discharge / battery_efficiency
                    battery_discharge[t] = actual_discharge
                    total_dispatch += actual_discharge
                    load_loss[t] = max(0, demand - total_dispatch)
                else:
                    battery_energy[t] = current_energy
                
                # 在这种情况下没有弃电，因为电量不�?
                remaining_power = 0
            
            # 根据通道限制调整总出�?
            total_dispatch = min(total_dispatch, channel_limit)
            
            # 分配各电源出力（简化分配，按比例分配）
            if total_available > 0:
                hydro_ratio = available_hydro / total_available if total_available > 0 else 0
                wind_ratio = available_wind / total_available if total_available > 0 else 0
                solar_ratio = available_solar / total_available if total_available > 0 else 0
                
                hydro_output[t] = min(available_hydro, total_dispatch * hydro_ratio)
                
                remaining_after_hydro = total_dispatch - hydro_output[t]
                wind_output[t] = min(available_wind, remaining_after_hydro * (wind_ratio / (wind_ratio + solar_ratio)) if (wind_ratio + solar_ratio) > 0 else 0)
                
                remaining_after_wind = remaining_after_hydro - wind_output[t]
                solar_output[t] = min(available_solar, remaining_after_wind)
            else:
                hydro_output[t] = 0
                wind_output[t] = 0
                solar_output[t] = 0
            
            # 计算总出�?
            total_power[t] = hydro_output[t] + wind_output[t] + solar_output[t] + battery_discharge[t] - battery_charge[t]
            
            # 计算弃电（如果总出力小于可用发电量，则有弃电）
            total_generation = available_hydro + available_wind + available_solar
            theoretical_curtailment = max(0, total_generation - total_dispatch)
            
            # 实际弃电要考虑储能充电
            actual_curtailment = max(0, theoretical_curtailment - battery_charge[t])
            curtailment[t] = actual_curtailment
            
            # 通道需求（等于负荷需求和传输限制的最小值）
            channel_demand[t] = min(demand, channel_limit)
            
            # 确保储能电量在合理范围内
            battery_energy[t] = max(0, min(self.battery_capacity, battery_energy[t]))
        
        # 存储结果
        result_dict = {
            '水电出力(MW)': hydro_output,
            '风电出力(MW)': wind_output,
            '光伏出力(MW)': solar_output,
            '储能出力(MW)': battery_discharge - battery_charge,
            '储能充电(MW)': battery_charge,
            '储能放电(MW)': battery_discharge,
            '总出�?MW)': total_power,
            '通道需�?MW)': channel_demand,
            '弃电(MW)': curtailment,
            '失负�?MW)': load_loss
        }
        
        # 确保储能充电不超过理论弃�?
        total_power = (result_dict['水电出力(MW)'] + 
                      result_dict['风电出力(MW)'] + 
                      result_dict['光伏出力(MW)'])
        channel_demand = result_dict['通道需�?MW)']
        
        # 为了确保充电量不超过弃电量，我们使用以下逻辑�?
        # 1. 先计算理论弃�?= max(0, 总出�?- 通道需�?
        theoretical_curtailment = np.maximum(0, total_power - channel_demand)
        # 2. 实际弃电 = 理论弃电 - 充电量（但充电量不应该超过理论弃电）
        # 如果充电量超过理论弃电，输出警告并修�?
        total_charge = np.zeros(self.hours_per_year)
        if '储能充电(MW)' in self.results:
            total_charge += self.results['储能充电(MW)']
        if '抽水蓄能充能(MW)' in self.results:
            total_charge += self.results['抽水蓄能充能(MW)']
        
        total_curtailment = np.maximum(0, theoretical_curtailment - total_charge)
        # 3. 如果充电量超过理论弃电，输出警告并修�?
        charge_exceed_mask = total_charge > theoretical_curtailment + 1e-6
        if np.any(charge_exceed_mask):
            exceed_count = np.sum(charge_exceed_mask)
            print(f"警告：检测到 {exceed_count} 个时段的充电量超过理论弃电量，将进行修正")
            # 修正：将充电量限制为不超过理论弃�?
            if '储能充电(MW)' in self.results:
                battery_charge_corrected = np.minimum(self.results['储能充电(MW)'], theoretical_curtailment)
                self.results['储能充电(MW)'] = battery_charge_corrected
            # 重新计算总充电量和弃�?
            total_charge = np.zeros(self.hours_per_year)
            if '储能充电(MW)' in self.results:
                total_charge += self.results['储能充电(MW)']
            total_curtailment = np.maximum(0, theoretical_curtailment - total_charge)
        
        load_loss = np.maximum(0, channel_demand - total_power)
        
        result_dict['总弃�?MW)'] = total_curtailment
        result_dict['弃电(MW)'] = total_curtailment  # 添加别名以兼容可视化模块
        result_dict['失负�?MW)'] = load_loss
        
        # 添加储能充电和抽蓄充能数据（如果有）
        if '储能充电(MW)' in self.results:
            result_dict['储能充电(MW)'] = self.results['储能充电(MW)']
        if '抽水蓄能充能(MW)' in self.results:
            result_dict['充能(MW)'] = self.results['抽水蓄能充能(MW)']
        
        return pd.DataFrame(result_dict)


# 以下�?data_loader.py 模块的代码整�?
"""
数据加载和处理模�?
"""

class DataLoader:
    """数据加载�?""
    
    @staticmethod
    def load_monthly_data(file_path: Optional[str] = None, 
                         monthly_hydro: Optional[np.ndarray] = None,
                         monthly_inflow: Optional[np.ndarray] = None) -> Dict:
        """
        加载月尺度数�?
        
        参数:
        - file_path: Excel或CSV文件路径（可选）
        - monthly_hydro: 直接提供月尺度水电发电量数组（可选）
        - monthly_inflow: 直接提供月尺度入库流量数组（可选）
        
        返回:
        - 包含monthly_hydro_generation和monthly_inflow的字�?
        """
        if file_path:
            # 从文件加�?
            if file_path.endswith('.xlsx') or file_path.endswith('.xls'):
                df = pd.read_excel(file_path)
            else:
                df = pd.read_csv(file_path)
            
            monthly_hydro = df['水电发电�?].values if '水电发电�? in df.columns else None
            monthly_inflow = df['入库流量'].values if '入库流量' in df.columns else None
        
        if monthly_hydro is None or monthly_inflow is None:
            raise ValueError("必须提供月尺度数据（通过文件或直接数组）")
        
        return {
            'monthly_hydro_generation': monthly_hydro,
            'monthly_inflow': monthly_inflow
        }
    
    @staticmethod
    def load_renewable_power(file_path: Optional[str] = None,
                            wind_power: Optional[np.ndarray] = None,
                            solar_power: Optional[np.ndarray] = None) -> Dict:
        """
        加载风、光小时尺度出力数据
        
        参数:
        - file_path: Excel或CSV文件路径（可选）
        - wind_power: 直接提供风电出力数组（可选）
        - solar_power: 直接提供光伏出力数组（可选）
        
        返回:
        - 包含wind_power和solar_power的字�?
        """
        if file_path:
            # 从文件加�?
            if file_path.endswith('.xlsx') or file_path.endswith('.xls'):
                df = pd.read_excel(file_path)
            else:
                df = pd.read_csv(file_path)
            
            wind_power = df['风电出力'].values if '风电出力' in df.columns else wind_power
            solar_power = df['光伏出力'].values if '光伏出力' in df.columns else solar_power
        
        if wind_power is None or solar_power is None:
            raise ValueError("必须提供风、光出力数据（通过文件或直接数组）")
        
        return {
            'wind_power': wind_power,
            'solar_power': solar_power
        }
    
    @staticmethod
    def load_renewable_power_31years(scenario='ssp245', data_dir=''):
        """
        加载31年（2035-2065年）风光实际数据
        
        参数:
            scenario: str, SSP情景选择
                - 'ssp126': 低碳排放情景
                - 'ssp245': 中等碳排放情景（默认�?
                - 'ssp370': 中高碳排放情�?
                - 'ssp585': 高碳排放情景
            data_dir: str, 数据目录路径（如果为空，则使用默认路径）
        
        返回:
            dict: {'wind': ndarray, 'solar': ndarray}
                - wind: 风电出力 (MW), 长度271560
                - solar: 光伏出力 (MW), 长度271560
        """
        print(f"\n[数据加载] 正在加载{scenario.upper()}情景数据...")
        
        # 确定数据文件路径
        if data_dir:
            base_dir = Path(data_dir)
        else:
            # 默认路径：从当前模块目录向上2�?
            current_module_dir = Path(__file__).parent  # 03_模拟运行
            base_dir = current_module_dir.parent / '输入数据' / '输入数据'
        
        wind_file = base_dir / '风电小时尺度出力.xlsx'
        solar_file = base_dir / '光伏小时尺度出力.xlsx'
        
        # 检查文件是否存�?
        if not wind_file.exists():
            raise FileNotFoundError(f"风电数据文件不存�? {wind_file}")
        if not solar_file.exists():
            raise FileNotFoundError(f"光伏数据文件不存�? {solar_file}")
        
        # 读取风电数据
        print(f"  - 读取风电数据: {wind_file.name}")
        wind_df = pd.read_excel(wind_file, sheet_name=scenario)
        wind_power_mw = wind_df['P_风电_MW'].values
        wind_power = wind_power_mw  # MW �?MW
        
        # 读取光伏数据
        print(f"  - 读取光伏数据: {solar_file.name}")
        solar_df = pd.read_excel(solar_file, sheet_name=scenario)
        solar_power_mw = solar_df['P_光伏_MW'].values
        solar_power = solar_power_mw  # MW �?MW
        
        # 验证数据长度
        expected_length = 31 * 8760  # 31�?× 8760小时 = 271,560
        if len(wind_power) != expected_length:
            raise ValueError(f"风电数据长度错误: {len(wind_power)} != {expected_length}")
        if len(solar_power) != expected_length:
            raise ValueError(f"光伏数据长度错误: {len(solar_power)} != {expected_length}")
        
        # 验证时间范围
        start_time = pd.to_datetime(wind_df['Time'].iloc[0])
        end_time = pd.to_datetime(wind_df['Time'].iloc[-1])
        print(f"  - 时间范围: {start_time} - {end_time}")
        print(f"  - 数据长度: {len(wind_power)} 小时 ({len(wind_power)//8760} �?")
        print(f"  - 风电出力范围: {wind_power.min():.2f} - {wind_power.max():.2f} MW")
        print(f"  - 光伏出力范围: {solar_power.min():.2f} - {solar_power.max():.2f} MW")
        print(f"[数据加载] 成功加载{scenario.upper()}情景数据！\n")
        
        return {
            'wind': wind_power,
            'solar': solar_power
        }
    
    @staticmethod
    def load_power_from_coefficient_file(file_path: str, 
                                        installed_capacity: float,
                                        source_name: str = "电源",
                                        total_hours: int = 8760) -> np.ndarray:
        """
        从Excel文件读取出力系数并计算电源出�?
        
        支持两种格式�?
        1. 纯数字格式：�?列是出力系数�?-1之间�?
        2. 功率格式：包�?Time'列和'P_XXX_MW'列（MW单位�?
        
        参数:
        - file_path: Excel文件路径（出力系数文件）
        - installed_capacity: 装机容量（MW�?
        - source_name: 电源名称（用于错误提示）
        - total_hours: 总小时数（默�?760�?
        
        返回:
        - 8760小时的出力数组（MW�?
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"{source_name}出力系数文件不存�? {file_path}")
        
        try:
            # 先尝试读取带表头的格�?
            df = pd.read_excel(file_path)
            
            # 检查行�?
            if len(df) > total_hours:
                print(f"[注意] {source_name} 读取到了 {len(df)} 行数�?(标准应为{total_hours}�?。将只使用前{total_hours}行�?)
                df = df.iloc[:total_hours]
            elif len(df) < total_hours:
                raise ValueError(f"{source_name}数据行数不足：需要{total_hours}行，实际{len(df)}�?)
            
            # 判断数据格式
            if 'Time' in df.columns or 'time' in df.columns:
                # 格式2：包含Time列和功率列（MW单位�?
                # 查找功率列（可能�?P_风电_MW, P_光伏_MW 等）
                power_col = None
                for col in df.columns:
                    if col.startswith('P_') and col.endswith('_MW'):
                        power_col = col
                        break
                
                if power_col is None:
                    raise ValueError(f"{source_name}数据文件中未找到功率列（格式应为'P_XXX_MW'�?)
                
                # 读取功率数据（MW单位�?
                power_mw = df[power_col].values
                # 保持MW单位：MW ÷ 1 = MW
                power_output = power_mw
                
                print(f"[成功] 已加�?{source_name} 数据（功率格式），行�? {len(df)}，出力范�? {power_output.min():.2f} - {power_output.max():.2f} MW")
            else:
                # 格式1：第1列是出力系数
                coefficient = df.iloc[:, 0].values
                
                # 计算出力：出力系�?× 装机容量
                power_output = coefficient * installed_capacity
                
                print(f"[成功] 已加�?{source_name} 数据（系数格式），行�? {len(df)}，出力范�? {power_output.min():.2f} - {power_output.max():.2f} MW")
            
            return power_output
            
        except Exception as e:
            raise ValueError(f"读取{source_name}出力系数文件失败: {e}")
    
    @staticmethod
    def calculate_thermal_power(installed_capacity: float,
                               regulation_factor: float = 0.40,
                               total_hours: int = 8760) -> np.ndarray:
        """
        计算火电固定出力
        
        根据《各电源出力计算方法》文档：
        - 火电固定出力 = 装机容量 × 调节参数（如40%�?
        
        参数:
        - installed_capacity: 装机容量（MW�?
        - regulation_factor: 调节参数（默�?.40，即40%�?
        - total_hours: 总小时数（默�?760�?
        
        返回:
        - 8760小时的固定出力数组（MW�?
        """
        fixed_output = installed_capacity * regulation_factor
        thermal_power = np.full(total_hours, fixed_output)
        print(f"[成功] 火电固定出力计算完成：{fixed_output:.2f} MW（容量×{regulation_factor*100:.0f}%�?)
        return thermal_power
    
    @staticmethod
    def load_reservoir_params(file_path: Optional[str] = None,
                              params: Optional[Dict] = None) -> Dict:
        """
        加载水库参数
        
        参数:
        - file_path: JSON文件路径（可选）
        - params: 直接提供参数字典（可选）
        
        返回:
        - 水库参数字典
        """
        if file_path:
            with open(file_path, 'r', encoding='utf-8') as f:
                params = json.load(f)
        
        if params is None:
            raise ValueError("必须提供水库参数（通过文件或直接字典）")
        
        # 验证必需参数
        required_params = ['installed_capacity', 'Z_dead', 'Z_normal',
                          'min_discharge', 'max_discharge']
        for param in required_params:
            if param not in params:
                raise ValueError(f"缺少必需参数: {param}")
        
        # 设置默认�?
        defaults = {
            'reservoir_area': 100,  # km²
            'efficiency': 0.85,
            'Zstr': None
        }
        
        for key, value in defaults.items():
            if key not in params:
                params[key] = value
        
        if params['Zstr'] is None:
            params['Zstr'] = (params['Z_dead'] + params['Z_normal']) / 2
        
        return params
    
    @staticmethod
    def load_typical_day_curve(file_path: Optional[str] = None,
                               curve: Optional[np.ndarray] = None,
                               curve_type: str = 'three_segment',
                               season: str = 'summer') -> np.ndarray:
        """
        加载典型日输电曲线（向后兼容函数，推荐使用load_seasonal_curves�?
        
        参数:
        - file_path: Excel或CSV文件路径（可选）
        - curve: 直接提供曲线数组（可选）
        - curve_type: 曲线类型�?three_segment' �?'five_segment'
        - season: 季节类型�?summer'（夏季）�?'winter'（冬季）
                   向后兼容�?flood'（等同于'summer'），'non_flood'（等同于'winter'�?
        
        返回:
        - 24小时典型日曲线数组（峰谷比或能量分配系数�?
        
        注意:
        - Excel文件应包�?夏季"�?冬季"两列，每�?4个数�?
        - 如果使用峰谷比格式，各时段值表示相对于平均值的比例
        - 如果使用能量分配系数格式，各时段值总和应为1.0（或24，如果以小时为单位）
        """
        if file_path:
            # 从文件加�?
            if file_path.endswith('.xlsx') or file_path.endswith('.xls'):
                # 尝试读取"典型日曲�?sheet（如果存在）
                try:
                    df = pd.read_excel(file_path, sheet_name='典型日曲�?)
                except (ValueError, KeyError):
                    # 如果不存�?典型日曲�?sheet，读取默认sheet
                    try:
                        df = pd.read_excel(file_path, sheet_name=0)
                    except:
                        df = pd.read_excel(file_path)
            else:
                df = pd.read_csv(file_path)
            
            # 查找夏季/冬季列（标准格式�?
            if '夏季' in df.columns and '冬季' in df.columns:
                if season in ('summer', 'flood'):
                    curve = df['夏季'].values
                elif season in ('winter', 'non_flood'):
                    curve = df['冬季'].values
                else:
                    raise ValueError(f"未知的季节类�? {season}，应使用'summer'�?winter'")
            elif 'summer' in df.columns and 'winter' in df.columns:
                # 支持英文列名
                if season in ('summer', 'flood'):
                    curve = df['summer'].values
                elif season in ('winter', 'non_flood'):
                    curve = df['winter'].values
                else:
                    raise ValueError(f"未知的季节类�? {season}，应使用'summer'�?winter'")
            else:
                # 如果没有找到列名，使用位置索�?
                if season in ('summer', 'flood'):
                    curve = df.iloc[:, 1].values  # 第二列（夏季�?
                elif season in ('winter', 'non_flood'):
                    curve = df.iloc[:, 2].values  # 第三列（冬季�?
                else:
                    raise ValueError(f"未知的季节类�? {season}，且无法通过位置索引识别（需�?夏季'/'冬季'列名�?)
        
        if curve is None:
            # 生成默认曲线（基于图1的描述）
            curve = DataLoader._generate_default_curve(curve_type, season)
        
        if len(curve) != 24:
            raise ValueError("典型日曲线必须为24小时")
        
        return curve
    
    @staticmethod
    def detect_curve_format(curve: np.ndarray, tolerance: float = 0.01) -> Tuple[str, str]:
        """
        自动检测曲线格式（峰谷比、能量分配系数或固定出力值）
        
        参数:
        - curve: 24小时典型日曲线数�?
        - tolerance: 判断为能量分配系数的容差（默�?.01，即总和�?.99~1.01之间�?
        
        返回:
        - (format_type, message): 格式类型�?peak_valley'�?allocation_coefficient' �?'fixed_power'）和说明信息
        """
        curve_sum = np.sum(curve)
        curve_mean = np.mean(curve)
        curve_max = np.max(curve)
        curve_min = np.min(curve)
        
        # 检查是否为能量分配系数格式（总和接近1.0�?
        if abs(curve_sum - 1.0) <= tolerance:
            return 'allocation_coefficient', f"检测为能量分配系数格式（总和={curve_sum:.6f}�?
        
        # 检查是否为固定出力值格式（数值较大，通常�?000以上�?
        # 固定出力值格式：数值较大（通常>500），且变化范围较�?
        if curve_max > 500 and (curve_max - curve_min) > 100:
            return 'fixed_power', f"检测为固定出力值格式（最大�?{curve_max:.2f}，最小�?{curve_min:.2f}，总和={curve_sum:.2f}�?
        
        # 检查是否为峰谷比格式（平均值接�?.0或总和在合理范围内�?
        # 峰谷比格式：总和通常�?5~30之间（取决于峰谷差异），平均值接�?.0
        if curve_mean > 0 and (abs(curve_mean - 1.0) <= 0.5 or (curve_sum >= 10 and curve_sum <= 50)):
            return 'peak_valley', f"检测为峰谷比格式（总和={curve_sum:.4f}，平均�?{curve_mean:.4f}�?
        
        # 如果无法确定，默认视为峰谷比格式
        return 'peak_valley', f"无法确定格式，默认为峰谷比格式（总和={curve_sum:.4f}，平均�?{curve_mean:.4f}�?
    
    @staticmethod
    def normalize_to_peak_valley(curve: np.ndarray, format_type: str = None) -> Tuple[np.ndarray, str]:
        """
        将曲线统一转换为峰谷比格式（内部使用格式）
        
        参数:
        - curve: 24小时典型日曲线数�?
        - format_type: 曲线格式类型�?peak_valley' �?'allocation_coefficient'），如果为None则自动检�?
        
        返回:
        - (normalized_curve, format_info): 归一化后的峰谷比曲线和格式信�?
        """
        if format_type is None:
            format_type, format_info = DataLoader.detect_curve_format(curve)
        else:
            if format_type == 'peak_valley':
                format_info = "峰谷比格�?
            elif format_type == 'allocation_coefficient':
                format_info = "能量分配系数格式"
            else:
                format_type, format_info = DataLoader.detect_curve_format(curve)
        
        # 转换为峰谷比格式
        if format_type == 'allocation_coefficient':
            # 从能量分配系数转换为峰谷比（归一化后平均�?1.0�?
            normalized_curve = allocation_coefficient_to_peak_valley(curve, normalize=True)
            conversion_info = f"已从能量分配系数转换为峰谷比格式"
        else:
            # 已经是峰谷比格式，归一化使平均值为1.0
            curve_mean = np.mean(curve)
            if curve_mean > 0:
                normalized_curve = curve / curve_mean
            else:
                normalized_curve = np.ones_like(curve)
            conversion_info = f"已归一化为峰谷比格式（平均�?1.0�?
        
        full_info = f"{format_info}，{conversion_info}"
        return normalized_curve, full_info
    
    @staticmethod
    def load_seasonal_curves(file_path: Optional[str] = None, 
                             auto_detect_format: bool = True,
                             normalize_to_peak_valley: bool = True,
                             use_fixed_power: bool = False) -> Dict[str, np.ndarray]:
        """
        加载季节性典型日输电曲线（夏季和冬季�?
        
        参数:
        - file_path: Excel或CSV文件路径
                     文件格式要求�?
                     - 必须包含"夏季"�?冬季"两列（或'summer'�?winter'�?
                     - 每列24个数值，表示24小时的曲线�?
                     - 数值可以是峰谷比（相对平均值）、能量分配系数（总和=1.0）或固定出力值（MW�?
        - auto_detect_format: 是否自动检测格式（默认True�?
        - normalize_to_peak_valley: 是否统一转换为峰谷比格式（默认True�?
                                   如果检测到固定出力值格式，将忽略此参数，直接返回原始�?
        - use_fixed_power: 是否强制使用固定出力值格式（默认False�?
                          如果为True，将不进行格式转换，直接返回原始�?
        
        返回:
        - 包含 'summer' �?'winter' 两个键的字典，每个值为24小时典型日曲线数�?
        - 如果 normalize_to_peak_valley=True 且不是固定出力值格式，返回值为归一化后的峰谷比格式（平均�?1.0�?
        - 如果是固定出力值格式，返回值为原始固定出力值（MW�?
        - 字典还包�?'format_info' 键，提供格式识别信息
        - 字典还包�?'is_fixed_power' 键，标识是否为固定出力值格�?
        """
        if file_path is None:
            raise ValueError("必须提供文件路径以加载季节性曲�?)
        
        # 从文件加�?
        if file_path.endswith('.xlsx') or file_path.endswith('.xls'):
            # 尝试读取"典型日曲�?sheet（如果存在）
            try:
                df = pd.read_excel(file_path, sheet_name='典型日曲�?)
            except (ValueError, KeyError):
                # 如果不存�?典型日曲�?sheet，读取默认sheet
                try:
                    df = pd.read_excel(file_path, sheet_name=0)
                except:
                    df = pd.read_excel(file_path)
        else:
            df = pd.read_csv(file_path)
        
        # 查找夏季和冬季列
        if '夏季' in df.columns and '冬季' in df.columns:
            summer_curve = df['夏季'].values
            winter_curve = df['冬季'].values
        elif 'summer' in df.columns and 'winter' in df.columns:
            summer_curve = df['summer'].values
            winter_curve = df['winter'].values
        else:
            # 尝试使用位置索引（假设第一列是小时，第二列是夏季，第三列是冬季�?
            if df.shape[1] >= 3:
                summer_curve = df.iloc[:, 1].values  # 第二�?
                winter_curve = df.iloc[:, 2].values  # 第三�?
            else:
                raise ValueError(f"无法找到夏季和冬季列。文件列�? {df.columns.tolist()}")
        
        # 验证曲线长度
        if len(summer_curve) != 24:
            raise ValueError(f"夏季曲线必须�?4小时，实际为{len(summer_curve)}小时")
        if len(winter_curve) != 24:
            raise ValueError(f"冬季曲线必须�?4小时，实际为{len(winter_curve)}小时")
        
        # 自动检测格�?
        format_info = {}
        is_fixed_power = use_fixed_power
        
        if auto_detect_format or normalize_to_peak_valley or use_fixed_power:
            # 检测夏季曲线格�?
            summer_format, summer_info = DataLoader.detect_curve_format(summer_curve)
            format_info['summer'] = summer_info
            
            # 检测冬季曲线格�?
            winter_format, winter_info = DataLoader.detect_curve_format(winter_curve)
            format_info['winter'] = winter_info
            
            # 检查是否为固定出力值格�?
            if not is_fixed_power:
                is_fixed_power = (summer_format == 'fixed_power' or winter_format == 'fixed_power')
            
            # 打印格式识别信息
            print(f"📊 曲线格式识别结果�?)
            print(f"  夏季曲线：{summer_info}")
            print(f"  冬季曲线：{winter_info}")
            
            # 如果是固定出力值格式，直接返回原始值，不进行归一�?
            if is_fixed_power:
                print(f"  ⚠️  检测到固定出力值格式，将直接使用原始出力值（MW）作为约�?)
                print(f"  ⚠️  优化将使用这些固定值作为每小时需求约束，并按比例分配电量")
                format_info['is_fixed_power'] = True
            else:
                format_info['is_fixed_power'] = False
                # 统一转换为峰谷比格式（如果需要）
                if normalize_to_peak_valley:
                    summer_curve, summer_conversion = DataLoader.normalize_to_peak_valley(summer_curve, summer_format)
                    winter_curve, winter_conversion = DataLoader.normalize_to_peak_valley(winter_curve, winter_format)
                    format_info['summer_conversion'] = summer_conversion
                    format_info['winter_conversion'] = winter_conversion
                    print(f"  夏季曲线转换：{summer_conversion}")
                    print(f"  冬季曲线转换：{winter_conversion}")
        
        result = {
            'summer': summer_curve,
            'winter': winter_curve,
            'format_info': format_info,
            'is_fixed_power': is_fixed_power
        }
        
        return result
    
    @staticmethod
    def _generate_default_curve(curve_type: str, season: str) -> np.ndarray:
        """
        生成默认典型日曲线（峰谷比格式）
        
        参数:
        - curve_type: 曲线类型（暂未使用，保留用于未来扩展�?
        - season: 季节类型�?summer'/'flood' �?'winter'/'non_flood'
        """
        curve = np.zeros(24)
        
        if season in ('summer', 'flood'):
            # 夏季曲线�?-11时为0.7�?1-22时为1.0�?2-24时为0.7
            curve[0:11] = 0.7
            curve[11:22] = 1.0
            curve[22:24] = 0.7
        elif season in ('winter', 'non_flood'):
            # 冬季曲线�?-22时为1.0�?2-23时为0.7�?3-24时为1.0
            curve[0:22] = 1.0
            curve[22:23] = 0.7
            curve[23:24] = 1.0
        else:
            raise ValueError(f"未知的季节类�? {season}，应使用'summer'�?winter'")
        
        return curve
    
    @staticmethod
    def create_typical_day_curve(curve_type: str = 'three_segment',
                                 season: str = 'summer') -> np.ndarray:
        """
        创建典型日输电曲线（使用默认曲线�?
        
        参数:
        - curve_type: 曲线类型�?three_segment' �?'five_segment'
        - season: 季节类型�?summer'（夏季）�?'winter'（冬季）
                   向后兼容�?flood'（等同于'summer'），'non_flood'（等同于'winter'�?
        
        返回:
        - 24小时典型日曲线数组（峰谷比）
        """
        return DataLoader._generate_default_curve(curve_type, season)
    
    @staticmethod
    def create_sample_data() -> Dict:
        """
        创建示例数据用于测试
        
        返回:
        - 包含所有输入数据的字典
        """
        # 月尺度水电发电量 (MWH) - 示例数据
        monthly_hydro_generation = np.array([
            50000, 45000, 60000, 80000, 120000, 150000,  # 1-6�?
            180000, 160000, 100000, 70000, 55000, 50000   # 7-12�?
        ])
        
        # 月尺度入库流�?(m³/s) - 示例数据
        monthly_inflow = np.array([
            200, 180, 250, 350, 500, 600,  # 1-6�?
            700, 650, 400, 280, 220, 200   # 7-12�?
        ])
        
        # 生成8760小时的风电和光伏出力�?65天）
        hours_per_year = 8760  # 365�?* 24小时
        np.random.seed(42)
        # 风电：日变化 + 季节性变�?
        hours = np.arange(hours_per_year)
        wind_base = 100  # MW
        wind_daily = 50 * np.sin(2 * np.pi * hours / 24 - np.pi/2) + wind_base
        wind_seasonal = 30 * np.sin(2 * np.pi * hours / hours_per_year - np.pi/2)
        wind_power = np.maximum(0, wind_daily + wind_seasonal + np.random.normal(0, 10, hours_per_year))
        
        # 光伏：明显的日变�?
        solar_base = 80  # MW
        solar_daily = 60 * np.sin(2 * np.pi * hours / 24 - np.pi)
        solar_daily = np.maximum(0, solar_daily)
        solar_seasonal = 20 * np.sin(2 * np.pi * hours / hours_per_year - np.pi/2)
        solar_power = np.maximum(0, solar_base + solar_daily + solar_seasonal + 
                                np.random.normal(0, 5, hours_per_year))
        
        # 验证数据长度
        assert len(wind_power) == hours_per_year, f"风电出力长度应为{hours_per_year}，实际为{len(wind_power)}"
        assert len(solar_power) == hours_per_year, f"光伏出力长度应为{hours_per_year}，实际为{len(solar_power)}"
        
        # 水库参数
        reservoir_params = {
            'installed_capacity': 200,  # MW
            'Z_dead': 100,  # m
            'Z_normal': 200,  # m
            'min_discharge': 50,  # m³/s
            'max_discharge': 800,  # m³/s
            'reservoir_area': 150,  # km²
            'efficiency': 0.85,
            'Zstr': 150  # m
        }
        
        # 典型日曲线（夏季，作为默认）
        typical_day_curve_summer = DataLoader._generate_default_curve('three_segment', 'summer')
        
        return {
            'monthly_hydro_generation': monthly_hydro_generation,
            'monthly_inflow': monthly_inflow,
            'wind_power': wind_power,
            'solar_power': solar_power,
            'reservoir_params': reservoir_params,
            'typical_day_curve': typical_day_curve_summer
        }


# 以下�?visualization.py 模块的代码整�?
"""
结果可视化模�?
"""

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS']
plt.rcParams['axes.unicode_minus'] = False


class ResultVisualizer:
    """结果可视化类"""
    
    # 电源类型映射表：优先级键 -> (列名, 标签, 颜色)
    # 只保留水风光�?种电�?
    SOURCE_MAPPING = {
        'wind': ('风电出力(MW)', '风电', '#00CC66'),
        'solar': ('光伏出力(MW)', '光伏', '#FFCC00'),
        'hydro': ('水电出力(MW)', '水电', '#4169E1'),
        'battery': ('储能出力(MW)', '储能', '#9966CC')
    }
    
    # 用于 plot_daily_pattern 的标签映射（使用不同的标签格式）
    SOURCE_MAPPING_DAILY = {
        'wind': ('风电出力(MW)', '风电出力', '#00CED1'),
        'solar': ('光伏出力(MW)', '光伏出力', '#32CD32'),
        'hydro': ('水电出力(MW)', '水电出力', '#4169E1'),
        'battery': ('储能出力(MW)', '储能出力', '#9966CC')
    }
    
    # 用于 plot_monthly_summary 的颜色映�?
    SOURCE_MAPPING_MONTHLY = {
        'wind': ('风电出力(MW)', '风电', '#A23B72'),
        'solar': ('光伏出力(MW)', '光伏', '#F18F01'),
        'hydro': ('水电出力(MW)', '水电', '#2E86AB'),
        'battery': ('储能出力(MW)', '储能', '#9966CC')
    }
    
    def __init__(self, results: pd.DataFrame, curve_type: str = 'three_segment', 
                 dispatch_priority: Optional[List[str]] = None):
        """
        初始化可视化�?
        
        参数:
        - results: 包含8760小时出力过程的DataFrame
        - curve_type: 曲线类型�?three_segment' �?'five_segment'
        - dispatch_priority: 电源调度优先级列表，�?['thermal', 'wind', 'solar']
                           优先级高的在前，优先级低的在�?
        """
        self.results = results
        self.hours_per_year = len(results)
        self.curve_type = curve_type
        self.dispatch_priority = dispatch_priority or []
    
    def _get_source_order(self, mapping_dict: Dict) -> List[Tuple[str, str, str]]:
        """
        根据 dispatch_priority 生成电源顺序列表
        
        参数:
        - mapping_dict: 映射字典（SOURCE_MAPPING, SOURCE_MAPPING_DAILY, �?SOURCE_MAPPING_MONTHLY�?
        
        返回:
        - source_order: [(列名, 标签, 颜色), ...] 列表，按优先级顺序排�?
        """
        if not self.dispatch_priority:
            # 如果没有设置优先级，使用默认顺序（只保留水风光储�?
            default_priority = ['wind', 'solar', 'hydro', 'battery']
            source_order = []
            for source_key in default_priority:
                if source_key in mapping_dict:
                    source_order.append(mapping_dict[source_key])
            return source_order
        
        # 根据 dispatch_priority 生成顺序
        # 优先级高的在前（在堆叠图中显示在底层�?
        source_order = []
        for source_key in self.dispatch_priority:
            if source_key in mapping_dict:
                source_order.append(mapping_dict[source_key])
        
        # 添加未在优先级列表中的其他电源（如果有）
        all_sources = set(mapping_dict.keys())
        priority_sources = set(self.dispatch_priority)
        remaining_sources = all_sources - priority_sources
        for source_key in sorted(remaining_sources):
            source_order.append(mapping_dict[source_key])
        
        return source_order
        
    def plot_stacked_power(self, 
                          start_hour: int = 0,
                          end_hour: Optional[int] = None,
                          save_path: Optional[str] = None,
                          figsize: Tuple[int, int] = (14, 8)):
        """
        绘制出力堆积�?
        
        参数:
        - start_hour: 起始小时�?-8759�?
        - end_hour: 结束小时�?-8759），None表示�?760
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        """
        if end_hour is None:
            end_hour = self.hours_per_year
        
        data = self.results.iloc[start_hour:end_hour].copy()
        
        fig, ax = plt.subplots(figsize=figsize)
        
        # 创建时间�?
        start_date = datetime(2024, 1, 1)
        hours = [start_date + timedelta(hours=i) for i in range(len(data))]
        
        # 绘制堆积面积图（支持8种电源）
        # 根据优先级动态生成电源顺序（优先级高的在底层�?
        source_order = self._get_source_order(self.SOURCE_MAPPING)
        
        bottom = np.zeros(len(data))
        for col_name, label, color in source_order:
            if col_name in data.columns:
                values = data[col_name].values
                ax.fill_between(hours, bottom, bottom + values, 
                               label=label, color=color, alpha=0.8)
                bottom += values
        
        # 绘制通道出力线（如果有）
        if '通道出力(MW)' in data.columns:
            ax.plot(hours, data['通道出力(MW)'], 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        elif '通道需�?MW)' in data.columns:
            ax.plot(hours, data['通道需�?MW)'], 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        else:
            # 如果没有通道出力，使用总出�?
            ax.plot(hours, data['总出�?MW)'],
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        
        # 绘制储能充电和抽水蓄能充能（显示在横坐标轴下方，即负值区域）
        charge_bottom = np.zeros(len(data))  # 充电堆叠的底部（�?开始向下）
        
        # 储能充电
        if '储能充电(MW)' in data.columns:
            battery_charge = data['储能充电(MW)'].values
            if np.any(battery_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.fill_between(hours, charge_bottom, charge_bottom - battery_charge,
                               label='储能充电', color='#0000FF', alpha=0.7, zorder=2)
                charge_bottom -= battery_charge
        
        # 抽水蓄能充能
        if '抽水蓄能充能(万kW)' in data.columns:
            pumped_charge = data['抽水蓄能充能(万kW)'].values
            if np.any(pumped_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.fill_between(hours, charge_bottom, charge_bottom - pumped_charge,
                               label='抽水蓄能充能', color='#0066CC', alpha=0.7, zorder=2)
                charge_bottom -= pumped_charge
        
        # 计算y轴范围（需要考虑充电的负值）
        y_max = max(bottom) * 1.1 if len(bottom) > 0 else 1000
        y_min = 0
        if '储能充电(万kW)' in data.columns or '抽水蓄能充能(万kW)' in data.columns:
            charge_total = np.zeros(len(data))
            if '储能充电(万kW)' in data.columns:
                charge_total += data['储能充电(万kW)'].values
            if '抽水蓄能充能(万kW)' in data.columns:
                charge_total += data['抽水蓄能充能(万kW)'].values
            if np.any(charge_total > 1e-6):
                y_min = -max(charge_total) * 1.15
        
        ax.set_ylim(y_min, y_max)
        
        ax.set_xlabel('时间', fontsize=12)
        ax.set_ylabel('出力 (MW)', fontsize=12)
        ax.set_title('多电源系统出力堆积图', fontsize=14, fontweight='bold')
        ax.legend(loc='upper right', fontsize=10)
        ax.grid(True, alpha=0.3)
        
        # 格式化x轴日�?
        if end_hour - start_hour <= 168:  # 一周以�?
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d %H:%M'))
            ax.xaxis.set_major_locator(mdates.HourLocator(interval=6))
        elif end_hour - start_hour <= 720:  # 一个月以内
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d'))
            ax.xaxis.set_major_locator(mdates.DayLocator(interval=1))
        else:
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
            ax.xaxis.set_major_locator(mdates.MonthLocator())
        
        plt.xticks(rotation=45)
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=200, bbox_inches='tight')  # 降低DPI以加快保存速度
            print(f"图形已保存至: {save_path}")
        
        plt.close()  # 关闭图形以释放内存，不显�?
    
    def plot_daily_pattern(self, 
                          day: int = 0,
                          save_path: Optional[str] = None,
                          figsize: Tuple[int, int] = (14, 8),
                          season: Optional[str] = None):
        """
        绘制单日出力模式（柱状图形式：堆叠柱状图+发电计划�?弃电/失负荷柱状图�?
        
        参数:
        - day: 第几天（0-364�?
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        - season: 季节名称（如"春季"�?夏季"等），用于标�?
        """
        # 清除matplotlib缓存，确保图片更�?
        plt.close('all')
        
        start_hour = day * 24
        end_hour = start_hour + 24
        
        data = self.results.iloc[start_hour:end_hour].copy()
        
        fig, ax = plt.subplots(figsize=figsize)
        
        # 时间轴：0-24小时（柱状图的x坐标，使用柱状图的左边缘�?
        # 修正�?~1之间的柱状对应小�?点的值，即横坐标向右移动一个单�?
        hours = np.arange(0, 24)  # [0, 1, 2, ..., 23]，对应小�?-24
        
        # 注意：数据已经是MW单位，不需要转�?
        
        # 根据优先级动态获取各电源出力（优先级高的在底层）
        source_order = self._get_source_order(self.SOURCE_MAPPING_DAILY)
        
        # 排除弃电和失负荷相关的列，避免被当作电源绘制
        excluded_columns = {'弃电(MW)', '总弃�?MW)', '失负�?MW)', 
                           '风电弃电(MW)', '光伏弃电(MW)', '水电弃电(MW)',
                           '总出�?MW)', '通道需�?MW)', '通道出力(MW)', '通道容量上限(MW)',
                           '水电上网(MW)', '风电上网(MW)', '光伏上网(MW)'}
        
        source_data = {}
        for col_name, label, color in source_order:
            if col_name in data.columns and col_name not in excluded_columns:
                source_data[label] = {
                    'values': data[col_name].values,  # 已经是万kW，无需转换
                    'color': color
                }
        
        total = data['总出�?MW)'].values  # 总出力（已经是MW�?
        
        # 检查是否有通道出力数据（发电计划）
        # 优先使用通道需求，如果没有则使用通道出力
        if '通道需�?MW)' in data.columns:
            channel = data['通道需�?MW)'].values  # 优先使用通道需求（已经是MW�?
        elif '通道出力(MW)' in data.columns:
            channel = data['通道出力(MW)'].values  # 发电计划（已经是MW�?
        else:
            channel = None
        
        # 根据用户规定重新计算弃电和失负荷�?
        # 若系统总出�?> 通道对应出力，超出部�?= 弃电
        # 若系统总出�?< 通道对应出力，不足部�?= 失负�?
        # 注意：弃电和失负荷是互斥的，不会同时出现
        # 强制处理：确保每个时刻只有弃电或失负荷，不会同时出现
        if channel is not None:
            # 计算差值（已经是万kW�?
            diff = total - channel
            
            # 强制处理：每个时刻只能有弃电或失负荷，不能同时存�?
            # 如果总出�?> 通道出力，则为弃电；否则为失负荷
            curtailment = np.where(diff > 0, diff, 0)  # 只保留正值（弃电，单位：万kW�?
            load_loss_values = np.where(diff < 0, -diff, 0)  # 只保留负值的绝对值（失负荷，单位：万kW�?
            
            # 确保数值精度：将小于阈值的值设�?
            curtailment = np.where(curtailment < 1e-6, 0, curtailment)
            load_loss_values = np.where(load_loss_values < 1e-6, 0, load_loss_values)
            
            # 最终验证：确保弃电和失负荷不会同时出现（理论上不应该发生，但强制检查）
            conflict_mask = (curtailment > 1e-6) & (load_loss_values > 1e-6)
            if np.any(conflict_mask):
                print(f"警告：检测到弃电和失负荷同时出现（{np.sum(conflict_mask)}个时刻），强制处理为弃电优先")
                # 强制处理：如果同时出现，优先保留弃电，清除失负荷
                load_loss_values = np.where(conflict_mask, 0, load_loss_values)
        else:
            curtailment = None
            load_loss_values = None
        
        # 绘制堆叠柱状图（按顺序堆叠）
        # 重要：如果总出力超过通道线，需要限制堆叠高度，避免超出部分显示为电源颜�?
        # width=1.0 表示柱状图宽度为1小时，align='edge' 表示从x坐标开始（无空白）
        bottom = np.zeros(24)
        zorder = 1
        
        # 如果有通道线，计算每个时刻的限制高度（不超过通道线）
        if channel is not None:
            # 计算每个时刻各电源的累积高度，但不超过通道�?
            cumulative_bottom = np.zeros(24)
            for label, info in source_data.items():
                values = info['values']
                color = info['color']
                # 计算这个电源应该绘制的高�?
                # 如果累积高度已经达到或超过通道线，则不再绘�?
                remaining_space = channel - cumulative_bottom
                # 只绘制不超过剩余空间的部�?
                draw_values = np.minimum(values, np.maximum(0, remaining_space))
                
                if np.any(draw_values > 1e-6):  # 只绘制有值的部分
                    ax.bar(hours, draw_values, width=1.0, align='edge', bottom=cumulative_bottom,
                           label=label, color=color, alpha=0.8, edgecolor='none', zorder=zorder)
                
                cumulative_bottom += values  # 累积实际出力（用于计算弃电）
                zorder += 1
        else:
            # 没有通道线时，正常绘制所有电�?
            for label, info in source_data.items():
                values = info['values']
                color = info['color']
                ax.bar(hours, values, width=1.0, align='edge', bottom=bottom,
                       label=label, color=color, alpha=0.8, edgecolor='none', zorder=zorder)
                bottom += values
                zorder += 1
        
        # 绘制发电计划线（通道线，黑色粗线�?
        if channel is not None:
            # 根据curve_type决定是否显示为阶梯函�?
            if self.curve_type in ['three_segment', 'five_segment']:
                # 对于阶梯函数，需要正确显示转折点
                # 小时i的值应该显示在时间段[i, i+1)�?
                # 使用steps-post：在每个数据点之后保持水平，直到下一个数据点
                extended_hours = []
                extended_channel = []
                
                # 第一个点：小�?的开始（x=0，对�?~1之间的柱状）
                extended_hours.append(0.0)
                extended_channel.append(channel[0])
                
                for i in range(24):
                    # 添加当前小时的结束点（下一个小时的开始点�?
                    # 如果下一个小时的值不同，需要在转折点处添加两个�?
                    if i < 23 and abs(channel[i+1] - channel[i]) > 0.01:
                        # 有转折：先保持当前值到转折点，然后跳到新�?
                        extended_hours.append(i + 1.0)  # 下一个小时的开�?
                        extended_channel.append(channel[i])  # 保持当前值到转折�?
                        extended_hours.append(i + 1.0)  # 下一个小时的开始（相同位置�?
                        extended_channel.append(channel[i+1])  # 跳到新�?
                    else:
                        # 无转折：直接添加下一个点
                        extended_hours.append(i + 1.0)  # 下个小时的开�?
                        extended_channel.append(channel[i])  # 保持当前�?
                
                # 最后一个点：小�?4的结束（x=24，对�?4~25之间的柱状）
                extended_hours.append(24.0)
                extended_channel.append(channel[23])
                
                # 绘制通道线：使用steps-post绘制成阶梯状
                ax.plot(extended_hours, extended_channel, 
                       label='通道', 
                       color='black',  # 黑色
                       linewidth=3.0,  # 粗线
                       linestyle='-',
                       zorder=10,
                       drawstyle='steps-post')  # 使用steps-post绘制成梯�?
            else:
                # 默认平滑线：需要调整x坐标以匹配新的hours范围
                # 对于平滑线，使用柱状图的中心位置
                plot_hours = hours + 0.5  # 柱状图中心位�?[0.5, 1.5, 2.5, ..., 23.5]
                ax.plot(plot_hours, channel, 
                       label='通道', 
                       color='black',  # 黑色
                       linewidth=3.0,  # 粗线
                       linestyle='-',
                       zorder=10)
        
        # 绘制弃电和失负荷柱状图（强制处理，确保不会同时出现）
        # 根据用户规定�?
        # - 若系统总出�?> 通道对应出力，超出部�?= 弃电（绘制在通道线之上，使用洋红色）
        # - 若系统总出�?< 通道对应出力，不足部�?= 失负荷（绘制在总出力之上、通道线之下，使用浅红色）
        curtailment_has_data = False
        load_loss_has_data = False
        
        if channel is not None and curtailment is not None and load_loss_values is not None:
            # 强制过滤：确保弃电只在总出�?> 通道出力的时刻绘�?
            curtailment_mask = (total > channel) & (curtailment > 1e-6)
            # 强制过滤：确保失负荷只在总出�?< 通道出力的时刻绘�?
            load_loss_mask = (total < channel) & (load_loss_values > 1e-6)
            
            # 绘制弃电（在通道线之上，使用洋红色magenta�?
            if np.any(curtailment_mask):
                valid_curtailment = np.where(curtailment_mask, curtailment, 0)
                # 柱状图的底部是通道线，高度是总弃电量
                ax.bar(hours, valid_curtailment, width=1.0, align='edge', bottom=channel,
                       label='弃电', color='magenta', alpha=0.6, edgecolor='none', zorder=5)
                curtailment_has_data = True
            
            # 绘制失负荷（在总出力之上、通道线之下，使用浅红色lightcoral�?
            if np.any(load_loss_mask):
                valid_load_loss = np.where(load_loss_mask, load_loss_values, 0)
                # 柱状图的底部是总出力，高度是失负荷�?
                # 失负荷应该从总出力延伸到通道�?
                ax.bar(hours, valid_load_loss, width=1.0, align='edge', bottom=total,
                       label='失负�?, color='lightcoral', alpha=0.7, edgecolor='none', zorder=4)
                load_loss_has_data = True
        
        # 绘制储能充电和抽蓄充能（显示在横坐标轴下方，即负值区域）
        charge_bottom = np.zeros(24)  # 充电堆叠的底部（�?开始向下）
        
        # 储能充电
        if '储能充电(MW)' in data.columns:
            battery_charge = data['储能充电(MW)'].values  # 已经是MW
            if np.any(battery_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.bar(hours, -battery_charge, width=1.0, align='edge', bottom=charge_bottom,
                       label='储能充电', color='#0000FF', alpha=0.7, edgecolor='none', zorder=2)
                charge_bottom -= battery_charge
        
        # 不再处理抽水蓄能充能（根据要求移除）
        # 注释掉抽水蓄能相关的代码
        # if np.any(pumped_charge > 1e-6):
        #     # 绘制为负值（在横坐标轴下方）
        #     ax.bar(hours, -pumped_charge, width=1.0, align='edge', bottom=charge_bottom,
        #            label='抽水蓄能充能', color='#0066CC', alpha=0.7, edgecolor='none', zorder=2)
        #     charge_bottom -= pumped_charge
        
        # 设置坐标轴标�?
        ax.set_xlabel('时间 (h)', fontsize=12, fontweight='bold')
        ax.set_ylabel('出力 (MW)', fontsize=12, fontweight='bold')
        
        # 设置标题
        if season:
            title = f'{season}典型日时序生产模�?
        else:
            # 根据月份判断季节
            month = (day // 30) + 1
            if month in [3, 4, 5]:
                season_name = '春季'
            elif month in [6, 7, 8]:
                season_name = '夏季'
            elif month in [9, 10, 11]:
                season_name = '秋季'
            else:
                season_name = '冬季'
            title = f'{season_name}典型日时序生产模�?
        
        ax.set_title(title, fontsize=14, fontweight='bold', pad=15)
        
        # 设置x轴刻度（1-25小时，匹配示例图的显示）
        # 修正：将横坐标轴向右移动半个单位，使刻度标签位于柱状图中�?
        # 刻度位置�?.5, 1.5, 2.5, ..., 24.5（对应柱状图的中心位置）
        # 刻度标签�?, 2, 3, ..., 25（对应小�?-25�?
        ax.set_xticks(np.arange(0.5, 25.5))  # [0.5, 1.5, 2.5, ..., 24.5]
        ax.set_xticklabels(np.arange(1, 26))  # 标签显示�?[1, 2, 3, ..., 25]
        ax.set_xlim(-0.5, 24.5)  # 扩展�?4.5，确保最后一个柱状图完整显示
        ax.tick_params(axis='x', labelsize=10)
        ax.tick_params(axis='y', labelsize=10)
        
        # 设置y轴范围（根据数据自动调整，需要考虑充电的负值）
        all_values = list(total)
        if channel is not None:
            all_values.extend(channel)
        y_max = max(all_values) * 1.15
        
        # 计算充电的最大负�?
        y_min = 0
        if '储能充电(MW)' in data.columns:
            battery_charge = data['储能充电(MW)'].values  # 已经是MW
            if np.any(battery_charge > 1e-6):
                charge_total = battery_charge.copy()
                y_min = -max(charge_total) * 1.15
        
        ax.set_ylim(y_min, y_max)
        
        # 添加图例（位置在顶部，匹配示例图�?
        handles, labels = ax.get_legend_handles_labels()
        # 去重（保持顺序）
        seen = set()
        unique_handles = []
        unique_labels = []
        for h, l in zip(handles, labels):
            if l not in seen:
                seen.add(l)
                unique_handles.append(h)
                unique_labels.append(l)
        
        # 确保弃电和失负荷的图例项存在（如果绘制了但图例缺失，添加占位符）
        from matplotlib.patches import Rectangle
        if '弃电' not in unique_labels and curtailment_has_data:
            # 如果弃电有数据但图例缺失，添加占位符
            # 统一使用洋红色（magenta�?
            placeholder = Rectangle((0, 0), 1, 1, facecolor='magenta', alpha=0.6, edgecolor='none')
            unique_handles.append(placeholder)
            unique_labels.append('弃电')
        
        if '失负�? not in unique_labels and load_loss_has_data:
            # 如果失负荷有数据但图例缺失，添加占位�?
            # 使用明确的浅红色（lightcoral）而不是pink，避免与紫色混淆
