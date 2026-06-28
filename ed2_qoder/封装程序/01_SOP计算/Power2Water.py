"""
功率转水量函数 - 根据目标功率计算发电流量和弃水流量
只计算N1（水电站）
"""
import numpy as np
from chazhi1 import chazhi1


def _get_Nmax1():
    """
    从 main 模块获取 Nmax1 值，如果无法获取则使用默认值 260.0
    """
    try:
        import sys
        # 尝试从已导入的模块中获取
        if 'main' in sys.modules:
            main_module = sys.modules['main']
            return getattr(main_module, 'Nmax1', 260.0)
        else:
            # 如果 main 模块未导入，尝试导入
            import main as sop_main
            return getattr(sop_main, 'Nmax1', 260.0)
    except (ImportError, AttributeError):
        return 260.0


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
    K1 = 8.5  # N1综合出力系数
    qmin = 113.4
    
    # 从 main 模块获取 Nmax1，如果无法获取则使用默认值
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
        
        N1 = K1 * q_ele * h / 1e4  # 除以1e4得到万kW（原来除以1e3得到MW，再除以10得到万kW）
        if N1 > Nmax1:
            N1 = Nmax1
        
        N = N1  # 只计算N1
        accuracy = abs(P - N)
        
        if N > P:
            q_ele = P * 1e4 / (K1 * h)  # P是万kW，乘以1e4得到kW用于计算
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
        
        delta = P - N  # P和N都是万kW
        step = (10000 / (K1 * h)) * delta  # 调整步长计算，10000对应万kW到kW的转换
        if q + step < 0:
            q_ele = 0
            q_dis = q - q_ele
            break
        
        q = q + step
    
    return q_ele, q_dis

