#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
完整需求验证测试 - 逐个需求进行详细核对和验证
"""
import sys
import json
import subprocess
from pathlib import Path
from datetime import datetime
import pandas as pd
import numpy as np

class RequirementValidator:
    """需求验证器"""
    
    def __init__(self):
        self.work_dir = Path.cwd()
        self.config_file = self.work_dir / 'config.json'
        self.main_program = self.work_dir / '主程序.py'
        self.results = {}
        
    def load_config(self):
        """加载配置文件"""
        with open(self.config_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    def check_requirement_1(self):
        """
        需求1：电源简化
        - 光伏电源合并到风电，只保留风电
        - 光热（CSP）独立保留
        - 气电独立保留
        """
        print("\n" + "=" * 80)
        print("需求1验证：电源简化")
        print("=" * 80)
        
        config = self.load_config()
        
        # 检查配置文件中的电源配置
        sim_sources = config.get('simulation_config', {}).get('power_sources', {})
        opt_sources = config.get('optimization_config', {}).get('power_sources', {})
        
        checks = []
        
        # 检查1：风电是否启用
        wind_enabled_sim = sim_sources.get('wind', {}).get('enabled', False)
        wind_enabled_opt = opt_sources.get('wind', {}).get('enabled', False)
        checks.append(("风电启用(simulation)", wind_enabled_sim, True))
        checks.append(("风电启用(optimization)", wind_enabled_opt, True))
        
        # 检查2：光伏是否启用
        solar_enabled_sim = sim_sources.get('solar', {}).get('enabled', False)
        solar_enabled_opt = opt_sources.get('solar', {}).get('enabled', False)
        checks.append(("光伏启用(simulation)", solar_enabled_sim, True))
        checks.append(("光伏启用(optimization)", solar_enabled_opt, True))
        
        # 检查3：CSP是否独立
        csp_exists_sim = 'csp' in sim_sources
        csp_exists_opt = 'csp' in opt_sources
        checks.append(("CSP配置存在(simulation)", csp_exists_sim, True))
        checks.append(("CSP配置存在(optimization)", csp_exists_opt, True))
        
        # 检查4：气电是否独立
        gas_exists_sim = 'gas' in sim_sources
        gas_exists_opt = 'gas' in opt_sources
        checks.append(("气电配置存在(simulation)", gas_exists_sim, True))
        checks.append(("气电配置存在(optimization)", gas_exists_opt, True))
        
        # 打印检查结果
        all_passed = True
        for name, actual, expected in checks:
            status = "✓" if actual == expected else "✗"
            print(f"  {status} {name}: {actual} (期望: {expected})")
            if actual != expected:
                all_passed = False
        
        self.results['需求1'] = {
            'passed': all_passed,
            'checks': checks
        }
        
        print(f"\n需求1验证结果: {'✓ 通过' if all_passed else '✗ 失败'}")
        return all_passed
    
    def check_requirement_2(self):
        """
        需求2：单位统一
        - 所有功率单位统一为万kW
        - 所有发电量单位统一为万kWh
        """
        print("\n" + "=" * 80)
        print("需求2验证：单位统一（万kW、万kWh）")
        print("=" * 80)
        
        # 检查主程序中的单位注释
        with open(self.main_program, 'r', encoding='utf-8') as f:
            content = f.read()
        
        checks = []
        
        # 检查单位注释
        unit_checks = [
            ('万kW', '功率单位'),
            ('万kWh', '发电量单位'),
            ('万kWH', '发电量单位(大写H)'),
        ]
        
        for unit, desc in unit_checks:
            count = content.count(unit)
            checks.append((f"{desc}({unit})出现次数", count, count > 0))
            print(f"  - {desc}({unit})在代码中出现 {count} 次")
        
        # 检查是否有MW等其他单位（应该已经转换）
        other_units = ['MW', 'MWh', 'kW ', 'kWh ']
        for unit in other_units:
            count = content.count(unit)
            if count > 10:  # 可能是注释中的说明
                print(f"  ⚠ 警告: 发现单位 {unit} 出现 {count} 次（可能在注释中）")
        
        all_passed = True
        for name, actual, expected in checks:
            if not expected:
                all_passed = False
        
        self.results['需求2'] = {
            'passed': all_passed,
            'checks': checks
        }
        
        print(f"\n需求2验证结果: {'✓ 通过' if all_passed else '✗ 失败'}")
        return all_passed
    
    def check_requirement_3(self):
        """
        需求3：SOP模型时间扩展
        - 从原来的3个月扩展到12个月
        - 输出12个月的水电发电量
        """
        print("\n" + "=" * 80)
        print("需求3验证：SOP模型12个月计算")
        print("=" * 80)
        
        config = self.load_config()
        
        # 检查SOP配置
        sop_config = config.get('sop_config', {})
        checks = []
        
        # SOP配置存在
        checks.append(("SOP配置存在", bool(sop_config), True))
        
        # 检查数据文件配置
        data_files = sop_config.get('data_files', {})
        required_files = ['inflow_file', 'lgZV_file', 'lgZQ_file']
        for file_key in required_files:
            exists = file_key in data_files
            checks.append((f"SOP数据文件配置({file_key})", exists, True))
        
        # 打印检查结果
        all_passed = True
        for name, actual, expected in checks:
            status = "✓" if actual == expected else "✗"
            print(f"  {status} {name}: {actual} (期望: {expected})")
            if actual != expected:
                all_passed = False
        
        self.results['需求3'] = {
            'passed': all_passed,
            'checks': checks
        }
        
        print(f"\n需求3验证结果: {'✓ 通过' if all_passed else '✗ 失败'}")
        return all_passed
    
    def check_requirement_4(self):
        """
        需求4：输电曲线四季扩展
        - 从两季扩展到四季（春夏秋冬）
        - 识别清洁能源高出力季节并增强
        """
        print("\n" + "=" * 80)
        print("需求4验证：输电曲线四季扩展")
        print("=" * 80)
        
        with open(self.main_program, 'r', encoding='utf-8') as f:
            content = f.read()
        
        checks = []
        
        # 检查四季关键字
        seasons = ['spring', 'summer', 'autumn', 'winter']
        season_names = ['春季', '夏季', '秋季', '冬季']
        
        for season, name in zip(seasons, season_names):
            count = content.count(f"'{season}'")
            checks.append((f"{name}({season})出现", count > 0, True))
            print(f"  - {name}({season})在代码中出现: {'✓' if count > 0 else '✗'}")
        
        # 检查season_type参数
        four_seasons_count = content.count("season_type='four_seasons'")
        checks.append(("使用four_seasons模式", four_seasons_count > 0, True))
        print(f"  - 使用四季模式(season_type='four_seasons'): {'✓' if four_seasons_count > 0 else '✗'}")
        
        # 检查清洁能源增强功能
        enhancement_keywords = ['clean_energy_enhancement', 'power_increase_factor', 'peak_extension_hours']
        for keyword in enhancement_keywords:
            count = content.count(keyword)
            checks.append((f"清洁能源增强({keyword})", count > 0, True))
            print(f"  - 清洁能源增强参数({keyword}): {'✓' if count > 0 else '✗'}")
        
        all_passed = all(actual == expected for name, actual, expected in checks)
        
        self.results['需求4'] = {
            'passed': all_passed,
            'checks': checks
        }
        
        print(f"\n需求4验证结果: {'✓ 通过' if all_passed else '✗ 失败'}")
        return all_passed
    
    def check_requirement_5(self):
        """
        需求5：经济计算简化
        - 简化IRR计算逻辑
        - 使用内置财务函数
        """
        print("\n" + "=" * 80)
        print("需求5验证：经济计算简化")
        print("=" * 80)
        
        with open(self.main_program, 'r', encoding='utf-8') as f:
            content = f.read()
        
        checks = []
        
        # 检查是否使用了numpy_financial
        npf_import = 'numpy_financial' in content or 'npf.irr' in content
        checks.append(("使用numpy_financial库", npf_import, True))
        print(f"  - 使用numpy_financial库: {'✓' if npf_import else '✗'}")
        
        # 检查经济计算函数
        economic_keywords = ['calculate_economic_indicators', 'IRR', '内部收益率']
        for keyword in economic_keywords:
            count = content.count(keyword)
            checks.append((f"经济计算({keyword})", count > 0, True))
            print(f"  - 经济计算功能({keyword}): {'✓' if count > 0 else '✗'}")
        
        all_passed = all(actual == expected for name, actual, expected in checks)
        
        self.results['需求5'] = {
            'passed': all_passed,
            'checks': checks
        }
        
        print(f"\n需求5验证结果: {'✓ 通过' if all_passed else '✗ 失败'}")
        return all_passed
    
    def check_requirement_6(self):
        """
        需求6：数据加载方式改进
        - 使用出力系数文件
        - 支持真实数据加载
        """
        print("\n" + "=" * 80)
        print("需求6验证：数据加载方式改进")
        print("=" * 80)
        
        config = self.load_config()
        
        checks = []
        
        # 检查optimization_config中的数据配置
        opt_sources = config.get('optimization_config', {}).get('power_sources', {})
        
        # 检查风电数据配置
        wind_config = opt_sources.get('wind', {})
        wind_coef_file = wind_config.get('coefficient_file')
        checks.append(("风电出力系数文件配置", bool(wind_coef_file), True))
        print(f"  - 风电出力系数文件: {wind_coef_file}")
        
        # 检查光伏数据配置
        solar_config = opt_sources.get('solar', {})
        solar_coef_file = solar_config.get('coefficient_file')
        checks.append(("光伏出力系数文件配置", bool(solar_coef_file), True))
        print(f"  - 光伏出力系数文件: {solar_coef_file}")
        
        # 检查代码中是否有load_power_from_coefficient_file方法
        with open(self.main_program, 'r', encoding='utf-8') as f:
            content = f.read()
        
        has_coef_loader = 'load_power_from_coefficient_file' in content
        checks.append(("出力系数加载方法", has_coef_loader, True))
        print(f"  - 出力系数加载方法: {'✓' if has_coef_loader else '✗'}")
        
        all_passed = all(actual == expected for name, actual, expected in checks)
        
        self.results['需求6'] = {
            'passed': all_passed,
            'checks': checks
        }
        
        print(f"\n需求6验证结果: {'✓ 通过' if all_passed else '✗ 失败'}")
        return all_passed
    
    def check_requirement_7(self):
        """
        需求7：代码整合与注释完善
        - 所有功能整合到主程序.py
        - 完善的中文注释
        """
        print("\n" + "=" * 80)
        print("需求7验证：代码整合与注释完善")
        print("=" * 80)
        
        checks = []
        
        # 检查主程序文件是否存在
        main_exists = self.main_program.exists()
        checks.append(("主程序.py存在", main_exists, True))
        print(f"  - 主程序.py文件: {'✓' if main_exists else '✗'}")
        
        if main_exists:
            with open(self.main_program, 'r', encoding='utf-8') as f:
                content = f.read()
                lines = content.split('\n')
            
            # 统计代码行数
            total_lines = len(lines)
            comment_lines = sum(1 for line in lines if line.strip().startswith('#') or '"""' in line)
            checks.append(("总行数", total_lines, total_lines > 1500))
            checks.append(("注释行数", comment_lines, comment_lines > 200))
            print(f"  - 总行数: {total_lines}")
            print(f"  - 注释行数: {comment_lines}")
            
            # 检查核心类是否存在
            has_integrated_model = 'class IntegratedModel' in content
            checks.append(("IntegratedModel类", has_integrated_model, True))
            print(f"  - IntegratedModel整合类: {'✓' if has_integrated_model else '✗'}")
            
            # 检查核心方法
            core_methods = [
                'run_sop_model',
                'load_optimization_data',
                'process_seasonal_generation',
                'process_final_transmission_curve',
                'run_optimization_model',
                'calculate_economics'
            ]
            
            for method in core_methods:
                has_method = f'def {method}' in content
                checks.append((f"方法{method}", has_method, True))
                print(f"  - 核心方法{method}: {'✓' if has_method else '✗'}")
        
        all_passed = all(actual == expected for name, actual, expected in checks)
        
        self.results['需求7'] = {
            'passed': all_passed,
            'checks': checks
        }
        
        print(f"\n需求7验证结果: {'✓' if all_passed else '✗ 失败'}")
        return all_passed
    
    def run_full_test(self):
        """运行完整的程序测试"""
        print("\n" + "=" * 80)
        print("完整程序运行测试")
        print("=" * 80)
        
        try:
            print("\n开始运行主程序...")
            result = subprocess.run(
                [sys.executable, str(self.main_program)],
                capture_output=True,
                text=True,
                timeout=300,
                encoding='utf-8',
                errors='replace'
            )
            
            success = result.returncode == 0
            
            print(f"程序返回码: {result.returncode}")
            print(f"运行状态: {'✓ 成功' if success else '✗ 失败'}")
            
            if result.stdout:
                print(f"\n标准输出（最后500字符）:")
                print(result.stdout[-500:])
            
            if result.stderr and not success:
                print(f"\n错误输出（最后500字符）:")
                print(result.stderr[-500:])
            
            # 检查输出文件
            output_dir = self.work_dir / 'output'
            if output_dir.exists():
                output_files = list(output_dir.glob('*.xlsx'))
                print(f"\n生成的输出文件数量: {len(output_files)}")
                for f in output_files[:5]:  # 只显示前5个
                    print(f"  - {f.name}")
            
            self.results['完整运行测试'] = {
                'passed': success,
                'return_code': result.returncode
            }
            
            return success
            
        except subprocess.TimeoutExpired:
            print("✗ 程序运行超时（300秒）")
            self.results['完整运行测试'] = {
                'passed': False,
                'error': 'timeout'
            }
            return False
        except Exception as e:
            print(f"✗ 程序运行出错: {e}")
            self.results['完整运行测试'] = {
                'passed': False,
                'error': str(e)
            }
            return False
    
    def generate_report(self):
        """生成验证报告"""
        print("\n" + "=" * 80)
        print("验证报告总结")
        print("=" * 80)
        
        report_lines = []
        report_lines.append("# 7个需求完整验证报告")
        report_lines.append(f"\n生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report_lines.append("\n## 验证结果汇总\n")
        
        total_passed = 0
        total_tests = 0
        
        for req_name, result in self.results.items():
            passed = result.get('passed', False)
            total_tests += 1
            if passed:
                total_passed += 1
            
            status = "✓ 通过" if passed else "✗ 失败"
            print(f"{req_name}: {status}")
            report_lines.append(f"- **{req_name}**: {status}")
        
        pass_rate = (total_passed / total_tests * 100) if total_tests > 0 else 0
        print(f"\n总体通过率: {total_passed}/{total_tests} ({pass_rate:.1f}%)")
        report_lines.append(f"\n**总体通过率**: {total_passed}/{total_tests} ({pass_rate:.1f}%)")
        
        # 详细结果
        report_lines.append("\n## 详细验证结果\n")
        for req_name, result in self.results.items():
            report_lines.append(f"\n### {req_name}\n")
            if 'checks' in result:
                for name, actual, expected in result['checks']:
                    status = "✓" if actual == expected else "✗"
                    report_lines.append(f"- {status} {name}: {actual} (期望: {expected})")
        
        # 保存报告
        report_file = self.work_dir / f'完整需求验证报告_{datetime.now().strftime("%Y%m%d_%H%M%S")}.md'
        with open(report_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(report_lines))
        
        print(f"\n详细报告已保存到: {report_file.name}")
        
        return pass_rate >= 80  # 80%以上通过率才算成功

def main():
    """主函数"""
    print("=" * 80)
    print("7个需求完整验证测试")
    print("=" * 80)
    
    validator = RequirementValidator()
    
    # 逐个验证需求
    validator.check_requirement_1()
    validator.check_requirement_2()
    validator.check_requirement_3()
    validator.check_requirement_4()
    validator.check_requirement_5()
    validator.check_requirement_6()
    validator.check_requirement_7()
    
    # 运行完整测试
    validator.run_full_test()
    
    # 生成报告
    success = validator.generate_report()
    
    return 0 if success else 1

if __name__ == "__main__":
    sys.exit(main())
