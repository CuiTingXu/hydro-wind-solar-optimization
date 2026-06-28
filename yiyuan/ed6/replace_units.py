# 批量修改单位从万kW到MW的脚本

import re

def replace_units_in_file(file_path):
    """批量替换文件中的单位"""
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 替换打印语句中的单位
    replacements = [
        ("万kW", "MW"),
        ("万kWH", "MWh"),
        ("万kWh", "MWh"),
    ]
    
    for old, new in replacements:
        content = content.replace(old, new)
    
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print(f"已完成单位替换: {file_path}")

if __name__ == '__main__':
    file_path = r'f:\TRAE\Trae_international\projects_2026\01\liuxindan_240_fengguang_zhoumo\yiyuan\ed6\整合程序.py'
    replace_units_in_file(file_path)