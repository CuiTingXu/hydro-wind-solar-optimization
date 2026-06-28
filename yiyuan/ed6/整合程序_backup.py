"""
水风光互补系统整合程序 - 整合版本
整合SOP模型和优化模型,实现完整计算流程
所有代码整合到一个文件中,无需其他代码文件即可运行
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
from typing import Dict, List, Tuple, Optional
import copy
import multiprocessing
from concurrent.futures import ProcessPoolExecutor, as_completed
import traceback
import re

warnings.filterwarnings('ignore')

# ============================================================================
# SOP计算模块 - 01_SOP计算
# ============================================================================

def chazhi1(x, y, x0):
    """
    线性插值函数
    
    参数:
        x: 已知x值数组
        y: 已知y值数组
        x0: 待插值的x值(可以是标量或数组)
    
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


def cal_storage(z1, z2, zv, zq):
    """
    计算给定水位区间内的发电量
    
    参数:
        z1: 时段初水位
        z2: 时段末水位
        zv: 水位-库容曲线 [水位, 库容]
        zq: 尾水位-泄流曲线 [泄流, 尾水位]
    
    返回:
        Nt: 总出力(只计算N1,单位:万kW)
        q_ele: 发电流量
        q_dis: 弃水流量
        h_ele: 发电水头
    """
    K1 = 8.5
    
    V1 = chazhi1(zv[:, 0], zv[:, 1], z1)
    V2 = chazhi1(zv[:, 0], zv[:, 1], z2)
    V = (V1 + V2) / 2
    
    V_change = abs(V2 - V1)
    flow = V_change * 1e8 / (30.4 * 24 * 3600)
    
    q_dis = 0
    q = flow
    q_ele = q
    
    h_ele1 = chazhi1(zv[:, 1], zv[:, 0], V) - chazhi1(zq[:, 1], zq[:, 0], q)
    
    if h_ele1 < 0:
        h_ele1 = max(0, chazhi1(zv[:, 1], zv[:, 0], V) - chazhi1(zq[:, 1], zq[:, 0], 0))
    
    Nt1 = K1 * q_ele * h_ele1 / 1e4
    
    if Nt1 < 0:
        Nt1 = 0
        q_ele = 0
        q_dis = q
    elif Nt1 >= 260.0:
        Nt1 = 260.0
        if h_ele1 > 0:
            q_ele = Nt1 * 1e4 / (K1 * h_ele1)
            q_dis = q - q_ele
        else:
            q_ele = 0
            q_dis = q
    
    Nt = Nt1
    
    return Nt, q_ele, q_dis, h_ele1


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
    K1 = 8.5
    
    V = (V1 + V2) / 2
    
    q_dis = 0
    q = flow - (V2 - V1) * 1e8 / (30.4 * 24 * 3600)
    
    if q < 0:
        q = 0
    
    q_ele = q
    
    h_ele1 = chazhi1(zv[:, 1], zv[:, 0], V) - chazhi1(zq[:, 1], zq[:, 0], q)
    
    if h_ele1 < 0:
        h_ele1 = max(0, chazhi1(zv[:, 1], zv[:, 0], V) - chazhi1(zq[:, 1], zq[:, 0], 0))
    
    Nt1 = K1 * q_ele * h_ele1 / 1e4
    
    if Nt1 < 0:
        Nt1 = 0
        q_ele = 0
        q_dis = q
    elif Nt1 >= 260.0:
        Nt1 = 260.0
        if h_ele1 > 0:
            q_ele = Nt1 * 1e4 / (K1 * h_ele1)
            q_dis = q - q_ele
        else:
            q_ele = 0
            q_dis = q
    
    return q_ele, q_dis


def Power2Water(ZV, ZQ, Vstr, I, P, V_lower, V_upper):
    """
    根据目标功率计算发电流量和弃水流量
    
    参数:
        ZV: 水位-库容曲线 [水位, 库容]
        ZQ: 尾水位-泄流曲线 [泄流, 尾水位]
        Vstr: 初始库容
        I: 来流量
        P: 目标功率 (万kW)
        V_lower: 最小库容 (亿m³)
        V_upper: 最大库容 (亿m³)
    
    返回:
        q_ele: 发电流量
        q_dis: 弃水流量
    """
    K1 = 8.5
    qmin = 113.4
    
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
        
        Z_upper = chazhi1(ZV[:, 1], ZV[:, 0], 0.5 * (Vstr + Vend))
        Z_lower = chazhi1(ZQ[:, 1], ZQ[:, 0], q)
        h = Z_upper - Z_lower
        q_ele = q - q_dis
        if q_ele < 0:
            q_ele = 0
        
        N1 = K1 * q_ele * h / 1e4
        if N1 > 260.0:
            N1 = 260.0
        
        N = N1
        accuracy = abs(P - N)
        
        if N > P:
            q_ele = P * 1e4 / (K1 * h)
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
        
        delta = P - N
        step = (10000 / (K1 * h)) * delta
        if q + step < 0:
            q_ele = 0
            q_dis = q
            break
        
        q = q + step
    
    return q_ele, q_dis


# SOP全局参数(将在IntegratedModel中动态设置)
SOP_DATA_FILES = {
    'inflow': 'inflow.txt',
    'lgZV': 'lgZV.txt',
    'lgZQ': 'lgZQ.txt'
}

SOP_OUTPUT_FILE = 'SOP_Results.xlsx'

SOP_Z_dead = 2950
SOP_Z_normal = 2990
SOP_Z_control = 2990
SOP_Zstr = 2975

SOP_Zdead_storage = 2950
SOP_Znormal_storage = 2990
SOP_accuracy_storage = 0.1

SOP_K1 = 8.5
SOP_qmin = 113.4
SOP_qmax = 6000
SOP_Nfirm1 = 41.28
SOP_Nmax1 = 260.0

SOP_V_lower = 26.38
SOP_V_upper = 44.74


def calculate_available_storage(sop_config):
    """
    计算水库蓄能曲线并保存系数
    
    参数:
        sop_config: SOP配置字典
    
    返回:
        coe_StorageEnergy: 蓄能曲线拟合系数
        storage_results: 蓄能曲线计算结果
    """
    print("=" * 60)
    print("步骤1: 计算水库蓄能曲线")
    print("=" * 60)
    
    Zdead_storage = sop_config['water_level_params']['Z_dead']
    Znormal_storage = sop_config['water_level_params']['Z_normal']
    accuracy_storage = sop_config['storage_params']['accuracy_storage']
    
    IntervalNum = int((Znormal_storage - Zdead_storage) / accuracy_storage)
    
    zv = np.loadtxt(SOP_DATA_FILES['lgZV'])
    zq = np.loadtxt(SOP_DATA_FILES['lgZQ'])
    
    results = np.zeros((IntervalNum, 8))
    E1 = 0
    
    for ii in range(IntervalNum):
        z1 = Zdead_storage + accuracy_storage * ii
        z2 = Zdead_storage + accuracy_storage * (ii + 1)
        Nt, q_ele, q_dis, h_ele = cal_storage(z1, z2, zv, zq)
        
        E2 = Nt * 1e4 * 30.4 * 24 / 1e8 + E1
        results[ii, 0] = Nt
        results[ii, 1] = Nt * 1e4 * 30.4 * 24 / 1e8
        results[ii, 2] = E2
        results[ii, 3] = z2
        results[ii, 4] = chazhi1(zv[:, 0], zv[:, 1], z2)
        results[ii, 5] = q_ele
        results[ii, 6] = q_dis
        results[ii, 7] = h_ele
        E1 = E2
    
    para = np.polyfit(results[:, 4], results[:, 2], 2)
    coe_StorageEnergy = para
    
    if np.allclose(coe_StorageEnergy, 0, atol=1e-10):
        print(f"警告: 拟合系数全为0,这可能表示蓄能曲线计算有问题")
        print(f"   检查计算出的出力是否全为0或负数")
        print(f"   出力范围: {results[:, 0].min():.2f} - {results[:, 0].max():.2f} 万kW")
        print(f"   累计发电量范围: {results[:, 2].min():.2f} - {results[:, 2].max():.2f} 亿kWh")
    
    print(f"拟合系数: {coe_StorageEnergy}")
    print("蓄能曲线计算完成!\n")
    
    return coe_StorageEnergy, results


def calculate_sop(coe_StorageEnergy, sop_config):
    """
    标准简化运行策略SOP计算
    
    参数:
        coe_StorageEnergy: 蓄能曲线拟合系数
        sop_config: SOP配置字典
    
    返回:
        sop_results: SOP计算结果
        water_discard: 弃水量
        water_hp: 发电水量
        f_1: 水电站总发电量
        m: 年数
        n: 月数
    """
    print("=" * 60)
    print("步骤2: 计算SOP运行策略")
    print("=" * 60)
    
    inflow = np.loadtxt(SOP_DATA_FILES['inflow'])
    lgZV = np.loadtxt(SOP_DATA_FILES['lgZV'])
    lgZQ = np.loadtxt(SOP_DATA_FILES['lgZQ'])
    
    if inflow.ndim == 1:
        inflow = inflow.reshape(1, -1)
        m, n = inflow.shape
    else:
        m, n = inflow.shape
    
    inflow_series = inflow.T.reshape(m * n, 1).flatten()
    steps = m * n
    
    V_dead = chazhi1(lgZV[:, 0], lgZV[:, 1], SOP_Z_dead)
    
    Lb = SOP_Z_dead * np.ones(steps + 1)
    Ub = SOP_Z_normal * np.ones(steps + 1)
    
    for num in range(1, m + 1):
        start_idx = 12 * num - 7
        end_idx = 12 * num - 1
        if start_idx < len(Ub) and end_idx < len(Ub):
            Ub[start_idx:end_idx + 1] = SOP_Z_control
    
    Vnormal = chazhi1(lgZV[:, 0], lgZV[:, 1], SOP_Z_normal)
    
    Nfirm = SOP_Nfirm1
    
    Limit1 = Nfirm * np.ones(steps)
    
    if coe_StorageEnergy.ndim == 1:
        coeff = coe_StorageEnergy
    else:
        coeff = coe_StorageEnergy[0, :] if coe_StorageEnergy.shape[0] > 0 else coe_StorageEnergy.flatten()
    
    Nnormal = np.polyval(coeff, Vnormal) * 1e5 / (30.4 * 24) / 10
    if Nnormal > SOP_Nmax1:
        Nnormal = SOP_Nmax1
    Limit2 = (Nnormal + Nfirm) * np.ones(steps)
    
    results = np.zeros((m * n, 6))
    q = np.zeros(m * n)
    P = np.zeros(m * n)
    position = np.zeros(m * n)
    
    V1 = chazhi1(lgZV[:, 0], lgZV[:, 1], SOP_Zstr)
    
    for ii in range(steps):
        Nhp1 = np.polyval(coeff, V1 + inflow_series[ii] * 3600 * 24 * 30.4 / 1e8) * 1e5 / (30.4 * 24) / 10
        if Nhp1 > SOP_Nmax1:
            Nhp1 = SOP_Nmax1
        
        Nhp = Nhp1
        Nsum = Nhp
        
        if Nsum <= Limit1[ii]:
            position[ii] = 1
            V2 = V_dead
            q_ele, q_dis = cal_output_SOP(lgZV, lgZQ, V1, inflow_series[ii], V2)
        elif Limit1[ii] < Nsum <= Limit2[ii]:
            position[ii] = 2
            P[ii] = Nfirm
            q_ele, q_dis = Power2Water(lgZV, lgZQ, V1, inflow_series[ii], P[ii], SOP_V_lower, SOP_V_upper)
        elif Nsum > Limit2[ii]:
            position[ii] = 3
            V2 = Vnormal
            q_ele, q_dis = cal_output_SOP(lgZV, lgZQ, V1, inflow_series[ii], V2)
        
        q = q_ele + q_dis
        V2 = V1 + (inflow_series[ii] - q_ele - q_dis) * 3600 * 24 * 30.4 / 1e8
        Z_upper = chazhi1(lgZV[:, 1], lgZV[:, 0], 0.5 * (V2 + V1))
        Z_lower = chazhi1(lgZQ[:, 1], ZQ[:, 0], q)
        h_ele = Z_upper - Z_lower
        
        if q_ele < 0:
            q_ele = 0
        if h_ele < 0:
            h_ele = max(0, chazhi1(lgZV[:, 1], lgZV[:, 0], 0.5 * (V2 + V1)) - chazhi1(lgZQ[:, 1], ZQ[:, 0], 0))
        
        P1 = SOP_K1 * q_ele * h_ele / 1e4
        
        if P1 < 0:
            P1 = 0
            q_ele = 0
            q_dis = q
        
        if P1 >= SOP_Nmax1:
            P1 = SOP_Nmax1
            if h_ele > 0:
                q_ele = P1 * 1e4 / (SOP_K1 * h_ele)
                q_dis = q - q_ele
            else:
                q_ele = 0
                q_dis = q
        
        results[ii, 0] = inflow_series[ii]
        results[ii, 1] = q_ele
        results[ii, 2] = q_dis
        results[ii, 3] = h_ele
        results[ii, 4] = P1
        results[ii, 5] = chazhi1(lgZV[:, 1], lgZV[:, 0], V2)
        
        V1 = V2
    
    water_discard = np.mean(results[:, 2]) * 30.4 * 24 * 3600 / 1e8
    water_hp = np.mean(results[:, 1]) * 30.4 * 24 * 3600 / 1e8
    f_1 = np.mean(results[:, 4]) * 1e4 * 12 * 30.4 * 24 / 1e8
    
    print("计算完成!")
    print(f"弃水量: {water_discard:.2f} 亿m³")
    print(f"发电水量: {water_hp:.2f} 亿m³")
    print(f"水电站总发电量: {f_1:.2f} 亿kWh\n")
    
    return results, water_discard, water_hp, f_1, m, n


# ============================================================================
# 输电曲线确定模块 - 02_输电曲线确定/utils
# ============================================================================

def peak_valley_to_allocation_coefficient(peak_valley_curve: np.ndarray) -> np.ndarray:
    """将峰谷比曲线转换为能量分配系数"""
    curve_sum = np.sum(peak_valley_curve)
    if curve_sum <= 0:
        return np.ones_like(peak_valley_curve) / len(peak_valley_curve)
    return peak_valley_curve / curve_sum


def allocation_coefficient_to_peak_valley(allocation_coefficient: np.ndarray, 
                                         normalize: bool = True) -> np.ndarray:
    """将能量分配系数转换为峰谷比曲线"""
    peak_valley_curve = allocation_coefficient * len(allocation_coefficient)
    
    if normalize:
        curve_mean = np.mean(peak_valley_curve)
        if curve_mean > 0:
            peak_valley_curve = peak_valley_curve / curve_mean
        else:
            peak_valley_curve = np.ones_like(peak_valley_curve)
    
    return peak_valley_curve


class SeasonalPowerGeneration:
    """季节发电量计算类"""
    
    SEASON_MONTHS = {
        'spring': [2, 3, 4],
        'summer': [5, 6, 7],
        'autumn': [8, 9, 10],
        'winter': [11, 0, 1]
    }
    
    MONTHLY_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    
    @staticmethod
    def calculate_seasonal_hydro_generation(
        monthly_hydro_generation: np.ndarray,
        season_type: str = 'summer_winter'
    ) -> Dict[str, float]:
        if len(monthly_hydro_generation) != 12:
            raise ValueError(f"水电发电量必须为12个月,实际为{len(monthly_hydro_generation)}个月")
        
        if season_type == 'summer_winter':
            summer_months = [5, 6, 7]
            winter_months = [11, 0, 1, 2, 3, 4, 8, 9, 10]
            
            summer_total = 0
            summer_days = 0
            winter_total = 0
            winter_days = 0
            
            for month in range(12):
                month_generation = monthly_hydro_generation[month]
                month_days = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                
                if month in summer_months:
                    summer_total += month_generation
                    summer_days += month_days
                else:
                    winter_total += month_generation
                    winter_days += month_days
            
            result = {
                'summer': summer_total / summer_days if summer_days > 0 else 0,
                'winter': winter_total / winter_days if winter_days > 0 else 0
            }
        else:
            result = {}
            for season, months in SeasonalPowerGeneration.SEASON_MONTHS.items():
                season_total = 0
                season_days = 0
                for month in months:
                    season_total += monthly_hydro_generation[month]
                    season_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
                result[season] = season_total / season_days if season_days > 0 else 0
        
        return result
    
    @staticmethod
    def calculate_seasonal_renewable_generation(
        hourly_wind_power: np.ndarray,
        hourly_solar_power: np.ndarray,
        season_type: str = 'summer_winter'
    ) -> Dict[str, Dict[str, float]]:
        if len(hourly_wind_power) != 8760:
            raise ValueError(f"风电出力必须为8760小时,实际为{len(hourly_wind_power)}小时")
        if len(hourly_solar_power) != 8760:
            raise ValueError(f"光伏出力必须为8760小时,实际为{len(hourly_solar_power)}小时")
        
        monthly_hours = [d * 24 for d in SeasonalPowerGeneration.MONTHLY_DAYS]
        
        if season_type == 'summer_winter':
            summer_months = [5, 6, 7]
            winter_months = [11, 0, 1, 2, 3, 4, 8, 9, 10]
            
            summer_wind_total = 0
            summer_solar_total = 0
            summer_days = 0
            winter_wind_total = 0
            winter_solar_total = 0
            winter_days = 0
            
            hour_idx = 0
            for month in range(12):
                month_hours = monthly_hours[month]
                month_end = min(hour_idx + month_hours, 8760)
                
                month_wind = hourly_wind_power[hour_idx:month_end]
                month_solar = hourly_solar_power[hour_idx:month_end]
                
                month_wind_total = np.sum(month_wind)
                month_solar_total = np.sum(month_solar)
                
                if month in summer_months:
                    summer_wind_total += month_wind_total
                    summer_solar_total += month_solar_total
                    summer_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
                else:
                    winter_wind_total += month_wind_total
                    winter_solar_total += month_solar_total
                    winter_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
                
                hour_idx += month_hours
            
            result = {
                'summer': {
                    'wind': summer_wind_total / summer_days if summer_days > 0 else 0,
                    'solar': summer_solar_total / summer_days if summer_days > 0 else 0
                },
                'winter': {
                    'wind': winter_wind_total / winter_days if winter_days > 0 else 0,
                    'solar': winter_solar_total / winter_days if winter_days > 0 else 0
                }
            }
        else:
            result = {}
            for season, months in SeasonalPowerGeneration.SEASON_MONTHS.items():
                season_wind_total = 0
                season_solar_total = 0
                season_days = 0
                
                hour_idx = 0
                for month in range(12):
                    month_hours = monthly_hours[month]
                    month_days_count = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                    month_end = min(hour_idx + month_hours, 8760)
                    
                    if month in months:
                        month_wind = hourly_wind_power[hour_idx:month_end]
                        month_solar = hourly_solar_power[hour_idx:month_end]
                        
                        season_wind_total += np.sum(month_wind)
                        season_solar_total += np.sum(month_solar)
                        season_days += month_days_count
                    
                    hour_idx += month_hours
                
                result[season] = {
                    'wind': season_wind_total / season_days if season_days > 0 else 0,
                    'solar': season_solar_total / season_days if season_days > 0 else 0
                }
        
        return result
    
    @staticmethod
    def calculate_thermal_daily_generation(
        thermal_installed_capacity: float,
        utilization_rate: float = 0.32
    ) -> float:
        daily_generation = thermal_installed_capacity * utilization_rate * 24
        return daily_generation
    
    @staticmethod
    def calculate_seasonal_csp_generation(
        hourly_csp_power: np.ndarray,
        season_type: str = 'summer_winter'
    ) -> Dict[str, float]:
        if len(hourly_csp_power) != 8760:
            raise ValueError(f"光热出力必须为8760小时,实际为{len(hourly_csp_power)}小时")
        
        if season_type == 'summer_winter':
            summer_months = [5, 6, 7]
            winter_months = [11, 0, 1, 2, 3, 4, 8, 9, 10]
            
            monthly_generation = np.zeros(12)
            for month in range(12):
                month_days = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                month_hours = month_days * 24
                monthly_generation[month] = np.sum(hourly_csp_power[hour_idx:hour_idx + month_hours])
                hour_idx += month_hours
            
            summer_total = 0
            summer_days = 0
            winter_total = 0
            winter_days = 0
            
            for month in range(12):
                if month in summer_months:
                    summer_total += monthly_generation[month]
                    summer_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
                else:
                    winter_total += monthly_generation[month]
                    winter_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
            
            result = {
                'summer': summer_total / summer_days if summer_days > 0 else 0,
                'winter': winter_total / winter_days if winter_days > 0 else 0
            }
        else:
            result = {}
            hour_idx = 0
            monthly_generation = np.zeros(12)
            for month in range(12):
                month_days = SeasonalPowerGeneration.MONTHLY_DAYS[month]
                month_hours = month_days * 24
                monthly_generation[month] = np.sum(hourly_csp_power[hour_idx:hour_idx + month_hours])
                hour_idx += month_hours
            
            for season, months in SeasonalPowerGeneration.SEASON_MONTHS.items():
                season_total = 0
                season_days = 0
                for month in months:
                    season_total += monthly_generation[month]
                    season_days += SeasonalPowerGeneration.MONTHLY_DAYS[month]
                result[season] = season_total / season_days if season_days > 0 else 0
        
        return result
    
    @staticmethod
    def process_all_sources(
        monthly_hydro_generation: np.ndarray,
        hourly_wind_power: np.ndarray,
        hourly_solar_power: np.ndarray,
        thermal_installed_capacity: float,
        power_sources_config: Dict,
        season_type: str = 'summer_winter',
        thermal_utilization_rate: float = 0.32,
        hourly_csp_power: Optional[np.ndarray] = None,
        hourly_gas_power: Optional[np.ndarray] = None
    ) -> Dict:
        result = {}
        seasons = ['summer', 'winter'] if season_type == 'summer_winter' else ['spring', 'summer', 'autumn', 'winter']
        
        hydro_enabled = power_sources_config.get('hydro', {}).get('enabled', False)
        if hydro_enabled:
            seasonal_hydro = SeasonalPowerGeneration.calculate_seasonal_hydro_generation(
                monthly_hydro_generation, season_type
            )
        else:
            seasonal_hydro = {season: 0.0 for season in seasons}
        
        wind_enabled = power_sources_config.get('wind', {}).get('enabled', False)
        solar_enabled = power_sources_config.get('solar', {}).get('enabled', False)
        
        if wind_enabled or solar_enabled:
            seasonal_renewable = SeasonalPowerGeneration.calculate_seasonal_renewable_generation(
                hourly_wind_power, hourly_solar_power, season_type
            )
        else:
            seasonal_renewable = {}
            for season in seasons:
                seasonal_renewable[season] = {'wind': 0.0, 'solar': 0.0}
        
        csp_enabled = power_sources_config.get('csp', {}).get('enabled', False)
        if csp_enabled and hourly_csp_power is not None:
            seasonal_csp = SeasonalPowerGeneration.calculate_seasonal_csp_generation(
                hourly_csp_power, season_type
            )
        else:
            seasonal_csp = {season: 0.0 for season in seasons}
        
        thermal_enabled = power_sources_config.get('thermal', {}).get('enabled', False)
        if thermal_enabled:
            thermal_daily = SeasonalPowerGeneration.calculate_thermal_daily_generation(
                thermal_installed_capacity, thermal_utilization_rate
            )
        else:
            thermal_daily = 0.0
        
        gas_enabled = power_sources_config.get('gas', {}).get('enabled', False)
        if gas_enabled and hourly_gas_power is not None:
            seasonal_gas = SeasonalPowerGeneration.calculate_seasonal_csp_generation(
                hourly_gas_power, season_type
            )
        else:
            seasonal_gas = {season: 0.0 for season in seasons}
        
        for season in seasons:
            result[season] = {
                'hydro': seasonal_hydro.get(season, 0.0) if hydro_enabled else 0.0,
                'wind': seasonal_renewable.get(season, {}).get('wind', 0.0) if wind_enabled else 0.0,
                'solar': seasonal_renewable.get(season, {}).get('solar', 0.0) if solar_enabled else 0.0,
                'csp': seasonal_csp.get(season, 0.0) if csp_enabled else 0.0,
                'thermal': thermal_daily if thermal_enabled else 0.0,
                'gas': seasonal_gas.get(season, 0.0) if gas_enabled else 0.0
            }
        
        return result
    
    @staticmethod
    def save_to_excel(
        result: Dict,
        output_file: str,
        season_type: str = 'summer_winter'
    ):
        seasons = ['summer', 'winter'] if season_type == 'summer_winter' else ['spring', 'summer', 'autumn', 'winter']
        season_names = {
            'spring': '春季',
            'summer': '夏季',
            'autumn': '秋季',
            'winter': '冬季'
        }
        
        data = {
            '季节': [season_names.get(s, s) for s in seasons],
            '水电平均每日发电量(万kWH/天)': [result[s].get('hydro', 0.0) for s in seasons],
            '风电平均每日发电量(万kWH/天)': [result[s].get('wind', 0.0) for s in seasons],
            '光伏平均每日发电量(万kWH/天)': [result[s].get('solar', 0.0) for s in seasons],
            '光热平均每日发电量(万kWH/天)': [result[s].get('csp', 0.0) for s in seasons],
            '火电每日发电量(万kWH/天)': [result[s].get('thermal', 0.0) for s in seasons],
            '气电每日发电量(万kWH/天)': [result[s].get('gas', 0.0) for s in seasons]
        }
        
        data['每日总发电量(万kWH/天)'] = [
            data['水电平均每日发电量(万kWH/天)'][i] +
            data['风电平均每日发电量(万kWH/天)'][i] +
            data['光伏平均每日发电量(万kWH/天)'][i] +
            data['光热平均每日发电量(万kWH/天)'][i] +
            data['火电每日发电量(万kWH/天)'][i] +
            data['气电每日发电量(万kWH/天)'][i]
            for i in range(len(seasons))
        ]
        
        data['清洁能源总出力(万kWH/天)'] = [
            data['水电平均每日发电量(万kWH/天)'][i] +
            data['风电平均每日发电量(万kWH/天)'][i] +
            data['光伏平均每日发电量(万kWH/天)'][i]
            for i in range(len(seasons))
        ]
        
        df = pd.DataFrame(data)
        
        os.makedirs(os.path.dirname(output_file) if os.path.dirname(output_file) else '.', exist_ok=True)
        
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='季节发电量')
            
            if '_clean_energy_high_seasons' in result:
                clean_energy_seasons = result['_clean_energy_high_seasons']
                season_names = {
                    'spring': '春季',
                    'summer': '夏季',
                    'autumn': '秋季',
                    'winter': '冬季'
                }
                clean_energy_df = pd.DataFrame({
                    '清洁能源出力高的季节': [season_names.get(s, s) for s in clean_energy_seasons]
                })
                clean_energy_df.to_excel(writer, index=False, sheet_name='清洁能源识别')
        
        print(f"\n结果已保存到: {output_file}")
        print("\n各季节平均每日发电量:")
        print(df.to_string(index=False))


# ============================================================================
# 模拟运行模块 - 03_模拟运行
# ============================================================================

from scipy.optimize import linprog
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS']
plt.rcParams['axes.unicode_minus'] = False

# 全局变量存储 Nmax1 值（用于跨模块访问）
_global_Nmax1 = None

def _get_Nmax1():
    """
    获取 Nmax1 值（水电装机容量，单位：万kW）
    优先级：
    1. 全局变量 _global_Nmax1（由 MultiSourceOptimization 类设置）
    2. 默认值 260.0
    """
    global _global_Nmax1
    
    # 优先使用全局变量（由优化模型设置）
    if _global_Nmax1 is not None:
        return _global_Nmax1
    
    # 如果所有方法都失败，返回默认值
    return 260.0

def _set_Nmax1(value):
    """
    设置全局 Nmax1 值（由 MultiSourceOptimization 类调用）
    """
    global _global_Nmax1
    _global_Nmax1 = value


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
        
        # 时间参数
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
        
        # 电源上网优先级
        if dispatch_priority is None:
            default_priority = ['wind', 'solar', 'csp', 'hydro', 'battery', 'pumped_storage', 'gas', 'thermal']
            dispatch_priority = [s for s in default_priority if s in self.enabled_sources]
        else:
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
            if 'installed_capacity' in reservoir_params:
                installed_capacity = reservoir_params['installed_capacity']
                _set_Nmax1(installed_capacity)
                print(f"[优化模型] 从 reservoir_params 获取水电装机容量: {installed_capacity:.2f} 万kW")
        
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
            expanded_curve = np.zeros(self.hours_per_year)
            monthly_hours = self._get_monthly_hours()
            
            hour_idx = 0
            for month in range(12):
                month_hours = monthly_hours[month]
                month_end = min(hour_idx + month_hours, self.hours_per_year)
                
                if month in [2, 3, 4]:
                    curve = self.seasonal_curves['winter']
                elif month in [5, 6, 7]:
                    curve = self.seasonal_curves['summer']
                elif month in [8, 9, 10]:
                    curve = self.seasonal_curves['summer']
                else:
                    curve = self.seasonal_curves['winter']
                
                days_in_month = month_hours // 24
                remaining_hours = month_hours % 24
                
                for day in range(days_in_month):
                    start_hour = hour_idx + day * 24
                    end_hour = start_hour + 24
                    if end_hour <= self.hours_per_year:
                        expanded_curve[start_hour:end_hour] = curve
                
                if remaining_hours > 0:
                    start_hour = hour_idx + days_in_month * 24
                    end_hour = min(start_hour + remaining_hours, self.hours_per_year)
                    expanded_curve[start_hour:end_hour] = curve[:end_hour - start_hour]
                
                hour_idx += month_hours
            
            return expanded_curve
        else:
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
        expanded_curve = self._expand_typical_day_curve()
        monthly_hours = self._get_monthly_hours()
        
        # 计算火电固定出力（作为基荷电源）
        thermal_fixed_output = 0
        if 'thermal' in self.enabled_sources:
            thermal_config = self.power_sources_config.get('thermal', {})
            thermal_power = thermal_config.get('installed_capacity', 0)
            thermal_regulation_factor = thermal_config.get('regulation_factor', 0.4)
            thermal_fixed_output = thermal_power * thermal_regulation_factor
            print(f"[火电基荷] 装机容量: {thermal_power:.2f} 万kW, 出力系数: {thermal_regulation_factor:.2f}, 固定出力: {thermal_fixed_output:.2f} 万kW (全年不变)")
        
        # 计算可再生能源出力（按dispatch_priority优先级顺序计算实际上网量）
        renewable_sources = ['wind', 'solar', 'csp']
        renewable_sources_in_priority = [s for s in self.dispatch_priority if s in renewable_sources]
        remaining_renewable = [s for s in renewable_sources if s not in renewable_sources_in_priority]
        renewable_sources_ordered = renewable_sources_in_priority + remaining_renewable
        
        renewable_online = np.zeros(n_vars)
        remaining_demand_for_renewable = expanded_curve.copy()
        renewable_power_map = {}
        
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
        
        renewable_power = renewable_online
        
        # 通道需求 = 最终输电曲线
        channel_demand_hourly = expanded_curve.copy()
        
        # 验证通道需求 >= 火电固定出力（如果启用了火电）
        if 'thermal' in self.enabled_sources and thermal_fixed_output > 0:
            min_channel_demand = np.min(channel_demand_hourly)
            if min_channel_demand < thermal_fixed_output - 1e-6:
                adjustment = thermal_fixed_output - min_channel_demand
                channel_demand_hourly = channel_demand_hourly + adjustment
                print(f"警告：通道需求最小值({min_channel_demand:.2f} 万kW)小于火电固定出力({thermal_fixed_output:.2f} 万kW)，已调整通道需求。")
        
        # 计算水电需求约束
        if 'hydro' in self.enabled_sources:
            required_hydro_hourly = np.maximum(0, channel_demand_hourly - renewable_power - thermal_fixed_output)
            required_hydro_hourly = np.minimum(required_hydro_hourly, max_hydro)
        else:
            required_hydro_hourly = np.zeros(n_vars)
        
        # 按月份调整水电需求，确保不超过月发电量约束
        if 'hydro' in self.enabled_sources and self.monthly_hydro_generation is not None:
            hour_idx = 0
            for month in range(12):
                month_hours = monthly_hours[month]
                month_start = hour_idx
                month_end = min(hour_idx + month_hours, n_vars)
                month_total_allowed = self.monthly_hydro_generation[month]
                month_total_required = np.sum(required_hydro_hourly[month_start:month_end])
                
                if month_total_required > month_total_allowed + 1e-6:
                    scale_factor = month_total_allowed / month_total_required
                    required_hydro_hourly[month_start:month_end] *= scale_factor
                
                hour_idx += month_hours
                if hour_idx >= n_vars:
                    break
        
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
            
        A_eq = np.array(A_eq)
        b_eq = np.array(b_eq)
        
        bounds = [(min_hydro, max_hydro)] * n_vars
        
        # 求解线性规划
        try:
            result = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                           bounds=bounds, method=method)
            
            if result.success:
                hydro_power = result.x
                Nmax1 = _get_Nmax1()
                
                hydro_power = np.clip(hydro_power, 0.0, Nmax1)
                
                if np.any(hydro_power < -1e-6):
                    print(f"警告：检测到负的水电出力，已修正为0。最小值: {np.min(result.x):.2f} 万kW")
                if np.any(result.x > Nmax1 + 1e-6):
                    max_original = np.max(result.x)
                    print(f"警告：检测到水电出力超过 Nmax1({Nmax1:.2f} 万kW)，已修正。原始最大值: {max_original:.2f} 万kW，修正后最大值: {np.max(hydro_power):.2f} 万kW")
                
                self.results['hydro'] = hydro_power
                self.channel_demand = channel_demand_hourly
                
                thermal_config = self.power_sources_config.get('thermal', {})
                if 'thermal' in self.enabled_sources:
                    thermal_power = thermal_config.get('installed_capacity', 0)
                    thermal_regulation_factor = thermal_config.get('regulation_factor', 0.4)
                    thermal_fixed_output = thermal_power * thermal_regulation_factor
                else:
                    thermal_fixed_output = 0
                
                if 'thermal' in self.enabled_sources and thermal_fixed_output > 0:
                    min_channel_demand = np.min(self.channel_demand)
                    if min_channel_demand < thermal_fixed_output - 1e-6:
                        adjustment = thermal_fixed_output - min_channel_demand
                        self.channel_demand = self.channel_demand + adjustment
                        print(f"警告：通道需求最小值({min_channel_demand:.2f} 万kW)小于火电固定出力({thermal_fixed_output:.2f} 万kW)，已调整通道需求。")
                
                renewable_sources = ['wind', 'solar', 'csp']
                renewable_sources_in_priority = [s for s in self.dispatch_priority if s in renewable_sources]
                remaining_renewable = [s for s in renewable_sources if s not in renewable_sources_in_priority]
                renewable_sources_ordered = renewable_sources_in_priority + remaining_renewable
                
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
                
                renewable_power = np.zeros(self.hours_per_year)
                if 'wind' in self.results:
                    renewable_power += self.results['wind']
                if 'solar' in self.results:
                    renewable_power += self.results['solar']
                if 'csp' in self.results:
                    renewable_power += self.results['csp']
                
                if 'thermal' in self.enabled_sources:
                    self.results['thermal'] = np.full(self.hours_per_year, thermal_fixed_output)
                    if len(np.unique(self.results['thermal'])) == 1:
                        print(f"[火电基荷验证] 火电出力已设置为全年固定值: {thermal_fixed_output:.2f} 万kW (8760小时)")
                    else:
                        print(f"警告：火电出力不是全年固定值！最小值: {np.min(self.results['thermal']):.2f} 万kW, 最大值: {np.max(self.results['thermal']):.2f} 万kW")
                else:
                    self.results['thermal'] = np.zeros(self.hours_per_year)
                
                remaining_demand = np.maximum(0, channel_demand_hourly - hydro_power - renewable_power - self.results['thermal'])
                
                renewable_power_hourly = np.zeros(self.hours_per_year)
                if 'wind' in self.enabled_sources and self.wind_power is not None:
                    renewable_power_hourly += self.wind_power
                if 'solar' in self.enabled_sources and self.solar_power is not None:
                    renewable_power_hourly += self.solar_power
                if 'csp' in self.enabled_sources and self.csp_power is not None:
                    renewable_power_hourly += self.csp_power
                
                battery_config = self.power_sources_config.get('battery', {})
                battery_capacity = battery_config.get('energy_capacity', 0)
                battery_power = battery_config.get('installed_capacity', 0)
                battery_charge_eff = battery_config.get('charge_efficiency', 0.9)
                battery_discharge_eff = battery_config.get('discharge_efficiency', 0.9)
                initial_soc = battery_config.get('initial_soc', 0.5)
                battery_energy = initial_soc * battery_capacity
                
                pumped_config = self.power_sources_config.get('pumped_storage', {})
                pumped_capacity = pumped_config.get('energy_capacity', 0)
                pumped_power = pumped_config.get('installed_capacity', 0)
                pumped_charge_eff = pumped_config.get('charge_efficiency', 0.75)
                pumped_discharge_eff = pumped_config.get('discharge_efficiency', 0.85)
                initial_soc = pumped_config.get('initial_soc', 0.5)
                pumped_energy = initial_soc * pumped_capacity
                
                gas_config = self.power_sources_config.get('gas', {})
                gas_power = gas_config.get('installed_capacity', 0)
                gas_min_ratio = gas_config.get('min_output_ratio', 0.2)
                gas_ramp_up = gas_config.get('ramp_up_rate', 0.2)
                gas_ramp_down = gas_config.get('ramp_down_rate', 0.2)
                
                if 'battery' in self.enabled_sources:
                    self.results['battery'] = np.zeros(self.hours_per_year)
                    self.results['battery_charge'] = np.zeros(self.hours_per_year)
                if 'pumped_storage' in self.enabled_sources:
                    self.results['pumped_storage'] = np.zeros(self.hours_per_year)
                    self.results['pumped_charge'] = np.zeros(self.hours_per_year)
                if 'gas' in self.enabled_sources:
                    self.results['gas'] = np.zeros(self.hours_per_year)
                
                storage_sources = []
                if 'battery' in self.enabled_sources:
                    storage_sources.append('battery')
                if 'pumped_storage' in self.enabled_sources:
                    storage_sources.append('pumped_storage')
                
                if storage_sources:
                    priority_order = {source: idx for idx, source in enumerate(self.dispatch_priority) if source in storage_sources}
                    storage_sources.sort(key=lambda x: priority_order.get(x, 999))
                
                for hour in range(self.hours_per_year):
                    current_demand = remaining_demand[hour]
                    total_power_hourly = renewable_power_hourly[hour]
                    if 'thermal' in self.enabled_sources:
                        total_power_hourly += self.results['thermal'][hour]
                    if 'hydro' in self.enabled_sources:
                        total_power_hourly += hydro_power[hour]
                    
                    excess_power = max(0, total_power_hourly - channel_demand_hourly[hour])
                    
                    if excess_power > 0:
                        for storage_source in storage_sources:
                            if excess_power <= 0:
                                break
                            
                            if storage_source == 'battery':
                                if battery_energy >= battery_capacity:
                                    if hour < 24 or (hour % 24 >= 9 and hour % 24 <= 23):
                                        if hour % 100 == 0:
                                            print(f"诊断：时段 {hour+1} 有弃电 {excess_power:.2f} 万kW，但储能已满（{battery_energy:.2f}/{battery_capacity:.2f} 万kWh），无法充电")
                                elif battery_energy < battery_capacity:
                                    remaining_capacity = (battery_capacity - battery_energy) / battery_charge_eff
                                    charge_power = min(excess_power, battery_power, remaining_capacity)
                                    battery_energy += charge_power * battery_charge_eff
                                    battery_energy = min(battery_energy, battery_capacity)
                                    self.results['battery_charge'][hour] = charge_power
                                    excess_power -= charge_power
                                    if charge_power < excess_power * 0.1 and hour < 24:
                                        print(f"诊断：时段 {hour+1} 有弃电 {excess_power+charge_power:.2f} 万kW，但只能充电 {charge_power:.2f} 万kW（储能能量：{battery_energy-charge_power*battery_charge_eff:.2f}/{battery_capacity:.2f} 万kWh，剩余容量：{remaining_capacity:.2f} 万kWh）")
                            
                            elif storage_source == 'pumped_storage':
                                if pumped_energy < pumped_capacity:
                                    remaining_capacity = (pumped_capacity - pumped_energy) / pumped_charge_eff
                                    charge_power = min(excess_power, pumped_power, remaining_capacity)
                                    pumped_energy += charge_power * pumped_charge_eff
                                    pumped_energy = min(pumped_energy, pumped_capacity)
                                    self.results['pumped_charge'][hour] = charge_power
                                    excess_power -= charge_power
                    
                    if current_demand > 0:
                        for storage_source in storage_sources:
                            if current_demand <= 0:
                                break
                            
                            if storage_source == 'battery' and battery_energy > 0:
                                available_discharge_power = min(battery_energy, battery_power, current_demand)
                                discharge_power = available_discharge_power
                                battery_energy -= discharge_power / battery_discharge_eff
                                battery_energy = max(battery_energy, 0)
                                self.results['battery'][hour] = discharge_power
                                current_demand -= discharge_power
                            
                            elif storage_source == 'pumped_storage' and pumped_energy > 0:
                                available_discharge_power = min(pumped_energy, pumped_power, current_demand)
                                discharge_power = available_discharge_power
                                pumped_energy -= discharge_power / pumped_discharge_eff
                                pumped_energy = max(pumped_energy, 0)
                                self.results['pumped_storage'][hour] = discharge_power
                                current_demand -= discharge_power
                    
                    if 'gas' in self.enabled_sources:
                        other_power_total = renewable_power_hourly[hour]
                        if 'thermal' in self.enabled_sources:
                            other_power_total += self.results['thermal'][hour]
                        if 'hydro' in self.enabled_sources:
                            other_power_total += hydro_power[hour]
                        if 'battery' in self.enabled_sources:
                            other_power_total += self.results['battery'][hour]
                        if 'pumped_storage' in self.enabled_sources:
                            other_power_total += self.results['pumped_storage'][hour]
                        
                        power_deficit = channel_demand_hourly[hour] - other_power_total
                        
                        if power_deficit > 0:
                            gas_output = min(power_deficit, gas_power)
                        else:
                            gas_output = 0
                        
                        self.results['gas'][hour] = gas_output
                
                print("优化求解成功！")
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
        
        返回:
        - 优化结果字典
        """
        print("使用非水电调度算法...")
        
        if self.channel_demand is not None and len(self.channel_demand) == self.hours_per_year:
            print("  使用已设置的通道需求曲线（可能已抬升）...")
            channel_demand = self.channel_demand.copy()
        else:
            expanded_curve = self._expand_typical_day_curve()
            channel_demand = expanded_curve.copy()
        
        thermal_fixed_output = 0
        if 'thermal' in self.enabled_sources:
            thermal_config = self.power_sources_config.get('thermal', {})
            thermal_power = thermal_config.get('installed_capacity', 0)
            thermal_regulation_factor = thermal_config.get('regulation_factor', 0.4)
            thermal_fixed_output = thermal_power * thermal_regulation_factor
        
        if 'thermal' in self.enabled_sources and thermal_fixed_output > 0:
            min_channel_demand = np.min(channel_demand)
            if min_channel_demand < thermal_fixed_output - 1e-6:
                adjustment = thermal_fixed_output - min_channel_demand
                channel_demand = channel_demand + adjustment
                print(f"警告：通道需求最小值({min_channel_demand:.2f} 万kW)小于火电固定出力({thermal_fixed_output:.2f} 万kW)，已调整通道需求。")
        
        print(f"  通道需求加载完成，范围: {np.min(channel_demand):.2f} - {np.max(channel_demand):.2f} 万kW")
        
        self.channel_demand = channel_demand
        
        results = {}
        
        renewable_sources = ['wind', 'solar', 'csp']
        renewable_sources_in_priority = [s for s in self.dispatch_priority if s in renewable_sources]
        remaining_renewable = [s for s in renewable_sources if s not in renewable_sources_in_priority]
        renewable_sources_ordered = renewable_sources_in_priority + remaining_renewable
        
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
        
        wind_power_actual = np.zeros(self.hours_per_year)
        solar_power_actual = np.zeros(self.hours_per_year)
        if 'wind' in self.enabled_sources and self.wind_power is not None:
            wind_power_actual = self.wind_power.copy()
        if 'solar' in self.enabled_sources and self.solar_power is not None:
            solar_power_actual = self.solar_power.copy()
        
        power_deficit = channel_demand - wind_power_actual - solar_power_actual
        
        thermal_min_output = 0
        if 'thermal' in self.enabled_sources:
            thermal_config = self.power_sources_config.get('thermal', {})
            thermal_power = thermal_config.get('installed_capacity', 0)
            thermal_min_output = thermal_power * 0.5
        
        thermal_output = np.zeros(self.hours_per_year)
        if 'thermal' in self.enabled_sources:
            thermal_config = self.power_sources_config.get('thermal', {})
            thermal_power = thermal_config.get('installed_capacity', 0)
            
            for hour in range(self.hours_per_year):
                deficit = power_deficit[hour]
                
                if deficit <= thermal_min_output:
                    thermal_output[hour] = thermal_min_output
                elif deficit <= thermal_power:
                    thermal_output[hour] = deficit
                else:
                    thermal_output[hour] = thermal_power
        
        results['thermal'] = thermal_output
        
        renewable_online = np.zeros(self.hours_per_year)
        for k in ['wind', 'solar', 'csp']:
            if k in results:
                renewable_online += results[k]
        
        renewable_power_hourly = np.zeros(self.hours_per_year)
        if 'wind' in self.enabled_sources and self.wind_power is not None:
            renewable_power_hourly += self.wind_power
        if 'solar' in self.enabled_sources and self.solar_power is not None:
            renewable_power_hourly += self.solar_power
        if 'csp' in self.enabled_sources and self.csp_power is not None:
            renewable_power_hourly += self.csp_power
        
        remaining_demand = np.maximum(0, channel_demand - renewable_online - thermal_output)
        
        battery_config = self.power_sources_config.get('battery', {})
        battery_capacity = battery_config.get('energy_capacity', 0)
        battery_power = battery_config.get('installed_capacity', 0)
        battery_charge_eff = battery_config.get('charge_efficiency', 0.9)
        battery_discharge_eff = battery_config.get('discharge_efficiency', 0.9)
        initial_soc = battery_config.get('initial_soc', 0.5)
        battery_energy = initial_soc * battery_capacity
        
        pumped_config = self.power_sources_config.get('pumped_storage', {})
        pumped_capacity = pumped_config.get('energy_capacity', 0)
        pumped_power = pumped_config.get('installed_capacity', 0)
        pumped_charge_eff = pumped_config.get('charge_efficiency', 0.75)
        pumped_discharge_eff = pumped_config.get('discharge_efficiency', 0.85)
        initial_soc = pumped_config.get('initial_soc', 0.5)
        pumped_energy = initial_soc * pumped_capacity
        
        gas_config = self.power_sources_config.get('gas', {})
        gas_power = gas_config.get('installed_capacity', 0)
        gas_min_ratio = gas_config.get('min_output_ratio', 0.2)
        gas_ramp_up = gas_config.get('ramp_up_rate', 0.2)
        gas_ramp_down = gas_config.get('ramp_down_rate', 0.2)
        
        if 'battery' in self.enabled_sources:
            results['battery'] = np.zeros(self.hours_per_year)
            results['battery_charge'] = np.zeros(self.hours_per_year)
        if 'pumped_storage' in self.enabled_sources:
            results['pumped_storage'] = np.zeros(self.hours_per_year)
            results['pumped_charge'] = np.zeros(self.hours_per_year)
        if 'gas' in self.enabled_sources:
            results['gas'] = np.zeros(self.hours_per_year)
        
        storage_sources = []
        if 'battery' in self.enabled_sources:
            storage_sources.append('battery')
        if 'pumped_storage' in self.enabled_sources:
            storage_sources.append('pumped_storage')
        
        if storage_sources:
            priority_order = {source: idx for idx, source in enumerate(self.dispatch_priority) if source in storage_sources}
            storage_sources.sort(key=lambda x: priority_order.get(x, 999))
        
        for hour in range(self.hours_per_year):
            current_demand = remaining_demand[hour]
            total_power_hourly = renewable_power_hourly[hour]
            if 'thermal' in self.enabled_sources:
                total_power_hourly += results['thermal'][hour]
            
            excess_power = max(0, total_power_hourly - channel_demand[hour])
            
            if excess_power > 0:
                for storage_source in storage_sources:
                    if excess_power <= 0:
                        break
                    
                    if storage_source == 'battery':
                        if battery_energy >= battery_capacity:
                            if hour < 24 or (hour % 24 >= 9 and hour % 24 <= 23):
                                if hour % 100 == 0:
                                    print(f"诊断：时段 {hour+1} 有弃电 {excess_power:.2f} 万kW，但储能已满（{battery_energy:.2f}/{battery_capacity:.2f} 万kWh），无法充电")
                        elif battery_energy < battery_capacity:
                            remaining_capacity = (battery_capacity - battery_energy) / battery_charge_eff
                            charge_power = min(excess_power, battery_power, remaining_capacity)
                            battery_energy += charge_power * battery_charge_eff
                            battery_energy = min(battery_energy, battery_capacity)
                            results['battery_charge'][hour] = charge_power
                            excess_power -= charge_power
                            if charge_power < excess_power * 0.1 and hour < 24:
                                print(f"诊断：时段 {hour+1} 有弃电 {excess_power+charge_power:.2f} 万kW，但只能充电 {charge_power:.2f} 万kW（储能能量：{battery_energy-charge_power*battery_charge_eff:.2f}/{battery_capacity:.2f} 万kWh，剩余容量：{remaining_capacity:.2f} 万kWh）")
                    
                    elif storage_source == 'pumped_storage':
                        if pumped_energy < pumped_capacity:
                            remaining_capacity = (pumped_capacity - pumped_energy) / pumped_charge_eff
                            charge_power = min(excess_power, pumped_power, remaining_capacity)
                            pumped_energy += charge_power * pumped_charge_eff
                            pumped_energy = min(pumped_energy, pumped_capacity)
                            results['pumped_charge'][hour] = charge_power
                            excess_power -= charge_power
            
            if current_demand > 0:
                for storage_source in storage_sources:
                    if current_demand <= 0:
                        break
                    
                    if storage_source == 'battery' and battery_energy > 0:
                        available_discharge_power = min(battery_energy, battery_power, current_demand)
                        discharge_power = available_discharge_power
                        battery_energy -= discharge_power / battery_discharge_eff
                        battery_energy = max(battery_energy, 0)
                        results['battery'][hour] = discharge_power
                        current_demand -= discharge_power
                    
                    elif storage_source == 'pumped_storage' and pumped_energy > 0:
                        available_discharge_power = min(pumped_energy, pumped_power, current_demand)
                        discharge_power = available_discharge_power
                        pumped_energy -= discharge_power / pumped_discharge_eff
                        pumped_energy = max(pumped_energy, 0)
                        results['pumped_storage'][hour] = discharge_power
                        current_demand -= discharge_power
                
                if 'gas' in self.enabled_sources:
                    other_power_total = renewable_power_hourly[hour]
                    if 'thermal' in self.enabled_sources:
                        other_power_total += results['thermal'][hour]
                    if 'battery' in self.enabled_sources:
                        other_power_total += results['battery'][hour]
                    if 'pumped_storage' in self.enabled_sources:
                        other_power_total += results['pumped_storage'][hour]
                    
                    power_deficit = channel_demand[hour] - other_power_total
                    
                    if power_deficit > 0:
                        gas_output = min(power_deficit, gas_power)
                    else:
                        gas_output = 0
                    
                    results['gas'][hour] = gas_output
        
        self.results = results
        
        print("非水电调度完成！")
        for source, power in results.items():
            if source not in ['battery_charge', 'pumped_charge']:
                print(f"  {source}总发电量: {np.sum(power):.2f} 万kWh")
        
        return {
            'success': True,
            'results': results,
            'results_df': self.get_results()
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
        
        result_dict = {'小时': range(1, self.hours_per_year + 1)}
        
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
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                if source == 'hydro':
                    Nmax1 = _get_Nmax1()
                    if np.any(power > Nmax1 + 1e-6) or np.any(power < -1e-6):
                        max_original = np.max(power) if len(power) > 0 else 0
                        min_original = np.min(power) if len(power) > 0 else 0
                        power = np.clip(power, 0.0, Nmax1)
                        print(f"警告：在输出结果中检测到水电出力超出范围，已修正。原始范围: [{min_original:.2f}, {max_original:.2f}] 万kW，修正后范围: [{np.min(power):.2f}, {np.max(power):.2f}] 万kW，Nmax1: {Nmax1:.2f} 万kW")
                result_dict[f'{chinese_name}出力(万kW)'] = power
                total_power += power
        
        result_dict['总出力(万kW)'] = total_power
        
        if self.channel_demand is not None:
            result_dict['通道出力(万kW)'] = self.channel_demand
        
        if self.channel_demand is not None:
            channel_demand = self.channel_demand
        else:
            channel_demand = total_power
        
        online_power = np.zeros(self.hours_per_year)
        online_map = {}
        curtailment_map = {}
        
        for source in self.dispatch_priority:
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                remaining_demand = channel_demand - online_power
                source_online = np.minimum(power, remaining_demand)
                online_map[source] = source_online
                online_power += source_online
        
        total_curtailment_needed = np.maximum(0, total_power - channel_demand)
        remaining_curtailment = total_curtailment_needed.copy()
        
        for source in reversed(self.dispatch_priority):
            if source in self.results and source in self.enabled_sources:
                power = self.results[source]
                source_online = online_map.get(source, np.zeros(self.hours_per_year))
                possible_curtailment = np.maximum(0, power - source_online)
                actual_curtailment = np.minimum(possible_curtailment, remaining_curtailment)
                curtailment_map[source] = actual_curtailment
                remaining_curtailment -= actual_curtailment
        
        for source in self.dispatch_priority:
            if source in self.results and source in self.enabled_sources:
                chinese_name = source_names.get(source, source)
                result_dict[f'{chinese_name}上网(万kW)'] = online_map.get(source, np.zeros(self.hours_per_year))
                result_dict[f'{chinese_name}弃电(万kW)'] = curtailment_map.get(source, np.zeros(self.hours_per_year))
        
        result_dict['总上网(万kW)'] = online_power
        
        total_charge = np.zeros(self.hours_per_year)
        if 'battery_charge' in self.results:
            total_charge += self.results['battery_charge']
        if 'pumped_charge' in self.results:
            total_charge += self.results['pumped_charge']
        
        theoretical_curtailment = np.maximum(0, total_power - channel_demand)
        total_curtailment = np.maximum(0, theoretical_curtailment - total_charge)
        
        charge_exceed_mask = total_charge > theoretical_curtailment + 1e-6
        if np.any(charge_exceed_mask):
            exceed_count = np.sum(charge_exceed_mask)
            print(f"警告：检测到 {exceed_count} 个时段的充电量超过理论弃电量，将进行修正")
            if 'battery_charge' in self.results:
                battery_charge_corrected = np.minimum(self.results['battery_charge'], theoretical_curtailment)
                self.results['battery_charge'] = battery_charge_corrected
            if 'pumped_charge' in self.results:
                remaining_curtailment = np.maximum(0, theoretical_curtailment - 
                                                   (self.results['battery_charge'] if 'battery_charge' in self.results else np.zeros(self.hours_per_year)))
                pumped_charge_corrected = np.minimum(self.results['pumped_charge'], remaining_curtailment)
                self.results['pumped_charge'] = pumped_charge_corrected
            total_charge = np.zeros(self.hours_per_year)
            if 'battery_charge' in self.results:
                total_charge += self.results['battery_charge']
            if 'pumped_charge' in self.results:
                total_charge += self.results['pumped_charge']
            total_curtailment = np.maximum(0, theoretical_curtailment - total_charge)
        
        load_loss = np.maximum(0, channel_demand - total_power)
        
        result_dict['总弃电(万kW)'] = total_curtailment
        result_dict['弃电(万kW)'] = total_curtailment
        result_dict['失负荷(万kW)'] = load_loss
        
        if 'battery_charge' in self.results:
            result_dict['储能充电(万kW)'] = self.results['battery_charge']
        if 'pumped_charge' in self.results:
            result_dict['抽水蓄能充能(万kW)'] = self.results['pumped_charge']
        
        return pd.DataFrame(result_dict)


class DataLoader:
    """数据加载器"""
    
    @staticmethod
    def load_power_from_coefficient_file(file_path: str, 
                                        installed_capacity: float,
                                        source_name: str = "电源",
                                        total_hours: int = 8760) -> np.ndarray:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"{source_name}出力系数文件不存在: {file_path}")
        
        try:
            df = pd.read_excel(file_path, header=None)
            
            if len(df) != total_hours:
                print(f"[注意] {source_name} 读取到了 {len(df)} 行数据 (标准应为{total_hours}行)。")
                if len(df) < total_hours:
                    raise ValueError(f"{source_name}数据行数不足:需要{total_hours}行,实际{len(df)}行")
            
            coefficient = df.iloc[:total_hours, 0].values
            
            power_output = coefficient * installed_capacity
            
            print(f"[成功] 已加载 {source_name} 数据,行数: {len(df)},出力范围: {power_output.min():.2f} - {power_output.max():.2f} 万kW")
            
            return power_output
            
        except Exception as e:
            raise ValueError(f"读取{source_name}出力系数文件失败: {e}")
    
    @staticmethod
    def calculate_thermal_power(installed_capacity: float,
                               regulation_factor: float = 0.40,
                               total_hours: int = 8760) -> np.ndarray:
        fixed_output = installed_capacity * regulation_factor
        thermal_power = np.full(total_hours, fixed_output)
        print(f"[成功] 火电固定出力计算完成:{fixed_output:.2f} 万kW(容量×{regulation_factor*100:.0f}%)")
        return thermal_power
    
    @staticmethod
    def create_sample_data() -> Dict:
        monthly_hydro_generation = np.array([
            50000, 45000, 60000, 80000, 120000, 150000,
            180000, 160000, 100000, 70000, 55000, 50000
        ])
        
        monthly_inflow = np.array([
            200, 180, 250, 350, 500, 600,
            700, 650, 400, 280, 220, 200
        ])
        
        hours_per_year = 8760
        np.random.seed(42)
        hours = np.arange(hours_per_year)
        wind_base = 100
        wind_daily = 50 * np.sin(2 * np.pi * hours / 24 - np.pi/2) + wind_base
        wind_seasonal = 30 * np.sin(2 * np.pi * hours / hours_per_year - np.pi/2)
        wind_power = np.maximum(0, wind_daily + wind_seasonal + np.random.normal(0, 10, hours_per_year))
        
        solar_base = 80
        solar_daily = 60 * np.sin(2 * np.pi * hours / 24 - np.pi)
        solar_daily = np.maximum(0, solar_daily)
        solar_seasonal = 20 * np.sin(2 * np.pi * hours / hours_per_year - np.pi/2)
        solar_power = np.maximum(0, solar_base + solar_daily + solar_seasonal + 
                                np.random.normal(0, 5, hours_per_year))
        
        reservoir_params = {
            'installed_capacity': 200,
            'Z_dead': 100,
            'Z_normal': 200,
            'min_discharge': 50,
            'max_discharge': 800,
            'reservoir_area': 150,
            'efficiency': 0.85,
            'Zstr': 150
        }
        
        typical_day_curve_summer = np.array([0.7] * 11 + [1.0] * 11 + [0.7] * 2)
        
        return {
            'monthly_hydro_generation': monthly_hydro_generation,
            'monthly_inflow': monthly_inflow,
            'wind_power': wind_power,
            'solar_power': solar_power,
            'reservoir_params': reservoir_params,
            'typical_day_curve': typical_day_curve_summer
        }


# ============================================================================
# 结果可视化模块 - ResultVisualizer
# ============================================================================

class ResultVisualizer:
    """结果可视化类"""
    
    # 电源类型映射表：优先级键 -> (列名, 标签, 颜色)
    SOURCE_MAPPING = {
        'wind': ('风电出力(万kW)', '风电', '#00CC66'),
        'solar': ('光伏出力(万kW)', '光伏', '#FFCC00'),
        'csp': ('光热出力(万kW)', '光热', '#FF9900'),
        'hydro': ('水电出力(万kW)', '水电', '#FF3333'),
        'battery': ('储能出力(万kW)', '储能', '#9966CC'),
        'pumped_storage': ('抽水蓄能出力(万kW)', '抽水蓄能', '#0066CC'),
        'gas': ('气电出力(万kW)', '气电', '#FF6600'),
        'thermal': ('火电出力(万kW)', '火电', '#CC0000')
    }
    
    # 用于 plot_daily_pattern 的标签映射（使用不同的标签格式）
    SOURCE_MAPPING_DAILY = {
        'wind': ('风电出力(万kW)', '风电出力', '#00CED1'),
        'solar': ('光伏出力(万kW)', '光伏出力', '#32CD32'),
        'csp': ('光热出力(万kW)', '光热出力', '#FFD700'),
        'hydro': ('水电出力(万kW)', '水电出力', '#4169E1'),
        'battery': ('储能出力(万kW)', '储能出力', '#9966CC'),
        'pumped_storage': ('抽水蓄能出力(万kW)', '抽水蓄能出力', '#0066CC'),
        'gas': ('气电出力(万kW)', '气电出力', '#FF8C00'),
        'thermal': ('火电出力(万kW)', '火电出力', '#CC0000')
    }
    
    # 用于 plot_monthly_summary 的颜色映射
    SOURCE_MAPPING_MONTHLY = {
        'wind': ('风电出力(万kW)', '风电', '#A23B72'),
        'solar': ('光伏出力(万kW)', '光伏', '#F18F01'),
        'csp': ('光热出力(万kW)', '光热', '#FF9900'),
        'hydro': ('水电出力(万kW)', '水电', '#2E86AB'),
        'battery': ('储能出力(万kW)', '储能', '#9966CC'),
        'pumped_storage': ('抽水蓄能出力(万kW)', '抽水蓄能', '#0066CC'),
        'gas': ('气电出力(万kW)', '气电', '#FF6600'),
        'thermal': ('火电出力(万kW)', '火电', '#CC0000')
    }
    
    def __init__(self, results: pd.DataFrame, curve_type: str = 'three_segment', 
                 dispatch_priority: Optional[List[str]] = None):
        """
        初始化可视化器
        
        参数:
        - results: 包含8760小时出力过程的DataFrame
        - curve_type: 曲线类型，'three_segment' 或 'five_segment'
        - dispatch_priority: 电源调度优先级列表，如 ['thermal', 'wind', 'solar']
        """
        self.results = results
        self.hours_per_year = len(results)
        self.curve_type = curve_type
        self.dispatch_priority = dispatch_priority or []
    
    def _get_source_order(self, mapping_dict: Dict) -> List[Tuple[str, str, str]]:
        """
        根据 dispatch_priority 生成电源顺序列表
        
        参数:
        - mapping_dict: 映射字典（SOURCE_MAPPING, SOURCE_MAPPING_DAILY, 或 SOURCE_MAPPING_MONTHLY）
        
        返回:
        - source_order: [(列名, 标签, 颜色), ...] 列表，按优先级顺序排列
        """
        if not self.dispatch_priority:
            default_priority = ['wind', 'solar', 'csp', 'hydro', 'battery', 'pumped_storage', 'gas', 'thermal']
            source_order = []
            for source_key in default_priority:
                if source_key in mapping_dict:
                    source_order.append(mapping_dict[source_key])
            return source_order
        
        source_order = []
        for source_key in self.dispatch_priority:
            if source_key in mapping_dict:
                source_order.append(mapping_dict[source_key])
        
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
        绘制出力堆积图
        
        参数:
        - start_hour: 起始小时（0-8759）
        - end_hour: 结束小时（0-8759），None表示到8760
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        """
        if end_hour is None:
            end_hour = self.hours_per_year
        
        data = self.results.iloc[start_hour:end_hour].copy()
        
        fig, ax = plt.subplots(figsize=figsize)
        
        start_date = datetime(2024, 1, 1)
        hours = [start_date + timedelta(hours=i) for i in range(len(data))]
        
        source_order = self._get_source_order(self.SOURCE_MAPPING)
        
        bottom = np.zeros(len(data))
        for col_name, label, color in source_order:
            if col_name in data.columns:
                values = data[col_name].values
                ax.fill_between(hours, bottom, bottom + values, 
                               label=label, color=color, alpha=0.8)
                bottom += values
        
        if '通道出力(万kW)' in data.columns:
            ax.plot(hours, data['通道出力(万kW)'], 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        elif '通道需求(万kW)' in data.columns:
            ax.plot(hours, data['通道需求(万kW)'], 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        else:
            ax.plot(hours, data['总出力(万kW)'], 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        
        charge_bottom = np.zeros(len(data))
        
        if '储能充电(万kW)' in data.columns:
            battery_charge = data['储能充电(万kW)'].values
            if np.any(battery_charge > 1e-6):
                ax.fill_between(hours, charge_bottom, charge_bottom - battery_charge,
                               label='储能充电', color='#0000FF', alpha=0.7, zorder=2)
                charge_bottom -= battery_charge
        
        if '抽水蓄能充能(万kW)' in data.columns:
            pumped_charge = data['抽水蓄能充能(万kW)'].values
            if np.any(pumped_charge > 1e-6):
                ax.fill_between(hours, charge_bottom, charge_bottom - pumped_charge,
                               label='抽水蓄能充能', color='#0066CC', alpha=0.7, zorder=2)
                charge_bottom -= pumped_charge
        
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
        ax.set_ylabel('出力 (万kW)', fontsize=12)
        ax.set_title('多电源系统出力堆积图', fontsize=14, fontweight='bold')
        ax.legend(loc='upper right', fontsize=10)
        ax.grid(True, alpha=0.3)
        
        if end_hour - start_hour <= 168:
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d %H:%M'))
            ax.xaxis.set_major_locator(mdates.HourLocator(interval=6))
        elif end_hour - start_hour <= 720:
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d'))
            ax.xaxis.set_major_locator(mdates.DayLocator(interval=1))
        else:
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
            ax.xaxis.set_major_locator(mdates.MonthLocator())
        
        plt.xticks(rotation=45)
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=200, bbox_inches='tight')
            print(f"图形已保存至: {save_path}")
        
        plt.close()
    
    def plot_daily_pattern(self, 
                          day: int = 0,
                          save_path: Optional[str] = None,
                          figsize: Tuple[int, int] = (14, 8),
                          season: Optional[str] = None):
        """
        绘制单日出力模式（柱状图形式）
        
        参数:
        - day: 第几天（0-364）
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        - season: 季节名称（如"春季"、"夏季"等），用于标题
        """
        plt.close('all')
        
        start_hour = day * 24
        end_hour = start_hour + 24
        
        data = self.results.iloc[start_hour:end_hour].copy()
        
        fig, ax = plt.subplots(figsize=figsize)
        
        hours = np.arange(0, 24)
        
        source_order = self._get_source_order(self.SOURCE_MAPPING_DAILY)
        
        excluded_columns = {'弃电(万kW)', '总弃电(万kW)', '失负荷(万kW)', 
                           '风电弃电(万kW)', '光伏弃电(万kW)', '水电弃电(万kW)',
                           '总出力(万kW)', '通道需求(万kW)', '通道出力(万kW)', '通道容量上限(万kW)',
                           '水电上网(万kW)', '风电上网(万kW)', '光伏上网(万kW)'}
        
        source_data = {}
        for col_name, label, color in source_order:
            if col_name in data.columns and col_name not in excluded_columns:
                source_data[label] = {
                    'values': data[col_name].values,
                    'color': color
                }
        
        total = data['总出力(万kW)'].values
        
        if '通道需求(万kW)' in data.columns:
            channel = data['通道需求(万kW)'].values
        elif '通道出力(万kW)' in data.columns:
            channel = data['通道出力(万kW)'].values
        else:
            channel = None
        
        if channel is not None:
            diff = total - channel
            curtailment = np.where(diff > 0, diff, 0)
            load_loss_values = np.where(diff < 0, -diff, 0)
            curtailment = np.where(curtailment < 1e-6, 0, curtailment)
            load_loss_values = np.where(load_loss_values < 1e-6, 0, load_loss_values)
        else:
            curtailment = None
            load_loss_values = None
        
        bottom = np.zeros(24)
        zorder = 1
        
        if channel is not None:
            cumulative_bottom = np.zeros(24)
            for label, info in source_data.items():
                values = info['values']
                color = info['color']
                remaining_space = channel - cumulative_bottom
                draw_values = np.minimum(values, np.maximum(0, remaining_space))
                
                if np.any(draw_values > 1e-6):
                    ax.bar(hours, draw_values, width=1.0, align='edge', bottom=cumulative_bottom,
                           label=label, color=color, alpha=0.8, edgecolor='none', zorder=zorder)
                
                cumulative_bottom += values
                zorder += 1
        else:
            for label, info in source_data.items():
                values = info['values']
                color = info['color']
                ax.bar(hours, values, width=1.0, align='edge', bottom=bottom,
                       label=label, color=color, alpha=0.8, edgecolor='none', zorder=zorder)
                bottom += values
                zorder += 1
        
        if channel is not None:
            if self.curve_type in ['three_segment', 'five_segment']:
                extended_hours = []
                extended_channel = []
                
                extended_hours.append(0.0)
                extended_channel.append(channel[0])
                
                for i in range(24):
                    if i < 23 and abs(channel[i+1] - channel[i]) > 0.01:
                        extended_hours.append(i + 1.0)
                        extended_channel.append(channel[i])
                        extended_hours.append(i + 1.0)
                        extended_channel.append(channel[i+1])
                    else:
                        extended_hours.append(i + 1.0)
                        extended_channel.append(channel[i])
                
                extended_hours.append(24.0)
                extended_channel.append(channel[23])
                
                ax.plot(extended_hours, extended_channel, 
                       label='通道', 
                       color='black',
                       linewidth=3.0,
                       linestyle='-',
                       zorder=10,
                       drawstyle='steps-post')
            else:
                plot_hours = hours + 0.5
                ax.plot(plot_hours, channel, 
                       label='通道', 
                       color='black',
                       linewidth=3.0,
                       linestyle='-',
                       zorder=10)
        
        curtailment_has_data = False
        load_loss_has_data = False
        
        if channel is not None and curtailment is not None and load_loss_values is not None:
            curtailment_mask = (total > channel) & (curtailment > 1e-6)
            load_loss_mask = (total < channel) & (load_loss_values > 1e-6)
            
            if np.any(curtailment_mask):
                valid_curtailment = np.where(curtailment_mask, curtailment, 0)
                ax.bar(hours, valid_curtailment, width=1.0, align='edge', bottom=channel,
                       label='弃电', color='magenta', alpha=0.6, edgecolor='none', zorder=5)
                curtailment_has_data = True
            
            if np.any(load_loss_mask):
                valid_load_loss = np.where(load_loss_mask, load_loss_values, 0)
                ax.bar(hours, valid_load_loss, width=1.0, align='edge', bottom=total,
                       label='失负荷', color='lightcoral', alpha=0.7, edgecolor='none', zorder=4)
                load_loss_has_data = True
        
        charge_bottom = np.zeros(24)
        
        if '储能充电(万kW)' in data.columns:
            battery_charge = data['储能充电(万kW)'].values
            if np.any(battery_charge > 1e-6):
                ax.bar(hours, -battery_charge, width=1.0, align='edge', bottom=charge_bottom,
                       label='储能充电', color='#0000FF', alpha=0.7, edgecolor='none', zorder=2)
                charge_bottom -= battery_charge
        
        if '抽水蓄能充能(万kW)' in data.columns:
            pumped_charge = data['抽水蓄能充能(万kW)'].values
            if np.any(pumped_charge > 1e-6):
                ax.bar(hours, -pumped_charge, width=1.0, align='edge', bottom=charge_bottom,
                       label='抽水蓄能充能', color='#0066CC', alpha=0.7, edgecolor='none', zorder=2)
                charge_bottom -= pumped_charge
        
        ax.set_xlabel('时间 (h)', fontsize=12, fontweight='bold')
        ax.set_ylabel('出力 (万kW)', fontsize=12, fontweight='bold')
        
        if season:
            title = f'{season}典型日时序生产模拟'
        else:
            month = (day // 30) + 1
            if month in [3, 4, 5]:
                season_name = '春季'
            elif month in [6, 7, 8]:
                season_name = '夏季'
            elif month in [9, 10, 11]:
                season_name = '秋季'
            else:
                season_name = '冬季'
            title = f'{season_name}典型日时序生产模拟'
        
        ax.set_title(title, fontsize=14, fontweight='bold', pad=15)
        
        ax.set_xticks(np.arange(0.5, 25.5))
        ax.set_xticklabels(np.arange(1, 26))
        ax.set_xlim(-0.5, 24.5)
        ax.tick_params(axis='x', labelsize=10)
        ax.tick_params(axis='y', labelsize=10)
        
        all_values = list(total)
        if channel is not None:
            all_values.extend(channel)
        y_max = max(all_values) * 1.15
        
        y_min = 0
        if '储能充电(万kW)' in data.columns:
            battery_charge = data['储能充电(万kW)'].values
            if np.any(battery_charge > 1e-6):
                charge_total = battery_charge.copy()
                if '抽水蓄能充能(万kW)' in data.columns:
                    pumped_charge = data['抽水蓄能充能(万kW)'].values
                    charge_total += pumped_charge
                y_min = -max(charge_total) * 1.15
        elif '抽水蓄能充能(万kW)' in data.columns:
            pumped_charge = data['抽水蓄能充能(万kW)'].values
            if np.any(pumped_charge > 1e-6):
                y_min = -max(pumped_charge) * 1.15
        
        ax.set_ylim(y_min, y_max)
        
        handles, labels = ax.get_legend_handles_labels()
        seen = set()
        unique_handles = []
        unique_labels = []
        for h, l in zip(handles, labels):
            if l not in seen:
                seen.add(l)
                unique_handles.append(h)
                unique_labels.append(l)
        
        from matplotlib.patches import Rectangle
        if '弃电' not in unique_labels and curtailment_has_data:
            placeholder = Rectangle((0, 0), 1, 1, facecolor='magenta', alpha=0.6, edgecolor='none')
            unique_handles.append(placeholder)
            unique_labels.append('弃电')
        
        if '失负荷' not in unique_labels and load_loss_has_data:
            placeholder = Rectangle((0, 0), 1, 1, facecolor='lightcoral', alpha=0.7, edgecolor='none')
            unique_handles.append(placeholder)
            unique_labels.append('失负荷')
        
        if self.dispatch_priority:
            source_labels_order = []
            for source_key in self.dispatch_priority:
                if source_key in self.SOURCE_MAPPING_DAILY:
                    _, label, _ = self.SOURCE_MAPPING_DAILY[source_key]
                    source_labels_order.append(label)
            for source_key in self.SOURCE_MAPPING_DAILY:
                if source_key not in self.dispatch_priority:
                    _, label, _ = self.SOURCE_MAPPING_DAILY[source_key]
                    if label not in source_labels_order:
                        source_labels_order.append(label)
        else:
            source_labels_order = ['光伏出力', '风电出力', '光热出力', '水电出力', 
                                  '储能出力', '抽水蓄能出力', '气电出力', '火电出力']
        
        preferred_order = source_labels_order + ['通道', '弃电', '失负荷', '储能充电', '抽水蓄能充能']
        ordered_handles = []
        ordered_labels = []
        for label in preferred_order:
            if label in unique_labels:
                idx = unique_labels.index(label)
                ordered_handles.append(unique_handles[idx])
                ordered_labels.append(unique_labels[idx])
        for h, l in zip(unique_handles, unique_labels):
            if l not in ordered_labels:
                ordered_handles.append(h)
                ordered_labels.append(l)
        
        legend = ax.legend(ordered_handles, ordered_labels, 
                          loc='upper center',
                          bbox_to_anchor=(0.5, 1.02),
                          ncol=len(ordered_labels),
                          fontsize=9,
                          framealpha=0.9,
                          edgecolor='gray',
                          facecolor='white',
                          frameon=True,
                          columnspacing=1.0,
                          handlelength=1.5)
        legend.get_frame().set_linewidth(0.8)
        
        ax.grid(True, alpha=0.3, linestyle='--', linewidth=0.5, color='gray', axis='both')
        ax.set_axisbelow(True)
        
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        ax.spines['left'].set_color('gray')
        ax.spines['left'].set_linewidth(0.8)
        ax.spines['bottom'].set_color('gray')
        ax.spines['bottom'].set_linewidth(0.8)
        
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight', facecolor='white')
            print(f"图形已保存至: {save_path}")
        
        plt.draw()
        plt.pause(0.1)
        plt.show(block=False)
    
    def plot_monthly_summary(self, 
                            save_path: Optional[str] = None,
                            figsize: Tuple[int, int] = (14, 8)):
        """
        绘制月度发电量汇总
        
        参数:
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        """
        days_in_month = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        
        source_columns = []
        source_names = []
        source_colors = []
        source_order = self._get_source_order(self.SOURCE_MAPPING_MONTHLY)
        
        for col_name, name, color in source_order:
            if col_name in self.results.columns:
                source_columns.append(col_name)
                source_names.append(name)
                source_colors.append(color)
        
        monthly_data = {name: [] for name in source_names}
        monthly_total = []
        
        hour_idx = 0
        for days in days_in_month:
            month_hours = days * 24
            month_data = self.results.iloc[hour_idx:hour_idx + month_hours]
            for col_name, name in zip(source_columns, source_names):
                monthly_data[name].append(month_data[col_name].sum())
            monthly_total.append(month_data['总出力(万kW)'].sum())
            hour_idx += month_hours
        
        months = ['1月', '2月', '3月', '4月', '5月', '6月',
                 '7月', '8月', '9月', '10月', '11月', '12月']
        
        fig, ax = plt.subplots(figsize=figsize)
        
        x = np.arange(len(months))
        width = 0.6
        
        bottom = np.zeros(len(months))
        for name, color in zip(source_names, source_colors):
            values = np.array(monthly_data[name])
            ax.bar(x, values, width, bottom=bottom, label=name, color=color, alpha=0.8)
            bottom += values
        
        ax.set_xlabel('月份', fontsize=12)
        ax.set_ylabel('发电量 (万kWh)', fontsize=12)
        ax.set_title('月度发电量汇总', fontsize=14, fontweight='bold')
        ax.set_xticks(x)
        ax.set_xticklabels(months)
        ax.legend(loc='upper left', fontsize=10)
        ax.grid(True, alpha=0.3, axis='y')
        
        for i, t in enumerate(monthly_total):
            ax.text(i, t, f'{t:.1f}万kWH', 
                   ha='center', va='bottom', fontsize=8)
        
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=200, bbox_inches='tight')
            print(f"图形已保存至: {save_path}")
        
        plt.close()
    
    def find_day_with_curtailment_or_load_loss(self, 
                                               min_curtailment: float = 0.1,
                                               min_load_loss: float = 0.1) -> Optional[Dict]:
        """
        找出有弃电或失负荷的一天
        
        参数:
        - min_curtailment: 最小弃电量阈值 (万kWH)
        - min_load_loss: 最小失负荷阈值 (万kWH)
        
        返回:
        - 包含天数和统计信息的字典，如果没有找到则返回None
        """
        if '弃电(万kW)' not in self.results.columns or '失负荷(万kW)' not in self.results.columns:
            return None
        
        hours_per_day = 24
        n_hours = len(self.results)
        n_days = n_hours // hours_per_day
        
        curtailment = self.results['弃电(万kW)'].values
        load_loss = self.results['失负荷(万kW)'].values
        
        curtailment_reshaped = curtailment[:n_days * hours_per_day].reshape(n_days, hours_per_day)
        load_loss_reshaped = load_loss[:n_days * hours_per_day].reshape(n_days, hours_per_day)
        
        daily_curtailment = np.sum(curtailment_reshaped, axis=1)
        daily_load_loss = np.sum(load_loss_reshaped, axis=1)
        
        valid_mask = (daily_curtailment >= min_curtailment) | (daily_load_loss >= min_load_loss)
        
        if np.any(valid_mask):
            scores = daily_curtailment + daily_load_loss
            scores[~valid_mask] = -1
            best_day_idx = np.argmax(scores)
        else:
            scores = daily_curtailment + daily_load_loss
            best_day_idx = np.argmax(scores)
        
        best_day = {
            'day': best_day_idx,
            'day_number': best_day_idx + 1,
            'curtailment': daily_curtailment[best_day_idx],
            'load_loss': daily_load_loss[best_day_idx],
            'start_hour': best_day_idx * hours_per_day,
            'end_hour': (best_day_idx + 1) * hours_per_day
        }
        
        return best_day
    
    def plot_day_with_issues(self, 
                             min_curtailment: float = 0.1,
                             min_load_loss: float = 0.1,
                             save_path: Optional[str] = None,
                             figsize: Tuple[int, int] = (14, 8)):
        """
        绘制有弃电或失负荷的一天
        
        参数:
        - min_curtailment: 最小弃电量阈值 (万kWH)
        - min_load_loss: 最小失负荷阈值 (万kWH)
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        """
        if '弃电(万kW)' not in self.results.columns or '失负荷(万kW)' not in self.results.columns:
            print("警告: 结果数据中没有弃电或失负荷列，将绘制第一天")
            day_info = {'day': 0, 'day_number': 1}
        else:
            day_info = self.find_day_with_curtailment_or_load_loss(min_curtailment, min_load_loss)
            
            if day_info is None:
                print("未找到有弃电或失负荷的天，将绘制弃电或失负荷最大的一天")
                day_info = self.find_day_with_curtailment_or_load_loss(0, 0)
            
            if day_info is None:
                print("未找到有弃电或失负荷的天，将绘制第一天")
                day_info = {'day': 0, 'day_number': 1}
        
        month = (day_info['day'] // 30) + 1
        if month in [3, 4, 5]:
            season_name = '春季'
        elif month in [6, 7, 8]:
            season_name = '夏季'
        elif month in [9, 10, 11]:
            season_name = '秋季'
        else:
            season_name = '冬季'
        
        print(f"\n绘制第 {day_info['day_number']} 天（{season_name}）的出力模式...")
        self.plot_daily_pattern(day=day_info['day'], 
                               save_path=save_path,
                               figsize=figsize,
                               season=season_name)
    
    def plot_all_seasons(self, 
                         save_dir: Optional[str] = None,
                         figsize: Tuple[int, int] = (14, 8)):
        """
        绘制四个季节的典型日时序生产模拟图
        
        参数:
        - save_dir: 保存目录（可选），如果提供，将保存四个季节的图表
        - figsize: 图形大小
        """
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        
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
        
        season_days = {}
        for season_name, info in seasons_info.items():
            typical_day_in_season = info['days'] // 2
            day_index = info['start_day'] + typical_day_in_season
            
            if day_index >= 365:
                day_index = 364
            
            season_days[season_name] = day_index
            print(f"{season_name}典型日：第{day_index + 1}天（{info['months']}月）")
        
        for season_name, day_index in season_days.items():
            print(f"\n正在绘制{season_name}典型日时序生产模拟图...")
            
            if save_dir:
                os.makedirs(save_dir, exist_ok=True)
                save_path = os.path.join(save_dir, f'{season_name}典型日时序生产模拟.png')
            else:
                save_path = None
            
            self.plot_daily_pattern(day=day_index, 
                                  save_path=save_path,
                                  figsize=figsize,
                                  season=season_name)
        
        print(f"\n✅ 四个季节的典型日图表已全部生成！")
        if save_dir:
            print(f"   保存目录: {save_dir}")
    
    def export_results(self, file_path: str):
        """
        导出结果到Excel文件
        
        参数:
        - file_path: 输出文件路径
        """
        self.results.to_excel(file_path, index=False, engine='openpyxl')
        print(f"结果已导出至: {file_path}")


# ============================================================================
# 经济计算模块 - 04_经济计算
# ============================================================================

import numpy_financial as nf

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
        
        self.capex = capex if capex else {
            "hydro": 8000,
            "wind": 3300,
            "pv": 3000,
            "stor": 3200,
            "coal": 4000,
            "gas": 2500,
            "psp": 6300,
            "csp": 12000
        }
        
        self.opex = opex if opex else {
            "hydro": 80,
            "wind": 120,
            "pv": 70,
            "stor": 30,
            "coal": 200,
            "gas": 100,
            "psp": 40,
            "csp": 200
        }
        
        self.fuel = fuel if fuel else {
            "coal": 0.40,
            "gas": 0.45
        }
    
    def calculate_economic_indicators(
        self,
        power_sources_config: Dict,
        results_df: pd.DataFrame,
        coal_price_recv: float = None,
        initial_tariff: float = None,
        irr_target: float = None,
        capex: Dict[str, float] = None,
        opex: Dict[str, float] = None,
        fuel: Dict[str, float] = None,
        vat_rate: float = None,
        vat_surcharge: float = None,
        income_tax_rate: float = None,
        equity_ratio: float = None,
        loan_years: int = None,
        loan_rate: float = None,
        n_years: int = None,
        residual_rate: float = None
    ) -> Dict:
        """计算经济指标"""
        
        if coal_price_recv is None:
            coal_price_recv = self.coal_price_recv
        if initial_tariff is None:
            initial_tariff = self.initial_tariff
        if irr_target is None:
            irr_target = self.irr_target
        if capex is None:
            capex = self.capex
        if opex is None:
            opex = self.opex
        if fuel is None:
            fuel = self.fuel
        if vat_rate is None:
            vat_rate = self.vat_rate
        if vat_surcharge is None:
            vat_surcharge = self.vat_surcharge
        if income_tax_rate is None:
            income_tax_rate = self.income_tax_rate
        if equity_ratio is None:
            equity_ratio = self.equity_ratio
        if loan_years is None:
            loan_years = self.loan_years
        if loan_rate is None:
            loan_rate = self.loan_rate
        if n_years is None:
            n_years = self.n_years
        if residual_rate is None:
            residual_rate = self.residual_rate
        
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
        
        capex_key_map = {
            'hydro': 'hydro',
            'wind': 'wind',
            'solar': 'pv',
            'csp': 'csp',
            'thermal': 'coal',
            'battery': 'stor',
            'pumped_storage': 'psp',
            'gas': 'gas'
        }
        
        opex_key_map = {
            'hydro': 'hydro',
            'wind': 'wind',
            'solar': 'pv',
            'csp': 'csp',
            'thermal': 'coal',
            'battery': 'stor',
            'pumped_storage': 'psp',
            'gas': 'gas'
        }
        
        fuel_key_map = {
            'thermal': 'coal',
            'gas': 'gas'
        }
        
        total_capacity = 0
        total_capex = 0
        total_opex = 0
        
        for source_key, chinese_name in source_name_map.items():
            if source_key in power_sources_config and power_sources_config[source_key].get('enabled', False):
                capacity = power_sources_config[source_key].get('installed_capacity', 0)
                total_capacity += capacity
                
                capex_key = capex_key_map.get(source_key, source_key)
                opex_key = opex_key_map.get(source_key, source_key)
                
                capex_value = capex.get(capex_key, 0)
                opex_value = opex.get(opex_key, 0)
                
                total_capex += capex_value * capacity / 10000
                total_opex += opex_value * capacity / 10000
        
        total_investment = total_capex
        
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
        
        annual_generation = {}
        for source_key, chinese_name in source_name_map.items():
            if source_key in power_sources_config and power_sources_config[source_key].get('enabled', False):
                power_col = power_column_map.get(source_key)
                if power_col and power_col in results_df.columns:
                    generation = results_df[power_col].sum()
                    annual_generation[source_key] = generation
        
        total_annual_generation = sum(annual_generation.values())
        
        fuel_cost = 0
        for source_key in ['thermal', 'gas']:
            if source_key in annual_generation:
                fuel_key = fuel_key_map.get(source_key, source_key)
                fuel_cost += annual_generation[source_key] * fuel.get(fuel_key, 0) / 10000
        
        total_revenue = total_annual_generation * initial_tariff / 10000
        
        vat = total_revenue * vat_rate
        vat_surcharge_amount = vat * vat_surcharge
        revenue_after_vat = total_revenue - vat - vat_surcharge_amount
        
        operating_cost = total_opex + fuel_cost
        
        ebitda = revenue_after_vat - operating_cost
        
        income_tax = ebitda * income_tax_rate
        net_income = ebitda - income_tax
        
        depreciation = total_capex / n_years
        
        cashflow = net_income - depreciation
        
        cashflows = [-total_investment] + [cashflow] * n_years
        
        try:
            irr = nf.irr(cashflows)
            if irr is None or np.isnan(irr):
                irr = 0
        except:
            irr = 0
        
        if irr > 0:
            tariff = initial_tariff
            irr_target_achieved = irr >= irr_target
        else:
            tariff = coal_price_recv * 1.20
            irr_target_achieved = False
        
        if not irr_target_achieved:
            total_revenue_new = total_annual_generation * tariff
            vat_new = total_revenue_new * vat_rate
            vat_surcharge_new = vat_new * vat_surcharge
            revenue_after_vat_new = total_revenue_new - vat_new - vat_surcharge_new
            operating_cost_new = total_opex + fuel_cost
            ebitda_new = revenue_after_vat_new - operating_cost_new
            income_tax_new = ebitda_new * income_tax_rate
            net_income_new = ebitda_new - income_tax_new
            cashflow_new = net_income_new - depreciation
            cashflows_new = [-total_investment] + [cashflow_new] * n_years
            
            try:
                irr_new = nf.irr(cashflows_new)
                if irr_new is None or np.isnan(irr_new):
                    irr_new = 0
            except:
                irr_new = 0
            
            irr = irr_new
        
        cumulative_cashflow = np.cumsum(cashflows)
        payback_period = None
        for i, cf in enumerate(cumulative_cashflow):
            if cf >= 0:
                payback_period = i
                break
        
        cashflow_table = pd.DataFrame({
            '年': list(range(n_years + 1)),
            '上网电量(亿kWh)': [total_annual_generation / 10000] * (n_years + 1),
            '电价(元/kWh)': [tariff] * (n_years + 1),
            '收入(亿元)': [total_revenue / 10000] * (n_years + 1),
            '增值税(亿元)': [vat / 10000] * (n_years + 1),
            '附加税(亿元)': [vat_surcharge_amount / 10000] * (n_years + 1),
            '收入(不含税)(亿元)': [revenue_after_vat / 10000] * (n_years + 1),
            '运维成本(亿元)': [total_opex / 10000] * (n_years + 1),
            '燃料成本(亿元)': [fuel_cost / 10000] * (n_years + 1),
            'EBITDA(亿元)': [ebitda / 10000] * (n_years + 1),
            '所得税(亿元)': [income_tax / 10000] * (n_years + 1),
            '净利润(亿元)': [net_income / 10000] * (n_years + 1),
            '折旧(亿元)': [depreciation / 10000] * (n_years + 1),
            '净现金流(亿元)': [cashflow] * (n_years + 1),
            '累计净现金流(亿元)': cumulative_cashflow.tolist()
        })
        
        return {
            'irr': irr,
            'irr_target_achieved': irr_target_achieved,
            'tariff': tariff,
            'payback_period': payback_period,
            'total_investment': total_investment,
            'annual_generation': total_annual_generation,
            'cashflow_table': cashflow_table,
            'curtailment_rate': 0
        }


def calculate_economic_indicators(
    power_sources_config: Dict,
    results_df: pd.DataFrame,
    coal_price_recv: float = 0.45,
    initial_tariff: float = 0.30,
    irr_target: float = 0.065,
    capex: Dict[str, float] = None,
    opex: Dict[str, float] = None,
    fuel: Dict[str, float] = None,
    vat_rate: float = 0.13,
    vat_surcharge: float = 0.12,
    income_tax_rate: float = 0.25,
    equity_ratio: float = 0.20,
    loan_years: int = 20,
    loan_rate: float = 0.045,
    n_years: int = 30,
    residual_rate: float = 0.05
) -> Dict:
    """计算经济指标的便捷函数"""
    calculator = TariffCalculator(
        coal_price_recv=coal_price_recv,
        initial_tariff=initial_tariff,
        irr_target=irr_target,
        vat_rate=vat_rate,
        vat_surcharge=vat_surcharge,
        income_tax_rate=income_tax_rate,
        equity_ratio=equity_ratio,
        loan_years=loan_years,
        loan_rate=loan_rate,
        n_years=n_years,
        residual_rate=residual_rate,
        capex=capex,
        opex=opex,
        fuel=fuel
    )
    
    return calculator.calculate_economic_indicators(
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


# ============================================================================
# 批量运行工具 - 05_批量运行工具
# ============================================================================

class BatchProcessor:
    """批量处理电源配置方案"""
    
    def __init__(self, config_file: str, excel_file: str):
        self.config_file = config_file
        self.excel_file = excel_file
        self.base_config = None
        self.schemes = []
    
    def load_base_config(self):
        """加载基础配置"""
        with open(self.config_file, 'r', encoding='utf-8') as f:
            self.base_config = json.load(f)
        print("基础配置加载完成")
    
    def read_excel_schemes(self) -> List[Dict]:
        """从Excel文件读取方案"""
        df = pd.read_excel(self.excel_file)
        
        schemes = []
        for idx, row in df.iterrows():
            scheme = {
                'index': idx,
                'name': str(row.get('方案名称', f'方案{idx+1}')),
                'sources': []
            }
            
            for col in df.columns:
                if col in ['风电', '光伏', '光热', '水电', '火电', '储能', '抽水蓄能', '气电']:
                    value = row.get(col)
                    if pd.notna(value) and value > 0:
                        scheme['sources'].append({
                            'type': col,
                            'capacity': float(value)
                        })
            
            schemes.append(scheme)
        
        self.schemes = schemes
        print(f"成功读取 {len(schemes)} 个方案")
        return schemes
    
    def run_single_scheme(self, scheme: Dict) -> Dict:
        """运行单个方案"""
        scheme_name = scheme['name']
        scheme_index = scheme['index']
        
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
            config = copy.deepcopy(self.base_config)
            
            opt_config = config.get('optimization_config', {})
            power_sources = opt_config.get('power_sources', {})
            
            for source_key in power_sources:
                if 'enabled' in power_sources[source_key]:
                    power_sources[source_key]['enabled'] = False
            
            for source in scheme['sources']:
                source_key = source['type']
                if source_key in power_sources:
                    power_sources[source_key]['enabled'] = True
                    power_sources[source_key]['installed_capacity'] = source['capacity']
            
            config['optimization_config']['power_sources'] = power_sources
            
            temp_config_file = f'temp_config_{scheme_index}.json'
            with open(temp_config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            
            model = IntegratedModel(config_file=temp_config_file)
            model.run()
            
            result['success'] = True
            result['output_dir'] = config['output_config']['output_dir']
            result['runtime'] = time.time() - start_time
            
        except Exception as e:
            result['error'] = str(e)
            print(f"方案 {scheme_name} 运行失败: {e}")
        
        return result
    
    def run_all_schemes(self):
        """运行所有方案"""
        print(f"\n开始批量运行 {len(self.schemes)} 个方案...")
        print("=" * 60)
        
        results = []
        for scheme in self.schemes:
            print(f"\n运行方案 {scheme['index']+1}: {scheme['name']}")
            result = self.run_single_scheme(scheme)
            results.append(result)
            
            if result['success']:
                print(f"  ✓ 方案 {scheme['name']} 运行成功")
            else:
                print(f"  ✗ 方案 {scheme['name']} 运行失败: {result['error']}")
        
        print("\n批量运行完成!")
        return results
    
    def generate_summary_report(self, output_file: str = '批量处理结果汇总.xlsx'):
        """生成汇总报告"""
        print(f"\n正在生成汇总报告...")
        
        summary_data = []
        for result in self.schemes:
            summary_data.append({
                '方案名称': result['name'],
                '方案索引': result['index'] + 1,
                '运行状态': '成功' if result['success'] else '失败',
                '错误信息': result['error'] or '',
                '运行时间(秒)': result['runtime']
            })
        
        df_summary = pd.DataFrame(summary_data)
        
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            df_summary.to_excel(writer, index=False, sheet_name='汇总')
        
        print(f"汇总报告已保存到: {output_file}")


# ============================================================================
# 主程序 - IntegratedModel类
# ============================================================================

class IntegratedModel:
    """整合模型类"""
    
    def __init__(self, config_file='config.json'):
        self.config_file = config_file
        if os.path.isabs(config_file):
            self.config_dir = Path(config_file).parent
        else:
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
        """运行SOP模型,计算月尺度水电发电量"""
        print("\n" + "=" * 60)
        print("第一步:运行SOP模型计算月尺度水电发电量")
        print("=" * 60)
        
        start_time = time.time()
        
        sop_config = self.config['sop_config']
        
        sop_dir = Path(self.config_dir) / 'data'
        if not sop_dir.exists():
            raise FileNotFoundError(f"SOP数据目录不存在: {sop_dir}")
        
        original_dir = os.getcwd()
        try:
            os.chdir(sop_dir)
            
            global SOP_DATA_FILES, SOP_Z_dead, SOP_Z_normal, SOP_Z_control, SOP_Zstr
            global SOP_Zdead_storage, SOP_Znormal_storage, SOP_accuracy_storage
            global SOP_K1, SOP_qmin, SOP_qmax, SOP_Nfirm1, SOP_Nmax1
            global SOP_V_lower, SOP_V_upper
            
            SOP_DATA_FILES['inflow'] = os.path.basename(sop_config['data_files']['inflow_file'])
            SOP_DATA_FILES['lgZV'] = os.path.basename(sop_config['data_files']['lgZV_file'])
            SOP_DATA_FILES['lgZQ'] = os.path.basename(sop_config['data_files']['lgZQ_file'])
            
            SOP_Z_dead = sop_config['water_level_params']['Z_dead']
            SOP_Z_normal = sop_config['water_level_params']['Z_normal']
            SOP_Z_control = sop_config['water_level_params']['Z_control']
            SOP_Zstr = sop_config['water_level_params']['Zstr']
            
            SOP_Zdead_storage = sop_config['storage_params']['Zdead_storage']
            SOP_Znormal_storage = sop_config['storage_params']['Znormal_storage']
            SOP_accuracy_storage = sop_config['storage_params']['accuracy_storage']
            
            SOP_K1 = sop_config['power_station_params']['K1']
            SOP_qmin = sop_config['power_station_params']['qmin']
            SOP_qmax = sop_config['power_station_params']['qmax']
            SOP_Nfirm1 = sop_config['power_station_params']['Nfirm1']
            SOP_Nmax1 = sop_config['power_station_params']['Nmax1']
            
            SOP_V_lower = sop_config['power2water_params']['V_lower']
            SOP_V_upper = sop_config['power2water_params']['V_upper']
            
            coe_StorageEnergy, storage_results = calculate_available_storage(sop_config)
            
            sop_results, water_discard, water_hp, f_1, m, n = calculate_sop(coe_StorageEnergy, sop_config)
            
            monthly_power = sop_results[:, 4]
            
            negative_power_count = np.sum(monthly_power < 0)
            if negative_power_count > 0:
                print(f"\n警告: 检测到 {negative_power_count} 个月的出力为负数")
                print(f"   负数出力的月份: {np.where(monthly_power < 0)[0] + 1}")
                print(f"   负数出力的值: {monthly_power[monthly_power < 0]}")
                print(f"   正在将负数出力修正为0...")
                monthly_power = np.maximum(monthly_power, 0)
            
            monthly_hours = 30.4 * 24
            monthly_hydro_generation = monthly_power * monthly_hours
            
            if len(monthly_hydro_generation) > 12:
                monthly_hydro_generation = monthly_hydro_generation[:12]
                monthly_inflow = sop_results[:12, 0]
            else:
                monthly_inflow = sop_results[:, 0]
            
            if len(monthly_hydro_generation) != 12:
                raise ValueError(f"SOP计算结果不是12个月,而是{len(monthly_hydro_generation)}个月")
            
            elapsed_time = time.time() - start_time
            print(f"\nSOP计算完成!耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
            print(f"  月尺度水电发电量 (万kWH): {monthly_hydro_generation}")
            print(f"  月尺度入库流量 (m³/s): {monthly_inflow}")
            
            self.sop_results = sop_results
            
            return monthly_hydro_generation, monthly_inflow
            
        except Exception as e:
            print(f"\nSOP计算失败: {str(e)}")
            raise
        finally:
            os.chdir(original_dir)
    
    def process_seasonal_generation(self, monthly_hydro_generation):
        """第二步处理:按季节计算各电源的平均每日发电量"""
        print("\n" + "=" * 60)
        print("第二步:按季节计算各电源的平均每日发电量")
        print("=" * 60)
        
        start_time = time.time()
        
        opt_config = self.config.get('optimization_config', {})
        power_sources_config = opt_config.get('power_sources', {})
        
        print("\n1. 加载可再生能源8760小时出力数据...")
        wind_config = power_sources_config.get('wind', {})
        solar_config = power_sources_config.get('solar', {})
        csp_config = power_sources_config.get('csp', {})
        
        wind_enabled = wind_config.get('enabled', False)
        solar_enabled = solar_config.get('enabled', False)
        csp_enabled = csp_config.get('enabled', False)
        
        hourly_wind_power = np.zeros(8760)
        hourly_solar_power = np.zeros(8760)
        hourly_csp_power = None
        
        if wind_enabled:
            coefficient_file = wind_config.get('coefficient_file')
            if coefficient_file:
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"  从出力系数文件计算风电出力: {coefficient_file}")
                hourly_wind_power = DataLoader.load_power_from_coefficient_file(
                    file_path=coefficient_file,
                    installed_capacity=wind_config.get('installed_capacity', 0),
                    source_name="风电"
                )
            elif wind_config.get('use_sample_data', True):
                print("  使用示例数据生成8760小时风电出力...")
                sample_data = DataLoader.create_sample_data()
                hourly_wind_power = sample_data['wind_power']
        
        if solar_enabled:
            coefficient_file = solar_config.get('coefficient_file')
            if coefficient_file:
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"  从出力系数文件计算光伏出力: {coefficient_file}")
                hourly_solar_power = DataLoader.load_power_from_coefficient_file(
                    file_path=coefficient_file,
                    installed_capacity=solar_config.get('installed_capacity', 0),
                    source_name="光伏"
                )
            elif solar_config.get('use_sample_data', True):
                print("  使用示例数据生成8760小时光伏出力...")
                if 'wind_power' not in locals() or hourly_wind_power.sum() == 0:
                    sample_data = DataLoader.create_sample_data()
                    hourly_wind_power = sample_data['wind_power']
                sample_data = DataLoader.create_sample_data()
                hourly_solar_power = sample_data['solar_power']
        
        if csp_enabled:
            coefficient_file = csp_config.get('coefficient_file')
            if coefficient_file:
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"  从出力系数文件计算光热出力: {coefficient_file}")
                hourly_csp_power = DataLoader.load_power_from_coefficient_file(
                    file_path=coefficient_file,
                    installed_capacity=csp_config.get('installed_capacity', 0),
                    source_name="光热"
                )
            elif csp_config.get('use_sample_data', True):
                print("  使用示例数据生成8760小时光热出力...")
                sample_data = DataLoader.create_sample_data()
                hourly_csp_power = sample_data['solar_power'] * 0.8
                from scipy.ndimage import gaussian_filter1d
                hourly_csp_power = gaussian_filter1d(hourly_csp_power, sigma=2)
        
        print(f"   风电出力范围: {hourly_wind_power.min():.2f} - {hourly_wind_power.max():.2f} 万kW")
        print(f"   光伏出力范围: {hourly_solar_power.min():.2f} - {hourly_solar_power.max():.2f} 万kW")
        if hourly_csp_power is not None:
            print(f"   光热出力范围: {hourly_csp_power.min():.2f} - {hourly_csp_power.max():.2f} 万kW")
        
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
        
        print("\n3. 计算各季节的平均每日发电量...")
        
        transmission_curve_config = opt_config.get('transmission_curve_generation', {})
        thermal_utilization_rate = transmission_curve_config.get('thermal_utilization_rate', 0.32)
        print(f"   火电利用率: {thermal_utilization_rate} ({thermal_utilization_rate*100:.0f}%)")
        
        hourly_gas_power = None
        if gas_enabled:
            coefficient_file = gas_config.get('coefficient_file')
            if coefficient_file:
                if not os.path.isabs(coefficient_file):
                    coefficient_file = str(self.config_dir / coefficient_file)
                print(f"   从出力系数文件计算气电出力: {coefficient_file}")
                hourly_gas_power = DataLoader.load_power_from_coefficient_file(
                    file_path=coefficient_file,
                    installed_capacity=gas_installed_capacity,
                    source_name="气电"
                )
        
        result = SeasonalPowerGeneration.process_all_sources(
            monthly_hydro_generation=monthly_hydro_generation,
            hourly_wind_power=hourly_wind_power,
            hourly_solar_power=hourly_solar_power,
            thermal_installed_capacity=thermal_installed_capacity,
            power_sources_config=power_sources_config,
            season_type='four_seasons',
            thermal_utilization_rate=thermal_utilization_rate,
            hourly_csp_power=hourly_csp_power,
            hourly_gas_power=hourly_gas_power
        )
        
        print("\n计算结果:")
        print("-" * 60)
        
        season_names_map = {
            'spring': '春季',
            'summer': '夏季',
            'autumn': '秋季',
            'winter': '冬季'
        }
        
        clean_energy_by_season = {}
        for season, data in result.items():
            if season.startswith('_'):
                continue
            season_name = season_names_map.get(season, season)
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
            print(f"  清洁能源(水+风+光)总出力: {clean_energy:.2f} 万kWH/天")
        
        if clean_energy_by_season:
            max_clean_energy = max(clean_energy_by_season.values())
            high_clean_energy_seasons = [
                season for season, energy in clean_energy_by_season.items()
                if energy == max_clean_energy and energy > 0
            ]
            
            print("\n" + "-" * 60)
            print("清洁能源出力分析(基于原始输入数据):")
            print("  数据来源:")
            print("    - 风电: 8760小时风电出力数据")
            print("    - 光伏: 8760小时光伏出力数据")
            print("    - 水电: 月度水电发电量数据")
            print("  判断方法: 比较各季节的水电+风电+光伏平均每日发电量")
            print()
            
            for season, energy in clean_energy_by_season.items():
                season_name = season_names_map.get(season, season)
                status = "✓ 出力高" if season in high_clean_energy_seasons else ""
                print(f"  {season_name}: {energy:.2f} 万kWH/天 {status}")
            
            if high_clean_energy_seasons:
                season_names_list = [season_names_map.get(s, s) for s in high_clean_energy_seasons]
                print(f"\n  识别结果: {', '.join(season_names_list)}的清洁能源出力最高({max_clean_energy:.2f} 万kWH/天)")
                print(f"  这些季节的输电曲线将被增强(提高送电功率,延长出力高峰时长)")
                result['_clean_energy_high_seasons'] = high_clean_energy_seasons
            else:
                print("\n  所有季节的清洁能源出力为0或未启用")
                result['_clean_energy_high_seasons'] = []
        
        print("\n4. 保存结果到Excel...")
        output_dir = self.config_dir / 'output'
        output_dir.mkdir(exist_ok=True)
        output_file = output_dir / '季节发电量统计.xlsx'
        
        SeasonalPowerGeneration.save_to_excel(
            result=result,
            output_file=str(output_file),
            season_type='four_seasons'
        )
        
        print(f"   结果已保存到: {output_file}")
        
        elapsed_time = time.time() - start_time
        print(f"\n第二步处理完成,耗时: {elapsed_time:.2f}秒")
        
        result['wind_power'] = hourly_wind_power
        result['solar_power'] = hourly_solar_power
        result['csp_power'] = hourly_csp_power
        
        return result
    
    def process_transmission_curve(self, seasonal_generation_result):
        """第三步处理:确定输电曲线"""
        print("\n1. 加载负荷数据...")
        
        opt_config = self.config.get('optimization_config', {})
        transmission_config = opt_config.get('transmission_curve', {})
        load_data_file = opt_config.get('load_data_file', 'data/负荷数据.xlsx')
        
        if not os.path.exists(load_data_file):
            print(f"  警告: 负荷数据文件不存在: {load_data_file}")
            return None
        
        try:
            load_data = pd.read_excel(load_data_file)
            print(f"  [成功] 已加载负荷数据,行数: {len(load_data)}")
        except Exception as e:
            print(f"  [失败] 加载负荷数据失败: {e}")
            return None
        
        print("\n2. 生成8760小时输电曲线...")
        
        try:
            hourly_transmission_curve = self._generate_hourly_transmission_curve(load_data, transmission_config)
            print(f"  [成功] 生成8760小时输电曲线,形状: {hourly_transmission_curve.shape}")
        except Exception as e:
            print(f"  [失败] 生成输电曲线失败: {e}")
            import traceback
            traceback.print_exc()
            return None
        
        print("\n3. 生成季节性曲线...")
        
        try:
            seasonal_curves = self._generate_seasonal_curves(load_data, transmission_config)
            print(f"  [成功] 生成季节性曲线,包含季节: {list(seasonal_curves.keys())}")
        except Exception as e:
            print(f"  [失败] 生成季节性曲线失败: {e}")
            import traceback
            traceback.print_exc()
            seasonal_curves = None
        
        print("  输电曲线确定完成!")
        
        result = {
            'load_data': load_data,
            'transmission_config': transmission_config,
            'seasonal_generation': seasonal_generation_result,
            'hourly_transmission_curve': hourly_transmission_curve,
            'seasonal_curves': seasonal_curves
        }
        
        return result
    
    def _generate_hourly_transmission_curve(self, load_data, transmission_config):
        """生成8760小时输电曲线"""
        if 'use_load_data' not in transmission_config or not transmission_config['use_load_data']:
            return None
        
        max_load = transmission_config.get('max_load', 7600)
        summer_factors = transmission_config.get('summer_load_factors', '0.925,0.87,0.84,0.82,0.78,0.75,0.74,0.73,0.76,0.83,0.89,0.94,0.95,0.98,0.984,0.98,0.97,0.96,0.92,0.91,0.98,1.0,0.99,0.95')
        winter_factors = transmission_config.get('winter_load_factors', '0.67,0.62,0.6,0.57,0.555,0.55,0.57,0.62,0.76,0.86,0.96,1.0,0.96,0.93,0.91,0.91,0.93,0.98,0.99,1.0,0.97,0.93,0.85,0.75')
        
        summer_factors_list = [float(x) for x in summer_factors.split(',')]
        winter_factors_list = [float(x) for x in winter_factors.split(',')]
        
        hourly_curve = []
        for day in range(365):
            month = (day % 12) + 1
            if month in [6, 7, 8]:
                factors = summer_factors_list
            else:
                factors = winter_factors_list
            
            for hour in range(24):
                factor_idx = hour
                if factor_idx >= len(factors):
                    factor_idx = len(factors) - 1
                hourly_value = max_load * factors[factor_idx]
                hourly_curve.append(hourly_value)
        
        return np.array(hourly_curve)
    
    def _generate_seasonal_curves(self, load_data, transmission_config):
        """生成季节性曲线"""
        if 'use_load_data' not in transmission_config or not transmission_config['use_load_data']:
            return None
        
        max_load = transmission_config.get('max_load', 7600)
        summer_factors = transmission_config.get('summer_load_factors', '0.925,0.87,0.84,0.82,0.78,0.75,0.74,0.73,0.76,0.83,0.89,0.94,0.95,0.98,0.984,0.98,0.97,0.96,0.92,0.91,0.98,1.0,0.99,0.95')
        winter_factors = transmission_config.get('winter_load_factors', '0.67,0.62,0.6,0.57,0.555,0.55,0.57,0.62,0.76,0.86,0.96,1.0,0.96,0.93,0.91,0.91,0.93,0.98,0.99,1.0,0.97,0.93,0.85,0.75')
        
        summer_factors_list = [float(x) for x in summer_factors.split(',')]
        winter_factors_list = [float(x) for x in winter_factors.split(',')]
        
        seasonal_curves = {
            'summer': np.array(summer_factors_list) * max_load,
            'winter': np.array(winter_factors_list) * max_load
        }
        
        return seasonal_curves
    
    def run_optimization(self, transmission_curve_result, seasonal_generation_result):
        """第四步处理:模拟运行(优化调度)"""
        print("\n1. 初始化优化模型...")
        
        opt_config = self.config.get('optimization_config', {})
        power_sources_config = opt_config.get('power_sources', {})
        reservoir_params = opt_config.get('reservoir_params', {})
        
        # 从seasonal_generation_result中提取风电和光伏数据
        wind_power = None
        solar_power = None
        
        if seasonal_generation_result and 'wind_power' in seasonal_generation_result:
            wind_power = seasonal_generation_result['wind_power']
        if seasonal_generation_result and 'solar_power' in seasonal_generation_result:
            solar_power = seasonal_generation_result['solar_power']
        
        # 从transmission_curve_result中提取输电曲线
        hourly_transmission_curve = None
        seasonal_curves = None
        
        if transmission_curve_result:
            if 'hourly_transmission_curve' in transmission_curve_result:
                hourly_transmission_curve = transmission_curve_result['hourly_transmission_curve']
            if 'seasonal_curves' in transmission_curve_result:
                seasonal_curves = transmission_curve_result['seasonal_curves']
        
        # 获取调度优先级
        dispatch_priority = opt_config.get('dispatch_priority', None)
        curve_type = opt_config.get('typical_day_curve', {}).get('curve_type', 'three_segment')
        
        try:
            optimizer = MultiSourceOptimization(
                power_sources_config=power_sources_config,
                monthly_hydro_generation=None,
                monthly_inflow=None,
                wind_power=wind_power,
                solar_power=solar_power,
                csp_power=None,
                reservoir_params=reservoir_params if 'hydro' in power_sources_config and power_sources_config['hydro'].get('enabled', False) else None,
                typical_day_curve=None,
                seasonal_curves=seasonal_curves,
                hourly_transmission_curve=hourly_transmission_curve,
                curve_type=curve_type,
                dispatch_priority=dispatch_priority
            )
            print("  [成功] 优化模型初始化完成")
        except Exception as e:
            print(f"  [失败] 优化模型初始化失败: {e}")
            import traceback
            traceback.print_exc()
            return None
        
        print("\n2. 运行优化调度...")
        
        try:
            optimization_result = optimizer.optimize()
            print("  [成功] 优化调度完成")
            if optimization_result is not None and 'results_df' in optimization_result:
                print(f"  优化结果行数: {len(optimization_result['results_df'])}")
            else:
                print("  警告: 优化结果为None或缺少results_df")
        except Exception as e:
            print(f"  [失败] 优化调度失败: {e}")
            import traceback
            traceback.print_exc()
            return None
        
        return optimization_result
    
    def calculate_economic_indicators(self, optimization_result):
        """第五步处理:计算经济指标"""
        print("\n1. 准备经济指标计算...")
        
        if optimization_result is None:
            print("  警告: 优化结果为None,无法计算经济指标")
            return None
        
        if not isinstance(optimization_result, dict) or 'results_df' not in optimization_result:
            print("  警告: 优化结果格式不正确,无法计算经济指标")
            return None
        
        results_df = optimization_result['results_df']
        
        if not isinstance(results_df, pd.DataFrame) or len(results_df) == 0:
            print("  警告: 优化结果为空,无法计算经济指标")
            return None
        
        opt_config = self.config.get('optimization_config', {})
        power_sources_config = opt_config.get('power_sources', {})
        output_config = self.config.get('output_config', {})
        economic_config = output_config.get('economic_config', {})
        
        print("\n2. 计算经济指标...")
        
        try:
            economic_results = calculate_economic_indicators(
                power_sources_config=power_sources_config,
                results_df=results_df,
                coal_price_recv=economic_config.get('coal_price_recv', 0.45),
                initial_tariff=economic_config.get('initial_tariff', 0.30),
                irr_target=economic_config.get('irr_target', 0.065),
                capex=economic_config.get('capex', None),
                opex=economic_config.get('opex', None),
                fuel=economic_config.get('fuel', None),
                vat_rate=economic_config.get('vat_rate', 0.13),
                vat_surcharge=economic_config.get('vat_surcharge', 0.12),
                income_tax_rate=economic_config.get('income_tax_rate', 0.25),
                equity_ratio=economic_config.get('equity_ratio', 0.20),
                loan_years=economic_config.get('loan_years', 20),
                loan_rate=economic_config.get('loan_rate', 0.045),
                n_years=economic_config.get('n_years', 30),
                residual_rate=economic_config.get('residual_rate', 0.05)
            )
            print("  [成功] 经济指标计算完成")
        except Exception as e:
            print(f"  [失败] 经济指标计算失败: {e}")
            import traceback
            traceback.print_exc()
            return None
        
        return economic_results
    
    def run(self):
        """运行完整的整合流程"""
        print("=" * 60)
        print("水风光互补系统整合程序")
        print("=" * 60)
        
        total_start_time = time.time()
        step_times = {}
        
        try:
            opt_config = self.config.get('optimization_config', {})
            power_sources_config = opt_config.get('power_sources', {})
            hydro_enabled = power_sources_config.get('hydro', {}).get('enabled', True)
            
            monthly_hydro_generation = None
            monthly_inflow = None
            
            if hydro_enabled:
                step_start = time.time()
                monthly_hydro_generation, monthly_inflow = self.run_sop_model()
                step_times['SOP模型'] = time.time() - step_start
            else:
                print("\n" + "=" * 60)
                print("水电未启用,跳过SOP模型计算")
                print("=" * 60)
                monthly_hydro_generation = np.zeros(12)
                monthly_inflow = np.zeros(12)
            
            step_start = time.time()
            seasonal_generation_result = self.process_seasonal_generation(monthly_hydro_generation)
            step_times['第二步处理'] = time.time() - step_start
            
            print("\n" + "=" * 60)
            print("第三步:确定输电曲线")
            print("=" * 60)
            
            step_start = time.time()
            transmission_curve_result = self.process_transmission_curve(seasonal_generation_result)
            step_times['第三步处理'] = time.time() - step_start
            
            print("\n" + "=" * 60)
            print("第四步:模拟运行(优化调度)")
            print("=" * 60)
            
            step_start = time.time()
            optimization_result = self.run_optimization(transmission_curve_result, seasonal_generation_result)
            step_times['第四步处理'] = time.time() - step_start
            
            print("\n" + "=" * 60)
            print("第五步:计算经济指标")
            print("=" * 60)
            
            step_start = time.time()
            economic_result = self.calculate_economic_indicators(optimization_result)
            step_times['第五步处理'] = time.time() - step_start
            
            print("\n" + "=" * 60)
            print("第六步:保存结果和生成图表")
            print("=" * 60)
            
            output_config = self.config['output_config']
            output_dir = output_config['output_dir']
            
            os.makedirs(output_dir, exist_ok=True)
            print(f"\n输出目录: {output_dir}")
            
            print("\n保存优化结果...")
            output_file = os.path.join(output_dir, 'optimization_results.xlsx')
            
            if optimization_result is not None and isinstance(optimization_result, dict) and 'results_df' in optimization_result:
                results_df = optimization_result['results_df']
                if isinstance(results_df, pd.DataFrame) and len(results_df) > 0:
                    with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
                        results_df.to_excel(writer, index=False, sheet_name='详细结果')
                    print(f"  优化结果已保存: {output_file}")
                else:
                    print(f"  警告: 优化结果格式不正确或为空,跳过保存")
            else:
                print(f"  警告: 优化结果为None或格式不正确,跳过保存")
            
            if output_config.get('generate_plots', False):
                print("\n生成图表...")
                try:
                    if optimization_result is not None and isinstance(optimization_result, dict) and 'results_df' in optimization_result:
                        results_df = optimization_result['results_df']
                        visualizer = ResultVisualizer(results_df)
                        
                        output_dir = output_config['output_dir']
                        
                        print("\n  生成出力堆积图...")
                        visualizer.plot_stacked_power(save_path=os.path.join(output_dir, 'stacked_power_30days.png'))
                        
                        print("\n  生成日模式图...")
                        visualizer.plot_daily_pattern(save_path=os.path.join(output_dir, 'daily_pattern.png'))
                        
                        print("\n  生成月度汇总图...")
                        visualizer.plot_monthly_summary(save_path=os.path.join(output_dir, 'monthly_summary.png'))
                        
                        print("\n  生成季节典型日图...")
                        visualizer.plot_all_seasons(save_dir=output_dir)
                    else:
                        print("  警告: 优化结果为空或格式不正确,跳过图表生成")
                    
                    print("  图表生成完成!")
                except Exception as e:
                    print(f"  警告: 图表生成失败: {e}")
                    import traceback
                    traceback.print_exc()
            
            economic_results = None
            economic_config = output_config.get('economic_config', {})
            
            if economic_result is not None and output_config.get('calculate_economic_indicators', True):
                print("  计算经济指标...")
                try:
                    economic_results = economic_result
                    
                    irr_target_achieved = economic_results.get('irr_target_achieved', True)
                    tariff = economic_results.get('tariff')
                    if tariff is not None:
                        print(f"    最终上网电价: {tariff:.4f} 元/kWh")
                    else:
                        tariff_max = economic_config.get('coal_price_recv', 0.45) * 1.20
                        print(f"    最终上网电价: {tariff_max:.4f} 元/kWh (电价上限,无法达到目标IRR)")
                    print(f"    内部收益率(IRR): {economic_results['irr']*100:.2f}%")
                    if economic_results.get('payback_period'):
                        print(f"    投资回收期: {economic_results['payback_period']:.2f} 年")
                    print(f"    总投资: {economic_results['total_investment']:.2f} 亿元")
                    print(f"    年上网电量: {economic_results['annual_generation']/10000:.2f} 亿kWh")
                    print(f"    弃电率: {economic_results['curtailment_rate']*100:.2f}%")
                    
                except Exception as e:
                    print(f"    警告: 计算经济指标失败: {e}")
                    import traceback
                    traceback.print_exc()
            
            elapsed_time = time.time() - total_start_time
            
            print("\n" + "=" * 60)
            print("整合程序运行完成!")
            print("=" * 60)
            print(f"\n【运行时间统计】")
            print(f"  总运行时间: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
            print(f"\n  各步骤耗时:")
            for step_name, step_time in step_times.items():
                percentage = (step_time / elapsed_time) * 100
                print(f"    {step_name}: {step_time:.2f}秒 ({percentage:.1f}%)")
            print(f"\n所有结果已保存到: {output_dir}/")
            
        except Exception as e:
            print("\n" + "=" * 60)
            print(f"程序运行失败: {str(e)}")
            print("=" * 60)
            import traceback
            traceback.print_exc()
            raise


def main():
    """主函数"""
    config_file = 'config.json'
    if not os.path.exists(config_file):
        print(f"错误: 配置文件不存在: {config_file}")
        print("请确保 config.json 文件在当前目录下")
        return
    
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        batch_config = config.get('batch_config', {})
        excel_file = batch_config.get('excel_file', '').strip()
        
        if excel_file:
            print("=" * 60)
            print("检测到批量处理配置,进入批量处理模式")
            print("=" * 60)
            print(f"Excel文件: {excel_file}")
            
            if not os.path.isabs(excel_file):
                excel_file = str(Path(config_file).parent / excel_file)
            
            if not os.path.exists(excel_file):
                print(f"错误: Excel文件不存在: {excel_file}")
                print("请检查文件路径是否正确")
                return
            
            output_file = batch_config.get('output_file') or ''
            output_file = output_file.strip() if output_file else ''
            if not output_file:
                output_file = '批量处理结果汇总.xlsx'
            
            processor = BatchProcessor(
                config_file=config_file,
                excel_file=excel_file
            )
            
            processor.load_base_config()
            schemes = processor.read_excel_schemes()
            print(f"\n成功读取 {len(schemes)} 个方案\n")
            
            processor.run_all_schemes()
            
            print("\n正在生成汇总报告...")
            processor.generate_summary_report(output_file=output_file)
            
            print("\n" + "=" * 60)
            print("批量处理完成!")
            print("=" * 60)
            print(f"汇总报告已保存到: {output_file}")
            
        else:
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
