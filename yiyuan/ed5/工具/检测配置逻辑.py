#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
检测配置文件中的逻辑错误
重点检查：
1. dispatch_priority 与电源 enabled 状态的一致性
2. 水电开关后的逻辑正确性
"""

import json
import os
from pathlib import Path

def check_config_logic(config_file='config.json'):
    """
    检查配置文件中的逻辑错误
    
    参数:
    - config_file: 配置文件路径（相对于封装程序根目录）
    """
    # 获取封装程序根目录（工具文件夹的父目录）
    base_dir = Path(__file__).parent.parent
    config_path = base_dir / config_file
    if not config_path.exists():
        print(f"❌ 配置文件不存在: {config_path}")
        return False
    
    print(f"📋 检查配置文件: {config_path}")
    print("=" * 60)
    
    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)
    
    errors = []
    warnings = []
    
    # 检查 optimization_config
    if 'optimization_config' in config:
        opt_config = config['optimization_config']
        errors_opt, warnings_opt = check_power_sources_consistency(
            opt_config, 'optimization_config'
        )
        errors.extend(errors_opt)
        warnings.extend(warnings_opt)
    
    # 检查 simulation_config
    if 'simulation_config' in config:
        sim_config = config['simulation_config']
        errors_sim, warnings_sim = check_power_sources_consistency(
            sim_config, 'simulation_config'
        )
        errors.extend(errors_sim)
        warnings.extend(warnings_sim)
    
    # 检查两个配置之间的一致性
    if 'optimization_config' in config and 'simulation_config' in config:
        errors_cross, warnings_cross = check_cross_config_consistency(
            config['optimization_config'],
            config['simulation_config']
        )
        errors.extend(errors_cross)
        warnings.extend(warnings_cross)
    
    # 输出结果
    print("\n" + "=" * 60)
    if errors:
        print(f"\n❌ 发现 {len(errors)} 个错误:")
        for i, error in enumerate(errors, 1):
            print(f"  {i}. {error}")
    else:
        print("\n✅ 未发现错误")
    
    if warnings:
        print(f"\n⚠️  发现 {len(warnings)} 个警告:")
        for i, warning in enumerate(warnings, 1):
            print(f"  {i}. {warning}")
    else:
        print("\n✅ 未发现警告")
    
    print("\n" + "=" * 60)
    
    return len(errors) == 0


def check_power_sources_consistency(config, config_name):
    """
    检查单个配置中电源状态与dispatch_priority的一致性
    
    参数:
    - config: 配置字典（optimization_config 或 simulation_config）
    - config_name: 配置名称（用于错误提示）
    
    返回:
    - (errors, warnings): 错误列表和警告列表
    """
    errors = []
    warnings = []
    
    # 获取电源配置
    power_sources = config.get('power_sources', {})
    
    # 获取启用的电源
    enabled_sources = [
        name for name, source_config in power_sources.items()
        if source_config.get('enabled', False)
    ]
    
    # 获取 dispatch_priority
    dispatch_priority = config.get('dispatch_priority', [])
    
    if not dispatch_priority:
        warnings.append(f"{config_name}: dispatch_priority 为空，将使用默认优先级")
        return errors, warnings
    
    # 检查 dispatch_priority 中是否包含未启用的电源
    disabled_in_priority = []
    for source in dispatch_priority:
        if source not in enabled_sources:
            # 检查该电源是否存在于配置中
            if source in power_sources:
                disabled_in_priority.append(source)
            else:
                errors.append(
                    f"{config_name}: dispatch_priority 中包含不存在的电源 '{source}'"
                )
    
    if disabled_in_priority:
        errors.append(
            f"{config_name}: dispatch_priority 中包含未启用的电源: {disabled_in_priority}"
        )
    
    # 检查是否有启用的电源不在 dispatch_priority 中
    priority_set = set(dispatch_priority)
    enabled_not_in_priority = [
        source for source in enabled_sources
        if source not in priority_set
    ]
    
    if enabled_not_in_priority:
        warnings.append(
            f"{config_name}: 以下启用的电源不在 dispatch_priority 中: {enabled_not_in_priority}"
        )
    
    # 特别检查水电
    hydro_enabled = power_sources.get('hydro', {}).get('enabled', False)
    hydro_in_priority = 'hydro' in dispatch_priority
    
    if hydro_enabled and not hydro_in_priority:
        warnings.append(
            f"{config_name}: 水电已启用，但不在 dispatch_priority 中"
        )
    elif not hydro_enabled and hydro_in_priority:
        errors.append(
            f"{config_name}: 水电未启用，但在 dispatch_priority 中"
        )
    
    return errors, warnings


def check_cross_config_consistency(opt_config, sim_config):
    """
    检查 optimization_config 和 simulation_config 之间的一致性
    
    参数:
    - opt_config: optimization_config 字典
    - sim_config: simulation_config 字典
    
    返回:
    - (errors, warnings): 错误列表和警告列表
    """
    errors = []
    warnings = []
    
    opt_sources = opt_config.get('power_sources', {})
    sim_sources = sim_config.get('power_sources', {})
    
    # 检查水电状态是否一致
    opt_hydro_enabled = opt_sources.get('hydro', {}).get('enabled', False)
    sim_hydro_enabled = sim_sources.get('hydro', {}).get('enabled', False)
    
    if opt_hydro_enabled != sim_hydro_enabled:
        warnings.append(
            f"optimization_config 和 simulation_config 中水电的 enabled 状态不一致: "
            f"optimization={opt_hydro_enabled}, simulation={sim_hydro_enabled}"
        )
    
    return errors, warnings


if __name__ == '__main__':
    success = check_config_logic()
    exit(0 if success else 1)


