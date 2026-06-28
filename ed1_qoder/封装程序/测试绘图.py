"""
测试新的绘图功能
"""
import numpy as np
import pandas as pd
from pathlib import Path
import sys

# 导入主程序中的类
sys.path.insert(0, str(Path(__file__).parent))
from 主程序_重构版 import Visualizer, DataLoader, MainProgram

# 读取已有的结果数据
output_dir = Path('output/ssp126')
excel_file = output_dir / '优化结果汇总_ssp126.xlsx'

if excel_file.exists():
    print("找到已有结果文件，重新生成图表...")
    df = pd.read_excel(excel_file)
    top_scheme = df.iloc[0]['方案编号']
    print(f"为最优方案 {top_scheme} 重新生成图表...")
    
    # 需要重新运行优化来获取完整的results数据
    print("\n由于需要完整数据，运行快速测试...")
    
    # 加载数据
    data_dir = Path('输入数据/输入数据')
    
    # 加载基本数据
    wind_file = data_dir / '风电小时尺度出力.xlsx'
    solar_file = data_dir / '光伏小时尺度出力.xlsx'
    
    wind_df = DataLoader.load_renewable_power(str(wind_file), 'ssp126')
    solar_df = DataLoader.load_renewable_power(str(solar_file), 'ssp126')
    
    # 只取前8760小时用于测试
    wind_power = wind_df['P_风电_MW'].values[:8760]
    solar_power = solar_df['P_光伏_MW'].values[:8760]
    
    # 创建模拟的results数据用于测试绘图
    T = 8760
    results = {
        'load': np.random.uniform(12000, 16000, T),
        'wind': wind_power * 3.5,  # 假设3500MW装机
        'solar': solar_power * 13.0,  # 假设13000MW装机
        'hydro': np.random.uniform(0, 4200, T),
        'storage_discharge': np.random.uniform(0, 2000, T) * 0.3,
        'storage_charge': np.random.uniform(0, 2000, T) * 0.2,
        'curtailment': np.random.uniform(0, 5000, T) * 0.1,
        'storage_soc': np.random.uniform(0.2, 0.8, T),
        'shortage': np.zeros(T),
        'total_supply': np.zeros(T)
    }
    
    # 测试绘图
    test_dir = output_dir / '测试_方案630'
    print(f"\n生成测试图表到: {test_dir}")
    
    Visualizer.plot_yearly_dispatch(results, 2035, str(test_dir))
    
    print("\n✅ 测试完成！请检查生成的图片。")
    print(f"   图片位置: {test_dir / '2035年四季调度结果.png'}")
    
else:
    print("未找到结果文件，请先运行主程序。")
