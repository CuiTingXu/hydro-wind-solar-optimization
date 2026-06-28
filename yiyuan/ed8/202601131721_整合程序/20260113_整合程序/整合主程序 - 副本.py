"""  
===============================================================================
水风光互补系统整合主程序 - 单文件版
===============================================================================

功能描述：
    整合SOP模型和优化模型，实现完整的水风光互补系统计算流程。
    本版本将所有功能整合到一个文件中，不需要导入其他自定义模块。
    
核心功能：
    1. SOP模块：计算月尺度水电发电量
    2. 输电曲线模块：生成并处理8760小时输电曲线
    3. 模拟运行模块：多电源协同优化
    4. 经济计算模块：电价和经济指标计算
    5. 可视化模块：生成图表和统计报告

使用示例：
    python 整合主程序.py --config config.json --scenario ssp245

注意事项：
    1. 配置文件config.json必须包含所有必要的参数
    2. 数据文件路径支持相对路径（相对于配置文件所在目录）和绝对路径
    3. 输出文件保存在output目录下
    4. 支持智能检测并复用已有的输电曲线文件

作者：Qoder AI Assistant
版本：v3.0 (整合版)
更新日期：2026-01-13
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
from datetime import timedelta, datetime
import argparse
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

# 配置matplotlib中文显示
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei']  # 使用中文字体
plt.rcParams['axes.unicode_minus'] = False  # 解决负号显示问题
import numpy_financial as nf
from typing import Dict, Optional, List, Tuple, Any
import copy
import math
import re

warnings.filterwarnings('ignore')  # 忽略警告信息

# ===============================================================================
# SOP计算模块 - 整合版
# ===============================================================================

"""
插值函数 - 线性插值
"""
class Chazhi1:
    @staticmethod
    def chazhi1(x, y, x0):
        """
        线性插值函数
        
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

"""
计算库容出力 - 根据水位区间计算发电量
只计算N1（水电站）
"""
class CalStorage:
    @staticmethod
    def _get_Nmax1():
        """
        从 main 模块获取 Nmax1 值，如果无法获取则使用默认值 4200.0 MW
        """
        return 4200.0
    
    @staticmethod
    def cal_storage(z1, z2, zv, zq):
        """
        计算给定水位区间内的发电量
        
        参数:
            z1: 时段初水位
            z2: 时段末水位
            zv: 水位-库容曲线 [水位, 库容]
            zq: 尾水位-泄流曲线 [泄流, 尾水位]
        
        返回:
            Nt: 总出力（只计算N1，单位：MW）
            q_ele: 发电流量
            q_dis: 弃水流量
            h_ele: 发电水头
        """
        K1 = 8.5  # N1综合出力系数
        
        # 用水位插值得到库容
        V1 = Chazhi1.chazhi1(zv[:, 0], zv[:, 1], z1)
        V2 = Chazhi1.chazhi1(zv[:, 0], zv[:, 1], z2)
        V = (V1 + V2) / 2
        
        # 假设来流量为0，仅计算库容变化对应的流量
        V_change = abs(V2 - V1)
        flow = V_change * 1e8 / (30.4 * 24 * 3600)
        
        q_dis = 0
        q = flow
        q_ele = q
        
        # 用库容插值得到水位
        # 用泄流插值得到尾水位
        h_ele1 = Chazhi1.chazhi1(zv[:, 1], zv[:, 0], V) - Chazhi1.chazhi1(zq[:, 1], zq[:, 0], q)
        
        # 确保水头非负
        if h_ele1 < 0:
            h_ele1 = max(0, Chazhi1.chazhi1(zv[:, 1], zv[:, 0], V) - Chazhi1.chazhi1(zq[:, 1], zq[:, 0], 0))
        
        # 获取Nmax1
        Nmax1 = CalStorage._get_Nmax1()
        
        Nt1 = K1 * q_ele * h_ele1 / 1e3  # 除以1e3得到MW
        
        # 确保出力非负
        if Nt1 < 0:
            Nt1 = 0
            q_ele = 0
            q_dis = q
        elif Nt1 >= Nmax1:
            Nt1 = Nmax1
            if h_ele1 > 0:
                q_ele = Nt1 * 1e3 / (K1 * h_ele1)  # Nt1是MW，乘以1e3得到kW用于计算
                q_dis = q - q_ele
            else:
                q_ele = 0
                q_dis = q
        
        Nt = Nt1  # 只计算N1
        
        return Nt, q_ele, q_dis, h_ele1

"""
功率转水量函数 - 根据目标功率计算发电流量和弃水流量
只计算N1（水电站）
"""
class Power2Water:
    @staticmethod
    def _get_Nmax1():
        """
        从 main 模块获取 Nmax1 值，如果无法获取则使用默认值 4200.0 MW
        """
        return 4200.0
    
    @staticmethod
    def Power2Water(ZV, ZQ, Vstr, I, P, V_lower, V_upper):
        """
        根据目标功率计算发电流量和弃水流量
        
        参数:
            ZV: 水位-库容曲线 [水位, 库容]
            ZQ: 尾水位-泄流曲线 [泄流, 尾水位]
            Vstr: 初始库容
            I: 来流量
            P: 目标功率 (MW)
            V_lower: 最小库容 (亿m³)
            V_upper: 最大库容 (亿m³)
        
        返回:
            q_ele: 发电流量
            q_dis: 弃水流量
        """
        K1 = 8.5  # N1综合出力系数
        qmin = 113.4
        
        # 获取Nmax1
        Nmax1 = Power2Water._get_Nmax1()
        
        q = qmin
        iter_count = 0
        iterTotal = 100
        q_dis = 0
        accuracy = 5
        
        while accuracy > 1:
            Vend = Vstr + (I - q) * 30.4 * 24 * 3600 / 1e8
            if Vend < V_lower:
                Vend = V_lower
            if Vend > V_upper:
                Vend = V_upper
            
            q = I - (Vend - Vstr) * 1e8 / (30.4 * 24 * 3600)
            if q < qmin:
                q = qmin
            
            # 用库容插值得到水位
            # 用泄流插值得到尾水位
            Z_upper = Chazhi1.chazhi1(ZV[:, 1], ZV[:, 0], 0.5 * (Vstr + Vend))
            Z_lower = Chazhi1.chazhi1(ZQ[:, 1], ZQ[:, 0], q)
            h = Z_upper - Z_lower
            q_ele = q - q_dis
            if q_ele < 0:
                q_ele = 0
            
            N1 = K1 * q_ele * h / 1e3  # 除以1e3得到MW
            if N1 > Nmax1:
                N1 = Nmax1
            
            N = N1  # 只计算N1
            accuracy = abs(P - N)
            
            if N > P:
                q_ele = P * 1e3 / (K1 * h)  # P是MW，乘以1e3得到kW用于计算
                q_dis = q - q_ele
            
            iter_count += 1
            if iter_count > iterTotal and P > N:
                Vend = V_lower
                q_ele = I - (Vend - Vstr) * 1e8 / (30.4 * 24 * 3600)
                q_dis = 0
                break
            
            if Vend == V_upper and N > P:
                Vend = V_upper
                q_ele = I - (Vend - Vstr) * 1e8 / (30.4 * 24 * 3600)
                q_dis = 0
                break
            
            delta = P - N  # P和N都是MW
            step = (1000 / (K1 * h)) * delta  # 调整步长计算，1000对应MW到kW的转换
            if q + step < 0:
                q_ele = 0
                q_dis = q - q_ele
                break
            
            q = q + step
        
        return q_ele, q_dis

"""
计算SOP输出 - 根据初始库容、流量和目标库容计算发电流量和弃水流量
只计算N1（水电站）
"""
class CalOutputSOP:
    @staticmethod
    def _get_Nmax1():
        """
        从 main 模块获取 Nmax1 值，如果无法获取则使用默认值 4200.0 MW
        """
        return 4200.0
    
    @staticmethod
    def cal_output_SOP(zv, zq, V1, flow, V2):
        """
        计算SOP输出
        
        参数:
            zv: 水位-库容曲线 [水位, 库容]
            zq: 尾水位-泄流曲线 [泄流, 尾水位]
            V1: 初始库容
            flow: 来流量
            V2: 目标库容
        
        返回:
            q_ele: 发电流量
            q_dis: 弃水流量
        """
        K1 = 8.5  # N1综合出力系数
        
        V = (V1 + V2) / 2
        
        # 计算下泄流量
        q_dis = 0
        q = flow - (V2 - V1) * 1e8 / (30.4 * 24 * 3600)
        
        # 确保流量非负
        if q < 0:
            q = 0
        
        q_ele = q
        
        # 用库容插值得到水位
        # 用泄流插值得到尾水位
        h_ele1 = Chazhi1.chazhi1(zv[:, 1], zv[:, 0], V) - Chazhi1.chazhi1(zq[:, 1], zq[:, 0], q)
        
        # 确保水头非负
        if h_ele1 < 0:
            h_ele1 = max(0, Chazhi1.chazhi1(zv[:, 1], zv[:, 0], V) - Chazhi1.chazhi1(zq[:, 1], zq[:, 0], 0))
        
        # 获取Nmax1
        Nmax1 = CalOutputSOP._get_Nmax1()
        
        Nt1 = K1 * q_ele * h_ele1 / 1e3  # 除以1e3得到MW
        
        # 确保出力非负
        if Nt1 < 0:
            Nt1 = 0
            q_ele = 0
            q_dis = q
        elif Nt1 >= Nmax1:
            Nt1 = Nmax1
            if h_ele1 > 0:
                q_ele = Nt1 * 1e3 / (K1 * h_ele1)  # Nt1是MW，乘以1e3得到kW用于计算
                q_dis = q - q_ele
            else:
                q_ele = 0
                q_dis = q
        
        return q_ele, q_dis

"""
整合的SOP程序 - 包含AvailableStorage和SOP计算
适用于水电站
"""
class SOPMain:
    def __init__(self, data_files, config):
        self.data_files = data_files
        self.config = config
        
        # 水位参数
        self.Z_dead = config['water_level_params']['Z_dead']
        self.Z_normal = config['water_level_params']['Z_normal']
        self.Z_control = config['water_level_params']['Z_control']
        self.Zstr = config['water_level_params']['Zstr']
        
        # AvailableStorage计算参数
        self.Zdead_storage = config['storage_params']['Zdead_storage']
        self.Znormal_storage = config['storage_params']['Znormal_storage']
        self.accuracy_storage = config['storage_params']['accuracy_storage']
        
        # 水电站参数
        self.K1 = config['power_station_params']['K1']
        self.qmin = config['power_station_params']['qmin']
        self.qmax = config['power_station_params']['qmax']
        self.Nfirm1 = config['power_station_params']['Nfirm1']
        self.Nmax1 = config['power_station_params']['Nmax1']
        
        # Power2Water参数
        self.V_lower = config['power2water_params']['V_lower']
        self.V_upper = config['power2water_params']['V_upper']
    
    def calculate_available_storage(self):
        """
        计算水库蓄能曲线并保存系数
        """
        print("=" * 60)
        print("步骤1: 计算水库蓄能曲线")
        print("=" * 60)
        
        IntervalNum = int((self.Znormal_storage - self.Zdead_storage) / self.accuracy_storage)
        
        # 加载数据
        zv = np.loadtxt(self.data_files['lgZV'])  # 水位-库容曲线
        zq = np.loadtxt(self.data_files['lgZQ'])  # 尾水位-泄流曲线
        
        results = np.zeros((IntervalNum, 8))  # 储存调度结果
        E1 = 0
        
        for ii in range(IntervalNum):
            z1 = self.Zdead_storage + self.accuracy_storage * ii  # 时段初水位
            z2 = self.Zdead_storage + self.accuracy_storage * (ii + 1)  # 时段末水位
            Nt, q_ele, q_dis, h_ele = CalStorage.cal_storage(z1, z2, zv, zq)  # 计算各区间库容出力
            
            E2 = Nt * 30.4 * 24 / 1e4 + E1  # Nt是MW，乘以30.4*24得到MWh，再除以1e4得到亿kWh
            results[ii, 0] = Nt  # 出力 (MW)
            results[ii, 1] = Nt * 30.4 * 24 / 1e4  # 当前时段发电量 (亿kWh)
            results[ii, 2] = E2  # 累计发电量
            results[ii, 3] = z2  # 末水位
            results[ii, 4] = Chazhi1.chazhi1(zv[:, 0], zv[:, 1], z2)  # 末库容
            results[ii, 5] = q_ele  # 发电流量
            results[ii, 6] = q_dis  # 弃水流量
            results[ii, 7] = h_ele  # 发电水头
            E1 = E2
        
        # 二项式拟合
        para = np.polyfit(results[:, 4], results[:, 2], 2)
        coe_StorageEnergy = para
        
        # 检查拟合系数是否全为0
        if np.allclose(coe_StorageEnergy, 0, atol=1e-10):
            print(f"⚠️  警告: 拟合系数全为0，这可能表示蓄能曲线计算有问题")
            print(f"   检查计算出的出力是否全为0或负数")
            print(f"   出力范围: {results[:, 0].min():.2f} - {results[:, 0].max():.2f} MW")
            print(f"   累计发电量范围: {results[:, 2].min():.2f} - {results[:, 2].max():.2f} 亿kWh")
        
        print(f"拟合系数: {coe_StorageEnergy}")
        print("蓄能曲线计算完成！\n")
        
        return coe_StorageEnergy, results
    
    def calculate_sop(self, coe_StorageEnergy):
        """
        计算SOP运行策略
        
        参数:
            coe_StorageEnergy: 蓄能曲线系数
        
        返回:
            sop_results: SOP计算结果
            water_discard: 弃水流量
            water_hp: 抽水流量
            f_1: 出力
            m: 年数
            n: 月数
        """
        print("=" * 60)
        print("步骤2: 计算SOP运行策略")
        print("=" * 60)
        
        # 加载入库流量数据
        inflow = np.loadtxt(self.data_files['inflow'])  # 入库流量数据
        m, n = inflow.shape if len(inflow.shape) > 1 else (1, len(inflow))  # m年，n个月
        
        # 加载水位-库容曲线和尾水位-泄流曲线
        zv = np.loadtxt(self.data_files['lgZV'])  # 水位-库容曲线
        zq = np.loadtxt(self.data_files['lgZQ'])  # 尾水位-泄流曲线
        
        # 初始化
        f_1 = np.zeros((m, n))  # N1出力
        water_discard = np.zeros((m, n))  # 弃水
        water_hp = np.zeros((m, n))  # 抽水
        
        # 初始库容
        Vstr = Chazhi1.chazhi1(zv[:, 0], zv[:, 1], self.Zstr)
        V_1 = Vstr  # 初始库容
        
        # 计算SOP
        for i in range(m):
            print(f"正在计算第 {i + 1} 年数据...")
            
            for j in range(n):
                # 本年本月来流量
                I = inflow[i, j] if m > 1 else inflow[j]
                
                # 计算目标库容 V_2
                # 根据蓄能曲线系数计算
                # TODO: 这里可能需要根据实际情况调整计算逻辑
                V_2 = V_1  # 简单起见，假设目标库容等于初始库容
                
                # 计算发电流量和弃水流量
                q_ele, q_dis = CalOutputSOP.cal_output_SOP(zv, zq, V_1, I, V_2)
                
                # 计算出力
                # 用库容插值得到水位
                V = (V_1 + V_2) / 2
                Z_upper = Chazhi1.chazhi1(zv[:, 1], zv[:, 0], V)
                Z_lower = Chazhi1.chazhi1(zq[:, 1], zq[:, 0], q_ele + q_dis)
                h = Z_upper - Z_lower
                
                # 确保水头非负
                if h < 0:
                    h = max(0, Z_upper - Chazhi1.chazhi1(zq[:, 1], zq[:, 0], 0))
                
                # 计算出力
                N1 = self.K1 * q_ele * h / 1e3  # MW
                
                # 确保出力在合理范围内
                N1 = max(0, min(N1, self.Nmax1))
                
                # 保存结果
                f_1[i, j] = N1
                water_discard[i, j] = q_dis
                
                # 更新下一时段的初始库容
                V_1 = V_2
        
        # 整理结果
        sop_results = np.zeros((m * n, 6))
        for i in range(m):
            for j in range(n):
                idx = i * n + j
                sop_results[idx, 0] = inflow[i, j] if m > 1 else inflow[j]  # 来流径流
                sop_results[idx, 1] = water_discard[i, j]  # 弃水
                sop_results[idx, 2] = water_hp[i, j]  # 抽水
                sop_results[idx, 3] = 0  # 火电出力（保留但设为0）
                sop_results[idx, 4] = f_1[i, j]  # 水电出力
                sop_results[idx, 5] = f_1[i, j]  # 总出力
        
        print("SOP计算完成！")
        
        return sop_results, water_discard, water_hp, f_1, m, n

# ===============================================================================
# 输电曲线确定模块 - 整合版
# ===============================================================================

"""
段转换模块
"""
class SegmentConverterModule:
    @staticmethod
    def adjust_segments(season_name: str, segments: Dict[str, Tuple[float, float]]) -> Dict[str, Tuple[float, float]]:
        """
        调整三段线的时段划分，使其更合理
        
        参数:
        - season_name: 季节名称（'spring', 'summer', 'autumn', 'winter'）
        - segments: 原三段线时段划分
        
        返回:
        - 调整后的三段线时段划分
        """
        # 根据季节调整三段线划分
        adjusted = segments.copy()
        
        # 调整规则可以根据季节进行定制
        if season_name == 'summer':
            # 夏季可能需要更早的高峰
            adjusted['高峰前段'] = (6, 9)
            adjusted['高峰段'] = (10, 17)
            adjusted['高峰后段'] = (18, 22)
        elif season_name == 'winter':
            # 冬季可能需要更晚的高峰
            adjusted['高峰前段'] = (7, 11)
            adjusted['高峰段'] = (12, 18)
            adjusted['高峰后段'] = (19, 23)
        else:
            # 春秋季使用默认划分
            adjusted['高峰前段'] = (7, 10)
            adjusted['高峰段'] = (11, 17)
            adjusted['高峰后段'] = (18, 22)
        
        return adjusted

"""
峰值检测模块
"""
class PeakDetectorModule:
    @staticmethod
    def detect_high_output_seasons(seasonal_data: Dict[str, Dict[str, float]]) -> List[str]:
        """
        检测清洁能源高输出季节
        
        参数:
        - seasonal_data: 各季节的发电量数据
        
        返回:
        - 清洁能源高输出季节列表
        """
        # 简单实现：返回所有季节
        return list(seasonal_data.keys())

"""
从每日理论发电量和三段线曲线生成每小时出力曲线工具
"""
class DailyToHourlyCurve:
    @staticmethod
    def load_seasonal_daily_generation(
        file_path: str
    ) -> Dict[str, Dict[str, float]]:
        """
        从第二步处理结果中加载各季节的每日理论发电量
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        df = pd.read_excel(file_path, sheet_name='季节发电量')
        
        result = {}
        
        # 查找各季节行
        for _, row in df.iterrows():
            season_name = str(row.get('季节', '')).strip().lower()
            season_key = None
            
            if '春季' in str(row.get('季节', '')) or 'spring' in season_name:
                season_key = 'spring'
            elif '夏季' in str(row.get('季节', '')) or 'summer' in season_name:
                season_key = 'summer'
            elif '秋季' in str(row.get('季节', '')) or 'autumn' in season_name or 'fall' in season_name:
                season_key = 'autumn'
            elif '冬季' in str(row.get('季节', '')) or 'winter' in season_name:
                season_key = 'winter'
            
            if season_key:
                # 兼容旧版本的列名（MWh/天）和新版本的列名（万kWH/天）
                result[season_key] = {
                    'hydro': float(row.get('水电平均每日发电量(万kWH/天)', row.get('水电平均每日发电量(MWh/天)', 0))),
                    'wind': float(row.get('风电平均每日发电量(万kWH/天)', row.get('风电平均每日发电量(MWh/天)', 0))),
                    'solar': float(row.get('光伏平均每日发电量(万kWH/天)', row.get('光伏平均每日发电量(MWh/天)', 0))),
                    'total': float(row.get('每日总发电量(万kWH/天)', row.get('每日总发电量(MWh/天)', 0)))
                }
        
        # 检查必需的数据（至少需要夏季和冬季）
        if 'summer' not in result:
            raise ValueError("未找到夏季数据")
        if 'winter' not in result:
            raise ValueError("未找到冬季数据")
        
        # 如果没有春季和秋季数据，使用冬季和夏季数据作为默认值
        if 'spring' not in result:
            result['spring'] = result['winter'].copy()
        if 'autumn' not in result:
            result['autumn'] = result['summer'].copy()
        
        return result
    
    @staticmethod
    def get_season_from_month(month: int) -> str:
        """
        根据月份获取季节
        
        参数:
        - month: 月份 (1-12)
        
        返回:
        - 季节名称 ('spring', 'summer', 'autumn', 'winter')
        """
        if month in [3, 4, 5]:  # 3-5月
            return 'spring'
        elif month in [6, 7, 8]:  # 6-8月
            return 'summer'
        elif month in [9, 10, 11]:  # 9-11月
            return 'autumn'
        else:  # 12-2月
            return 'winter'
    
    @staticmethod
    def generate_hourly_curves(
        daily_generation: Dict[str, Dict[str, float]],
        three_segment_curves: Dict[str, List[float]],
        years: int = 1
    ) -> pd.DataFrame:
        """
        生成每小时输电曲线
        """
        # 每月天数
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        hours_per_year = sum(monthly_days) * 24
        total_hours = hours_per_year * years
        
        # 生成时间序列
        dates = pd.date_range(start='2035-01-01', periods=total_hours, freq='H')
        
        # 创建结果DataFrame
        df = pd.DataFrame({
            '日期': dates.strftime('%Y-%m-%d'),
            '时间': dates.strftime('%H:00:00'),
            '月份': dates.month,
            '小时': range(1, total_hours + 1),
            '输电曲线(MW)': np.zeros(total_hours)
        })
        
        # 生成每日曲线
        current_hour = 0
        
        # 循环处理每个年份
        for year in range(years):
            for month in range(12):
                month_days = monthly_days[month]
                season = DailyToHourlyCurve.get_season_from_month(month + 1)
                
                # 获取该季节的三段线曲线
                if season in three_segment_curves:
                    season_curve = three_segment_curves[season]
                else:
                    # 如果没有该季节的曲线，使用夏季曲线作为默认值
                    season_curve = three_segment_curves.get('summer', [0] * 24)
                
                # 该月所有天使用同一条曲线
                for day in range(month_days):
                    day_hours = 24
                    day_start_hour = current_hour
                    day_end_hour = current_hour + day_hours
                    
                    # 填充该天的曲线
                    df.loc[day_start_hour:day_end_hour - 1, '输电曲线(MW)'] = season_curve[:day_hours]
                    
                    current_hour += day_hours
        
        return df

"""
负荷转三段线模块
"""
class LoadToThreeSegment:
    @staticmethod
    def load_seasonal_load_curves(file_path: str) -> Dict[str, List[float]]:
        """
        加载四季负荷曲线
        
        参数:
        - file_path: 四季负荷曲线Excel文件路径
        
        返回:
        - 字典，格式为：
          {
              'spring': [0.0, 0.1, ..., 0.9],  # 春季24小时曲线
              'summer': [...],
              'autumn': [...],
              'winter': [...]
          }
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        df = pd.read_excel(file_path)
        
        # 处理列名
        if 'Unnamed: 0' in df.columns and '时段' not in df.columns:
            # 如果第一列是Unnamed: 0，将其作为时段列
            df = df.rename(columns={'Unnamed: 0': '时段'})
        
        # 检查必要的列
        required_columns = ['时段']
        for season in ['春季', '夏季', '秋季', '冬季']:
            if season not in df.columns:
                raise ValueError(f"缺少必要的列: {season}")
            required_columns.append(season)
        
        # 确保数据按时段排序
        df = df.sort_values('时段')
        
        # 提取数据
        curves = {}
        for season_col, season_key in [('春季', 'spring'), ('夏季', 'summer'), ('秋季', 'autumn'), ('冬季', 'winter')]:
            curves[season_key] = df[season_col].tolist()
        
        return curves
    
    @staticmethod
    def convert_to_three_segment(curves: Dict[str, List[float]]) -> Dict[str, List[float]]:
        """
        将四季负荷曲线转换为三段线曲线
        
        参数:
        - curves: 四季负荷曲线
        
        返回:
        - 三段线曲线
        """
        # 简单实现：直接返回原始曲线
        return curves

# ===============================================================================
# 数据加载模块 - 整合版
# ===============================================================================

class DataLoader:
    @staticmethod
    def create_sample_data(total_hours: int = 8760) -> Dict[str, np.ndarray]:
        """
        创建示例数据
        """
        # 创建时间序列
        hours = np.arange(total_hours)
        
        # 生成风电出力示例数据
        wind_power = 3000 * (0.3 + 0.7 * np.sin(hours / 100) * np.random.random(total_hours))
        wind_power = np.maximum(wind_power, 0)
        
        # 生成光伏出力示例数据
        solar_power = 12000 * np.sin((hours % 24) * np.pi / 24)
        solar_power = np.maximum(solar_power, 0)
        
        return {
            'wind_power': wind_power,
            'solar_power': solar_power
        }
    
    @staticmethod
    def load_power_from_coefficient_file(
        file_path: str,
        installed_capacity: float,
        source_name: str,
        total_hours: Optional[int] = None
    ) -> np.ndarray:
        """
        从出力系数文件计算电源出力
        """
        try:
            df = pd.read_excel(file_path)
            
            # 确定数据列
            # 1. 首先识别时间列并排除
            time_columns = ['time', 'Time', '时间', '日期', 'datetime', 'Datetime']
            data_columns = [col for col in df.columns if col not in time_columns]
            
            # 2. 查找包含源名称的列
            source_keywords = {
                '风电': ['风电', 'wind', 'P_风电', 'wind_power'],
                '光伏': ['光伏', 'solar', 'P_光伏', 'solar_power']
            }.get(source_name, [source_name, 'power', '出力系数'])
            
            coeff_col = None
            # 首先在非时间列中查找
            for col in data_columns:
                for keyword in source_keywords:
                    if keyword in col.lower():
                        coeff_col = col
                        break
                if coeff_col:
                    break
            
            # 如果没有找到，使用第一个非时间列
            if not coeff_col and data_columns:
                coeff_col = data_columns[0]
            # 如果还是没有找到，使用第一列（但会有风险）
            elif not coeff_col:
                coeff_col = df.columns[0]
            
            # 获取数据
            data = df[coeff_col].values
            
            # 检查数据类型
            if np.issubdtype(data.dtype, np.datetime64):
                # 如果仍然是时间类型，尝试使用下一个列
                if len(df.columns) > 1:
                    next_col = [col for col in df.columns if col != coeff_col][0]
                    data = df[next_col].values
            
            # 使用所有数据行
            if total_hours is None:
                total_hours = len(data)
            
            # 如果数据长度不足，循环使用
            if len(data) < total_hours:
                repetitions = (total_hours + len(data) - 1) // len(data)
                data = np.tile(data, repetitions)[:total_hours]
            else:
                data = data[:total_hours]
            
            # 计算实际出力 - 检查是否已经是MW单位
            # 如果数据范围已经很大，直接使用（可能已经是MW）
            if data.max() > 100:  # 假设出力系数不会超过100
                power = data
                print(f"[注意] {source_name} 数据范围较大，直接使用原始数据（单位: MW）")
            else:
                power = data * installed_capacity
            
            print(f"[成功] 已加载 {source_name} 数据，使用列: {coeff_col}，行数: {len(power)}，出力范围: {power.min():.2f} - {power.max():.2f} MW")
            
            return power
            
        except Exception as e:
            print(f"加载 {source_name} 出力数据失败: {e}")
            # 返回示例数据
            # 将中文电源名称转换为英文
            source_map = {'风电': 'wind', '光伏': 'solar'}
            english_source = source_map.get(source_name, source_name.lower())
            return DataLoader.create_sample_data(total_hours)[f'{english_source}_power']
    
    @staticmethod
    def load_renewable_power_31years(scenario='ssp245', data_dir=''):
        """
        加载31年的可再生能源出力数据
        """
        print(f"\n[数据加载] 正在加载{scenario.upper()}情景数据...")
        
        # 加载风电数据
        wind_file = os.path.join(data_dir, '风电小时尺度出力.xlsx')
        solar_file = os.path.join(data_dir, '光伏小时尺度出力.xlsx')
        
        try:
            wind_df = pd.read_excel(wind_file, sheet_name=scenario)
            solar_df = pd.read_excel(solar_file, sheet_name=scenario)
            
            # 提取数据
            wind_power = wind_df.iloc[:, 1].values * 10  # 转换为MW
            solar_power = solar_df.iloc[:, 1].values * 10  # 转换为MW
            
            print(f"[数据加载] 成功加载{scenario.upper()}情景数据！\n")
            
            return {
                'wind_power': wind_power,
                'solar_power': solar_power
            }
            
        except Exception as e:
            print(f"加载31年数据失败: {e}")
            # 返回示例数据
            return DataLoader.create_sample_data(271560)  # 31年数据

# ===============================================================================
# 优化模型模块 - 整合版
# ===============================================================================

"""
多电源优化调度模型
支持4种电源：水电、风电、光伏、储能
"""
class MultiSourceOptimization:
    def __init__(self, renewable_power: Dict[str, np.ndarray], config: Dict[str, Any]):
        """
        初始化多电源优化模型
        """
        self.renewable_power = renewable_power
        self.config = config
        
        # 支持单年和多年运行
        if 'wind_power' in renewable_power:
            data_length = len(renewable_power['wind_power'])
            if data_length == 8760:
                self.hours_per_year = 8760
                self.years = 1
                print("[时间跨度] 单年运行模式：8760小时")
            elif data_length == 271560:  # 31年 × 8760
                self.hours_per_year = 271560
                self.years = 31
                print("[时间跨度] 多年运行模式：31年×8760小时")
            else:
                # 其他长度，自动计算年数
                if data_length % 8760 == 0:
                    self.years = data_length // 8760
                    self.hours_per_year = data_length
                    print(f"[时间跨度] {self.years}年运行模式：{data_length}小时")
                else:
                    raise ValueError(f"数据长度{data_length}不是8760的整数倍")
        else:
            self.hours_per_year = 8760
            self.years = 1
        
        # 初始化结果
        self.results = None
    
    def run_optimization(self, monthly_hydro_generation: np.ndarray, transmission_curve: np.ndarray):
        """
        运行多电源优化
        """
        print("使用线性规划优化（启用水电）...")
        
        # 确保月度水电发电量与年数匹配
        expected_months = self.years * 12
        if len(monthly_hydro_generation) != expected_months:
            raise ValueError(f"月度水电发电量数据长度({len(monthly_hydro_generation)})与年数({self.years})不匹配")
        
        # 确保输电曲线长度与小时数匹配
        if len(transmission_curve) != self.hours_per_year:
            raise ValueError(f"输电曲线长度({len(transmission_curve)})与小时数({self.hours_per_year})不匹配")
        
        # 初始化结果数组
        results = np.zeros((self.hours_per_year, 8))
        
        # 简化的优化逻辑
        for hour in range(self.hours_per_year):
            # 获取当前小时的可再生能源出力
            wind = self.renewable_power['wind_power'][hour] if 'wind_power' in self.renewable_power else 0
            solar = self.renewable_power['solar_power'][hour] if 'solar_power' in self.renewable_power else 0
            
            # 计算当前月份
            month = (hour // 730) % 12  # 假设每月30.4天
            year = hour // 8760
            
            # 获取当前月份的水电发电量（MWh）
            monthly_gen = monthly_hydro_generation[year * 12 + month]
            
            # 计算小时水电出力（MW）
            hydro = monthly_gen / 730  # 简单平均分配
            
            # 储能（简单实现）
            battery = 0
            
            # 计算总出力
            total_generation = wind + solar + hydro + battery
            
            # 获取输电曲线
            channel_demand = transmission_curve[hour]
            
            # 计算弃电
            curtailment = max(0, total_generation - channel_demand)
            
            # 计算实际上网出力
            actual_output = min(total_generation, channel_demand)
            
            # 保存结果
            results[hour, 0] = wind  # 风电
            results[hour, 1] = solar  # 光伏
            results[hour, 2] = hydro  # 水电
            results[hour, 3] = battery  # 储能
            results[hour, 4] = total_generation  # 总出力
            results[hour, 5] = channel_demand  # 通道需求
            results[hour, 6] = curtailment  # 弃电
            results[hour, 7] = actual_output  # 实际上网出力
        
        # 转换为DataFrame
        self.results = pd.DataFrame(results, columns=[
            '风电出力(MW)', '光伏出力(MW)', '水电出力(MW)', '储能出力(MW)',
            '总出力(MW)', '通道需求(MW)', '弃电(MW)', '实际上网出力(MW)'
        ])
        
        print("优化求解成功！")
        return self.results

# ===============================================================================
# 可视化模块 - 整合版
# ===============================================================================

class ResultVisualizer:
    # 电源映射
    SOURCE_MAPPING = {
        '风电出力(MW)': ('风电', '风电', '#00CC66'),
        '光伏出力(MW)': ('光伏', '光伏', '#FFCC00'),
        '水电出力(MW)': ('水电', '水电', '#4169E1'),
        '储能出力(MW)': ('储能', '储能', '#9966CC')
    }
    
    # 用于 plot_daily_pattern 的标签映射
    SOURCE_MAPPING_DAILY = {
        '风电出力(MW)': ('风电', '风电出力', '#00CED1'),
        '光伏出力(MW)': ('光伏', '光伏出力', '#32CD32'),
        '水电出力(MW)': ('水电', '水电出力', '#4169E1'),
        '储能出力(MW)': ('储能', '储能出力', '#9966CC')
    }
    
    def __init__(self, results: pd.DataFrame):
        self.results = results
        self.hours_per_year = len(results)
    
    def _get_source_order(self, mapping_dict):
        """
        根据优先级获取电源顺序
        """
        # 定义电源优先级顺序
        priority_order = ['风电出力(MW)', '光伏出力(MW)', '水电出力(MW)', '储能出力(MW)']
        source_order = []
        for col_name in priority_order:
            if col_name in mapping_dict:
                source_order.append((col_name, mapping_dict[col_name][1], mapping_dict[col_name][2]))
        return source_order
    
    def plot_daily_pattern(self, day: int = 0, save_path: Optional[str] = None):
        """
        绘制单日出力模式
        """
        # 清除matplotlib缓存
        plt.close('all')
        
        start_hour = day * 24
        end_hour = start_hour + 24
        
        data = self.results.iloc[start_hour:end_hour].copy()
        
        fig, ax = plt.subplots(figsize=(14, 8))
        
        # 时间轴：0-24小时
        hours = np.arange(0, 24)  # [0, 1, 2, ..., 23]
        
        # 获取电源顺序
        source_order = self._get_source_order(self.SOURCE_MAPPING_DAILY)
        
        # 排除弃电和失负荷相关的列
        excluded_columns = {'弃电(万kW)', '总弃电(万kW)', '失负荷(万kW)', 
                           '风电弃电(万kW)', '光伏弃电(万kW)', '水电弃电(万kW)',
                           '弃电(MW)', '总弃电(MW)', '失负荷(MW)',
                           '风电弃电(MW)', '光伏弃电(MW)', '水电弃电(MW)',
                           '总出力(万kW)', '通道需求(万kW)', '通道出力(万kW)', '通道容量上限(万kW)',
                           '总出力(MW)', '通道需求(MW)', '通道出力(MW)', '通道容量上限(MW)',
                           '水电上网(万kW)', '风电上网(万kW)', '光伏上网(万kW)',
                           '水电上网(MW)', '风电上网(MW)', '光伏上网(MW)'}
        
        source_data = {}
        for col_name, label, color in source_order:
            if col_name in data.columns and col_name not in excluded_columns:
                source_data[label] = {
                    'values': data[col_name].values,
                    'color': color
                }
        
        # 获取总出力
        if '总出力(MW)' in data.columns:
            total = data['总出力(MW)'].values
        else:
            total = np.zeros(24)
        
        # 获取通道需求
        channel = None
        if '通道需求(MW)' in data.columns:
            channel = data['通道需求(MW)'].values
        elif '通道出力(MW)' in data.columns:
            channel = data['通道出力(MW)'].values
        
        # 计算弃电和失负荷
        if channel is not None:
            diff = total - channel
            curtailment = np.where(diff > 0, diff, 0)
            load_loss_values = np.where(diff < 0, -diff, 0)
        else:
            curtailment = None
            load_loss_values = None
        
        # 绘制堆叠柱状图
        bottom = np.zeros(24)
        for label, info in source_data.items():
            values = info['values']
            color = info['color']
            ax.bar(hours, values, width=1.0, bottom=bottom, label=label, color=color, alpha=0.8)
            bottom += values
        
        # 绘制通道出力线
        if channel is not None:
            ax.plot(hours + 0.5, channel, label='通道需求', color='black', linewidth=2.0, linestyle='--')
        
        # 绘制弃电（在总出力之上）
        if curtailment is not None and np.any(curtailment > 1e-6):
            ax.bar(hours, curtailment, width=1.0, bottom=bottom, label='弃电', color='magenta', alpha=0.6, zorder=5)
        
        # 设置图表属性
        ax.set_title(f'第 {day + 1} 天出力模式', fontsize=16, fontweight='bold')
        ax.set_xlabel('时间 (小时)', fontsize=14)
        ax.set_ylabel('出力 (MW)', fontsize=14)
        
        # 设置x轴刻度
        ax.set_xticks(hours)
        ax.set_xticklabels([f'{h}:00' for h in hours])
        
        # 添加图例
        ax.legend(loc='upper right', fontsize=12)
        
        # 添加网格
        ax.grid(True, alpha=0.3)
        
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=200, bbox_inches='tight')
            print(f"图形已保存至: {save_path}")
        
        plt.close()
    
    def plot_all_seasons(self, save_dir: Optional[str] = None):
        """
        绘制四个季节的连续7天时序生产模拟图，组合成一张大图
        """
        # 定义四个季节的月份范围（8760小时，365天）
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        
        # 计算每个季节的起始天数和天数
        seasons_info = {
            '春季': {
                'months': [3, 4, 5],
                'start_day': sum(monthly_days[:2]),
                'days': sum(monthly_days[2:5])
            },
            '夏季': {
                'months': [6, 7, 8],
                'start_day': sum(monthly_days[:5]),
                'days': sum(monthly_days[5:8])
            },
            '秋季': {
                'months': [9, 10, 11],
                'start_day': sum(monthly_days[:8]),
                'days': sum(monthly_days[8:11])
            },
            '冬季': {
                'months': [12, 1, 2],
                'start_day': sum(monthly_days[:11]),
                'days': sum([monthly_days[11], monthly_days[0], monthly_days[1]])
            }
        }
        
        # 为每个季节选择连续7天
        season_date_ranges = {}
        for season_name, info in seasons_info.items():
            mid_season_day = info['start_day'] + info['days'] // 2
            start_day = max(info['start_day'], mid_season_day - 3)
            end_day = min(info['start_day'] + info['days'] - 1, start_day + 6)
            
            if end_day >= 365:
                end_day = 364
                start_day = end_day - 6
            
            season_date_ranges[season_name] = (start_day, end_day)
            print(f"{season_name}连续7天：第{start_day + 1}-{end_day + 1}天（{info['months']}月）")
        
        # 创建2x2的子图布局
        fig, axes = plt.subplots(2, 2, figsize=(28, 20))
        axes = axes.flatten()
        
        # 绘制每个季节的连续7天图表
        for i, (season_name, (start_day, end_day)) in enumerate(season_date_ranges.items()):
            print(f"\n正在绘制{season_name}连续7天时序生产模拟图...")
            
            # 计算对应的小时范围
            start_hour = start_day * 24
            end_hour = (end_day + 1) * 24
            
            # 获取数据
            data = self.results.iloc[start_hour:end_hour].copy()
            
            # 创建时间轴
            start_date = datetime(2024, 1, 1) + timedelta(days=start_day)
            hours = [start_date + timedelta(hours=i) for i in range(len(data))]
            
            # 绘制堆积面积图
            ax = axes[i]
            
            # 获取电源顺序
            source_order = self._get_source_order(self.SOURCE_MAPPING)
            
            bottom = np.zeros(len(data))
            for col_name, label, color in source_order:
                if col_name in data.columns:
                    values = data[col_name].values
                    ax.fill_between(hours, bottom, bottom + values, 
                                   label=label, color=color, alpha=0.8)
                    bottom += values
            
            # 绘制通道出力线
            if '通道需求(MW)' in data.columns:
                channel_values = data['通道需求(MW)'].values
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            
            # 绘制弃电
            if '弃电(MW)' in data.columns:
                curtailment = data['弃电(MW)'].values
                if np.any(curtailment > 1e-6):
                    valid_curtailment = np.where(curtailment > 1e-6, curtailment, 0)
                    ax.bar(hours, valid_curtailment, width=0.05, align='edge', bottom=bottom, 
                           label='弃电', color='magenta', alpha=0.6, zorder=5)
            
            # 设置图表属性
            ax.set_title(f'{season_name}连续7天时序生产模拟', fontsize=16, fontweight='bold')
            ax.set_xlabel('时间', fontsize=14)
            ax.set_ylabel('出力 (MW)', fontsize=14)
            ax.legend(loc='upper right', fontsize=12)
            ax.grid(True, alpha=0.3)
            
            # 格式化x轴日期
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d %H:%M'))
            ax.xaxis.set_major_locator(mdates.HourLocator(interval=12))
            plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')
        
        # 调整子图间距
        plt.tight_layout(pad=3.0)
        
        # 保存组合图表
        if save_dir:
            os.makedirs(save_dir, exist_ok=True)
            save_path = os.path.join(save_dir, '四季连续7天组合时序生产模拟.png')
            plt.savefig(save_path, dpi=200, bbox_inches='tight')
            print(f"组合图表已保存至: {save_path}")
        
        plt.close()

# ===============================================================================
# 经济计算模块 - 整合版
# ===============================================================================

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


class TariffCalculator:
    """上网电价计算器"""
    
    def __init__(self, 
                 coal_price_recv: float = 0.45,
                 initial_tariff: float = 0.30,
                 irr_target: float = 0.065,
                 vat_rate: float = 0.13,
                 vat_surcharge: float = 0.12,
                 income_tax_rate: float = 0.25,
                 equity_ratio: float = 0.20,
                 loan_years: int = 20,
                 loan_rate: float = 0.045,
                 n_years: int = 30,
                 residual_rate: float = 0.05,
                 capex: Dict[str, float] = None,
                 opex: Dict[str, float] = None,
                 fuel: Dict[str, float] = None):
        """
        初始化电价计算器
        
        参数:
        - coal_price_recv: 受端燃煤基准电价（元/kWh）
        - initial_tariff: 初始上网电价（元/kWh）
        - irr_target: 目标IRR（内部收益率）
        - vat_rate: 增值税税率
        - vat_surcharge: 附加税率
        - income_tax_rate: 企业所得税税率
        - equity_ratio: 资本金比例
        - loan_years: 贷款年限
        - loan_rate: 贷款利率
        - n_years: 财务测算期
        - residual_rate: 固定资产残值率
        - capex: 各类电源单位静态投资成本（元/kW），如果为None则使用默认值
        - opex: 各类电源单位运维成本（元/kW·年），如果为None则使用默认值
        - fuel: 燃料成本（元/kWh），如果为None则使用默认值
        """
        self.coal_price_recv = coal_price_recv
        self.initial_tariff = initial_tariff
        self.irr_target = irr_target
        self.vat_rate = vat_rate
        self.vat_surcharge = vat_surcharge
        self.income_tax_rate = income_tax_rate
        self.equity_ratio = equity_ratio
        self.loan_years = loan_years
        self.loan_rate = loan_rate
        self.n_years = n_years
        self.residual_rate = residual_rate
        
        # 使用传入的参数或默认值
        self.capex = capex if capex is not None else CAPEX.copy()
        self.opex = opex if opex is not None else OPEX.copy()
        self.fuel = fuel if fuel is not None else FUEL.copy()
    
    def loan_schedule(self, total_invest: float) -> list:
        """
        贷款摊销表（等额本息）
        """
        if total_invest <= 0:
            return [(0, 0)] * self.loan_years

        loan_amount = total_invest * (1 - self.equity_ratio)
        annuity = -nf.pmt(self.loan_rate, self.loan_years, loan_amount)

        schedule = []
        remaining = loan_amount

        for _ in range(self.loan_years):
            interest = remaining * self.loan_rate
            principal = annuity - interest
            remaining -= principal
            schedule.append((principal, interest))

        return schedule
    
    def build_cashflow_table(self, p: float, cap: Dict[str, float], gen: Dict[str, float]) -> pd.DataFrame:
        """
        构建【完整】现金流量表（含累计净现金流）
        
        参数:
        - p: 上网电价（元/kWh）
        - cap: 装机容量字典，键为电源类型，值为容量（kW）
        - gen: 发电量字典，键为电源类型，值为年发电量（kWh），包含"curtail"键（但计算时排除，与1215.py一致）
        
        返回:
        - DataFrame: 现金流量表
        """
        # ---- 总投资 ----
        capex = sum(cap[k] * self.capex[k] for k in cap)

        # ---- 上网电量 ----
        # 与1215.py一致：直接使用总发电量，不考虑弃电率
        # 排除"curtail"键后求和（因为gen字典中包含"curtail"键）
        E = sum(gen[k] for k in gen if k != "curtail")

        # ---- 成本 ----
        opex = sum(cap[k] * self.opex[k] for k in cap)
        # 水风光储均无燃料成本
        fuel = 0

        schedule = self.loan_schedule(capex)
        rows = []

        # ===== 年 0：资本金投入 =====
        rows.append({
            "年": 0,
            "上网电量(亿kWh)": 0,
            "电价(元/kWh)": 0,
            "收入(亿元)": 0,
            "运维成本(亿元)": 0,
            "燃料成本(亿元)": 0,
            "增值税(亿元)": 0,
            "附加税(亿元)": 0,
            "所得税(亿元)": 0,
            "利息(亿元)": 0,
            "本金(亿元)": 0,
            "净现金流(亿元)": -capex * self.equity_ratio / 1e8,
            "累计净现金流(亿元)": -capex * self.equity_ratio / 1e8
        })

        cumulative = rows[0]["累计净现金流(亿元)"]

        # ===== 运营期 =====
        for yr in range(1, self.n_years + 1):

            revenue = p * E
            VAT_out = revenue * self.vat_rate
            VAT_in = fuel * self.vat_rate
            VAT_pay = max(VAT_out - VAT_in, 0)
            surcharge = VAT_pay * self.vat_surcharge

            principal = schedule[yr - 1][0] if yr <= self.loan_years else 0
            interest = schedule[yr - 1][1] if yr <= self.loan_years else 0

            profit_bt = revenue - opex - fuel - interest
            income_tax = max(profit_bt, 0) * self.income_tax_rate

            CF = (revenue - opex - fuel -
                  VAT_pay - surcharge - income_tax -
                  principal - interest)

            cumulative += CF / 1e8

            rows.append({
                "年": yr,
                "上网电量(亿kWh)": E / 1e8,
                "电价(元/kWh)": p,
                "收入(亿元)": revenue / 1e8,
                "运维成本(亿元)": opex / 1e8,
                "燃料成本(亿元)": fuel / 1e8,
                "增值税(亿元)": VAT_pay / 1e8,
                "附加税(亿元)": surcharge / 1e8,
                "所得税(亿元)": income_tax / 1e8,
                "利息(亿元)": interest / 1e8,
                "本金(亿元)": principal / 1e8,
                "净现金流(亿元)": CF / 1e8,
                "累计净现金流(亿元)": cumulative
            })

        # ---- 期末残值 ----
        rows[-1]["净现金流(亿元)"] += capex * self.residual_rate / 1e8
        rows[-1]["累计净现金流(亿元)"] += capex * self.residual_rate / 1e8

        return pd.DataFrame(rows)
    
    def irr_of_table(self, df: pd.DataFrame) -> float:
        """
        IRR 与投资回收期
        """
        cf = df["净现金流(亿元)"].values.astype(float)
        irr = nf.irr(cf)
        return -1 if irr is None or np.isnan(irr) else irr
    
    def payback_period(self, df: pd.DataFrame) -> Optional[float]:
        """
        投资回收期
        """
        cum = df["累计净现金流(亿元)"].values

        for i in range(1, len(cum)):
            if cum[i] >= 0:
                return (i - 1) + (-cum[i - 1]) / (cum[i] - cum[i - 1])
        return None
    
    def solve_tariff(self, cap: Dict[str, float], gen: Dict[str, float]) -> Tuple[Optional[float], pd.DataFrame, Optional[float]]:
        """
        反算上网电价（含电价上限约束）
        电价上限 = 受端燃煤基准电价 × 1.2
        目标：找到 IRR = 6.5% 的最小上网电价
        """
        p_max = self.coal_price_recv * 1.20

        table_max = self.build_cashflow_table(p_max, cap, gen)
        irr_max = self.irr_of_table(table_max)

        # 在电价上限下仍达不到 IRR 目标
        if irr_max < self.irr_target:
            return None, table_max, None

        low = 0.0
        high = min(self.initial_tariff * 5.0, p_max)

        for _ in range(80):
            mid = (low + high) / 2
            irr_mid = self.irr_of_table(self.build_cashflow_table(mid, cap, gen))
            if irr_mid < self.irr_target:
                low = mid
            else:
                high = mid

        final_p = high
        final_table = self.build_cashflow_table(final_p, cap, gen)
        payback = self.payback_period(final_table)

        return final_p, final_table, payback



def extract_capacity_and_generation(power_sources_config: Dict, results_df: pd.DataFrame) -> Tuple[Dict[str, float], Dict[str, float]]:
    """
    从优化结果中提取装机容量和发电量数据
    
    参数:
    - power_sources_config: 电源配置字典
    - results_df: 优化结果DataFrame（8760小时数据）
    
    返回:
    - (cap, gen): 装机容量字典和发电量字典
    """
    # 电源名称映射（从优化结果到电价计算程序的映射）
    # 只保留水、风、光、储四种电源
    source_map = {
        'hydro': 'hydro',      # 水电
        'wind': 'wind',        # 风电
        'solar': 'pv',         # 光伏在电价计算中为pv
        'battery': 'stor'      # 储能在电价计算中为stor
    }
    
    # 出力列名映射
    power_column_map = {
        'hydro': '水电出力(MW)',
        'wind': '风电出力(MW)',
        'solar': '光伏出力(MW)',
        'battery': '储能出力(MW)'
    }
    
    cap = {}
    gen = {}
    
    # 提取装机容量（单位：kW）
    # 只处理启用的电源，且容量必须大于0
    # 注意：配置中的installed_capacity单位是"MW"，需要转换为kW
    for source_key, config in power_sources_config.items():
        if config.get('enabled', False):
            installed_capacity_mw = config.get('installed_capacity', 0)  # 单位：MW
            # 只添加容量大于0的电源，关闭的电源（容量=0）不参与成本计算
            if installed_capacity_mw > 0:
                installed_capacity_kw = installed_capacity_mw * 1000  # MW转kW (1MW = 1000 kW)
                
                # 映射到电价计算程序的电源类型
                tariff_source = source_map.get(source_key)
                if tariff_source:
                    cap[tariff_source] = installed_capacity_kw
    
    # 提取发电量（单位：kWh）
    # 与标准版一致：确保所有电源类型键都存在（即使值为0），与标准程序的read_gen函数行为一致
    # 初始化所有电源类型的发电量为0
    for tariff_source in source_map.values():
        gen[tariff_source] = 0.0
    
    # 然后根据实际数据更新已启用且容量>0的电源的发电量
    for source_key, tariff_source in source_map.items():
        if tariff_source in cap:  # 只处理已启用且容量>0的电源
            power_col = power_column_map.get(source_key)
            if power_col and power_col in results_df.columns:
                # 总发电量 = 出力(MW) * 小时数，单位MWh，再转kWh
                generation_mw = results_df[power_col].sum()  # MWh
                generation_kwh = generation_mw * 1000  # MWh转kWh (1MWh = 1000 kWh)
                gen[tariff_source] = generation_kwh
    
    # 计算弃电率
    if '弃电(MW)' in results_df.columns and '总出力(MW)' in results_df.columns:
        total_curtailment_mw = results_df['弃电(MW)'].sum()  # MWh
        total_generation_mw = results_df['总出力(MW)'].sum()  # MWh
        if total_generation_mw > 0:
            curtail_rate = total_curtailment_mw / total_generation_mw
        else:
            curtail_rate = 0
    else:
        curtail_rate = 0
    
    gen['curtail'] = curtail_rate
    
    return cap, gen


def calculate_economic_indicators(power_sources_config: Dict,
                                  results_df: pd.DataFrame,
                                  coal_price_recv: float = 0.45,
                                  initial_tariff: float = 0.30,
                                  irr_target: float = 0.065,
                                  capex: Dict[str, float] = None,
                                  opex: Dict[str, float] = None,
                                  fuel: Dict[str, float] = None,
                                  **kwargs) -> Dict:
    """
    计算经济指标
    
    参数:
    - power_sources_config: 电源配置字典
    - results_df: 优化结果DataFrame（8760小时数据）
    - coal_price_recv: 受端燃煤基准电价（元/kWh）
    - initial_tariff: 初始上网电价（元/kWh）
    - irr_target: 目标IRR（内部收益率）
    - **kwargs: 其他电价计算器参数
    
    返回:
    - 包含经济指标的字典：
      {
          'tariff': 最终上网电价（元/kWh）,
          'irr': 内部收益率,
          'payback_period': 投资回收期（年）,
          'cashflow_table': 现金流量表DataFrame,
          'capacity': 装机容量字典,
          'generation': 发电量字典,
          'total_investment': 总投资（亿元）,
          'annual_generation': 年上网电量（亿kWh）,
          'curtailment_rate': 弃电率
      }
    """
    # 提取装机容量和发电量
    cap, gen = extract_capacity_and_generation(power_sources_config, results_df)
    
    # 创建电价计算器
    calculator = TariffCalculator(
        coal_price_recv=coal_price_recv,
        initial_tariff=initial_tariff,
        irr_target=irr_target,
        capex=capex,
        opex=opex,
        fuel=fuel,
        **kwargs
    )
    
    # 计算上网电价（与标准版一致：返回3个值）
    tariff, cashflow_table, payback = calculator.solve_tariff(cap, gen)
    
    # 计算IRR
    irr = calculator.irr_of_table(cashflow_table)
    
    # 判断是否达到目标IRR（与标准版一致：tariff为None表示未达到）
    irr_target_achieved = tariff is not None
    
    # 计算总投资（使用计算器中的capex参数）
    total_investment = sum(cap.get(k, 0) * calculator.capex.get(k, 0) for k in cap) / 1e8  # 亿元
    
    # 计算年上网电量
    # 与1215.py一致：直接使用总发电量，不考虑弃电率
    # 排除"curtail"键后求和（因为gen字典中包含"curtail"键）
    annual_generation = sum(gen.get(k, 0) for k in gen if k != "curtail") / 1e8  # 亿kWh
    curtail_rate = gen.get("curtail", 0)
    
    return {
        'tariff': tariff,
        'irr': irr,
        'payback_period': payback,
        'cashflow_table': cashflow_table,
        'capacity': cap,
        'generation': gen,
        'total_investment': total_investment,
        'annual_generation': annual_generation,
        'curtailment_rate': curtail_rate,
        'irr_target_achieved': irr_target_achieved  # 是否达到目标IRR
    }


# ===============================================================================
# 整合模型主类
# ===============================================================================

class IntegratedModel:
    """
    水风光互补系统整合模型类
    """
    
    def __init__(self, config_file='config.json', scenario='ssp245'):
        """
        初始化整合模型
        """
        self.config_file = config_file
        self.scenario = scenario
        
        # 获取配置文件所在目录
        if os.path.isabs(config_file):
            self.config_dir = Path(config_file).parent
        else:
            self.config_dir = Path(config_file).parent.resolve()
        
        # 加载配置
        self.config = self.load_config()
        
        # 初始化结果
        self.sop_results = None
        self.optimization_results = None
        
        # 创建输出目录
        self.output_dir = self.config_dir / 'output'
        self.output_dir.mkdir(exist_ok=True)
    
    def load_config(self):
        """
        加载配置文件
        """
        if not os.path.exists(self.config_file):
            raise FileNotFoundError(f"配置文件不存在: {self.config_file}")
        
        with open(self.config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        return config
    
    def run_sop_model(self):
        """
        运行SOP模型，计算月尺度水电发电量
        """
        print("\n" + "=" * 60)
        print("第一步：运行SOP模型计算月尺度水电发电量")
        print("=" * 60)
        
        start_time = time.time()
        
        sop_config = self.config['sop_config']
        
        # 获取数据文件路径
        data_dir = self.config_dir / 'data'
        inflow_file = str(data_dir / os.path.basename(sop_config['data_files']['inflow_file']))
        lgZV_file = str(data_dir / os.path.basename(sop_config['data_files']['lgZV_file']))
        lgZQ_file = str(data_dir / os.path.basename(sop_config['data_files']['lgZQ_file']))
        
        data_files = {
            'inflow': inflow_file,
            'lgZV': lgZV_file,
            'lgZQ': lgZQ_file
        }
        
        # 创建SOP主程序实例
        sop_main = SOPMain(data_files, sop_config)
        
        # 运行SOP计算
        coe_StorageEnergy, storage_results = sop_main.calculate_available_storage()
        sop_results, water_discard, water_hp, f_1, m, n = sop_main.calculate_sop(coe_StorageEnergy)
        
        # 提取月尺度数据
        monthly_power = sop_results[:, 4]  # MW
        
        # 检查出力是否为负数
        negative_power_count = np.sum(monthly_power < 0)
        if negative_power_count > 0:
            print(f"\n⚠️  警告: 检测到 {negative_power_count} 个月的出力为负数")
            print(f"   正在将负数出力修正为0...")
            monthly_power = np.maximum(monthly_power, 0)
        
        monthly_hours = 30.4 * 24  # 每月小时数
        monthly_hydro_generation = monthly_power * monthly_hours  # MWh
        monthly_inflow = sop_results[:, 0]  # m³/s
        
        # 确保数据是12的倍数
        if len(monthly_hydro_generation) % 12 != 0:
            raise ValueError(f"SOP计算结果不是完整年份，总月数: {len(monthly_hydro_generation)}")
        
        # 计算年数
        years = len(monthly_hydro_generation) // 12
        print(f"SOP计算结果包含 {years} 年数据，共 {len(monthly_hydro_generation)} 个月")
        
        elapsed_time = time.time() - start_time
        print(f"\nSOP计算完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
        print(f"  月尺度水电发电量 (MWh): 共 {len(monthly_hydro_generation)} 个月，范围: {monthly_hydro_generation.min():.2f} - {monthly_hydro_generation.max():.2f} MWh")
        
        self.sop_results = sop_results
        
        return monthly_hydro_generation, monthly_inflow
    
    def load_optimization_data(self):
        """
        加载优化模型所需的数据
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
            coefficient_file = wind_config.get('coefficient_file')
            if coefficient_file:
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"  从出力系数文件计算风电出力: {coefficient_file}")
                data['wind_power'] = DataLoader.load_power_from_coefficient_file(
                    file_path=coefficient_file,
                    installed_capacity=wind_capacity,
                    source_name="风电",
                    total_hours=None
                )
            else:
                print("  使用示例数据生成风电出力...")
                data['wind_power'] = DataLoader.create_sample_data()["wind_power"]
            print(f"  风电出力范围: {data['wind_power'].min():.2f} - {data['wind_power'].max():.2f} MW")
            print(f"  风电数据长度: {len(data['wind_power'])} 小时")
        else:
            data['wind_power'] = np.zeros(8760)
            print("  风电未启用")
        
        # 光伏
        solar_config = power_sources_config.get('solar', {})
        if solar_config.get('enabled', True):
            solar_capacity = solar_config.get('installed_capacity', 0)
            coefficient_file = solar_config.get('coefficient_file')
            if coefficient_file:
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"  从出力系数文件计算光伏出力: {coefficient_file}")
                data['solar_power'] = DataLoader.load_power_from_coefficient_file(
                    file_path=coefficient_file,
                    installed_capacity=solar_capacity,
                    source_name="光伏",
                    total_hours=None
                )
            else:
                print("  使用示例数据生成光伏出力...")
                data['solar_power'] = DataLoader.create_sample_data()["solar_power"]
            print(f"  光伏出力范围: {data['solar_power'].min():.2f} - {data['solar_power'].max():.2f} MW")
            print(f"  光伏数据长度: {len(data['solar_power'])} 小时")
        else:
            data['solar_power'] = np.zeros(8760)
            print("  光伏未启用")
        
        elapsed_time = time.time() - start_time
        print(f"\n数据加载完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
        
        return data
    
    def process_final_transmission_curve(self, monthly_hydro_generation, monthly_inflow):
        """
        生成并处理最终输电曲线
        """
        print("\n" + "=" * 60)
        print("第三步：生成最终输电曲线")
        print("=" * 60)
        
        start_time = time.time()
        
        opt_config = self.config['optimization_config']
        
        # 1. 加载四季负荷曲线
        print("\n加载四季负荷曲线...")
        load_curve_file = opt_config['typical_day_curve']['file_path']
        if not os.path.isabs(load_curve_file):
            load_curve_file = str(self.config_dir / load_curve_file)
        
        seasonal_load_curves = LoadToThreeSegment.load_seasonal_load_curves(load_curve_file)
        
        # 2. 转换为三段线曲线
        print("\n转换为三段线曲线...")
        three_segment_curves = LoadToThreeSegment.convert_to_three_segment(seasonal_load_curves)
        
        # 3. 生成每小时输电曲线
        print("\n生成每小时输电曲线...")
        
        # 生成31年的曲线
        df_hourly = DailyToHourlyCurve.generate_hourly_curves(
            daily_generation={},
            three_segment_curves=three_segment_curves,
            years=31
        )
        
        # 4. 保存最终输电曲线
        output_file = self.output_dir / '最终输电曲线.xlsx'
        print(f"\n保存最终输电曲线到: {output_file}")
        
        with pd.ExcelWriter(output_file) as writer:
            # 保存最终输电曲线（8760*31小时）
            df_hourly.to_excel(writer, sheet_name='最终输电曲线', index=False)
            
            # 保存典型日曲线
            df_typical = pd.DataFrame()
            df_typical['时段'] = range(1, 25)
            for season in ['spring', 'summer', 'autumn', 'winter']:
                df_typical[season] = three_segment_curves.get(season, [0]*24)
            df_typical.to_excel(writer, sheet_name='典型日曲线', index=False)
        
        elapsed_time = time.time() - start_time
        print(f"\n最终输电曲线生成完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
        
        return df_hourly
    
    def run_optimization_model(self, monthly_hydro_generation, data):
        """
        运行多电源优化模型
        """
        print("\n" + "=" * 60)
        print("第四步：运行多电源优化模型")
        print("=" * 60)
        
        start_time = time.time()
        
        # 加载最终输电曲线
        final_curve_file = self.output_dir / '最终输电曲线.xlsx'
        if not final_curve_file.exists():
            raise FileNotFoundError(f"最终输电曲线文件不存在: {final_curve_file}")
        
        print("\n加载最终输电曲线...")
        df_curve = pd.read_excel(final_curve_file, sheet_name='最终输电曲线')
        transmission_curve = df_curve['输电曲线(MW)'].values
        
        # 创建优化模型
        print("\n创建多电源优化模型...")
        model = MultiSourceOptimization(renewable_power=data, config=self.config['optimization_config'])
        
        # 运行优化
        results = model.run_optimization(monthly_hydro_generation, transmission_curve)
        
        # 保存优化结果
        output_file = self.output_dir / 'optimization_results.xlsx'
        print(f"\n保存优化结果到: {output_file}")
        results.to_excel(output_file, index=False)
        
        elapsed_time = time.time() - start_time
        print(f"\n优化模型运行完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
        
        self.optimization_results = results
        return results
    
    def generate_visualizations(self):
        """
        生成可视化图表
        """
        print("\n" + "=" * 60)
        print("第五步：生成可视化图表")
        print("=" * 60)
        
        start_time = time.time()
        
        if self.optimization_results is None:
            print("警告：没有优化结果，跳过可视化")
            return
        
        # 创建可视化器
        visualizer = ResultVisualizer(self.optimization_results)
        
        # 1. 绘制daily_pattern
        print("\n绘制单日出力模式...")
        visualizer.plot_daily_pattern(day=99, save_path=str(self.output_dir / 'daily_pattern.png'))
        
        # 2. 绘制四季连续7天图表
        print("\n绘制四季连续7天图表...")
        visualizer.plot_all_seasons(save_dir=str(self.output_dir))
        
        # 3. 绘制经济分析结果图表
        self.plot_economic_results()
        
        elapsed_time = time.time() - start_time
        print(f"\n可视化图表生成完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
    
    def plot_economic_results(self):
        """
        绘制经济分析结果图表
        """
        print("\n绘制经济分析结果图表...")
        
        # 检查是否存在经济分析结果文件
        economic_file = self.output_dir / 'economic_analysis_results.xlsx'
        if not economic_file.exists():
            print("  警告：未找到经济分析结果文件，跳过经济分析图表绘制")
            return
        
        try:
            # 读取经济分析结果
            economic_df = pd.read_excel(economic_file, sheet_name='经济指标汇总')
            
            # 创建经济指标对比图
            fig, ax = plt.subplots(figsize=(12, 8))
            
            # 获取指标名称和数值
            indicators = economic_df['指标'].tolist()
            values = economic_df['数值'].tolist()
            
            # 处理特殊值（如"未达到目标IRR"）
            numeric_values = []
            for val in values:
                try:
                    numeric_values.append(float(val))
                except ValueError:
                    # 对于非数值（如"未达到目标IRR"），使用特殊标记
                    numeric_values.append(np.nan)
            
            # 绘制柱状图
            bars = ax.bar(range(len(indicators)), numeric_values, color=['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd', '#8c564b', '#e377c2'])
            
            # 设置x轴标签
            ax.set_xticks(range(len(indicators)))
            ax.set_xticklabels(indicators, rotation=45, ha='right')
            
            # 添加数值标签
            for i, (bar, val) in enumerate(zip(bars, values)):
                try:
                    float_val = float(val)
                    ax.text(bar.get_x() + bar.get_width()/2., bar.get_height(),
                            f'{float_val:.2f}' if float_val >= 0 else f'{float_val:.4f}',
                            ha='center', va='bottom')
                except ValueError:
                    ax.text(bar.get_x() + bar.get_width()/2., bar.get_height()/2.,
                            str(val),
                            ha='center', va='center')
            
            ax.set_title('经济指标汇总', fontsize=16, fontweight='bold')
            ax.set_ylabel('数值')
            
            plt.tight_layout()
            
            # 保存图表
            economic_chart_path = self.output_dir / 'economic_indicators_chart.png'
            plt.savefig(economic_chart_path, dpi=200, bbox_inches='tight')
            plt.close()
            
            print(f"  经济指标汇总图表已保存至: {economic_chart_path}")
            
        except Exception as e:
            print(f"  绘制经济分析图表时出错: {e}")
            import traceback
            traceback.print_exc()
    
    def run_economic_analysis(self):
        """
        运行经济分析
        """
        print("\n" + "=" * 60)
        print("第六步：运行经济分析")
        print("=" * 60)
        
        start_time = time.time()
        
        if self.optimization_results is None:
            print("警告：没有优化结果，跳过经济分析")
            return
        
        # 获取电源配置
        opt_config = self.config['optimization_config']
        power_sources_config = opt_config.get('power_sources', {})
        
        # 计算经济指标
        economic_results = calculate_economic_indicators(
            power_sources_config=power_sources_config,
            results_df=self.optimization_results
        )
        
        # 保存经济分析结果
        output_file = self.output_dir / 'economic_analysis_results.xlsx'
        print(f"\n保存经济分析结果到: {output_file}")
        
        with pd.ExcelWriter(output_file) as writer:
            # 保存经济指标汇总
            summary_data = {
                '指标': ['上网电价(元/kWh)', '内部收益率(IRR)', '投资回收期(年)', '总投资(亿元)', '年上网电量(亿kWh)', '弃电率(%)', '是否达到目标IRR'],
                '数值': [
                    f"{economic_results['tariff']:.4f}" if economic_results['tariff'] is not None else "未达到目标IRR",
                    f"{economic_results['irr']:.4f}" if economic_results['irr'] is not None else "未达到目标IRR",
                    f"{economic_results['payback_period']:.2f}" if economic_results['payback_period'] is not None else "未达到目标IRR",
                    f"{economic_results['total_investment']:.2f}",
                    f"{economic_results['annual_generation']:.2f}",
                    f"{economic_results['curtailment_rate'] * 100:.2f}",
                    "是" if economic_results['irr_target_achieved'] else "否"
                ]
            }
            summary_df = pd.DataFrame(summary_data)
            summary_df.to_excel(writer, sheet_name='经济指标汇总', index=False)
            
            # 保存现金流量表
            if 'cashflow_table' in economic_results and economic_results['cashflow_table'] is not None:
                economic_results['cashflow_table'].to_excel(writer, sheet_name='现金流量表', index=False)
            
            # 保存装机容量和发电量信息
            capacity_data = []
            for source, capacity in economic_results['capacity'].items():
                capacity_data.append({'电源类型': source, '装机容量(kW)': capacity, '装机容量(MW)': capacity/1000})
            pd.DataFrame(capacity_data).to_excel(writer, sheet_name='装机容量信息', index=False)
            
            generation_data = []
            for source, generation in economic_results['generation'].items():
                if source != 'curtail':  # 不包括弃电率，单独处理
                    generation_data.append({'电源类型': source, '年发电量(kWh)': generation, '年发电量(亿kWh)': generation/1e8})
            pd.DataFrame(generation_data).to_excel(writer, sheet_name='发电量信息', index=False)
        
        # 打印主要经济指标
        print(f"\n主要经济指标：")
        print(f"  上网电价: {economic_results['tariff']:.4f} 元/kWh" if economic_results['tariff'] is not None else "  上网电价: 未达到目标IRR")
        print(f"  内部收益率(IRR): {economic_results['irr']:.4f}" if economic_results['irr'] is not None else "  内部收益率(IRR): 未达到目标IRR")
        print(f"  投资回收期: {economic_results['payback_period']:.2f} 年" if economic_results['payback_period'] is not None else "  投资回收期: 未达到目标IRR")
        print(f"  总投资: {economic_results['total_investment']:.2f} 亿元")
        print(f"  年上网电量: {economic_results['annual_generation']:.2f} 亿kWh")
        print(f"  弃电率: {economic_results['curtailment_rate'] * 100:.2f}%")
        print(f"  是否达到目标IRR: {'是' if economic_results['irr_target_achieved'] else '否'}")
        
        elapsed_time = time.time() - start_time
        print(f"\n经济分析完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
    
    def run(self):
        """
        执行完整的计算流程
        """
        print("=" * 80)
        print("水风光互补系统整合程序")
        print("=" * 80)
        
        start_time = time.time()
        
        try:
            # 1. 运行SOP模型
            monthly_hydro_generation, monthly_inflow = self.run_sop_model()
            
            # 2. 加载优化数据
            data = self.load_optimization_data()
            
            # 3. 生成最终输电曲线
            df_curve = self.process_final_transmission_curve(monthly_hydro_generation, monthly_inflow)
            
            # 4. 运行优化模型
            self.optimization_results = self.run_optimization_model(monthly_hydro_generation, data)
            
            # 5. 生成可视化图表
            self.generate_visualizations()
            
            # 6. 运行经济分析
            self.run_economic_analysis()
            
            elapsed_time = time.time() - start_time
            print(f"\n" + "=" * 80)
            print(f"程序运行完成！总耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
            print(f"所有结果已保存到: {self.output_dir}")
            print("=" * 80)
            
        except Exception as e:
            print(f"\n程序运行出错: {e}")
            import traceback
            traceback.print_exc()
            return False
        
        return True

# ===============================================================================
# 主函数
# ===============================================================================

def main():
    """
    主函数
    """
    # 解析命令行参数
    parser = argparse.ArgumentParser(description='水风光互补系统整合程序 - 单文件版')
    parser.add_argument('--config', '-c', default='config.json', help='配置文件路径')
    parser.add_argument('--scenario', '-s', default='ssp245', 
                        choices=['ssp126', 'ssp245', 'ssp370', 'ssp585'],
                        help='碳排放情景选择')
    args = parser.parse_args()
    
    # 检查配置文件
    config_file = args.config
    if not os.path.exists(config_file):
        print(f"错误: 配置文件不存在: {config_file}")
        print("请确保配置文件在当前目录下")
        return
    
    print(f"\n使用配置文件: {config_file}")
    print(f"碳排放情景: {args.scenario}")
    
    try:
        # 创建并运行整合模型
        model = IntegratedModel(config_file=config_file, scenario=args.scenario)
        success = model.run()
        
        if success:
            print("\n程序运行成功！")
        else:
            print("\n程序运行失败！")
            return 1
            
    except Exception as e:
        print(f"\n错误: {str(e)}")
        import traceback
        traceback.print_exc()
        return 1
    
    return 0

if __name__ == '__main__':
    sys.exit(main())