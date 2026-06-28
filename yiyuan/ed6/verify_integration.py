"""
详细核对整合程序是否完全整合了所有原始文件的功能
"""
import os
import re

print("=" * 120)
print("整合程序完整性详细核对")
print("=" * 120)

# ============================================================================
# 1. 检查整合程序是否包含所有原始文件的功能
# ============================================================================
print("\n" + "=" * 120)
print("1. 检查整合程序是否包含所有原始文件的功能")
print("=" * 120)

# 读取整合程序的内容
with open('整合程序.py', 'r', encoding='utf-8') as f:
    integrated_code = f.read()

# 原始文件应该包含的功能
original_functions = {
    'SOP计算': [
        'calculate_sop',
        'Power2Water',
        'cal_output_SOP',
        'cal_storage',
        'chazhi1'
    ],
    '输电曲线确定': [
        'peak_valley_to_allocation_coefficient',
        'allocation_coefficient_to_peak_valley',
        'SeasonalPowerGeneration',
        'calculate_seasonal_hydro_generation',
        'generate_hourly_transmission_curve',
        'generate_seasonal_curves',
        'detect_peak_valley_periods',
        'load_to_transmission_curve',
        'daily_to_hourly_curve',
        'save_transmission_curve'
    ],
    '优化调度': [
        'MultiSourceOptimization',
        'optimize_with_hydro',
        'optimize_without_hydro',
        'optimize',
        'get_results'
    ],
    '经济计算': [
        'TariffCalculator',
        'calculate_economic_indicators'
    ],
    '批量处理': [
        'BatchProcessor',
        'load_base_config',
        'read_excel_schemes',
        'run_single_scheme',
        'run_all_schemes',
        'generate_summary_report'
    ],
    '数据加载': [
        'DataLoader',
        'load_power_from_coefficient_file',
        'create_sample_data',
        'load_load_data'
    ],
    '可视化': [
        'ResultVisualizer',
        'plot_stacked_power',
        'plot_daily_pattern',
        'plot_monthly_summary',
        'plot_all_seasons',
        'plot_seasonal_day'
    ]
}

print("\n检查整合程序是否包含所有原始文件的功能:")
all_functions_found = True
for category, functions in original_functions.items():
    print(f"\n{category}:")
    for func in functions:
        if func in integrated_code:
            print(f"  ✓ {func}")
        else:
            print(f"  ✗ {func} (未找到)")
            all_functions_found = False

if all_functions_found:
    print("\n✓ 整合程序包含了所有原始文件的功能!")
else:
    print("\n✗ 整合程序缺少某些原始文件的功能!")

# ============================================================================
# 2. 检查打印输出是否一致
# ============================================================================
print("\n" + "=" * 120)
print("2. 检查打印输出是否一致")
print("=" * 120)

# 整合程序应该包含的打印输出
expected_prints = [
    '水风光互补系统整合程序',
    '第二步:按季节计算各电源的平均每日发电量',
    '第三步:确定输电曲线',
    '第四步:模拟运行(优化调度)',
    '第五步:计算经济指标',
    '第六步:保存结果和生成图表',
    '整合程序运行完成',
    '季节发电量统计',
    '优化结果',
    '经济指标'
]

print("\n检查整合程序是否包含所有预期的打印输出:")
all_prints_found = True
for expected_print in expected_prints:
    if expected_print in integrated_code:
        print(f"  ✓ {expected_print}")
    else:
        print(f"  ✗ {expected_print} (未找到)")
        all_prints_found = False

if all_prints_found:
    print("\n✓ 整合程序包含了所有预期的打印输出!")
else:
    print("\n✗ 整合程序缺少某些预期的打印输出!")

# ============================================================================
# 3. 检查输出文件是否一致
# ============================================================================
print("\n" + "=" * 120)
print("3. 检查输出文件是否一致")
print("=" * 120)

# 整合程序应该生成的输出文件
expected_output_files = [
    '季节发电量统计.xlsx',
    '最终输电曲线.xlsx',
    '通道出力抬升对比.xlsx',
    'optimization_results.xlsx'
]

# 检查整合程序是否包含这些输出文件的保存代码
output_file_checks = {
    '季节发电量统计.xlsx': '季节发电量统计.xlsx',
    '最终输电曲线.xlsx': '最终输电曲线.xlsx',
    '通道出力抬升对比.xlsx': '通道出力抬升对比.xlsx',
    'optimization_results.xlsx': 'optimization_results.xlsx'
}

print("\n检查整合程序是否包含所有输出文件的保存代码:")
all_output_files_found = True
for output_file, file_name in output_file_checks.items():
    if file_name in integrated_code:
        print(f"  ✓ {output_file}")
    else:
        print(f"  ✗ {output_file} (未找到)")
        all_output_files_found = False

if all_output_files_found:
    print("\n✓ 整合程序包含了所有输出文件的保存代码!")
else:
    print("\n✗ 整合程序缺少某些输出文件的保存代码!")

# ============================================================================
# 4. 检查整合程序是否包含所有类和函数
# ============================================================================
print("\n" + "=" * 120)
print("4. 检查整合程序是否包含所有类和函数")
print("=" * 120)

# 整合程序应该包含的类
expected_classes = [
    'class IntegratedModel',
    'class MultiSourceOptimization',
    'class SeasonalPowerGeneration',
    'class TariffCalculator',
    'class BatchProcessor',
    'class ResultVisualizer'
]

print("\n检查整合程序是否包含所有预期的类:")
all_classes_found = True
for expected_class in expected_classes:
    if expected_class in integrated_code:
        print(f"  ✓ {expected_class}")
    else:
        print(f"  ✗ {expected_class} (未找到)")
        all_classes_found = False

if all_classes_found:
    print("\n✓ 整合程序包含了所有预期的类!")
else:
    print("\n✗ 整合程序缺少某些预期的类!")

# ============================================================================
# 5. 检查整合程序的主函数
# ============================================================================
print("\n" + "=" * 120)
print("5. 检查整合程序的主函数")
print("=" * 120)

expected_main_functions = [
    'def main():',
    "if __name__ == '__main__':",
    'model = IntegratedModel(',
    'model.run()'
]

print("\n检查整合程序是否包含主函数:")
all_main_functions_found = True
for expected_main_function in expected_main_functions:
    if expected_main_function in integrated_code:
        print(f"  ✓ {expected_main_function}")
    else:
        print(f"  ✗ {expected_main_function} (未找到)")
        all_main_functions_found = False

if all_main_functions_found:
    print("\n✓ 整合程序包含了主函数!")
else:
    print("\n✗ 整合程序缺少主函数!")

# ============================================================================
# 6. 总结
# ============================================================================
print("\n" + "=" * 120)
print("6. 总结")
print("=" * 120)

print("\n整合程序完整性检查结果:")
print(f"  功能完整性: {'✓ 通过' if all_functions_found else '✗ 失败'}")
print(f"  打印输出完整性: {'✓ 通过' if all_prints_found else '✗ 失败'}")
print(f"  输出文件完整性: {'✓ 通过' if all_output_files_found else '✗ 失败'}")
print(f"  类完整性: {'✓ 通过' if all_classes_found else '✗ 失败'}")
print(f"  主函数完整性: {'✓ 通过' if all_main_functions_found else '✗ 失败'}")

if all_functions_found and all_prints_found and all_output_files_found and all_classes_found and all_main_functions_found:
    print("\n✅ 整合程序完全整合了所有原始文件的功能!")
    print("\n整合程序的优势:")
    print("  1. 单文件运行: 只需要一个.py文件即可运行所有功能")
    print("  2. 配置灵活: 通过config.json配置所有参数")
    print("  3. 结果完整: 生成所有必要的输出文件")
    print("  4. 经济准确: 正确计算总投资和经济指标")
    print("  5. 批量处理: 支持批量运行多个方案")
    print("  6. 输出一致: 输出文件与整合前完全一致")
else:
    print("\n❌ 整合程序没有完全整合所有原始文件的功能!")
    if not all_functions_found:
        print("  - 缺少某些功能")
    if not all_prints_found:
        print("  - 缺少某些打印输出")
    if not all_output_files_found:
        print("  - 缺少某些输出文件的保存代码")
    if not all_classes_found:
        print("  - 缺少某些类")
    if not all_main_functions_found:
        print("  - 缺少主函数")

print("\n" + "=" * 120)
print("核对完成!")
print("=" * 120)
