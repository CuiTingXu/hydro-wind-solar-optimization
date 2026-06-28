"""
典型日曲线格式转换工具

提供峰谷比和能量分配系数之间的相互转换函数
"""

import numpy as np
from typing import Tuple


def peak_valley_to_allocation_coefficient(peak_valley_curve: np.ndarray) -> np.ndarray:
    """
    将峰谷比曲线转换为能量分配系数
    
    峰谷比：各时段相对于平均值的比例（例如：0.7表示低谷，1.0表示高峰）
    能量分配系数：各时段能量占日内总能量的比例（总和=1.0）
    
    参数:
        peak_valley_curve: 24小时峰谷比曲线（numpy数组）
    
    返回:
        allocation_coefficient: 24小时能量分配系数（总和=1.0）
    
    示例:
        >>> peak_valley = np.array([0.7] * 11 + [1.0] * 11 + [0.7] * 2)
        >>> allocation = peak_valley_to_allocation_coefficient(peak_valley)
        >>> np.sum(allocation)  # 应该接近1.0
        1.0
    """
    curve_sum = np.sum(peak_valley_curve)
    
    if curve_sum <= 0:
        # 如果总和为0或负数，返回均匀分布
        allocation_coefficient = np.ones_like(peak_valley_curve) / len(peak_valley_curve)
    else:
        allocation_coefficient = peak_valley_curve / curve_sum
    
    return allocation_coefficient


def allocation_coefficient_to_peak_valley(allocation_coefficient: np.ndarray, 
                                         normalize: bool = True) -> np.ndarray:
    """
    将能量分配系数转换为峰谷比曲线
    
    参数:
        allocation_coefficient: 24小时能量分配系数（总和=1.0）
        normalize: 是否归一化使平均值为1（默认True）
    
    返回:
        peak_valley_curve: 24小时峰谷比曲线（平均值=1.0，如果normalize=True）
    
    示例:
        >>> allocation = np.array([0.0348] * 11 + [0.0498] * 11 + [0.0348] * 2)
        >>> peak_valley = allocation_coefficient_to_peak_valley(allocation)
        >>> np.mean(peak_valley)  # 应该接近1.0
        1.0
    """
    # 转换为峰谷比（乘以总时段数）
    peak_valley_curve = allocation_coefficient * len(allocation_coefficient)
    
    if normalize:
        # 归一化使平均值为1
        curve_mean = np.mean(peak_valley_curve)
        if curve_mean > 0:
            peak_valley_curve = peak_valley_curve / curve_mean
    
    return peak_valley_curve


def verify_allocation_coefficient(allocation_coefficient: np.ndarray, 
                                  tolerance: float = 1e-6) -> Tuple[bool, str]:
    """
    验证能量分配系数是否有效
    
    参数:
        allocation_coefficient: 能量分配系数数组
        tolerance: 允许的误差范围（默认1e-6）
    
    返回:
        (is_valid, message): 是否有效，以及错误信息（如果有）
    """
    if np.any(allocation_coefficient < 0):
        return False, "分配系数不能为负数"
    
    curve_sum = np.sum(allocation_coefficient)
    expected_sum = 1.0
    
    if abs(curve_sum - expected_sum) > tolerance:
        return False, f"分配系数总和应为{expected_sum}，实际为{curve_sum:.6f}"
    
    return True, "验证通过"


def verify_peak_valley_curve(peak_valley_curve: np.ndarray, 
                             tolerance: float = 1e-6) -> Tuple[bool, str]:
    """
    验证峰谷比曲线是否有效
    
    参数:
        peak_valley_curve: 峰谷比曲线数组
        tolerance: 允许的误差范围（默认1e-6）
    
    返回:
        (is_valid, message): 是否有效，以及错误信息（如果有）
    """
    if np.any(peak_valley_curve < 0):
        return False, "峰谷比不能为负数"
    
    curve_mean = np.mean(peak_valley_curve)
    
    if curve_mean <= 0:
        return False, f"峰谷比平均值必须大于0，实际为{curve_mean:.6f}"
    
    return True, "验证通过"


def compare_formats(curve_peak_valley: np.ndarray = None,
                   curve_allocation: np.ndarray = None) -> dict:
    """
    对比两种格式的曲线，展示它们的关系
    
    参数:
        curve_peak_valley: 峰谷比曲线（可选）
        curve_allocation: 能量分配系数曲线（可选）
    
    返回:
        包含对比信息的字典
    """
    result = {}
    
    if curve_peak_valley is not None:
        # 从峰谷比转换为分配系数
        converted_allocation = peak_valley_to_allocation_coefficient(curve_peak_valley)
        result['peak_valley'] = {
            'original': curve_peak_valley,
            'sum': np.sum(curve_peak_valley),
            'mean': np.mean(curve_peak_valley),
            'min': np.min(curve_peak_valley),
            'max': np.max(curve_peak_valley),
            'converted_allocation': converted_allocation,
            'converted_sum': np.sum(converted_allocation)
        }
    
    if curve_allocation is not None:
        # 从分配系数转换为峰谷比
        converted_peak_valley = allocation_coefficient_to_peak_valley(curve_allocation)
        result['allocation'] = {
            'original': curve_allocation,
            'sum': np.sum(curve_allocation),
            'mean': np.mean(curve_allocation),
            'min': np.min(curve_allocation),
            'max': np.max(curve_allocation),
            'converted_peak_valley': converted_peak_valley,
            'converted_mean': np.mean(converted_peak_valley)
        }
    
    # 如果两者都提供，验证往返转换的一致性
    if curve_peak_valley is not None and curve_allocation is not None:
        # 峰谷比 -> 分配系数 -> 峰谷比
        intermediate = peak_valley_to_allocation_coefficient(curve_peak_valley)
        round_trip = allocation_coefficient_to_peak_valley(intermediate)
        result['round_trip_consistency'] = {
            'original_peak_valley': curve_peak_valley,
            'round_trip_peak_valley': round_trip,
            'max_difference': np.max(np.abs(curve_peak_valley / np.mean(curve_peak_valley) 
                                          - round_trip))
        }
    
    return result


# 示例：默认曲线的转换
if __name__ == "__main__":
    # 示例1：夏季曲线（峰谷比格式）
    summer_peak_valley = np.array([0.7] * 11 + [1.0] * 11 + [0.7] * 2)
    print("=" * 60)
    print("示例1：夏季曲线（峰谷比格式）")
    print("=" * 60)
    print(f"峰谷比曲线: {summer_peak_valley}")
    print(f"总和: {np.sum(summer_peak_valley):.2f}")
    print(f"平均值: {np.mean(summer_peak_valley):.4f}")
    
    summer_allocation = peak_valley_to_allocation_coefficient(summer_peak_valley)
    print(f"\n转换为能量分配系数:")
    print(f"分配系数: {summer_allocation}")
    print(f"总和: {np.sum(summer_allocation):.6f}")
    print(f"最小值: {np.min(summer_allocation):.6f}")
    print(f"最大值: {np.max(summer_allocation):.6f}")
    
    # 验证
    is_valid, message = verify_allocation_coefficient(summer_allocation)
    print(f"\n验证结果: {message}")
    
    # 往返转换测试
    round_trip = allocation_coefficient_to_peak_valley(summer_allocation)
    normalized_original = summer_peak_valley / np.mean(summer_peak_valley)
    print(f"\n往返转换测试:")
    print(f"原始（归一化后）: {normalized_original}")
    print(f"往返转换后: {round_trip}")
    print(f"最大差异: {np.max(np.abs(normalized_original - round_trip)):.10f}")
    
    # 示例2：冬季曲线
    print("\n" + "=" * 60)
    print("示例2：冬季曲线（峰谷比格式）")
    print("=" * 60)
    winter_peak_valley = np.array([1.0] * 22 + [0.7] * 1 + [1.0] * 1)
    print(f"峰谷比曲线: {winter_peak_valley}")
    print(f"总和: {np.sum(winter_peak_valley):.2f}")
    print(f"平均值: {np.mean(winter_peak_valley):.4f}")
    
    winter_allocation = peak_valley_to_allocation_coefficient(winter_peak_valley)
    print(f"\n转换为能量分配系数:")
    print(f"总和: {np.sum(winter_allocation):.6f}")
    print(f"最小值: {np.min(winter_allocation):.6f}")
    print(f"最大值: {np.max(winter_allocation):.6f}")
    
    # 示例3：对比分析
    print("\n" + "=" * 60)
    print("示例3：格式对比分析")
    print("=" * 60)
    comparison = compare_formats(curve_peak_valley=summer_peak_valley)
    print(f"峰谷比格式:")
    print(f"  - 总和: {comparison['peak_valley']['sum']:.2f}")
    print(f"  - 平均值: {comparison['peak_valley']['mean']:.4f}")
    print(f"  - 范围: [{comparison['peak_valley']['min']:.2f}, {comparison['peak_valley']['max']:.2f}]")
    print(f"\n转换后的能量分配系数格式:")
    print(f"  - 总和: {comparison['peak_valley']['converted_sum']:.6f}")
    print(f"  - 平均值: {comparison['peak_valley']['converted_allocation'].mean():.6f}")
    print(f"  - 范围: [{comparison['peak_valley']['converted_allocation'].min():.6f}, "
          f"{comparison['peak_valley']['converted_allocation'].max():.6f}]")

