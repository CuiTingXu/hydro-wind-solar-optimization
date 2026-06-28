"""
计算库容出力 - 根据水位区间计算发电量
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


def cal_storage(z1, z2, zv, zq):
    """
    计算给定水位区间内的发电量
    
    参数:
        z1: 时段初水位
        z2: 时段末水位
        zv: 水位-库容曲线 [水位, 库容]
        zq: 尾水位-泄流曲线 [泄流, 尾水位]
    
    返回:
        Nt: 总出力（只计算N1，单位：万kW）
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
    
    # 从 main 模块获取 Nmax1，如果无法获取则使用默认值
    Nmax1 = _get_Nmax1()
    
    Nt1 = K1 * q_ele * h_ele1 / 1e4  # 除以1e4得到万kW（原来除以1e3得到MW，再除以10得到万kW）
    
    # 确保出力非负
    if Nt1 < 0:
        Nt1 = 0
        q_ele = 0
        q_dis = q
    elif Nt1 >= Nmax1:
        Nt1 = Nmax1
        if h_ele1 > 0:
            q_ele = Nt1 * 1e4 / (K1 * h_ele1)  # Nt1是万kW，乘以1e4得到kW用于计算
            q_dis = q - q_ele
        else:
            q_ele = 0
            q_dis = q
    
    Nt = Nt1  # 只计算N1
    
    return Nt, q_ele, q_dis, h_ele1

