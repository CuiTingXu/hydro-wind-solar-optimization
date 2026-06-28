"""
多电源协同优化模块
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Optional, Tuple
from scipy.optimize import linprog
import matplotlib.pyplot as plt
import os
from pathlib import Path

class MultiSourceOptimization:
    """
    多电源协同优化类
    """
    
    def __init__(self, power_sources_config: Dict, config_dir: Optional[Path] = None, **kwargs):
        """
        初始化多电源优化模型
        
        参数:
        - power_sources_config: 电源配置字典
        - config_dir: 配置目录路径（可选）
        - kwargs: 其他参数
        """
        self.config_dir = config_dir
        self.power_sources_config = power_sources_config
        
        # 电源配置
        self.enabled_sources = kwargs.get('enabled_sources', ['hydro', 'wind', 'solar', 'battery'])
        self.dispatch_priority = kwargs.get('dispatch_priority', ['wind', 'solar', 'hydro', 'battery'])
        
        # 数据
        self.wind_power = kwargs.get('wind_power', None)
        self.solar_power = kwargs.get('solar_power', None)
        self.monthly_hydro_generation = kwargs.get('monthly_hydro_generation', None)
        
        # 输电曲线
        self.typical_day_curve = kwargs.get('typical_day_curve', None)
        self.hourly_transmission_curve = kwargs.get('hourly_transmission_curve', None)
        self.seasonal_curves = kwargs.get('seasonal_curves', None)
        self.curve_type = kwargs.get('curve_type', 'three_segment')
        self.channel_demand = None
        
        # 结果
        self.results = {}
        
        # 计算小时数
        self.hours_per_year = kwargs.get('hours_per_year', 8760)
        
        # 确定总小时数：优先使用显式传递的参数，否则尝试从输入数据中推断
        self.total_hours = kwargs.get('total_hours')
        if self.total_hours is None:
            # 尝试从输入数据推断总小时数
            max_length = 0
            if self.wind_power is not None:
                max_length = max(max_length, len(self.wind_power))
            if self.solar_power is not None:
                max_length = max(max_length, len(self.solar_power))
            if self.hourly_transmission_curve is not None:
                max_length = max(max_length, len(self.hourly_transmission_curve))
            
            # 如果能推断出总小时数，使用它；否则使用默认值
            if max_length > 0:
                self.total_hours = max_length
            else:
                self.total_hours = self.hours_per_year
        
        self.years = kwargs.get('years', self.total_hours // self.hours_per_year)
    
    def _expand_typical_day_curve(self) -> np.ndarray:
        """
        扩展典型日输电曲线到总小时数
        
        返回:
        - 扩展后的输电曲线数组
        """
        # 如果有小时级输电曲线，直接使用
        if self.hourly_transmission_curve is not None:
            print(f"  使用已有的小时级输电曲线，长度: {len(self.hourly_transmission_curve)} 小时")
            return self.hourly_transmission_curve
        
        # 如果有典型日曲线，扩展它
        if self.typical_day_curve is not None:
            # 扩展到总小时数
            expanded_curve = np.tile(self.typical_day_curve, (self.total_hours + 23) // 24)
            if len(expanded_curve) > self.total_hours:
                expanded_curve = expanded_curve[:self.total_hours]
            return expanded_curve
        
        # 如果两者都没有，尝试使用季节性曲线
        if self.seasonal_curves is not None:
            print(f"  使用季节性曲线，季节数: {len(self.seasonal_curves)}")
            # 简单实现：为每个季节创建8760/4=2190小时的曲线
            curve_length = self.total_hours // len(self.seasonal_curves)
            expanded_curve = np.zeros(self.total_hours)
            hour_idx = 0
            for season_curve in self.seasonal_curves:
                season_end = min(hour_idx + curve_length, self.total_hours)
                expanded_curve[hour_idx:season_end] = np.tile(season_curve, (curve_length + 23) // 24)[:season_end - hour_idx]
                hour_idx = season_end
            return expanded_curve
        
        # 如果都没有，抛出错误
        raise ValueError("未设置任何输电曲线（典型日曲线、小时级曲线或季节性曲线）")
    
    def _get_monthly_hours(self) -> List[int]:
        """
        获取每个月的小时数
        
        返回:
        - 12个月的小时数列表
        """
        return [744, 672, 744, 720, 744, 720, 744, 744, 720, 744, 720, 744]
    
    def optimize_with_hydro(self, method: str = 'highs') -> Dict:
        """
        使用线性规划优化（启用水电时）
        
        调节电源包括：水电、储能（共22种）
        
        参数:
        - method: 求解方法
        
        返回:
        - 优化结果字典
        """
        # 按年处理数据以避免内存不足
        hours_per_year = 8760
        total_hours = self.total_hours
        max_hydro = 4200.0  # 水电装机容量（MW）
        min_hydro = 0
        
        # 预分配结果数组
        results_hydro = np.zeros(total_hours)
        results_wind = np.zeros(total_hours)
        results_solar = np.zeros(total_hours)
        results_battery = np.zeros(total_hours)
        results_battery_charge = np.zeros(total_hours)
        
        # 检查月度水电发电量数据的年份数
        months_per_year = 12
        available_years = len(self.monthly_hydro_generation) // months_per_year if self.monthly_hydro_generation is not None else 1
        print(f"  可用水电月度数据年份数: {available_years} 年")
        
        # 计算通道需求曲线
        expanded_curve = self._expand_typical_day_curve()
        monthly_hours = self._get_monthly_hours()
        
        # 按年处理
        for year_idx in range(self.years):
            print(f"  处理第 {year_idx + 1} 年数据...")
            
            # 确定当前年份的时间范围
            start_hour = year_idx * hours_per_year
            end_hour = min((year_idx + 1) * hours_per_year, total_hours)
            current_hours = end_hour - start_hour
            
            # 当前年份的变量数量
            n_vars = current_hours
            
            # 目标函数：最大化系统总发电量
            c = -np.ones(n_vars)
            
            # 约束条件
            A_ub = []
            b_ub = []
            A_eq = []
            b_eq = []
            
            # 月尺度水电发电量约束（仅当前年份）
            hour_idx = 0
            month_idx = year_idx * 12
            for month in range(12):
                # 计算月度数据索引（如果月度数据不足，重复使用第1年的数据）
                monthly_index = (year_idx * 12 + month) % len(self.monthly_hydro_generation)
                
                month_hours = monthly_hours[month]
                month_end_idx = min(hour_idx + month_hours, n_vars)
                month_constraint = np.zeros(n_vars)
                month_constraint[hour_idx:month_end_idx] = 1
                A_eq.append(month_constraint)
                b_eq.append(self.monthly_hydro_generation[monthly_index])
                hour_idx += month_hours
                
                if hour_idx >= n_vars:
                    break
            
            # 获取当前年份的可再生能源数据
            current_wind = self.wind_power[start_hour:end_hour] if self.wind_power is not None else np.zeros(current_hours)
            current_solar = self.solar_power[start_hour:end_hour] if self.solar_power is not None else np.zeros(current_hours)
            current_curve = expanded_curve[start_hour:end_hour]
            
            # 可再生能源出力（按dispatch_priority优先级顺序计算实际上网量）
            renewable_sources = ['wind', 'solar']  # 只保留风电和光伏
            renewable_sources_in_priority = [s for s in self.dispatch_priority if s in renewable_sources]
            remaining_renewable = [s for s in renewable_sources if s not in renewable_sources_in_priority]
            renewable_sources_ordered = renewable_sources_in_priority + remaining_renewable
            
            # 按优先级顺序计算可再生能源实际上网量（用于计算水电需求）
            renewable_online = np.zeros(n_vars)
            remaining_demand_for_renewable = current_curve.copy()  # 通道需求
            renewable_power_map = {}
            
            for source in renewable_sources_ordered:
                if source in self.enabled_sources:
                    if source == 'wind':
                        renewable_power_map['wind'] = current_wind
                        source_online = np.minimum(current_wind, remaining_demand_for_renewable)
                        renewable_online += source_online
                        remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - source_online)
                    elif source == 'solar':
                        renewable_power_map['solar'] = current_solar
                        source_online = np.minimum(current_solar, remaining_demand_for_renewable)
                        renewable_online += source_online
                        remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - source_online)
            
            # 水电需求约束
            channel_demand_hourly = current_curve.copy()
            renewable_power = renewable_online
            
            if 'hydro' in self.enabled_sources:
                required_hydro_hourly = np.maximum(0, channel_demand_hourly - renewable_power)
                required_hydro_hourly = np.minimum(required_hydro_hourly, max_hydro)
            else:
                required_hydro_hourly = np.zeros(n_vars)
            
            # 按月份调整水电需求
            if 'hydro' in self.enabled_sources and self.monthly_hydro_generation is not None:
                hour_idx = 0
                for month in range(12):
                    month_hours = monthly_hours[month]
                    month_start = hour_idx
                    month_end = min(hour_idx + month_hours, n_vars)
                    # 计算月度数据索引（如果月度数据不足，重复使用第1年的数据）
                    monthly_index = (year_idx * 12 + month) % len(self.monthly_hydro_generation)
                    month_total_allowed = self.monthly_hydro_generation[monthly_index]
                    month_total_required = np.sum(required_hydro_hourly[month_start:month_end])
                    
                    if month_total_required > month_total_allowed + 1e-6:
                        scale_factor = month_total_allowed / month_total_required
                        required_hydro_hourly[month_start:month_end] *= scale_factor
                    
                    hour_idx += month_hours
            
            # 添加输电曲线约束
            if 'hydro' in self.enabled_sources:
                valid_constraints = required_hydro_hourly > 1e-6
            else:
                valid_constraints = np.zeros(n_vars, dtype=bool)
            constraint_count = np.sum(valid_constraints)
            if constraint_count > 0:
                constraint_indices = np.where(valid_constraints)[0]
                A_ub_constraints = np.zeros((constraint_count, n_vars))
                A_ub_constraints[np.arange(constraint_count), constraint_indices] = -1
                b_ub_constraints = -required_hydro_hourly[constraint_indices]
                A_ub.extend(A_ub_constraints)
                b_ub.extend(b_ub_constraints)
            
            # 转换为numpy数组
            if len(A_ub) > 0:
                A_ub = np.array(A_ub)
                b_ub = np.array(b_ub)
            else:
                A_ub = None
                b_ub = None
                
            if len(A_eq) > 0:
                A_eq = np.array(A_eq)
                b_eq = np.array(b_eq)
            else:
                A_eq = None
                b_eq = None
            
            bounds = [(min_hydro, max_hydro)] * n_vars
            
            # 求解线性规划
            try:
                result = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                               bounds=bounds, method=method)
                
                if result.success:
                    # 提取当前年份的水电出力
                    hydro_power_year = result.x
                    hydro_power_year = np.clip(hydro_power_year, 0.0, max_hydro)
                    
                    # 存储当前年份的水电结果
                    results_hydro[start_hour:end_hour] = hydro_power_year
                    
                    # 计算当前年份的可再生能源实际上网量
                    remaining_demand_for_renewable = channel_demand_hourly.copy()
                    
                    if 'wind' in self.enabled_sources:
                        wind_online_year = np.minimum(current_wind, remaining_demand_for_renewable)
                        results_wind[start_hour:end_hour] = wind_online_year
                        remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - wind_online_year)
                    
                    if 'solar' in self.enabled_sources:
                        solar_online_year = np.minimum(current_solar, remaining_demand_for_renewable)
                        results_solar[start_hour:end_hour] = solar_online_year
                        remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - solar_online_year)
                        
                    # 计算储能调度
                    # 计算剩余需求 = 通道需求 - 水电 - 可再生能源实际上网量
                    renewable_online_year = results_wind[start_hour:end_hour] + results_solar[start_hour:end_hour]
                    remaining_demand = np.maximum(0, channel_demand_hourly - hydro_power_year - renewable_online_year)
                    
                    # 计算可再生能源实际出力（用于计算多余电量）
                    renewable_power_hourly = np.zeros(current_hours)
                    if 'wind' in self.enabled_sources:
                        renewable_power_hourly += current_wind
                    if 'solar' in self.enabled_sources:
                        renewable_power_hourly += current_solar
                    
                    # 储能参数
                    battery_config = self.power_sources_config.get('battery', {})
                    battery_capacity = battery_config.get('energy_capacity', 0) * 10  # MWh
                    battery_power = battery_config.get('installed_capacity', 0) * 10  # MW
                    battery_charge_eff = battery_config.get('charge_efficiency', 0.9)
                    battery_discharge_eff = battery_config.get('discharge_efficiency', 0.9)
                    initial_soc = battery_config.get('initial_soc', 0.5)
                    battery_energy = initial_soc * battery_capacity
                    
                    # 储能调度
                    battery_year = np.zeros(current_hours)
                    battery_charge_year = np.zeros(current_hours)
                    
                    for hour in range(current_hours):
                        current_demand = remaining_demand[hour]
                        total_power_hourly = renewable_power_hourly[hour] + hydro_power_year[hour]
                        excess_power = max(0, total_power_hourly - channel_demand_hourly[hour])
                        
                        # 处理多余电力充电
                        if excess_power > 0 and 'battery' in self.enabled_sources:
                            if battery_energy < battery_capacity:
                                remaining_capacity = (battery_capacity - battery_energy) / battery_charge_eff
                                charge_power = min(excess_power, battery_power, remaining_capacity)
                                battery_energy += charge_power * battery_charge_eff
                                battery_charge_year[hour] = charge_power
                                excess_power -= charge_power
                        
                        # 处理剩余需求放电
                        if current_demand > 0 and 'battery' in self.enabled_sources and battery_energy > 0:
                            available_discharge_power = min(battery_energy, battery_power, current_demand)
                            discharge_power = available_discharge_power
                            battery_energy -= discharge_power / battery_discharge_eff
                            battery_year[hour] = discharge_power
                            current_demand -= discharge_power
                    
                    # 存储储能结果
                    results_battery[start_hour:end_hour] = battery_year
                    results_battery_charge[start_hour:end_hour] = battery_charge_year
                    
            except Exception as e:
                print(f"  第 {year_idx + 1} 年优化失败: {e}")
                continue
        
        # 检查结果长度并扩展到总小时数
        print(f"  检查结果长度...")
        print(f"  - 结果数据长度: {len(results_hydro)} 小时")
        print(f"  - 总小时数: {total_hours} 小时")
        
        # 如果结果长度小于总小时数，扩展结果
        if len(results_hydro) < total_hours:
            print(f"  - 扩展结果到总小时数...")
            # 重复1年的结果到总小时数
            expansion_factor = (total_hours + len(results_hydro) - 1) // len(results_hydro)
            
            results_hydro = np.tile(results_hydro, expansion_factor)[:total_hours]
            results_wind = np.tile(results_wind, expansion_factor)[:total_hours]
            results_solar = np.tile(results_solar, expansion_factor)[:total_hours]
            results_battery = np.tile(results_battery, expansion_factor)[:total_hours]
            results_battery_charge = np.tile(results_battery_charge, expansion_factor)[:total_hours]
        
        # 存储最终结果
        self.results['hydro'] = results_hydro
        self.results['wind'] = results_wind
        self.results['solar'] = results_solar
        self.results['battery'] = results_battery
        self.results['battery_charge'] = results_battery_charge
        self.channel_demand = expanded_curve
        
        print("优化求解成功！")
        if 'hydro' in self.enabled_sources:
            print(f"水电总发电量: {np.sum(results_hydro):.2f} MWh")
        
        return {
            'success': True,
            'hydro_power': results_hydro,
            'results': self.results
        }
    
    def optimize_without_hydro(self) -> Dict:
        """
        不使用线性规划的调度算法（关闭水电时）
        使用调节电源进行调度（储能），符合典型输电曲线
        
        返回:
        - 优化结果字典
        """
        print("使用非水电调度算法...")
        
        # 通道需求直接来自最终输电曲线
        expanded_curve = self._expand_typical_day_curve()
        channel_demand = expanded_curve.copy()
        
        print(f"  通道需求加载完成，范围: {np.min(channel_demand):.2f} - {np.max(channel_demand):.2f} MW")
        
        self.channel_demand = channel_demand
        
        # 初始化各电源出力
        results = {}
        
        # 可再生能源出力（按dispatch_priority优先级顺序计算上网量）
        renewable_sources = ['wind', 'solar']
        renewable_sources_in_priority = [s for s in self.dispatch_priority if s in renewable_sources]
        remaining_renewable = [s for s in renewable_sources if s not in renewable_sources_in_priority]
        renewable_sources_ordered = renewable_sources_in_priority + remaining_renewable
        
        # 按优先级顺序计算可再生能源上网量
        remaining_demand = channel_demand.copy()
        for source in renewable_sources_ordered:
            if source in self.enabled_sources:
                if source == 'wind' and self.wind_power is not None:
                    results['wind'] = np.minimum(self.wind_power, remaining_demand)
                    remaining_demand = np.maximum(0, remaining_demand - results['wind'])
                elif source == 'solar' and self.solar_power is not None:
                    results['solar'] = np.minimum(self.solar_power, remaining_demand)
                    remaining_demand = np.maximum(0, remaining_demand - results['solar'])
        
        # 计算剩余需求
        renewable_online = np.zeros(self.total_hours)
        for k in ['wind', 'solar']:
            if k in results:
                renewable_online += results[k]
        
        # 储能调度
        battery_config = self.power_sources_config.get('battery', {})
        battery_capacity = battery_config.get('energy_capacity', 0)
        battery_power = battery_config.get('installed_capacity', 0)
        battery_charge_eff = battery_config.get('charge_efficiency', 0.9)
        battery_discharge_eff = battery_config.get('discharge_efficiency', 0.9)
        initial_soc = battery_config.get('initial_soc', 0.5)
        battery_energy = initial_soc * battery_capacity
        
        # 初始化储能结果
        results['battery'] = np.zeros(self.total_hours)
        results['battery_charge'] = np.zeros(self.total_hours)
        
        # 计算可再生能源实际出力
        renewable_power_hourly = np.zeros(self.total_hours)
        if 'wind' in self.enabled_sources and self.wind_power is not None:
            renewable_power_hourly += self.wind_power
        if 'solar' in self.enabled_sources and self.solar_power is not None:
            renewable_power_hourly += self.solar_power
        
        # 逐小时调度
        for hour in range(self.total_hours):
            current_demand = remaining_demand[hour]
            total_power_hourly = renewable_power_hourly[hour]
            excess_power = max(0, total_power_hourly - channel_demand[hour])
            
            # 处理多余电力充电
            if excess_power > 0 and 'battery' in self.enabled_sources:
                if battery_energy < battery_capacity:
                    remaining_capacity = (battery_capacity - battery_energy) / battery_charge_eff
                    charge_power = min(excess_power, battery_power, remaining_capacity)
                    battery_energy += charge_power * battery_charge_eff
                    results['battery_charge'][hour] = charge_power
                    excess_power -= charge_power
            
            # 处理剩余需求放电
            if current_demand > 0 and 'battery' in self.enabled_sources and battery_energy > 0:
                available_discharge_power = min(battery_energy, battery_power, current_demand)
                discharge_power = available_discharge_power
                battery_energy -= discharge_power / battery_discharge_eff
                results['battery'][hour] = discharge_power
                current_demand -= discharge_power
        
        self.results = results
        
        print("非水电调度完成！")
        for source, power in results.items():
            if source not in ['battery_charge']:
                print(f"  {source}总发电量: {np.sum(power):.2f} MWh")
        
        return {
            'success': True,
            'results': results
        }
    
    def optimize(self, method: str = 'highs') -> Dict:
        """
        执行优化调度
        
        参数:
        - method: 求解方法（仅当启用水电时使用）
        
        返回:
        - 优化结果字典
        """
        if 'hydro' in self.enabled_sources:
            return self.optimize_with_hydro(method)
        else:
            return self.optimize_without_hydro()
    
    def get_results(self) -> pd.DataFrame:
        """
        获取8760小时出力过程结果
        
        返回:
        - 结果DataFrame
        """
        if not self.results:
            raise ValueError("请先执行optimize()方法")
        
        # 构建结果DataFrame
        result_dict = {'小时': range(1, self.total_hours + 1)}
        
        # 添加各电源出力
        source_names = {
            'hydro': '水电',
            'wind': '风电',
            'solar': '光伏',
            'battery': '储能',
            'battery_charge': '储能充电'
        }
        
        for source, power in self.results.items():
            if source in source_names:
                result_dict[source_names[source]] = power
        
        # 添加通道需求
        if self.channel_demand is not None:
            result_dict['通道需求'] = self.channel_demand
        
        # 添加弃电量
        if 'wind' in self.enabled_sources and self.wind_power is not None and 'wind' in self.results:
            result_dict['风电弃电'] = np.maximum(0, self.wind_power - self.results['wind'])
        
        if 'solar' in self.enabled_sources and self.solar_power is not None and 'solar' in self.results:
            result_dict['光伏弃电'] = np.maximum(0, self.solar_power - self.results['solar'])
        
        return pd.DataFrame(result_dict)


def _get_Nmax1() -> float:
    """
    获取水电装机容量Nmax1
    
    返回:
    - 水电装机容量（MW）
    """
    return 4200.0  # 默认4200 MW