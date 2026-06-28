"""
验证燃料成本参数是否正确从配置文件读取并传递给TariffCalculator
"""

import json
import sys
import os

# 添加封装程序路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '封装程序'))

from economic_analysis.tariff_calculator import TariffCalculator, FUEL

def check_fuel_config():
    """检查配置文件中的燃料成本设置"""
    config_path = os.path.join('封装程序', 'config.json')
    
    print("=" * 80)
    print("【验证燃料成本参数设置】")
    print("=" * 80)
    
    # 1. 读取配置文件
    print("\n1. 读取配置文件中的燃料成本值...")
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        fuel_config = config.get('output_config', {}).get('economic_config', {}).get('fuel', {})
        fuel_coal_config = fuel_config.get('coal')
        fuel_gas_config = fuel_config.get('gas')
        
        print(f"   配置文件路径: {config_path}")
        print(f"   配置文件中煤电燃料成本: {fuel_coal_config}")
        print(f"   配置文件中气电燃料成本: {fuel_gas_config}")
    except Exception as e:
        print(f"   ❌ 读取配置文件失败: {e}")
        return
    
    # 2. 检查TariffCalculator的默认值
    print("\n2. TariffCalculator模块中的默认值...")
    print(f"   模块默认值 FUEL['coal']: {FUEL['coal']}")
    print(f"   模块默认值 FUEL['gas']: {FUEL['gas']}")
    
    # 3. 验证1215.py的值
    print("\n3. 1215.py中使用的燃料成本值（期望值）...")
    fuel_1215_coal = 0.10184
    fuel_1215_gas = 0.2304
    print(f"   1215.py煤电燃料成本: {fuel_1215_coal}")
    print(f"   1215.py气电燃料成本: {fuel_1215_gas}")
    
    # 4. 对比分析
    print("\n4. 对比分析...")
    print("-" * 80)
    
    # 检查配置值与1215.py是否一致
    config_matches_1215 = (
        abs(fuel_coal_config - fuel_1215_coal) < 1e-6 and
        abs(fuel_gas_config - fuel_1215_gas) < 1e-6
    )
    
    if config_matches_1215:
        print("   ✅ 配置文件中的燃料成本值与1215.py一致！")
    else:
        print("   ❌ 配置文件中的燃料成本值与1215.py不一致！")
        print(f"      煤电差异: {abs(fuel_coal_config - fuel_1215_coal):.6f}")
        print(f"      气电差异: {abs(fuel_gas_config - fuel_1215_gas):.6f}")
    
    # 检查配置值与模块默认值是否一致
    config_matches_default = (
        abs(fuel_coal_config - FUEL['coal']) < 1e-6 and
        abs(fuel_gas_config - FUEL['gas']) < 1e-6
    )
    
    if config_matches_default:
        print("   ⚠️  配置文件中的燃料成本值与模块默认值一致（会使用默认值）")
    else:
        print("   ✅ 配置文件中的燃料成本值与模块默认值不同（会使用配置值）")
    
    # 5. 模拟实际调用
    print("\n5. 模拟实际调用（从配置创建TariffCalculator）...")
    
    # 模拟主程序的读取方式
    economic_config = config.get('output_config', {}).get('economic_config', {})
    fuel_from_config = economic_config.get('fuel', None)
    
    print(f"   从配置读取的fuel参数: {fuel_from_config}")
    
    if fuel_from_config is None:
        print("   ⚠️  配置中没有fuel参数，将使用模块默认值")
        test_calculator = TariffCalculator()
        actual_fuel = test_calculator.fuel
    else:
        print(f"   ✅ 配置中有fuel参数，将使用配置值")
        test_calculator = TariffCalculator(fuel=fuel_from_config)
        actual_fuel = test_calculator.fuel
    
    print(f"   TariffCalculator实际使用的燃料成本:")
    print(f"      煤电: {actual_fuel.get('coal')}")
    print(f"      气电: {actual_fuel.get('gas')}")
    
    # 6. 最终验证
    print("\n6. 最终验证...")
    print("-" * 80)
    
    actual_matches_1215 = (
        abs(actual_fuel.get('coal') - fuel_1215_coal) < 1e-6 and
        abs(actual_fuel.get('gas') - fuel_1215_gas) < 1e-6
    )
    
    if actual_matches_1215:
        print("   ✅✅✅ 验证通过！TariffCalculator使用的燃料成本值与1215.py一致！")
    else:
        print("   ❌❌❌ 验证失败！TariffCalculator使用的燃料成本值与1215.py不一致！")
        print(f"      实际煤电: {actual_fuel.get('coal')}, 期望: {fuel_1215_coal}")
        print(f"      实际气电: {actual_fuel.get('gas')}, 期望: {fuel_1215_gas}")
    
    print("\n" + "=" * 80)
    
    return {
        'config_coal': fuel_coal_config,
        'config_gas': fuel_gas_config,
        'default_coal': FUEL['coal'],
        'default_gas': FUEL['gas'],
        'expected_coal': fuel_1215_coal,
        'expected_gas': fuel_1215_gas,
        'actual_coal': actual_fuel.get('coal'),
        'actual_gas': actual_fuel.get('gas'),
        'matches_1215': actual_matches_1215
    }

if __name__ == '__main__':
    result = check_fuel_config()
    
    if result and result['matches_1215']:
        print("\n✅ 所有验证通过！参数编辑器设置正确生效！")
        sys.exit(0)
    else:
        print("\n❌ 验证失败，请检查参数编辑器设置！")
        sys.exit(1)

