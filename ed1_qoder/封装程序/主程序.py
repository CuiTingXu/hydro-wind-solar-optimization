"""
水风光互补系统整合主程序
整合SOP模型和优化模型，实现完整计算流程
"""

import os
import sys
import json
import numpy as np
import pandas as pd
import warnings
from pathlib import Path
import time
from datetime import timedelta

# 添加路径以便导入模块
current_dir = Path(__file__).parent
sys.path.insert(0, str(current_dir))
sys.path.insert(0, str(current_dir / '03_模拟运行'))  # 第三步：模拟运行模块
sys.path.insert(0, str(current_dir / '01_SOP计算'))  # 第一步：SOP计算模块
sys.path.insert(0, str(current_dir / '02_输电曲线确定' / 'utils'))  # 第二步：输电曲线确定工具
sys.path.insert(0, str(current_dir / '04_经济计算'))  # 第四步：经济计算模块
sys.path.insert(0, str(current_dir / '05_批量运行工具'))  # 第五步：批量运行工具

warnings.filterwarnings('ignore')

# 导入优化模型相关模块（第三步：模拟运行）
from multi_source_optimization import MultiSourceOptimization
from data_loader import DataLoader
from visualization import ResultVisualizer

# 导入处理工具（第二步：输电曲线确定）
from 季节发电量处理 import SeasonalPowerGeneration
from 日到小时曲线转换 import DailyToHourlyCurve
from 负荷转三段线 import LoadToThreeSegment
from 负荷数据模块 import LoadDataModule

# 导入经济分析模块
# 注意：由于Python不允许以数字开头的模块名，直接导入子模块
import economic_analysis
from economic_analysis import calculate_economic_indicators


class IntegratedModel:
    """整合模型类"""
    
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
        
        # SOP程序目录（第一步：SOP计算）
        sop_dir = current_dir / '01_SOP计算'
        if not sop_dir.exists():
            raise FileNotFoundError(f"SOP程序目录不存在: {sop_dir}")
        
        original_dir = os.getcwd()
        try:
            # 切换到SOP目录（某些函数可能需要相对路径）
            os.chdir(sop_dir)
            
            # 使用importlib从指定路径加载模块
            import importlib.util
            sop_main_path = sop_dir / 'main.py'
            spec = importlib.util.spec_from_file_location("sop_main", sop_main_path)
            sop_main = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(sop_main)
            
            import numpy as np
            
            # 修改SOP程序的全局参数
            # 文件路径应该是相对于SOP目录的
            inflow_file = sop_config['data_files']['inflow_file']
            lgZV_file = sop_config['data_files']['lgZV_file']
            lgZQ_file = sop_config['data_files']['lgZQ_file']
            
            # 如果是相对路径，转换为相对于data目录的路径
            if not os.path.isabs(inflow_file):
                # 从data目录读取文件
                data_dir = current_dir / 'data'
                inflow_file = str(data_dir / os.path.basename(inflow_file))
                lgZV_file = str(data_dir / os.path.basename(lgZV_file))
                lgZQ_file = str(data_dir / os.path.basename(lgZQ_file))
            
            sop_main.DATA_FILES = {
                'inflow': inflow_file,
                'lgZV': lgZV_file,
                'lgZQ': lgZQ_file
            }
            sop_main.Z_dead = sop_config['water_level_params']['Z_dead']
            sop_main.Z_normal = sop_config['water_level_params']['Z_normal']
            sop_main.Z_control = sop_config['water_level_params']['Z_control']
            sop_main.Zstr = sop_config['water_level_params']['Zstr']
            sop_main.K1 = sop_config['power_station_params']['K1']
            sop_main.qmin = sop_config['power_station_params']['qmin']
            sop_main.qmax = sop_config['power_station_params']['qmax']
            sop_main.Nfirm1 = sop_config['power_station_params']['Nfirm1']
            sop_main.Nmax1 = sop_config['power_station_params']['Nmax1']
            sop_main.Zdead_storage = sop_config['storage_params']['Zdead_storage']
            sop_main.Znormal_storage = sop_config['storage_params']['Znormal_storage']
            sop_main.accuracy_storage = sop_config['storage_params']['accuracy_storage']
            
            # Power2Water参数
            sop_main.V_lower = sop_config['power2water_params']['V_lower']
            sop_main.V_upper = sop_config['power2water_params']['V_upper']
            
            # 运行SOP计算
            print("\n正在运行SOP计算...")
            # 步骤1: 计算蓄能曲线
            coe_StorageEnergy, storage_results = sop_main.calculate_available_storage()
            
            # 步骤2: 计算SOP运行策略
            sop_results, water_discard, water_hp, f_1, m, n = sop_main.calculate_sop(coe_StorageEnergy)
            
            # 提取月尺度数据
            # 从SOP结果中提取12个月的发电量和入库流量
            # sop_results是(m*n, 6)的数组，其中m是年数，n是月数（通常n=12）
            # 第0列是来流径流，第4列是出力
            
            # 计算月尺度发电量（万kWH）
            # 出力是万kW，需要乘以小时数得到万kWH
            # 假设每个月30.4天，每天24小时
            monthly_power = sop_results[:, 4]  # 万kW
            
            # 检查出力是否为负数
            negative_power_count = np.sum(monthly_power < 0)
            if negative_power_count > 0:
                print(f"\n⚠️  警告: 检测到 {negative_power_count} 个月的出力为负数")
                print(f"   负数出力的月份: {np.where(monthly_power < 0)[0] + 1}")
                print(f"   负数出力的值: {monthly_power[monthly_power < 0]}")
                print(f"   正在将负数出力修正为0...")
                monthly_power = np.maximum(monthly_power, 0)  # 将负数设为0
            
            monthly_hours = 30.4 * 24  # 每月小时数
            monthly_hydro_generation = monthly_power * monthly_hours  # 万kWH
            
            # 如果有多年的数据，只取第一年（前12个月）
            if len(monthly_hydro_generation) > 12:
                monthly_hydro_generation = monthly_hydro_generation[:12]
                monthly_inflow = sop_results[:12, 0]  # m³/s
            else:
                monthly_inflow = sop_results[:, 0]  # m³/s
            
            # 确保是12个月的数据
            if len(monthly_hydro_generation) != 12:
                raise ValueError(f"SOP计算结果不是12个月，而是{len(monthly_hydro_generation)}个月")
            
            elapsed_time = time.time() - start_time
            print(f"\nSOP计算完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
            print(f"  月尺度水电发电量 (万kWH): {monthly_hydro_generation}")
            print(f"  月尺度入库流量 (m³/s): {monthly_inflow}")
            
            self.sop_results = sop_results
            
            return monthly_hydro_generation, monthly_inflow
            
        except Exception as e:
            print(f"\nSOP计算失败: {str(e)}")
            raise
        finally:
            os.chdir(original_dir)
    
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
        
        # 3. 加载典型日输电曲线或使用固定值方法
        print("\n加载通道出力值...")
        
        # 检查是否使用固定值方法（仅当水电开启时可用）
        channel_output_method = opt_config.get('channel_output_method', {})
        method = channel_output_method.get('method', 'existing')
        hydro_enabled = power_sources_config.get('hydro', {}).get('enabled', False)
        
        if method == 'fixed' and hydro_enabled:
            # 使用固定值方法：8760小时全等于固定值
            fixed_value = channel_output_method.get('fixed_value')
            if fixed_value is None:
                raise ValueError("使用固定值方法时，必须设置固定出力值（optimization_config.channel_output_method.fixed_value）")
            
            try:
                fixed_value = float(fixed_value)
            except (ValueError, TypeError):
                raise ValueError(f"固定出力值必须是数字，当前值: {fixed_value}")
            
            # 生成8760小时的固定值数组
            fixed_curve = np.full(8760, fixed_value, dtype=np.float64)
            data['hourly_transmission_curve'] = fixed_curve
            data['seasonal_curves'] = None
            data['typical_day_curve'] = None
            print(f"  ✓ 使用固定值方法：8760小时通道出力值全部等于 {fixed_value} 万kW")
            print(f"  固定值范围: {fixed_curve.min():.2f} - {fixed_curve.max():.2f} 万kW")
            print(f"  总发电量: {fixed_curve.sum():.2f} 万kWH")
            return data
        elif method == 'fixed' and not hydro_enabled:
            # 如果选择了固定值方法但水电未开启，给出警告并使用现有方法
            print(f"  ⚠️  警告：固定值方法仅当水电开启时可用，当前水电未开启，将使用现有方法")
            method = 'existing'
        
        # 使用现有方法：根据负荷数据或典型日曲线生成
        print("  使用现有方法：根据负荷数据或典型日曲线生成...")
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
        
        # 气电作为调节电源，不再使用出力系数文件
        # 气电出力在优化运行时根据通道需求动态计算，不在此处计算每日发电量
        hourly_gas_power = None
        if gas_enabled:
            print(f"   注意：气电作为调节电源，在优化运行时根据通道需求动态出力，不在此处计算每日发电量")
        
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
                status = "✓ 出力高" if season in high_clean_energy_seasons else ""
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
        
        # 气电作为调节电源，不再使用出力系数文件
        # 气电出力在优化运行时根据通道需求动态计算，不在此处计算每日发电量
        gas_config = power_sources_config.get('gas', {})
        gas_enabled = gas_config.get('enabled', False)
        hourly_gas_power = None
        if gas_enabled:
            print(f"   注意：气电作为调节电源，在优化运行时根据通道需求动态出力，不在此处计算每日发电量")
        
        # 从负荷数据文件生成三段线曲线
        load_data_file = opt_config.get('load_data_file')
        if not load_data_file:
            raise FileNotFoundError("未在config.json中配置 load_data_file，无法从负荷数据生成输电曲线")
        
        # 处理相对路径
        if not os.path.isabs(load_data_file):
            load_data_file = str(self.config_dir / load_data_file)
        else:
            load_data_file = str(Path(load_data_file))
        
        if not os.path.exists(load_data_file):
            raise FileNotFoundError(f"负荷数据文件不存在: {load_data_file}")
        
        print(f"\n2. 从负荷数据生成三段线曲线...")
        print(f"   负荷数据文件: {load_data_file}")
        curve_result = LoadToThreeSegment.process_load_data_file(
            file_path=load_data_file,
            summer_col='夏季',
            autumn_col='冬季',
            hour_col=None,
            ensure_equal_before_after=False,
            output_file=None
        )
        
        # 加载三段线曲线（使用DailyToHourlyCurve的方法来获取完整的格式信息）
        temp_curve_file = self.config_dir / 'output' / 'temp_三段线曲线.xlsx'
        output_dir = temp_curve_file.parent
        output_dir.mkdir(exist_ok=True)
        
        # 保存为Excel格式
        df_curves = pd.DataFrame({
            '小时': range(1, 25),
            '春季': curve_result.get('spring', curve_result['autumn']),  # 如果不存在，使用冬季
            '夏季': curve_result['summer'],
            '秋季': curve_result['summer'],  # 使用夏季曲线
            '冬季': curve_result['autumn']
        })
        df_curves.to_excel(temp_curve_file, index=False)
        
        # 使用DailyToHourlyCurve的方法加载曲线（这样可以获得格式信息）
        transmission_curves = DailyToHourlyCurve.load_transmission_curve(str(temp_curve_file))
        print(f"   三段线曲线已生成（临时文件）: {temp_curve_file}")
        
        # 读取清洁能源出力高的季节
        seasonal_gen_file = self.config_dir / 'output' / '季节发电量统计.xlsx'
        high_clean_energy_seasons = []
        if seasonal_gen_file.exists():
            high_clean_energy_seasons = DailyToHourlyCurve.load_clean_energy_high_seasons(str(seasonal_gen_file))
        
        if high_clean_energy_seasons:
            season_names_map = {
                'spring': '春季',
                'summer': '夏季',
                'autumn': '秋季',
                'winter': '冬季'
            }
            season_names_list = [season_names_map.get(s, s) for s in high_clean_energy_seasons]
            print(f"\n3. 清洁能源出力高的季节: {', '.join(season_names_list)}")
            print(f"   这些季节的输电曲线将被增强")
        
        # 读取清洁能源增强参数
        enhancement_config = opt_config.get('clean_energy_enhancement', {})
        power_increase_factor = enhancement_config.get('power_increase_factor', 1.15)
        peak_extension_hours = enhancement_config.get('peak_extension_hours', 2)
        
        print(f"\n4. 增幅参数:")
        print(f"   功率增加系数: {power_increase_factor} (增加{(power_increase_factor-1)*100:.0f}%)")
        print(f"   高峰时长延长: {peak_extension_hours} 小时")
        
        # 获取火电和气电配置
        thermal_config = power_sources_config.get('thermal', {})
        thermal_installed_capacity = thermal_config.get('installed_capacity', 0) if thermal_config.get('enabled', False) else 0
        
        gas_config = power_sources_config.get('gas', {})
        gas_installed_capacity = gas_config.get('installed_capacity', 0) if gas_config.get('enabled', False) else 0
        
        # 从配置文件读取输电曲线生成参数
        transmission_curve_config = opt_config.get('transmission_curve_generation', {})
        thermal_utilization_rate = transmission_curve_config.get('thermal_utilization_rate', 0.32)
        
        # 生成每日输电曲线
        print(f"\n5. 生成每日输电曲线（8760小时）...")
        print(f"   形状确定：使用季节负荷数据（根据每天所属的季节选择对应的三段线曲线）")
        print(f"   每日发电量计算：")
        print(f"     - 火电：装机容量 × 利用率 × 24小时 = {thermal_installed_capacity * thermal_utilization_rate * 24:.2f} 万kWH/天")
        print(f"     - 水电：月尺度发电量 / 该月天数")
        print(f"     - 风电：从每小时数据计算每日发电量")
        print(f"     - 光伏：从每小时数据计算每日发电量")
        print(f"     - 气电：作为调节电源，在优化运行时根据通道需求动态出力，不在此处计算每日发电量")
        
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
        
        # 检查是否启用通道出力抬升功能（仅当关闭水电时）
        channel_lift_config = opt_config.get('channel_lift', {})
        channel_lift_enabled = channel_lift_config.get('enabled', False) and not hydro_enabled
        
        if channel_lift_enabled:
            print("\n" + "=" * 60)
            print("启用通道出力迭代抬升功能（全局抬升方法，用于减少弃电）")
            print("=" * 60)
            
            # 获取抬升参数
            curtailment_rate_threshold = channel_lift_config.get('curtailment_rate_threshold', 5.0)  # 默认5%
            lift_percentage = channel_lift_config.get('lift_percentage', 5.0)  # 默认5%
            max_iterations = channel_lift_config.get('max_iterations', 5)  # 默认5次
            
            print(f"  抬升方法: 全局抬升（所有时段统一按固定百分比抬升）")
            print(f"  弃电率阈值: {curtailment_rate_threshold}%")
            print(f"  抬升百分比: {lift_percentage}%")
            print(f"  最大迭代次数: {max_iterations}")
            
            # 先运行一次优化，获取初始通道需求曲线和弃电率
            print("\n--- 初始运行（第0次迭代）---")
            print("执行初始优化计算...")
            result = model.optimize()
            
            if not result['success']:
                raise RuntimeError(f"优化失败: {result.get('message', '未知错误')}")
            
            # 获取初始结果
            initial_results_df = model.get_results()
            
            # 获取原始通道需求曲线
            original_channel_demand = None
            if '通道出力(万kW)' in initial_results_df.columns:
                original_channel_demand = initial_results_df['通道出力(万kW)'].values.copy()
            elif hasattr(model, 'channel_demand') and model.channel_demand is not None:
                original_channel_demand = model.channel_demand.copy()
            else:
                print("警告：无法获取通道需求曲线，通道出力抬升功能将无法使用")
                channel_lift_enabled = False
            
            # 计算初始弃电率
            if '弃电(万kW)' in initial_results_df.columns and '总出力(万kW)' in initial_results_df.columns:
                total_curtailment = initial_results_df['弃电(万kW)'].sum()  # 万kWh
                system_total_generation = initial_results_df['总出力(万kW)'].sum()  # 万kWh
                if system_total_generation > 0:
                    initial_curtailment_rate = (total_curtailment / system_total_generation) * 100  # 百分比
                else:
                    initial_curtailment_rate = 0
            else:
                initial_curtailment_rate = 0
            
            print(f"  初始弃电率: {initial_curtailment_rate:.2f}%")
            
            # 如果初始弃电率已经低于阈值，不需要抬升
            if initial_curtailment_rate <= curtailment_rate_threshold:
                print(f"  ✓ 初始弃电率已低于阈值（{initial_curtailment_rate:.2f}% <= {curtailment_rate_threshold}%），无需抬升")
                channel_lift_enabled = False
                results_df = initial_results_df
            
            # 计算系统最大可能出力（作为抬升上限）
            # 系统最大可能出力 = 所有电源装机容量之和
            max_system_power = 0
            for source_key, source_config in power_sources_config.items():
                if source_config.get('enabled', False):
                    max_system_power += source_config.get('installed_capacity', 0)
            
            print(f"  系统最大可能出力: {max_system_power:.2f} 万kW")
            
            if channel_lift_enabled:
                # 迭代抬升通道出力
                current_channel_demand = original_channel_demand.copy()
                iteration = 0
                final_results_df = None
                final_model = None
                
                while iteration < max_iterations:
                    iteration += 1
                    print(f"\n--- 迭代 {iteration}/{max_iterations} ---")
                    
                    # 更新模型的通道需求
                    if hasattr(model, 'channel_demand'):
                        model.channel_demand = current_channel_demand.copy()
                    
                    # 执行优化
                    print("执行优化计算...")
                    result = model.optimize()
                    
                    if not result['success']:
                        print(f"警告：第{iteration}次迭代优化失败: {result.get('message', '未知错误')}")
                        break
                    
                    # 获取结果
                    results_df = model.get_results()
                    
                    # 计算弃电率
                    if '弃电(万kW)' in results_df.columns and '总出力(万kW)' in results_df.columns:
                        total_curtailment = results_df['弃电(万kW)'].sum()  # 万kWh
                        system_total_generation = results_df['总出力(万kW)'].sum()  # 万kWh
                        if system_total_generation > 0:
                            curtailment_rate = (total_curtailment / system_total_generation) * 100  # 百分比
                        else:
                            curtailment_rate = 0
                    else:
                        curtailment_rate = 0
                    
                    print(f"  当前弃电率: {curtailment_rate:.2f}%")
                    
                    # 检查是否达到目标
                    if curtailment_rate <= curtailment_rate_threshold:
                        print(f"  ✓ 弃电率已降至阈值以下（{curtailment_rate:.2f}% <= {curtailment_rate_threshold}%），停止迭代")
                        final_results_df = results_df
                        final_model = model
                        break
                    
                    # 如果未达到目标，进行抬升
                    if iteration < max_iterations:
                        print(f"  弃电率仍高于阈值，进行通道出力抬升...")
                        
                        # 全局抬升：所有时段都按固定百分比抬升
                        # 计算抬升量：抬升百分比 × 当前通道出力
                        lift_amount = current_channel_demand * (lift_percentage / 100.0)
                        
                        # 所有时段都抬升
                        new_channel_demand = current_channel_demand + lift_amount
                        
                        # 设置抬升上限：不超过系统最大可能出力
                        new_channel_demand = np.minimum(new_channel_demand, max_system_power)
                        
                        # 计算抬升统计
                        avg_lift = np.mean(lift_amount)
                        max_lift = np.max(lift_amount)
                        min_lift = np.min(lift_amount)
                        
                        print(f"  抬升统计:")
                        print(f"    - 抬升时段数: {len(current_channel_demand)}/{len(current_channel_demand)} (全局抬升)")
                        print(f"    - 平均抬升量: {avg_lift:.2f} 万kW")
                        print(f"    - 最小抬升量: {min_lift:.2f} 万kW")
                        print(f"    - 最大抬升量: {max_lift:.2f} 万kW")
                        print(f"    - 抬升后通道出力范围: {np.min(new_channel_demand):.2f} - {np.max(new_channel_demand):.2f} 万kW")
                        
                        # 检查失负荷变化
                        if '失负荷(万kW)' in results_df.columns:
                            current_load_loss = results_df['失负荷(万kW)'].sum()  # 万kWh
                            print(f"    - 当前失负荷: {current_load_loss:.2f} 万kWh")
                        
                        current_channel_demand = new_channel_demand
                    else:
                        # 最后一次迭代，保存结果
                        print(f"  已达到最大迭代次数，停止迭代")
                        final_results_df = results_df
                        final_model = model
            
                # 使用最终结果
                if final_results_df is not None:
                    results_df = final_results_df
                    model = final_model
                    
                    # 保存抬升后的通道出力曲线
                    if current_channel_demand is not None:
                        output_dir = Path(self.config['output_config']['output_dir'])
                        output_dir.mkdir(parents=True, exist_ok=True)
                        
                        # 保存抬升后的最终通道出力曲线
                        lifted_curve_file = output_dir / '最终抬升通道出力.xlsx'
                        lifted_curve_df = pd.DataFrame({
                            '小时': range(1, len(current_channel_demand) + 1),
                            '通道出力(万kW)': current_channel_demand
                        })
                        lifted_curve_df.to_excel(lifted_curve_file, index=False)
                        print(f"\n  抬升后的通道出力曲线已保存: {lifted_curve_file}")
                        
                        # 保存抬升对比
                        if original_channel_demand is not None:
                            comparison_df = pd.DataFrame({
                                '小时': range(1, len(current_channel_demand) + 1),
                                '原始通道出力(万kW)': original_channel_demand,
                                '抬升后通道出力(万kW)': current_channel_demand,
                                '抬升量(万kW)': current_channel_demand - original_channel_demand
                            })
                            comparison_file = output_dir / '通道出力抬升对比.xlsx'
                            comparison_df.to_excel(comparison_file, index=False)
                            print(f"  抬升对比已保存: {comparison_file}")
                else:
                    print("警告：迭代抬升未产生有效结果，使用最后一次迭代结果")
                    results_df = initial_results_df
        
        else:
            # 未启用通道出力抬升，正常执行优化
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
            'result': result if 'result' in locals() else {'success': True}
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
                    # 对于储能，使用"储能总放电量"而不是"储能总发电量"
                    if source_key == 'battery':
                        generation_data.append({
                            '指标': '储能总放电量',
                            '数值': generation,  # 万kWH
                            '单位': '万kWH'
                        })
                    else:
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
        
        # 5. 计算主网支撑率
        # 主网支撑率 = 总失负荷量 / 通道总需求 * 100%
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
            '指标': '主网支撑率',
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
        # 已移除：不再输出负荷率
        # if total_installed_capacity > 0:
        #     theoretical_max_generation = total_installed_capacity * 8760  # 万kWH
        #     if theoretical_max_generation > 0:
        #         load_rate = (system_total_generation / theoretical_max_generation) * 100  # 百分比
        #     else:
        #         load_rate = 0
        # else:
        #     load_rate = 0
        # 
        # system_data.append({
        #     '指标': '负荷率',
        #     '数值': load_rate,
        #     '单位': '%'
        # })
        
        # 8. 计算绿电负荷率
        # 绿电负荷率 = 绿电发电量 / 通道总需求 * 100%
        # 已移除：不再输出绿电负荷率
        # if '通道需求(万kW)' in results_df.columns:
        #     channel_total_demand = results_df['通道需求(万kW)'].sum()  # 万kWh
        # elif '通道出力(万kW)' in results_df.columns:
        #     channel_total_demand = results_df['通道出力(万kW)'].sum()  # 万kWh
        # else:
        #     channel_total_demand = 0
        # 
        # if channel_total_demand > 0:
        #     green_load_rate = (green_generation / channel_total_demand) * 100  # 百分比
        # else:
        #     green_load_rate = 0
        # 
        # system_data.append({
        #     '指标': '绿电负荷率',
        #     '数值': green_load_rate,
        #     '单位': '%'
        # })
        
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
            # 从配置中获取经济分析参数（在外部作用域定义，以便后续使用）
            economic_config = output_config.get('economic_config', {})
            if output_config.get('calculate_economic_indicators', True):
                print("  计算经济指标...")
                try:
                    opt_config = self.config.get('optimization_config', {})
                    power_sources_config = opt_config.get('power_sources', {})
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
                        print(f"    最终上网电价: {tariff:.4f} 元/kWh")
                    else:
                        # 当无法达到目标IRR时，显示电价上限
                        tariff_max = coal_price_recv * 1.20
                        print(f"    最终上网电价: {tariff_max:.4f} 元/kWh (电价上限，无法达到目标IRR)")
                    print(f"    内部收益率(IRR): {economic_results['irr']*100:.2f}%")
                    if economic_results['payback_period']:
                        print(f"    投资回收期: {economic_results['payback_period']:.2f} 年")
                    print(f"    总投资: {economic_results['total_investment']:.2f} 亿元")
                    print(f"    年上网电量: {economic_results['annual_generation']:.2f} 亿kWh")
                    print(f"    弃电率: {economic_results['curtailment_rate']*100:.2f}%")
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
                    if tariff is not None:
                        tariff_display = f"{tariff:.4f}"
                    else:
                        # 当无法达到目标IRR时，显示电价上限
                        tariff_max = economic_config.get('coal_price_recv', 0.45) * 1.20
                        tariff_display = f"{tariff_max:.4f} (电价上限，无法达到目标IRR)"
                    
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
                            f"{economic_results['irr']*100:.2f}%",
                            economic_results['payback_period'] if economic_results['payback_period'] else '无法回收',
                            f"{economic_results['total_investment']:.2f}",
                            f"{economic_results['annual_generation']:.2f}",
                            f"{economic_results['curtailment_rate']*100:.2f}%"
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
            
            # 导入批量处理模块
            # 注意：由于Python不允许以数字开头的模块名，直接导入模块
            try:
                import 批量处理方案
                from 批量处理方案 import BatchProcessor
            except ImportError as e:
                print(f"错误: 无法导入批量处理模块: {str(e)}")
                print("请确保 批量处理方案.py 文件在 封装程序 目录下")
                import traceback
                traceback.print_exc()
                return
            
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


if __name__ == '__main__':
    main()


