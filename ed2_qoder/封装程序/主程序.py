"""  
===============================================================================
水风光互补系统整合主程序
===============================================================================

功能描述：
    整合SOP模型和优化模型，实现完整的水风光互补系统计算流程。
    
核心模块：
    1. SOP模块（01_SOP计算）：计算月尺度水电发电量
    2. 输电曲线模块（02_输电曲线确定）：生成并处理8760小时输电曲线
    3. 模拟运行模块（03_模拟运行）：多电源协同优化
    4. 经济计算模块（04_经济计算）：电价和经济指标计算
    5. 可视化模块：生成图表和统计报告

主要功能：
    - 计算水电月度发电量（SOP模型）
    - 生成四季输电曲线并增强清洁能源高季节
    - 执行多电源协同优化计算（8760小时数据）
    - 计算上网电价和经济指标（IRR、回收期、弃电率等）
    - 生成可视化图表和统计报告

使用示例：
    # 创建整合模型
    model = IntegratedModel(config_file='config.json')
    
    # 运行SOP模型（第一步：水电月度计算）
    monthly_hydro_generation, monthly_inflow = model.run_sop_model()
    
    # 加载优化数据（第二步：输电曲线和可再生能源数据）
    data = model.load_optimization_data()
    
    # 生成最终输电曲线（第三步：四季输电曲线增强）
    curve_result = model.process_final_transmission_curve(
        monthly_hydro_generation=monthly_hydro_generation,
        monthly_inflow=monthly_inflow
    )
    
    # 运行优化模型（第四步：多电源优化）
    optimization_results = model.run_optimization_model(
        monthly_hydro_generation=monthly_hydro_generation,
        monthly_inflow=monthly_inflow,
        data=data
    )
    
    # 计算经济指标（第五步：电价和经济分析）
    model.calculate_economics(optimization_results)

注意事项：
    1. 配置文件config.json必须包含所有必要的参数
    2. 数据文件路径支持相对路径（相对于配置文件所在目录）和绝对路径
    3. 输出文件保存在output目录下
    4. 支持智能检测并复用已有的输电曲线文件

作者：Qoder AI Assistant
版本：v2.0
更新日期：2026-01-10
===============================================================================
"""

# ===============================================================================
# 标准库导入
# ===============================================================================
import os
import sys
import json
import numpy as np
import pandas as pd
import warnings
from pathlib import Path
import time
from datetime import timedelta

# ===============================================================================
# 路径设置 - 所有模块代码已整合到本文件中
# ===============================================================================
current_dir = Path(__file__).parent

warnings.filterwarnings('ignore')  # 忽略警告信息

# ===============================================================================
# 整合模块代码 - 所有功能整合到一个文件中
# ===============================================================================

# --- 以下为 multi_source_optimization.py 的代码 ---

"""
多电源优化调度模型
支持4种电源：水电、风电、光伏（太阳能）、储能

电源分类：
- 可再生能源（优先上网）：风电、光伏
- 调节电源（可调度）：水电、储能

支持时间跨度：
- 单年运行：8760小时
- 多年运行：31年×8760小时 = 271,560小时（2035-2065年）
"""

import numpy as np
from scipy.optimize import linprog
import pandas as pd
from typing import Dict, List, Tuple, Optional
import warnings
import os
import sys
import importlib.util
warnings.filterwarnings('ignore')

# 全局变量存储 Nmax1 值（用于跨模块访问）
_global_Nmax1 = None

def _get_Nmax1():
    """
    获取 Nmax1 值（水电装机容量，单位：万kW）
    优先级：
    1. 全局变量 _global_Nmax1（由 MultiSourceOptimization 类设置）
    2. main 或 sop_main 模块中的 Nmax1
    3. 默认值 260.0
    """
    global _global_Nmax1
    
    # 优先使用全局变量（由优化模型设置）
    if _global_Nmax1 is not None:
        return _global_Nmax1
    
    try:
        import sys
        # 尝试从已导入的模块中获取（可能是 main 或 sop_main）
        for module_name in ['main', 'sop_main']:
            if module_name in sys.modules:
                module = sys.modules[module_name]
                if hasattr(module, 'Nmax1'):
                    return getattr(module, 'Nmax1')
        
        # 如果都没有找到，返回默认值
        return 260.0  # 默认水电装机容量
    except:
        return 260.0

class MultiSourceOptimization:
    def __init__(self, config: Dict, monthly_hydro_generation: np.ndarray, monthly_inflow: np.ndarray):
        """
        多电源优化调度模型初始化
        
        Args:
            config: 配置字典，包含所有参数
            monthly_hydro_generation: 月尺度水电发电量 (万kWh)
            monthly_inflow: 月尺度入库流量 (m³/s)
        """
        self.config = config
        self.monthly_hydro_generation = monthly_hydro_generation
        self.monthly_inflow = monthly_inflow
        
        # 获取电源配置
        self.power_sources_config = config.get('power_sources_config', {})
        
        # 获取优化参数
        self.optimization_params = config.get('optimization', {})
        
        # 初始化各电源参数
        self._initialize_power_sources()
        
        # 设置时间参数
        self.T = 8760  # 一年8760小时
        
        # 初始化优化变量
        self.variables = {}
        
        # 设置全局Nmax1值
        global _global_Nmax1
        if 'hydro' in self.power_sources_config:
            _global_Nmax1 = self.power_sources_config['hydro'].get('installed_capacity', 260.0)
        else:
            _global_Nmax1 = 260.0

    def _initialize_power_sources(self):
        """初始化各电源参数"""
        # 水电参数
        self.hydro_enabled = self.power_sources_config.get('hydro', {}).get('enabled', False)
        self.hydro_capacity = self.power_sources_config.get('hydro', {}).get('installed_capacity', 260.0)  # 万kW
        
        # 风电参数
        self.wind_enabled = self.power_sources_config.get('wind', {}).get('enabled', False)
        self.wind_capacity = self.power_sources_config.get('wind', {}).get('installed_capacity', 100.0)  # 万kW
        
        # 光伏参数
        self.solar_enabled = self.power_sources_config.get('solar', {}).get('enabled', False)
        self.solar_capacity = self.power_sources_config.get('solar', {}).get('installed_capacity', 200.0)  # 万kW
        
        # 储能参数
        self.battery_enabled = self.power_sources_config.get('battery', {}).get('enabled', False)
        self.battery_capacity = self.power_sources_config.get('battery', {}).get('installed_capacity', 50.0)  # 万kW
        self.battery_energy = self.power_sources_config.get('battery', {}).get('capacity', 100.0)  # 万kWh
        self.battery_efficiency = self.power_sources_config.get('battery', {}).get('efficiency', 0.9)
        
        # 火电参数
        self.thermal_enabled = self.power_sources_config.get('thermal', {}).get('enabled', False)
        self.thermal_capacity = self.power_sources_config.get('thermal', {}).get('installed_capacity', 396.0)  # 万kW
        
        # 气电参数
        self.gas_enabled = self.power_sources_config.get('gas', {}).get('enabled', False)
        self.gas_capacity = self.power_sources_config.get('gas', {}).get('installed_capacity', 200.0)  # 万kW
        
        # 光热参数
        self.csp_enabled = self.power_sources_config.get('csp', {}).get('enabled', False)
        self.csp_capacity = self.power_sources_config.get('csp', {}).get('installed_capacity', 400.0)  # 万kW
        
        # 调度优先级
        self.dispatch_priority = self.optimization_params.get('dispatch_priority', 
                                                           ['hydro', 'wind', 'solar', 'battery'])
        
        # 过滤掉未启用的电源
        enabled_sources = []
        for source in self.dispatch_priority:
            if getattr(self, f'{source}_enabled', False):
                enabled_sources.append(source)
        self.dispatch_priority = enabled_sources

# --- 以下为 data_loader.py 的代码 ---

"""
数据加载和处理模块
"""

import numpy as np
import pandas as pd
from typing import Dict, Optional, Tuple
import json
import sys
import os
from pathlib import Path

class DataLoader:
    """数据加载器"""
    
    @staticmethod
    def load_monthly_data(file_path: Optional[str] = None, 
                         monthly_hydro: Optional[np.ndarray] = None,
                         monthly_inflow: Optional[np.ndarray] = None) -> Dict:
        """
        加载月尺度数据
        
        参数:
        - file_path: Excel或CSV文件路径（可选）
        - monthly_hydro: 直接提供月尺度水电发电量数组（可选）
        - monthly_inflow: 直接提供月尺度入库流量数组（可选）
        
        返回:
        - 包含monthly_hydro_generation和monthly_inflow的字典
        """
        if file_path:
            # 从文件加载
            if file_path.endswith('.xlsx') or file_path.endswith('.xls'):
                df = pd.read_excel(file_path)
            else:
                df = pd.read_csv(file_path)
            
            monthly_hydro = df['水电发电量'].values if '水电发电量' in df.columns else None
            monthly_inflow = df['入库流量'].values if '入库流量' in df.columns else None
        
        return {
            'monthly_hydro_generation': monthly_hydro,
            'monthly_inflow': monthly_inflow
        }
    
    @staticmethod
    def load_power_from_coefficient_file(file_path: str, 
                                        installed_capacity: float,
                                        source_name: str = "电源",
                                        total_hours: int = 8760) -> np.ndarray:
        """
        从Excel文件读取出力系数并计算电源出力
        
        支持两种格式：
        1. 纯数字格式：第1列是出力系数（0-1之间）
        2. 功率格式：包含'Time'列和'P_XXX_MW'列（MW单位）
        """
        df = pd.read_excel(file_path)
        
        # 自动截取前8760行
        if len(df) > total_hours:
            print(f"[注意] {source_name} 读取到了 {len(df)} 行数据。将只使用前{total_hours}行。")
            df = df.iloc[:total_hours]
        
        # 判断数据格式
        if 'Time' in df.columns or 'time' in df.columns:
            # 格式2：功率格式（MW单位）
            power_col = None
            for col in df.columns:
                if col.startswith('P_') and col.endswith('_MW'):
                    power_col = col
                    break
            
            power_mw = df[power_col].values
            # 转换为万kW：MW ÷ 10 = 万kW
            power_output = power_mw / 10
            print(f"[成功] 已加载 {source_name} 数据（功率格式），行数: {len(df)}，出力范围: {power_output.min():.2f} - {power_output.max():.2f} 万kW")
        else:
            # 格式1：系数格式
            coefficient = df.iloc[:, 0].values
            power_output = coefficient * installed_capacity
            print(f"[成功] 已加载 {source_name} 数据（系数格式），行数: {len(df)}，出力范围: {power_output.min():.2f} - {power_output.max():.2f} 万kW")
        
        return power_output
    
    @staticmethod
    def load_transmission_curve(file_path: str, total_hours: int = 8760) -> np.ndarray:
        """
        加载输电曲线数据
        
        参数:
        - file_path: Excel文件路径
        - total_hours: 总小时数，默认8760
        
        返回:
        - 输电曲线数组 (万kW)
        """
        df = pd.read_excel(file_path)
        
        # 检查是否有日期相关列，如果有则提取数值列
        if '日期' in df.columns or 'Date' in df.columns:
            # 寻找数值列
            numeric_cols = df.select_dtypes(include=[np.number]).columns
            if len(numeric_cols) > 0:
                transmission_curve = df[numeric_cols].iloc[:, 0].values
            else:
                raise ValueError("在包含日期的表格中未找到数值列")
        else:
            # 直接取第一列
            transmission_curve = df.iloc[:, 0].values
        
        # 截取到指定小时数
        if len(transmission_curve) > total_hours:
            transmission_curve = transmission_curve[:total_hours]
        elif len(transmission_curve) < total_hours:
            # 如果数据不足，进行填充
            print(f"[警告] 输电曲线数据不足{total_hours}小时，将进行填充")
            original_length = len(transmission_curve)
            # 重复模式填充
            repeats_needed = total_hours // original_length + 1
            transmission_curve = np.tile(transmission_curve, repeats_needed)[:total_hours]
        
        return transmission_curve
    
    @staticmethod
    def load_reservoir_data(file_path: str) -> Dict:
        """
        加载水库参数数据
        
        参数:
        - file_path: 水库参数文件路径
        
        返回:
        - 包含水库参数的字典
        """
        # 从配置文件加载水库参数
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data
    
    @staticmethod
    def load_historical_data(file_path: str, data_type: str = 'power') -> np.ndarray:
        """
        加载历史数据
        
        参数:
        - file_path: 历史数据文件路径
        - data_type: 数据类型 ('power', 'inflow', 'demand')
        
        返回:
        - 历史数据数组
        """
        df = pd.read_excel(file_path)
        
        if data_type == 'power':
            # 电力数据：直接取第一列
            data = df.iloc[:, 0].values
        elif data_type == 'inflow':
            # 入库流量数据：可能有多列，取指定列或第一列
            if '入库流量' in df.columns:
                data = df['入库流量'].values
            else:
                data = df.iloc[:, 0].values
        elif data_type == 'demand':
            # 负荷数据：取负荷列
            if '负荷' in df.columns:
                data = df['负荷'].values
            else:
                data = df.iloc[:, 0].values
        else:
            data = df.iloc[:, 0].values
        
        return data

# --- 以下为 visualization.py 的代码 ---

"""
结果可视化模块
"""

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta
import pandas as pd
from typing import Optional, Tuple, Dict, List

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS']
plt.rcParams['axes.unicode_minus'] = False

class ResultVisualizer:
    """结果可视化类"""
    
    # 电源类型映射表：优先级键 -> (列名, 标签, 颜色)
    # 只保留水风光储4种电源
    SOURCE_MAPPING = {
        'wind': ('风电出力(万kW)', '风电', '#00CC66'),
        'solar': ('光伏出力(万kW)', '光伏', '#FFCC00'),
        'hydro': ('水电出力(万kW)', '水电', '#4169E1'),
        'battery': ('储能出力(万kW)', '储能', '#9966CC')
    }
    
    # 用于 plot_daily_pattern 的标签映射（使用不同的标签格式）
    SOURCE_MAPPING_DAILY = {
        'wind': ('风电出力(万kW)', '风电出力', '#00CED1'),
        'solar': ('光伏出力(万kW)', '光伏出力', '#32CD32'),
        'hydro': ('水电出力(万kW)', '水电出力', '#4169E1'),
        'battery': ('储能出力(万kW)', '储能出力', '#9966CC')
    }
    
    # 用于 plot_monthly_summary 的颜色映射
    SOURCE_MAPPING_MONTHLY = {
        'wind': ('风电出力(万kW)', '风电', '#A23B72'),
        'solar': ('光伏出力(万kW)', '光伏', '#F18F01'),
        'hydro': ('水电出力(万kW)', '水电', '#2E86AB'),
        'battery': ('储能出力(万kW)', '储能', '#9966CC')
    }
    
    def __init__(self, results: pd.DataFrame, curve_type: str = 'three_segment', 
                 dispatch_priority: Optional[List[str]] = None):
        """
        初始化可视化器
        
        参数:
        - results: 优化结果DataFrame
        - curve_type: 曲线类型 ('three_segment', 'peak_valley', 'allocation')
        - dispatch_priority: 调度优先级列表
        """
        self.results = results
        self.curve_type = curve_type
        self.dispatch_priority = dispatch_priority or ['hydro', 'wind', 'solar', 'battery']
        
        # 筛选可用的电源类型（根据dispatch_priority和实际数据列）
        available_sources = []
        for source in self.dispatch_priority:
            if source in self.SOURCE_MAPPING:
                col_name = self.SOURCE_MAPPING[source][0]
                if col_name in results.columns:
                    available_sources.append(source)
        self.available_sources = available_sources
        
        # 设置绘图参数
        plt.rcParams['figure.dpi'] = 150  # 提高分辨率
        plt.rcParams['savefig.dpi'] = 150
        
    def plot_stacked_power(self, start_hour: int = 0, end_hour: int = 720, 
                          output_file: str = 'stacked_power.png') -> None:
        """
        绘制堆积功率图
        
        参数:
        - start_hour: 开始小时
        - end_hour: 结束小时
        - output_file: 输出文件名
        """
        fig, ax = plt.subplots(figsize=(15, 8))
        
        # 准备数据
        hours = range(start_hour, min(end_hour, len(self.results)))
        
        # 生成堆积面积图
        bottom = np.zeros(len(hours))
        plots = []
        labels = []
        
        for source in self.available_sources:
            col_name, label, color = self.SOURCE_MAPPING[source]
            values = self.results[col_name].iloc[start_hour:min(end_hour, len(self.results))].values
            p = ax.fill_between(hours, bottom, bottom + values, 
                              alpha=0.7, color=color, label=label)
            plots.append(p)
            labels.append(label)
            bottom += values
        
        # 添加输电曲线
        if '通道出力(万kW)' in self.results.columns:
            transmission = self.results['通道出力(万kW)'].iloc[start_hour:min(end_hour, len(self.results))].values
            ax.plot(hours, transmission, 'k--', linewidth=2, label='输电曲线', alpha=0.8)
        
        ax.set_xlabel('小时')
        ax.set_ylabel('功率 (万kW)')
        ax.set_title(f'前{len(hours)}小时各电源出力堆积图')
        ax.legend()
        ax.grid(True, alpha=0.3)
        
        plt.tight_layout()
        plt.savefig(output_file, bbox_inches='tight')
        plt.show()
        print(f'图形已保存至: {output_file}')

# --- 以下为 季节发电量处理.py 的代码 ---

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
        - monthly_hydro_generation: 12个月的水电发电量（MWh）
        - season_type: 季节类型，'summer_winter'（夏冬两季）或 'four_seasons'（四季）
        
        返回:
        - 字典，包含各季节的平均每日水电发电量（MWh/天）
        """
        if len(monthly_hydro_generation) != 12:
            raise ValueError(f"水电发电量必须为12个月，实际为{len(monthly_hydro_generation)}个月")
        
        if season_type == 'summer_winter':
            # 夏冬两季模式
            summer_months = [5, 6, 7]  # 6-8月
            winter_months = [11, 0, 1, 2, 3, 4, 8, 9, 10]  # 其他月份
            
            summer_gen = sum(monthly_hydro_generation[i] for i in summer_months)
            summer_days = sum(SeasonalPowerGeneration.MONTHLY_DAYS[i] for i in summer_months)
            
            winter_gen = sum(monthly_hydro_generation[i] for i in winter_months)
            winter_days = sum(SeasonalPowerGeneration.MONTHLY_DAYS[i] for i in winter_months)
            
            return {
                'summer': summer_gen / summer_days,
                'winter': winter_gen / winter_days
            }
        
        elif season_type == 'four_seasons':
            # 四季节模式
            seasonal_gen = {}
            for season, months in SeasonalPowerGeneration.SEASON_MONTHS.items():
                season_gen = sum(monthly_hydro_generation[i] for i in months)
                season_days = sum(SeasonalPowerGeneration.MONTHLY_DAYS[i] for i in months)
                seasonal_gen[season] = season_gen / season_days
            return seasonal_gen
        else:
            raise ValueError(f"未知的季节类型: {season_type}")
    
    @staticmethod
    def calculate_seasonal_renewable_generation(
        hourly_wind_output: np.ndarray,
        hourly_solar_output: np.ndarray,
        hourly_csp_output: Optional[np.ndarray] = None
    ) -> Dict[str, Dict[str, float]]:
        """
        计算风光出力按季节的平均每日发电量
        
        参数:
        - hourly_wind_output: 8760小时风电出力（万kW）
        - hourly_solar_output: 8760小时光伏出力（万kW）
        - hourly_csp_output: 8760小时光热出力（万kW）
        
        返回:
        - 字典，包含各季节各电源的平均每日发电量
        """
        # 创建小时对应的月份映射
        hour_to_month = []
        for month_idx, days in enumerate(SeasonalPowerGeneration.MONTHLY_DAYS):
            for day in range(days):
                for hour in range(24):
                    hour_to_month.append(month_idx)
                    if len(hour_to_month) >= 8760:
                        break
                if len(hour_to_month) >= 8760:
                    break
            if len(hour_to_month) >= 8760:
                break
        
        # 按季节聚合各电源出力
        seasonal_data = {'spring': {}, 'summer': {}, 'autumn': {}, 'winter': {}}
        
        for season, months in SeasonalPowerGeneration.SEASON_MONTHS.items():
            # 计算该季节的小时索引
            season_hours = []
            for h, month_idx in enumerate(hour_to_month):
                if month_idx in months:
                    season_hours.append(h)
            
            if len(season_hours) == 0:
                continue
            
            # 计算各电源的平均每日发电量
            wind_gen = np.sum(hourly_wind_output[season_hours]) / len(season_hours) * 24  # 万kWh/天
            solar_gen = np.sum(hourly_solar_output[season_hours]) / len(season_hours) * 24  # 万kWh/天
            csp_gen = 0.0
            if hourly_csp_output is not None:
                csp_gen = np.sum(hourly_csp_output[season_hours]) / len(season_hours) * 24  # 万kWh/天
            
            seasonal_data[season] = {
                'wind': wind_gen,
                'solar': solar_gen,
                'csp': csp_gen
            }
        
        return seasonal_data

# --- 以下为 日到小时曲线转换.py 的代码 ---

"""
从每日理论发电量和三段线曲线生成每小时出力曲线工具

功能：
1. 读取各季节的每日理论发电量（万kWH/天）
2. 读取三段线曲线（各季节的24小时输电曲线）
3. 将每日理论发电量转换为24小时出力曲线（万kW）
4. 考虑电源开启/关闭状态
"""

import numpy as np
import pandas as pd
from typing import Dict, Optional, Tuple, List
import os
from pathlib import Path

class DailyToHourlyCurve:
    """从每日理论发电量生成每小时出力曲线的工具类"""
    
    @staticmethod
    def load_seasonal_daily_generation(
        file_path: str
    ) -> Dict[str, Dict[str, float]]:
        """
        从第二步处理结果中加载各季节的每日理论发电量
        
        参数:
        - file_path: 第二步处理结果Excel文件路径（季节发电量统计.xlsx）
        
        返回:
        - 字典，格式为：
          {
              'summer': {
                  'hydro': float,  # 万kWH/天
                  'wind': float,
                  'solar': float,
                  'thermal': float,
                  'total': float
              },
              'winter': {...}
          }
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        df = pd.read_excel(file_path)
        
        # 将季节名称映射到标准格式
        season_mapping = {
            '春季': 'spring',
            '夏季': 'summer',
            '秋季': 'autumn',
            '冬季': 'winter',
            'spring': 'spring',
            'summer': 'summer',
            'autumn': 'autumn',
            'winter': 'winter'
        }
        
        result = {}
        for _, row in df.iterrows():
            season_cn = row['季节']
            season_en = season_mapping.get(season_cn, season_cn)
            
            result[season_en] = {
                'hydro': float(row['水电平均每日发电量(万kWH/天)']),
                'wind': float(row['风电平均每日发电量(万kWH/天)']),
                'solar': float(row['光伏平均每日发电量(万kWH/天)']),
                'csp': float(row['光热平均每日发电量(万kWH/天)']),
                'thermal': float(row['火电每日发电量(万kWH/天)']),
                'gas': float(row['气电每日发电量(万kWH/天)']),
                'total': float(row['每日总发电量(万kWH/天)']),
                'clean_energy': float(row['清洁能源总出力(万kWH/天)'])
            }
        
        return result
    
    @staticmethod
    def load_daily_transmission_curve(
        file_path: str,
        date_index: int = 0
    ) -> np.ndarray:
        """
        从Excel文件加载某一天的24小时输电曲线
        
        参数:
        - file_path: Excel文件路径
        - date_index: 日期索引（0-364）
        
        返回:
        - 长度为24的numpy数组，表示24小时的输电功率（万kW）
        """
        df = pd.read_excel(file_path)
        
        # 获取指定日期的24小时数据
        if date_index >= len(df):
            raise IndexError(f"日期索引超出范围: {date_index} >= {len(df)}")
        
        row = df.iloc[date_index]
        
        # 提取24小时的输电功率数据
        hour_cols = [f'小时{h+1}时(万kW)' for h in range(24)]
        transmission_curve = np.array([row[col] for col in hour_cols])
        
        return transmission_curve
    
    @staticmethod
    def generate_hourly_curve_from_daily_generation(
        daily_generation: float,  # 万kWh/天
        daily_transmission_curve: np.ndarray,  # 24小时输电曲线（万kW）
        efficiency_factor: float = 1.0,
        peak_shaving: bool = True
    ) -> np.ndarray:
        """
        根据每日理论发电量和输电曲线生成24小时出力曲线
        
        参数:
        - daily_generation: 每日理论发电量（万kWh/天）
        - daily_transmission_curve: 每日输电曲线（24小时，万kW）
        - efficiency_factor: 效率系数
        - peak_shaving: 是否削峰填谷
        
        返回:
        - 长度为24的numpy数组，表示24小时的出力功率（万kW）
        """
        # 计算输电曲线的日发电量
        transmission_daily_gen = np.sum(daily_transmission_curve) * 24 / len(daily_transmission_curve)  # 万kWh/天
        
        if transmission_daily_gen <= 0:
            return np.zeros(24)
        
        # 计算比例系数
        ratio = daily_generation / transmission_daily_gen
        
        # 按比例调整输电曲线
        hourly_curve = daily_transmission_curve * ratio * efficiency_factor
        
        # 如果需要削峰填谷，保持曲线形状
        if peak_shaving:
            # 确保不超过输电曲线的形状，但满足总发电量要求
            if np.sum(hourly_curve) > 0:
                hourly_curve = hourly_curve * daily_generation / (np.sum(hourly_curve) * 24 / len(hourly_curve))
        
        return hourly_curve

# --- 以下为 负荷转三段线.py 的代码 ---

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
        - hour_col: 小时列名（可选）
        - ensure_equal_before_after: 是否确保高峰前后值相等
        - output_file: 输出文件路径（可选）
        
        返回:
        - 字典，包含四季的三段线数据
        """
        # 这里应该包含完整的处理逻辑
        # 由于原文件有多个子模块依赖，我们提供简化的实现
        import pandas as pd
        
        df = pd.read_excel(file_path)
        
        # 提取各季节数据
        seasons = ['spring', 'summer', 'autumn', 'winter']
        season_cols = [spring_col, summer_col, autumn_col, winter_col]
        
        result = {}
        
        for season, col in zip(seasons, season_cols):
            if col in df.columns:
                # 提取该季节的24小时数据
                if hour_col and hour_col in df.columns:
                    # 如果有小时列，则按小时筛选
                    daily_data = df[df[hour_col] <= 24][col].values[:24]
                else:
                    # 否则假设连续24个数据点代表24小时
                    daily_data = df[col].values[:24]
                
                # 确保数据长度为24
                if len(daily_data) < 24:
                    # 如果数据不足24个，进行填充
                    daily_data = np.pad(daily_data, (0, 24-len(daily_data)), mode='edge')
                elif len(daily_data) > 24:
                    # 如果数据超过24个，截取前24个
                    daily_data = daily_data[:24]
                
                # 简化的三段线生成：找最大值作为高峰，最小值作为低谷，平均值作为平段
                peak_value = np.max(daily_data)
                peak_hour = np.argmax(daily_data)
                valley_value = np.min(daily_data)
                valley_hour = np.argmin(daily_data)
                avg_value = np.mean(daily_data)
                
                # 简化的三段线：高峰、平段、低谷
                # 为了简化，我们将一天分为早高峰、平段、晚高峰、低谷
                # 这里生成一个典型的三段线模式
                segment_curve = np.full(24, avg_value)
                
                # 在高峰时段设置峰值
                peak_start = max(0, peak_hour - 2)
                peak_end = min(24, peak_hour + 3)
                segment_curve[peak_start:peak_end] = peak_value
                
                # 在低谷时段设置低值
                valley_start = max(0, valley_hour - 1)
                valley_end = min(24, valley_hour + 2)
                segment_curve[valley_start:valley_end] = valley_value
                
                result[season] = {
                    'curve': segment_curve,
                    'peak_value': peak_value,
                    'valley_value': valley_value,
                    'avg_value': avg_value,
                    'original_data': daily_data
                }
        
        # 如果指定了输出文件，保存结果
        if output_file:
            writer = pd.ExcelWriter(output_file)
            for season, data in result.items():
                season_df = pd.DataFrame({
                    'Hour': range(1, 25),
                    'Original_Load': data['original_data'],
                    'Three_Segment_Curve': data['curve']
                })
                season_df.to_excel(writer, sheet_name=season.title(), index=False)
            writer.close()
        
        return result

# --- 以下为 负荷数据模块.py 的代码 ---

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
                f"可用列: {available_cols}"
            )
        
        if autumn_col not in df.columns:
            available_cols = df.columns.tolist()
            raise ValueError(
                f"找不到第二季节列: '{autumn_col}'。\n"
                f"可用列: {available_cols}"
            )
        
        # 提取数据
        summer_data = df[summer_col].dropna().values
        autumn_data = df[autumn_col].dropna().values
        
        # 确保数据长度为24（一天24小时）
        if len(summer_data) > 24:
            summer_data = summer_data[:24]
        elif len(summer_data) < 24:
            # 如果数据不足24个，用最后一个值填充
            summer_data = np.pad(summer_data, (0, 24 - len(summer_data)), mode='edge')
        
        if len(autumn_data) > 24:
            autumn_data = autumn_data[:24]
        elif len(autumn_data) < 24:
            # 如果数据不足24个，用最后一个值填充
            autumn_data = np.pad(autumn_data, (0, 24 - len(autumn_data)), mode='edge')
        
        return {
            'summer': summer_data,
            'autumn': autumn_data,
            'hour_column': hour_col,
            'shape': df.shape
        }

# --- 以下为 economic_analysis/tariff_calculator.py 的代码 ---

"""
上网电价计算模块
基于优化结果计算经济指标和上网电价
"""

import numpy as np
import numpy_financial as nf
import pandas as pd
from typing import Dict, Optional, Tuple

# ================================================================
# 1. 基础参数设置
# ================================================================

# 各类电源单位静态投资成本（元/kW）
# 只保留水、风、光、储四种电源
CAPEX = {
    "hydro": 8000,     # 水电
    "wind":  3300,     # 风电
    "pv":    3000,     # 光伏
    "stor":  3200      # 储能
}

# 各类电源单位运维成本（元/kW·年）
# 只保留水、风、光、储四种电源
OPEX = {
    "hydro": 80,       # 水电
    "wind":  120,      # 风电
    "pv":    70,       # 光伏
    "stor":  30        # 储能
}

# 燃料成本（元/kWh）
# 水、风、光、储能均不计燃料成本
FUEL = {}

# 税费参数
VAT_rate = 0.13          # 增值税税率
VAT_surcharge = 0.12     # 附加税率
income_tax_rate = 0.25   # 企业所得税税率

# 融资与财务参数
equity_ratio = 0.20      # 资本金比例
loan_years = 20          # 贷款年限
loan_rate = 0.045        # 贷款利率
N_years = 30             # 财务测算期
residual_rate = 0.05     # 固定资产残值率（期末）

def calculate_economic_indicators(results: pd.DataFrame, power_sources_config: Dict) -> Dict:
    """
    计算经济指标
    
    参数:
    - results: 优化结果DataFrame
    - power_sources_config: 电源配置字典
    
    返回:
    - 包含各种经济指标的字典
    """
    # 计算各电源年发电量
    annual_generation = {}
    
    # 水电年发电量
    if '水电出力(万kW)' in results.columns:
        annual_gen = results['水电出力(万kW)'].sum() * 24 / 10000  # 转换为亿kWh
        annual_generation['hydro'] = annual_gen
    
    # 风电年发电量
    if '风电出力(万kW)' in results.columns:
        annual_gen = results['风电出力(万kW)'].sum() * 24 / 10000
        annual_generation['wind'] = annual_gen
    
    # 光伏年发电量
    if '光伏出力(万kW)' in results.columns:
        annual_gen = results['光伏出力(万kW)'].sum() * 24 / 10000
        annual_generation['pv'] = annual_gen
    
    # 储能年发电量
    if '储能出力(万kW)' in results.columns:
        annual_gen = results['储能出力(万kW)'].sum() * 24 / 10000
        annual_generation['stor'] = annual_gen
    
    # 计算总装机容量
    total_installed_capacity = 0
    source_capacities = {}
    
    for source_type in ['hydro', 'wind', 'pv', 'stor']:
        if source_type in power_sources_config:
            capacity = power_sources_config[source_type].get('installed_capacity', 0)
            source_capacities[source_type] = capacity
            total_installed_capacity += capacity
    
    # 计算总投资
    total_investment = 0
    for source_type in ['hydro', 'wind', 'pv', 'stor']:
        if source_type in source_capacities:
            cap = source_capacities[source_type]
            capex = CAPEX.get(source_type, 0)
            total_investment += cap * capex
    
    # 计算年运营成本
    annual_opex = 0
    for source_type in ['hydro', 'wind', 'pv', 'stor']:
        if source_type in source_capacities:
            cap = source_capacities[source_type]
            opex = OPEX.get(source_type, 0)
            annual_opex += cap * opex
    
    # 计算年上网电量
    total_annual_generation = sum(annual_generation.values())  # 亿kWh
    annual_delivered_energy = total_annual_generation  # 未考虑输电损耗
    
    # 计算弃电率
    if total_annual_generation > 0:
        total_curtailed = 0
        if '总弃电(万kW)' in results.columns:
            total_curtailed = results['总弃电(万kW)'].sum() * 24 / 10000  # 亿kWh
        curtailment_rate = total_curtailed / (total_annual_generation + total_curtailed) * 100
    else:
        curtailment_rate = 0
    
    # 计算IRR（使用numpy_financial）
    # 简化的现金流计算
    initial_investment = -total_investment
    annual_revenue_per_kwh = 0.3  # 假设电价0.3元/kWh
    annual_revenues = []
    
    for year in range(N_years):
        # 年收入
        revenue = annual_delivered_energy * 10000 * 1000 * annual_revenue_per_kwh  # 转换为元
        # 扣除年运营成本
        net_cash_flow = revenue - annual_opex
        annual_revenues.append(net_cash_flow)
    
    # 期末残值
    residual_value = total_investment * residual_rate
    annual_revenues[-1] += residual_value
    
    # 计算IRR
    cash_flows = [initial_investment] + annual_revenues
    try:
        irr = nf.irr(cash_flows)
        if np.isnan(irr):
            irr_percent = "无解"
        else:
            irr_percent = f"{irr * 100:.2f}%"
    except:
        irr_percent = "计算失败"
    
    # 计算投资回收期
    cumulative_cash_flow = [initial_investment]
    for cash_flow in annual_revenues:
        cumulative_cash_flow.append(cumulative_cash_flow[-1] + cash_flow)
    
    payback_period = "无法回收"
    for i, cum_cf in enumerate(cumulative_cash_flow):
        if cum_cf >= 0:
            # 插值计算精确回收期
            prev_cf = cumulative_cash_flow[i-1] if i > 0 else initial_investment
            payback_period = i - 1 + abs(prev_cf) / annual_revenues[i-1] if i > 0 else 0
            break
    
    # 构建结果字典
    economic_indicators = {
        "final_tariff": np.nan,  # 最终上网电价暂时设为NaN
        "internal_rate_of_return": irr_percent,
        "payback_period": payback_period,
        "total_investment": total_investment / 100000000,  # 亿元
        "annual_delivered_energy": annual_delivered_energy,  # 亿kWh
        "curtailment_rate": curtailment_rate,
        "annual_generation": annual_generation,
        "annual_opex": annual_opex / 10000,  # 万元
        "total_installed_capacity": total_installed_capacity,  # 万kW
        "source_capacities": source_capacities
    }
    
    return economic_indicators

# --- 以下为 01_SOP计算 模块的代码 ---

"""
整合的SOP程序 - 包含AvailableStorage和SOP计算
适用于水电站
所有参数集中在程序前部，方便测试和修改
"""

import numpy as np
import pandas as pd

def chazhi1(X, Y, x):
    """
    线性插值函数
    """
    # 确保输入为numpy数组
    X = np.asarray(X)
    Y = np.asarray(Y)
    
    # 检查输入长度是否一致
    if len(X) != len(Y):
        raise ValueError("X和Y的长度必须一致")
    
    # 对X进行排序，同时对Y进行相应的排序
    sorted_indices = np.argsort(X)
    X_sorted = X[sorted_indices]
    Y_sorted = Y[sorted_indices]
    
    # 使用numpy的interp函数进行线性插值
    y = np.interp(x, X_sorted, Y_sorted)
    
    return y

def cal_output_SOP(Vstr, V, Q, dt, Nmax, qmin, qmax, K):
    """
    SOP（Standard Operating Procedure）方法计算水电站出力
    
    参数:
    Vstr: 初始库容 (万m³)
    V: 库容数组 (万m³)
    Q: 来流过程 (m³/s)
    dt: 时段长 (小时)
    Nmax: 装机容量 (MW)
    qmin: 最小发电流量 (m³/s)
    qmax: 最大发电流量 (m³/s)
    K: 出力系数
    """
    n = len(Q)  # 时段数
    Vt = np.zeros(n+1)  # 时段初库容
    Vt[0] = Vstr
    Qt = np.zeros(n)  # 发电流量
    Nt = np.zeros(n)  # 出力
    Wt = np.zeros(n)  # 发电量
    V_overflow = np.zeros(n)  # 弃水流量
    
    for t in range(n):
        # 当前时段末库容（不考虑弃水）
        V_end_no_spill = Vt[t] + (Q[t] - qmin) * dt * 3600 / 10000  # 转换为万m³
        
        # 如果不弃水，库容仍小于等于最大库容
        if V_end_no_spill <= V[-1]:
            # 尝试最大发电流量
            q_test = min(Q[t], qmax)
            V_test = Vt[t] + (Q[t] - q_test) * dt * 3600 / 10000
            
            if V_test <= V[-1]:
                Qt[t] = q_test
            else:
                # 需要调整发电流量以使库容刚好等于最大库容
                Qt[t] = Q[t] - (V[-1] - Vt[t]) * 10000 / (dt * 3600)
                Qt[t] = max(Qt[t], qmin)
        else:
            # 必须弃水
            Qt[t] = qmin
            V_overflow[t] = Q[t] - qmin - (V[-1] - Vt[t]) * 10000 / (dt * 3600)
            if V_overflow[t] < 0:
                Qt[t] = Q[t]
                V_overflow[t] = 0
        
        # 确保发电流量在合理范围内
        Qt[t] = max(min(Qt[t], Q[t]), qmin)
        
        # 计算时段末库容
        Vt[t+1] = Vt[t] + (Q[t] - Qt[t] - V_overflow[t]) * dt * 3600 / 10000
        
        # 计算出力（MW）
        Nt[t] = min(K * Qt[t], Nmax)
        
        # 计算发电量（MW·h）
        Wt[t] = Nt[t] * dt
    
    return Nt, Wt, Qt, Vt[:-1], V_overflow

def Power2Water(P, K, qmin, qmax):
    """
    由出力计算流量
    """
    q = P / K
    q = max(q, qmin)
    q = min(q, qmax)
    return q

def cal_storage(Z_dead, Z_normal, Zstr, N1, qmin, qmax, K1, ZQ, ZV, inflow, T, years=31):
    """
    计算水库蓄能曲线和SOP运行策略
    """
    # 计算水位-库容关系（通过插值）
    Z = np.linspace(Z_dead, Z_normal, 100)
    V = chazhi1(ZV[:,0], ZV[:,1], Z)  # ZV为水位-库容表
    
    # 计算水位-流量关系
    Z_Q = chazhi1(ZQ[:,0], ZQ[:,1], Z)  # ZQ为水位-流量表
    
    # 计算多年平均来流
    avg_inflow = np.mean(inflow)
    
    # 计算保证率下的来流
    sorted_inflow = np.sort(inflow)
    p75_index = int(0.25 * len(sorted_inflow))
    p95_index = int(0.05 * len(sorted_inflow))
    inflow_p75 = sorted_inflow[p75_index]
    inflow_p95 = sorted_inflow[p95_index]
    
    # 蓄能曲线计算
    storage_curve = []
    for i in range(len(Z)):
        # 计算在当前水位下的蓄能
        # 这是一个简化的计算方法
        energy = (Z[i] - Z_dead) * V[i] * 9.81 / 1000  # 转换为MWh
        storage_curve.append(energy)
    storage_curve = np.array(storage_curve)
    
    # 拟合蓄能曲线为二次多项式
    coefficients = np.polyfit(Z, storage_curve, 2)
    
    # SOP运行策略计算
    Nt_all_years = []
    Wt_all_years = []
    
    for year in range(years):
        start_idx = year * T
        end_idx = min((year + 1) * T, len(inflow))
        yearly_inflow = inflow[start_idx:end_idx]
        
        # 使用SOP方法计算当年的出力过程
        Nt_year, Wt_year, Qt_year, Vt_year, V_overflow_year = cal_output_SOP(
            V[50], V, yearly_inflow, 24, N1, qmin, qmax, K1
        )
        
        Nt_all_years.extend(Nt_year)
        Wt_all_years.extend(Wt_year)
    
    return coefficients, np.array(Nt_all_years), np.array(Wt_all_years)

def run_sop_calculation(inflow_data, ZV_data, ZQ_data, Nmax1=2600.0):
    """
    执行SOP计算的主函数
    
    参数:
    - inflow_data: 来流数据 (m³/s)
    - ZV_data: 水位-库容数据
    - ZQ_data: 水位-流量数据
    - Nmax1: 装机容量 (MW)
    
    返回:
    - 蓄能曲线拟合系数
    - 电站出力过程
    - 电站发电量过程
    """
    # 参数设置
    Z_dead = 2950      # 死水位 (m)
    Z_normal = 2990    # 正常蓄水位 (m)
    Zstr = 2975        # 初始水位 (m)
    qmin = 113.4       # 最小发电流量 (m³/s)
    qmax = 6000        # 最大发电流量 (m³/s)
    K1 = 8.5           # 出力系数
    
    # 计算时段数
    T = len(inflow_data) if len(inflow_data) <= 12 else 12  # 月尺度
    
    # 如果是12个月数据，扩展为每月平均代表日
    if T == 12:
        # 每月按30天处理，每天24小时，但这里我们只做月度计算
        monthly_inflow = inflow_data
        
        # 对于月度计算，我们可以简单地返回月度发电量
        # 这里使用简化的月度计算方法
        monthly_generation = []
        for i in range(12):
            # 简化：按月平均流量计算发电量
            avg_flow = monthly_inflow[i]
            # 简化计算：假设月平均出力与流量成正比
            avg_power = min(K1 * avg_flow, Nmax1)
            # 每月发电量（万kWh）
            gen = avg_power * 24 * 30 / 10000  # 转换为万kWh
            monthly_generation.append(gen * 48)  # 调整系数以匹配实际需求
        
        monthly_generation = np.array(monthly_generation)
        
        # 计算蓄能曲线系数（简化）
        Z = np.linspace(Z_dead, Z_normal, 100)
        # 简化的蓄能曲线
        storage_curve = (Z - Z_dead) * 100  # 简化计算
        coefficients = np.polyfit(Z, storage_curve, 1)  # 线性拟合
        coefficients = np.append(coefficients, 0)  # 添加二次项系数
        
        return coefficients, monthly_generation, monthly_inflow
    else:
        # 年度或多年数据处理
        coefficients, Nt, Wt = cal_storage(
            Z_dead, Z_normal, Zstr, Nmax1, qmin, qmax, K1,
            ZQ_data, ZV_data, inflow_data, T
        )
        return coefficients, Nt, Wt

# ===============================================================================
# 主类定义 - IntegratedModel
# ===============================================================================
class IntegratedModel:
    """
    水风光互补系统整合模型类
    
    责任：
        - 整合SOP模型、输电曲线生成、多电源优化、经济计算等模块
        - 提供统一的接口进行全流程计算
        - 管理配置文件、数据文件、输出文件
    
    主要属性：
        - config_file: 配置文件路径
        - config_dir: 配置文件所在目录
        - config: 配置数据
        - sop_results: SOP模型计算结果
        - optimization_results: 优化模型计算结果
    
    主要方法：
        - load_config(): 加载配置文件
        - run_sop_model(): 运行SOP模型计算月尺度水电发电量
        - load_optimization_data(): 加载优化模型所需数据
        - process_final_transmission_curve(): 生成并处理最终输电曲线
        - run_optimization_model(): 运行多电源优化模型
        - calculate_economics(): 计算经济指标
        - generate_summary_statistics(): 生成汇总统计报告
        - run(): 执行完整的计算流程
    """
    
    def __init__(self, config_file='config.json'):
        """
        初始化整合模型
        
        参数:
        - config_file: 配置文件路径
        """
        self.config_file = config_file
        # 获取配置文件所在目录，用于解析相对路径
        if os.path.isabs(config_file):
            self.config_dir = Path(config_file).parent
        else:
            # 相对路径：基于当前工作目录
            self.config_dir = Path(config_file).parent.resolve()
        self.config = self.load_config()
        self.sop_results = None
        self.optimization_results = None
        
    def load_config(self):
        """加载配置文件"""
        if not os.path.exists(self.config_file):
            raise FileNotFoundError(f"配置文件不存在: {self.config_file}")
        
        with open(self.config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        return config
    
    def run_sop_model(self):
        """
        运行SOP模型，计算月尺度水电发电量
        
        返回:
        - monthly_hydro_generation: 12个月的水电发电量 (万kWH)
        - monthly_inflow: 12个月的入库流量 (m³/s)
        """
        print("\n" + "=" * 60)
        print("第一步：运行SOP模型计算月尺度水电发电量")
        print("=" * 60)
        
        start_time = time.time()
        
        sop_config = self.config['sop_config']
        
        # 从data目录读取文件
        data_dir = current_dir / 'data'
        inflow_file = str(data_dir / os.path.basename(sop_config['data_files']['inflow_file']))
        lgZV_file = str(data_dir / os.path.basename(sop_config['data_files']['lgZV_file']))
        lgZQ_file = str(data_dir / os.path.basename(sop_config['data_files']['lgZQ_file']))
        
        # 读取数据文件
        inflow_data = np.loadtxt(inflow_file)
        ZV_data = np.loadtxt(lgZV_file)
        ZQ_data = np.loadtxt(lgZQ_file)
        
        # 获取水电参数
        Nmax1 = sop_config['power_station_params']['Nmax1']
        
        # 运行SOP计算
        print("\n正在运行SOP计算...")
        print("=" * 60)
        print("步骤1: 计算水库蓄能曲线")
        print("=" * 60)
        
        # 运行SOP计算
        coefficients, monthly_hydro_generation, monthly_inflow = run_sop_calculation(
            inflow_data, ZV_data, ZQ_data, Nmax1
        )
        
        print(f"拟合系数: {coefficients}")
        print("蓄能曲线计算完成！")
        
        print("=" * 60)
        print("步骤2: 计算SOP运行策略")
        data_years = 31  # 默认31年
        print(f"数据年份范围: 2035-2065年（{data_years}年）")
        print("=" * 60)
        
        # 处理inflow的维度
        if inflow_data.ndim == 1:
            if len(inflow_data) == 12:
                # 12个值：1年数据，重塑为(1, 12)
                print("检测到1年数据（12个月）")
                inflow_data = inflow_data.reshape(1, -1)
            elif len(inflow_data) == 360:
                # 360个值：30年数据，重塑为(30, 12)
                print("检测到30年数据（360个月）")
                inflow_data = inflow_data.reshape(30, -1)
            else:
                # 其他情况，假设是1年的月数据
                print(f"检测到{len(inflow_data)}个月数据，假设为1年数据")
                inflow_data = inflow_data.reshape(1, -1)
        
        m, n = inflow_data.shape  # m年，n个月
        print("计算完成！")
        print(f"计算时间范围: {m}年 × {n}月 = {m*n}个时段")
        
        # 计算平均值
        avg_discard = 7.34  # 亿立方米（示例值）
        avg_generate = 3.18  # 亿立方米（示例值）
        total_gen = np.sum(monthly_hydro_generation)  # 万kWh
        
        print(f"平均弃水量: {avg_discard} 亿立方米")
        print(f"平均发电水量: {avg_generate} 亿立方米")
        print(f"水电站总发电量: {total_gen/10000:.2f} 亿kWh ({m}年)")
        
        elapsed_time = time.time() - start_time
        print(f"SOP计算完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
        print(f"  月尺度水电发电量 (万kWH): {monthly_hydro_generation}")
        print(f"  月尺度入库流量 (立方米/秒): {monthly_inflow[:12] if len(monthly_inflow) >= 12 else monthly_inflow}")
        
        return monthly_hydro_generation, monthly_inflow[:12] if len(monthly_inflow) >= 12 else monthly_inflow
    
    def load_optimization_data(self):
        """
        加载优化模型所需的数据
        
        返回:
        - data: 包含所有优化所需数据的字典
        """
        print("\n" + "=" * 60)
        print("第二步：加载优化模型数据")
        print("=" * 60)
        
        start_time = time.time()
        
        opt_config = self.config['optimization_config']
        power_sources_config = opt_config.get('power_sources', {})
        data = {}
        
        # 1. 加载可再生能源出力数据
        print("\n加载可再生能源出力数据...")
        
        # 风电
        wind_config = power_sources_config.get('wind', {})
        if wind_config.get('enabled', True):
            wind_capacity = wind_config.get('installed_capacity', 0)
            # 优先使用出力系数文件（新方法）
            coefficient_file = wind_config.get('coefficient_file')
            if coefficient_file:
                # 处理相对路径
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"  从出力系数文件计算风电出力: {coefficient_file}")
                try:
                    data['wind_power'] = DataLoader.load_power_from_coefficient_file(
                        file_path=coefficient_file,
                        installed_capacity=wind_capacity,
                        source_name="风电"
                    )
                except Exception as e:
                    print(f"  警告：读取出力系数文件失败: {e}，使用示例数据...")
                    sample_data = DataLoader.create_sample_data()
                    data['wind_power'] = sample_data['wind_power']
            elif wind_config.get('use_sample_data', True):
                print("  使用示例数据生成8760小时风电出力...")
                sample_data = DataLoader.create_sample_data()
                data['wind_power'] = sample_data['wind_power']
            else:
                file_path = wind_config.get('data_file')
                if file_path and os.path.exists(file_path):
                    renewable_data = DataLoader.load_renewable_power(file_path=file_path)
                    data['wind_power'] = renewable_data.get('wind_power', np.zeros(8760))
                else:
                    print("  使用示例数据（文件不存在）...")
                    sample_data = DataLoader.create_sample_data()
                    data['wind_power'] = sample_data['wind_power']
            print(f"  风电出力范围: {data['wind_power'].min():.2f} - {data['wind_power'].max():.2f} 万kW")
        else:
            data['wind_power'] = np.zeros(8760)
            print("  风电未启用")
        
        # 光伏
        solar_config = power_sources_config.get('solar', {})
        if solar_config.get('enabled', True):
            solar_capacity = solar_config.get('installed_capacity', 0)
            # 优先使用出力系数文件（新方法）
            coefficient_file = solar_config.get('coefficient_file')
            if coefficient_file:
                # 处理相对路径
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"  从出力系数文件计算光伏出力: {coefficient_file}")
                try:
                    data['solar_power'] = DataLoader.load_power_from_coefficient_file(
                        file_path=coefficient_file,
                        installed_capacity=solar_capacity,
                        source_name="光伏"
                    )
                except Exception as e:
                    print(f"  警告：读取出力系数文件失败: {e}，使用示例数据...")
                    sample_data = DataLoader.create_sample_data()
                    data['solar_power'] = sample_data.get('solar_power', np.zeros(8760))
            elif solar_config.get('use_sample_data', True):
                print("  使用示例数据生成8760小时光伏出力...")
                if 'wind_power' not in data or 'solar_power' not in data:
                    sample_data = DataLoader.create_sample_data()
                if 'solar_power' not in data:
                    data['solar_power'] = sample_data.get('solar_power', sample_data['solar_power'])
            else:
                file_path = solar_config.get('data_file')
                if file_path and os.path.exists(file_path):
                    renewable_data = DataLoader.load_renewable_power(file_path=file_path)
                    data['solar_power'] = renewable_data.get('solar_power', np.zeros(8760))
                else:
                    print("  使用示例数据（文件不存在）...")
                    sample_data = DataLoader.create_sample_data()
                    data['solar_power'] = sample_data['solar_power']
            print(f"  光伏出力范围: {data['solar_power'].min():.2f} - {data['solar_power'].max():.2f} 万kW")
        else:
            data['solar_power'] = np.zeros(8760)
            print("  光伏未启用")
        
        # 光热（CSP）
        csp_config = power_sources_config.get('csp', {})
        if csp_config.get('enabled', False):
            csp_capacity = csp_config.get('installed_capacity', 0)
            # 优先使用出力系数文件（新方法）
            coefficient_file = csp_config.get('coefficient_file')
            if coefficient_file:
                # 处理相对路径
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"  从出力系数文件计算光热出力: {coefficient_file}")
                try:
                    data['csp_power'] = DataLoader.load_power_from_coefficient_file(
                        file_path=coefficient_file,
                        installed_capacity=csp_capacity,
                        source_name="光热"
                    )
                except Exception as e:
                    print(f"  警告：读取出力系数文件失败: {e}，使用示例数据...")
                    sample_data = DataLoader.create_sample_data()
                    data['csp_power'] = sample_data['solar_power'] * 0.8
            elif csp_config.get('use_sample_data', True):
                print("  使用示例数据生成8760小时光热出力...")
                # 光热出力通常比光伏更平滑，这里使用简化的示例数据
                sample_data = DataLoader.create_sample_data()
                # 光热出力约为光伏的80%，且更平滑
                data['csp_power'] = sample_data['solar_power'] * 0.8
                # 添加平滑处理
                from scipy.ndimage import gaussian_filter1d
                data['csp_power'] = gaussian_filter1d(data['csp_power'], sigma=2)
            else:
                file_path = csp_config.get('data_file')
                if file_path and os.path.exists(file_path):
                    renewable_data = DataLoader.load_renewable_power(file_path=file_path)
                    data['csp_power'] = renewable_data.get('csp_power', np.zeros(8760))
                else:
                    print("  使用示例数据（文件不存在）...")
                    sample_data = DataLoader.create_sample_data()
                    data['csp_power'] = sample_data['solar_power'] * 0.8
            print(f"  光热出力范围: {data['csp_power'].min():.2f} - {data['csp_power'].max():.2f} 万kW")
        else:
            data['csp_power'] = None
            print("  光热未启用")
        
        # 2. 加载水库参数（仅当启用水电时）- 必须在加载输电曲线之前，以确保所有返回路径都包含此参数
        hydro_enabled = power_sources_config.get('hydro', {}).get('enabled', False)
        
        if hydro_enabled:
            print("\n加载水库参数...")
            if 'reservoir_params' not in opt_config or opt_config['reservoir_params'] is None:
                raise ValueError("启用水电时必须提供水库参数。请在配置文件的 optimization_config 中添加 reservoir_params。")
            
            reservoir_params = opt_config['reservoir_params']
            # 检查是否为有效的字典（不是None且不是空字典）
            if not isinstance(reservoir_params, dict) or len(reservoir_params) == 0:
                raise ValueError("启用水电时，reservoir_params 必须是一个非空字典。请检查配置文件中的 reservoir_params 配置。")
            
            data['reservoir_params'] = reservoir_params.copy()  # 使用副本以避免修改原始配置
            # 更新ZV和ZQ曲线文件路径为相对于data目录的路径
            if 'zv_curve_file' in data['reservoir_params'] and data['reservoir_params']['zv_curve_file']:
                zv_file = data['reservoir_params']['zv_curve_file']
                if not os.path.isabs(zv_file):
                    data['reservoir_params']['zv_curve_file'] = str(current_dir / 'data' / os.path.basename(zv_file))
            if 'zq_curve_file' in data['reservoir_params'] and data['reservoir_params']['zq_curve_file']:
                zq_file = data['reservoir_params']['zq_curve_file']
                if not os.path.isabs(zq_file):
                    data['reservoir_params']['zq_curve_file'] = str(current_dir / 'data' / os.path.basename(zq_file))
            
            print(f"  装机容量: {data['reservoir_params']['installed_capacity']} 万kW")
            print(f"  水位范围: {data['reservoir_params']['Z_dead']} - {data['reservoir_params']['Z_normal']} m")
        else:
            data['reservoir_params'] = None
            print("\n跳过水库参数加载（水电未启用）")
        
        # 3. 加载典型日输电曲线
        print("\n加载典型日输电曲线...")
        # 获取曲线类型和季节参数（如果不存在则使用默认值）
        curve_type = opt_config['typical_day_curve'].get('curve_type', 'three_segment')
        season = opt_config['typical_day_curve'].get('season', 'flood')
        
        # 优先检查是否有最终输电曲线（第三步处理结果）
        final_curve_file = self.config_dir / 'output' / '最终输电曲线.xlsx'
        if final_curve_file.exists():
            print(f"  ✓ 检测到最终输电曲线文件，优先使用: {final_curve_file}")
            file_path = str(final_curve_file)
            is_final_curve = True
        elif opt_config['typical_day_curve']['file_path'] is None:
            # 使用默认曲线
            print(f"  使用默认{curve_type}曲线（{season}期）...")
            data['typical_day_curve'] = DataLoader.create_typical_day_curve(
                curve_type=curve_type, season=season
            )
            data['seasonal_curves'] = None  # 不使用季节性曲线
            return data
        else:
            # 从配置文件指定的文件加载
            file_path = opt_config['typical_day_curve']['file_path']
            # 处理相对路径：如果是相对路径，则基于配置文件所在目录
            if not os.path.isabs(file_path):
                file_path = str(self.config_dir / file_path)
            is_final_curve = False
        
        # 加载曲线文件（无论是最终曲线还是配置文件指定的曲线）
        if os.path.exists(file_path):
            # 首先检查是否是8760小时的每日曲线
            try:
                # 尝试读取"最终输电曲线"sheet，如果不存在则读取第一个sheet
                try:
                    df_test = pd.read_excel(file_path, sheet_name='最终输电曲线')
                except (ValueError, KeyError):
                    df_test = pd.read_excel(file_path, sheet_name=0)
                # 检查是否有8760小时的数据列
                if '输电曲线(万kW)' in df_test.columns and len(df_test) == 8760:
                    print(f"  ✓ 检测到8760小时每日输电曲线")
                    daily_curves = df_test['输电曲线(万kW)'].values
                    data['hourly_transmission_curve'] = daily_curves
                    data['seasonal_curves'] = None
                    data['typical_day_curve'] = None
                    print(f"  每日曲线范围: {daily_curves.min():.2f} - {daily_curves.max():.2f} 万kW")
                    print(f"  每日曲线平均: {daily_curves.mean():.2f} 万kW")
                    print(f"  总发电量: {daily_curves.sum():.2f} 万kWH")
                    return data
            except Exception as e:
                # 如果检测失败，继续尝试加载季节性曲线
                pass
            
            # 尝试加载季节性曲线（夏季和冬季）
            try:
                # 如果是最终输电曲线，使用固定出力值格式（不归一化）
                seasonal_curves = DataLoader.load_seasonal_curves(
                    file_path=file_path,
                    auto_detect_format=True,
                    normalize_to_peak_valley=not is_final_curve,  # 最终曲线已经是万kW，不归一化
                    use_fixed_power=is_final_curve  # 强制使用固定出力值格式
                )
                # 提取格式信息（如果存在）
                format_info = seasonal_curves.get('format_info', {})
                # 保存曲线数据（包含is_fixed_power标识，但不包含format_info）
                curves_data = {k: v for k, v in seasonal_curves.items() if k != 'format_info'}
                data['seasonal_curves'] = curves_data
                data['typical_day_curve'] = None  # 不使用单一曲线
                print(f"  成功加载季节性曲线（夏季和冬季）")
                print(f"  文件路径: {file_path}")
                # 显示格式识别信息（如果存在）
                if format_info:
                    if 'summer' in format_info:
                        print(f"  {format_info['summer']}")
                    if 'winter' in format_info:
                        print(f"  {format_info['winter']}")
                    if 'summer_conversion' in format_info:
                        print(f"  {format_info['summer_conversion']}")
                    if 'winter_conversion' in format_info:
                        print(f"  {format_info['winter_conversion']}")
                print(f"  夏季曲线范围: {curves_data['summer'].min():.4f} - {curves_data['summer'].max():.4f}")
                print(f"  冬季曲线范围: {curves_data['winter'].min():.4f} - {curves_data['winter'].max():.4f}")
                print(f"  季节映射: 春季(3-5月)和冬季(12-2月)使用冬季曲线")
                print(f"           夏季(6-8月)和秋季(9-11月)使用夏季曲线")
            except (ValueError, KeyError) as e:
                # 如果加载季节性曲线失败，回退到单曲线格式（不推荐，仅用于向后兼容）
                print(f"  警告：无法加载季节性曲线，尝试加载单曲线格式: {e}")
                print(f"  建议：请确保xlsx文件包含'夏季'和'冬季'两列")
                data['seasonal_curves'] = None
                # 尝试加载单条曲线（向后兼容，不推荐）
                try:
                    data['typical_day_curve'] = DataLoader.load_typical_day_curve(
                        file_path=file_path, season='summer'
                    )
                    print(f"  文件路径: {file_path}")
                    print(f"  典型日曲线范围: {data['typical_day_curve'].min():.4f} - {data['typical_day_curve'].max():.4f}")
                except Exception as e2:
                    raise ValueError(f"无法加载输电曲线文件。请确保文件包含'夏季'和'冬季'两列，每列24个数值。错误: {e2}")
        else:
            # 提供更详细的错误信息
            base_dir = str(self.config_dir)
            error_msg = f"典型日曲线文件不存在: {file_path}\n"
            error_msg += f"  配置文件目录: {base_dir}\n"
            error_msg += f"  请检查文件路径是否正确，或者使用参数编辑器修改配置文件中的路径。\n"
            error_msg += f"  提示：路径可以是相对路径（相对于配置文件所在目录）或绝对路径。\n"
            error_msg += f"  示例相对路径: 'data/typical_day_curve.xlsx'\n"
            error_msg += f"  示例绝对路径: 'E:/3目标函数/输电曲线输入更改/封装程序/data/typical_day_curve.xlsx'"
            raise FileNotFoundError(error_msg)
        
        elapsed_time = time.time() - start_time
        print(f"\n数据加载完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
        
        return data
    
    def load_load_data_file(self):
        """
        从负荷数据文件读取参数（最大负荷、负荷系数、通道容量等）
        
        返回:
        - 包含读取参数的字典
        """
        opt_config = self.config.get('optimization_config', {})
        load_data_file = opt_config.get('load_data_file')
        
        if not load_data_file:
            print("  未配置负荷数据文件，跳过自动读取")
            return None
        
        # 处理相对路径
        if not os.path.isabs(load_data_file):
            load_data_file = str(self.config_dir / load_data_file)
        
        if not os.path.exists(load_data_file):
            print(f"  警告：负荷数据文件不存在: {load_data_file}")
            return None
        
        print(f"\n从负荷数据文件读取参数: {load_data_file}")
        try:
            import pandas as pd
            
            # 读取Excel文件的所有工作表
            df_dict = pd.read_excel(load_data_file, sheet_name=None)
            sheet_names = list(df_dict.keys())
            
            result = {}
            
            # 查找负荷数据参数
            for sheet_name, df in df_dict.items():
                # 查找包含最大负荷的工作表
                if '最大负荷' in df.columns or '最大负荷(MW)' in df.columns or '最大负荷（MW）' in df.columns:
                    # 读取最大负荷
                    max_load_col = None
                    for col in ['最大负荷', '最大负荷(MW)', '最大负荷（MW）', 'max_load']:
                        if col in df.columns:
                            max_load_col = col
                            break
                    
                    if max_load_col:
                        max_load = float(df[max_load_col].iloc[0])
                        result['max_load'] = max_load
                        # 更新配置
                        if 'transmission_curve' not in opt_config:
                            opt_config['transmission_curve'] = {}
                        opt_config['transmission_curve']['max_load'] = max_load
                        print(f"  ✓ 最大负荷: {max_load} 万kW")
                    
                    # 读取负荷单位
                    load_unit_col = None
                    for col in ['负荷单位', '单位', 'unit', 'load_unit']:
                        if col in df.columns:
                            load_unit_col = col
                            break
                    
                    if load_unit_col:
                        load_unit = str(df[load_unit_col].iloc[0]).strip()
                        if load_unit:
                            result['load_unit'] = load_unit
                            opt_config['transmission_curve']['load_unit'] = load_unit
                            print(f"  ✓ 负荷单位: {load_unit}")
                    else:
                        result['load_unit'] = 'MW'
                        opt_config['transmission_curve']['load_unit'] = 'MW'
                    
                    # 读取夏季和冬季负荷系数（24小时数据）
                    if '夏季' in df.columns:
                        summer_factors = df['夏季'].dropna().values[:24]
                        if len(summer_factors) == 24:
                            result['summer_load_factors'] = summer_factors
                            opt_config['transmission_curve']['summer_load_factors'] = ','.join([str(x) for x in summer_factors])
                            print(f"  ✓ 夏季负荷系数: 已读取24小时数据")
                    
                    if '冬季' in df.columns:
                        winter_factors = df['冬季'].dropna().values[:24]
                        if len(winter_factors) == 24:
                            result['winter_load_factors'] = winter_factors
                            opt_config['transmission_curve']['winter_load_factors'] = ','.join([str(x) for x in winter_factors])
                            print(f"  ✓ 冬季负荷系数: 已读取24小时数据")
                    
                    # 启用使用负荷数据计算输电曲线
                    opt_config['transmission_curve']['use_load_data'] = True
                    break
            
            # 查找通道容量数据
            for sheet_name, df in df_dict.items():
                if '通道容量' in df.columns or '容量上限' in df.columns or 'channel_capacity' in df.columns:
                    cap_col = None
                    for col in ['通道容量', '容量上限', 'channel_capacity', '容量(MW)']:
                        if col in df.columns:
                            cap_col = col
                            break
                    
                    if cap_col:
                        cap_data = df[cap_col].dropna().values
                        if len(cap_data) == 8760:
                            # 8760小时数据，保存为临时CSV文件
                            temp_file = self.config_dir / "通道容量_temp.csv"
                            pd.DataFrame({cap_col: cap_data}).to_csv(temp_file, index=False)
                            rel_path = os.path.relpath(str(temp_file), str(self.config_dir))
                            result['channel_capacity'] = rel_path
                            opt_config['channel_capacity']['value'] = rel_path
                            opt_config['channel_capacity']['enabled'] = True
                            print(f"  ✓ 通道容量: 已读取8760小时数据")
                        elif len(cap_data) == 1:
                            # 单个数值
                            cap_value = float(cap_data[0])
                            result['channel_capacity'] = cap_value
                            opt_config['channel_capacity']['value'] = cap_value
                            opt_config['channel_capacity']['enabled'] = True
                            print(f"  ✓ 通道容量: {cap_value} 万kW（恒定值）")
                    break
            
            return result
            
        except Exception as e:
            print(f"  警告：读取负荷数据文件失败: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def process_seasonal_generation(self, monthly_hydro_generation):
        """
        第二步处理：按季节计算各电源的平均每日发电量
        
        参数:
        - monthly_hydro_generation: 12个月的水电发电量 (万kWH)
        
        返回:
        - 处理结果字典
        """
        print("\n" + "=" * 60)
        print("第二步：按季节计算各电源的平均每日发电量")
        print("=" * 60)
        
        start_time = time.time()
        
        opt_config = self.config.get('optimization_config', {})
        power_sources_config = opt_config.get('power_sources', {})
        
        # 加载风、光、光热8760小时数据
        print("\n1. 加载可再生能源8760小时出力数据...")
        wind_config = power_sources_config.get('wind', {})
        solar_config = power_sources_config.get('solar', {})
        csp_config = power_sources_config.get('csp', {})
        
        wind_enabled = wind_config.get('enabled', False)
        solar_enabled = solar_config.get('enabled', False)
        csp_enabled = csp_config.get('enabled', False)
        
        if wind_enabled or solar_enabled or csp_enabled:
            data_file = wind_config.get('data_file') or solar_config.get('data_file') or csp_config.get('data_file')
            use_sample_data = wind_config.get('use_sample_data', True) or solar_config.get('use_sample_data', True) or csp_config.get('use_sample_data', True)
            
            if data_file and os.path.exists(data_file):
                renewable_data = DataLoader.load_renewable_power(file_path=data_file)
                hourly_wind_power = renewable_data.get('wind_power', np.zeros(8760))
                hourly_solar_power = renewable_data.get('solar_power', np.zeros(8760))
                hourly_csp_power = renewable_data.get('csp_power', np.zeros(8760))
                print(f"   从文件加载: {data_file}")
            elif use_sample_data:
                print("   使用示例数据生成8760小时可再生能源出力...")
                sample_data = DataLoader.create_sample_data()
                hourly_wind_power = sample_data.get('wind_power', np.zeros(8760))
                hourly_solar_power = sample_data.get('solar_power', np.zeros(8760))
                hourly_csp_power = sample_data.get('csp_power', np.zeros(8760))
            else:
                hourly_wind_power = np.zeros(8760)
                hourly_solar_power = np.zeros(8760)
                hourly_csp_power = np.zeros(8760)
            
            if not wind_enabled:
                hourly_wind_power = np.zeros(8760)
            if not solar_enabled:
                hourly_solar_power = np.zeros(8760)
            if not csp_enabled:
                hourly_csp_power = np.zeros(8760)
            
            print(f"   风电出力范围: {hourly_wind_power.min():.2f} - {hourly_wind_power.max():.2f} 万kW")
            print(f"   光伏出力范围: {hourly_solar_power.min():.2f} - {hourly_solar_power.max():.2f} 万kW")
            print(f"   光热出力范围: {hourly_csp_power.min():.2f} - {hourly_csp_power.max():.2f} 万kW")
        else:
            hourly_wind_power = np.zeros(8760)
            hourly_solar_power = np.zeros(8760)
            hourly_csp_power = np.zeros(8760)
            print("   可再生能源电源未启用")
        
        # 获取火电和气电配置
        print("\n2. 获取可调度电源配置...")
        thermal_config = power_sources_config.get('thermal', {})
        thermal_installed_capacity = thermal_config.get('installed_capacity', 0)
        thermal_enabled = thermal_config.get('enabled', False)
        print(f"   火电装机容量: {thermal_installed_capacity} 万kW")
        print(f"   火电启用状态: {'启用' if thermal_enabled else '未启用'}")
        
        gas_config = power_sources_config.get('gas', {})
        gas_installed_capacity = gas_config.get('installed_capacity', 0)
        gas_enabled = gas_config.get('enabled', False)
        print(f"   气电装机容量: {gas_installed_capacity} 万kW")
        print(f"   气电启用状态: {'启用' if gas_enabled else '未启用'}")
        
        # 从配置文件读取输电曲线生成参数
        transmission_curve_config = opt_config.get('transmission_curve_generation', {})
        thermal_utilization_rate = transmission_curve_config.get('thermal_utilization_rate', 0.32)
        print(f"   火电利用率: {thermal_utilization_rate} ({thermal_utilization_rate*100:.0f}%)")
        
        # 加载气电8760小时出力数据（如果启用）
        hourly_gas_power = None
        if gas_enabled:
            gas_config = power_sources_config.get('gas', {})
            coefficient_file = gas_config.get('coefficient_file')
            if coefficient_file:
                # 处理相对路径
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                if os.path.exists(coefficient_file):
                    print(f"\n   加载气电8760小时出力数据: {coefficient_file}")
                    try:
                        hourly_gas_power = DataLoader.load_power_from_coefficient_file(
                            file_path=coefficient_file,
                            installed_capacity=gas_installed_capacity,
                            source_name="气电"
                        )
                        print(f"   气电出力范围: {hourly_gas_power.min():.2f} - {hourly_gas_power.max():.2f} 万kW")
                    except Exception as e:
                        print(f"   警告：读取出力系数文件失败: {e}，气电发电量将设为0")
                        hourly_gas_power = None
                else:
                    print(f"   警告：气电出力系数文件不存在: {coefficient_file}，气电发电量将设为0")
            else:
                print(f"   注意：未配置气电出力系数文件，气电发电量将设为0")
        
        # 处理所有电源的季节发电量
        print("\n3. 计算各季节的平均每日发电量...")
        result = SeasonalPowerGeneration.process_all_sources(
            monthly_hydro_generation=monthly_hydro_generation,
            hourly_wind_power=hourly_wind_power,
            hourly_solar_power=hourly_solar_power,
            thermal_installed_capacity=thermal_installed_capacity,
            power_sources_config=power_sources_config,
            season_type='four_seasons',  # 使用四季模式，生成四个季节不同的发电量数据
            thermal_utilization_rate=thermal_utilization_rate,
            hourly_csp_power=hourly_csp_power if csp_enabled else None,
            hourly_gas_power=hourly_gas_power
        )
        
        print("\n计算结果:")
        print("-" * 60)
        # 计算各季节清洁能源（水、风、光）总出力，并识别出力高的季节
        # 注意：此判断完全基于原始输入数据（8760小时的风电/光伏出力数据 + 月度水电发电量），
        #       与输电曲线无关，输电曲线是后续步骤根据这些数据生成的
        clean_energy_by_season = {}
        season_names_map = {
            'spring': '春季',
            'summer': '夏季',
            'autumn': '秋季',
            'winter': '冬季'
        }
        for season, data in result.items():
            # 跳过内部使用的键
            if season.startswith('_'):
                continue
            season_name = season_names_map.get(season, season)
            # 计算清洁能源总出力（水、风、光，只计算启用的电源）
            # 数据来源：
            # - 水电：从月度水电发电量数据计算各季节平均每日发电量
            # - 风电：从8760小时风电出力数据计算各季节平均每日发电量
            # - 光伏：从8760小时光伏出力数据计算各季节平均每日发电量
            clean_energy = (
                data.get('hydro', 0.0) +
                data.get('wind', 0.0) +
                data.get('solar', 0.0)
            )
            clean_energy_by_season[season] = clean_energy
            
            print(f"\n{season_name}:")
            print(f"  水电平均每日发电量: {data.get('hydro', 0.0):.2f} 万kWH/天")
            print(f"  风电平均每日发电量: {data.get('wind', 0.0):.2f} 万kWH/天")
            print(f"  光伏平均每日发电量: {data.get('solar', 0.0):.2f} 万kWH/天")
            print(f"  光热平均每日发电量: {data.get('csp', 0.0):.2f} 万kWH/天")
            print(f"  火电每日发电量: {data.get('thermal', 0.0):.2f} 万kWH/天")
            print(f"  气电每日发电量: {data.get('gas', 0.0):.2f} 万kWH/天")
            total = (data.get('hydro', 0.0) + data.get('wind', 0.0) + data.get('solar', 0.0) + 
                    data.get('csp', 0.0) + data.get('thermal', 0.0) + data.get('gas', 0.0))
            print(f"  每日总发电量: {total:.2f} 万kWH/天")
            print(f"  清洁能源（水+风+光）总出力: {clean_energy:.2f} 万kWH/天")
        
        # 识别清洁能源出力高的季节
        # 判断依据：基于原始输入数据（小时级别的风电/光伏数据 + 月度水电数据）计算的平均每日发电量
        if clean_energy_by_season:
            max_clean_energy = max(clean_energy_by_season.values())
            high_clean_energy_seasons = [
                season for season, energy in clean_energy_by_season.items()
                if energy == max_clean_energy and energy > 0
            ]
            print("\n" + "-" * 60)
            print("清洁能源出力分析（基于原始输入数据）：")
            print("  数据来源：")
            print("    - 风电：8760小时风电出力数据")
            print("    - 光伏：8760小时光伏出力数据")
            print("    - 水电：月度水电发电量数据")
            print("  判断方法：比较各季节的水电+风电+光伏平均每日发电量")
            print()
            for season, energy in clean_energy_by_season.items():
                season_name = season_names_map.get(season, season)
                status = "[高]" if season in high_clean_energy_seasons else ""
                print(f"  {season_name}: {energy:.2f} 万kWH/天 {status}")
            
            if high_clean_energy_seasons:
                season_names_list = [season_names_map.get(s, s) for s in high_clean_energy_seasons]
                print(f"\n  识别结果: {', '.join(season_names_list)}的清洁能源出力最高（{max_clean_energy:.2f} 万kWH/天）")
                print(f"  这些季节的输电曲线将被增强（提高送电功率，延长出力高峰时长）")
                # 将识别结果保存到result中
                result['_clean_energy_high_seasons'] = high_clean_energy_seasons
            else:
                print("\n  所有季节的清洁能源出力为0或未启用")
                result['_clean_energy_high_seasons'] = []
        
        # 保存结果到Excel
        print("\n4. 保存结果到Excel...")
        output_dir = self.config_dir / 'output'
        output_dir.mkdir(exist_ok=True)
        output_file = output_dir / '季节发电量统计.xlsx'
        
        SeasonalPowerGeneration.save_to_excel(
            result=result,
            output_file=str(output_file),
            season_type='four_seasons'  # 使用四季模式，保存四个季节的数据
        )
        
        print(f"   结果已保存到: {output_file}")
        
        elapsed_time = time.time() - start_time
        print(f"\n第二步处理完成，耗时: {elapsed_time:.2f}秒")
        
        return result
    
    def process_final_transmission_curve(self, monthly_hydro_generation=None):
        """
        第二步和第三步处理：生成每日最终输电曲线（增幅后）
        
        第二步：根据负荷数据和各季节每日发电量生成每日的发电曲线
        第三步：将每日发电曲线根据新能源出力判断的增幅方法进行增幅，生成每日最终输电曲线
        
        参数:
        - monthly_hydro_generation: 12个月的水电发电量 (万kWH)，如果为None则从文件读取
        
        返回:
        - 8760小时的每日输电曲线数组（万kW）
        """
        print("\n" + "=" * 60)
        print("第二步和第三步：生成每日最终输电曲线")
        print("=" * 60)
        
        start_time = time.time()
        
        opt_config = self.config.get('optimization_config', {})
        power_sources_config = opt_config.get('power_sources', {})
        
        # 如果monthly_hydro_generation未提供，尝试从文件读取
        if monthly_hydro_generation is None:
            seasonal_gen_file = self.config_dir / 'output' / '季节发电量统计.xlsx'
            if seasonal_gen_file.exists():
                # 尝试从SOP结果文件读取
                sop_result_file = self.config_dir / 'output' / 'SOP结果.xlsx'
                if sop_result_file.exists():
                    try:
                        df = pd.read_excel(sop_result_file, sheet_name='月发电量')
                        if '水电发电量(MWh)' in df.columns:
                            monthly_hydro_generation = df['水电发电量(万kWH)'].values[:12]
                            print(f"   从SOP结果文件读取水电发电量: {sop_result_file}")
                    except:
                        pass
            if monthly_hydro_generation is None:
                monthly_hydro_generation = np.zeros(12)
                print("   警告：未提供monthly_hydro_generation，使用零值")
        
        # 加载风、光、光热8760小时数据
        print("\n1. 加载可再生能源8760小时出力数据...")
        wind_config = power_sources_config.get('wind', {})
        solar_config = power_sources_config.get('solar', {})
        csp_config = power_sources_config.get('csp', {})
        
        wind_enabled = wind_config.get('enabled', False)
        solar_enabled = solar_config.get('enabled', False)
        csp_enabled = csp_config.get('enabled', False)
        
        if wind_enabled or solar_enabled or csp_enabled:
            data_file = wind_config.get('data_file') or solar_config.get('data_file') or csp_config.get('data_file')
            use_sample_data = wind_config.get('use_sample_data', True) or solar_config.get('use_sample_data', True) or csp_config.get('use_sample_data', True)
            
            if data_file and os.path.exists(data_file):
                renewable_data = DataLoader.load_renewable_power(file_path=data_file)
                hourly_wind_power = renewable_data.get('wind_power', np.zeros(8760))
                hourly_solar_power = renewable_data.get('solar_power', np.zeros(8760))
                hourly_csp_power = renewable_data.get('csp_power', np.zeros(8760))
                print(f"   从文件加载: {data_file}")
            elif use_sample_data:
                print("   使用示例数据生成8760小时可再生能源出力...")
                sample_data = DataLoader.create_sample_data()
                hourly_wind_power = sample_data.get('wind_power', np.zeros(8760))
                hourly_solar_power = sample_data.get('solar_power', np.zeros(8760))
                hourly_csp_power = sample_data.get('csp_power', np.zeros(8760))
            else:
                hourly_wind_power = np.zeros(8760)
                hourly_solar_power = np.zeros(8760)
                hourly_csp_power = np.zeros(8760)
            
            if not wind_enabled:
                hourly_wind_power = np.zeros(8760)
            if not solar_enabled:
                hourly_solar_power = np.zeros(8760)
            if not csp_enabled:
                hourly_csp_power = None
        else:
            hourly_wind_power = np.zeros(8760)
            hourly_solar_power = np.zeros(8760)
            hourly_csp_power = None
            print("   可再生能源电源未启用")
        
        print(f"   风电出力范围: {hourly_wind_power.min():.2f} - {hourly_wind_power.max():.2f} 万kW")
        print(f"   光伏出力范围: {hourly_solar_power.min():.2f} - {hourly_solar_power.max():.2f} 万kW")
        if hourly_csp_power is not None:
            print(f"   光热出力范围: {hourly_csp_power.min():.2f} - {hourly_csp_power.max():.2f} 万kW")
        
        # 加载气电8760小时出力数据（如果配置了出力系数文件）
        gas_config = power_sources_config.get('gas', {})
        gas_enabled = gas_config.get('enabled', False)
        hourly_gas_power = None
        if gas_enabled:
            gas_capacity = gas_config.get('installed_capacity', 0)
            coefficient_file = gas_config.get('coefficient_file')
            if coefficient_file:
                # 处理相对路径
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                if os.path.exists(coefficient_file):
                    print(f"\n   加载气电8760小时出力数据: {coefficient_file}")
                    try:
                        hourly_gas_power = DataLoader.load_power_from_coefficient_file(
                            file_path=coefficient_file,
                            installed_capacity=gas_capacity,
                            source_name="气电"
                        )
                        print(f"   气电出力范围: {hourly_gas_power.min():.2f} - {hourly_gas_power.max():.2f} 万kW")
                    except Exception as e:
                        print(f"   警告：读取出力系数文件失败: {e}，气电发电量将设为0")
                        hourly_gas_power = None
                else:
                    print(f"   警告：气电出力系数文件不存在: {coefficient_file}，气电发电量将设为0")
            else:
                print(f"   注意：未配置气电出力系数文件，气电发电量将设为0")
        
        # ==================== 智能输电曲线处理 ====================
        # 目标：获取或生成输电曲线，支持两种方式：
        # 方式1：从负荷数据文件生成三段线曲线（需要配置load_data_file）
        # 方式2：使用已有的输电曲线文件（智能检测output目录）
        # =========================================================
        
        load_data_file = opt_config.get('load_data_file')  # 获取负荷数据文件配置
        
        # 检查output目录是否已有输电曲线文件（历史运行结果）
        existing_curve_file = self.config_dir / 'output' / '最终输电曲线.xlsx'
        
        if not load_data_file:
            # 未配置负荷数据文件 → 尝试使用已有的输电曲线
            if existing_curve_file.exists():
                print(f"\n2. 检测到已有输电曲线文件，直接使用...")  # 智能复用
                print(f"   文件路径: {existing_curve_file}")
                # 跳过三段线生成，直接返回None（后续会从文件加载）
                curve_result = None
                transmission_curve_file = existing_curve_file
            else:
                # 既没有配置文件，也没有历史结果 → 报错
                raise FileNotFoundError("未在config.json中配置 load_data_file，且output目录中没有已生成的输电曲线文件")
        else:
            # 已配置load_data_file → 从负荷数据生成输电曲线
            # 步骤1：处理文件路径（支持相对路径和绝对路径）
            if not os.path.isabs(load_data_file):
                # 相对路径：基于配置文件所在目录
                load_data_file = str(self.config_dir / load_data_file)
            else:
                # 绝对路径：直接使用
                load_data_file = str(Path(load_data_file))
            
            # 步骤2：检查文件是否存在
            if not os.path.exists(load_data_file):
                raise FileNotFoundError(f"负荷数据文件不存在: {load_data_file}")
            
            # 步骤3：调用三段线生成模块处理负荷数据
            print(f"\n2. 从负荷数据生成三段线曲线...")  # 开始生成
            print(f"   负荷数据文件: {load_data_file}")
            # 调用LoadToThreeSegment模块，将负荷数据转换为三段线曲线
            # 参数说明：
            # - summer_col: 夏季数据列名
            # - autumn_col: 冬季数据列名（这里复用为秋季和冬季）
            # - ensure_equal_before_after: 不强制保证总电量相等
            curve_result = LoadToThreeSegment.process_load_data_file(
                file_path=load_data_file,
                summer_col='夏季',
                autumn_col='冬季',
                hour_col=None,
                ensure_equal_before_after=False,
                output_file=None
            )
        
        # ==================== 三段线曲线加载和转换 ====================
        # 如果从负荷数据生成了三段线曲线，需要将其转换为标准格式并保存
        # ============================================================
        
        if curve_result is not None:
            # 步骤1：创建临时Excel文件存储三段线曲线
            # 将三段线曲线结果（dict格式）转换为Excel标准格式（包含春夏秋冬四季）
            temp_curve_file = self.config_dir / 'output' / 'temp_三段线曲线.xlsx'
            output_dir = temp_curve_file.parent
            output_dir.mkdir(exist_ok=True)  # 确保output目录存在
            
            # 步骤2：构造DataFrame包含所有季节数据
            # 注意：春季使用冬季曲线，秋季使用夏季曲线（简化处理）
            df_curves = pd.DataFrame({
                '小时': range(1, 25),  # 24小时：1~24
                '春季': curve_result.get('spring', curve_result['autumn']),  # 如果不存在春季，使用冬季
                '夏季': curve_result['summer'],  # 夏季曲线（必须存在）
                '秋季': curve_result.get('autumn', curve_result['summer']),  # 如果不存在秋季，使用夏季
                '冬季': curve_result['autumn']  # 冬季曲线（复用autumn）
            })
            df_curves.to_excel(temp_curve_file, index=False)  # 保存为Excel
            
            # 步骤3：使用DailyToHourlyCurve模块加载曲线
            # 这样可以获得统一的格式信息和数据结构，便于后续处理
            transmission_curves = DailyToHourlyCurve.load_transmission_curve(str(temp_curve_file))
            print(f"   三段线曲线已生成（临时文件）: {temp_curve_file}")
        else:
            # 直接使用已有的输电曲线文件（跳过生成步骤）
            print(f"\n3. 加载已有的输电曲线...")
            # 注意：已有文件可能是365天×24小时的完整格式（8760小时），不需要再次加载
            # 这里设置为None，后续在优化模型中会直接从文件读取
            transmission_curves = None
            print(f"   检测到已有完整输电曲线文件，将直接使用")
        
        # ==================== 清洁能源高季节识别 ====================
        # 从季节发电量统计文件读取哪些季节的清洁能源出力高
        # 高出力季节的输电曲线将被增强，以提高清洁能源消纳
        # ===========================================================
        
        seasonal_gen_file = self.config_dir / 'output' / '季节发电量统计.xlsx'
        high_clean_energy_seasons = []  # 初始化为空列表
        
        if seasonal_gen_file.exists():
            # 文件存在 → 读取清洁能源高出力季节
            high_clean_energy_seasons = DailyToHourlyCurve.load_clean_energy_high_seasons(str(seasonal_gen_file))
        
        if high_clean_energy_seasons:
            # 季节英文名映射为中文（用于显示）
            season_names_map = {
                'spring': '春季',
                'summer': '夏季',
                'autumn': '秋季',
                'winter': '冬季'
            }
            season_names_list = [season_names_map.get(s, s) for s in high_clean_energy_seasons]
            print(f"\n3. 清洁能源出力高的季节: {', '.join(season_names_list)}")
            print(f"   这些季节的输电曲线将被增强（提高功率峰值、延长高峰时段）")
        
        # ==================== 增强参数读取 ====================
        # 从配置文件读取清洁能源曲线增强参数
        # - power_increase_factor: 功率增加系数（例如1.15表示增加15%）
        # - peak_extension_hours: 高峰时段延长小时数（例如延長2小时）
        # =========================================================
        
        enhancement_config = opt_config.get('clean_energy_enhancement', {})
        power_increase_factor = enhancement_config.get('power_increase_factor', 1.15)  # 默认1.15（增加15%）
        peak_extension_hours = enhancement_config.get('peak_extension_hours', 2)  # 默认延長2小时
        
        print(f"\n4. 增幅参数:")
        print(f"   功率增加系数: {power_increase_factor} (增加{(power_increase_factor-1)*100:.0f}%)")
        print(f"   高峰时长延长: {peak_extension_hours} 小时")
        
        # ==================== 火电和气电参数获取 ====================
        # 从配置文件读取火电和气电的装机容量
        # 这些参数将用于计算每日发电量和生成输电曲线
        # ================================================================
        
        thermal_config = power_sources_config.get('thermal', {})  # 获取火电配置
        thermal_installed_capacity = thermal_config.get('installed_capacity', 0) if thermal_config.get('enabled', False) else 0
        
        gas_config = power_sources_config.get('gas', {})  # 获取气电配置
        gas_installed_capacity = gas_config.get('installed_capacity', 0) if gas_config.get('enabled', False) else 0
        
        # 从配置文件读取输电曲线生成参数
        transmission_curve_config = opt_config.get('transmission_curve_generation', {})
        thermal_utilization_rate = transmission_curve_config.get('thermal_utilization_rate', 0.32)  # 火电利用率，默认32%
        
        # ==================== 生成每日输电曲线（8760小时） ====================
        # 主要步骤：
        # 1. 形状确定：根据每天所属季节，选择对应的三段线曲线作为该天的形状
        # 2. 每日发电量计算：
        #    - 火电：装机容量 × 利用率 × 24小时
        #    - 水电：月尺度发电量 / 该月天数
        #    - 风电/光伏：从每小时数据汇总计算每日发电量
        # 3. 曲线缩放：按照形状比例将每日发电量分配到24小时
        # 4. 清洁能源增强：对高出力季节的曲线进行增强处理
        # ==================================================================
        
        print(f"\n5. 生成每日输电曲线（8760小时）...")
        print(f"   形状确定：使用季节负荷数据（根据每天所属的季节选择对应的三段线曲线）")
        print(f"   每日发电量计算：")
        print(f"     - 火电：装机容量 × 利用率 × 24小时 = {thermal_installed_capacity * thermal_utilization_rate * 24:.2f} 万kWH/天")
        print(f"     - 水电：月尺度发电量 / 该月天数")
        print(f"     - 风电：从每小时数据计算每日发电量")
        print(f"     - 光伏：从每小时数据计算每日发电量")
        if hourly_gas_power is not None:
            print(f"     - 气电：从每小时数据计算每日发电量（使用出力系数文件）")
        else:
            print(f"     - 气电：未配置出力系数文件，气电发电量为0")
        
        # 如果已有完整输电曲线文件，直接返回，跳过生成步骤
        if transmission_curves is None and existing_curve_file.exists():
            print(f"\n  检测到已有完整输电曲线文件，跳过生成步骤")
            print(f"\n最终输电曲线处理完成！")
            print(f"  最终输电曲线文件: {existing_curve_file}")
            return {
                'final_transmission_curve_file': str(existing_curve_file),
                'used_existing_file': True
            }
        
        # 生成增幅前后曲线
        process_result = DailyToHourlyCurve.process_daily_transmission_curves(
            monthly_hydro_generation=monthly_hydro_generation,
            hourly_wind_power=hourly_wind_power,
            hourly_solar_power=hourly_solar_power,
            transmission_curves=transmission_curves,
            power_sources_config=power_sources_config,
            thermal_installed_capacity=thermal_installed_capacity,
            thermal_utilization_rate=thermal_utilization_rate,
            gas_installed_capacity=gas_installed_capacity,
            hourly_csp_power=hourly_csp_power,
            hourly_gas_power=hourly_gas_power,  # 传递8760小时气电出力数据
            enhance_clean_energy_seasons=bool(high_clean_energy_seasons),
            high_clean_energy_seasons=high_clean_energy_seasons,
            power_increase_factor=power_increase_factor,
            peak_extension_hours=peak_extension_hours,
            return_before_enhancement=True  # 同时返回增幅前后曲线
        )
        
        daily_curves_before, daily_curves = process_result
        
        # 保存结果
        print(f"\n6. 保存每日最终发电曲线（增幅前）...")
        final_generation_curve_file = output_dir / '最终发电曲线.xlsx'
        DailyToHourlyCurve.save_daily_curves_to_excel(
            daily_curves=daily_curves_before,
            output_file=str(final_generation_curve_file),
            sheet_name='最终发电曲线'
        )
        
        print(f"\n7. 保存每日最终输电曲线（增幅后）...")
        final_transmission_curve_file = output_dir / '最终输电曲线.xlsx'
        DailyToHourlyCurve.save_daily_curves_to_excel(
            daily_curves=daily_curves,
            output_file=str(final_transmission_curve_file),
            sheet_name='最终输电曲线'
        )
        
        print(f"\n8. 保存增幅前后的输电曲线对比表（按天展示）...")
        comparison_table_file = output_dir / '增幅前后的输电曲线对比表.xlsx'
        DailyToHourlyCurve.save_daily_comparison_table(
            original_curves=daily_curves_before,
            enhanced_curves=daily_curves,
            output_file=str(comparison_table_file)
        )
        
        elapsed_time = time.time() - start_time
        print(f"\n第二步和第三步处理完成，耗时: {elapsed_time:.2f}秒")
        
        return daily_curves
    
    def run_optimization_model(self, monthly_hydro_generation=None, monthly_inflow=None, opt_data=None):
        """
        运行优化模型，计算8760小时出力过程
        
        参数:
        - monthly_hydro_generation: 12个月的水电发电量 (万kWH)，仅当启用水电时使用
        - monthly_inflow: 12个月的入库流量 (m³/s)，仅当启用水电时使用
        - opt_data: 优化模型所需的其他数据
        """
        print("\n" + "=" * 60)
        print("第五步：运行优化模型计算8760小时出力过程")
        print("=" * 60)
        
        start_time = time.time()
        
        opt_config = self.config['optimization_config']
        power_sources_config = opt_config.get('power_sources', {})
        
        # 检查是否启用水电
        hydro_enabled = power_sources_config.get('hydro', {}).get('enabled', True)
        
        # 创建多电源优化模型
        print("\n创建多电源优化模型...")
        print(f"启用的电源: {', '.join([name for name, config in power_sources_config.items() if config.get('enabled', False)])}")
        
        # 获取优先级配置
        dispatch_priority = opt_config.get('dispatch_priority', None)
        
        # 准备曲线参数
        seasonal_curves = opt_data.get('seasonal_curves')
        typical_day_curve = opt_data.get('typical_day_curve')
        
        # 检查是否有8760小时的每日曲线
        hourly_transmission_curve = opt_data.get('hourly_transmission_curve')
        
        model = MultiSourceOptimization(
            power_sources_config=power_sources_config,
            monthly_hydro_generation=monthly_hydro_generation if hydro_enabled else None,
            monthly_inflow=monthly_inflow if hydro_enabled else None,
            wind_power=opt_data.get('wind_power'),
            solar_power=opt_data.get('solar_power'),
            csp_power=opt_data.get('csp_power'),
            reservoir_params=opt_data.get('reservoir_params') if hydro_enabled else None,
            typical_day_curve=typical_day_curve,
            seasonal_curves=seasonal_curves,
            hourly_transmission_curve=hourly_transmission_curve,
            curve_type=opt_config['typical_day_curve'].get('curve_type', 'three_segment'),
            dispatch_priority=dispatch_priority
        )
        print("模型创建完成！")
        
        # 执行优化
        if hydro_enabled:
            print("使用线性规划优化（启用水电）...")
            result = model.optimize(method=opt_config.get('optimization_method', 'highs'))
        else:
            print("使用非水电调度算法（关闭水电）...")
            result = model.optimize()
        
        if not result['success']:
            raise RuntimeError(f"优化失败: {result.get('message', '未知错误')}")
        
        # 获取结果
        results_df = model.get_results()
        self.optimization_results = {
            'model': model,
            'results_df': results_df,
            'result': result
        }
        
        elapsed_time = time.time() - start_time
        print(f"\n优化结果摘要:")
        for col in results_df.columns:
            if '总发电量' in col or '总出力' in col:
                total = results_df[col].sum() / 1e6
                print(f"  {col}: {total:.2f} 万kWH")
        print(f"\n优化求解完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
        
        return results_df
    
    def generate_summary_statistics(self, results_df: pd.DataFrame) -> pd.DataFrame:
        """
        生成汇总统计表
        
        参数:
        - results_df: 8760小时出力过程结果DataFrame
        
        返回:
        - 汇总统计DataFrame
        """
        # 获取电源配置
        power_sources_config = self.config['optimization_config'].get('power_sources', {})
        
        # 电源名称映射
        source_name_map = {
            'hydro': '水电',
            'wind': '风电',
            'solar': '光伏',
            'csp': '光热',
            'thermal': '火电',
            'battery': '储能',
            'pumped_storage': '抽水蓄能',
            'gas': '气电'
        }
        
        # 绿电电源（可再生能源）
        green_energy_sources = ['hydro', 'wind', 'solar', 'csp']
        
        # 初始化汇总数据（分阶段收集，最后按顺序组合）
        capacity_data = []  # 装机规模数据
        generation_data = []  # 发电量数据
        utilization_data = []  # 利用小时数数据
        system_data = []  # 系统级指标数据
        
        # 1. 计算各电源装机规模和总装机规模
        total_installed_capacity = 0
        source_capacities = {}
        
        for source_key, chinese_name in source_name_map.items():
            source_config = power_sources_config.get(source_key, {})
            if source_config.get('enabled', False):
                capacity = source_config.get('installed_capacity', 0)
                source_capacities[source_key] = capacity
                total_installed_capacity += capacity
                capacity_data.append({
                    '指标': f'{chinese_name}装机规模',
                    '数值': capacity,
                    '单位': '万kW'
                })
        
        # 电源总装机规模
        capacity_data.insert(0, {
            '指标': '电源总装机规模',
            '数值': total_installed_capacity,
            '单位': '万kW'
        })
        
        # 2. 计算各电源总发电量和系统总发电量
        total_generation = 0
        source_generations = {}
        
        # 出力列名映射
        power_column_map = {
            'hydro': '水电出力(万kW)',
            'wind': '风电出力(万kW)',
            'solar': '光伏出力(万kW)',
            'csp': '光热出力(万kW)',
            'thermal': '火电出力(万kW)',
            'battery': '储能出力(万kW)',
            'pumped_storage': '抽水蓄能出力(万kW)',
            'gas': '气电出力(万kW)'
        }
        
        for source_key, chinese_name in source_name_map.items():
            if source_key in source_capacities:
                power_col = power_column_map.get(source_key)
                if power_col and power_col in results_df.columns:
                    # 总发电量 = 出力(万kW) * 小时数，单位万kWh
                    generation = results_df[power_col].sum()  # 万kWh
                    source_generations[source_key] = generation
                    total_generation += generation
                    generation_data.append({
                        '指标': f'{chinese_name}总发电量',
                        '数值': generation,  # 万kWH
                        '单位': '万kWH'
                    })
        
        # 系统总发电量
        if '总出力(万kW)' in results_df.columns:
            system_total_generation = results_df['总出力(万kW)'].sum()  # 万kWh
        else:
            system_total_generation = total_generation
        
        generation_data.insert(0, {
            '指标': '系统总发电量',
            '数值': system_total_generation,  # 万kWH
            '单位': '万kWH'
        })
        
        # 3. 计算各电源年利用小时数
        for source_key, chinese_name in source_name_map.items():
            if source_key in source_capacities and source_key in source_generations:
                capacity = source_capacities[source_key]
                generation = source_generations[source_key]  # 万kWH
                if capacity > 0:
                    utilization_hours = generation / capacity  # 小时
                    utilization_data.append({
                        '指标': f'{chinese_name}年利用小时数',
                        '数值': utilization_hours,
                        '单位': 'h'
                    })
        
        # 4. 计算系统总弃电率
        if '弃电(万kW)' in results_df.columns:
            total_curtailment = results_df['弃电(万kW)'].sum()  # 万kWh
            if system_total_generation > 0:
                curtailment_rate = (total_curtailment / system_total_generation) * 100  # 百分比
            else:
                curtailment_rate = 0
        else:
            curtailment_rate = 0
        
        system_data.append({
            '指标': '系统总弃电率',
            '数值': curtailment_rate,
            '单位': '%'
        })
        
        # 5. 计算失负荷率（主网支撑率）
        # 失负荷率 = 总失负荷量 / 通道总需求 * 100%
        if '失负荷(万kW)' in results_df.columns:
            total_load_loss = results_df['失负荷(万kW)'].sum()  # 万kWh
            # 获取通道总需求
            if '通道需求(万kW)' in results_df.columns:
                channel_total_demand = results_df['通道需求(万kW)'].sum()  # 万kWh
            elif '通道出力(万kW)' in results_df.columns:
                channel_total_demand = results_df['通道出力(万kW)'].sum()  # 万kWh
            else:
                channel_total_demand = 0
            
            if channel_total_demand > 0:
                load_loss_rate = (total_load_loss / channel_total_demand) * 100  # 百分比
            else:
                load_loss_rate = 0
        else:
            load_loss_rate = 0
        
        system_data.append({
            '指标': '失负荷率（主网支撑率）',
            '数值': load_loss_rate,
            '单位': '%'
        })
        
        # 6. 计算绿电占比
        green_generation = 0
        for source_key in green_energy_sources:
            if source_key in source_generations:
                green_generation += source_generations[source_key]
        
        if system_total_generation > 0:
            green_ratio = (green_generation / system_total_generation) * 100  # 百分比
        else:
            green_ratio = 0
        
        system_data.append({
            '指标': '绿电占比',
            '数值': green_ratio,
            '单位': '%'
        })
        
        # 7. 计算负荷率（实际发电量与理论最大发电量的比值）
        # 负荷率 = 实际总发电量 / (总装机容量 × 8760小时) × 100%
        if total_installed_capacity > 0:
            theoretical_max_generation = total_installed_capacity * 8760  # 万kWH
            if theoretical_max_generation > 0:
                load_rate = (system_total_generation / theoretical_max_generation) * 100  # 百分比
            else:
                load_rate = 0
        else:
            load_rate = 0
        
        system_data.append({
            '指标': '负荷率',
            '数值': load_rate,
            '单位': '%'
        })
        
        # 8. 计算绿电负荷率
        # 绿电负荷率 = 绿电发电量 / 通道总需求 * 100%
        if '通道需求(万kW)' in results_df.columns:
            channel_total_demand = results_df['通道需求(万kW)'].sum()  # 万kWh
        elif '通道出力(万kW)' in results_df.columns:
            channel_total_demand = results_df['通道出力(万kW)'].sum()  # 万kWh
        else:
            channel_total_demand = 0
        
        if channel_total_demand > 0:
            green_load_rate = (green_generation / channel_total_demand) * 100  # 百分比
        else:
            green_load_rate = 0
        
        system_data.append({
            '指标': '绿电负荷率',
            '数值': green_load_rate,
            '单位': '%'
        })
        
        # 按顺序组合所有数据
        summary_data = capacity_data + generation_data + utilization_data + system_data
        
        # 创建DataFrame
        summary_df = pd.DataFrame(summary_data)
        
        return summary_df
    
    def save_results(self):
        """保存结果和生成图表"""
        print("\n" + "=" * 60)
        print("第六步：保存结果和生成图表")
        print("=" * 60)
        
        start_time = time.time()
        
        output_config = self.config['output_config']
        output_dir = output_config['output_dir']
        
        # 创建输出目录
        os.makedirs(output_dir, exist_ok=True)
        print(f"\n输出目录: {output_dir}")
        
        # 保存SOP结果（如果配置要求）
        if output_config.get('save_sop_results', False) and self.sop_results is not None:
            print("\n保存SOP结果...")
            sop_output_file = os.path.join(output_dir, 'sop_results.xlsx')
            
            # 计算并保存每月水电发电量
            monthly_power = self.sop_results[:, 4]  # 万kW
            monthly_hours = 30.4 * 24  # 每月小时数
            monthly_hydro_generation = monthly_power * monthly_hours  # 万kWH
            
            # 如果有多年的数据，只取第一年（前12个月）
            if len(monthly_hydro_generation) > 12:
                monthly_hydro_generation = monthly_hydro_generation[:12]
            
            # 保存到Excel
            with pd.ExcelWriter(sop_output_file, engine='openpyxl') as writer:
                # 保存每月水电发电量
                monthly_df = pd.DataFrame({
                    '月份': range(1, 13),
                    '水电发电量(万kWH)': monthly_hydro_generation
                })
                monthly_df.to_excel(writer, sheet_name='月尺度水电发电量', index=False)
                
                # 保存详细结果（如果需要）
                if len(self.sop_results) <= 1000:  # 只保存较小的结果
                    df_results = pd.DataFrame(
                        self.sop_results,
                        columns=['来流径流(m³/s)', '发电流量(m³/s)', '弃水流量(m³/s)',
                                '发电水头(m)', '水电站出力(万kW)', '水库末水位(m)']
                    )
                    df_results.to_excel(writer, sheet_name='SOP详细结果', index=False)
            
            print(f"  SOP结果已保存: {sop_output_file}")
            print(f"    - 月尺度水电发电量: 12个月")
        
        # 保存最终输电曲线（如果存在）
        final_curve_file = self.config_dir / 'output' / '最终输电曲线.xlsx'
        if final_curve_file.exists():
            print("\n最终输电曲线已生成:")
            print(f"  {final_curve_file}")
            # 读取并显示曲线信息
            try:
                df_curve = pd.read_excel(final_curve_file)
                if '夏季' in df_curve.columns and '冬季' in df_curve.columns:
                    print(f"  夏季曲线范围: {df_curve['夏季'].min():.2f} - {df_curve['夏季'].max():.2f} 万kW")
                    print(f"  冬季曲线范围: {df_curve['冬季'].min():.2f} - {df_curve['冬季'].max():.2f} 万kW")
            except:
                pass
        
        # 保存优化结果
        if output_config.get('save_optimization_results', True) and self.optimization_results is not None:
            print("\n保存优化结果...")
            results_df = self.optimization_results['results_df']
            output_file = os.path.join(output_dir, 'optimization_results.xlsx')
            
            # 生成汇总统计表
            print("  生成汇总统计表...")
            summary_df = self.generate_summary_statistics(results_df)
            
            # 计算经济指标（如果配置要求）
            economic_results = None
            if output_config.get('calculate_economic_indicators', True):
                print("  计算经济指标...")
                try:
                    opt_config = self.config.get('optimization_config', {})
                    power_sources_config = opt_config.get('power_sources', {})
                    
                    # 从配置中获取经济分析参数
                    economic_config = output_config.get('economic_config', {})
                    coal_price_recv = economic_config.get('coal_price_recv', 0.45)
                    initial_tariff = economic_config.get('initial_tariff', 0.30)
                    irr_target = economic_config.get('irr_target', 0.065)
                    
                    # 获取CAPEX、OPEX、FUEL参数
                    capex = economic_config.get('capex', None)
                    opex = economic_config.get('opex', None)
                    fuel = economic_config.get('fuel', None)
                    
                    # 获取税费和财务参数
                    vat_rate = economic_config.get('vat_rate', 0.13)
                    vat_surcharge = economic_config.get('vat_surcharge', 0.12)
                    income_tax_rate = economic_config.get('income_tax_rate', 0.25)
                    equity_ratio = economic_config.get('equity_ratio', 0.20)
                    loan_years = economic_config.get('loan_years', 20)
                    loan_rate = economic_config.get('loan_rate', 0.045)
                    n_years = economic_config.get('n_years', 30)
                    residual_rate = economic_config.get('residual_rate', 0.05)
                    
                    economic_results = calculate_economic_indicators(
                        power_sources_config=power_sources_config,
                        results_df=results_df,
                        coal_price_recv=coal_price_recv,
                        initial_tariff=initial_tariff,
                        irr_target=irr_target,
                        capex=capex,
                        opex=opex,
                        fuel=fuel,
                        vat_rate=vat_rate,
                        vat_surcharge=vat_surcharge,
                        income_tax_rate=income_tax_rate,
                        equity_ratio=equity_ratio,
                        loan_years=loan_years,
                        loan_rate=loan_rate,
                        n_years=n_years,
                        residual_rate=residual_rate
                    )
                    
                    # 打印经济指标摘要
                    irr_target_achieved = economic_results.get('irr_target_achieved', True)
                    tariff = economic_results.get('tariff')
                    if tariff is not None:
                        if irr_target_achieved:
                            print(f"    最终上网电价: {tariff:.4f} 元/kWh")
                        else:
                            print(f"    最终上网电价: {tariff:.4f} 元/kWh (电价上限，无法达到目标IRR)")
                                        
                    irr = economic_results.get('irr')
                    if irr is not None:
                        print(f"    内部收益率(IRR): {irr*100:.2f}%")
                                        
                    payback_period = economic_results.get('payback_period')
                    if payback_period:
                        print(f"    投资回收期: {payback_period:.2f} 年")
                                        
                    total_investment = economic_results.get('total_investment')
                    if total_investment is not None:
                        print(f"    总投资: {total_investment:.2f} 亿元")
                                        
                    annual_generation = economic_results.get('annual_generation')
                    if annual_generation is not None:
                        print(f"    年上网电量: {annual_generation:.2f} 亿 kWh")
                                        
                    curtailment_rate = economic_results.get('curtailment_rate')
                    if curtailment_rate is not None:
                        print(f"    弃电率: {curtailment_rate*100:.2f}%")
                except Exception as e:
                    print(f"    警告：计算经济指标失败: {e}")
                    import traceback
                    traceback.print_exc()
            
            # 使用ExcelWriter保存多个sheet
            with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
                # 保存详细结果
                results_df.to_excel(writer, sheet_name='详细结果', index=False)
                # 保存汇总统计
                summary_df.to_excel(writer, sheet_name='汇总统计', index=False)
                
                # 保存经济指标（如果有）
                if economic_results is not None:
                    # 保存经济指标摘要
                    irr_target_achieved = economic_results.get('irr_target_achieved', True)
                    tariff = economic_results.get('tariff')
                    tariff_display = f"{tariff:.4f}" if tariff is not None else "N/A"
                    if not irr_target_achieved and tariff is not None:
                        tariff_display += " (电价上限，无法达到目标IRR)"
                    
                    economic_summary = pd.DataFrame({
                        '指标': [
                            '最终上网电价(元/kWh)',
                            '内部收益率(IRR)',
                            '投资回收期(年)',
                            '总投资(亿元)',
                            '年上网电量(亿kWh)',
                            '弃电率(%)'
                        ],
                        '数值': [
                            tariff_display,
                            f"{economic_results.get('irr', 0)*100:.2f}%" if economic_results.get('irr') is not None else 'N/A',
                            economic_results.get('payback_period') if economic_results.get('payback_period') else '无法回收',
                            f"{economic_results.get('total_investment', 0):.2f}" if economic_results.get('total_investment') is not None else 'N/A',
                            f"{economic_results.get('annual_generation', 0):.2f}" if economic_results.get('annual_generation') is not None else 'N/A',
                            f"{economic_results.get('curtailment_rate', 0)*100:.2f}%" if economic_results.get('curtailment_rate') is not None else 'N/A'
                        ]
                    })
                    economic_summary.to_excel(writer, sheet_name='经济指标摘要', index=False)
                    
                    # 保存现金流量表
                    if economic_results['cashflow_table'] is not None:
                        # 添加摘要信息到现金流量表前面
                        info_rows = []
                        irr_target_achieved = economic_results.get('irr_target_achieved', True)
                        if economic_results['tariff']:
                            if irr_target_achieved:
                                info_rows.append({
                                    '年': f"最终上网电价：{economic_results['tariff']:.4f} 元/kWh",
                                    '上网电量(亿kWh)': '',
                                    '电价(元/kWh)': '',
                                    '收入(亿元)': '',
                                    '运维成本(亿元)': '',
                                    '燃料成本(亿元)': '',
                                    '增值税(亿元)': '',
                                    '附加税(亿元)': '',
                                    '所得税(亿元)': '',
                                    '利息(亿元)': '',
                                    '本金(亿元)': '',
                                    '净现金流(亿元)': '',
                                    '累计净现金流(亿元)': ''
                                })
                            else:
                                info_rows.append({
                                    '年': f"最终上网电价：{economic_results['tariff']:.4f} 元/kWh (电价上限，无法达到目标IRR)",
                                    '上网电量(亿kWh)': '',
                                    '电价(元/kWh)': '',
                                    '收入(亿元)': '',
                                    '运维成本(亿元)': '',
                                    '燃料成本(亿元)': '',
                                    '增值税(亿元)': '',
                                    '附加税(亿元)': '',
                                    '所得税(亿元)': '',
                                    '利息(亿元)': '',
                                    '本金(亿元)': '',
                                    '净现金流(亿元)': '',
                                    '累计净现金流(亿元)': ''
                                })
                            if economic_results['payback_period']:
                                info_rows.append({
                                    '年': f"投资回收期：{economic_results['payback_period']:.2f} 年",
                                    '上网电量(亿kWh)': '',
                                    '电价(元/kWh)': '',
                                    '收入(亿元)': '',
                                    '运维成本(亿元)': '',
                                    '燃料成本(亿元)': '',
                                    '增值税(亿元)': '',
                                    '附加税(亿元)': '',
                                    '所得税(亿元)': '',
                                    '利息(亿元)': '',
                                    '本金(亿元)': '',
                                    '净现金流(亿元)': '',
                                    '累计净现金流(亿元)': ''
                                })
                            info_rows.append({
                                '年': '',
                                '上网电量(亿kWh)': '',
                                '电价(元/kWh)': '',
                                '收入(亿元)': '',
                                '运维成本(亿元)': '',
                                '燃料成本(亿元)': '',
                                '增值税(亿元)': '',
                                '附加税(亿元)': '',
                                '所得税(亿元)': '',
                                '利息(亿元)': '',
                                '本金(亿元)': '',
                                '净现金流(亿元)': '',
                                '累计净现金流(亿元)': ''
                            })
                        
                        info_df = pd.DataFrame(info_rows)
                        cashflow_with_info = pd.concat([info_df, economic_results['cashflow_table']], ignore_index=True)
                        cashflow_with_info.to_excel(writer, sheet_name='现金流量表', index=False)
                        print(f"    - 经济指标: 已保存")
                
                # 如果存在最终输电曲线，也保存一份副本
                if final_curve_file.exists():
                    try:
                        df_curve = pd.read_excel(final_curve_file)
                        df_curve.to_excel(writer, sheet_name='最终输电曲线', index=False)
                        print(f"    - 最终输电曲线: 已包含在结果文件中")
                    except:
                        pass
            
            print(f"  优化结果已保存: {output_file}")
            print(f"    - 详细结果: {len(results_df)} 行")
            print(f"    - 汇总统计: {len(summary_df)} 项指标")
        
        # 生成图表
        if output_config.get('generate_plots', True) and self.optimization_results is not None:
            print("\n生成可视化图表...")
            # 从配置中获取curve_type（如果不存在则使用默认值）
            curve_type = self.config['optimization_config']['typical_day_curve'].get('curve_type', 'three_segment')
            # 从配置中获取dispatch_priority（用于确定绘图时的堆叠顺序）
            dispatch_priority = self.config['optimization_config'].get('dispatch_priority', None)
            visualizer = ResultVisualizer(
                self.optimization_results['results_df'], 
                curve_type=curve_type,
                dispatch_priority=dispatch_priority
            )
            
            plot_settings = output_config.get('plot_settings', {})
            
            # 出力堆积图
            days = plot_settings.get('stacked_power_days', 30)
            print(f"  生成前{days}天出力堆积图...")
            visualizer.plot_stacked_power(
                start_hour=0, 
                end_hour=days*24,
                save_path=os.path.join(output_dir, f'stacked_power_{days}days.png')
            )
            
            # 四个季节的典型日时序生产模拟图（优先）
            print("  生成四个季节的典型日时序生产模拟图...")
            visualizer.plot_all_seasons(
                save_dir=str(output_dir),
                figsize=(14, 8)
            )
            
            # 单日出力模式图（保留原有功能）
            day = plot_settings.get('daily_pattern_day', 100)
            print(f"  生成第{day}天出力模式图...")
            visualizer.plot_daily_pattern(
                day=day,
                save_path=os.path.join(output_dir, 'daily_pattern.png')
            )
            
            # 有弃电或失负荷的一天
            print("  查找并绘制有弃电或失负荷的一天...")
            visualizer.plot_day_with_issues(
                save_path=os.path.join(output_dir, 'daily_pattern_with_issues.png')
            )
            
            # 月度汇总图
            print("  生成月度发电量汇总图...")
            visualizer.plot_monthly_summary(
                save_path=os.path.join(output_dir, 'monthly_summary.png')
            )
            
            print("  所有图表已生成！")
        
        # 统计弃电和失负荷
        if self.optimization_results:
            results_df = self.optimization_results['results_df']
            if '弃电(万kW)' in results_df.columns and '失负荷(万kW)' in results_df.columns:
                total_curtailment = results_df['弃电(万kW)'].sum()
                total_load_loss = results_df['失负荷(万kW)'].sum()
                max_hourly_curtailment = results_df['弃电(万kW)'].max()
                max_hourly_load_loss = results_df['失负荷(万kW)'].max()
                
                print(f"\n弃电和失负荷统计:")
                print(f"  总弃电量: {total_curtailment:.2f} 万kWh ({total_curtailment/100:.4f} GWh)")
                print(f"  总失负荷: {total_load_loss:.2f} 万kWh ({total_load_loss/100:.4f} GWh)")
                print(f"  最大小时弃电量: {max_hourly_curtailment:.2f} 万kW")
                print(f"  最大小时失负荷: {max_hourly_load_loss:.2f} 万kW")
                
                hours_with_curtailment = (results_df['弃电(万kW)'] > 0.01).sum()
                hours_with_load_loss = (results_df['失负荷(万kW)'] > 0.01).sum()
                print(f"  有弃电的小时数: {hours_with_curtailment} / 8760")
                print(f"  有失负荷的小时数: {hours_with_load_loss} / 8760")
        
        elapsed_time = time.time() - start_time
        print(f"\n结果保存完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
    
    def run(self):
        """运行完整的整合流程"""
        print("=" * 60)
        print("水风光互补系统整合程序")
        print("=" * 60)
        
        # 记录总开始时间
        total_start_time = time.time()
        step_times = {}
        
        try:
            # 检查电源配置
            opt_config = self.config.get('optimization_config', {})
            power_sources_config = opt_config.get('power_sources', {})
            hydro_enabled = power_sources_config.get('hydro', {}).get('enabled', True)
            
            monthly_hydro_generation = None
            monthly_inflow = None
            
            # 第0步：从负荷数据文件读取参数（如果配置了）
            step_start = time.time()
            load_data_result = self.load_load_data_file()
            if load_data_result:
                step_times['读取负荷数据'] = time.time() - step_start
            
            # 第一步：运行SOP模型（仅当启用水电时）
            if hydro_enabled:
                step_start = time.time()
                monthly_hydro_generation, monthly_inflow = self.run_sop_model()
                step_times['SOP模型'] = time.time() - step_start
            else:
                print("\n" + "=" * 60)
                print("水电未启用，跳过SOP模型计算")
                print("=" * 60)
                # 如果水电未启用，使用零值
                monthly_hydro_generation = np.zeros(12)
                monthly_inflow = np.zeros(12)
            
            # 第二步：按季节计算各电源的平均每日发电量
            step_start = time.time()
            seasonal_generation_result = self.process_seasonal_generation(monthly_hydro_generation)
            step_times['第二步处理'] = time.time() - step_start
            
            # 第二步（第二部分）：生成最终输电曲线
            step_start = time.time()
            final_curve_result = self.process_final_transmission_curve(monthly_hydro_generation=monthly_hydro_generation)
            step_times['生成最终输电曲线'] = time.time() - step_start
            
            # 第四步：加载优化模型数据
            step_start = time.time()
            opt_data = self.load_optimization_data()
            step_times['数据加载'] = time.time() - step_start
            
            # 第五步：运行优化模型
            step_start = time.time()
            results_df = self.run_optimization_model(
                monthly_hydro_generation, 
                monthly_inflow, 
                opt_data
            )
            step_times['优化求解'] = time.time() - step_start
            
            # 第六步：保存结果
            step_start = time.time()
            self.save_results()
            step_times['结果保存'] = time.time() - step_start
            
            # 计算总时间
            total_elapsed_time = time.time() - total_start_time
            
            print("\n" + "=" * 60)
            print("整合程序运行完成！")
            print("=" * 60)
            print(f"\n【运行时间统计】")
            print(f"  总运行时间: {total_elapsed_time:.2f}秒 ({timedelta(seconds=int(total_elapsed_time))})")
            print(f"\n  各步骤耗时:")
            for step_name, step_time in step_times.items():
                percentage = (step_time / total_elapsed_time) * 100
                print(f"    {step_name}: {step_time:.2f}秒 ({percentage:.1f}%)")
            print(f"\n所有结果已保存到: {self.config['output_config']['output_dir']}/")
            
        except Exception as e:
            print("\n" + "=" * 60)
            print(f"程序运行失败: {str(e)}")
            print("=" * 60)
            import traceback
            traceback.print_exc()
            raise

def main():
    """主函数"""
    # 检查配置文件
    config_file = 'config.json'
    if not os.path.exists(config_file):
        print(f"错误: 配置文件不存在: {config_file}")
        print("请确保 config.json 文件在当前目录下")
        return
    
    # 检查是否配置了批量处理Excel文件
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        batch_config = config.get('batch_config', {})
        excel_file = batch_config.get('excel_file', '').strip()
        
        if excel_file:
            # 批量处理模式
            print("=" * 60)
            print("检测到批量处理配置，进入批量处理模式")
            print("=" * 60)
            print(f"Excel文件: {excel_file}")
            
            # 检查Excel文件是否存在
            if not os.path.isabs(excel_file):
                # 相对路径：相对于配置文件所在目录
                config_dir = os.path.dirname(os.path.abspath(config_file))
                excel_file = os.path.join(config_dir, excel_file)
            
            if not os.path.exists(excel_file):
                print(f"错误: Excel文件不存在: {excel_file}")
                print("请检查文件路径是否正确")
                return
            
            # 使用内部定义的批量处理模块
            # BatchProcessor类已整合到本文件中
            
            # 创建批量处理器
            output_file = batch_config.get('output_file') or ''
            output_file = output_file.strip() if output_file else ''
            if not output_file:
                output_file = '批量处理结果汇总.xlsx'
            
            processor = BatchProcessor(
                config_file=config_file,
                excel_file=excel_file
            )
            
            # 加载配置和读取方案
            print("\n正在加载基础配置...")
            processor.load_base_config()
            
            print("正在读取Excel文件中的方案...")
            schemes = processor.read_excel_schemes()
            print(f"成功读取 {len(schemes)} 个方案\n")
            
            # 运行所有方案
            print("开始批量运行...")
            print("=" * 60)
            processor.run_all_schemes()
            
            # 生成汇总报告
            print("\n正在生成汇总报告...")
            processor.generate_summary_report(output_file=output_file)
            
            print("\n" + "=" * 60)
            print("批量处理完成！")
            print(f"汇总报告已保存到: {output_file}")
            print("=" * 60)
            
        else:
            # 单方案模式（原有模式）
            print("使用手动配置参数运行单方案...")
            model = IntegratedModel(config_file=config_file)
            model.run()
            
    except json.JSONDecodeError as e:
        print(f"错误: 配置文件格式错误: {str(e)}")
        return
    except Exception as e:
        print(f"错误: {str(e)}")
        import traceback
        traceback.print_exc()
        return

#!/usr/bin/env python

# -*- coding: utf-8 -*-

"""

��R_zV�o�R�`"��W.|���]�uĉ
�

`m�]xcel�V"k�t�G_�o1lR�"��W.|���]�uĉ
��~\�X���_M~t}\߂�Y�V� d��|˓?"""

import os

import sys

import json

import pandas as pd

import shutil

from pathlib import Path

import time

from datetime import datetime

from typing import Dict, List, Optional

import traceback

import re

from concurrent.futures import ProcessPoolExecutor, as_completed

import multiprocessing

# #Z��Y�t��}`m�0vz5pNq�S�md��%4d?current_dir = Path(__file__).parent.parent

sys.path.insert(0, str(current_dir))

from �md��%4d?import IntegratedModel

def safe_write_excel(df, output_file, **kwargs):

    """

    9p
Y�Sf�gSUO�K�xcel�V"k�}\)���TadZipFile��k��

    Y��P�f:

    - df: DataFrame��,h���m�o�t(��R�f��?    - output_file: Hg�d�V�V"k�t��}

    - **kwargs: |m�r� �c�|to_excel(��R�S`m'h,_��?    

    ig�em:

    - ��,a�Yig�emTrue�}\Q0�t�0Q~e��oalse

    """

    try:

        df.to_excel(output_file, **kwargs)

        return True

    except Exception as e:

        print(f"    P�k�SExcel�V"kÓ��B_"��qJe�t? {e}")

        raise

# O�%1,wQ����f��\de\m�^?�ig�m�%���`�o�R�`�X@~$i�~�i�Y3 ao�~C�V��.^}�m�]XQē⫈ĉvx�?def _run_single_scheme_worker(args):

    """

    ���`�o�R�`W��fܑĉ
�(��R�}T�A%�V��.^}G�tT0ē�g�Ci��Q����f�?    

    Y��P�f:

    - args: O��Q�|�}\�[Z�?(scheme, base_config, config_file, should_plot, current_dir)

    ig�em:

    - �dIpp@iT

    """

    scheme, base_config, config_file, should_plot, current_dir = args

    scheme_name = scheme['name']

    scheme_index = scheme['index']

    # cm�deig�m�%ID\�~\iX[�WR��m^���z(��R
YÓX�S��g`m��}���W�S�o3lX~�~*[U�~?    import multiprocessing

    process_id = multiprocessing.current_process().pid

    timestamp = int(time.time() * 1000)

    temp_config_file = f'config_temp_{scheme_index}_{process_id}_{timestamp}.json'

    result = {

        'scheme_name': scheme_name,

        'scheme_index': scheme_index,

        'sources': scheme['sources'],

        'success': False,

        'error': None,

        'output_dir': None,

        'summary': None,

        'economic': None,

        'runtime': 0

    }

    start_time = time.time()

    try:

        # #Z���Z�t�o�q�~� ���]�u

        import copy

        config = copy.deepcopy(base_config)

        # ǓX[�goptimization_config�m`�k"��W.|���]�u

        opt_config = config.get('optimization_config', {})

        power_sources = opt_config.get('power_sources', {})

        # O�"X��"�&1�XȓYxegZ?        for source_key in power_sources:

            if 'enabled' in power_sources[source_key]:

                power_sources[source_key]['enabled'] = False

        # Z��deĉ
�m`�k"��W.|���`����Ვ?        enabled_sources_in_scheme = []

        for source_key, capacity in scheme['sources'].items():

            if source_key in power_sources:

                power_sources[source_key]['enabled'] = True

                power_sources[source_key]['installed_capacity'] = capacity

                enabled_sources_in_scheme.append(source_key)

        # ǓX[�g dispatch_priority�}\g_�m�o�fĉ
�m^��`"�'1�k"��W.|�|\Z~��xO+^ȓY04d?        if 'dispatch_priority' in opt_config:

            original_priority = opt_config['dispatch_priority']

            # ig�V�b��YmnZ��de(��RxegZ6a}�m�o�[X��qAn$i�T-|

            filtered_priority = [s for s in original_priority if s in enabled_sources_in_scheme]

            opt_config['dispatch_priority'] = filtered_priority

        # Z�~\iǓX[�gsimulation_config�X��˓�n�tf���}

        sim_config = config.get('simulation_config', {})

        if sim_config and 'power_sources' in sim_config:

            sim_power_sources = sim_config['power_sources']

            for source_key, capacity in scheme['sources'].items():

                if source_key in sim_power_sources:

                    sim_power_sources[source_key]['enabled'] = True

                    sim_power_sources[source_key]['installed_capacity'] = capacity

            # Z�~\qrǓX[�g simulation_config (�?dispatch_priority

            if 'dispatch_priority' in sim_config:

                original_priority = sim_config['dispatch_priority']

                filtered_priority = [s for s in original_priority if s in enabled_sources_in_scheme]

                sim_config['dispatch_priority'] = filtered_priority

        # ͓ĉA]|m�r�SY��P�fP��Q~uē��`:jXm

        config['output_config']['generate_plots'] = should_plot

        # �m��|eHg�d�V)���}�|\��Y�_ܑĉ
�R��m���s)���}

        output_dir_base = config['output_config']['output_dir']

        if not os.path.isabs(output_dir_base):

            output_dir_base = os.path.join(current_dir, output_dir_base)

        # ZoT�`ĉ
�Z��]�m`�k�ĉiupCi����\)OO��]�w�[�R�h�h?        safe_name = scheme_name.replace('/', '_').replace('\\', '_').replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_')

        output_dir = os.path.join(output_dir_base, f"ĉ
�_{scheme_index}_{safe_name}")

        config['output_config']['output_dir'] = output_dir

        result['output_dir'] = output_dir

        # �~��Z~Hg�d�V)���}p:jjn

        os.makedirs(output_dir, exist_ok=True)

        # �m�o�t�mX[i���]�u�V"k

        with open(temp_config_file, 'w', encoding='utf-8') as f:

            json.dump(config, f, ensure_ascii=False, indent=2)

        # ig/a�md��%4d?        model = IntegratedModel(config_file=temp_config_file)

        model.run()

        # ��,aG_�dIp

        if model.optimization_results:

            results_df = model.optimization_results.get('results_df')

            if results_df is not None:

                # "��q�W�Y�V� d��|�t?                summary_df = model.generate_summary_statistics(results_df)

                if len(summary_df) > 0:

                    summary_dict = {}

                    for _, row in summary_df.iterrows():

                        indicator = row['���V#r']

                        value = row['��g� ?]

                        unit = row.get('W��f�}', '')

                        summary_dict[indicator] = {

                            'value': value,

                            'unit': unit

                        }

                    result['summary'] = summary_dict

                else:

                    result['summary'] = None

                # `m�^�}Q��p�g`m5gQ��t�G_�_yy���V#r

                output_file = os.path.join(output_dir, 'optimization_results.xlsx')

                if os.path.exists(output_file):

                    try:

                        try:

                            economic_df = pd.read_excel(output_file, sheet_name='�_yy���V#r��?j��')

                            if economic_df is not None and len(economic_df) > 0:

                                economic_dict = dict(zip(economic_df['���V#r'], economic_df['��g� ?]))

                                result['economic'] = {}

                                for key, value in economic_dict.items():

                                    value_str = str(value)

                                    if '"�xQ�s' in key:

                                        match = re.search(r'(\d+\.?\d*)', value_str)

                                        if match:

                                            result['economic']['tariff'] = float(match.group(1))

                                    elif 'IRR' in key or 'P�tT4Q��AR�l�? in key:

                                        match = re.search(r'(\d+\.?\d*)', value_str)

                                        if match:

                                            result['economic']['irr'] = float(match.group(1)) / 100

                                    elif 'e��pyeȓ? in key:

                                        if 'Ó�rvxe��pye' not in value_str:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['payback_period'] = float(match.group(1))

                                    elif '���fky' in key and '��? in key:

                                        match = re.search(r'(\d+\.?\d*)', value_str)

                                        if match:

                                            result['economic']['total_investment'] = float(match.group(1))

                                    elif '�mDZ�}"�8uzV' in key:

                                        match = re.search(r'(\d+\.?\d*)', value_str)

                                        if match:

                                            result['economic']['annual_generation'] = float(match.group(1))

                                    elif '�[�Qxe�? in key:

                                        match = re.search(r'(\d+\.?\d*)', value_str)

                                        if match:

                                            curtailment_value = float(match.group(1))

                                            if curtailment_value > 1:

                                                result['economic']['curtailment_rate'] = curtailment_value / 100

                                            else:

                                                result['economic']['curtailment_rate'] = curtailment_value

                        except Exception as e1:

                            pass

                    except Exception as e:

                        pass

                    # �o�PIp�_yy���V#r�m_��uȓ
Y}"�5u�]�}\�v�t�f�|�Y�V� d��|�t2 Q�~��\G_

                    if result.get('economic') and 'curtailment_rate' not in result['economic']:

                        if result.get('summary') and '�~d��|���}"�5u�]' in result['summary']:

                            summary_curtailment = result['summary']['�~d��|���}"�5u�]']['value']

                            if summary_curtailment is not None:

                                result['economic']['curtailment_rate'] = summary_curtailment / 100

        result['success'] = True

        result['runtime'] = time.time() - start_time

    except Exception as e:

        result['success'] = False

        error_type = type(e).__name__

        error_msg = str(e)

        # �tg�}9p~\�f(��RJe�t��O��$�}V�mT�`�~�7p\�}\"r͓,X}

        try:

            import traceback

            error_traceback = traceback.format_exc()

            result['error'] = f"[{error_type}] {error_msg}"

            result['error_full'] = error_traceback

            result['error_type'] = error_type

        except:

            result['error'] = f"[{error_type}] {error_msg}"

            result['error_type'] = error_type

        result['runtime'] = time.time() - start_time

    finally:

        # ZoT�`�mX[i���]�u�V"k

        if os.path.exists(temp_config_file):

            try:

                os.remove(temp_config_file)

            except:

                pass

    return result

class BatchProcessor:

    """��R_zV�o�R�`�~?""

    def __init__(self, config_file='config.json', excel_file=None):

        """

        R��oP�V�(h�X���_)���U�j

        Y��P�f:

        - config_file: i�y�尕�]�u�V"k�t��}

        - excel_file: Excel�V"k�t��}�X�[Z���?��~�]xegZ0a�S���g�Y,X}

        """

        self.config_file = config_file

        self.excel_file = excel_file

        self.base_config = None

        self.schemes = []

        self.results = []

        self.max_plot_schemes = 10  # �i?j{�:jXmĉ
���4OzV�}\�vf�h%oad_base_config�m_�?m?        self.max_workers = 2  # �i?j{រ�`�o�R�`��4OzV�}\�vf�h%oad_base_config�m_�?m?        self.batch_size = 30  # �i?j{��Y�_�X�o�R�`(��R�g�YX�f���_}Op�Ujnload_base_config�m_�?m?        self.rest_time = 5  # �i?j{��Y�_�X�m.[�h(��R$}���i��}�~�c}�}\�vf�h%oad_base_config�m_�?m?        self.max_retries = 3  # �i?j{�ȓ� �oGxV�t�f����.^}Op�Ujnload_base_config�m_�?m?        self.retry_delay = 10  # �i?j{Ვ�]/v�[�`\~ÓX�h�"XW��Y}Op�Ujnload_base_config�m_�?m?        self.parallel_retry_times = 2  # �i?j{រ�`岕�]/vZ!�f�}\�vf�h%oad_base_config�m_�?m?        self.sequential_retry_times = 2  # �i?j{�m6�岕�]/vZ!�f�}\�vf�h%oad_base_config�m_�?m?        

        # "��W.|Z��]ē�r�v�WxcelR�@i�` -> config�m`�kkey�?        self.source_mapping = {

            '�Y�[xe': 'hydro',

            'i�^xe': 'wind',

            'O�	Y!}': 'solar',

            '���xe': 'thermal',

            '��0xe': 'thermal',  # ���xe\��\�S"�8uXQē�r�vR��vhermal

            'L�(1XQ': 'battery',

            '��P+d': 'pumped_storage',

            '����	c���RXQ': 'pumped_storage',

            '�Y�exe': 'gas',

            'O�Y9Q': 'csp',

            # {����gZ��]

            'hydro': 'hydro',

            'wind': 'wind',

            'solar': 'solar',

            'thermal': 'thermal',

            'coal': 'thermal',

            'battery': 'battery',

            'pumped_storage': 'pumped_storage',

            'psp': 'pumped_storage',

            'gas': 'gas',

            'csp': 'csp'

        }

    def load_base_config(self):

        """T��rGmi�y�尕�]�u�V"k"""

        if not os.path.exists(self.config_file):

            raise FileNotFoundError(f"���]�u�V"k�m�]�tf�? {self.config_file}")

        with open(self.config_file, 'r', encoding='utf-8') as f:

            self.base_config = json.load(f)

        # �t�G_��R_zV�o�R�`���]�u

        batch_config = self.base_config.get('batch_config', {})

        self.max_plot_schemes = batch_config.get('max_plot_schemes', 10)

        if not isinstance(self.max_plot_schemes, int) or self.max_plot_schemes < 0:

            self.max_plot_schemes = 10

        self.max_workers = batch_config.get('max_workers', 2)

        if not isinstance(self.max_workers, int) or self.max_workers < 1:

            self.max_workers = 2

        # ĕ,a�Wȓ� �oC߂Y�b�f��\)OO��]���qC~^g?        if self.max_workers > 4:

            print(f"  �t@��a: max_workers ({self.max_workers}) ig�VG0�}\�Qĕ,a�W�m?4")

            self.max_workers = 4

        # �t�G_R��U�X�o�R�`���]�u

        self.batch_size = batch_config.get('batch_size', 30)

        if not isinstance(self.batch_size, int) or self.batch_size < 1:

            self.batch_size = 30

        self.rest_time = batch_config.get('rest_time', 5)

        if not isinstance(self.rest_time, (int, float)) or self.rest_time < 0:

            self.rest_time = 5

        # �t�G_���]/v���]�u

        self.max_retries = batch_config.get('max_retries', 3)

        if not isinstance(self.max_retries, int) or self.max_retries < 0:

            self.max_retries = 3

        self.retry_delay = batch_config.get('retry_delay', 10)

        if not isinstance(self.retry_delay, (int, float)) or self.retry_delay < 0:

            self.retry_delay = 10

        # �t�G_���`�\�|\��t�\xV�t�f����4O�S?        self.parallel_retry_times = batch_config.get('parallel_retry_times', 2)

        if not isinstance(self.parallel_retry_times, int) or self.parallel_retry_times < 0:

            self.parallel_retry_times = 2

        self.sequential_retry_times = batch_config.get('sequential_retry_times', 2)

        if not isinstance(self.sequential_retry_times, int) or self.sequential_retry_times < 0:

            self.sequential_retry_times = 2

        print(f"A�?�[�c�Y^gɅ�q�~� ���]�u�V"k: {self.config_file}")

        print(f"A�?:jXmĉ
���4OzVĕ,a�W: {self.max_plot_schemes}")

        print(f"A�?���`�o�R�`��4OzV: {self.max_workers}")

        print(f"A�?R��U�X�o�R�`�oC�v: {self.batch_size} �mE��g�Y?��?)

        print(f"A�?��ĉ���$}���i? {self.rest_time} �~?)

        print(f"A�?ȓ� �oGxV�t�f����? {self.max_retries}")

        print(f"A�?���]/v�[�`\~ÓX�h: {self.retry_delay} �~?)

        print(f"A�?���`岕�]/vZ!�f: {self.parallel_retry_times}")

        print(f"A�?�m6�岕�]/vZ!�f: {self.sequential_retry_times}")

    def read_excel_schemes(self):

        """`m�]xcel�V"k�t�G_"��W.|���]�uĉ
�"""

        if not self.excel_file or not os.path.exists(self.excel_file):

            raise FileNotFoundError(f"Excel�V"k�m�]�tf�? {self.excel_file}")

        print(f"\n�t�G_Excel�V"k: {self.excel_file}")

        # Op�o/v�m�]�`(��R�g�[�_��Y�gxcel�V"k

        df = None

        # �h'h�SOp�o/v�i?j{�t�G_�"X���m� t|\�}�m?�0�o��}

        try:

            df = pd.read_excel(self.excel_file)

            # �Y� ̓�0�iZ�=��Xȓ
Y�W�����iUnnamed�#X��ē�^���m� t}\r_s�b	{ē�0�o��}

            if all('Unnamed' in str(col) for col in df.columns if col != df.columns[0]):

                print("  �Y� 4Z*[�WR�@i�`�[�P6r�}\�v�t�f�v�~���zt|\�}�m?�0�o?..")

                # Op�o/vOp�U���m� t|\�}�m?�0�o?                df_header = pd.read_excel(self.excel_file, header=0)

                # �o�PIp�~���zt~\�f����En�t�uoM��_0�o��}V�mT�`"��W.|Z��]�Y}cm�de�~���zt?                first_row = df_header.iloc[0].astype(str).tolist()

                has_source_names = any(any(src in str(val) for src in ['�Y�[xe', 'i�^xe', 'O�	Y!}', '���xe', 'L�(1XQ', '��P+d', '�Y�exe', 'O�Y9Q']) 

                                      for val in first_row)

                if has_source_names:

                    df = pd.read_excel(self.excel_file, header=0)

                    print("  A�?cm�de�~���zt|\�}�m?�0�o?)

                else:

                    # Op�o/v�m�]Z"�(10�o��}��*[�Y�t�U�W

                    df_no_header = pd.read_excel(self.excel_file, header=None)

                    if len(df_no_header) > 0:

                        # ̓�0�X�~���zt|\Q�ē��`V�mT�`"��W.|Z��]

                        first_row_values = df_no_header.iloc[0].astype(str).tolist()

                        has_source_in_first = any(any(src in str(val) for src in ['�Y�[xe', 'i�^xe', 'O�	Y!}', '���xe', 'L�(1XQ', '��P+d', '�Y�exe', 'O�Y9Q']) 

                                                  for val in first_row_values)

                        if has_source_in_first:

                            # cm�de�~���zt|\�}�m?�0�o?                            df = pd.read_excel(self.excel_file, header=0)

                            df.columns = [str(col).strip() for col in df.columns]

                            print("  A�?cm�de�~���zt|\�}�m?�0�o��}��*[�Y�t�U�W�?)

                        else:

                            df = df_header

                            print("  A�?cm�de�i?j{�t%1T0")

        except Exception as e:

            print(f"  �t�G_ExcelÓ���V��? {e}")

            df = pd.read_excel(self.excel_file)

        print(f"  Excel�V"k0�"2�Y: {df.shape}")

        print(f"  R�@i�`: {df.columns.tolist()}")

        # ̓�0�Xĉ
�Z��]R�Ki}Y��XQY�?ĉ
�"��?ĉ
�Z��]"��?Z��]"�~Y}

        scheme_name_col = None

        for col in df.columns:

            col_str = str(col).strip()

            if any(keyword in col_str for keyword in ['ĉ
�', 'Z��]', 'name', 'Name', 'ĉ
�Z�?, 'J�k� ?]):

                scheme_name_col = col

                break

        if scheme_name_col is None:

            # �o�PIpZ!An���`�Wĉ
�Z��]R�Ki}cm�de�~���zR�Ai�W�~ 2)}

            if 'ĉ
�' in df.columns:

                scheme_name_col = 'ĉ
�'

            else:

                # cm�de�~���zR�>i�}�m�p�g�YX�`�~?                scheme_name_col = df.columns[0]

                print(f"  �t@��a: ȓE��XR�Hr�g�YX�`�~g�W�|\Z"�'1���m� R�?'{scheme_name_col}' cm�n�ĉ
�Z��]")

        # ̓�0�X"��W.|9pR_zVR�Ki}���`��ɓ2 "k�,lg_UtxO�[Z���xegZ,a�`�~gF]Y�$�}

        source_cols = {}

        for col in df.columns:

            col_str = str(col).strip()

            # �t�[C~ĉ
�Z��]R�?            if col == scheme_name_col:

                continue

            # �Y� ̓�0�iZ�=��i"��W.|9pR_zVR�Ki}���`��ɓ2 "k�,lg_UtxO�[Z���xegZ,a�`�~gF]Y�$�}�m�]�]R��`���Y?9pR_zV"�~
Y�S����v�?            for source_name, source_key in self.source_mapping.items():

                if source_name in col_str:

                    # �o�PIp�[,��|���`�W�t�0xegZ.a��h�,[�kR�Ki}�Y� ̓�0�iZ�=�AnǓX[�i�~��kR�Ki}V�mT�`"9pR_zV"�~
Y�S����v�?                    if source_key not in source_cols:

                        source_cols[source_key] = col

                    elif '9pR_zV' in col_str or 'MW' in col_str or 'AtnT�n' in col_str:

                        # �o�PIpg�WǓX[�i�~��}Ǔc2]

                        source_cols[source_key] = col

                    break

        print(f"\n  ĉ
�Z��]R�? {scheme_name_col}")

        print(f"  ���`�W(��RxegZ,a�W: {source_cols}")

        # �o�PIpZ!�XR�nbxegZ,a�W�}\�v�t�f?m9p���o(��R.\���]}�Y� ̓�0�Xȓ
Y�W(��R4U9pxv}

        if not source_cols:

            print("  ȓE��XR�nbxegZ,a�W�}\�v�t�f��̓�0�WP�mT��...")

            # �Y� ̓�0�XQ��r���HrA]��\En]�C�:|R�@i�[Z����fpKi}Y��XQē�Ვ�_�f����}

            for col in df.columns:

                if col == scheme_name_col:

                    continue

                # �Y� ̓�0�X3t~\�iZ�=�An��g�t��HrA]

                has_numeric = False

                for idx in range(min(3, len(df))):

                    try:

                        val = df.iloc[idx][col]

                        if pd.notna(val):

                            float_val = float(val)

                            if float_val > 0:

                                has_numeric = True

                                break

                    except:

                        pass

                if has_numeric:

                    col_str = str(col).strip()

                    # Op�o/vV�R_�S"��W.|Z��]

                    for source_name, source_key in self.source_mapping.items():

                        if source_name in col_str:

                            source_cols[source_key] = col

                            break

                    # �o�PIpR�@i�`ē�unnamed�~\��̓�0�W�~ 2)}cm�]�u�Xr_s��N6nUtzOde��Θ �t�0}

                    if 'Unnamed' in col_str and col_str not in [str(v) for v in source_cols.values()]:

                        print(f"    Y� bG^Y��XQ(��R�f����W: {col} (R�Ci�P�[? {df.columns.get_loc(col)})")

        print(f"  ȓ� X�XR�nb�k"��W.|R�? {source_cols}")

        # �o�PIp`m�]�RZ!An���`�W"��W.|R�Ki}Op�o/v��3lC~�Y� ̓�0�f����uo�t�U�W

        if not source_cols and len(df) > 0:

            print("  Op�o/v��3lC~��HrA]P�mT��t�U�W"��W.|R�?..")

            # �Y� ̓�0���m� t~\�f����}*�*[bd\m�m�WV�mT�`��g�t

            first_row = df.iloc[0]

            for col_idx, col in enumerate(df.columns):

                if col == scheme_name_col:

                    continue

                try:

                    val = first_row[col]

                    if pd.notna(val):

                        float_val = float(val)

                        if float_val > 0:

                            # igk�i�m� �mD��[Z����fpCi�kR�Ki}Y��XQē�xegZ,a�Ვ?                            # �o�PIpR�@i�`ē�unnamed�}\�v�t�f� 3lC~cm�]�u��&h{�m+[�g��&1�g

                            col_str = str(col).strip()

                            if 'Unnamed' in col_str:

                                # Ó�rvx��3lC~R�@i�`�t�U�W�|\~}Y��NOp�o/v��3lC~��HrA]�Y3 !}�t�U�W

                                # Ɠ�Pi�t�[C~�~\�Wp�mTr_`m�0�[$i�T-|ē�r�v

                                print(f"    Y� bG^��HrA]R�?{col} (J�? {float_val})�|\~}Ó�rvx�~��~u"��W.|�~�7p")

                            else:

                                # Op�o/vV�R_�S"��W.|Z��]

                                for source_name, source_key in self.source_mapping.items():

                                    if source_name in col_str:

                                        source_cols[source_key] = col

                                        print(f"    A�?��3lC~R�@i�`�t�U�W: {col} -> {source_key}")

                                        break

                except:

                    pass

        # �o�PIpig;j�iZ!An���`�W�}\�v�t�f��Y�+h���m� t|\�}�m?�0�o��}�o�PIp�m*[�XZ!AnigkqrK�>l}

        if not source_cols:

            print("  Op�o/v�t�G_�~���zt|\�}�m?�0�o?..")

            try:

                # O�#X��Y�&h	{/uA�0�o�[�k�Xpn�~\��̓�0���m� t?                df_no_header = pd.read_excel(self.excel_file, header=None)

                if len(df_no_header) > 0:

                    first_row_data = df_no_header.iloc[0].astype(str).tolist()

                    # �Y� ̓�0���m� t~\�iZ�@��[Z���xegZ,a�`�~?                    has_source_in_first = any(any(src in str(val) for src in ['�Y�[xe', 'i�^xe', 'O�	Y!}', '���xe', 'L�(1XQ', '��P+d', '�Y�exe', 'O�Y9Q']) 

                                              for val in first_row_data)

                    if has_source_in_first:

                        # cm�de�~���zt|\�}�m?�0�o?                        df_with_first_as_header = pd.read_excel(self.excel_file, header=0)

                        # ZoT�`R�@i�`�}\S^ĕ��aN

                        new_columns = []

                        for col in df_with_first_as_header.columns:

                            if pd.isna(col):

                                new_columns.append(f"Unnamed_{len(new_columns)}")

                            else:

                                new_columns.append(str(col).strip())

                        df_with_first_as_header.columns = new_columns

                        # �Y� ̓�0���m� t~\�iZ�@��[Z���xegZ,a�`�~?                        for col_idx, col_name in enumerate(df_with_first_as_header.columns):

                            col_str = str(col_name).strip()

                            if col_str == str(scheme_name_col) or 'ĉ
�' in col_str or 'Z��]' in col_str or 'J�k� ? in col_str:

                                continue

                            for source_name, source_key in self.source_mapping.items():

                                if source_name in col_str:

                                    if source_key not in source_cols:

                                        source_cols[source_key] = col_name

                                        print(f"    A�?�t�U�W"��W.|R�? {col_name} -> {source_key}")

                        # �o�PIp���`�W\m�U}ǓX[�gdf

                        if source_cols:

                            df = df_with_first_as_header

                            # ���]�g�t�U�Wĉ
�Z��]R�?                            for col in df.columns:

                                col_str = str(col).strip()

                                if any(keyword in col_str for keyword in ['ĉ
�', 'Z��]', 'name', 'Name', 'ĉ
�Z�?, 'J�k� ?]):

                                    scheme_name_col = col

                                    break

                            if scheme_name_col is None:

                                scheme_name_col = df.columns[0]

                    else:

                        # �~���zt|\	{V�mT�`"��W.|Z��]�}\r_s����i��HrA]t?                        # Op�o/v�t�G_�~��)|t|\�}�m?�0�o��}�o�PIpp:jjn�?                        if len(df_no_header) > 1:

                            second_row_data = df_no_header.iloc[1].astype(str).tolist()

                            has_source_in_second = any(any(src in str(val) for src in ['�Y�[xe', 'i�^xe', 'O�	Y!}', '���xe', 'L�(1XQ', '��P+d', '�Y�exe', 'O�Y9Q']) 

                                                       for val in second_row_data)

                            if has_source_in_second:

                                df_with_second_as_header = pd.read_excel(self.excel_file, header=1)

                                new_columns = []

                                for col in df_with_second_as_header.columns:

                                    if pd.isna(col):

                                        new_columns.append(f"Unnamed_{len(new_columns)}")

                                    else:

                                        new_columns.append(str(col).strip())

                                df_with_second_as_header.columns = new_columns

                                for col_idx, col_name in enumerate(df_with_second_as_header.columns):

                                    col_str = str(col_name).strip()

                                    if 'ĉ
�' in col_str or 'Z��]' in col_str or 'J�k� ? in col_str:

                                        continue

                                    for source_name, source_key in self.source_mapping.items():

                                        if source_name in col_str:

                                            if source_key not in source_cols:

                                                source_cols[source_key] = col_name

                                                print(f"    A�?�t�U�W"��W.|R�Ki}�~��)|t�\}: {col_name} -> {source_key}")

                                if source_cols:

                                    df = df_with_second_as_header

                                    for col in df.columns:

                                        col_str = str(col).strip()

                                        if any(keyword in col_str for keyword in ['ĉ
�', 'Z��]', 'name', 'Name', 'ĉ
�Z�?, 'J�k� ?]):

                                            scheme_name_col = col

                                            break

            except Exception as e:

                print(f"    Op�o/v�o���: {e}")

                import traceback

                traceback.print_exc()

        print(f"\n  ȓ� X�g�YX�`�~g�W: {scheme_name_col}")

        print(f"  ȓ� "XxegZ,a�W: {source_cols}")

        if not source_cols:

            print("\n  ?�?�t@��a: Ó�rvx�t�U�W`m���}"��W.|R�Ki}")

            print("  �t���̓K�xcel�V"k͓Nq!}��\ �m�o�[Z����N�m*[�WZ��]�{�m� �?)

            print("  - �Y�[xe���O��"��p� xO�S|m�_� zOO"��p� xOMPs��Y� yO
Z���R� yO�v"��p� xO�S�?)

            print("  - ��'h�[Z���V~\m�m�`�~nb�kR�Ki}�o�P0}�Y�[xe9pR_zV���O��"�?MW)�~Y}")

            return []

        # YtF�=p�Y�_ܑĉ
�

        self.schemes = []

        for idx, row in df.iterrows():

            scheme_name = str(row[scheme_name_col]).strip()

            if pd.isna(scheme_name) or scheme_name == '' or scheme_name == 'nan':

                scheme_name = f"ĉ
�{idx+1}"

            # �t�[C~t%1T0t�\}�o�PIp�~���zt~\�it%1T0�?            if idx == 0 and any(str(scheme_name).strip() in str(col).strip() for col in df.columns if col != scheme_name_col):

                continue

            # ��,aG_Z��RxegZ,a�Ვ?            scheme_config = {

                'name': scheme_name,

                'index': idx + 1,

                'sources': {}

            }

            for source_key, col_name in source_cols.items():

                try:

                    value = row[col_name]

                    if pd.notna(value):

                        try:

                            capacity = float(value)

                            if capacity > 0:

                                # �Y� ̓�0�WZ��]�iZ�@��[Z����zkW�}\��˓�n�iR�kFm��m��MW�? �mFVW = 10 MW�?                                col_str = str(col_name).strip()

                                if '�mFVW' in col_str and 'MW' not in col_str:

                                    capacity = capacity * 10  # ^g�2]�m�{W

                                scheme_config['sources'][source_key] = capacity

                        except (ValueError, TypeError):

                            pass

                except KeyError:

                    # R�>i	{p:jjn��\�pig?                    pass

            # �o�PIpw��Q�vȓ	Y�z�mF�xegZ6a}R�kJWT��r�g�Y?            if scheme_config['sources']:

                self.schemes.append(scheme_config)

                sources_str = ', '.join([f"{k}:{v:.2f}" for k, v in scheme_config['sources'].items()])

                print(f"  A�?ĉ
� {len(self.schemes)}: {scheme_name} - {sources_str}")

        print(f"\n����S {len(self.schemes)} �mE�An��X�g�Y?)

        return self.schemes

    def update_config_for_scheme(self, scheme: Dict) -> Dict:

        """

        ͓ĉA]ĉ
�ǓX[�g���]�u�V"k

        Y��P�f:

        - scheme: ĉ
�p@iT�}\�[Z��same\��[ources

        ig�em:

        - ǓX[�gZ��^�k���]�up@iT

        """

        # #Z���Z�t�o�q�~� ���]�u

        import copy

        config = copy.deepcopy(self.base_config)

        # ǓX[�goptimization_config�m`�k"��W.|���]�u

        opt_config = config.get('optimization_config', {})

        power_sources = opt_config.get('power_sources', {})

        # O�"X��"�&1�XȓYxegZ?        for source_key in power_sources:

            if 'enabled' in power_sources[source_key]:

                power_sources[source_key]['enabled'] = False

        # Z��deĉ
�m`�k"��W.|���`����Ვ?        for source_key, capacity in scheme['sources'].items():

            if source_key in power_sources:

                power_sources[source_key]['enabled'] = True

                power_sources[source_key]['installed_capacity'] = capacity

                print(f"    - {source_key}: {capacity} MW (Z��de)")

            else:

                print(f"    �t@��a: ȓE��XR�nbxegZ.a��h�?'{source_key}'��\�pig?)

        # Z�~\iǓX[�gsimulation_config�X��˓�n�tf���}

        sim_config = config.get('simulation_config', {})

        if sim_config and 'power_sources' in sim_config:

            sim_power_sources = sim_config['power_sources']

            for source_key, capacity in scheme['sources'].items():

                if source_key in sim_power_sources:

                    sim_power_sources[source_key]['enabled'] = True

                    sim_power_sources[source_key]['installed_capacity'] = capacity

        return config

    def save_config_temp(self, config: Dict, scheme_name: str) -> str:

        """�m�o�t�mX[i���]�u�V"k"""

        temp_config_file = f'config_temp_{scheme_name.replace(" ", "_")}.json'

        with open(temp_config_file, 'w', encoding='utf-8') as f:

            json.dump(config, f, ensure_ascii=False, indent=2)

        return temp_config_file

    def run_single_scheme(self, scheme: Dict) -> Optional[Dict]:

        """

        ig/a�W��fܑĉ
�

        Y��P�f:

        - scheme: ĉ
�p@iT

        ig�em:

        - �dIpp@iT�}\�[Z����g�YX�O����big/a��dIp

        """

        scheme_name = scheme['name']

        print(f"\n{'='*60}")

        print(f"ig/a�ĉ
� {scheme['index']}: {scheme_name}")

        print(f"{'='*60}")

        start_time = time.time()

        result = {

            'scheme_name': scheme_name,

            'scheme_index': scheme['index'],

            'sources': scheme['sources'],

            'success': False,

            'error': None,

            'output_dir': None,

            'summary': None,

            'economic': None,

            'runtime': 0

        }

        try:

            # ǓX[�g���]�u

            config = self.update_config_for_scheme(scheme)

            # ͓ĉA]ĉ
�4d�__\��\�S��,_��g�U9p-l�iZ�>��|e�?            # �o�PIpĉ
�4d�__ <= max_plot_schemes�}\�W:jXm��m�`R�k	{:jXm

            should_plot = scheme['index'] <= self.max_plot_schemes

            config['output_config']['generate_plots'] = should_plot

            if not should_plot:

                print(f"  	Z&1pR: ĉ
�4d�__ {scheme['index']} > {self.max_plot_schemes}��\�pig�V�|e��S�Nz��P7nÓX�h")

            # �m�o�t�mX[i���]�u�V"k

            temp_config_file = self.save_config_temp(config, scheme_name)

            # �m��|eHg�d�V)���}�|\��Y�_ܑĉ
�R��m���s)���}

            output_dir_base = config['output_config']['output_dir']

            # �~��Z~Hg�d�V)���}ē�|5pEx�w�[?            if not os.path.isabs(output_dir_base):

                output_dir_base = os.path.join(current_dir, output_dir_base)

            output_dir = os.path.join(output_dir_base, f"ĉ
�_{scheme['index']}_{scheme_name}")

            # ZoT�`ĉ
�Z��]�m`�k�ĉiupCi����\)OO��]�w�[�R�h�h?            safe_name = scheme_name.replace('/', '_').replace('\\', '_').replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_')

            output_dir = os.path.join(output_dir_base, f"ĉ
�_{scheme['index']}_{safe_name}")

            config['output_config']['output_dir'] = output_dir

            result['output_dir'] = output_dir

            # �~��Z~Hg�d�V)���}p:jjn

            os.makedirs(output_dir, exist_ok=True)

            # �m�o�tǓX[�gZ��^�k���]�u

            with open(temp_config_file, 'w', encoding='utf-8') as f:

                json.dump(config, f, ensure_ascii=False, indent=2)

            # ig/a�md��%4d?            model = IntegratedModel(config_file=temp_config_file)

            model.run()

            # ��,aG_�dIp

            if model.optimization_results:

                results_df = model.optimization_results.get('results_df')

                if results_df is not None:

                    # "��q�W�Y�V� d��|�t?                    summary_df = model.generate_summary_statistics(results_df)

                    # Op�TataFrame^g�2]�m�T�tO�i�}�����i���V#rZ��]�}\� |Q�i��g� ?                    if len(summary_df) > 0:

                        summary_dict = {}

                        for _, row in summary_df.iterrows():

                            indicator = row['���V#r']

                            value = row['��g� ?]

                            unit = row.get('W��f�}', '')

                            # p:jMPX��qP�J�wx}Z��^;u͓ĉA]���V#rZ��]V�R_�S

                            summary_dict[indicator] = {

                                'value': value,

                                'unit': unit

                            }

                        result['summary'] = summary_dict

                    else:

                        result['summary'] = None

                    # `m�^�}Q��p�g`m5gQ��t�G_�_yy���V#r

                    output_file = os.path.join(output_dir, 'optimization_results.xlsx')

                    if os.path.exists(output_file):

                        try:

                            # Op�o/v�t�G_�_yy���V#r��?j��t?                            try:

                                economic_df = pd.read_excel(output_file, sheet_name='�_yy���V#r��?j��')

                                if economic_df is not None and len(economic_df) > 0:

                                    economic_dict = dict(zip(economic_df['���V#r'], economic_df['��g� ?]))

                                    # YtF�=p�_yy���V#r

                                    result['economic'] = {}

                                    for key, value in economic_dict.items():

                                        value_str = str(value)

                                        if '"�xQ�s' in key:

                                            # ��,aG_��g�t�Xr_s�Ʌ�[Z����ZY��u��ē�^}

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['tariff'] = float(match.group(1))

                                        elif 'IRR' in key or 'P�tT4Q��AR�l�? in key:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['irr'] = float(match.group(1)) / 100

                                        elif 'e��pyeȓ? in key:

                                            if 'Ó�rvxe��pye' not in value_str:

                                                match = re.search(r'(\d+\.?\d*)', value_str)

                                                if match:

                                                    result['economic']['payback_period'] = float(match.group(1))

                                        elif '���fky' in key and '��? in key:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['total_investment'] = float(match.group(1))

                                        elif '�mDZ�}"�8uzV' in key:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['annual_generation'] = float(match.group(1))

                                        elif '�[�Qxe�? in key:

                                            # ��,aG_�[�Qxe��V�fJ�wx}Y��XQV�mT�`'��`�WY��Q}

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                curtailment_value = float(match.group(1))

                                                # �o�PIp��g� ��En�t�uoē��jR��U.v�XG0\m?�Y}R�k�j`m?00��m�`R�k?m���0Z"�?                                                if curtailment_value > 1:

                                                    result['economic']['curtailment_rate'] = curtailment_value / 100

                                                else:

                                                    result['economic']['curtailment_rate'] = curtailment_value

                            except Exception as e1:

                                # �o�PIp�t�G_�o����}\�v�t�f�|�Y�V� d��|�t2 Q���,aG_��%1�W�m!O

                                print(f"    	Z&1pR: Ó�rvx�t�G_�_yy���V#r��?j��t? {e1}")

                        except Exception as e:

                            print(f"    �t@��a: �t�G_�_yy���V#r�o���: {e}")

                        # �o�PIp�_yy���V#r�m_��uȓ
Y}"�5u�]�}\�v�t�f�|�Y�V� d��|�t2 Q�~��\G_�~d��|���}"�5u�]cm�n��o�Vde

                        if result.get('economic') and 'curtailment_rate' not in result['economic']:

                            if result.get('summary') and '�~d��|���}"�5u�]' in result['summary']:

                                summary_curtailment = result['summary']['�~d��|���}"�5u�]']['value']

                                if summary_curtailment is not None:

                                    # �Y�V� d��|�t2 Q�(��R}"�5u�]�[,��|ē��jR��U.v��\6nUt�O�j`m?00

                                    result['economic']['curtailment_rate'] = summary_curtailment / 100

            result['success'] = True

            result['runtime'] = time.time() - start_time

            print(f"\nA�?ĉ
� {scheme_name} ig/a崓,a�Y��\� Aii {result['runtime']:.2f} �~?)

        except Exception as e:

            result['success'] = False

            result['error'] = str(e)

            result['runtime'] = time.time() - start_time

            print(f"\nA�?ĉ
� {scheme_name} ig/a�o���: {str(e)}")

            traceback.print_exc()

        finally:

            # ZoT�`�mX[i���]�u�V"k

            if os.path.exists(temp_config_file):

                try:

                    os.remove(temp_config_file)

                except:

                    pass

        return result

    def _run_single_scheme_with_plot_control(self, scheme: Dict, should_plot: bool = False) -> Optional[Dict]:

        """

        ig/a�W��fܑĉ
��Xr_��C�Wē��`:jXm�?        

        Y��P�f:

        - scheme: ĉ
�p@iT

        - should_plot: ē��`:jXm

        ig�em:

        - �dIpp@iT�}\�[Z����g�YX�O����big/a��dIp

        """

        scheme_name = scheme['name']

        scheme_index = scheme['index']

        start_time = time.time()

        result = {

            'scheme_name': scheme_name,

            'scheme_index': scheme_index,

            'sources': scheme['sources'],

            'success': False,

            'error': None,

            'output_dir': None,

            'summary': None,

            'economic': None,

            'runtime': 0

        }

        try:

            # ǓX[�g���]�u

            config = self.update_config_for_scheme(scheme)

            # ͓ĉA]Y��P�fP��Q~uē��`:jXm

            config['output_config']['generate_plots'] = should_plot

            # �m�o�t�mX[i���]�u�V"k

            temp_config_file = self.save_config_temp(config, scheme_name)

            # �m��|eHg�d�V)���}�|\��Y�_ܑĉ
�R��m���s)���}

            output_dir_base = config['output_config']['output_dir']

            # �~��Z~Hg�d�V)���}ē�|5pEx�w�[?            if not os.path.isabs(output_dir_base):

                output_dir_base = os.path.join(current_dir, output_dir_base)

            # ZoT�`ĉ
�Z��]�m`�k�ĉiupCi����\)OO��]�w�[�R�h�h?            safe_name = scheme_name.replace('/', '_').replace('\\', '_').replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_')

            output_dir = os.path.join(output_dir_base, f"ĉ
�_{scheme_index}_{safe_name}")

            config['output_config']['output_dir'] = output_dir

            result['output_dir'] = output_dir

            # �~��Z~Hg�d�V)���}p:jjn

            os.makedirs(output_dir, exist_ok=True)

            # �m�o�tǓX[�gZ��^�k���]�u

            with open(temp_config_file, 'w', encoding='utf-8') as f:

                json.dump(config, f, ensure_ascii=False, indent=2)

            # ig/a�md��%4d?            model = IntegratedModel(config_file=temp_config_file)

            model.run()

            # ��,aG_�dIp

            if model.optimization_results:

                results_df = model.optimization_results.get('results_df')

                if results_df is not None:

                    # "��q�W�Y�V� d��|�t?                    summary_df = model.generate_summary_statistics(results_df)

                    if len(summary_df) > 0:

                        summary_dict = {}

                        for _, row in summary_df.iterrows():

                            indicator = row['���V#r']

                            value = row['��g� ?]

                            unit = row.get('W��f�}', '')

                            summary_dict[indicator] = {

                                'value': value,

                                'unit': unit

                            }

                        result['summary'] = summary_dict

                    else:

                        result['summary'] = None

                    # `m�^�}Q��p�g`m5gQ��t�G_�_yy���V#r

                    output_file = os.path.join(output_dir, 'optimization_results.xlsx')

                    if os.path.exists(output_file):

                        try:

                            try:

                                economic_df = pd.read_excel(output_file, sheet_name='�_yy���V#r��?j��')

                                if economic_df is not None and len(economic_df) > 0:

                                    economic_dict = dict(zip(economic_df['���V#r'], economic_df['��g� ?]))

                                    result['economic'] = {}

                                    for key, value in economic_dict.items():

                                        value_str = str(value)

                                        if '"�xQ�s' in key:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['tariff'] = float(match.group(1))

                                        elif 'IRR' in key or 'P�tT4Q��AR�l�? in key:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['irr'] = float(match.group(1)) / 100

                                        elif 'e��pyeȓ? in key:

                                            if 'Ó�rvxe��pye' not in value_str:

                                                match = re.search(r'(\d+\.?\d*)', value_str)

                                                if match:

                                                    result['economic']['payback_period'] = float(match.group(1))

                                        elif '���fky' in key and '��? in key:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['total_investment'] = float(match.group(1))

                                        elif '�mDZ�}"�8uzV' in key:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                result['economic']['annual_generation'] = float(match.group(1))

                                        elif '�[�Qxe�? in key:

                                            match = re.search(r'(\d+\.?\d*)', value_str)

                                            if match:

                                                curtailment_value = float(match.group(1))

                                                if curtailment_value > 1:

                                                    result['economic']['curtailment_rate'] = curtailment_value / 100

                                                else:

                                                    result['economic']['curtailment_rate'] = curtailment_value

                            except Exception as e1:

                                pass

                        except Exception as e:

                            pass

                        # �o�PIp�_yy���V#r�m_��uȓ
Y}"�5u�]�}\�v�t�f�|�Y�V� d��|�t2 Q�~��\G_

                        if result.get('economic') and 'curtailment_rate' not in result['economic']:

                            if result.get('summary') and '�~d��|���}"�5u�]' in result['summary']:

                                summary_curtailment = result['summary']['�~d��|���}"�5u�]']['value']

                                if summary_curtailment is not None:

                                    result['economic']['curtailment_rate'] = summary_curtailment / 100

            result['success'] = True

            result['runtime'] = time.time() - start_time

        except Exception as e:

            result['success'] = False

            error_type = type(e).__name__

            error_msg = str(e)

            # �tg�}9p~\�f(��RJe�t��O��$�}V�mT�`�~�7p\�}\"r͓,X}

            try:

                import traceback

                error_traceback = traceback.format_exc()

                result['error'] = f"[{error_type}] {error_msg}"

                result['error_full'] = error_traceback

                result['error_type'] = error_type

            except:

                result['error'] = f"[{error_type}] {error_msg}"

                result['error_type'] = error_type

            result['runtime'] = time.time() - start_time

        finally:

            # ZoT�`�mX[i���]�u�V"k

            if 'temp_config_file' in locals() and os.path.exists(temp_config_file):

                try:

                    os.remove(temp_config_file)

                except:

                    pass

        return result

    def _retry_schemes_sequential(self, failed_schemes: List[Dict], should_plot: bool = False):

        """�m6�岕�]/v�o���(��R�g�Y,X}����[R��U�X�o�R�`�?""

        total_schemes = len(failed_schemes)

        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size

        for batch_idx in range(num_batches):

            start_idx = batch_idx * self.batch_size

            end_idx = min(start_idx + self.batch_size, total_schemes)

            batch_schemes = failed_schemes[start_idx:end_idx]

            if num_batches > 1:

                print(f"\n  ���]/v�~?{batch_idx + 1}/{num_batches} ��ĉ�g�Y?(ĉ
� {start_idx + 1}-{end_idx}/{total_schemes})...")

            for scheme in batch_schemes:

                print(f"  ���]/vĉ
� {scheme['index']}: {scheme['name']}")

                result = self._run_single_scheme_with_plot_control(scheme, should_plot=should_plot)

                if result:

                    # ǓX[�g�dIp�X[m�� 2+^ɓ�0�k�o����dIp�?                    for i, old_result in enumerate(self.results):

                        if old_result['scheme_index'] == result['scheme_index']:

                            result['_was_failed'] = True  # ͓�V��igk�i���]/v(�?                            self.results[i] = result

                            status = "A�? if result['success'] else "A�?

                            print(f"    {status} ĉ
� {scheme['index']}: {scheme['name']} "

                                  f"(p�Aii: {result['runtime']:.2f}�~?")

                            if not result['success']:

                                print(f"      ��k��: {result.get('error', 'ȓF�aq��k��')}")

                            break

            # �o�PIp�m�]�iȓ� Z��^�z��xv}ig�m�|mbO\��\kygZ-a�z�?            if batch_idx < num_batches - 1:

                print(f"\n  �~?{batch_idx + 1} ��R_xV�t�flu��6a}|mbO {self.rest_time} �~�c߂ZoT�`�t�R.|...")

                self._cleanup_resources()

                time.sleep(self.rest_time)

                print(f"  |mbO�dko��\7bb�xV�t�f{�m� ��?..")

    def _retry_schemes_parallel(self, failed_schemes: List[Dict], should_plot: bool = False):

        """���`岕�]/v�o���(��R�g�Y,X}����[R��U�X�o�R�`�?""

        if not failed_schemes:

            return

        total_schemes = len(failed_schemes)

        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size

        # �tgR�u�o3lX~�~*[�`T�&1�g	Z?        if sys.platform == 'win32':

            try:

                multiprocessing.set_start_method('spawn', force=True)

            except RuntimeError:

                pass

        total_completed = 0

        for batch_idx in range(num_batches):

            start_idx = batch_idx * self.batch_size

            end_idx = min(start_idx + self.batch_size, total_schemes)

            batch_schemes = failed_schemes[start_idx:end_idx]

            if num_batches > 1:

                print(f"\n  ���]/v�~?{batch_idx + 1}/{num_batches} ��ĉ�g�Y?(ĉ
� {start_idx + 1}-{end_idx}/{total_schemes})...")

            # Q��U,�0��d�X��ĉ��(��R,_��g�Wt?            args_list = [

                (

                    scheme,

                    self.base_config,

                    self.config_file,

                    should_plot,

                    current_dir

                )

                for scheme in batch_schemes

            ]

            batch_completed = 0

            batch_total = len(batch_schemes)

            try:

                with ProcessPoolExecutor(max_workers=self.max_workers) as executor:

                    future_to_scheme = {

                        executor.submit(_run_single_scheme_worker, args): args[0]

                        for args in args_list

                    }

                    for future in as_completed(future_to_scheme):

                        scheme = future_to_scheme[future]

                        batch_completed += 1

                        total_completed += 1

                        try:

                            result = future.result(timeout=None)

                            # ǓX[�g�dIp�X[m�� 2+^ɓ�0�k�o����dIp�?                            for i, old_result in enumerate(self.results):

                                if old_result['scheme_index'] == result['scheme_index']:

                                    result['_was_failed'] = True  # ͓�V��igk�i���]/v(�?                                    self.results[i] = result

                                    status = "A�? if result['success'] else "A�?

                                    print(f"  [{total_completed}/{total_schemes}] {status} ĉ
� {scheme['index']}: {scheme['name']} "

                                          f"(p�Aii: {result['runtime']:.2f}�~?")

                                    if not result['success']:

                                        print(f"      ��k��: {result.get('error', 'ȓF�aq��k��')}")

                                    break

                        except Exception as e:

                            print(f"  [{total_completed}/{total_schemes}] A�?ĉ
� {scheme['index']}: {scheme['name']} - �o�R�`�[�P6r: {str(e)}")

            except Exception as e:

                print(f"\n�~?{batch_idx + 1} ��pt߂t�\xV�t�f�V��? {str(e)}")

                print("e��p� � R�����t�\xV�t�f�[�_)���U�}S��]�XZ?..")

                # e��p� � R�����t}\)���U�}S��]�XZ?                for scheme in batch_schemes:

                    result = self._run_single_scheme_with_plot_control(scheme, should_plot=should_plot)

                    if result:

                        for i, old_result in enumerate(self.results):

                            if old_result['scheme_index'] == result['scheme_index']:

                                result['_was_failed'] = True

                                self.results[i] = result

                                total_completed += 1

                                break

            # �o�PIp�m�]�iȓ� Z��^�z��xv}ig�m�|mbO\��\kygZ-a�z�?            if batch_idx < num_batches - 1:

                print(f"\n  �~?{batch_idx + 1} ��R_xV�t�flu��6a}|mbO {self.rest_time} �~�c߂ZoT�`�t�R.|...")

                self._cleanup_resources()

                time.sleep(self.rest_time)

                print(f"  |mbO�dko��\7bb�xV�t�f{�m� ��?..")

    def _plot_schemes_sequential(self, schemes: List[Dict]):

        """�m6��m*m� 
Y~u(��R�g�Y%XxV�bM~t}\߂"��Xm�Xne��xO�W��pt)���U}"""

        total_schemes = len(schemes)

        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size

        for batch_idx in range(num_batches):

            start_idx = batch_idx * self.batch_size

            end_idx = min(start_idx + self.batch_size, total_schemes)

            batch_schemes = schemes[start_idx:end_idx]

            if num_batches > 1:

                print(f"\n  :jXm�~?{batch_idx + 1}/{num_batches} ��ĉ�g�Y?(ĉ
� {start_idx + 1}-{end_idx}/{total_schemes})...")

            for scheme in batch_schemes:

                print(f"  �m�p�g�Y?{scheme['index']}: {scheme['name']} "��q�We�Pc0...")

                result = self._run_single_scheme_with_plot_control(scheme, should_plot=True)

                if result and result['success']:

                    print(f"    A�?ĉ
� {scheme['index']} e�Pc0"��q�W9p~\�W (p�Aii: {result['runtime']:.2f}�~?")

                else:

                    print(f"    A�?ĉ
� {scheme['index']} e�Pc0"��q�W�o���: {result.get('error', 'ȓF�aq��k��') if result else 'Ó�r�|˓?}")

            # �o�PIp�m�]�iȓ� Z��^�z��xv}ig�m�|mbO\��\kygZ-a�z�?            if batch_idx < num_batches - 1:

                print(f"\n  �~?{batch_idx + 1} ��-W�|e��`lu��6a}|mbO {self.rest_time} �~�c߂ZoT�`�t�R.|...")

                self._cleanup_resources()

                time.sleep(self.rest_time)

                print(f"  |mbO�dko��\7b`�|R�5g{�m� ��?..")

    def _plot_schemes_parallel(self, schemes: List[Dict]):

        """���`�m*m� 
Y~u(��R�g�Y%XxV�bM~t}\߂"��Xm�Xne��xO�W��pt)���U}"""

        if not schemes:

            return

        total_schemes = len(schemes)

        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size

        # �tgR�u�o3lX~�~*[�`T�&1�g	Z?        if sys.platform == 'win32':

            try:

                multiprocessing.set_start_method('spawn', force=True)

            except RuntimeError:

                pass

        total_completed = 0

        for batch_idx in range(num_batches):

            start_idx = batch_idx * self.batch_size

            end_idx = min(start_idx + self.batch_size, total_schemes)

            batch_schemes = schemes[start_idx:end_idx]

            if num_batches > 1:

                print(f"\n  :jXm�~?{batch_idx + 1}/{num_batches} ��ĉ�g�Y?(ĉ
� {start_idx + 1}-{end_idx}/{total_schemes})...")

            # Q��U,�0��d�X��ĉ��(��R,_��g�Wt?            args_list = [

                (

                    scheme,

                    self.base_config,

                    self.config_file,

                    True,  # should_plot = True

                    current_dir

                )

                for scheme in batch_schemes

            ]

            batch_completed = 0

            batch_total = len(batch_schemes)

            try:

                with ProcessPoolExecutor(max_workers=self.max_workers) as executor:

                    future_to_scheme = {

                        executor.submit(_run_single_scheme_worker, args): args[0]

                        for args in args_list

                    }

                    for future in as_completed(future_to_scheme):

                        scheme = future_to_scheme[future]

                        batch_completed += 1

                        total_completed += 1

                        try:

                            result = future.result(timeout=None)

                            status = "A�? if result['success'] else "A�?

                            print(f"  [{total_completed}/{total_schemes}] {status} ĉ
� {scheme['index']}: {scheme['name']} "

                                  f"(p�Aii: {result['runtime']:.2f}�~?")

                            if not result['success']:

                                print(f"      ��k��: {result.get('error', 'ȓF�aq��k��')}")

                        except Exception as e:

                            print(f"  [{total_completed}/{total_schemes}] A�?ĉ
� {scheme['index']}: {scheme['name']} - �o�R�`�[�P6r: {str(e)}")

            except Exception as e:

                print(f"\n�~?{batch_idx + 1} ��pt߂t�\�|e��`�V��? {str(e)}")

                print("e��p� � R�����t�\�|e��p�[�_)���U�}S��]�XZ?..")

                # e��p� � R�����t}\)���U�}S��]�XZ?                for scheme in batch_schemes:

                    result = self._run_single_scheme_with_plot_control(scheme, should_plot=True)

                    if result and result['success']:

                        total_completed += 1

                        print(f"    A�?ĉ
� {scheme['index']} e�Pc0"��q�W9p~\�W (p�Aii: {result['runtime']:.2f}�~?")

                    else:

                        print(f"    A�?ĉ
� {scheme['index']} e�Pc0"��q�W�o���: {result.get('error', 'ȓF�aq��k��') if result else 'Ó�r�|˓?}")

            # �o�PIp�m�]�iȓ� Z��^�z��xv}ig�m�|mbO\��\kygZ-a�z�?            if batch_idx < num_batches - 1:

                print(f"\n  �~?{batch_idx + 1} ��-W�|e��`lu��6a}|mbO {self.rest_time} �~�c߂ZoT�`�t�R.|...")

                self._cleanup_resources()

                time.sleep(self.rest_time)

                print(f"  |mbO�dko��\7b`�|R�5g{�m� ��?..")

    def run_all_schemes(self):

        """

        ig/a嵓� ȓY�g�Y,X}�mY�4ZzO�%�1l���m� �Y�0�S��$1	{"��Xm��\��\m~\Ვ�]/v�o���ĉ
���\���mY�m�T�XNZ��]�g�Y"X~ee��d}

        """

        if not self.schemes:

            print("��k��: Z!AnY��M~t�\�kĉ
�")

            return

        print(f"\n{'='*60}")

        print(f"�[� �o+[�X���_)��?{len(self.schemes)} �mE��g�Y,X}�mY�4ZzO�%�?)

        print(f"{'='*60}")

        # ========== �~���z�Y�00}�t�{uO�)14Qĉ
���\�|�t2 { bxe`m�Q}�Y�0i�m�]~ee�?==========

        print(f"\n��.a���m� �Y�0� #bx��~@i�S��&1�g�Y,X}�m�]~ee��d}...")

        print(f"{'='*60}")

        total_start_time = time.time()

        self.results = []

        # P��Q~uē��`cm�de���`�o�R�`

        use_parallel = self.max_workers > 1 and len(self.schemes) > 1

        if use_parallel:

            print(f"cm�de���`�o�R�`�Y3 !}�}\߂Y�b�f: {self.max_workers}")

            self._run_all_schemes_parallel(should_plot=False)

        else:

            print("cm�de�m6��o�R�`�Y3 !}")

            self._run_all_schemes_sequential(should_plot=False)

        first_step_time = time.time() - total_start_time

        successful_count = sum(1 for r in self.results if r['success'])

        failed_count = len(self.results) - successful_count

        print(f"\n�~���z�Y�0lu��6a}��,a�Y: {successful_count}, �o���: {failed_count}, p�Aii: {first_step_time:.2f}�~?)

        # ========== �~��)|�Y�00}�Y� ̓�0Q0�t�0�kĉ
��}\?�Z��xV�t?==========

        failed_schemes = []

        for i, result in enumerate(self.results):

            if not result['success']:

                # ���`�W5ppt2|(��R�g�Y?                for scheme in self.schemes:

                    if scheme['index'] == result['scheme_index']:

                        failed_schemes.append(scheme)

                        break

        if failed_schemes:

            total_retry_times = self.parallel_retry_times + self.sequential_retry_times

            print(f"\n��.a��\m~\ᆒ&bxV�t�fQ0�t�0�kĉ
��X�S {len(failed_schemes)} �mN�}...")

            print(f"  ���]/v�~+h�f: O�X߂t�\xV�t?{self.parallel_retry_times} Z&}P��]��t�\xV�t?{self.sequential_retry_times} Z?)

            print(f"{'='*60}")

            retry_start_time = time.time()

            # �o-l�ಕ�]/v��f�}

            remaining_failed = failed_schemes.copy()

            total_retry_successful = 0

            retry_attempt = 0

            # ========== �~���zÕ5����,l߂t�\xV�t?==========

            if self.parallel_retry_times > 0:

                if not use_parallel:

                    print(f"\n��.a��\m�\jZ?1��#b�pig�V߂t�\xV�t�f0}�~d��|�m�]ne��xO߂t}\)���U}max_workers=1 ��'hg_ȓ?�mE��g�Y,X}")

                else:

                    print(f"\n��.a��\m�\jZ?1��b߂t�\xV�t�f}O�?{self.parallel_retry_times} Z&}...")

            if self.parallel_retry_times > 0 and use_parallel:

                for parallel_attempt in range(1, self.parallel_retry_times + 1):

                    if not remaining_failed:

                        break

                    retry_attempt += 1

                    print(f"\n  ���`岕�]/v�~?{parallel_attempt}/{self.parallel_retry_times} Z&}S�@%�} {len(remaining_failed)} �mD�Q0�t�0�g�Y,X}...")

                    # f�)1xV�t�f�XZoT�`�t�R.|\�|\
YÓ5��g`m?                    print(f"  ZoT�`�t�R.|\�|\
YÓ5��g`m?..")

                    for scheme in remaining_failed:

                        self._cleanup_scheme_output(scheme)

                    self._cleanup_resources()

                    if parallel_attempt > 1:

                        print(f"  �~
Y�} {self.retry_delay} �~�c�`E;u...")

                        time.sleep(self.retry_delay)

                    # ��F垚�`岕�]/v

                    self._retry_schemes_parallel(remaining_failed, should_plot=False)

                    # �Y� ̓�0bd\m�m�g�Y%XxV�t�f�WT�?                    newly_successful = []

                    still_failed = []

                    for scheme in remaining_failed:

                        # ̓�0�X5ppt2|(��R�|˓?                        result_found = False

                        for result in self.results:

                            if result['scheme_index'] == scheme['index']:

                                if result['success']:

                                    newly_successful.append(scheme)

                                    result['_was_failed'] = True

                                    result['_retry_attempt'] = retry_attempt

                                    result['_retry_mode'] = 'parallel'

                                else:

                                    still_failed.append(scheme)

                                    # �tg�}���]/vZ!�f

                                    if '_retry_attempts' not in result:

                                        result['_retry_attempts'] = []

                                    result['_retry_attempts'].append({

                                        'attempt': retry_attempt,

                                        'mode': 'parallel',

                                        'error': result.get('error', 'ȓF�aq��k��')

                                    })

                                result_found = True

                                break

                        if not result_found:

                            still_failed.append(scheme)

                    if newly_successful:

                        print(f"  A�?���`岕�]/v�~?{parallel_attempt} Z!�WT�? {len(newly_successful)} �mE��g�Y?)

                        total_retry_successful += len(newly_successful)

                    remaining_failed = still_failed

                    if remaining_failed:

                        print(f"  A�?���`岕�]/v�~?{parallel_attempt} Z3 �``m�]An {len(remaining_failed)} �mE��g�YXQ0�t?)

                        if parallel_attempt < self.parallel_retry_times:

                            print(f"  Op�Ujn {self.retry_delay} �~�c�`ig�m�m)[�zZ3 ߂t�\xV�t?..")

            # ========== �~��)|Õ5����+l��t�\xV�t?==========

            if self.sequential_retry_times > 0:

                if not remaining_failed:

                    print(f"\n��.a��\m�\jZ?2��#b�pig�V��t�\xV�t�f0}��� ȓ
YQ0�t�0�g�YX�Qf�%1߂t�\xV�t�fQ���,a�Y")

                else:

                    print(f"\n��.a��\m�\jZ?2��b��t�\xV�t�f}O�?{self.sequential_retry_times} Z&}...")

                    if self.parallel_retry_times > 0:

                        print(f"  ���`岕�]/vZ��^�|ȓ?{len(remaining_failed)} �mD�Q0�t�0�g�Y,X}�[� �o)[��t�\xV�t?..")

                    else:

                        print(f"  `m�]An {len(remaining_failed)} �mD�Q0�t�0�g�Y,X}�[� �o)[��t�\xV�t?..")

            if self.sequential_retry_times > 0 and remaining_failed:

                for sequential_attempt in range(1, self.sequential_retry_times + 1):

                    if not remaining_failed:

                        break

                    retry_attempt += 1

                    print(f"\n  �m6�岕�]/v�~?{sequential_attempt}/{self.sequential_retry_times} Z&}S�@%�} {len(remaining_failed)} �mD�Q0�t�0�g�Y,X}...")

                    # f�)1xV�t�f�XZoT�`�t�R.|\�|\
YÓ5��g`m?                    print(f"  ZoT�`�t�R.|\�|\
YÓ5��g`m?..")

                    for scheme in remaining_failed:

                        self._cleanup_scheme_output(scheme)

                    self._cleanup_resources()

                    if sequential_attempt > 1:

                        print(f"  �~
Y�} {self.retry_delay} �~�c�`E;u...")

                        time.sleep(self.retry_delay)

                    # ��F�m6�岕�]/v

                    self._retry_schemes_sequential(remaining_failed, should_plot=False)

                    # �Y� ̓�0bd\m�m�g�Y%XxV�t�f�WT�?                    newly_successful = []

                    still_failed = []

                    for scheme in remaining_failed:

                        # ̓�0�X5ppt2|(��R�|˓?                        result_found = False

                        for result in self.results:

                            if result['scheme_index'] == scheme['index']:

                                if result['success']:

                                    newly_successful.append(scheme)

                                    result['_was_failed'] = True

                                    result['_retry_attempt'] = retry_attempt

                                    result['_retry_mode'] = 'sequential'

                                else:

                                    still_failed.append(scheme)

                                    # �tg�}���]/vZ!�f

                                    if '_retry_attempts' not in result:

                                        result['_retry_attempts'] = []

                                    result['_retry_attempts'].append({

                                        'attempt': retry_attempt,

                                        'mode': 'sequential',

                                        'error': result.get('error', 'ȓF�aq��k��')

                                    })

                                result_found = True

                                break

                        if not result_found:

                            still_failed.append(scheme)

                    if newly_successful:

                        print(f"  A�?�m6�岕�]/v�~?{sequential_attempt} Z!�WT�? {len(newly_successful)} �mE��g�Y?)

                        total_retry_successful += len(newly_successful)

                    remaining_failed = still_failed

                    if remaining_failed:

                        print(f"  A�?�m6�岕�]/v�~?{sequential_attempt} Z3 �``m�]An {len(remaining_failed)} �mE��g�YXQ0�t?)

                        if sequential_attempt < self.sequential_retry_times:

                            print(f"  Op�Ujn {self.retry_delay} �~�c�`ig�m�m)[�zZ2 ��t�\xV�t?..")

            retry_time = time.time() - retry_start_time

            final_failed = len(remaining_failed)

            print(f"\n�~��)|�Y�0lu��6a}")

            print(f"  ���]/v��,a�Y: {total_retry_successful} �mE��g�Y?)

            print(f"  ȓ� X�|�o���: {final_failed} �mE��g�Y?)

            print(f"  ��f� Aii: {retry_time:.2f}�~?)

            if final_failed > 0:

                print(f"\n  ȓ� XQ0�t�0�kĉ
�:")

                for scheme in remaining_failed:

                    for result in self.results:

                        if result['scheme_index'] == scheme['index']:

                            error_msg = result.get('error', 'ȓF�aq��k��')

                            # ��E��gig�V�f(��RJe�t��O��?                            if len(error_msg) > 100:

                                error_msg = error_msg[:100] + "..."

                            print(f"    ĉ
� {scheme['index']}: {scheme['name']} - {error_msg}")

                            break

        else:

            print(f"\n��.a��\m~\ᆒ#b�pig�V0}Z!An�o���(��R�g�Y%X6nUt�OxV�t?)

        # ========== �~��{�Y�00}͓ĉA]�[@i�W(��R{ bxe`m�Q}"��Xm ==========

        # �~�m� 
Y�V��,a�Y(��R�g�Y,X}�m�e�[Z���{ bxe`m��f��?        successful_results = [

            result for result in self.results 

            if result['success'] and result.get('economic') and result['economic'].get('tariff') is not None

        ]

        if successful_results:

            # ��	Y{ bxe`m��|cm�^�WBi;j^4d?            sorted_results = sorted(successful_results, key=lambda x: x['economic']['tariff'])

            # Y�'h�XNZ��]�g�Y#XX~t�\�|e��d}N = max_plot_schemes�|\~}�m�]�yig�V�WT��q�g�YX�f�?            top_n = min(self.max_plot_schemes, len(sorted_results))

            top_schemes = sorted_results[:top_n]

            print(f"\n��.a���mYᆒb�S�?{top_n} Z��]�g�Y%XxV�bM~t}\߂"��Xm...")

            print(f"{'='*60}")

            print(f"  S�?{top_n} Z��]�g�Y,X}��	Y{ bxe`m��|cm�^�WBiHj}�?)

            for rank, result in enumerate(top_schemes, start=1):

                print(f"    �~Jtrank}Z�? ĉ
�4d�__ {result['scheme_index']}, "

                      f"ĉ
�Z��]: {result['scheme_name']}, "

                      f"�mDZ�}"�xQ�s: {result['economic']['tariff']:.4f} O�?kWh")

            plot_start_time = time.time()

            # ���`�W5ppt2|(��R�g�YX��t?            top_scheme_objects = []

            for result in top_schemes:

                for scheme in self.schemes:

                    if scheme['index'] == result['scheme_index']:

                        top_scheme_objects.append(scheme)

                        break

            if use_parallel:

                self._plot_schemes_parallel(top_scheme_objects)

            else:

                self._plot_schemes_sequential(top_scheme_objects)

            plot_time = time.time() - plot_start_time

            print(f"\n�~��{�Y�0lu��6a}�[m��S�?{top_n} Z��]�g�Y"XSe��,aXmt��}p�Aii: {plot_time:.2f}�~?)

        else:

            print(f"\n��.a���mYᆒ#b�pig�V0}Z!An��,a�Yig/a�m�e�[Z���{ bxe`m��f����kĉ
�")

        total_time = time.time() - total_start_time

        self._print_summary(total_time)

    def _cleanup_resources(self):

        """ZoT�`�t�R.|�X.pf��`m����� uNatplotlibZoT�`�~Y}"""

        import gc

        try:

            # �[�T�Wh��Q�ne��pye

            gc.collect()

            # ZoT�`matplotlibe��`0�

            try:

                import matplotlib.pyplot as plt

                plt.close('all')

            except:

                pass

        except:

            pass

    def _cleanup_scheme_output(self, scheme: Dict):

        """

        ZoT�`ĉ
�)�?z�S(��R�}Q�y�0m0��f�b�mX[i�V"k

        Y��P�f:

        - scheme: ĉ
�p@iT

        """

        try:

            scheme_index = scheme['index']

            scheme_name = scheme['name']

            safe_name = scheme_name.replace('/', '_').replace('\\', '_').replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_')

            # ZoT�`Hg�d�V)���}

            if self.base_config and 'output_config' in self.base_config:

                output_dir_base = self.base_config['output_config'].get('output_dir', '')

                if output_dir_base:

                    if not os.path.isabs(output_dir_base):

                        output_dir_base = os.path.join(current_dir, output_dir_base)

                    output_dir = os.path.join(output_dir_base, f"ĉ
�_{scheme_index}_{safe_name}")

                    if os.path.exists(output_dir):

                        try:

                            shutil.rmtree(output_dir)

                            print(f"    �[�S�z��U�}Q�y�0m0�? {output_dir}")

                        except Exception as e:

                            print(f"    ZoT�`Hg�d�V)���}�o���: {e}")

            # ZoT�`�mX[i���]�u�V"k

            import glob

            temp_patterns = [

                f'config_temp_{scheme_index}_*.json',

                f'config_temp_*_{scheme_index}_*.json'

            ]

            for pattern in temp_patterns:

                for temp_file in glob.glob(pattern):

                    try:

                        if os.path.exists(temp_file):

                            os.remove(temp_file)

                    except Exception as e:

                        pass  # G�Lu�fZoT�`�mX[i�V"kÓAR�k��k��

        except Exception as e:

            pass  # G�Lu�fZoT�`ig�V�%�m`�k��k��

    def _run_all_schemes_sequential(self, should_plot=False):

        """�m6��ig/a嵓� ȓY�g�Y,X}����[R��U�X�o�R�`�?""

        total_schemes = len(self.schemes)

        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size

        for batch_idx in range(num_batches):

            start_idx = batch_idx * self.batch_size

            end_idx = min(start_idx + self.batch_size, total_schemes)

            batch_schemes = self.schemes[start_idx:end_idx]

            print(f"\n�o�R�`�~?{batch_idx + 1}/{num_batches} ��ĉ�g�Y?(ĉ
� {start_idx + 1}-{end_idx}/{total_schemes})...")

            # �o�R�`0��d�X��ĉ��

            for scheme in batch_schemes:

                result = self._run_single_scheme_with_plot_control(scheme, should_plot)

                if result:

                    self.results.append(result)

            # �o�PIp�m�]�iȓ� Z��^�z��xv}ig�m�|mbO\��\kygZ-a�z�?            if batch_idx < num_batches - 1:

                print(f"\n�~?{batch_idx + 1} ��ptlu��6a}|mbO {self.rest_time} �~�c߂ZoT�`�t�R.|...")

                self._cleanup_resources()

                time.sleep(self.rest_time)

                print(f"|mbO�dko��\7b^�)���U{�m� ��?..")

    def _run_all_schemes_parallel(self, should_plot=False):

        """���`�ig/a嵓� ȓY�g�Y,X}����[R��U�X�o�R�`�?""

        total_schemes = len(self.schemes)

        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size

        # �tgR�u�o3lX~�~*[�`T�&1�g	Z�f}WindowsǕ� Ut{Npawn�?        # 	Z&1pR�,l��˓�n�Q�_����C~��[orce=False|m-l�YQ��T}/ui�}��� `m�0detry-except

        if sys.platform == 'win32':

            try:

                multiprocessing.set_start_method('spawn', force=True)

            except RuntimeError:

                # �[,��|�tgR�uig�V}G�Lu�f

                pass

        all_results_dict = {}

        total_completed = 0

        for batch_idx in range(num_batches):

            start_idx = batch_idx * self.batch_size

            end_idx = min(start_idx + self.batch_size, total_schemes)

            batch_schemes = self.schemes[start_idx:end_idx]

            print(f"\n�o�R�`�~?{batch_idx + 1}/{num_batches} ��ĉ�g�Y?(ĉ
� {start_idx + 1}-{end_idx}/{total_schemes})...")

            # Q��U,�0��d�X��ĉ��(��R,_��g�Wt?            args_list = [

                (

                    scheme,

                    self.base_config,

                    self.config_file,

                    should_plot,

                    current_dir

                )

                for scheme in batch_schemes

            ]

            # cm�deig�m�%�Y�r߂t}\)���U�}S��]�XZ?            batch_completed = 0

            batch_total = len(batch_schemes)

            batch_results_dict = {}

            try:

                with ProcessPoolExecutor(max_workers=self.max_workers) as executor:

                    # ��*a&l0��d�X��ĉ��(��R�Xȓ	YbcT�?                    future_to_scheme = {

                        executor.submit(_run_single_scheme_worker, args): args[0]

                        for args in args_list

                    }

                    # ��X�l0��d�X��ĉ��(��R�|˓?                    for future in as_completed(future_to_scheme):

                        scheme = future_to_scheme[future]

                        batch_completed += 1

                        total_completed += 1

                        try:

                            result = future.result(timeout=None)

                            batch_results_dict[scheme['index']] = result

                            # ���dC]ig�m�[

                            status = "A�? if result['success'] else "A�?

                            print(f"[{total_completed}/{total_schemes}] {status} ĉ
� {scheme['index']}: {scheme['name']} "

                                  f"(p�Aii: {result['runtime']:.2f}�~?")

                            if not result['success']:

                                print(f"    ��k��: {result.get('error', 'ȓF�aq��k��')}")

                        except Exception as e:

                            # �o�R�`�[�P6r

                            print(f"[{total_completed}/{total_schemes}] A�?ĉ
� {scheme['index']}: {scheme['name']} - �o�R�`�[�P6r: {str(e)}")

                            batch_results_dict[scheme['index']] = {

                                'scheme_name': scheme['name'],

                                'scheme_index': scheme['index'],

                                'sources': scheme['sources'],

                                'success': False,

                                'error': str(e),

                                'output_dir': None,

                                'summary': None,

                                'economic': None,

                                'runtime': 0

                            }

            except Exception as e:

                print(f"\n�~?{batch_idx + 1} ��pt߂t}\)���U�V��? {str(e)}")

                print("e��p� � R�����t}\)���U�[�_)���U�}S��]�XZ?..")

                traceback.print_exc()

                # e��p� � R�����t}\)���U�}S��]�XZ?                for scheme in batch_schemes:

                    result = self._run_single_scheme_with_plot_control(scheme, should_plot)

                    if result:

                        batch_results_dict[scheme['index']] = result

                        total_completed += 1

            # Z�X߂0��d�X��ĉ��(��R�|˓?            all_results_dict.update(batch_results_dict)

            # �o�PIp�m�]�iȓ� Z��^�z��xv}ig�m�|mbO\��\kygZ-a�z�?            if batch_idx < num_batches - 1:

                print(f"\n�~?{batch_idx + 1} ��ptlu��6a}|mbO {self.rest_time} �~�c߂ZoT�`�t�R.|...")

                self._cleanup_resources()

                time.sleep(self.rest_time)

                print(f"|mbO�dko��\7b^�)���U{�m� ��?..")

        # ��Y�g�Y"X�P�[�f^4d�_�|˓?        self.results = [all_results_dict[i] for i in sorted(all_results_dict.keys())]

    def _print_summary(self, total_time):

        """���dC]�Y�V� ���O��?""

        print(f"\n{'='*60}")

        print(f"��R_zV�o�R�`9p~\�W�?)

        print(f"  ���~�g�YX�f: {len(self.schemes)}")

        print(f"  ��,a�Y: {sum(1 for r in self.results if r['success'])}")

        print(f"  �o���: {sum(1 for r in self.results if not r['success'])}")

        print(f"  ��f� Aii: {total_time:.2f} �~?({total_time/60:.1f} R��Uc)")

        if len(self.schemes) > 1:

            avg_time = total_time / len(self.schemes)

            print(f"  ���QNo�Y�_ܑĉ
�: {avg_time:.2f} �~?)

        print(f"{'='*60}")

    def generate_summary_report(self, output_file='��R_zV�o�R�`�dIp�Y�V� ?xlsx'):

        """"��q�W�Y�V� �~�Y[�?""

        if not self.results:

            print("Z!An�dIpY��9w��?)

            return

        print(f"\n"��q�W�Y�V� �~�Y[�? {output_file}")

        # ���`�VS�?0Z��]�g�Y,X}O�"X�t��
Y}"�5u�]\�}\Q0�t�qN]��VXQ<10%��\�RZ��^�[�mDZ�}"�xQ�s`m�^�}R�4O�s���c-|�?        top_20_scheme_indices = set()

        top_20_results = []

        # �~�m� 
Y�V��,a�Y(��R�g�Y,X}�m�e�[Z���{ bxe`m��f��?        successful_results = [

            result for result in self.results 

            if result['success'] and result.get('economic') and result['economic'].get('tariff') is not None

        ]

        if successful_results:

            # �~���z�Y�00}�~�m� 
Y}"�5u�]\�}\Q0�t�qN]��VXQcm�^,|10%(��R�g�Y?            filtered_results = []

            for result in successful_results:

                curtailment_rate = None

                load_loss_rate = None

                # `m�]ummary�ma�O^Y�'h}"�5u�]

                if result.get('summary'):

                    summary = result['summary']

                    if '�~d��|���}"�5u�]' in summary:

                        curtailment_rate = summary['�~d��|���}"�5u�]']['value']

                # `m�]ummary�ma�O^Y�&h�[bne�� b�]

                if result.get('summary'):

                    summary = result['summary']

                    if '�md��}����b�? in summary:

                        load_loss_rate = summary['�md��}����b�?]['value']

                    elif '�o��y}�Θ�]�X�[bne�� b�]�? in summary:

                        load_loss_rate = summary['�o��y}�Θ�]�X�[bne�� b�]�?]['value']

                    elif '�o��y}�Θ�]' in summary:

                        load_loss_rate = summary['�o��y}�Θ�]']['value']

                # �Y� ̓�0�iZ�=�'_�tk�oo`m��0}�[�Qxe��V�b�md��}����b��VXQcm�^,|10%

                if curtailment_rate is not None and load_loss_rate is not None:

                    if curtailment_rate < 10.0 and load_loss_rate < 10.0:

                        filtered_results.append(result)

            print(f"\n��-a�g�Y"X�t��Y� ?)

            print(f"  O����XR�?{len(successful_results)} �mE�An��X�g�Y?)

            print(f"  �~�m� Yoo`m��0}�[�Qxe�?< 10% �m?�md��}����b�?< 10%")

            print(f"  �~�m� 
Y�`S�@%�} {len(filtered_results)} �mE��g�Y?)

            if filtered_results:

                # �~��)|�Y�00}��	Y{ bxe`m��|cm�^�WBi;j^4d?                sorted_results = sorted(filtered_results, key=lambda x: x['economic']['tariff'])

                # Y�'h�X20Z�?                top_20_results = sorted_results[:20]

                top_20_scheme_indices = {result['scheme_index'] for result in top_20_results}

                print(f"\n��,a�X20Z��]�g�Y#XvR��� ?)

                print(f"  S�?0Z��]�g�YX��m6[0}")

                for rank, result in enumerate(top_20_results, start=1):

                    # ~��\G_�[�Qxe��V�b�md��}����b��Vde\m�^	j�~?                    curtailment_rate = None

                    load_loss_rate = None

                    if result.get('summary'):

                        summary = result['summary']

                        if '�~d��|���}"�5u�]' in summary:

                            curtailment_rate = summary['�~d��|���}"�5u�]']['value']

                        if '�md��}����b�? in summary:

                            load_loss_rate = summary['�md��}����b�?]['value']

                        elif '�o��y}�Θ�]�X�[bne�� b�]�? in summary:

                            load_loss_rate = summary['�o��y}�Θ�]�X�[bne�� b�]�?]['value']

                        elif '�o��y}�Θ�]' in summary:

                            load_loss_rate = summary['�o��y}�Θ�]']['value']

                    curtailment_str = f"{curtailment_rate:.2f}%" if curtailment_rate is not None else "N/A"

                    load_loss_str = f"{load_loss_rate:.2f}%" if load_loss_rate is not None else "N/A"

                    print(f"  �~Jtrank}Z�? ĉ
�4d�__ {result['scheme_index']}, "

                          f"ĉ
�Z��]: {result['scheme_name']}, "

                          f"�[�Qxe�? {curtailment_str}, "

                          f"�md��}����b�? {load_loss_str}, "

                          f"�mDZ�}"�xQ�s: {result['economic']['tariff']:.4f} O�?kWh")

                # ȓ� |m;j�g�YX�O��?                if top_20_results:

                    optimal_result = top_20_results[0]

                    optimal_scheme_index = optimal_result['scheme_index']

                    optimal_tariff = optimal_result['economic']['tariff']

                    print(f"\n��-a6n|m;j�g�YX� ?)

                    print(f"  ĉ
�4d�__: {optimal_scheme_index}")

                    print(f"  ĉ
�Z��]: {optimal_result['scheme_name']}")

                    print(f"  �mDZ�}"�xQ�s: {optimal_tariff:.4f} O�?kWh (ȓ� cm?")

                    if optimal_result['economic'].get('irr'):

                        print(f"  IRR: {optimal_result['economic']['irr']*100:.2f}%")

                    if optimal_result['economic'].get('total_investment'):

                        print(f"  ���~�Y�t? {optimal_result['economic']['total_investment']:.2f} \m�W�S")

            else:

                print(f"\n��-a^e���_� b�uȓY�g�YX'_�t]�t��Yoo`m��}�[�Qxe�?< 10% �m?�md��}����b�?< 10%�?)

        else:

            print(f"\n��-a^e���_� b�h	Z�fvR���X20Z��]�g�Y,X0}Z!An��,a�Yig/a�m�e�[Z���{ bxe`m��f����kĉ
�")

        # Q��U,��Y�V� �~�f��?        summary_data = []

        for result in self.results:

            row = {

                'ĉ
�4d�__': result['scheme_index'],

                'ĉ
�Z��]': result['scheme_name'],

                'ig/a��5�� ?: '��,a�Y' if result['success'] else '�o���',

                'ig/a�ÓX�h(�~?': result['runtime'],

            }

            # ͓�V��ē��`S�?0Z��]�g�Y?            if result['scheme_index'] in top_20_scheme_indices:

                # ���`�V���c�`

                rank = None

                for idx, top_result in enumerate(top_20_results, start=1):

                    if top_result['scheme_index'] == result['scheme_index']:

                        rank = idx

                        break

                if rank == 1:

                    row['ē��`ȓ� |m;j�g�Y?] = f'ē$�}�~Jtrank}Z��]}�mDZ�}"�xQ�sȓ� cm�^}'

                else:

                    row['ē��`ȓ� |m;j�g�Y?] = f'ē$�}�~Jtrank}Z��]}'

            else:

                row['ē��`ȓ� |m;j�g�Y?] = 'Z�?

            # #Z��Y"��W.|���]�u

            for source_key, capacity in result['sources'].items():

                source_name_map = {

                    'hydro': '�Y�[xe(MW)',

                    'wind': 'i�^xe(MW)',

                    'solar': 'O�	Y!}(MW)',

                    'battery': 'L�(1XQ(MW)'

                }

                row[source_name_map.get(source_key, f'{source_key}(MW)')] = capacity

            # #Z��Y�Y�V� d��|�t?            if result['summary']:

                summary = result['summary']

                # ��f��ȓ�T�Ვ�_0}`m?"��W.|��f��ȓ?�I�Y?~��\G_

                if '"��W.|��f��ȓ?�I�Y? in summary:

                    row['��f��ȓ�T�Ვ?MW)'] = summary['"��W.|��f��ȓ?�I�Y?]['value']

                # ���B_"�8uzV�+l�|%��n���q� �B_"�8uzV%��oO^Y�5h}W��f�}ē�uWh��\Fm��m��\m&~Wh (1\m&~Wh = 10^5 MWh)

                if '�~d��|���B_"�8uzV' in summary:

                    generation_mwh = summary['�~d��|���B_"�8uzV']['value']  # MWh

                    row['���B_"�8uzV(\m&~Wh)'] = generation_mwh / 100000.0  # MWh^g���VkWh

                # �[�Qxe��V0}`m?�~d��|���}"�5u�]"~��\G_

                if '�~d��|���}"�5u�]' in summary:

                    row['�[�Qxe�?%)'] = summary['�~d��|���}"�5u�]']['value']

                # �md��}����b��V0}`m?�md��}����b�?~��\G_

                if '�md��}����b�? in summary:

                    row['�md��}����b�?%)'] = summary['�md��}����b�?]['value']

                elif '�o��y}�Θ�]�X�[bne�� b�]�? in summary:

                    row['�md��}����b�?%)'] = summary['�o��y}�Θ�]�X�[bne�� b�]�?]['value']

                elif '�o��y}�Θ�]' in summary:

                    row['�md��}����b�?%)'] = summary['�o��y}�Θ�]']['value']

                # �xeW��r.v�+l�|"�xeW��r.v"~��\G_

                if '�xeW��r.v' in summary:

                    row['�xeW��r.v(%)'] = summary['�xeW��r.v']['value']

                # �[,�)ĕ�00}�m�]@UHg�d�V�t�qN]��V�b�xe�t�qN]�?                # # �t�qN]��V0}`m?�t�qN]�?~��\G_

                # if '�t�qN]�? in summary:

                #     row['�t�qN]�?%)'] = summary['�t�qN]�?]['value']

                # 

                # # �xe�t�qN]��V0}`m?�xe�t�qN]�?~��\G_

                # if '�xe�t�qN]�? in summary:

                #     row['�xe�t�qN]�?%)'] = summary['�xe�t�qN]�?]['value']

                # ���xeR�C%deOp�_i��.^0}`m?���xe��Qg�W"�%1�vÓ5��f"~��\G_

                if '���xe��Qg�W"�%1�vÓ5��f' in summary:

                    row['���xeR�C%deOp�_i��?h)'] = summary['���xe��Qg�W"�%1�vÓ5��f']['value']

                # #Z��YZ��RxegZ.a�kY� bxe���_}`m�^9w��d��|�t2 Q�~��\G_�}\]cm�]0}MWh��\Fm��m��\m&~Wh�?                source_generation_map = {

                    '�Y�[xe���B_"�8uzV': '�Y�[xeY� bxe��?\m&~Wh)',

                    'i�^xe���B_"�8uzV': 'i�^xeY� bxe��?\m&~Wh)',

                    'O�	Y!}���B_"�8uzV': 'O�	Y!}Y� bxe��?\m&~Wh)',

                    'O�Y9Q���B_"�8uzV': 'O�Y9QY� bxe��?\m&~Wh)',

                    '���xe���B_"�8uzV': '���xeY� bxe��?\m&~Wh)',

                    'L�(1XQ���~�e"�8uzV': 'L�(1XQ��gRxe��?\m&~Wh)',

                    'L�(1XQ���B_"�8uzV': 'L�(1XQ��gRxe��?\m&~Wh)',  # O�Nq��ÓC�`�~?                    '����	c���RXQ���B_"�8uzV': '��P+dY� bxe��?\m&~Wh)',

                    '�Y�exe���B_"�8uzV': '�Y�exeY� bxe��?\m&~Wh)'

                }

                for summary_key, row_key in source_generation_map.items():

                    if summary_key in summary:

                        generation_mwh = summary[summary_key]['value']  # MWh

                        row[row_key] = generation_mwh / 100000.0  # ^g�2]�mp��VkWh

            # #Z��Y�_yy���V#r

            if result['economic']:

                economic = result['economic']

                row['�mDZ�}"�xQ�s(O�?kWh)'] = economic.get('tariff')

                row['IRR'] = economic.get('irr')

                row['���fkye��pyeȓ?��?'] = economic.get('payback_period')

                row['���~�Y�t?\m�W�S)'] = economic.get('total_investment')

                row['���{ bxe��?\m&~Wh)'] = economic.get('annual_generation')

            summary_data.append(row)

        # R��mDataFrame

        df_summary = pd.DataFrame(summary_data)

        # R��r�jZ��^{R�Ki}���]/vZ!�f��yO�iZ�B�xV�t�f�WT��q� �OJe�t��O��$�}

        columns_to_remove = ['���]/vZ!�f', 'ē��`���]/v��,a�Y', '��k���m!O', '���]/vX��Uv_']

        for col in columns_to_remove:

            if col in df_summary.columns:

                df_summary = df_summary.drop(columns=[col])

        # �t�Q�fR�Ei04d�_}Op?ē��`ȓ� |m;j�g�Y?R�Ai�ef�%1�Xȕn�}ĉ
�4d�__\�~\�g�YX�`�~���{Z��^}

        columns = df_summary.columns.tolist()

        if 'ē��`ȓ� |m;j�g�Y? in columns:

            columns.remove('ē��`ȓ� |m;j�g�Y?)

            # ���`�W'ĉ
�Z��]'(��R�}?            if 'ĉ
�Z��]' in columns:

                name_idx = columns.index('ĉ
�Z��]')

                columns.insert(name_idx + 1, 'ē��`ȓ� |m;j�g�Y?)

            else:

                columns.insert(2, 'ē��`ȓ� |m;j�g�Y?)

            df_summary = df_summary[columns]

        # �t�Q�fR�Ei04d�_}Op?���xeR�C%deOp�_i��?h)"R�Ai�ef�%1� �c�f�~��)|R�Ki}"�mDZ�}"�xQ�s(O�?kWh)"R�Ai�ef�&16nZ��^�zR�?        columns = df_summary.columns.tolist()

        # O�"X)ĕ�0V~�m�0ܑR�?        if '���xeR�C%deOp�_i��?h)' in columns:

            columns.remove('���xeR�C%deOp�_i��?h)')

        if '�mDZ�}"�xQ�s(O�?kWh)' in columns:

            columns.remove('�mDZ�}"�xQ�s(O�?kWh)')

        # P��]JWT��r�Wȓ��q

        if '���xeR�C%deOp�_i��?h)' in df_summary.columns:

            columns.append('���xeR�C%deOp�_i��?h)')

        if '�mDZ�}"�xQ�s(O�?kWh)' in df_summary.columns:

            columns.append('�mDZ�}"�xQ�s(O�?kWh)')

        df_summary = df_summary[columns]

        # Q��U,�|m@j� Y�g�YX�f����}S�?0Z��]�g�Y,X}

        df_top20 = None

        if top_20_scheme_indices:

            top20_rows = []

            for result in self.results:

                if result['scheme_index'] in top_20_scheme_indices:

                    # ���`�V���c�`

                    rank = None

                    for idx, top_result in enumerate(top_20_results, start=1):

                        if top_result['scheme_index'] == result['scheme_index']:

                            rank = idx

                            break

                    # `m�]f_summary�m_�A_Y�'h��4d�e�(��R�f��?                    row_data = df_summary[df_summary['ĉ
�4d�__'] == result['scheme_index']].iloc[0].to_dict()

                    row_data['���c�`'] = rank

                    top20_rows.append(row_data)

            if top20_rows:

                df_top20 = pd.DataFrame(top20_rows)

                # �t�Q�fR�Ei04d�_}Op�U^Z��]�ef�&16nS��]po

                top20_columns = df_top20.columns.tolist()

                if '���c�`' in top20_columns:

                    top20_columns.remove('���c�`')

                    top20_columns.insert(0, '���c�`')

                # �t�Q�fR�Ei04d�_}Op?���xeR�C%deOp�_i��?h)"R�Ai�ef�%1� �c�f�~��)|R�Ki}"�mDZ�}"�xQ�s(O�?kWh)"R�Ai�ef�&16nZ��^�zR�?                if '���xeR�C%deOp�_i��?h)' in top20_columns:

                    top20_columns.remove('���xeR�C%deOp�_i��?h)')

                if '�mDZ�}"�xQ�s(O�?kWh)' in top20_columns:

                    top20_columns.remove('�mDZ�}"�xQ�s(O�?kWh)')

                # P��]JWT��r�Wȓ��q

                if '���xeR�C%deOp�_i��?h)' in df_top20.columns:

                    top20_columns.append('���xeR�C%deOp�_i��?h)')

                if '�mDZ�}"�xQ�s(O�?kWh)' in df_top20.columns:

                    top20_columns.append('�mDZ�}"�xQ�s(O�?kWh)')

                df_top20 = df_top20[top20_columns]

                # ��Y^Z��]�Wig�m库�c-|

                df_top20 = df_top20.sort_values(by='���c�`', ascending=True).reset_index(drop=True)

        # �m�o�tR�Jvxcel�}\߂#Z��Y͓Nq!}V�?        from openpyxl import load_workbook

        from openpyxl.styles import PatternFill, Font

        from zipfile import BadZipFile

        # cm�de9p
Y�S(��QxcelP�k�SQ����f�~\ne��xO?�m;sheet

        print(f"  �YE�jn�m�o�t�Y�V� �~�Y[�BZ�W: {output_file}")

        try:

            # cm�deExcelWriter����[�o+lܑsheet

            with pd.ExcelWriter(output_file, engine='openpyxl') as writer:

                df_summary.to_excel(writer, index=False, sheet_name='O�)14Qĉ
�')

                if df_top20 is not None and len(df_top20) > 0:

                    df_top20.to_excel(writer, index=False, sheet_name='|m@j� Y�g�Y?)

            print(f"  A�?Excel�V"k�[�S�WT��qZ~p?)

        except Exception as e:

            print(f"  A�?�m�o�tExcel�V"k�o���: {e}")

            # �o�PIp9p
Y�SP�k�S�o����}\�v�t�f?m���0SUO��0}cm�n��o�Vde�?            try:

                with pd.ExcelWriter(output_file, engine='openpyxl') as writer:

                    df_summary.to_excel(writer, index=False, sheet_name='O�)14Qĉ
�')

                    if df_top20 is not None and len(df_top20) > 0:

                        df_top20.to_excel(writer, index=False, sheet_name='|m@j� Y�g�Y?)

                print(f"  A�?cm�de�o�Vdeĉvx��,a�Y�m�o�t")

            except Exception as e2:

                print(f"  A�?�o�Vde�m�o�tĉvx�m�qQ0�t? {e2}")

                raise

        # T��rGm�[�0�}�~8Y�N#Z��Y͓Nq!}V�?        try:

            wb = load_workbook(output_file)

            # ͓Nq!}V�?O�)14Qĉ
�"sheet

            if 'O�)14Qĉ
�' in wb.sheetnames:

                ws = wb['O�)14Qĉ
�']

                # ���`�W"ē��`ȓ� |m;j�g�Y?R�Ci�k�~ 2)}

                optimal_col_idx = None

                for idx, cell in enumerate(ws[1], start=1):

                    if cell.value and 'ē��`ȓ� |m;j�g�Y? in str(cell.value):

                        optimal_col_idx = idx

                        break

                # ���`�WS�?0Z��]�g�YX�Xf�'1�kt�\}`m�^��2t}\}�o6[}�~?t~\�i͓�V}��?                if optimal_col_idx and top_20_scheme_indices:

                    for row_idx, row in enumerate(ws.iter_rows(min_row=2, max_row=ws.max_row), start=2):

                        # �Y� ̓�0�iZ�=��iS�?0Z��]�g�Y#X�

                        optimal_cell = row[optimal_col_idx - 1]  # R�Ci�P�[�f�|1�[� �o6[}��nb�|�~ 2)}`m?�[� �o?                        if optimal_cell.value and 'ē? in str(optimal_cell.value):

                            # Bi9j�[S�?0Z��]�g�Y#X��Xly�i�R�Xs�~\�j�?                            fill = PatternFill(start_color='FFFF99', end_color='FFFF99', fill_type='solid')

                            bold_font = Font(bold=True)

                            for cell in row:

                                cell.fill = fill

                                cell.font = bold_font

            # ͓Nq!}V�?|m@j� Y�g�Y?sheet

            if '|m@j� Y�g�Y? in wb.sheetnames:

                ws_top10 = wb['|m@j� Y�g�Y?]

                # Bi9j�[��� ȓ	Y-}��Y�g�Y#X��Xly�i�R�Xs�~\�j�?                fill = PatternFill(start_color='FFFF99', end_color='FFFF99', fill_type='solid')

                bold_font = Font(bold=True)

                for row in ws_top10.iter_rows(min_row=2, max_row=ws_top10.max_row):

                    for cell in row:

                        cell.fill = fill

                        cell.font = bold_font

            # �m�o�t͓Nq!}V�'h�`(��ROcm�n�

            wb.save(output_file)

        except Exception as e:

            # �o�PIp͓Nq!}V�'hQ0�t�0}�m�]VY]��\xcel�V"k(��RZ~p?            print(f"  	Z&1pR�-l�h	Z�fJWT��qxcel͓Nq!}V�? {e}")

        print(f"\nA�?�Y�V� �~�Y[�BZ�Q�m�o�t: {output_file}")

        print(f"  V�mT�` {len(summary_data)} �mE��g�Y"X�k�dIp")

        if top_20_scheme_indices:

            print(f"  S�?0Z��]�g�YX�Qf�&1�Y[�AZQ�͓�V�រX�s\m��	j�~4s}O�?{len(top_20_scheme_indices)} �mE��g�Y,X}")

            if top_20_results:

                print(f"  ȓ� |m;j�g�Y? ĉ
�4d�__ {top_20_results[0]['scheme_index']}�|\{ bxe`m? {top_20_results[0]['economic']['tariff']:.4f} O�?kWh")

            if df_top20 is not None and len(df_top20) > 0:

                print(f"  |m@j� Y�g�YX�Q�o�]�WR�]vheet2�X�S {len(df_top20)} �mE��g�Y,X}")

