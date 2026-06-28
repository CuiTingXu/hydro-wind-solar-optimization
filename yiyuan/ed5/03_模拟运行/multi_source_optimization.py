"""
多电源优化调度模型
支持8种电源：水电、风电、光伏、火电、储能、抽水蓄能、气电、光热

电源分类：
- 可再生能源（优先上网）：风电、光伏、光热
- 基荷电源（固定出力）：火电
- 调节电源（可调度）：水能、抽水蓄能、储能、气电（共4类）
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
        
        # 如果模块未导入，尝试使用 importlib 动态导入
        try:
            import importlib.util
            from pathlib import Path
            # 尝试从 01_SOP计算 目录导入 main.py
            current_file = Path(__file__)
            sop_dir = current_file.parent.parent / '01_SOP计算'
            sop_main_path = sop_dir / 'main.py'
            if sop_main_path.exists():
                spec = importlib.util.spec_from_file_location("sop_main", sop_main_path)
                if spec and spec.loader:
                    sop_main = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(sop_main)
                    if hasattr(sop_main, 'Nmax1'):
                        return getattr(sop_main, 'Nmax1')
        except (ImportError, AttributeError, Exception):
            pass
            
    except (ImportError, AttributeError):
        pass
    
    # 如果所有方法都失败，返回默认值
    return 260.0

def _set_Nmax1(value):
    """
    设置全局 Nmax1 值（由 MultiSourceOptimization 类调用）
    """
    global _global_Nmax1
    _global_Nmax1 = value

# 导入曲线转换器（用于将峰谷比曲线转换为分配系数）
try:
    # 尝试从相对路径导入
    utils_path = os.path.join(os.path.dirname(__file__), '..', '02_输电曲线确定', 'utils')
    if utils_path not in sys.path:
        sys.path.insert(0, utils_path)
    from 曲线转换器 import peak_valley_to_allocation_coefficient
except ImportError:
    try:
        # 尝试使用importlib动态导入（避免中文包名语法错误）
        # 获取项目根目录
        current_dir = os.path.dirname(os.path.abspath(__file__))
        project_root = os.path.dirname(os.path.dirname(current_dir))
        # 添加项目根目录到sys.path
        if project_root not in sys.path:
            sys.path.insert(0, project_root)
        # 动态导入模块
        module_path = os.path.join(project_root, '封装程序', '02_输电曲线确定', 'utils', '曲线转换器.py')
        if os.path.exists(module_path):
            spec = importlib.util.spec_from_file_location("曲线转换器", module_path)
            curve_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(curve_module)
            peak_valley_to_allocation_coefficient = curve_module.peak_valley_to_allocation_coefficient
        else:
            raise ImportError("无法找到曲线转换器模块")
    except (ImportError, AttributeError, Exception):
        # 如果都失败，定义本地函数
        def peak_valley_to_allocation_coefficient(peak_valley_curve: np.ndarray) -> np.ndarray:
            """将峰谷比曲线转换为能量分配系数"""
            curve_sum = np.sum(peak_valley_curve)
            if curve_sum <= 0:
                return np.ones_like(peak_valley_curve) / len(peak_valley_curve)
            return peak_valley_curve / curve_sum


def chazhi1(x, y, x0):
    """
    线性插值函数（从SOP程序复制）
    
    参数:
        x: 已知x值数组
        y: 已知y值数组
        x0: 待插值的x值（可以是标量或数组）
    
    返回:
        z: 插值结果
    """
    x = np.array(x)
    y = np.array(y)
    x0 = np.array(x0) if isinstance(x0, (list, np.ndarray)) else np.array([x0])
    
    mm = len(x)
    nn = len(x0)
    z = np.zeros(nn)
    
    for jj in range(nn):
        xc = x0[jj]
        if xc <= np.min(x):
            z[jj] = np.min(y)
            continue
        if xc >= np.max(x):
            z[jj] = np.max(y)
            continue
        
        for ii in range(mm - 1):
            if xc == x[ii]:
                z[jj] = y[ii]
                break
            elif x[ii] < xc < x[ii + 1]:
                z[jj] = y[ii] * (x[ii + 1] - xc) / (x[ii + 1] - x[ii]) + \
                        y[ii + 1] * (xc - x[ii]) / (x[ii + 1] - x[ii])
                break
    
    return z[0] if len(z) == 1 else z


class MultiSourceOptimization:
    """多电源优化调度模型"""
    
    def __init__(self, 
                 power_sources_config: Dict,
                 monthly_hydro_generation: Optional[np.ndarray] = None,
                 monthly_inflow: Optional[np.ndarray] = None,
                 wind_power: Optional[np.ndarray] = None,
                 solar_power: Optional[np.ndarray] = None,
                 csp_power: Optional[np.ndarray] = None,
                 reservoir_params: Optional[Dict] = None,
                 typical_day_curve: Optional[np.ndarray] = None,
                 seasonal_curves: Optional[Dict[str, np.ndarray]] = None,
                 hourly_transmission_curve: Optional[np.ndarray] = None,
                 curve_type: str = 'three_segment',
                 dispatch_priority: Optional[List[str]] = None):
        """
        初始化多电源优化模型
        
        参数:
        - power_sources_config: 电源配置字典，包含8种电源的配置
        - monthly_hydro_generation: 月尺度水电发电量 (12个月，MWh)，仅当启用水电时使用
        - monthly_inflow: 月尺度入库流量 (12个月，m³/s)，仅当启用水电时使用
        - wind_power: 小时尺度风电出力 (8760小时，万kW)
        - solar_power: 小时尺度光伏出力 (8760小时，万kW)
        - csp_power: 小时尺度光热出力 (8760小时，万kW)
        - reservoir_params: 水库参数字典（仅当启用水电时使用）
        - typical_day_curve: 典型日输电曲线 (24小时，峰谷比) - 向后兼容
        - seasonal_curves: 季节性曲线字典，包含 'summer' 和 'winter' 键，每个值为24小时曲线
                          - 春季(3-5月)和冬季(12-2月)使用冬季曲线
                          - 夏季(6-8月)和秋季(9-11月)使用夏季曲线
        - hourly_transmission_curve: 8760小时的每日输电曲线 (万kW)，如果提供则优先使用，忽略seasonal_curves和typical_day_curve
        - curve_type: 曲线类型，'three_segment' 或 'five_segment'
        """
        self.power_sources_config = power_sources_config
        self.monthly_hydro_generation = monthly_hydro_generation
        self.monthly_inflow = monthly_inflow
        self.wind_power = wind_power
        self.solar_power = solar_power
        self.csp_power = csp_power
        self.reservoir_params = reservoir_params
        self.curve_type = curve_type
        
        # 时间参数（需要在使用前初始化）
        self.hours_per_year = 8760
        self.hours_per_day = 24
        self.days_per_year = 365
        
        # 处理曲线数据：优先使用hourly_transmission_curve，其次seasonal_curves，最后typical_day_curve
        if hourly_transmission_curve is not None:
            if len(hourly_transmission_curve) != self.hours_per_year:
                raise ValueError(f"hourly_transmission_curve 必须为{self.hours_per_year}小时")
            self.use_hourly_curve = True
            self.hourly_transmission_curve = hourly_transmission_curve
            self.use_seasonal_curves = False
            self.seasonal_curves = None
            self.typical_day_curve = None
        elif seasonal_curves is not None:
            self.use_hourly_curve = False
            self.hourly_transmission_curve = None
            self.use_seasonal_curves = True
            self.seasonal_curves = seasonal_curves
            self.typical_day_curve = None
            # 验证季节性曲线
            if 'summer' not in seasonal_curves or 'winter' not in seasonal_curves:
                raise ValueError("seasonal_curves 必须包含 'summer' 和 'winter' 键")
            if len(seasonal_curves['summer']) != 24 or len(seasonal_curves['winter']) != 24:
                raise ValueError("季节性曲线必须为24小时")
        else:
            self.use_hourly_curve = False
            self.hourly_transmission_curve = None
            self.use_seasonal_curves = False
            self.seasonal_curves = None
            self.typical_day_curve = typical_day_curve
        
        # 检查启用的电源
        self.enabled_sources = [name for name, config in power_sources_config.items() 
                               if config.get('enabled', False)]
        
        # 电源上网优先级（优先级高的先上网，优先级低的先弃电）
        # 默认优先级：风电 > 光伏 > 光热 > 水电 > 储能 > 抽水蓄能 > 气电 > 火电
        if dispatch_priority is None:
            # 只包含启用的电源，按默认顺序
            default_priority = ['wind', 'solar', 'csp', 'hydro', 'battery', 'pumped_storage', 'gas', 'thermal']
            dispatch_priority = [s for s in default_priority if s in self.enabled_sources]
        else:
            # 如果提供了 dispatch_priority，自动过滤掉未启用的电源，保持原有顺序
            original_priority = dispatch_priority.copy()
            dispatch_priority = [s for s in dispatch_priority if s in self.enabled_sources]
            if len(dispatch_priority) != len(original_priority):
                removed = [s for s in original_priority if s not in self.enabled_sources]
                print(f"⚠️  警告: dispatch_priority 中包含未启用的电源 {removed}，已自动过滤")
        self.dispatch_priority = dispatch_priority
        
        # 加载ZV和ZQ曲线（如果启用水电）
        self.zv_curve = None
        self.zq_curve = None
        if 'hydro' in self.enabled_sources and reservoir_params:
            self._load_reservoir_curves()
            # 从 reservoir_params 获取装机容量并设置全局 Nmax1
            if 'installed_capacity' in reservoir_params:
                installed_capacity = reservoir_params['installed_capacity']
                _set_Nmax1(installed_capacity)
                print(f"[优化模型] 从 reservoir_params 获取水电装机容量: {installed_capacity:.2f} 万kW")
            else:
                print(f"[优化模型] 警告: reservoir_params 中未找到 installed_capacity，使用默认值或从 main 模块获取")
        
        # 验证输入数据
        self._validate_inputs()
        
        # 初始化结果存储
        self.results = {}
        self.channel_demand = None
        
    def _validate_inputs(self):
        """验证输入数据的有效性"""
        if 'hydro' in self.enabled_sources:
            assert self.monthly_hydro_generation is not None, "启用水电时必须提供月尺度水电发电量"
            assert len(self.monthly_hydro_generation) == 12, "月尺度水电发电量必须为12个月"
            assert self.reservoir_params is not None, "启用水电时必须提供水库参数"
        
        if 'wind' in self.enabled_sources:
            assert self.wind_power is not None, "启用风电时必须提供风电出力数据"
            assert len(self.wind_power) == self.hours_per_year, f"风电出力必须为{self.hours_per_year}小时"
        
        if 'solar' in self.enabled_sources:
            assert self.solar_power is not None, "启用光伏时必须提供光伏出力数据"
            assert len(self.solar_power) == self.hours_per_year, f"光伏出力必须为{self.hours_per_year}小时"
        
        if 'csp' in self.enabled_sources:
            assert self.csp_power is not None, "启用光热时必须提供光热出力数据"
            assert len(self.csp_power) == self.hours_per_year, f"光热出力必须为{self.hours_per_year}小时"
        
        if self.use_hourly_curve:
            assert self.hourly_transmission_curve is not None, "必须提供8760小时输电曲线"
            assert len(self.hourly_transmission_curve) == self.hours_per_year, f"8760小时曲线必须为{self.hours_per_year}小时"
        elif self.use_seasonal_curves:
            assert 'summer' in self.seasonal_curves and 'winter' in self.seasonal_curves, \
                "季节性曲线必须包含 'summer' 和 'winter'"
            assert len(self.seasonal_curves['summer']) == 24, "夏季曲线必须为24小时"
            assert len(self.seasonal_curves['winter']) == 24, "冬季曲线必须为24小时"
        else:
            assert self.typical_day_curve is not None, "必须提供典型日输电曲线、季节性曲线或8760小时曲线"
            assert len(self.typical_day_curve) == 24, "典型日输电曲线必须为24小时"
        
        if len(self.enabled_sources) == 0:
            raise ValueError("至少需要启用一种电源")
    
    def _load_reservoir_curves(self):
        """加载ZV和ZQ曲线数据"""
        if not self.reservoir_params:
            return
            
        zv_file = self.reservoir_params.get('zv_curve_file')
        zq_file = self.reservoir_params.get('zq_curve_file')
        
        if zv_file and os.path.exists(zv_file):
            try:
                self.zv_curve = np.loadtxt(zv_file)
                print(f"✅ 成功加载ZV曲线: {zv_file}")
            except Exception as e:
                print(f"⚠️ 加载ZV曲线失败: {e}，将使用简化方法")
                self.zv_curve = None
        
        if zq_file and os.path.exists(zq_file):
            try:
                self.zq_curve = np.loadtxt(zq_file)
                print(f"✅ 成功加载ZQ曲线: {zq_file}")
            except Exception as e:
                print(f"⚠️ 加载ZQ曲线失败: {e}")
                self.zq_curve = None
    
    def _get_monthly_hours(self) -> List[int]:
        """获取每个月的天数（8760小时，365天）"""
        days_in_month = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        hours = [d * 24 for d in days_in_month]
        total_hours = sum(hours)
        if total_hours != self.hours_per_year:
            hours[-1] = self.hours_per_year - sum(hours[:-1])
        return hours
    
    def _expand_typical_day_curve(self) -> np.ndarray:
        """
        将典型日曲线扩展为8760小时（365天）
        
        如果使用8760小时曲线，直接返回
        如果使用季节性曲线：
        - 春季(3-5月)和冬季(12-2月)使用冬季曲线
        - 夏季(6-8月)和秋季(9-11月)使用夏季曲线
        """
        if self.use_hourly_curve:
            return self.hourly_transmission_curve.copy()
        elif self.use_seasonal_curves:
            # 使用季节性曲线，根据月份选择
            expanded_curve = np.zeros(self.hours_per_year)
            monthly_hours = self._get_monthly_hours()
            
            hour_idx = 0
            for month in range(12):
                month_hours = monthly_hours[month]
                month_end = min(hour_idx + month_hours, self.hours_per_year)
                
                # 确定该月使用的曲线
                # 月份索引：0=1月, 1=2月, ..., 11=12月
                # 春季(3-5月): month=2,3,4 -> 使用冬季曲线
                # 夏季(6-8月): month=5,6,7 -> 使用夏季曲线
                # 秋季(9-11月): month=8,9,10 -> 使用夏季曲线
                # 冬季(12-2月): month=11,0,1 -> 使用冬季曲线
                if month in [2, 3, 4]:  # 春季(3-5月)
                    curve = self.seasonal_curves['winter']
                elif month in [5, 6, 7]:  # 夏季(6-8月)
                    curve = self.seasonal_curves['summer']
                elif month in [8, 9, 10]:  # 秋季(9-11月)
                    curve = self.seasonal_curves['summer']
                else:  # 冬季(12-2月): month in [11, 0, 1]
                    curve = self.seasonal_curves['winter']
                
                # 将该月的曲线复制到对应时间段
                days_in_month = month_hours // 24
                remaining_hours = month_hours % 24
                
                # 复制完整天数
                for day in range(days_in_month):
                    start_hour = hour_idx + day * 24
                    end_hour = start_hour + 24
                    if end_hour <= self.hours_per_year:
                        expanded_curve[start_hour:end_hour] = curve
                
                # 处理剩余小时
                if remaining_hours > 0:
                    start_hour = hour_idx + days_in_month * 24
                    end_hour = min(start_hour + remaining_hours, self.hours_per_year)
                    expanded_curve[start_hour:end_hour] = curve[:end_hour - start_hour]
                
                hour_idx += month_hours
            
            return expanded_curve
        else:
            # 使用单一曲线（向后兼容）
            expanded_curve = np.tile(self.typical_day_curve, self.days_per_year)
            if len(expanded_curve) > self.hours_per_year:
                expanded_curve = expanded_curve[:self.hours_per_year]
            elif len(expanded_curve) < self.hours_per_year:
                remaining_hours = self.hours_per_year - len(expanded_curve)
                expanded_curve = np.concatenate([expanded_curve, self.typical_day_curve[:remaining_hours]])
            return expanded_curve
    
    def optimize_with_hydro(self, method: str = 'highs') -> Dict:
        """
        使用线性规划优化（启用水电时）
        
        调节电源包括：水能、抽水蓄能、储能、气电（共4类）
        火电作为基荷电源，固定出力，不属于调节电源
        
        参数:
        - method: 求解方法
        
        返回:
        - 优化结果字典
        """
        n_vars = self.hours_per_year
        
        # 目标函数：最大化系统总发电量
        c = -np.ones(n_vars)
        
        # 约束条件
        A_ub = []
        b_ub = []
        A_eq = []
        b_eq = []
        
        # 水电出力上下界
        # 使用 Nmax1 作为水电出力上限，而不是 reservoir_params['installed_capacity']
        # 因为 Nmax1 是参数编辑器中设置的实际水电装机容量
        max_hydro = _get_Nmax1()
        min_hydro = 0
        
        # 月尺度水电发电量约束
        monthly_hours = self._get_monthly_hours()
        hour_idx = 0
        for month in range(12):
            month_hours = monthly_hours[month]
            month_constraint = np.zeros(n_vars)
            month_end_idx = min(hour_idx + month_hours, n_vars)
            month_constraint[hour_idx:month_end_idx] = 1
            A_eq.append(month_constraint)
            b_eq.append(self.monthly_hydro_generation[month])
            hour_idx += month_hours
            if hour_idx >= n_vars:
                break
        
        # 计算通道需求曲线
        # 通道需求应该直接基于最终输电曲线（expanded_curve），不应因水电约束而改变
        expanded_curve = self._expand_typical_day_curve()
        monthly_hours = self._get_monthly_hours()
        
        # 计算火电固定出力（作为基荷电源）
        thermal_fixed_output = 0
        if 'thermal' in self.enabled_sources:
            thermal_config = self.power_sources_config.get('thermal', {})
            thermal_power = thermal_config.get('installed_capacity', 0)
            thermal_regulation_factor = thermal_config.get('regulation_factor', 0.4)
            thermal_fixed_output = thermal_power * thermal_regulation_factor  # 固定出力 = 容量 × 调节参数
            print(f"[火电基荷] 装机容量: {thermal_power:.2f} 万kW, 出力系数: {thermal_regulation_factor:.2f}, 固定出力: {thermal_fixed_output:.2f} 万kW (全年不变)")
        
        # 计算可再生能源出力（按dispatch_priority优先级顺序计算实际上网量）
        # 注意：这里计算的是实际上网量，不是理论出力
        # 优先级高的先上网，优先级低的先弃电
        renewable_sources = ['wind', 'solar', 'csp']
        # 按dispatch_priority排序可再生能源（优先级高的在前）
        renewable_sources_in_priority = [s for s in self.dispatch_priority if s in renewable_sources]
        # 添加未在优先级列表中的其他可再生能源（如果有）
        remaining_renewable = [s for s in renewable_sources if s not in renewable_sources_in_priority]
        renewable_sources_ordered = renewable_sources_in_priority + remaining_renewable
        
        # 按优先级顺序计算可再生能源实际上网量（用于计算水电需求）
        renewable_online = np.zeros(n_vars)
        remaining_demand_for_renewable = expanded_curve.copy()  # 通道需求
        renewable_power_map = {}  # 存储各可再生能源的理论出力
        
        for source in renewable_sources_ordered:
            if source in self.enabled_sources:
                if source == 'wind' and self.wind_power is not None:
                    renewable_power_map['wind'] = self.wind_power
                    source_online = np.minimum(self.wind_power, remaining_demand_for_renewable)
                    renewable_online += source_online
                    remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - source_online)
                elif source == 'solar' and self.solar_power is not None:
                    renewable_power_map['solar'] = self.solar_power
                    source_online = np.minimum(self.solar_power, remaining_demand_for_renewable)
                    renewable_online += source_online
                    remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - source_online)
                elif source == 'csp' and self.csp_power is not None:
                    renewable_power_map['csp'] = self.csp_power
                    source_online = np.minimum(self.csp_power, remaining_demand_for_renewable)
                    renewable_online += source_online
                    remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - source_online)
        
        # 使用实际上网量计算可再生能源出力（用于后续计算）
        renewable_power = renewable_online
        
        # 通道需求 = 最终输电曲线（expanded_curve直接就是通道需求，单位：万kW）
        # expanded_curve已经是从最终输电曲线文件中读取的8760小时出力曲线
        channel_demand_hourly = expanded_curve.copy()
        
        # 验证通道需求 >= 火电固定出力（如果启用了火电）
        if 'thermal' in self.enabled_sources and thermal_fixed_output > 0:
            min_channel_demand = np.min(channel_demand_hourly)
            if min_channel_demand < thermal_fixed_output - 1e-6:  # 允许小的数值误差
                # 如果通道需求小于火电固定出力，需要调整
                # 确保通道需求至少等于火电固定出力
                adjustment = thermal_fixed_output - min_channel_demand
                channel_demand_hourly = channel_demand_hourly + adjustment
                print(f"警告：通道需求最小值({min_channel_demand:.2f} 万kW)小于火电固定出力({thermal_fixed_output:.2f} 万kW)，已调整通道需求。")
        
        # 计算水电需求约束（用于添加优化约束）
        # 水电需求 = max(0, 通道需求 - 可再生能源 - 火电固定出力)
        # 但水电出力还要受月发电量约束限制
        # 注意：只有在启用水电时才计算水电需求
        if 'hydro' in self.enabled_sources:
            required_hydro_hourly = np.maximum(0, channel_demand_hourly - renewable_power - thermal_fixed_output)
            required_hydro_hourly = np.minimum(required_hydro_hourly, max_hydro)
        else:
            # 如果水电未启用，水电需求为0
            required_hydro_hourly = np.zeros(n_vars)
        
        # 按月份调整水电需求，确保不超过月发电量约束（仅在启用水电时）
        if 'hydro' in self.enabled_sources and self.monthly_hydro_generation is not None:
            hour_idx = 0
            for month in range(12):
                month_hours = monthly_hours[month]
                month_start = hour_idx
                month_end = min(hour_idx + month_hours, n_vars)
                month_total_allowed = self.monthly_hydro_generation[month]
                month_total_required = np.sum(required_hydro_hourly[month_start:month_end])
                
                # 如果水电需求超过允许值，按比例缩放水电需求（但不改变通道需求）
                if month_total_required > month_total_allowed + 1e-6:
                    scale_factor = month_total_allowed / month_total_required
                    required_hydro_hourly[month_start:month_end] *= scale_factor
                
                hour_idx += month_hours
                if hour_idx >= n_vars:
                    break
        
        # 添加输电曲线约束（仅在启用水电时）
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
            
        A_eq = np.array(A_eq)
        b_eq = np.array(b_eq)
        
        bounds = [(min_hydro, max_hydro)] * n_vars
        
        # 求解线性规划
        try:
            result = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                           bounds=bounds, method=method)
            
            if result.success:
                hydro_power = result.x
                # 获取 Nmax1 值
                Nmax1 = _get_Nmax1()
                
                # 严格限制水电出力在 [0, Nmax1] 范围内（使用 np.clip 确保绝对不超过）
                # 即使求解器由于数值误差导致略微超过边界，也要强制限制
                hydro_power = np.clip(hydro_power, 0.0, Nmax1)
                
                # 检查是否有超出范围的值（用于警告）
                if np.any(hydro_power < -1e-6):  # 允许小的数值误差
                    print(f"警告：检测到负的水电出力，已修正为0。最小值: {np.min(result.x):.2f} 万kW")
                if np.any(result.x > Nmax1 + 1e-6):  # 允许小的数值误差
                    max_original = np.max(result.x)
                    print(f"警告：检测到水电出力超过 Nmax1({Nmax1:.2f} 万kW)，已修正。原始最大值: {max_original:.2f} 万kW，修正后最大值: {np.max(hydro_power):.2f} 万kW")
                
                self.results['hydro'] = hydro_power
                self.channel_demand = channel_demand_hourly
                
                # 先计算火电固定出力（如果需要用于验证）
                thermal_config = self.power_sources_config.get('thermal', {})
                if 'thermal' in self.enabled_sources:
                    thermal_power = thermal_config.get('installed_capacity', 0)
                    thermal_regulation_factor = thermal_config.get('regulation_factor', 0.4)
                    thermal_fixed_output = thermal_power * thermal_regulation_factor  # 固定出力 = 容量 × 调节参数
                else:
                    thermal_fixed_output = 0
                
                # 验证通道需求 >= 火电固定出力（如果启用了火电）
                if 'thermal' in self.enabled_sources and thermal_fixed_output > 0:
                    min_channel_demand = np.min(self.channel_demand)
                    if min_channel_demand < thermal_fixed_output - 1e-6:  # 允许小的数值误差
                        # 如果通道需求小于火电固定出力，需要调整
                        # 确保通道需求至少等于火电固定出力
                        adjustment = thermal_fixed_output - min_channel_demand
                        self.channel_demand = self.channel_demand + adjustment
                        print(f"警告：通道需求最小值({min_channel_demand:.2f} 万kW)小于火电固定出力({thermal_fixed_output:.2f} 万kW)，已调整通道需求。")
                
                # 存储可再生能源出力（按dispatch_priority优先级顺序计算实际上网量）
                # 优先级高的先上网，优先级低的先弃电
                renewable_sources = ['wind', 'solar', 'csp']
                # 按dispatch_priority排序可再生能源（优先级高的在前）
                renewable_sources_in_priority = [s for s in self.dispatch_priority if s in renewable_sources]
                # 添加未在优先级列表中的其他可再生能源（如果有）
                remaining_renewable = [s for s in renewable_sources if s not in renewable_sources_in_priority]
                renewable_sources_ordered = renewable_sources_in_priority + remaining_renewable
                
                # 按优先级顺序计算可再生能源实际上网量
                remaining_demand_for_renewable = channel_demand_hourly.copy()
                for source in renewable_sources_ordered:
                    if source in self.enabled_sources:
                        if source == 'wind' and self.wind_power is not None:
                            self.results['wind'] = np.minimum(self.wind_power, remaining_demand_for_renewable)
                            remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - self.results['wind'])
                        elif source == 'solar' and self.solar_power is not None:
                            self.results['solar'] = np.minimum(self.solar_power, remaining_demand_for_renewable)
                            remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - self.results['solar'])
                        elif source == 'csp' and self.csp_power is not None:
                            self.results['csp'] = np.minimum(self.csp_power, remaining_demand_for_renewable)
                            remaining_demand_for_renewable = np.maximum(0, remaining_demand_for_renewable - self.results['csp'])
                
                # 计算调节电源出力（水能、抽水蓄能、储能、气电）
                # 注意：火电作为基荷电源，固定出力，不属于调节电源
                # 计算剩余需求 = 通道需求 - 水电 - 可再生能源实际上网量
                renewable_power = np.zeros(self.hours_per_year)
                if 'wind' in self.results:
                    renewable_power += self.results['wind']
                if 'solar' in self.results:
                    renewable_power += self.results['solar']
                if 'csp' in self.results:
                    renewable_power += self.results['csp']
                
                # 火电作为基荷电源，始终以固定出力运行（不受通道需求限制）
                if 'thermal' in self.enabled_sources:
                    # 火电始终以固定出力运行，不受通道需求限制
                    self.results['thermal'] = np.full(self.hours_per_year, thermal_fixed_output)
                    # 验证火电出力是否全年不变
                    if len(np.unique(self.results['thermal'])) == 1:
                        print(f"[火电基荷验证] 火电出力已设置为全年固定值: {thermal_fixed_output:.2f} 万kW (8760小时)")
                    else:
                        print(f"警告：火电出力不是全年固定值！最小值: {np.min(self.results['thermal']):.2f} 万kW, 最大值: {np.max(self.results['thermal']):.2f} 万kW")
                else:
                    self.results['thermal'] = np.zeros(self.hours_per_year)
                
                # 计算剩余需求（扣除水电、可再生能源和火电固定出力）
                remaining_demand = np.maximum(0, channel_demand_hourly - hydro_power - renewable_power - self.results['thermal'])
                
                # 计算可再生能源实际出力（用于计算多余电量）
                # 注意：这里使用理论出力，不是实际上网量，用于计算弃电量
                renewable_power_hourly = np.zeros(self.hours_per_year)
                if 'wind' in self.enabled_sources and self.wind_power is not None:
                    renewable_power_hourly += self.wind_power
                if 'solar' in self.enabled_sources and self.solar_power is not None:
                    renewable_power_hourly += self.solar_power
                if 'csp' in self.enabled_sources and self.csp_power is not None:
                    renewable_power_hourly += self.csp_power
                
                # 储能参数（单位：功率-万kW，容量-万kWh）
                battery_config = self.power_sources_config.get('battery', {})
                battery_capacity = battery_config.get('energy_capacity', 0)  # 万kWh
                battery_power = battery_config.get('installed_capacity', 0)  # 万kW
                battery_charge_eff = battery_config.get('charge_efficiency', 0.9)
                battery_discharge_eff = battery_config.get('discharge_efficiency', 0.9)
                # 初始能量 = 初始SOC × 容量（如果配置了初始SOC），否则为容量的一半
                initial_soc = battery_config.get('initial_soc', 0.5)
                battery_energy = initial_soc * battery_capacity  # 当前能量（万kWh）
                
                # 抽水蓄能参数（单位：功率-万kW，容量-万kWh）
                pumped_config = self.power_sources_config.get('pumped_storage', {})
                pumped_capacity = pumped_config.get('energy_capacity', 0)  # 万kWh
                pumped_power = pumped_config.get('installed_capacity', 0)  # 万kW
                pumped_charge_eff = pumped_config.get('charge_efficiency', 0.75)
                pumped_discharge_eff = pumped_config.get('discharge_efficiency', 0.85)
                # 初始能量 = 初始SOC × 容量（如果配置了初始SOC），否则为容量的一半
                initial_soc = pumped_config.get('initial_soc', 0.5)
                pumped_energy = initial_soc * pumped_capacity  # 当前能量（万kWh）
                
                # 气电参数
                gas_config = self.power_sources_config.get('gas', {})
                gas_power = gas_config.get('installed_capacity', 0)
                gas_min_ratio = gas_config.get('min_output_ratio', 0.2)
                gas_ramp_up = gas_config.get('ramp_up_rate', 0.2)
                gas_ramp_down = gas_config.get('ramp_down_rate', 0.2)
                
                # 初始化调节电源出力
                if 'battery' in self.enabled_sources:
                    self.results['battery'] = np.zeros(self.hours_per_year)
                    self.results['battery_charge'] = np.zeros(self.hours_per_year)
                if 'pumped_storage' in self.enabled_sources:
                    self.results['pumped_storage'] = np.zeros(self.hours_per_year)
                    self.results['pumped_charge'] = np.zeros(self.hours_per_year)
                if 'gas' in self.enabled_sources:
                    self.results['gas'] = np.zeros(self.hours_per_year)
                
                # 确定储能和抽水蓄能的调度顺序（根据dispatch_priority）
                # 优先级高的先充电、先放电
                storage_sources = []
                if 'battery' in self.enabled_sources:
                    storage_sources.append('battery')
                if 'pumped_storage' in self.enabled_sources:
                    storage_sources.append('pumped_storage')
                
                # 根据dispatch_priority排序（优先级高的在前）
                if storage_sources:
                    priority_order = {source: idx for idx, source in enumerate(self.dispatch_priority) if source in storage_sources}
                    storage_sources.sort(key=lambda x: priority_order.get(x, 999))
                
                # 逐小时调度调节电源（储能、抽水蓄能、气电）
                for hour in range(self.hours_per_year):
                    current_demand = remaining_demand[hour]
                    # 计算总出力（包括所有已确定的电源）
                    # 1. 可再生能源（风电、光伏、光热）
                    total_power_hourly = renewable_power_hourly[hour]
                    # 2. 火电（固定出力）
                    if 'thermal' in self.enabled_sources:
                        total_power_hourly += self.results['thermal'][hour]
                    # 3. 水电（已通过优化确定）
                    if 'hydro' in self.enabled_sources:
                        total_power_hourly += hydro_power[hour]
                    # 4. 调节电源（储能、抽水蓄能、气电）- 在循环中动态计算，需要在计算excess_power时包含已计算的值
                    # 注意：在第一次计算excess_power时，这些电源的出力可能还没有计算，所以先不包含
                    # 但在后续的充放电逻辑中，这些电源的出力会影响总出力
                    # 为了准确计算弃电，我们需要在计算excess_power时包含所有已确定的电源
                    # 多余电力 = 总出力 - 通道需求（如果总出力 > 通道需求）
                    excess_power = max(0, total_power_hourly - channel_demand_hourly[hour])
                    
                    # 1. 处理多余的可再生能源（充电）- 按dispatch_priority顺序
                    if excess_power > 0:
                        for storage_source in storage_sources:
                            if excess_power <= 0:
                                break
                            
                            if storage_source == 'battery':
                                if battery_energy >= battery_capacity:
                                    # 储能已满，无法充电（诊断输出：仅在关键时段输出）
                                    if hour < 24 or (hour % 24 >= 9 and hour % 24 <= 23):
                                        if hour % 100 == 0:  # 每100小时输出一次，避免输出过多
                                            print(f"诊断：时段 {hour+1} 有弃电 {excess_power:.2f} 万kW，但储能已满（{battery_energy:.2f}/{battery_capacity:.2f} 万kWh），无法充电")
                                elif battery_energy < battery_capacity:
                                    # 可充电量 = min(多余电力, 功率上限, 剩余容量/效率)
                                    remaining_capacity = (battery_capacity - battery_energy) / battery_charge_eff
                                    charge_power = min(excess_power, battery_power, remaining_capacity)
                                    # 更新能量：充电能量 = 充电功率 × 充电效率
                                    battery_energy += charge_power * battery_charge_eff
                                    battery_energy = min(battery_energy, battery_capacity)  # 限制不超过容量
                                    self.results['battery_charge'][hour] = charge_power
                                    excess_power -= charge_power
                                    # 诊断输出：如果充电量明显小于弃电量，输出警告
                                    if charge_power < excess_power * 0.1 and hour < 24:
                                        print(f"诊断：时段 {hour+1} 有弃电 {excess_power+charge_power:.2f} 万kW，但只能充电 {charge_power:.2f} 万kW（储能能量：{battery_energy-charge_power*battery_charge_eff:.2f}/{battery_capacity:.2f} 万kWh，剩余容量：{remaining_capacity:.2f} 万kWh）")
                            
                            elif storage_source == 'pumped_storage':
                                if pumped_energy < pumped_capacity:
                                    # 可充电量 = min(多余电力, 功率上限, 剩余容量/效率)
                                    remaining_capacity = (pumped_capacity - pumped_energy) / pumped_charge_eff
                                    charge_power = min(excess_power, pumped_power, remaining_capacity)
                                    # 更新能量：充电能量 = 充电功率 × 充电效率
                                    pumped_energy += charge_power * pumped_charge_eff
                                    pumped_energy = min(pumped_energy, pumped_capacity)  # 限制不超过容量
                                    self.results['pumped_charge'][hour] = charge_power
                                    excess_power -= charge_power
                    
                    # 2. 处理剩余需求（放电/发电）- 按dispatch_priority顺序
                    if current_demand > 0:
                        for storage_source in storage_sources:
                            if current_demand <= 0:
                                break
                            
                            if storage_source == 'battery' and battery_energy > 0:
                                # 可用功率 = min(当前能量, 功率上限, 需求)
                                available_discharge_power = min(battery_energy, battery_power, current_demand)
                                discharge_power = available_discharge_power
                                # 更新能量：放电能量 = 放电功率 / 放电效率
                                battery_energy -= discharge_power / battery_discharge_eff
                                battery_energy = max(battery_energy, 0)  # 限制不小于0
                                self.results['battery'][hour] = discharge_power
                                current_demand -= discharge_power
                            
                            elif storage_source == 'pumped_storage' and pumped_energy > 0:
                                # 可用功率 = min(当前能量, 功率上限, 需求)
                                available_discharge_power = min(pumped_energy, pumped_power, current_demand)
                                discharge_power = available_discharge_power
                                # 更新能量：放电能量 = 放电功率 / 放电效率
                                pumped_energy -= discharge_power / pumped_discharge_eff
                                pumped_energy = max(pumped_energy, 0)  # 限制不小于0
                                self.results['pumped_storage'][hour] = discharge_power
                                current_demand -= discharge_power
                    
                    # 使用气电（作为调节电源，类似储能）
                    # 计算其他电源的总出力（不包括气电）
                    if 'gas' in self.enabled_sources:
                        # 1. 可再生能源（风电、光伏、光热）
                        other_power_total = renewable_power_hourly[hour]
                        # 2. 火电（固定出力）
                        if 'thermal' in self.enabled_sources:
                            other_power_total += self.results['thermal'][hour]
                        # 3. 水电（已通过优化确定）
                        if 'hydro' in self.enabled_sources:
                            other_power_total += hydro_power[hour]
                        # 4. 储能出力
                        if 'battery' in self.enabled_sources:
                            other_power_total += self.results['battery'][hour]
                        # 5. 抽水蓄能出力
                        if 'pumped_storage' in self.enabled_sources:
                            other_power_total += self.results['pumped_storage'][hour]
                        
                        # 计算通道需求与其他电源总出力的差值
                        power_deficit = channel_demand_hourly[hour] - other_power_total
                        
                        # 如果其他电源总出力达不到通道需求，气电开始发电
                        # 气电出力 = min(通道需求 - 其他电源总出力, 气电装机容量)
                        if power_deficit > 0:
                            gas_output = min(power_deficit, gas_power)
                        else:
                            gas_output = 0
                        
                        self.results['gas'][hour] = gas_output
                
                print("优化求解成功！")
                # 注意：hydro_power单位是万kW（小时出力），总发电量单位是万kWh
                # 1万kWh = 10MWh，但为了保持单位一致性，统一使用万kWh
                if 'hydro' in self.enabled_sources:
                    print(f"水电总发电量: {np.sum(hydro_power):.2f} 万kWh")
                if 'thermal' in self.results and 'thermal' in self.enabled_sources:
                    print(f"火电总发电量: {np.sum(self.results['thermal']):.2f} 万kWh")
                if 'gas' in self.results and 'gas' in self.enabled_sources:
                    print(f"气电总发电量: {np.sum(self.results['gas']):.2f} 万kWh")
                
                return {
                    'success': True,
                    'hydro_power': hydro_power,
                    'optimization_result': result
                }
            else:
                print(f"优化求解失败: {result.message}")
                return {
                    'success': False,
                    'message': result.message,
                    'optimization_result': result
                }
        except Exception as e:
            print(f"求解过程中出现错误: {str(e)}")
            return {
                'success': False,
                'message': str(e)
            }
    
    def optimize_without_hydro(self) -> Dict:
        """
        不使用线性规划的调度算法（关闭水电时）
        使用调节电源进行调度（抽水蓄能、储能、气电），符合典型输电曲线
        
        第一步：加载通道需求曲线
        - 通道需求直接来自最终输电曲线文件（与启用水电时保持一致）
        - 确保无论是否启用水电，通道需求都是相同的
        
        第二步：定义电力缺口
        - 电力缺口 = 通道出力 - 风电出力 - 光伏出力
        - 风电优先级为1，光伏优先级为2，火电优先级为3
        
        第三步：火电最小出力
        - 火电最小出力 = 火电装机容量 × 50%
        
        第四步到第六步：火电出力计算
        - 当电力缺口 <= 火电最小出力时，火电出力 = 火电最小出力，超出通道的部分作为弃电
        - 当火电最小出力 < 电力缺口 <= 火电装机容量时，火电出力 = 电力缺口
        - 当电力缺口 > 火电装机容量时，火电出力 = 火电装机容量
        - 火电出力超出通道需求的部分作为弃电，可用于储能、抽蓄充能
        
        返回:
        - 优化结果字典
        """
        print("使用非水电调度算法...")
        
        # 第一步：直接使用输电曲线文件作为通道需求（与启用水电时保持一致）
        print("第一步：加载通道需求曲线...")
        
        # 如果通道需求已经设置（例如通过迭代抬升），直接使用
        if self.channel_demand is not None and len(self.channel_demand) == self.hours_per_year:
            print("  使用已设置的通道需求曲线（可能已抬升）...")
            channel_demand = self.channel_demand.copy()
        else:
            # 通道需求直接来自最终输电曲线（expanded_curve），与启用水电时保持一致
            # 这样确保无论是否启用水电，通道需求都是相同的
            expanded_curve = self._expand_typical_day_curve()
            channel_demand = expanded_curve.copy()
        
        # 计算火电固定出力（作为基荷电源）
        thermal_fixed_output = 0
        if 'thermal' in self.enabled_sources:
            thermal_config = self.power_sources_config.get('thermal', {})
            thermal_power = thermal_config.get('installed_capacity', 0)
            thermal_regulation_factor = thermal_config.get('regulation_factor', 0.4)
            thermal_fixed_output = thermal_power * thermal_regulation_factor  # 固定出力 = 容量 × 调节参数
        
        # 验证通道需求 >= 火电固定出力（如果启用了火电）
        if 'thermal' in self.enabled_sources and thermal_fixed_output > 0:
            min_channel_demand = np.min(channel_demand)
            if min_channel_demand < thermal_fixed_output - 1e-6:  # 允许小的数值误差
                # 如果通道需求小于火电固定出力，需要调整
                # 确保通道需求至少等于火电固定出力
                adjustment = thermal_fixed_output - min_channel_demand
                channel_demand = channel_demand + adjustment
                print(f"警告：通道需求最小值({min_channel_demand:.2f} 万kW)小于火电固定出力({thermal_fixed_output:.2f} 万kW)，已调整通道需求。")
        
        print(f"  通道需求加载完成，范围: {np.min(channel_demand):.2f} - {np.max(channel_demand):.2f} 万kW")
        
        self.channel_demand = channel_demand
        
        # 初始化各电源出力
        results = {}
        
        # 可再生能源出力（按dispatch_priority优先级顺序计算上网量）
        # 优先级高的先上网，优先级低的先弃电
        renewable_sources = ['wind', 'solar', 'csp']
        # 按dispatch_priority排序可再生能源（优先级高的在前）
        renewable_sources_in_priority = [s for s in self.dispatch_priority if s in renewable_sources]
        # 添加未在优先级列表中的其他可再生能源（如果有）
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
                elif source == 'csp' and self.csp_power is not None:
                    results['csp'] = np.minimum(self.csp_power, remaining_demand)
                    remaining_demand = np.maximum(0, remaining_demand - results['csp'])
        
        # 第二步到第六步：新的火电出力计算逻辑
        print("第二步到第六步：计算火电出力...")
        
        # 计算可再生能源实际出力（用于计算电力缺口）
        # 注意：这里使用实际出力，不是上网量
        wind_power_actual = np.zeros(self.hours_per_year)
        solar_power_actual = np.zeros(self.hours_per_year)
        if 'wind' in self.enabled_sources and self.wind_power is not None:
            wind_power_actual = self.wind_power.copy()
        if 'solar' in self.enabled_sources and self.solar_power is not None:
            solar_power_actual = self.solar_power.copy()
        
        # 第二步：定义电力缺口 = 通道出力 - 当前电源优先级以上的电源的出力之和
        # 风电优先级为1，光伏优先级为2，火电优先级为3
        # 火电对应的电力缺口 = 通道出力 - 风电出力 - 光伏出力
        power_deficit = channel_demand - wind_power_actual - solar_power_actual
        
        # 第三步：火电最小出力 = 火电装机容量 × 50%
        thermal_min_output = 0
        if 'thermal' in self.enabled_sources:
            thermal_config = self.power_sources_config.get('thermal', {})
            thermal_power = thermal_config.get('installed_capacity', 0)
            thermal_min_output = thermal_power * 0.5  # 最小出力 = 容量 × 50%
        
        # 第四步到第六步：根据电力缺口计算火电出力
        thermal_output = np.zeros(self.hours_per_year)
        if 'thermal' in self.enabled_sources:
            thermal_config = self.power_sources_config.get('thermal', {})
            thermal_power = thermal_config.get('installed_capacity', 0)
            
            for hour in range(self.hours_per_year):
                deficit = power_deficit[hour]
                
                # 第四步：当电力缺口 <= 火电最小出力时，火电出力 = 火电最小出力
                if deficit <= thermal_min_output:
                    thermal_output[hour] = thermal_min_output
                # 第五步：当火电最小出力 < 电力缺口 <= 火电装机容量时，火电出力 = 电力缺口
                elif deficit <= thermal_power:
                    thermal_output[hour] = deficit
                # 第六步：当电力缺口 > 火电装机容量时，火电出力 = 火电装机容量
                else:
                    thermal_output[hour] = thermal_power
        
        results['thermal'] = thermal_output
        
        # 计算可再生能源实际上网量（8760小时数组）
        renewable_online = np.zeros(self.hours_per_year)
        for k in ['wind', 'solar', 'csp']:
            if k in results:
                renewable_online += results[k]
        
        # 计算可再生能源实际出力（用于计算多余电量）
        renewable_power_hourly = np.zeros(self.hours_per_year)
        if 'wind' in self.enabled_sources and self.wind_power is not None:
            renewable_power_hourly += self.wind_power
        if 'solar' in self.enabled_sources and self.solar_power is not None:
            renewable_power_hourly += self.solar_power
        if 'csp' in self.enabled_sources and self.csp_power is not None:
            renewable_power_hourly += self.csp_power
        
        # 计算剩余需求（先扣除可再生能源上网量，再扣除火电出力）
        remaining_demand = np.maximum(0, channel_demand - renewable_online - thermal_output)
        
        # 调节电源调度（按dispatch_priority优先级顺序）
        # 注意：火电作为基荷电源，固定出力，不属于调节电源
        # 调节电源包括：水能、抽水蓄能、储能、气电（共4类）
        # 储能和抽水蓄能的充放电顺序由dispatch_priority控制（优先级高的先充电、先放电）
        # 储能参数（单位：功率-万kW，容量-万kWh）
        battery_config = self.power_sources_config.get('battery', {})
        battery_capacity = battery_config.get('energy_capacity', 0)  # 万kWh
        battery_power = battery_config.get('installed_capacity', 0)  # 万kW
        battery_charge_eff = battery_config.get('charge_efficiency', 0.9)
        battery_discharge_eff = battery_config.get('discharge_efficiency', 0.9)
        # 初始能量 = 初始SOC × 容量（如果配置了初始SOC），否则为容量的一半
        initial_soc = battery_config.get('initial_soc', 0.5)
        battery_energy = initial_soc * battery_capacity  # 当前能量（万kWh）
        
        # 抽水蓄能参数（单位：功率-万kW，容量-万kWh）
        pumped_config = self.power_sources_config.get('pumped_storage', {})
        pumped_capacity = pumped_config.get('energy_capacity', 0)  # 万kWh
        pumped_power = pumped_config.get('installed_capacity', 0)  # 万kW
        pumped_charge_eff = pumped_config.get('charge_efficiency', 0.75)
        pumped_discharge_eff = pumped_config.get('discharge_efficiency', 0.85)
        # 初始能量 = 初始SOC × 容量（如果配置了初始SOC），否则为容量的一半
        initial_soc = pumped_config.get('initial_soc', 0.5)
        pumped_energy = initial_soc * pumped_capacity  # 当前能量（万kWh）
        
        # 气电参数
        gas_config = self.power_sources_config.get('gas', {})
        gas_power = gas_config.get('installed_capacity', 0)
        gas_min_ratio = gas_config.get('min_output_ratio', 0.2)
        gas_ramp_up = gas_config.get('ramp_up_rate', 0.2)
        gas_ramp_down = gas_config.get('ramp_down_rate', 0.2)
        
        # 初始化调节电源出力（水能、抽水蓄能、储能、气电）
        if 'battery' in self.enabled_sources:
            results['battery'] = np.zeros(self.hours_per_year)
            results['battery_charge'] = np.zeros(self.hours_per_year)
        if 'pumped_storage' in self.enabled_sources:
            results['pumped_storage'] = np.zeros(self.hours_per_year)
            results['pumped_charge'] = np.zeros(self.hours_per_year)
        # 火电已在上面根据新的计算逻辑处理完成，这里不需要初始化
        if 'gas' in self.enabled_sources:
            results['gas'] = np.zeros(self.hours_per_year)
        
        # 确定储能和抽水蓄能的调度顺序（根据dispatch_priority）
        # 优先级高的先充电、先放电
        storage_sources = []
        if 'battery' in self.enabled_sources:
            storage_sources.append('battery')
        if 'pumped_storage' in self.enabled_sources:
            storage_sources.append('pumped_storage')
        
        # 根据dispatch_priority排序（优先级高的在前）
        if storage_sources:
            priority_order = {source: idx for idx, source in enumerate(self.dispatch_priority) if source in storage_sources}
            storage_sources.sort(key=lambda x: priority_order.get(x, 999))
        
        # 逐小时调度
        for hour in range(self.hours_per_year):
            current_demand = remaining_demand[hour]
            # 计算总出力（包括所有已确定的电源）
            # 1. 可再生能源（风电、光伏、光热）
            total_power_hourly = renewable_power_hourly[hour]
            # 2. 火电（根据新的计算逻辑）
            if 'thermal' in self.enabled_sources:
                total_power_hourly += results['thermal'][hour]
            # 注意：在optimize_without_hydro中，没有水电，所以不需要添加
            # 调节电源（储能、抽水蓄能、气电）的出力在循环中动态计算
            # 多余电力 = 总出力 - 通道需求（如果总出力 > 通道需求）
            # 注意：火电出力可能超出通道需求，超出部分作为弃电，可用于储能、抽蓄充能
            excess_power = max(0, total_power_hourly - channel_demand[hour])
            
            # 1. 处理多余的可再生能源（充电）- 按dispatch_priority顺序
            if excess_power > 0:
                for storage_source in storage_sources:
                    if excess_power <= 0:
                        break
                    
                    if storage_source == 'battery':
                        if battery_energy >= battery_capacity:
                            # 储能已满，无法充电（诊断输出：仅在关键时段输出）
                            if hour < 24 or (hour % 24 >= 9 and hour % 24 <= 23):
                                if hour % 100 == 0:  # 每100小时输出一次，避免输出过多
                                    print(f"诊断：时段 {hour+1} 有弃电 {excess_power:.2f} 万kW，但储能已满（{battery_energy:.2f}/{battery_capacity:.2f} 万kWh），无法充电")
                        elif battery_energy < battery_capacity:
                            # 可充电量 = min(多余电力, 功率上限, 剩余容量/效率)
                            remaining_capacity = (battery_capacity - battery_energy) / battery_charge_eff
                            charge_power = min(excess_power, battery_power, remaining_capacity)
                            # 更新能量：充电能量 = 充电功率 × 充电效率
                            battery_energy += charge_power * battery_charge_eff
                            battery_energy = min(battery_energy, battery_capacity)  # 限制不超过容量
                            results['battery_charge'][hour] = charge_power
                            excess_power -= charge_power
                            # 诊断输出：如果充电量明显小于弃电量，输出警告
                            if charge_power < excess_power * 0.1 and hour < 24:
                                print(f"诊断：时段 {hour+1} 有弃电 {excess_power+charge_power:.2f} 万kW，但只能充电 {charge_power:.2f} 万kW（储能能量：{battery_energy-charge_power*battery_charge_eff:.2f}/{battery_capacity:.2f} 万kWh，剩余容量：{remaining_capacity:.2f} 万kWh）")
                    
                    elif storage_source == 'pumped_storage':
                        if pumped_energy < pumped_capacity:
                            # 可充电量 = min(多余电力, 功率上限, 剩余容量/效率)
                            remaining_capacity = (pumped_capacity - pumped_energy) / pumped_charge_eff
                            charge_power = min(excess_power, pumped_power, remaining_capacity)
                            # 更新能量：充电能量 = 充电功率 × 充电效率
                            pumped_energy += charge_power * pumped_charge_eff
                            pumped_energy = min(pumped_energy, pumped_capacity)  # 限制不超过容量
                            results['pumped_charge'][hour] = charge_power
                            excess_power -= charge_power
            
            # 2. 处理剩余需求（放电/发电）- 按dispatch_priority顺序
            if current_demand > 0:
                for storage_source in storage_sources:
                    if current_demand <= 0:
                        break
                    
                    if storage_source == 'battery' and battery_energy > 0:
                        # 可用功率 = min(当前能量, 功率上限, 需求)
                        available_discharge_power = min(battery_energy, battery_power, current_demand)
                        discharge_power = available_discharge_power
                        # 更新能量：放电能量 = 放电功率 / 放电效率
                        battery_energy -= discharge_power / battery_discharge_eff
                        battery_energy = max(battery_energy, 0)  # 限制不小于0
                        results['battery'][hour] = discharge_power
                        current_demand -= discharge_power
                    
                    elif storage_source == 'pumped_storage' and pumped_energy > 0:
                        # 可用功率 = min(当前能量, 功率上限, 需求)
                        available_discharge_power = min(pumped_energy, pumped_power, current_demand)
                        discharge_power = available_discharge_power
                        # 更新能量：放电能量 = 放电功率 / 放电效率
                        pumped_energy -= discharge_power / pumped_discharge_eff
                        pumped_energy = max(pumped_energy, 0)  # 限制不小于0
                        results['pumped_storage'][hour] = discharge_power
                        current_demand -= discharge_power
                
                # 使用气电（作为调节电源，类似储能）
                # 计算其他电源的总出力（不包括气电）
                if 'gas' in self.enabled_sources:
                    # 1. 可再生能源（风电、光伏、光热）
                    other_power_total = renewable_power_hourly[hour]
                    # 2. 火电（根据新的计算逻辑）
                    if 'thermal' in self.enabled_sources:
                        other_power_total += results['thermal'][hour]
                    # 注意：在optimize_without_hydro中，没有水电
                    # 3. 储能出力
                    if 'battery' in self.enabled_sources:
                        other_power_total += results['battery'][hour]
                    # 4. 抽水蓄能出力
                    if 'pumped_storage' in self.enabled_sources:
                        other_power_total += results['pumped_storage'][hour]
                    
                    # 计算通道需求与其他电源总出力的差值
                    power_deficit = channel_demand[hour] - other_power_total
                    
                    # 如果其他电源总出力达不到通道需求，气电开始发电
                    # 气电出力 = min(通道需求 - 其他电源总出力, 气电装机容量)
                    if power_deficit > 0:
                        gas_output = min(power_deficit, gas_power)
                    else:
                        gas_output = 0
                    
                    results['gas'][hour] = gas_output
                
                # 注意：火电已在上面根据新的计算逻辑处理完成，这里不再需要调度
        
        self.results = results
        
        print("非水电调度完成！")
        for source, power in results.items():
            if source not in ['battery_charge', 'pumped_charge']:
                # 注意：power单位是万kW（小时出力），总发电量单位是万kWh
                print(f"  {source}总发电量: {np.sum(power):.2f} 万kWh")
        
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
        """获取8760小时出力过程结果"""
        if not self.results:
            raise ValueError("请先执行optimize()方法")
        
        # 构建结果DataFrame
        result_dict = {'小时': range(1, self.hours_per_year + 1)}
        
        # 添加各电源出力
        source_names = {
            'hydro': '水电',
            'wind': '风电',
            'solar': '光伏',
            'thermal': '火电',
            'battery': '储能',
            'pumped_storage': '抽水蓄能',
            'gas': '气电',
            'csp': '光热'
        }
        
        total_power = np.zeros(self.hours_per_year)
        
        for source, chinese_name in source_names.items():
            # 只包含启用的电源（考虑电源启闭特性）
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                # 对于水电，确保出力不超过 Nmax1（双重保险）
                if source == 'hydro':
                    Nmax1 = _get_Nmax1()
                    # 使用 np.clip 严格限制在 [0, Nmax1] 范围内
                    if np.any(power > Nmax1 + 1e-6) or np.any(power < -1e-6):  # 允许小的数值误差
                        max_original = np.max(power) if len(power) > 0 else 0
                        min_original = np.min(power) if len(power) > 0 else 0
                        power = np.clip(power, 0.0, Nmax1)
                        print(f"警告：在输出结果中检测到水电出力超出范围，已修正。原始范围: [{min_original:.2f}, {max_original:.2f}] 万kW，修正后范围: [{np.min(power):.2f}, {np.max(power):.2f}] 万kW，Nmax1: {Nmax1:.2f} 万kW")
                result_dict[f'{chinese_name}出力(万kW)'] = power
                total_power += power
        
        result_dict['总出力(万kW)'] = total_power
        
        if self.channel_demand is not None:
            result_dict['通道出力(万kW)'] = self.channel_demand
        
        # 计算上网量、弃电、失负荷
        if self.channel_demand is not None:
            channel_demand = self.channel_demand
        else:
            channel_demand = total_power
        
        # 计算各电源上网量（按可配置的优先级）
        online_power = np.zeros(self.hours_per_year)
        online_map = {}
        curtailment_map = {}
        
        # 第一步：按优先级顺序分配上网量（优先级高的先上网）
        for source in self.dispatch_priority:
            # 只包含启用的电源（考虑电源启闭特性）
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                remaining_demand = channel_demand - online_power
                source_online = np.minimum(power, remaining_demand)
                online_map[source] = source_online
                online_power += source_online
        
        # 第二步：计算弃电（优先级低的先弃电）
        # 总弃电量 = 总出力 - 通道需求
        total_curtailment_needed = np.maximum(0, total_power - channel_demand)
        remaining_curtailment = total_curtailment_needed.copy()
        
        # 按优先级逆序分配弃电量（优先级低的先弃电）
        for source in reversed(self.dispatch_priority):
            # 只包含启用的电源（考虑电源启闭特性）
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                source_online = online_map.get(source, np.zeros(self.hours_per_year))
                # 该电源可能的弃电量 = 电源出力 - 实际上网量
                possible_curtailment = np.maximum(0, power - source_online)
                # 实际弃电量 = min(可能弃电量, 剩余需要分配的弃电量)
                actual_curtailment = np.minimum(possible_curtailment, remaining_curtailment)
                curtailment_map[source] = actual_curtailment
                remaining_curtailment -= actual_curtailment
        
        # 第三步：添加到结果字典
        for source in self.dispatch_priority:
            # 只包含启用的电源（考虑电源启闭特性）
            if source in self.results and source in self.enabled_sources:
                chinese_name = source_names.get(source, source)
                result_dict[f'{chinese_name}上网(万kW)'] = online_map.get(source, np.zeros(self.hours_per_year))
                result_dict[f'{chinese_name}弃电(万kW)'] = curtailment_map.get(source, np.zeros(self.hours_per_year))
        
        result_dict['总上网(万kW)'] = online_power
        
        # 根据用户规定重新计算弃电和失负荷：
        # 若系统总出力 > 通道对应出力，超出部分 = 弃电
        # 若系统总出力 < 通道对应出力，不足部分 = 失负荷
        # 使用通道需求作为通道对应出力
        # 注意：充电是从弃电中来的，所以在计算弃电时，应该从总出力中扣除充电量
        # 计算总充电量（储能充电 + 抽水蓄能充能）
        total_charge = np.zeros(self.hours_per_year)
        if 'battery_charge' in self.results:
            total_charge += self.results['battery_charge']
        if 'pumped_charge' in self.results:
            total_charge += self.results['pumped_charge']
        
        # 计算弃电：总出力 - 通道需求 - 充电量（因为充电是从弃电中来的）
        # 但要注意：充电量不应该超过弃电量，所以需要确保逻辑正确
        # 实际弃电 = max(0, 总出力 - 通道需求)
        # 但充电是从弃电中来的，所以：实际弃电 = max(0, 总出力 - 通道需求 - 充电量)
        # 或者更准确地说：实际弃电 = max(0, 总出力 - 通道需求)，充电量 <= 实际弃电
        # 为了确保充电量不超过弃电量，我们使用以下逻辑：
        # 1. 先计算理论弃电 = max(0, 总出力 - 通道需求)
        theoretical_curtailment = np.maximum(0, total_power - channel_demand)
        # 2. 实际弃电 = 理论弃电 - 充电量（但充电量不应该超过理论弃电）
        # 如果充电量超过理论弃电，说明存在逻辑错误，需要修正
        total_curtailment = np.maximum(0, theoretical_curtailment - total_charge)
        # 3. 如果充电量超过理论弃电，输出警告并修正
        charge_exceed_mask = total_charge > theoretical_curtailment + 1e-6
        if np.any(charge_exceed_mask):
            exceed_count = np.sum(charge_exceed_mask)
            print(f"警告：检测到 {exceed_count} 个时段的充电量超过理论弃电量，将进行修正")
            # 修正：将充电量限制为不超过理论弃电量
            if 'battery_charge' in self.results:
                battery_charge_corrected = np.minimum(self.results['battery_charge'], theoretical_curtailment)
                self.results['battery_charge'] = battery_charge_corrected
            if 'pumped_charge' in self.results:
                # 抽水蓄能充能不应该超过剩余的理论弃电量（扣除储能充电后）
                remaining_curtailment = np.maximum(0, theoretical_curtailment - 
                                                   (self.results['battery_charge'] if 'battery_charge' in self.results else np.zeros(self.hours_per_year)))
                pumped_charge_corrected = np.minimum(self.results['pumped_charge'], remaining_curtailment)
                self.results['pumped_charge'] = pumped_charge_corrected
            # 重新计算总充电量和弃电
            total_charge = np.zeros(self.hours_per_year)
            if 'battery_charge' in self.results:
                total_charge += self.results['battery_charge']
            if 'pumped_charge' in self.results:
                total_charge += self.results['pumped_charge']
            total_curtailment = np.maximum(0, theoretical_curtailment - total_charge)
        
        load_loss = np.maximum(0, channel_demand - total_power)
        
        # 注意：所有变量单位已经是万kW，不需要转换
        result_dict['总弃电(万kW)'] = total_curtailment
        result_dict['弃电(万kW)'] = total_curtailment  # 添加别名以兼容可视化模块
        result_dict['失负荷(万kW)'] = load_loss
        
        # 添加储能充电和抽蓄充能数据（如果有）
        # 注意：battery_charge和pumped_charge单位已经是万kW
        if 'battery_charge' in self.results:
            result_dict['储能充电(万kW)'] = self.results['battery_charge']
        if 'pumped_charge' in self.results:
            result_dict['抽水蓄能充能(万kW)'] = self.results['pumped_charge']
        
        return pd.DataFrame(result_dict)
    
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
        """获取8760小时出力过程结果"""
        if not self.results:
            raise ValueError("请先执行optimize()方法")
        
        # 构建结果DataFrame
        result_dict = {'小时': range(1, self.hours_per_year + 1)}
        
        # 添加各电源出力
        source_names = {
            'hydro': '水电',
            'wind': '风电',
            'solar': '光伏',
            'thermal': '火电',
            'battery': '储能',
            'pumped_storage': '抽水蓄能',
            'gas': '气电',
            'csp': '光热'
        }
        
        total_power = np.zeros(self.hours_per_year)
        
        for source, chinese_name in source_names.items():
            # 只包含启用的电源（考虑电源启闭特性）
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                # 对于水电，确保出力不超过 Nmax1（双重保险）
                if source == 'hydro':
                    Nmax1 = _get_Nmax1()
                    # 使用 np.clip 严格限制在 [0, Nmax1] 范围内
                    if np.any(power > Nmax1 + 1e-6) or np.any(power < -1e-6):  # 允许小的数值误差
                        max_original = np.max(power) if len(power) > 0 else 0
                        min_original = np.min(power) if len(power) > 0 else 0
                        power = np.clip(power, 0.0, Nmax1)
                        print(f"警告：在输出结果中检测到水电出力超出范围，已修正。原始范围: [{min_original:.2f}, {max_original:.2f}] 万kW，修正后范围: [{np.min(power):.2f}, {np.max(power):.2f}] 万kW，Nmax1: {Nmax1:.2f} 万kW")
                result_dict[f'{chinese_name}出力(万kW)'] = power
                total_power += power
        
        result_dict['总出力(万kW)'] = total_power
        
        if self.channel_demand is not None:
            result_dict['通道出力(万kW)'] = self.channel_demand
        
        # 计算上网量、弃电、失负荷
        if self.channel_demand is not None:
            channel_demand = self.channel_demand
        else:
            channel_demand = total_power
        
        # 计算各电源上网量（按可配置的优先级）
        online_power = np.zeros(self.hours_per_year)
        online_map = {}
        curtailment_map = {}
        
        # 第一步：按优先级顺序分配上网量（优先级高的先上网）
        for source in self.dispatch_priority:
            # 只包含启用的电源（考虑电源启闭特性）
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                remaining_demand = channel_demand - online_power
                source_online = np.minimum(power, remaining_demand)
                online_map[source] = source_online
                online_power += source_online
        
        # 第二步：计算弃电（优先级低的先弃电）
        # 总弃电量 = 总出力 - 通道需求
        total_curtailment_needed = np.maximum(0, total_power - channel_demand)
        remaining_curtailment = total_curtailment_needed.copy()
        
        # 按优先级逆序分配弃电量（优先级低的先弃电）
        for source in reversed(self.dispatch_priority):
            # 只包含启用的电源（考虑电源启闭特性）
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                source_online = online_map.get(source, np.zeros(self.hours_per_year))
                # 该电源可能的弃电量 = 电源出力 - 实际上网量
                possible_curtailment = np.maximum(0, power - source_online)
                # 实际弃电量 = min(可能弃电量, 剩余需要分配的弃电量)
                actual_curtailment = np.minimum(possible_curtailment, remaining_curtailment)
                curtailment_map[source] = actual_curtailment
                remaining_curtailment -= actual_curtailment
        
        # 第三步：添加到结果字典
        for source in self.dispatch_priority:
            # 只包含启用的电源（考虑电源启闭特性）
            if source in self.results and source in self.enabled_sources:
                chinese_name = source_names.get(source, source)
                result_dict[f'{chinese_name}上网(万kW)'] = online_map.get(source, np.zeros(self.hours_per_year))
                result_dict[f'{chinese_name}弃电(万kW)'] = curtailment_map.get(source, np.zeros(self.hours_per_year))
        
        result_dict['总上网(万kW)'] = online_power
        
        # 根据用户规定重新计算弃电和失负荷：
        # 若系统总出力 > 通道对应出力，超出部分 = 弃电
        # 若系统总出力 < 通道对应出力，不足部分 = 失负荷
        # 使用通道需求作为通道对应出力
        # 注意：充电是从弃电中来的，所以在计算弃电时，应该从总出力中扣除充电量
        # 计算总充电量（储能充电 + 抽水蓄能充能）
        total_charge = np.zeros(self.hours_per_year)
        if 'battery_charge' in self.results:
            total_charge += self.results['battery_charge']
        if 'pumped_charge' in self.results:
            total_charge += self.results['pumped_charge']
        
        # 计算弃电：总出力 - 通道需求 - 充电量（因为充电是从弃电中来的）
        # 但要注意：充电量不应该超过弃电量，所以需要确保逻辑正确
        # 实际弃电 = max(0, 总出力 - 通道需求)
        # 但充电是从弃电中来的，所以：实际弃电 = max(0, 总出力 - 通道需求 - 充电量)
        # 或者更准确地说：实际弃电 = max(0, 总出力 - 通道需求)，充电量 <= 实际弃电
        # 为了确保充电量不超过弃电量，我们使用以下逻辑：
        # 1. 先计算理论弃电 = max(0, 总出力 - 通道需求)
        theoretical_curtailment = np.maximum(0, total_power - channel_demand)
        # 2. 实际弃电 = 理论弃电 - 充电量（但充电量不应该超过理论弃电）
        # 如果充电量超过理论弃电，说明存在逻辑错误，需要修正
        total_curtailment = np.maximum(0, theoretical_curtailment - total_charge)
        # 3. 如果充电量超过理论弃电，输出警告并修正
        charge_exceed_mask = total_charge > theoretical_curtailment + 1e-6
        if np.any(charge_exceed_mask):
            exceed_count = np.sum(charge_exceed_mask)
            print(f"警告：检测到 {exceed_count} 个时段的充电量超过理论弃电量，将进行修正")
            # 修正：将充电量限制为不超过理论弃电量
            if 'battery_charge' in self.results:
                battery_charge_corrected = np.minimum(self.results['battery_charge'], theoretical_curtailment)
                self.results['battery_charge'] = battery_charge_corrected
            if 'pumped_charge' in self.results:
                # 抽水蓄能充能不应该超过剩余的理论弃电量（扣除储能充电后）
                remaining_curtailment = np.maximum(0, theoretical_curtailment - 
                                                   (self.results['battery_charge'] if 'battery_charge' in self.results else np.zeros(self.hours_per_year)))
                pumped_charge_corrected = np.minimum(self.results['pumped_charge'], remaining_curtailment)
                self.results['pumped_charge'] = pumped_charge_corrected
            # 重新计算总充电量和弃电
            total_charge = np.zeros(self.hours_per_year)
            if 'battery_charge' in self.results:
                total_charge += self.results['battery_charge']
            if 'pumped_charge' in self.results:
                total_charge += self.results['pumped_charge']
            total_curtailment = np.maximum(0, theoretical_curtailment - total_charge)
        
        load_loss = np.maximum(0, channel_demand - total_power)
        
        result_dict['总弃电(万kW)'] = total_curtailment
        result_dict['弃电(万kW)'] = total_curtailment  # 添加别名以兼容可视化模块
        result_dict['失负荷(万kW)'] = load_loss
        
        # 添加储能充电和抽蓄充能数据（如果有）
        if 'battery_charge' in self.results:
            result_dict['储能充电(万kW)'] = self.results['battery_charge']
        if 'pumped_charge' in self.results:
            result_dict['抽水蓄能充能(万kW)'] = self.results['pumped_charge']
        
        return pd.DataFrame(result_dict)

