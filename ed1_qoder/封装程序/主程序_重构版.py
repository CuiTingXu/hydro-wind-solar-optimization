"""
水风光储多能互补系统优化主程序（重构版）
============================================
目标：极端气候条件下低出力风险最小化
电源类型：水电、风电、光伏、储能
时间范围：2035-2065年（30年）
单位：MW

核心逻辑（"填方块"模式）：
1. 风光出力固定，优先消纳
2. 负荷曲线为目标送电曲线（四季各一条三段线）
3. 超出部分形成弃电（可用于储能充电）
4. 不足部分由水电和储能补充
5. 水电装机固定4200MW用于调峰
"""

import os
import sys
import json
import numpy as np
import pandas as pd
import warnings
import time
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, Tuple, List, Optional
from scipy.optimize import minimize, linprog
from scipy import interpolate
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.font_manager import FontProperties

warnings.filterwarnings('ignore')

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS']
plt.rcParams['axes.unicode_minus'] = False

# ==============================================================================
# 模块1：水电SOP计算模块（支持30年数据）
# ==============================================================================

class HydroSOP:
    """水电站标准运行策略计算（支持30年月度数据）"""
    
    def __init__(self, config: Dict):
        """初始化水电SOP计算器"""
        self.Z_dead = config['Z_dead']  # 死水位(m)
        self.Z_normal = config['Z_normal']  # 正常蓄水位(m)
        self.Z_control = config['Z_control']  # 控制水位(m)
        self.Zstr = config['Zstr']  # 初始水位(m)
        self.K1 = config['K1']  # 综合出力系数
        self.qmin = config['qmin']  # 最小发电流量(m³/s)
        self.qmax = config['qmax']  # 最大发电流量(m³/s)
        self.Nfirm = config['Nfirm']  # 保证出力(MW)
        self.Nmax = config['Nmax']  # 装机容量(MW)
        self.V_lower = config['V_lower']  # 最小库容(亿m³)
        self.V_upper = config['V_upper']  # 最大库容(亿m³)
        
        # 加载特性曲线
        self.lgZV = np.loadtxt(config['lgZV_file'])  # 水位-库容曲线
        self.lgZQ = np.loadtxt(config['lgZQ_file'])  # 尾水位-流量曲线
    
    def interpolate(self, x_data, y_data, x_query):
        """线性插值函数"""
        return np.interp(x_query, x_data, y_data)
    
    def calculate_storage_energy_curve(self):
        """计算水库蓄能曲线"""
        print("\n计算水库蓄能曲线...")
        
        Zdead_storage = self.Z_dead
        Znormal_storage = self.Z_normal
        accuracy_storage = 0.1
        
        IntervalNum = int((Znormal_storage - Zdead_storage) / accuracy_storage)
        results = np.zeros((IntervalNum, 8))
        E1 = 0
        
        for ii in range(IntervalNum):
            z1 = Zdead_storage + accuracy_storage * ii
            z2 = Zdead_storage + accuracy_storage * (ii + 1)
            
            # 计算区间出力
            V1 = self.interpolate(self.lgZV[:, 0], self.lgZV[:, 1], z1)
            V2 = self.interpolate(self.lgZV[:, 0], self.lgZV[:, 1], z2)
            q_storage = (V2 - V1) * 1e8 / (30.4 * 24 * 3600)
            
            Z_avg = (z1 + z2) / 2
            Z_lower = self.interpolate(self.lgZQ[:, 1], self.lgZQ[:, 0], q_storage)
            h_ele = Z_avg - Z_lower
            
            Nt = self.K1 * q_storage * h_ele  # MW
            
            E2 = Nt * 30.4 * 24 / 1000 + E1  # GWh
            results[ii, 0] = Nt
            results[ii, 1] = Nt * 30.4 * 24 / 1000
            results[ii, 2] = E2
            results[ii, 3] = z2
            results[ii, 4] = V2
            results[ii, 5] = q_storage
            results[ii, 6] = 0
            results[ii, 7] = h_ele
            E1 = E2
        
        # 二项式拟合
        coe_StorageEnergy = np.polyfit(results[:, 4], results[:, 2], 2)
        print(f"蓄能曲线拟合系数: {coe_StorageEnergy}")
        
        return coe_StorageEnergy
    
    def calculate_monthly_generation(self, inflow_data: np.ndarray) -> np.ndarray:
        """
        计算月度水电发电量
        
        参数:
            inflow_data: 月度入库流量数据 (m³/s)，长度为360（30年×12月）
        
        返回:
            monthly_generation: 月度发电量 (MWh)，长度为360
        """
        print(f"\n计算月度水电发电量（共{len(inflow_data)}个月）...")
        
        # 计算蓄能曲线
        coe_StorageEnergy = self.calculate_storage_energy_curve()
        
        n_months = len(inflow_data)
        n_years = n_months // 12
        
        # 水位边界
        V_dead = self.interpolate(self.lgZV[:, 0], self.lgZV[:, 1], self.Z_dead)
        V_normal = self.interpolate(self.lgZV[:, 0], self.lgZV[:, 1], self.Z_normal)
        
        # 约束
        Nnormal = np.polyval(coe_StorageEnergy, V_normal) * 1e5 / (30.4 * 24)
        if Nnormal > self.Nmax:
            Nnormal = self.Nmax
        
        Limit1 = self.Nfirm
        Limit2 = Nnormal + self.Nfirm
        
        # 计算每月出力
        V1 = self.interpolate(self.lgZV[:, 0], self.lgZV[:, 1], self.Zstr)
        monthly_power = np.zeros(n_months)  # MW
        
        for ii in range(n_months):
            # 潜在出力
            Nhp = np.polyval(coe_StorageEnergy, 
                           V1 + inflow_data[ii] * 3600 * 24 * 30.4 / 1e8) * 1e5 / (30.4 * 24)
            if Nhp > self.Nmax:
                Nhp = self.Nmax
            
            # 调度决策
            if Nhp <= Limit1:
                V2 = V_dead
            elif Limit1 < Nhp <= Limit2:
                # 保证出力运行
                V2 = V1 + (inflow_data[ii] * 3600 * 24 * 30.4 / 1e8)
                V2 = np.clip(V2, V_dead, V_normal)
            else:
                V2 = V_normal
            
            # 计算实际出力
            q_ele = (V1 + inflow_data[ii] * 3600 * 24 * 30.4 / 1e8 - V2) * 1e8 / (30.4 * 24 * 3600)
            q_ele = np.clip(q_ele, self.qmin, self.qmax)
            
            Z_upper = self.interpolate(self.lgZV[:, 1], self.lgZV[:, 0], 0.5 * (V2 + V1))
            Z_lower = self.interpolate(self.lgZQ[:, 1], self.lgZQ[:, 0], q_ele)
            h_ele = max(Z_upper - Z_lower, 0)
            
            P = self.K1 * q_ele * h_ele  # MW
            P = np.clip(P, 0, self.Nmax)
            
            monthly_power[ii] = P
            V1 = V2
        
        # 转换为月发电量 (MWh)
        monthly_generation = monthly_power * 30.4 * 24  # MWh
        
        print(f"月度发电量计算完成！")
        print(f"  平均月出力: {np.mean(monthly_power):.2f} MW")
        print(f"  平均月发电量: {np.mean(monthly_generation):.2f} MWh")
        
        return monthly_generation


# ==============================================================================
# 模块2：输电曲线确定模块（四季负荷曲线）
# ==============================================================================

class TransmissionCurve:
    """输电曲线确定（四季三段线）"""
    
    def __init__(self, seasonal_load_data: pd.DataFrame):
        """
        初始化
        
        参数:
            seasonal_load_data: 四季24小时负荷数据，列名为['春季', '夏季', '秋季', '冬季']，单位MW
        """
        self.load_data = seasonal_load_data
        self.seasons = ['春季', '夏季', '秋季', '冬季']
    
    def fit_three_segment_curve(self, hourly_load: np.ndarray) -> Tuple[np.ndarray, Dict]:
        """
        拟合三段线
        
        参数:
            hourly_load: 24小时负荷数据 (MW)
        
        返回:
            (segmented_curve, info): 三段线曲线和分段信息
        """
        avg_load = np.mean(hourly_load)
        std_load = np.std(hourly_load)
        
        # 定义阈值
        threshold_high = avg_load + 0.5 * std_load
        threshold_low = avg_load - 0.5 * std_load
        
        # 分类
        peak_hours = hourly_load > threshold_high
        valley_hours = hourly_load < threshold_low
        normal_hours = ~(peak_hours | valley_hours)
        
        # 计算各段平均值
        peak_avg = np.mean(hourly_load[peak_hours]) if np.any(peak_hours) else avg_load
        valley_avg = np.mean(hourly_load[valley_hours]) if np.any(valley_hours) else avg_load
        normal_avg = np.mean(hourly_load[normal_hours]) if np.any(normal_hours) else avg_load
        
        # 生成三段线
        segmented = np.zeros(24)
        segmented[peak_hours] = peak_avg
        segmented[valley_hours] = valley_avg
        segmented[normal_hours] = normal_avg
        
        info = {
            'peak_avg': peak_avg,
            'valley_avg': valley_avg,
            'normal_avg': normal_avg,
            'peak_hours': np.where(peak_hours)[0].tolist(),
            'valley_hours': np.where(valley_hours)[0].tolist(),
            'normal_hours': np.where(normal_hours)[0].tolist()
        }
        
        return segmented, info
    
    def generate_seasonal_curves(self) -> Dict[str, np.ndarray]:
        """
        生成四季三段线输电曲线
        
        返回:
            seasonal_curves: 字典，键为季节名称，值为24小时三段线数据(MW)
        """
        print("\n生成四季三段线输电曲线...")
        seasonal_curves = {}
        
        for season in self.seasons:
            hourly_load = self.load_data[season].values
            segmented_curve, info = self.fit_three_segment_curve(hourly_load)
            seasonal_curves[season] = segmented_curve
            
            print(f"  {season}:")
            print(f"    峰段: {info['peak_avg']:.2f} MW (时段: {info['peak_hours']})")
            print(f"    平段: {info['normal_avg']:.2f} MW (时段: {info['normal_hours']})")
            print(f"    谷段: {info['valley_avg']:.2f} MW (时段: {info['valley_hours']})")
        
        return seasonal_curves


# ==============================================================================
# 模块3：优化模型模块（核心）
# ==============================================================================

class PowerSystemOptimizer:
    """电力系统优化模型（水风光储）"""
    
    def __init__(self, config: Dict):
        """初始化优化器"""
        self.hydro_capacity = config['hydro_capacity']  # MW
        self.wind_capacity = config['wind_capacity']  # MW
        self.solar_capacity = config['solar_capacity']  # MW
        self.storage_capacity = config['storage_capacity']  # MW
        self.storage_energy = config.get('storage_energy', max(config['storage_capacity'] * 4, 0.001))  # MWh，避免0
        self.storage_efficiency = config.get('storage_efficiency', 0.9)
        self.storage_soc_min = config.get('storage_soc_min', 0.1)
        self.storage_soc_max = config.get('storage_soc_max', 0.9)
        self.has_storage = self.storage_capacity > 0  # 是否有储能
    
    def optimize_dispatch(self, 
                         load_curve: np.ndarray,
                         hydro_power: np.ndarray,
                         wind_power: np.ndarray,
                         solar_power: np.ndarray) -> Dict:
        """
        优化调度（极小化负荷缺口风险）
        
        目标函数: min ∑max(0, Lt - St)
        
        参数:
            load_curve: 负荷需求 (MW)，长度T
            hydro_power: 水电月度发电量 (MWh)，长度为月数
            wind_power: 风电出力 (MW)，长度T
            solar_power: 光伏出力 (MW)，长度T
        
        返回:
            results: 优化结果字典
        """
        T = len(load_curve)
        
        # 将月度水电发电量转换为小时出力
        hydro_hourly = self._convert_monthly_to_hourly(hydro_power, T)
        
        # 初始化结果
        results = {
            'load': load_curve.copy(),
            'wind': wind_power.copy(),
            'solar': solar_power.copy(),
            'hydro': np.zeros(T),
            'storage_discharge': np.zeros(T),
            'storage_charge': np.zeros(T),
            'storage_soc': np.zeros(T),
            'curtailment': np.zeros(T),
            'shortage': np.zeros(T),
            'total_supply': np.zeros(T)
        }
        
        # 储能状态
        soc = 0.5  # 初始SOC
        
        # **重要修正**：按照优先级调度，最大化负荷满足
        for t in range(T):
            # 1. 风光出力（不可控）
            renewable = wind_power[t] + solar_power[t]
            
            # 2. 可用水电出力（不超过装机容量）
            hydro_available = min(hydro_hourly[t], self.hydro_capacity)
            
            # 3. 计算需求缺口
            gap = load_curve[t] - renewable
            
            if gap > 0:
                # 需要补充电力
                # 优先级：水电 > 储能放电
                
                # 首先使用水电（调峰能力强）
                hydro_use = min(gap, hydro_available)
                gap -= hydro_use
                
                # 然后使用储能放电
                if self.has_storage and gap > 0:
                    storage_dis = min(gap, self.storage_capacity, 
                                     (soc - self.storage_soc_min) * self.storage_energy * self.storage_efficiency)
                    gap -= storage_dis
                    soc -= storage_dis / (self.storage_energy * self.storage_efficiency)
                else:
                    storage_dis = 0
                
                results['hydro'][t] = hydro_use
                results['storage_discharge'][t] = storage_dis
                results['shortage'][t] = max(gap, 0)  # 剩余缺口
                results['curtailment'][t] = 0
                results['storage_charge'][t] = 0
                
            else:
                # 有盈余，可以充电或弃电
                surplus = -gap
                
                # 储能充电（优先）
                if self.has_storage:
                    storage_chg = min(surplus, self.storage_capacity,
                                     (self.storage_soc_max - soc) * self.storage_energy / self.storage_efficiency)
                    surplus -= storage_chg
                    soc += storage_chg * self.storage_efficiency / self.storage_energy
                else:
                    storage_chg = 0
                
                # 剩余的弃电
                results['hydro'][t] = 0
                results['storage_charge'][t] = storage_chg
                results['storage_discharge'][t] = 0
                results['curtailment'][t] = surplus
                results['shortage'][t] = 0
            
            results['storage_soc'][t] = soc
            results['total_supply'][t] = renewable + results['hydro'][t] + results['storage_discharge'][t] - results['storage_charge'][t]
        
        # 计算指标
        total_renewable = np.sum(wind_power) + np.sum(solar_power)
        total_load = np.sum(load_curve)
        
        results['total_curtailment'] = np.sum(results['curtailment'])
        results['total_shortage'] = np.sum(results['shortage'])
        results['curtailment_rate'] = results['total_curtailment'] / total_renewable if total_renewable > 0 else 0
        results['shortage_rate'] = results['total_shortage'] / total_load if total_load > 0 else 0
        
        return results
    
    def _convert_monthly_to_hourly(self, monthly_generation: np.ndarray, T: int) -> np.ndarray:
        """将月度发电量转换为小时出力"""
        n_months = len(monthly_generation)
        hourly_power = np.zeros(T)
        
        hours_per_month = T // n_months
        for i in range(n_months):
            start_hour = i * hours_per_month
            end_hour = (i + 1) * hours_per_month if i < n_months - 1 else T
            # 月发电量除以小时数得到平均出力
            hourly_power[start_hour:end_hour] = monthly_generation[i] / (end_hour - start_hour)
        
        return hourly_power


# ==============================================================================
# 模块4：数据加载模块
# ==============================================================================

class DataLoader:
    """数据加载器"""
    
    @staticmethod
    def load_scheme_config(file_path: str) -> pd.DataFrame:
        """加载方案配置"""
        df = pd.read_excel(file_path, skiprows=1)
        return df
    
    @staticmethod
    def load_seasonal_load(file_path: str) -> pd.DataFrame:
        """加载四季负荷曲线"""
        df = pd.read_excel(file_path)
        df = df.iloc[:, 1:]  # 跳过第一列
        df.columns = ['春季', '夏季', '秋季', '冬季']
        return df
    
    @staticmethod
    def load_renewable_power(file_path: str, sheet_name: str = 'ssp126') -> pd.DataFrame:
        """加载风电或光伏出力数据"""
        df = pd.read_excel(file_path, sheet_name=sheet_name)
        return df
    
    @staticmethod
    def load_inflow_data(file_path: str) -> np.ndarray:
        """加载入库径流数据"""
        df = pd.read_excel(file_path, header=None)
        inflow = df.iloc[:, 0].values
        return inflow


# ==============================================================================
# 模块5：可视化模块
# ==============================================================================

class Visualizer:
    """结果可视化"""
    
    @staticmethod
    def plot_single_season(ax, results: Dict, year: int, season: str, week_start_day: int):
        """
        在指定的子图上绘制单个季节的7天连续调度结果
        
        参数:
            ax: matplotlib子图对象
            results: 优化结果
            year: 年份
            season: 季节
            week_start_day: 起始日期（一年中的第几天）
        """
        # 提取7天数据（168小时）
        start_hour = (week_start_day - 1) * 24
        end_hour = start_hour + 168
        
        hours = np.arange(168)
        
        # 堆叠图
        bottom = np.zeros(168)
        
        # 水电
        ax.fill_between(hours, bottom, bottom + results['hydro'][start_hour:end_hour],
                       label='水电', color='blue', alpha=0.7)
        bottom += results['hydro'][start_hour:end_hour]
        
        # 风电
        ax.fill_between(hours, bottom, bottom + results['wind'][start_hour:end_hour],
                       label='风电', color='green', alpha=0.7)
        bottom += results['wind'][start_hour:end_hour]
        
        # 光伏
        ax.fill_between(hours, bottom, bottom + results['solar'][start_hour:end_hour],
                       label='光伏', color='yellow', alpha=0.7)
        bottom += results['solar'][start_hour:end_hour]
        
        # 储能放电
        storage_net = results['storage_discharge'][start_hour:end_hour] - results['storage_charge'][start_hour:end_hour]
        ax.fill_between(hours, bottom, bottom + storage_net,
                       label='储能放电', color='purple', alpha=0.7, where=(storage_net > 0))
        
        # 负荷曲线
        ax.plot(hours, results['load'][start_hour:end_hour], 
               label='负荷需求', color='red', linewidth=2, linestyle='--')
        
        # 风光预测出力曲线（实际出力）
        wind_solar_output = results['wind'][start_hour:end_hour] + results['solar'][start_hour:end_hour]
        ax.plot(hours, wind_solar_output, 
               label='风光预测出力', color='orange', linewidth=2, linestyle='-', alpha=0.8)
        
        # 弃电
        curtail = results['curtailment'][start_hour:end_hour]
        if np.any(curtail > 0):
            ax.fill_between(hours, bottom, bottom + curtail,
                           label='弃电', color='gray', alpha=0.5)
        
        ax.set_xlabel('时间 (小时)', fontsize=10)
        ax.set_ylabel('功率 (MW)', fontsize=10)
        ax.set_title(f'{season} - 第{week_start_day}天起7天', fontsize=12, fontweight='bold')
        ax.legend(loc='upper right', fontsize=8)
        ax.grid(True, alpha=0.3)
    
    @staticmethod
    def plot_yearly_dispatch(results: Dict, year: int, save_dir: str):
        """
        绘制一年四季的调度结果，四张图组合成一张大图（2x2布局）
        
        参数:
            results: 优化结果
            year: 年份
            save_dir: 保存目录
        """
        # 创建2x2的子图布局
        fig, axes = plt.subplots(2, 2, figsize=(24, 16))
        fig.suptitle(f'{year}年四季调度结果', fontsize=16, fontweight='bold')
        
        # 四季的起始天数（每季选择第1周）
        seasons_config = [
            ('春季', 1, axes[0, 0]),      # 第1天（春季开始）
            ('夏季', 92, axes[0, 1]),     # 第92天（夏季开始）
            ('秋季', 183, axes[1, 0]),    # 第183天（秋季开始）
            ('冬季', 274, axes[1, 1])     # 第274天（冬季开始）
        ]
        
        # 绘制每个季节
        for season, start_day, ax in seasons_config:
            Visualizer.plot_single_season(ax, results, year, season, start_day)
        
        # 调整布局
        plt.tight_layout(rect=[0, 0, 1, 0.97])
        
        # 保存
        os.makedirs(save_dir, exist_ok=True)
        save_path = os.path.join(save_dir, f'{year}年四季调度结果.png')
        plt.savefig(save_path, dpi=300, bbox_inches='tight')
        plt.close()
        
        print(f"    已生成: {save_path}")


# ==============================================================================
# 模块6：主程序
# ==============================================================================

class MainProgram:
    """主程序"""
    
    def __init__(self, data_dir: str, scenario: str = 'ssp126'):
        """
        初始化
        
        参数:
            data_dir: 数据目录
            scenario: 情景名称 ('ssp126', 'ssp245', 'ssp370', 'ssp585')
        """
        self.data_dir = Path(data_dir)
        self.scenario = scenario
        self.output_dir = Path('output') / scenario
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def run(self):
        """运行主程序"""
        print("=" * 80)
        print("水风光储多能互补系统优化程序")
        print(f"情景: {self.scenario}")
        print("=" * 80)
        
        start_time = time.time()
        
        # 步骤1: 加载方案配置
        print("\n步骤1: 加载方案配置...")
        schemes_file = self.data_dir / '电源配置方案_共630种.xlsx'
        schemes_df = DataLoader.load_scheme_config(str(schemes_file))
        print(f"  共{len(schemes_df)}个方案")
        
        # 步骤2: 加载基础数据
        print("\n步骤2: 加载基础数据...")
        # 负荷曲线
        load_file = self.data_dir / '四季典型日负荷曲线.xlsx'
        seasonal_load = DataLoader.load_seasonal_load(str(load_file))
        print(f"  四季负荷曲线: {seasonal_load.shape}")
        
        # 入库径流
        inflow_file = self.data_dir / '入库径流.xlsx'
        inflow_data = DataLoader.load_inflow_data(str(inflow_file))
        print(f"  入库径流数据: {len(inflow_data)}个月")
        
        # 风电出力
        wind_file = self.data_dir / '风电小时尺度出力.xlsx'
        wind_df = DataLoader.load_renewable_power(str(wind_file), self.scenario)
        wind_power = wind_df['P_风电_MW'].values
        print(f"  风电出力数据: {len(wind_power)}小时")
        
        # 光伏出力
        solar_file = self.data_dir / '光伏小时尺度出力.xlsx'
        solar_df = DataLoader.load_renewable_power(str(solar_file), self.scenario)
        solar_power = solar_df['P_光伏_MW'].values
        print(f"  光伏出力数据: {len(solar_power)}小时")
        
        # 步骤3: 生成输电曲线
        print("\n步骤3: 生成四季输电曲线...")
        tc = TransmissionCurve(seasonal_load)
        seasonal_curves = tc.generate_seasonal_curves()
        
        # 步骤4: 批量计算所有方案
        print("\n步骤4: 批量计算所有方案...")
        results_list = []
        
        for idx, row in schemes_df.iterrows():
            scheme_id = row['方案编号']
            print(f"\n  计算{scheme_id} ({idx+1}/{len(schemes_df)})...")
            
            # 方案配置
            config = {
                'scheme_id': scheme_id,
                'hydro_capacity': row['水电(MW)'],
                'wind_capacity': row['风电(MW)'],
                'solar_capacity': row['光伏(MW)'],
                'storage_capacity': row['电池储能(MW)']
            }
            
            # 水电SOP计算
            hydro_config = {
                'Z_dead': 2950,
                'Z_normal': 2990,
                'Z_control': 2990,
                'Zstr': 2975,
                'K1': 8.5,
                'qmin': 113.4,
                'qmax': 6000,
                'Nfirm': 412.8,
                'Nmax': config['hydro_capacity'],
                'V_lower': 26.38,
                'V_upper': 44.74,
                'lgZV_file': str(self.data_dir / '水位-库容曲线.txt'),
                'lgZQ_file': str(self.data_dir / '尾水位-流量曲线.txt')
            }
            
            hydro_sop = HydroSOP(hydro_config)
            monthly_hydro_gen = hydro_sop.calculate_monthly_generation(inflow_data)
            
            # 优化调度
            optimizer = PowerSystemOptimizer(config)
            
            # 扩展负荷曲线到30年
            load_curve_30y = self._expand_load_curve_to_30years(seasonal_curves, len(wind_power))
            
            # 按方案容量缩放风光出力
            wind_scaled = wind_power * (config['wind_capacity'] / 1000)  # 假设原始数据是1000MW
            solar_scaled = solar_power * (config['solar_capacity'] / 1000)
            
            opt_results = optimizer.optimize_dispatch(
                load_curve_30y, monthly_hydro_gen, wind_scaled, solar_scaled
            )
            
            # 保存结果
            results_list.append({
                'scheme_id': scheme_id,
                'config': config,
                'curtailment_rate': opt_results['curtailment_rate'],
                'shortage_rate': opt_results['shortage_rate'],
                'total_curtailment': opt_results['total_curtailment'],
                'total_shortage': opt_results['total_shortage'],
                'results': opt_results
            })
            
            print(f"    弃电率: {opt_results['curtailment_rate']*100:.2f}%")
            print(f"    缺电率: {opt_results['shortage_rate']*100:.2f}%")
        
        # 步骤5: 筛选前20个最优方案
        print("\n步骤5: 筛选最优方案...")
        results_list.sort(key=lambda x: x['shortage_rate'])
        top20_results = results_list[:20]
        
        print(f"\n前20个最优方案:")
        for i, res in enumerate(top20_results):
            print(f"  {i+1}. {res['scheme_id']}: 缺电率={res['shortage_rate']*100:.2f}%, 弃电率={res['curtailment_rate']*100:.2f}%")
        
        # 步骤6: 保存结果和绘图
        print("\n步骤6: 保存结果和绘图...")
        self._save_results(top20_results)
        self._plot_results(top20_results)
        
        elapsed_time = time.time() - start_time
        print(f"\n程序运行完成！总耗时: {timedelta(seconds=int(elapsed_time))}")
    
    def _expand_load_curve_to_30years(self, seasonal_curves: Dict, total_hours: int) -> np.ndarray:
        """将四季24小时负荷曲线扩展到30年"""
        # 季节划分（简化：每季3个月）
        season_hours = {
            '春季': seasonal_curves['春季'],
            '夏季': seasonal_curves['夏季'],
            '秋季': seasonal_curves['秋季'],
            '冬季': seasonal_curves['冬季']
        }
        
        load_curve = np.zeros(total_hours)
        season_list = ['春季', '夏季', '秋季', '冬季']
        
        for h in range(total_hours):
            day_of_year = (h // 24) % 365
            hour_of_day = h % 24
            
            # 确定季节
            if day_of_year < 90:
                season = '春季'
            elif day_of_year < 181:
                season = '夏季'
            elif day_of_year < 273:
                season = '秋季'
            else:
                season = '冬季'
            
            load_curve[h] = season_hours[season][hour_of_day]
        
        return load_curve
    
    def _save_results(self, results_list: List[Dict]):
        """保存结果到Excel"""
        summary_data = []
        for res in results_list:
            summary_data.append({
                '方案编号': res['scheme_id'],
                '水电(MW)': res['config']['hydro_capacity'],
                '风电(MW)': res['config']['wind_capacity'],
                '光伏(MW)': res['config']['solar_capacity'],
                '储能(MW)': res['config']['storage_capacity'],
                '弃电率(%)': res['curtailment_rate'] * 100,
                '缺电率(%)': res['shortage_rate'] * 100,
                '总弃电(MWh)': res['total_curtailment'],
                '总缺电(MWh)': res['total_shortage']
            })
        
        df = pd.DataFrame(summary_data)
        output_file = self.output_dir / f'优化结果汇总_{self.scenario}.xlsx'
        df.to_excel(output_file, index=False)
        print(f"  结果已保存: {output_file}")
    
    def _plot_results(self, results_list: List[Dict]):
        """绘制结果图"""
        print("  生成可视化图表...")
        # 只为前5个方案绘图
        for i, res in enumerate(results_list[:5]):
            scheme_id = res['scheme_id']
            results = res['results']
            
            # 为每个方案绘制一张包含四季的大图
            for year in range(2035, 2036):  # 仅绘制2035年示例
                Visualizer.plot_yearly_dispatch(
                    results, year,
                    str(self.output_dir / scheme_id)
                )


# ==============================================================================
# 程序入口
# ==============================================================================

if __name__ == '__main__':
    # 显示配置界面
    try:
        from 参数配置界面 import show_config_dialog
        
        print("正在打开配置界面...")
        config_result = show_config_dialog()
        
        if config_result is None:
            print("用户取消了配置，程序退出。")
            sys.exit(0)
        
        # 从配置界面获取参数
        data_dir = config_result['数据目录']
        scenario = config_result['情景选择']
        
        print(f"\n配置完成，开始运行...")
        print(f"  情景: {scenario}")
        print(f"  数据目录: {data_dir}")
        print(f"  输出目录: {config_result['输出目录']}")
        
    except ImportError:
        print("警告: 未找到配置界面模块，使用默认配置")
        # 使用默认配置
        data_dir = '输入数据/输入数据'
        scenario = 'ssp126'
        config_result = None
    
    # 运行主程序
    main_program = MainProgram(data_dir, scenario)
    
    # 如果有配置结果，应用到主程序
    if config_result:
        # 可以在这里根据config_result调整更多参数
        pass
    
    main_program.run()
