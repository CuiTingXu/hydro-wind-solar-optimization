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

# 添加utils目录到路径，以便导入曲线转换器
current_dir = Path(__file__).parent
base_dir = current_dir.parent
utils_dir = base_dir / '02_输电曲线确定' / 'utils'
sys.path.insert(0, str(utils_dir))

from 曲线转换器 import (
    peak_valley_to_allocation_coefficient,
    allocation_coefficient_to_peak_valley
)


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
        - 包含wind_power和solar_power的字典
        """
        if file_path:
            # 从文件加载
            if file_path.endswith('.xlsx') or file_path.endswith('.xls'):
                df = pd.read_excel(file_path)
            else:
                df = pd.read_csv(file_path)
            
            # 支持多种可能的列名
            wind_columns = ['风电出力', 'P_风电_MW', 'P_风电', 'wind_power', 'WindPower']
            solar_columns = ['光伏出力', 'P_光伏_MW', 'P_光伏', 'solar_power', 'SolarPower']
            
            wind_power = None
            for col in wind_columns:
                if col in df.columns:
                    wind_power = df[col].values
                    break
            
            solar_power = None
            for col in solar_columns:
                if col in df.columns:
                    solar_power = df[col].values
                    break
        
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
                - 'ssp245': 中等碳排放情景（默认）
                - 'ssp370': 中高碳排放情景
                - 'ssp585': 高碳排放情景
            data_dir: str, 数据目录路径（如果为空，则使用默认路径）
        
        返回:
            dict: {'wind': ndarray, 'solar': ndarray}
                - wind: 风电出力 (MW), 长度271560
                - solar: 光伏出力 (MW), 长度271560
        """
        print(f"\n[\u6570\u636e\u52a0\u8f7d] \u6b63\u5728\u52a0\u8f7d{scenario.upper()}\u60c5\u666f\u6570\u636e...")
        
        # 确定数据文件路径
        if data_dir:
            base_dir = Path(data_dir)
        else:
            # 默认路径：从当前模块目录向上2级
            current_module_dir = Path(__file__).parent  # 03_模拟运行
            base_dir = current_module_dir.parent / '输入数据' / '输入数据'
        
        wind_file = base_dir / '风电小时尺度出力.xlsx'
        solar_file = base_dir / '光伏小时尺度出力.xlsx'
        
        # 检查文件是否存在
        if not wind_file.exists():
            raise FileNotFoundError(f"风电数据文件不存在: {wind_file}")
        if not solar_file.exists():
            raise FileNotFoundError(f"光伏数据文件不存在: {solar_file}")
        
        # 读取风电数据
        print(f"  - 读取风电数据: {wind_file.name}")
        wind_df = pd.read_excel(wind_file, sheet_name=scenario)
        wind_power_mw = wind_df['P_风电_MW'].values
        wind_power = wind_power_mw  # 直接使用MW单位
        
        # 读取光伏数据
        print(f"  - 读取光伏数据: {solar_file.name}")
        solar_df = pd.read_excel(solar_file, sheet_name=scenario)
        solar_power_mw = solar_df['P_光伏_MW'].values
        solar_power = solar_power_mw  # 直接使用MW单位
        
        # 验证数据长度
        expected_length = 31 * 8760  # 31年 × 8760小时 = 271,560
        if len(wind_power) != expected_length:
            raise ValueError(f"风电数据长度错误: {len(wind_power)} != {expected_length}")
        if len(solar_power) != expected_length:
            raise ValueError(f"光伏数据长度错误: {len(solar_power)} != {expected_length}")
        
        # 验证时间范围
        start_time = pd.to_datetime(wind_df['Time'].iloc[0])
        end_time = pd.to_datetime(wind_df['Time'].iloc[-1])
        print(f"  - 时间范围: {start_time} - {end_time}")
        print(f"  - 数据长度: {len(wind_power)} 小时 ({len(wind_power)//8760} 年)")
        print(f"  - 风电出力范围: {wind_power.min():.2f} - {wind_power.max():.2f} MW")
        print(f"  - 光伏出力范围: {solar_power.min():.2f} - {solar_power.max():.2f} MW")
        print(f"[\u6570\u636e\u52a0\u8f7d] \u6210\u529f\u52a0\u8f7d{scenario.upper()}\u60c5\u666f\u6570\u636e\uff01\n")
        
        return {
            'wind': wind_power,
            'solar': solar_power
        }
    
    @staticmethod
    def load_power_from_coefficient_file(file_path: str, 
                                        installed_capacity: float,
                                        source_name: str = "电源",
                                        total_hours: int = None) -> np.ndarray:
        """
        从Excel文件读取出力系数并计算电源出力

        支持两种格式：
        1. 纯数字格式：第1列是出力系数（0-1之间）
        2. 功率格式：包含'Time'列和'P_XXX_MW'列（MW单位）

        参数:
        - file_path: Excel文件路径（出力系数文件）
        - installed_capacity: 装机容量（MW）
        - source_name: 电源名称（用于错误提示）
        - total_hours: 总小时数（默认使用所有数据行）

        返回:
        - 出力数组（MW）
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"{source_name}出力系数文件不存在: {file_path}")
        
        try:
            # 先尝试读取带表头的格式
            df = pd.read_excel(file_path)
            
            # 检查行数
            actual_rows = len(df)
            if total_hours is not None:
                if actual_rows > total_hours:
                    print(f"[注意] {source_name} 读取到了 {actual_rows} 行数据 (标准应为{total_hours}行)。将只使用前{total_hours}行。")
                    df = df.iloc[:total_hours]
                elif actual_rows < total_hours:
                    raise ValueError(f"{source_name}数据行数不足：需要{total_hours}行，实际{actual_rows}行")
            else:
                # 使用所有数据行
                print(f"[注意] {source_name} 读取到了 {actual_rows} 行数据，将使用所有数据行。")
            
            # 判断数据格式
            if 'Time' in df.columns or 'time' in df.columns:
                # 格式2：包含Time列和功率列（MW单位）
                # 查找功率列（可能是 P_风电_MW, P_光伏_MW 等）
                power_col = None
                for col in df.columns:
                    if col.startswith('P_') and col.endswith('_MW'):
                        power_col = col
                        break
                
                if power_col is None:
                    raise ValueError(f"{source_name}数据文件中未找到功率列（格式应为'P_XXX_MW'）")
                
                # 读取功率数据（MW单位）
                power_mw = df[power_col].values
                # 直接使用MW单位
                power_output = power_mw
                
                print(f"[成功] 已加载 {source_name} 数据（功率格式），行数: {len(df)}，出力范围: {power_output.min():.2f} - {power_output.max():.2f} MW")
            else:
                # 格式1：第1列是出力系数
                coefficient = df.iloc[:, 0].values
                
                # 计算出力：出力系数 × 装机容量
                power_output = coefficient * installed_capacity
                
                print(f"[成功] 已加载 {source_name} 数据（系数格式），行数: {len(df)}，出力范围: {power_output.min():.2f} - {power_output.max():.2f} MW")
            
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
        - 火电固定出力 = 装机容量 × 调节参数（如40%）
        
        参数:
        - installed_capacity: 装机容量（MW）
        - regulation_factor: 调节参数（默认0.40，即40%）
        - total_hours: 总小时数（默认8760）
        
        返回:
        - 8760小时的固定出力数组（MW）
        """
        fixed_output = installed_capacity * regulation_factor
        thermal_power = np.full(total_hours, fixed_output)
        print(f"[成功] 火电固定出力计算完成：{fixed_output:.2f} MW（容量×{regulation_factor*100:.0f}%）")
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
        
        # 设置默认值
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
        加载典型日输电曲线（向后兼容函数，推荐使用load_seasonal_curves）
        
        参数:
        - file_path: Excel或CSV文件路径（可选）
        - curve: 直接提供曲线数组（可选）
        - curve_type: 曲线类型，'three_segment' 或 'five_segment'
        - season: 季节类型，'summer'（夏季）或 'winter'（冬季）
                   向后兼容：'flood'（等同于'summer'），'non_flood'（等同于'winter'）
        
        返回:
        - 24小时典型日曲线数组（峰谷比或能量分配系数）
        
        注意:
        - Excel文件应包含"夏季"和"冬季"两列，每列24个数值
        - 如果使用峰谷比格式，各时段值表示相对于平均值的比例
        - 如果使用能量分配系数格式，各时段值总和应为1.0（或24，如果以小时为单位）
        """
        if file_path:
            # 从文件加载
            if file_path.endswith('.xlsx') or file_path.endswith('.xls'):
                # 尝试读取"典型日曲线"sheet（如果存在）
                try:
                    df = pd.read_excel(file_path, sheet_name='典型日曲线')
                except (ValueError, KeyError):
                    # 如果不存在"典型日曲线"sheet，读取默认sheet
                    try:
                        df = pd.read_excel(file_path, sheet_name=0)
                    except:
                        df = pd.read_excel(file_path)
            else:
                df = pd.read_csv(file_path)
            
            # 查找夏季/冬季列（标准格式）
            if '夏季' in df.columns and '冬季' in df.columns:
                if season in ('summer', 'flood'):
                    curve = df['夏季'].values
                elif season in ('winter', 'non_flood'):
                    curve = df['冬季'].values
                else:
                    raise ValueError(f"未知的季节类型: {season}，应使用'summer'或'winter'")
            elif 'summer' in df.columns and 'winter' in df.columns:
                # 支持英文列名
                if season in ('summer', 'flood'):
                    curve = df['summer'].values
                elif season in ('winter', 'non_flood'):
                    curve = df['winter'].values
                else:
                    raise ValueError(f"未知的季节类型: {season}，应使用'summer'或'winter'")
            else:
                # 如果没有找到列名，使用位置索引
                if season in ('summer', 'flood'):
                    curve = df.iloc[:, 1].values  # 第二列（夏季）
                elif season in ('winter', 'non_flood'):
                    curve = df.iloc[:, 2].values  # 第三列（冬季）
                else:
                    raise ValueError(f"未知的季节类型: {season}，且无法通过位置索引识别（需要'夏季'/'冬季'列名）")
        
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
        - curve: 24小时典型日曲线数组
        - tolerance: 判断为能量分配系数的容差（默认0.01，即总和在0.99~1.01之间）
        
        返回:
        - (format_type, message): 格式类型（'peak_valley'、'allocation_coefficient' 或 'fixed_power'）和说明信息
        """
        curve_sum = np.sum(curve)
        curve_mean = np.mean(curve)
        curve_max = np.max(curve)
        curve_min = np.min(curve)
        
        # 检查是否为能量分配系数格式（总和接近1.0）
        if abs(curve_sum - 1.0) <= tolerance:
            return 'allocation_coefficient', f"检测为能量分配系数格式（总和={curve_sum:.6f}）"
        
        # 检查是否为固定出力值格式（数值较大，通常在1000以上）
        # 固定出力值格式：数值较大（通常>500），且变化范围较大
        if curve_max > 500 and (curve_max - curve_min) > 100:
            return 'fixed_power', f"检测为固定出力值格式（最大值={curve_max:.2f}，最小值={curve_min:.2f}，总和={curve_sum:.2f}）"
        
        # 检查是否为峰谷比格式（平均值接近1.0或总和在合理范围内）
        # 峰谷比格式：总和通常在15~30之间（取决于峰谷差异），平均值接近1.0
        if curve_mean > 0 and (abs(curve_mean - 1.0) <= 0.5 or (curve_sum >= 10 and curve_sum <= 50)):
            return 'peak_valley', f"检测为峰谷比格式（总和={curve_sum:.4f}，平均值={curve_mean:.4f}）"
        
        # 如果无法确定，默认视为峰谷比格式
        return 'peak_valley', f"无法确定格式，默认为峰谷比格式（总和={curve_sum:.4f}，平均值={curve_mean:.4f}）"
    
    @staticmethod
    def normalize_to_peak_valley(curve: np.ndarray, format_type: str = None) -> Tuple[np.ndarray, str]:
        """
        将曲线统一转换为峰谷比格式（内部使用格式）
        
        参数:
        - curve: 24小时典型日曲线数组
        - format_type: 曲线格式类型（'peak_valley' 或 'allocation_coefficient'），如果为None则自动检测
        
        返回:
        - (normalized_curve, format_info): 归一化后的峰谷比曲线和格式信息
        """
        if format_type is None:
            format_type, format_info = DataLoader.detect_curve_format(curve)
        else:
            if format_type == 'peak_valley':
                format_info = "峰谷比格式"
            elif format_type == 'allocation_coefficient':
                format_info = "能量分配系数格式"
            else:
                format_type, format_info = DataLoader.detect_curve_format(curve)
        
        # 转换为峰谷比格式
        if format_type == 'allocation_coefficient':
            # 从能量分配系数转换为峰谷比（归一化后平均值=1.0）
            normalized_curve = allocation_coefficient_to_peak_valley(curve, normalize=True)
            conversion_info = f"已从能量分配系数转换为峰谷比格式"
        else:
            # 已经是峰谷比格式，归一化使平均值为1.0
            curve_mean = np.mean(curve)
            if curve_mean > 0:
                normalized_curve = curve / curve_mean
            else:
                normalized_curve = np.ones_like(curve)
            conversion_info = f"已归一化为峰谷比格式（平均值=1.0）"
        
        full_info = f"{format_info}，{conversion_info}"
        return normalized_curve, full_info
    
    @staticmethod
    def load_seasonal_curves(file_path: Optional[str] = None, 
                             auto_detect_format: bool = True,
                             normalize_to_peak_valley: bool = True,
                             use_fixed_power: bool = False) -> Dict[str, np.ndarray]:
        """
        加载季节性典型日输电曲线（夏季和冬季）
        
        参数:
        - file_path: Excel或CSV文件路径
                     文件格式要求：
                     - 必须包含"夏季"和"冬季"两列（或'summer'和'winter'）
                     - 每列24个数值，表示24小时的曲线值
                     - 数值可以是峰谷比（相对平均值）、能量分配系数（总和=1.0）或固定出力值（MW）
        - auto_detect_format: 是否自动检测格式（默认True）
        - normalize_to_peak_valley: 是否统一转换为峰谷比格式（默认True）
                                   如果检测到固定出力值格式，将忽略此参数，直接返回原始值
        - use_fixed_power: 是否强制使用固定出力值格式（默认False）
                          如果为True，将不进行格式转换，直接返回原始值
        
        返回:
        - 包含 'summer' 和 'winter' 两个键的字典，每个值为24小时典型日曲线数组
        - 如果 normalize_to_peak_valley=True 且不是固定出力值格式，返回值为归一化后的峰谷比格式（平均值=1.0）
        - 如果是固定出力值格式，返回值为原始固定出力值（MW）
        - 字典还包含 'format_info' 键，提供格式识别信息
        - 字典还包含 'is_fixed_power' 键，标识是否为固定出力值格式
        """
        if file_path is None:
            raise ValueError("必须提供文件路径以加载季节性曲线")
        
        # 从文件加载
        if file_path.endswith('.xlsx') or file_path.endswith('.xls'):
            # 尝试读取"典型日曲线"sheet（如果存在）
            try:
                df = pd.read_excel(file_path, sheet_name='典型日曲线')
            except (ValueError, KeyError):
                # 如果不存在"典型日曲线"sheet，读取默认sheet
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
            # 尝试使用位置索引（假设第一列是小时，第二列是夏季，第三列是冬季）
            if df.shape[1] >= 3:
                summer_curve = df.iloc[:, 1].values  # 第二列
                winter_curve = df.iloc[:, 2].values  # 第三列
            else:
                raise ValueError(f"无法找到夏季和冬季列。文件列名: {df.columns.tolist()}")
        
        # 验证曲线长度
        if len(summer_curve) != 24:
            raise ValueError(f"夏季曲线必须为24小时，实际为{len(summer_curve)}小时")
        if len(winter_curve) != 24:
            raise ValueError(f"冬季曲线必须为24小时，实际为{len(winter_curve)}小时")
        
        # 自动检测格式
        format_info = {}
        is_fixed_power = use_fixed_power
        
        if auto_detect_format or normalize_to_peak_valley or use_fixed_power:
            # 检测夏季曲线格式
            summer_format, summer_info = DataLoader.detect_curve_format(summer_curve)
            format_info['summer'] = summer_info
            
            # 检测冬季曲线格式
            winter_format, winter_info = DataLoader.detect_curve_format(winter_curve)
            format_info['winter'] = winter_info
            
            # 检查是否为固定出力值格式
            if not is_fixed_power:
                is_fixed_power = (summer_format == 'fixed_power' or winter_format == 'fixed_power')
            
            # 打印格式识别信息
            print(f"📊 曲线格式识别结果：")
            print(f"  夏季曲线：{summer_info}")
            print(f"  冬季曲线：{winter_info}")
            
            # 如果是固定出力值格式，直接返回原始值，不进行归一化
            if is_fixed_power:
                print(f"  ⚠️  检测到固定出力值格式，将直接使用原始出力值（MW）作为约束")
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
        - curve_type: 曲线类型（暂未使用，保留用于未来扩展）
        - season: 季节类型，'summer'/'flood' 或 'winter'/'non_flood'
        """
        curve = np.zeros(24)
        
        if season in ('summer', 'flood'):
            # 夏季曲线：1-11时为0.7，11-22时为1.0，22-24时为0.7
            curve[0:11] = 0.7
            curve[11:22] = 1.0
            curve[22:24] = 0.7
        elif season in ('winter', 'non_flood'):
            # 冬季曲线：1-22时为1.0，22-23时为0.7，23-24时为1.0
            curve[0:22] = 1.0
            curve[22:23] = 0.7
            curve[23:24] = 1.0
        else:
            raise ValueError(f"未知的季节类型: {season}，应使用'summer'或'winter'")
        
        return curve
    
    @staticmethod
    def create_typical_day_curve(curve_type: str = 'three_segment',
                                 season: str = 'summer') -> np.ndarray:
        """
        创建典型日输电曲线（使用默认曲线）
        
        参数:
        - curve_type: 曲线类型，'three_segment' 或 'five_segment'
        - season: 季节类型，'summer'（夏季）或 'winter'（冬季）
                   向后兼容：'flood'（等同于'summer'），'non_flood'（等同于'winter'）
        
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
        # 月尺度水电发电量 (MWh) - 示例数据
        monthly_hydro_generation = np.array([
            500000, 450000, 600000, 800000, 1200000, 1500000,  # 1-6月
            1800000, 1600000, 1000000, 700000, 550000, 500000   # 7-12月
        ])
        
        # 月尺度入库流量 (m³/s) - 示例数据
        monthly_inflow = np.array([
            200, 180, 250, 350, 500, 600,  # 1-6月
            700, 650, 400, 280, 220, 200   # 7-12月
        ])
        
        # 生成8760小时的风电和光伏出力（365天）
        hours_per_year = 8760  # 365天 * 24小时
        np.random.seed(42)
        # 风电：日变化 + 季节性变化
        hours = np.arange(hours_per_year)
        wind_base = 1000  # MW (原100万kW)
        wind_daily = 500 * np.sin(2 * np.pi * hours / 24 - np.pi/2) + wind_base
        wind_seasonal = 300 * np.sin(2 * np.pi * hours / hours_per_year - np.pi/2)
        wind_power = np.maximum(0, wind_daily + wind_seasonal + np.random.normal(0, 100, hours_per_year))
        
        # 光伏：明显的日变化
        solar_base = 800  # MW (原80万kW)
        solar_daily = 600 * np.sin(2 * np.pi * hours / 24 - np.pi)
        solar_daily = np.maximum(0, solar_daily)
        solar_seasonal = 200 * np.sin(2 * np.pi * hours / hours_per_year - np.pi/2)
        solar_power = np.maximum(0, solar_base + solar_daily + solar_seasonal + 
                                np.random.normal(0, 50, hours_per_year))
        
        # 验证数据长度
        assert len(wind_power) == hours_per_year, f"风电出力长度应为{hours_per_year}，实际为{len(wind_power)}"
        assert len(solar_power) == hours_per_year, f"光伏出力长度应为{hours_per_year}，实际为{len(solar_power)}"
        
        # 水库参数
        reservoir_params = {
            'installed_capacity': 2000,  # MW (原200万kW)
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


