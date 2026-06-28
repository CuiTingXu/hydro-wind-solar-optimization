"""
整合的水风光储互补系统优化程序
适用于水电站SOP计算、输电曲线确定、模拟运行和经济计算
所有参数集中在程序前部，方便测试和修改
"""

import numpy as np
import pandas as pd
import numpy_financial as nf
from scipy.optimize import linprog
from typing import Dict, List, Tuple, Optional
import warnings
warnings.filterwarnings('ignore')

# ============================================================================
# 内置函数定义区域 - 所有依赖函数都在这里定义
# ============================================================================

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


def _get_Nmax1():
    """
    获取Nmax1值，返回默认值2600.0 MW
    """
    return 2600.0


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
    
    # MATLAB: chazhi1(zv(:,1), zv(:,2), z1) - 用水位插值得到库容
    V1 = chazhi1(zv[:, 0], zv[:, 1], z1)
    V2 = chazhi1(zv[:, 0], zv[:, 1], z2)
    V = (V1 + V2) / 2
    
    # 假设来流量为0，仅计算库容变化对应的流量
    # 如果水位下降（V2 < V1），库容减少，这部分库容会通过发电机流下产生电力
    # 流量 = 库容变化量（取绝对值，因为无论水位上升还是下降，用于发电的都是正的流量）
    V_change = abs(V2 - V1)
    flow = V_change * 1e8 / (30.4 * 24 * 3600)
    
    q_dis = 0
    q = flow
    q_ele = q
    
    # MATLAB: chazhi1(zv(:,2), zv(:,1), V) - 用库容插值得到水位
    # MATLAB: chazhi1(zq(:,2), zq(:,1), q) - 用泄流插值得到尾水位
    h_ele1 = chazhi1(zv[:, 1], zv[:, 0], V) - chazhi1(zq[:, 1], zq[:, 0], q)
    
    # 确保水头非负
    if h_ele1 < 0:
        h_ele1 = max(0, chazhi1(zv[:, 1], zv[:, 0], V) - chazhi1(zq[:, 1], zq[:, 0], 0))
    
    # 获取 Nmax1，如果无法获取则使用默认值
    Nmax1 = _get_Nmax1()
    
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
    
    # MATLAB: chazhi1(zv(:,2), zv(:,1), V) - 用库容插值得到水位
    # MATLAB: chazhi1(zq(:,2), zq(:,1), q) - 用泄流插值得到尾水位
    h_ele1 = chazhi1(zv[:, 1], zv[:, 0], V) - chazhi1(zq[:, 1], zq[:, 0], q)
    
    # 确保水头非负
    if h_ele1 < 0:
        h_ele1 = max(0, chazhi1(zv[:, 1], zv[:, 0], V) - chazhi1(zq[:, 1], zq[:, 0], 0))
    
    # 获取 Nmax1
    Nmax1 = _get_Nmax1()
    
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
    
    # 获取 Nmax1
    Nmax1 = _get_Nmax1()
    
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
        
        # MATLAB: chazhi1(ZV(:,2), ZV(:,1), 0.5*(Vstr+Vend)) - 用库容插值得到水位
        # MATLAB: chazhi1(ZQ(:,2), ZQ(:,1), q) - 用泄流插值得到尾水位
        Z_upper = chazhi1(ZV[:, 1], ZV[:, 0], 0.5 * (Vstr + Vend))
        Z_lower = chazhi1(ZQ[:, 1], ZQ[:, 0], q)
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

# ============================================================================
# 参数配置区域 - 所有参数集中在此，方便修改
# ============================================================================

# 数据文件路径
DATA_FILES = {
    'inflow': 'inflow.txt',           # 来流数据
    'lgZV': 'lgZV.txt',                # 水位-库容曲线
    'lgZQ': 'lgZQ.txt'                 # 尾水位-泄流曲线
}

# 输出文件路径
OUTPUT_FILE = 'SOP_Results.xlsx'      # 结果输出Excel文件

# 水位参数
Z_dead = 2950      # 死水位 (m)
Z_normal = 2990    # 正常蓄水位 (m)
Z_control = 2990   # 控制水位 (m)
Zstr = 2975        # 初始水位 (m)

# AvailableStorage计算参数
Zdead_storage = 2950   # 死水位（用于蓄能曲线计算）
Znormal_storage = 2990 # 正常蓄水位（用于蓄能曲线计算）
accuracy_storage = 0.1  # 蓄能曲线计算精度 (m)

# 水电站参数
K1 = 8.5           # N1综合出力系数
qmin = 113.4       # 最小发电流量 (m³/s)
qmax = 6000        # 最大发电流量 (m³/s)
Nfirm1 = 412.8     # N1保证出力 (MW)
Nmax1 = 2600.0     # N1装机容量 (MW)

# Power2Water参数
V_lower = 26.38    # 最小库容 (亿m³)
V_upper = 44.74    # 最大库容 (亿m³)

# ============================================================================
# 主要计算函数定义区域
# ============================================================================

def calculate_available_storage():
    """
    计算水库蓄能曲线并保存系数
    """
    print("=" * 60)
    print("步骤1: 计算水库蓄能曲线")
    print("=" * 60)
    
    IntervalNum = int((Znormal_storage - Zdead_storage) / accuracy_storage)
    
    # 加载数据
    zv = np.loadtxt(DATA_FILES['lgZV'])  # 水位-库容曲线
    zq = np.loadtxt(DATA_FILES['lgZQ'])  # 尾水位-泄流曲线
    
    results = np.zeros((IntervalNum, 8))  # 储存调度结果
    E1 = 0
    
    for ii in range(IntervalNum):
        z1 = Zdead_storage + accuracy_storage * ii  # 时段初水位
        z2 = Zdead_storage + accuracy_storage * (ii + 1)  # 时段末水位
        Nt, q_ele, q_dis, h_ele = cal_storage(z1, z2, zv, zq)  # 计算各区间库容出力
        
        E2 = Nt * 30.4 * 24 / 1e4 + E1  # Nt是MW，乘以30.4*24得到MWh，再除以1e4得到亿kWh
        results[ii, 0] = Nt  # 出力 (MW)
        results[ii, 1] = Nt * 30.4 * 24 / 1e4  # 当前时段发电量 (亿kWh)
        results[ii, 2] = E2  # 累计发电量
        results[ii, 3] = z2  # 末水位
        # MATLAB: chazhi1(zv(:,1), zv(:,2), z2) - 用水位插值得到库容
        results[ii, 4] = chazhi1(zv[:, 0], zv[:, 1], z2)  # 末库容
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


def calculate_sop(coe_StorageEnergy):
    """
    标准简化运行策略SOP计算
    
    参数:
        coe_StorageEnergy: 蓄能曲线拟合系数（从calculate_available_storage()获取）
    """
    print("="  * 60)
    print("步骤2: 计算SOP运行策略")
    print(f"数据年份范围: 2035-2065年（30年）")
    print("=" * 60)
    
    # 加载数据
    inflow = np.loadtxt(DATA_FILES['inflow'])  # 来流
    lgZV = np.loadtxt(DATA_FILES['lgZV'])
    lgZQ = np.loadtxt(DATA_FILES['lgZQ'])
    
    # 处理inflow的维度：支持30年×12月=360个月的数据
    if inflow.ndim == 1:
        # 如果是1维数组，检查长度
        if len(inflow) == 12:
            # 12个值：1年数据，重塑为(1, 12)
            inflow = inflow.reshape(1, -1)
            print("检测到1年数据（12个月）")
        elif len(inflow) == 360:
            # 360个值：30年数据，重塑为(30, 12)
            inflow = inflow.reshape(30, 12)
            print("检测到30年数据（360个月）")
        else:
            # 其他长度，尝试按有12月划分
            if len(inflow) % 12 == 0:
                years = len(inflow) // 12
                inflow = inflow.reshape(years, 12)
                print(f"检测到{years}年数据（{len(inflow)}个月）")
            else:
                raise ValueError(f"无法处理的数据长度: {len(inflow)}，应为12的倍数")
        m, n = inflow.shape
    else:
        # 2维数组，直接使用
        m, n = inflow.shape
        print(f"检测到{m}年数据（{m*n}个月）")
    
    inflow_series = inflow.T.reshape(m * n, 1).flatten()
    steps = m * n
    
    # MATLAB: chazhi1(lgZV(:,1), lgZV(:,2), Z_dead) - 用水位插值得到库容
    V_dead = chazhi1(lgZV[:, 0], lgZV[:, 1], Z_dead)
    
    Lb = Z_dead * np.ones(steps + 1)
    Ub = Z_normal * np.ones(steps + 1)
    
    for num in range(1, m + 1):
        # MATLAB: Ub(12*num-6:12*num-1) 对应 Python: Ub[12*num-7:12*num-1]
        start_idx = 12 * num - 7  # 12*num-6-1 (MATLAB索引从1开始，Python从0开始)
        end_idx = 12 * num - 1
        if start_idx < len(Ub) and end_idx < len(Ub):
            Ub[start_idx:end_idx + 1] = Z_control
    
    # MATLAB: chazhi1(lgZV(:,1), lgZV(:,2), Z_normal)
    Vnormal = chazhi1(lgZV[:, 0], lgZV[:, 1], Z_normal)
    
    Nfirm = Nfirm1  # 只考虑N1的保证出力
    
    # 使用传入的系数（不再从文件加载）
    
    # 约束1：保证出力
    Limit1 = Nfirm * np.ones(steps)
    
    # 约束2：保证出力+正常水位对应出力
    # 处理coe_StorageEnergy的维度（可能是1D或2D）
    if coe_StorageEnergy.ndim == 1:
        coeff = coe_StorageEnergy
    else:
        coeff = coe_StorageEnergy[0, :] if coe_StorageEnergy.shape[0] > 0 else coe_StorageEnergy.flatten()
    
    # 只计算N1在正常水位时的出力
    # coeff拟合的是亿kWh，需要转换为MW：亿kWh * 1e5 / (30.4*24) = MW
    Nnormal = np.polyval(coeff, Vnormal) * 1e5 / (30.4 * 24)  # 转换为MW
    if Nnormal > Nmax1:
        Nnormal = Nmax1
    Limit2 = (Nnormal + Nfirm) * np.ones(steps)
    
    # 预分配内存
    results = np.zeros((m * n, 6))  # 减少列数：来流、发电流量、弃水流量、发电水头、出力、末水位
    q = np.zeros(m * n)
    P = np.zeros(m * n)
    position = np.zeros(m * n)
    
    # 实际计算
    # MATLAB: chazhi1(lgZV(:,1), lgZV(:,2), Zstr)
    V1 = chazhi1(lgZV[:, 0], lgZV[:, 1], Zstr)
    
    for ii in range(steps):
        # 只计算N1的潜在出力
        # coeff拟合的是亿kWh，需要转换为MW：亿kWh * 1e5 / (30.4*24) = MW
        Nhp1 = np.polyval(coeff, V1 + inflow_series[ii] * 3600 * 24 * 30.4 / 1e8) * 1e5 / (30.4 * 24)  # 转换为MW
        if Nhp1 > Nmax1:
            Nhp1 = Nmax1
        
        Nhp = Nhp1
        Nsum = Nhp
        
        if Nsum <= Limit1[ii]:
            position[ii] = 1
            V2 = V_dead
            q_ele, q_dis = cal_output_SOP(lgZV, lgZQ, V1, inflow_series[ii], V2)
        elif Limit1[ii] < Nsum <= Limit2[ii]:
            position[ii] = 2
            P[ii] = Nfirm
            q_ele, q_dis = Power2Water(lgZV, lgZQ, V1, inflow_series[ii], P[ii], V_lower, V_upper)
        elif Nsum > Limit2[ii]:
            position[ii] = 3
            V2 = Vnormal
            q_ele, q_dis = cal_output_SOP(lgZV, lgZQ, V1, inflow_series[ii], V2)
        
        q = q_ele + q_dis
        V2 = V1 + (inflow_series[ii] - q_ele - q_dis) * 3600 * 24 * 30.4 / 1e8
        # MATLAB: chazhi1(lgZV(:,2), lgZV(:,1), 0.5*(V2+V1)) - 用库容插值得到水位
        Z_upper = chazhi1(lgZV[:, 1], lgZV[:, 0], 0.5 * (V2 + V1))
        # MATLAB: chazhi1(lgZQ(:,2), lgZQ(:,1), q) - 用泄流插值得到尾水位
        Z_lower = chazhi1(lgZQ[:, 1], lgZQ[:, 0], q)
        h_ele = Z_upper - Z_lower
        
        # 确保发电流量和水头非负
        if q_ele < 0:
            q_ele = 0
        if h_ele < 0:
            # 如果水头为负（异常情况），设置为最小水头或0
            h_ele = max(0, Z_upper - chazhi1(lgZQ[:, 1], lgZQ[:, 0], 0))
        
        P1 = K1 * q_ele * h_ele / 1000  # 除以1000得到MW
        
        # 确保出力非负
        if P1 < 0:
            P1 = 0
            q_ele = 0
            q_dis = q
        if P1 >= Nmax1:
            P1 = Nmax1
            if h_ele > 0:
                q_ele = P1 * 1e3 / (K1 * h_ele)  # P1是MW，乘以1e3得到kW用于计算
                q_dis = q - q_ele
            else:
                q_ele = 0
                q_dis = q
        
        results[ii, 0] = inflow_series[ii]  # 来流径流
        results[ii, 1] = q_ele  # 发电流量
        results[ii, 2] = q_dis  # 弃水流量
        results[ii, 3] = h_ele  # 发电水头
        results[ii, 4] = P1  # 水电站出力
        # MATLAB: chazhi1(lgZV(:,2), lgZV(:,1), V2) - 用库容插值得到水位
        results[ii, 5] = chazhi1(lgZV[:, 1], lgZV[:, 0], V2)  # 水库末水位
        
        V1 = V2  # 更新初始库容
    
    # 计算发电量（按年度平均）
    water_discard = np.mean(results[:, 2]) * 30.4 * 24 * 3600 / 1e8  # 平均弃水 (亿m³)
    water_hp = np.mean(results[:, 1]) * 30.4 * 24 * 3600 / 1e8  # 平均发电水量 (亿m³)
    f_1 = np.mean(results[:, 4]) * 1e3 * m * 12 * 30.4 * 24 / 1e8  # 水电站总发电量 (亿kWh)，m年×12月
    
    print("计算完成！")
    print(f"计算时间范围: {m}年 × {n}月 = {m*n}个时段")
    print(f"平均弃水量: {water_discard:.2f} 亿立方米")
    print(f"平均发电水量: {water_hp:.2f} 亿立方米")
    print(f"水电站总发电量: {f_1:.2f} 亿kWh ({m}年)\n")
    
    return results, water_discard, water_hp, f_1, m, n


def save_results_to_excel(sop_results, water_discard, water_hp, f_1, m, n, coe_StorageEnergy):
    """
    将计算结果保存到Excel文件
    
    参数:
    - sop_results: SOP计算结果数组 (m*n, 6)
    - water_discard: 平均弃水量
    - water_hp: 平均发电水量
    - f_1: 总发电量
    - m: 年数 (30年)
    - n: 每年月数 (12月)
    - coe_StorageEnergy: 蓄能曲线系数
    """
    print("=" * 60)
    print("保存结果到Excel文件")
    print("=" * 60)
    
    # 创建Excel写入器
    with pd.ExcelWriter(OUTPUT_FILE, engine='openpyxl') as writer:
        # 1. 保存SOP详细计算结果（增加年份和月份列）
        # 生成年份和月份列
        years = []
        months = []
        for year_idx in range(m):
            for month_idx in range(n):
                years.append(2035 + year_idx)  # 从2035年开始
                months.append(month_idx + 1)   # 月份1-12
        
        df_results = pd.DataFrame(sop_results, 
                                  columns=['来流径流(m³/s)', '发电流量(m³/s)', '弃水流量(m³/s)', 
                                          '发电水头(m)', '水电站出力(MW)', '水库末水位(m)'])
        # 添加年份和月份列
        df_results.insert(0, '月份', months)
        df_results.insert(0, '年份', years)
        df_results.index = range(1, len(df_results) + 1)
        df_results.index.name = '时段'
        df_results.to_excel(writer, sheet_name='SOP详细结果', index=True)
        
        # 2. 保存汇总结果
        summary_data = {
            '指标': ['计算年数', '平均弃水量(亿立方米)', '平均发电水量(亿立方米)', '水电站总发电量(亿kWh)'],
            '数值': [f'{m}年 (2035-{2034+m})', water_discard, water_hp, f_1]
        }
        df_summary = pd.DataFrame(summary_data)
        df_summary.to_excel(writer, sheet_name='汇总结果', index=False)
        
        # 3. 保存蓄能曲线系数
        coe_df = pd.DataFrame({
            '系数项': ['二次项系数', '一次项系数', '常数项'],
            '数值': [coe_StorageEnergy[0], coe_StorageEnergy[1], coe_StorageEnergy[2]]
        })
        coe_df.to_excel(writer, sheet_name='蓄能曲线系数', index=False)
        
        # 4. 保存参数配置
        params_data = {
            '参数名称': ['死水位(m)', '正常蓄水位(m)', '控制水位(m)', '初始水位(m)',
                       'N1综合出力系数', '最小发电流量(m³/s)', '最大发电流量(m³/s)',
                       'N1保证出力(MW)', 'N1装机容量(MW)', '最小库容(亿m³)', '最大库容(亿m³)'],
            '参数值': [Z_dead, Z_normal, Z_control, Zstr,
                     K1, qmin, qmax, Nfirm1, Nmax1, V_lower, V_upper]
        }
        df_params = pd.DataFrame(params_data)
        df_params.to_excel(writer, sheet_name='参数配置', index=False)
    
    print(f"结果已保存到: {OUTPUT_FILE}")
    print(f"  - Sheet1: SOP详细结果 (共{len(sop_results)}个时段，{m}年×{n}月)")
    print(f"  - Sheet2: 汇总结果 ({m}年数据，2035-{2034+m}年)")
    print(f"  - Sheet3: 蓄能曲线系数")
    print(f"  - Sheet4: 参数配置\n")


def main():
    """
    主函数 - 整合AvailableStorage和SOP计算
    """
    print("\n" + "=" * 60)
    print("水电站SOP运行策略计算程序")
    print("=" * 60 + "\n")
    
    # 步骤1: 计算蓄能曲线
    try:
        coe_StorageEnergy, storage_results = calculate_available_storage()
    except Exception as e:
        print(f"错误: 计算蓄能曲线时出错 - {e}")
        return None
    
    # 步骤2: 计算SOP运行策略（直接使用步骤1的系数）
    try:
        sop_results, water_discard, water_hp, f_1, m, n = calculate_sop(coe_StorageEnergy)
        
        # 步骤3: 保存结果到Excel
        save_results_to_excel(sop_results, water_discard, water_hp, f_1, m, n, coe_StorageEnergy)
        
        print("=" * 60)
        print("所有计算完成！")
        print("=" * 60)
        return sop_results, water_discard, water_hp, f_1
    except Exception as e:
        print(f"错误: 计算SOP时出错 - {e}")
        import traceback
        traceback.print_exc()
        return None


if __name__ == '__main__':
    results = main()