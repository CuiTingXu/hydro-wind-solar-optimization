"""
插值函数 - 线性插值
"""
import numpy as np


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


