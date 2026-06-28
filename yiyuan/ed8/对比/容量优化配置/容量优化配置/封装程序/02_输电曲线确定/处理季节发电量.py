"""
第二步处理：按季节计算各电源的平均每日发电量
从SOP计算结果、风、光数据中提取数据，按季节划分并计算平均每日发电量
"""

import os
import sys
import json
import numpy as np
import pandas as pd
from pathlib import Path

# 添加路径以便导入模块
current_dir = Path(__file__).parent
sys.path.insert(0, str(current_dir))
sys.path.insert(0, str(current_dir / '02_输电曲线确定' / 'utils'))
sys.path.insert(0, str(current_dir.parent / '03_模拟运行'))  # 第三步：模拟运行模块

from 季节发电量处理 import SeasonalPowerGeneration
from data_loader import DataLoader


def load_sop_results(sop_results_file: str = None, monthly_hydro: np.ndarray = None) -> np.ndarray:
    """
    从SOP结果中加载每月水电发电量
    
    参数:
    - sop_results_file: SOP结果Excel文件路径（可选）
    - monthly_hydro: 直接提供12个月的水电发电量数组（可选）
    
    返回:
    - 12个月的水电发电量数组（MWh）
    """
    if monthly_hydro is not None:
        if len(monthly_hydro) != 12:
            raise ValueError(f"水电发电量必须为12个月，实际为{len(monthly_hydro)}个月")
        return monthly_hydro
    
    if sop_results_file and os.path.exists(sop_results_file):
        # 从Excel文件读取
        try:
            # 尝试读取汇总结果或详细结果
            df = pd.read_excel(sop_results_file, sheet_name=None)
            
            # 如果文件中有月尺度数据，直接读取
            if '月尺度水电发电量' in df:
                monthly_data = df['月尺度水电发电量']
                if '水电发电量(MWh)' in monthly_data.columns:
                    monthly_hydro = monthly_data['水电发电量(MWh)'].values
                elif '发电量' in monthly_data.columns:
                    monthly_hydro = monthly_data['发电量'].values
                else:
                    monthly_hydro = monthly_data.iloc[:, 0].values
            else:
                # 从详细结果中计算
                if 'SOP详细结果' in df:
                    df_results = df['SOP详细结果']
                    if '水电站出力(MW)' in df_results.columns:
                        monthly_power = df_results['水电站出力(MW)'].values
                    else:
                        monthly_power = df_results.iloc[:, 4].values  # 第5列是出力
                    
                    # 计算每月发电量（假设每个月30.4天）
                    monthly_hours = 30.4 * 24
                    monthly_hydro = monthly_power * monthly_hours
                    
                    # 如果有多年的数据，只取第一年（前12个月）
                    if len(monthly_hydro) > 12:
                        monthly_hydro = monthly_hydro[:12]
                else:
                    raise ValueError("无法从SOP结果文件中找到月尺度数据")
            
            if len(monthly_hydro) != 12:
                raise ValueError(f"从文件读取的水电发电量不是12个月，而是{len(monthly_hydro)}个月")
            
            return monthly_hydro
            
        except Exception as e:
            print(f"警告：无法从文件读取SOP结果: {e}")
            print("请提供monthly_hydro参数或确保SOP结果文件格式正确")
            raise
    
    raise ValueError("必须提供monthly_hydro参数或有效的sop_results_file路径")


def main():
    """主函数"""
    print("\n" + "=" * 60)
    print("第二步：按季节计算各电源的平均每日发电量")
    print("=" * 60 + "\n")
    
    # 1. 加载配置
    config_file = current_dir / 'config.json'
    if not config_file.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_file}")
    
    with open(config_file, 'r', encoding='utf-8') as f:
        config = json.load(f)
    
    power_sources_config = config.get('optimization_config', {}).get('power_sources', {})
    
    # 2. 加载SOP计算结果（每月水电发电量）
    print("1. 加载SOP计算结果...")
    try:
        # 尝试从多个可能的文件位置读取SOP结果
        possible_files = [
            current_dir / 'output' / 'sop_results.xlsx',
            current_dir / 'output' / 'SOP_Results.xlsx',
            current_dir / 'modules' / 'sop' / 'SOP_Results.xlsx',
            current_dir.parent / 'output' / 'sop_results.xlsx',
        ]
        
        monthly_hydro_generation = None
        
        # 尝试从文件读取
        for sop_file in possible_files:
            if sop_file.exists():
                try:
                    monthly_hydro_generation = load_sop_results(str(sop_file))
                    print(f"   从文件读取SOP结果: {sop_file}")
                    break
                except Exception as e:
                    print(f"   尝试读取 {sop_file} 失败: {e}")
                    continue
        
        # 如果无法从文件读取，提示用户提供数据
        if monthly_hydro_generation is None:
            print("   提示：无法自动读取SOP结果文件")
            print("   请执行以下操作之一：")
            print("   1. 运行 integrated_main.py 的 run_sop_model() 方法获取SOP结果")
            print("   2. 将SOP结果保存为Excel文件，包含12个月的水电发电量数据")
            print("   3. 直接修改此脚本，在代码中提供 monthly_hydro_generation 数组")
            print("\n   当前使用示例数据（请替换为实际数据）...")
            # 示例数据：假设每月的水电发电量
            monthly_hydro_generation = np.array([50000, 45000, 40000, 35000, 30000, 25000,
                                                 30000, 35000, 40000, 45000, 50000, 55000])  # MWh
        
        print(f"   每月水电发电量 (MWh):")
        month_names = ['1月', '2月', '3月', '4月', '5月', '6月', 
                       '7月', '8月', '9月', '10月', '11月', '12月']
        for i, (month, value) in enumerate(zip(month_names, monthly_hydro_generation)):
            print(f"     {month}: {value:.2f} MWh")
        print(f"   年总水电发电量: {np.sum(monthly_hydro_generation):.2f} MWh")
        
    except Exception as e:
        print(f"   错误: {e}")
        import traceback
        traceback.print_exc()
        return
    
    # 3. 加载风、光8760小时数据
    print("\n2. 加载风、光8760小时出力数据...")
    try:
        wind_solar_config = config.get('optimization_config', {}).get('wind_solar_data', {})
        wind_config = power_sources_config.get('wind', {})
        solar_config = power_sources_config.get('solar', {})
        
        wind_enabled = wind_config.get('enabled', False)
        solar_enabled = solar_config.get('enabled', False)
        
        if wind_enabled or solar_enabled:
            # 尝试从文件加载
            data_file = wind_solar_config.get('file_path')
            use_sample_data = wind_solar_config.get('use_sample_data', True)
            
            if data_file and os.path.exists(data_file):
                renewable_data = DataLoader.load_renewable_power(file_path=data_file)
                hourly_wind_power = renewable_data.get('wind_power', np.zeros(8760))
                hourly_solar_power = renewable_data.get('solar_power', np.zeros(8760))
                print(f"   从文件加载: {data_file}")
            elif use_sample_data:
                # 使用示例数据
                print("   使用示例数据生成8760小时风、光出力...")
                sample_data = DataLoader.create_sample_data()
                hourly_wind_power = sample_data.get('wind_power', np.zeros(8760))
                hourly_solar_power = sample_data.get('solar_power', np.zeros(8760))
            else:
                raise ValueError("必须提供风、光数据文件或启用示例数据")
            
            if not wind_enabled:
                hourly_wind_power = np.zeros(8760)
            if not solar_enabled:
                hourly_solar_power = np.zeros(8760)
            
            print(f"   风电出力范围: {hourly_wind_power.min():.2f} - {hourly_wind_power.max():.2f} MW")
            print(f"   光伏出力范围: {hourly_solar_power.min():.2f} - {hourly_solar_power.max():.2f} MW")
        else:
            hourly_wind_power = np.zeros(8760)
            hourly_solar_power = np.zeros(8760)
            print("   风、光电源未启用")
        
    except Exception as e:
        print(f"   错误: {e}")
        return
    
    # 4. 获取火电装机容量
    print("\n3. 获取火电配置...")
    thermal_config = power_sources_config.get('thermal', {})
    thermal_installed_capacity = thermal_config.get('installed_capacity', 0)
    thermal_enabled = thermal_config.get('enabled', False)
    print(f"   火电装机容量: {thermal_installed_capacity} MW")
    print(f"   火电启用状态: {'启用' if thermal_enabled else '未启用'}")
    
    # 5. 处理所有电源的季节发电量
    print("\n4. 计算各季节的平均每日发电量...")
    try:
        result = SeasonalPowerGeneration.process_all_sources(
            monthly_hydro_generation=monthly_hydro_generation,
            hourly_wind_power=hourly_wind_power,
            hourly_solar_power=hourly_solar_power,
            thermal_installed_capacity=thermal_installed_capacity,
            power_sources_config=power_sources_config,
            season_type='four_seasons',  # 使用四季模式
            thermal_utilization_rate=0.32  # 32%利用率
        )
        
        print("\n计算结果:")
        print("-" * 60)
        season_names = {
            'spring': '春季',
            'summer': '夏季',
            'autumn': '秋季',
            'winter': '冬季'
        }
        for season, data in result.items():
            season_name = season_names.get(season, season)
            print(f"\n{season_name}:")
            print(f"  水电平均每日发电量: {data['hydro']:.2f} MWh/天")
            print(f"  风电平均每日发电量: {data['wind']:.2f} MWh/天")
            print(f"  光伏平均每日发电量: {data['solar']:.2f} MWh/天")
            print(f"  火电每日发电量: {data['thermal']:.2f} MWh/天")
            total = data['hydro'] + data['wind'] + data['solar'] + data['thermal']
            print(f"  每日总发电量: {total:.2f} MWh/天")
        
    except Exception as e:
        print(f"   错误: {e}")
        import traceback
        traceback.print_exc()
        return
    
    # 6. 保存结果到Excel
    print("\n5. 保存结果到Excel...")
    try:
        output_dir = current_dir / 'output'
        output_dir.mkdir(exist_ok=True)
        output_file = output_dir / '季节发电量统计.xlsx'
        
        SeasonalPowerGeneration.save_to_excel(
            result=result,
            output_file=str(output_file),
            season_type='four_seasons'
        )
        
        print(f"\n处理完成！结果已保存到: {output_file}")
        
    except Exception as e:
        print(f"   错误: {e}")
        import traceback
        traceback.print_exc()
        return


if __name__ == '__main__':
    main()

