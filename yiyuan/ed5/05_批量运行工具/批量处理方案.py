#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
批量处理电源配置方案
从Excel文件读取多种电源配置方案，批量运行并汇总结果
"""

import os
import sys
import json
import pandas as pd
import shutil
from pathlib import Path
import time
from datetime import datetime
from typing import Dict, List, Optional
import traceback
import re
from concurrent.futures import ProcessPoolExecutor, as_completed
import multiprocessing

# 添加路径以便导入主程序
current_dir = Path(__file__).parent.parent
sys.path.insert(0, str(current_dir))

from 主程序 import IntegratedModel


def safe_write_excel(df, output_file, **kwargs):
    """
    安全地写入Excel文件，处理BadZipFile错误
    
    参数:
    - df: DataFrame或要保存的数据
    - output_file: 输出文件路径
    - **kwargs: 传递给to_excel的其他参数
    
    返回:
    - 成功返回True，失败返回False
    """
    try:
        df.to_excel(output_file, **kwargs)
        return True
    except Exception as e:
        print(f"    写入Excel文件时发生错误: {e}")
        raise


# 全局函数，用于多进程并行处理（必须是模块级函数，不能是类方法）
def _run_single_scheme_worker(args):
    """
    并行处理单个方案的辅助函数（必须是模块级函数）
    
    参数:
    - args: 元组，包含 (scheme, base_config, config_file, should_plot, current_dir)
    
    返回:
    - 结果字典
    """
    scheme, base_config, config_file, should_plot, current_dir = args
    
    scheme_name = scheme['name']
    scheme_index = scheme['index']
    
    # 使用进程ID和时间戳创建唯一的临时配置文件，避免多进程冲突
    import multiprocessing
    process_id = multiprocessing.current_process().pid
    timestamp = int(time.time() * 1000)
    temp_config_file = f'config_temp_{scheme_index}_{process_id}_{timestamp}.json'
    
    result = {
        'scheme_name': scheme_name,
        'scheme_index': scheme_index,
        'sources': scheme['sources'],
        'success': False,
        'error': None,
        'output_dir': None,
        'summary': None,
        'economic': None,
        'runtime': 0
    }
    
    start_time = time.time()
    
    try:
        # 深拷贝基础配置
        import copy
        config = copy.deepcopy(base_config)
        
        # 更新optimization_config中的电源配置
        opt_config = config.get('optimization_config', {})
        power_sources = opt_config.get('power_sources', {})
        
        # 先禁用所有电源
        for source_key in power_sources:
            if 'enabled' in power_sources[source_key]:
                power_sources[source_key]['enabled'] = False
        
        # 启用方案中的电源并设置容量
        enabled_sources_in_scheme = []
        for source_key, capacity in scheme['sources'].items():
            if source_key in power_sources:
                power_sources[source_key]['enabled'] = True
                power_sources[source_key]['installed_capacity'] = capacity
                enabled_sources_in_scheme.append(source_key)
        
        # 更新 dispatch_priority，只保留方案中启用的电源，保持原有顺序
        if 'dispatch_priority' in opt_config:
            original_priority = opt_config['dispatch_priority']
            # 过滤掉未启用的电源，保持原有顺序
            filtered_priority = [s for s in original_priority if s in enabled_sources_in_scheme]
            opt_config['dispatch_priority'] = filtered_priority
        
        # 同时更新simulation_config（如果存在）
        sim_config = config.get('simulation_config', {})
        if sim_config and 'power_sources' in sim_config:
            sim_power_sources = sim_config['power_sources']
            for source_key, capacity in scheme['sources'].items():
                if source_key in sim_power_sources:
                    sim_power_sources[source_key]['enabled'] = True
                    sim_power_sources[source_key]['installed_capacity'] = capacity
            
            # 同样更新 simulation_config 的 dispatch_priority
            if 'dispatch_priority' in sim_config:
                original_priority = sim_config['dispatch_priority']
                filtered_priority = [s for s in original_priority if s in enabled_sources_in_scheme]
                sim_config['dispatch_priority'] = filtered_priority
        
        # 根据传入参数决定是否绘图
        config['output_config']['generate_plots'] = should_plot
        
        # 修改输出目录，为每个方案创建独立目录
        output_dir_base = config['output_config']['output_dir']
        if not os.path.isabs(output_dir_base):
            output_dir_base = os.path.join(current_dir, output_dir_base)
        
        # 清理方案名称中的特殊字符，避免路径问题
        safe_name = scheme_name.replace('/', '_').replace('\\', '_').replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_')
        output_dir = os.path.join(output_dir_base, f"方案_{scheme_index}_{safe_name}")
        config['output_config']['output_dir'] = output_dir
        result['output_dir'] = output_dir
        
        # 确保输出目录存在
        os.makedirs(output_dir, exist_ok=True)
        
        # 保存临时配置文件
        with open(temp_config_file, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        
        # 运行主程序
        model = IntegratedModel(config_file=temp_config_file)
        model.run()
        
        # 提取结果
        if model.optimization_results:
            results_df = model.optimization_results.get('results_df')
            if results_df is not None:
                # 生成汇总统计
                summary_df = model.generate_summary_statistics(results_df)
                if len(summary_df) > 0:
                    summary_dict = {}
                    for _, row in summary_df.iterrows():
                        indicator = row['指标']
                        value = row['数值']
                        unit = row.get('单位', '')
                        summary_dict[indicator] = {
                            'value': value,
                            'unit': unit
                        }
                    result['summary'] = summary_dict
                else:
                    result['summary'] = None
                
                # 从输出文件中读取经济指标
                output_file = os.path.join(output_dir, 'optimization_results.xlsx')
                if os.path.exists(output_file):
                    try:
                        try:
                            economic_df = pd.read_excel(output_file, sheet_name='经济指标摘要')
                            if economic_df is not None and len(economic_df) > 0:
                                economic_dict = dict(zip(economic_df['指标'], economic_df['数值']))
                                
                                result['economic'] = {}
                                for key, value in economic_dict.items():
                                    value_str = str(value)
                                    if '电价' in key:
                                        match = re.search(r'(\d+\.?\d*)', value_str)
                                        if match:
                                            result['economic']['tariff'] = float(match.group(1))
                                    elif 'IRR' in key or '内部收益率' in key:
                                        match = re.search(r'(\d+\.?\d*)', value_str)
                                        if match:
                                            result['economic']['irr'] = float(match.group(1)) / 100
                                    elif '回收期' in key:
                                        if '无法回收' not in value_str:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['payback_period'] = float(match.group(1))
                                    elif '投资' in key and '总' in key:
                                        match = re.search(r'(\d+\.?\d*)', value_str)
                                        if match:
                                            result['economic']['total_investment'] = float(match.group(1))
                                    elif '上网电量' in key:
                                        match = re.search(r'(\d+\.?\d*)', value_str)
                                        if match:
                                            result['economic']['annual_generation'] = float(match.group(1))
                                    elif '弃电率' in key:
                                        match = re.search(r'(\d+\.?\d*)', value_str)
                                        if match:
                                            curtailment_value = float(match.group(1))
                                            if curtailment_value > 1:
                                                result['economic']['curtailment_rate'] = curtailment_value / 100
                                            else:
                                                result['economic']['curtailment_rate'] = curtailment_value
                        except Exception as e1:
                            pass
                    except Exception as e:
                        pass
                    
                    # 如果经济指标中没有弃电率，尝试从汇总统计中获取
                    if result.get('economic') and 'curtailment_rate' not in result['economic']:
                        if result.get('summary') and '系统总弃电率' in result['summary']:
                            summary_curtailment = result['summary']['系统总弃电率']['value']
                            if summary_curtailment is not None:
                                result['economic']['curtailment_rate'] = summary_curtailment / 100
        
        result['success'] = True
        result['runtime'] = time.time() - start_time
        
    except Exception as e:
        result['success'] = False
        error_type = type(e).__name__
        error_msg = str(e)
        # 记录完整的错误信息（包含类型和堆栈）
        try:
            import traceback
            error_traceback = traceback.format_exc()
            result['error'] = f"[{error_type}] {error_msg}"
            result['error_full'] = error_traceback
            result['error_type'] = error_type
        except:
            result['error'] = f"[{error_type}] {error_msg}"
            result['error_type'] = error_type
        result['runtime'] = time.time() - start_time
    
    finally:
        # 清理临时配置文件
        if os.path.exists(temp_config_file):
            try:
                os.remove(temp_config_file)
            except:
                pass
    
    return result


class BatchProcessor:
    """批量处理类"""
    
    def __init__(self, config_file='config.json', excel_file=None):
        """
        初始化批量处理器
        
        参数:
        - config_file: 基础配置文件路径
        - excel_file: Excel文件路径（包含多种电源配置方案）
        """
        self.config_file = config_file
        self.excel_file = excel_file
        self.base_config = None
        self.schemes = []
        self.results = []
        self.max_plot_schemes = 10  # 默认绘图方案数量，将在load_base_config中更新
        self.max_workers = 2  # 默认并行处理数量，将在load_base_config中更新
        self.batch_size = 30  # 默认每批处理的方案数量，将在load_base_config中更新
        self.rest_time = 5  # 默认每批之间的休息时间（秒），将在load_base_config中更新
        self.max_retries = 3  # 默认最大重试次数，将在load_base_config中更新
        self.retry_delay = 10  # 默认重试延迟时间（秒），将在load_base_config中更新
        self.parallel_retry_times = 2  # 默认并行重试次数，将在load_base_config中更新
        self.sequential_retry_times = 2  # 默认串行重试次数，将在load_base_config中更新
        
        # 电源名称映射（Excel列名 -> config中的key）
        self.source_mapping = {
            '水电': 'hydro',
            '风电': 'wind',
            '光伏': 'solar',
            '火电': 'thermal',
            '煤电': 'thermal',  # 火电和煤电都映射到thermal
            '储能': 'battery',
            '抽蓄': 'pumped_storage',
            '抽水蓄能': 'pumped_storage',
            '气电': 'gas',
            '光热': 'csp',
            # 英文名称
            'hydro': 'hydro',
            'wind': 'wind',
            'solar': 'solar',
            'thermal': 'thermal',
            'coal': 'thermal',
            'battery': 'battery',
            'pumped_storage': 'pumped_storage',
            'psp': 'pumped_storage',
            'gas': 'gas',
            'csp': 'csp'
        }
        
    def load_base_config(self):
        """加载基础配置文件"""
        if not os.path.exists(self.config_file):
            raise FileNotFoundError(f"配置文件不存在: {self.config_file}")
        
        with open(self.config_file, 'r', encoding='utf-8') as f:
            self.base_config = json.load(f)
        
        # 读取批量处理配置
        batch_config = self.base_config.get('batch_config', {})
        self.max_plot_schemes = batch_config.get('max_plot_schemes', 10)
        if not isinstance(self.max_plot_schemes, int) or self.max_plot_schemes < 0:
            self.max_plot_schemes = 10
        
        self.max_workers = batch_config.get('max_workers', 2)
        if not isinstance(self.max_workers, int) or self.max_workers < 1:
            self.max_workers = 2
        # 限制最大并发数，避免系统过载
        if self.max_workers > 4:
            print(f"  警告: max_workers ({self.max_workers}) 过大，已限制为 4")
            self.max_workers = 4
        
        # 读取分批处理配置
        self.batch_size = batch_config.get('batch_size', 30)
        if not isinstance(self.batch_size, int) or self.batch_size < 1:
            self.batch_size = 30
        
        self.rest_time = batch_config.get('rest_time', 5)
        if not isinstance(self.rest_time, (int, float)) or self.rest_time < 0:
            self.rest_time = 5
        
        # 读取重试配置
        self.max_retries = batch_config.get('max_retries', 3)
        if not isinstance(self.max_retries, int) or self.max_retries < 0:
            self.max_retries = 3
        
        self.retry_delay = batch_config.get('retry_delay', 10)
        if not isinstance(self.retry_delay, (int, float)) or self.retry_delay < 0:
            self.retry_delay = 10
        
        # 读取并行和串行重试次数配置
        self.parallel_retry_times = batch_config.get('parallel_retry_times', 2)
        if not isinstance(self.parallel_retry_times, int) or self.parallel_retry_times < 0:
            self.parallel_retry_times = 2
        
        self.sequential_retry_times = batch_config.get('sequential_retry_times', 2)
        if not isinstance(self.sequential_retry_times, int) or self.sequential_retry_times < 0:
            self.sequential_retry_times = 2
        
        print(f"✓ 已加载基础配置文件: {self.config_file}")
        print(f"✓ 绘图方案数量限制: {self.max_plot_schemes}")
        print(f"✓ 并行处理数量: {self.max_workers}")
        print(f"✓ 分批处理大小: {self.batch_size} 个方案/批")
        print(f"✓ 批次间休息时间: {self.rest_time} 秒")
        print(f"✓ 最大重试次数: {self.max_retries}")
        print(f"✓ 重试延迟时间: {self.retry_delay} 秒")
        print(f"✓ 并行重试次数: {self.parallel_retry_times}")
        print(f"✓ 串行重试次数: {self.sequential_retry_times}")
    
    def read_excel_schemes(self):
        """从Excel文件读取电源配置方案"""
        if not self.excel_file or not os.path.exists(self.excel_file):
            raise FileNotFoundError(f"Excel文件不存在: {self.excel_file}")
        
        print(f"\n读取Excel文件: {self.excel_file}")
        
        # 尝试不同的方式读取Excel文件
        df = None
        # 首先尝试默认读取（第一行作为表头）
        try:
            df = pd.read_excel(self.excel_file)
            # 检查是否所有列都是Unnamed（说明第一行可能不是表头）
            if all('Unnamed' in str(col) for col in df.columns if col != df.columns[0]):
                print("  检测到列名异常，尝试将第一行作为表头...")
                # 尝试将第一行作为表头
                df_header = pd.read_excel(self.excel_file, header=0)
                # 如果第一行数据看起来像表头（包含电源名称），使用第一行
                first_row = df_header.iloc[0].astype(str).tolist()
                has_source_names = any(any(src in str(val) for src in ['水电', '风电', '光伏', '火电', '储能', '抽蓄', '气电', '光热']) 
                                      for val in first_row)
                if has_source_names:
                    df = pd.read_excel(self.excel_file, header=0)
                    print("  ✓ 使用第一行作为表头")
                else:
                    # 尝试不使用表头，手动识别
                    df_no_header = pd.read_excel(self.excel_file, header=None)
                    if len(df_no_header) > 0:
                        # 查找第一行中是否包含电源名称
                        first_row_values = df_no_header.iloc[0].astype(str).tolist()
                        has_source_in_first = any(any(src in str(val) for src in ['水电', '风电', '光伏', '火电', '储能', '抽蓄', '气电', '光热']) 
                                                  for val in first_row_values)
                        if has_source_in_first:
                            # 使用第一行作为表头
                            df = pd.read_excel(self.excel_file, header=0)
                            df.columns = [str(col).strip() for col in df.columns]
                            print("  ✓ 使用第一行作为表头（手动识别）")
                        else:
                            df = df_header
                            print("  ✓ 使用默认表头")
        except Exception as e:
            print(f"  读取Excel时出错: {e}")
            df = pd.read_excel(self.excel_file)
        
        print(f"  Excel文件形状: {df.shape}")
        print(f"  列名: {df.columns.tolist()}")
        
        # 查找方案名称列（可能叫"方案"、"方案名称"、"名称"等）
        scheme_name_col = None
        for col in df.columns:
            col_str = str(col).strip()
            if any(keyword in col_str for keyword in ['方案', '名称', 'name', 'Name', '方案名', '候选']):
                scheme_name_col = col
                break
        
        if scheme_name_col is None:
            # 如果没有找到方案名称列，使用第一列或索引
            if '方案' in df.columns:
                scheme_name_col = '方案'
            else:
                # 使用第一列作为方案名称
                scheme_name_col = df.columns[0]
                print(f"  警告: 未找到方案名称列，使用第一列 '{scheme_name_col}' 作为方案名称")
        
        # 查找电源容量列（放宽条件：只要包含电源名称即可）
        source_cols = {}
        for col in df.columns:
            col_str = str(col).strip()
            # 跳过方案名称列
            if col == scheme_name_col:
                continue
            # 检查是否是电源容量列（放宽条件：只要包含电源名称即可，不强制要求"容量"等关键词）
            for source_name, source_key in self.source_mapping.items():
                if source_name in col_str:
                    # 如果已经找到该电源类型的列，检查是否有更明确的列（包含"容量"等关键词）
                    if source_key not in source_cols:
                        source_cols[source_key] = col
                    elif '容量' in col_str or 'MW' in col_str or '装机' in col_str or '万kW' in col_str or '万kW' in col_str:
                        # 如果新列更明确，替换
                        source_cols[source_key] = col
                    break
        
        print(f"\n  方案名称列: {scheme_name_col}")
        print(f"  找到的电源列: {source_cols}")
        
        # 如果没找到电源列，尝试更宽松的匹配（检查所有列的内容）
        if not source_cols:
            print("  未找到电源列，尝试检查列内容...")
            # 检查前几行数据，看哪些列包含数字（可能是容量数据）
            for col in df.columns:
                if col == scheme_name_col:
                    continue
                # 检查前3行是否有数字数据
                has_numeric = False
                for idx in range(min(3, len(df))):
                    try:
                        val = df.iloc[idx][col]
                        if pd.notna(val):
                            float_val = float(val)
                            if float_val > 0:
                                has_numeric = True
                                break
                    except:
                        pass
                
                if has_numeric:
                    col_str = str(col).strip()
                    # 尝试匹配电源名称
                    for source_name, source_key in self.source_mapping.items():
                        if source_name in col_str:
                            source_cols[source_key] = col
                            break
                    # 如果列名是Unnamed，检查列索引位置（可能需要用户确认）
                    if 'Unnamed' in col_str and col_str not in [str(v) for v in source_cols.values()]:
                        print(f"    发现可能的数据列: {col} (列索引: {df.columns.get_loc(col)})")
        
        print(f"  最终找到的电源列: {source_cols}")
        
        # 如果仍然没有找到电源列，尝试通过检查数据来识别
        if not source_cols and len(df) > 0:
            print("  尝试通过数据内容识别电源列...")
            # 检查第一行数据，看哪些列包含数字
            first_row = df.iloc[0]
            for col_idx, col in enumerate(df.columns):
                if col == scheme_name_col:
                    continue
                try:
                    val = first_row[col]
                    if pd.notna(val):
                        float_val = float(val)
                        if float_val > 0:
                            # 这是一个包含数字的列，可能是电源容量
                            # 如果列名是Unnamed，尝试通过位置或上下文推断
                            col_str = str(col).strip()
                            if 'Unnamed' in col_str:
                                # 无法通过列名识别，但可以尝试通过数据模式识别
                                # 暂时跳过，或者可以按顺序映射
                                print(f"    发现数据列 {col} (值: {float_val})，但无法确定电源类型")
                            else:
                                # 尝试匹配电源名称
                                for source_name, source_key in self.source_mapping.items():
                                    if source_name in col_str:
                                        source_cols[source_key] = col
                                        print(f"    ✓ 通过列名识别: {col} -> {source_key}")
                                        break
                except:
                    pass
        
        # 如果还是没有找到，尝试读取第一行作为表头（如果之前没有这样做）
        if not source_cols:
            print("  尝试读取第一行作为表头...")
            try:
                # 先读取不带表头的版本，检查第一行
                df_no_header = pd.read_excel(self.excel_file, header=None)
                if len(df_no_header) > 0:
                    first_row_data = df_no_header.iloc[0].astype(str).tolist()
                    # 检查第一行是否包含电源名称
                    has_source_in_first = any(any(src in str(val) for src in ['水电', '风电', '光伏', '火电', '储能', '抽蓄', '气电', '光热']) 
                                              for val in first_row_data)
                    
                    if has_source_in_first:
                        # 使用第一行作为表头
                        df_with_first_as_header = pd.read_excel(self.excel_file, header=0)
                        # 清理列名，去除NaN
                        new_columns = []
                        for col in df_with_first_as_header.columns:
                            if pd.isna(col):
                                new_columns.append(f"Unnamed_{len(new_columns)}")
                            else:
                                new_columns.append(str(col).strip())
                        df_with_first_as_header.columns = new_columns
                        
                        # 检查第一行是否包含电源名称
                        for col_idx, col_name in enumerate(df_with_first_as_header.columns):
                            col_str = str(col_name).strip()
                            if col_str == str(scheme_name_col) or '方案' in col_str or '名称' in col_str or '候选' in col_str:
                                continue
                            for source_name, source_key in self.source_mapping.items():
                                if source_name in col_str:
                                    if source_key not in source_cols:
                                        source_cols[source_key] = col_name
                                        print(f"    ✓ 识别电源列: {col_name} -> {source_key}")
                        
                        # 如果找到了，更新df
                        if source_cols:
                            df = df_with_first_as_header
                            # 重新识别方案名称列
                            for col in df.columns:
                                col_str = str(col).strip()
                                if any(keyword in col_str for keyword in ['方案', '名称', 'name', 'Name', '方案名', '候选']):
                                    scheme_name_col = col
                                    break
                            if scheme_name_col is None:
                                scheme_name_col = df.columns[0]
                    else:
                        # 第一行不包含电源名称，可能是数据行
                        # 尝试读取第二行作为表头（如果存在）
                        if len(df_no_header) > 1:
                            second_row_data = df_no_header.iloc[1].astype(str).tolist()
                            has_source_in_second = any(any(src in str(val) for src in ['水电', '风电', '光伏', '火电', '储能', '抽蓄', '气电', '光热']) 
                                                       for val in second_row_data)
                            if has_source_in_second:
                                df_with_second_as_header = pd.read_excel(self.excel_file, header=1)
                                new_columns = []
                                for col in df_with_second_as_header.columns:
                                    if pd.isna(col):
                                        new_columns.append(f"Unnamed_{len(new_columns)}")
                                    else:
                                        new_columns.append(str(col).strip())
                                df_with_second_as_header.columns = new_columns
                                
                                for col_idx, col_name in enumerate(df_with_second_as_header.columns):
                                    col_str = str(col_name).strip()
                                    if '方案' in col_str or '名称' in col_str or '候选' in col_str:
                                        continue
                                    for source_name, source_key in self.source_mapping.items():
                                        if source_name in col_str:
                                            if source_key not in source_cols:
                                                source_cols[source_key] = col_name
                                                print(f"    ✓ 识别电源列（第二行）: {col_name} -> {source_key}")
                                
                                if source_cols:
                                    df = df_with_second_as_header
                                    for col in df.columns:
                                        col_str = str(col).strip()
                                        if any(keyword in col_str for keyword in ['方案', '名称', 'name', 'Name', '方案名', '候选']):
                                            scheme_name_col = col
                                            break
            except Exception as e:
                print(f"    尝试失败: {e}")
                import traceback
                traceback.print_exc()
        
        print(f"\n  最终方案名称列: {scheme_name_col}")
        print(f"  最终电源列: {source_cols}")
        
        if not source_cols:
            print("\n  ⚠ 警告: 无法识别任何电源列！")
            print("  请检查Excel文件格式，确保包含以下列名之一：")
            print("  - 水电、风电、光伏、火电、储能、抽蓄、气电、光热")
            print("  - 或包含这些名称的列（如：水电容量、风电(万kW)等）")
            return []
        
        # 解析每个方案
        self.schemes = []
        for idx, row in df.iterrows():
            scheme_name = str(row[scheme_name_col]).strip()
            if pd.isna(scheme_name) or scheme_name == '' or scheme_name == 'nan':
                scheme_name = f"方案{idx+1}"
            
            # 跳过表头行（如果第一行是表头）
            if idx == 0 and any(str(scheme_name).strip() in str(col).strip() for col in df.columns if col != scheme_name_col):
                continue
            
            # 提取各电源容量
            scheme_config = {
                'name': scheme_name,
                'index': idx + 1,
                'sources': {}
            }
            
            for source_key, col_name in source_cols.items():
                try:
                    value = row[col_name]
                    if pd.notna(value):
                        try:
                            capacity = float(value)
                            if capacity > 0:
                                # 检查列名是否包含MW，如果是则转换为万kW（1 MW = 0.1 万kW）
                                col_str = str(col_name).strip()
                                if 'MW' in col_str and '万kW' not in col_str and '万kW' not in col_str:
                                    capacity = capacity * 0.1  # 转换为万kW
                                scheme_config['sources'][source_key] = capacity
                        except (ValueError, TypeError):
                            pass
                except KeyError:
                    # 列不存在，跳过
                    pass
            
            # 如果至少有一个电源，则添加方案
            if scheme_config['sources']:
                self.schemes.append(scheme_config)
                sources_str = ', '.join([f"{k}:{v:.2f}" for k, v in scheme_config['sources'].items()])
                print(f"  ✓ 方案 {len(self.schemes)}: {scheme_name} - {sources_str}")
        
        print(f"\n总共 {len(self.schemes)} 个有效方案")
        return self.schemes
    
    def update_config_for_scheme(self, scheme: Dict) -> Dict:
        """
        根据方案更新配置文件
        
        参数:
        - scheme: 方案字典，包含name和sources
        
        返回:
        - 更新后的配置字典
        """
        # 深拷贝基础配置
        import copy
        config = copy.deepcopy(self.base_config)
        
        # 更新optimization_config中的电源配置
        opt_config = config.get('optimization_config', {})
        power_sources = opt_config.get('power_sources', {})
        
        # 先禁用所有电源
        for source_key in power_sources:
            if 'enabled' in power_sources[source_key]:
                power_sources[source_key]['enabled'] = False
        
        # 启用方案中的电源并设置容量
        for source_key, capacity in scheme['sources'].items():
            if source_key in power_sources:
                power_sources[source_key]['enabled'] = True
                power_sources[source_key]['installed_capacity'] = capacity
                print(f"    - {source_key}: {capacity} 万kW (启用)")
            else:
                print(f"    警告: 未找到电源类型 '{source_key}'，跳过")
        
        # 同时更新simulation_config（如果存在）
        sim_config = config.get('simulation_config', {})
        if sim_config and 'power_sources' in sim_config:
            sim_power_sources = sim_config['power_sources']
            for source_key, capacity in scheme['sources'].items():
                if source_key in sim_power_sources:
                    sim_power_sources[source_key]['enabled'] = True
                    sim_power_sources[source_key]['installed_capacity'] = capacity
        
        return config
    
    def save_config_temp(self, config: Dict, scheme_name: str) -> str:
        """保存临时配置文件"""
        temp_config_file = f'config_temp_{scheme_name.replace(" ", "_")}.json'
        with open(temp_config_file, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        return temp_config_file
    
    def run_single_scheme(self, scheme: Dict) -> Optional[Dict]:
        """
        运行单个方案
        
        参数:
        - scheme: 方案字典
        
        返回:
        - 结果字典，包含方案信息和运行结果
        """
        scheme_name = scheme['name']
        print(f"\n{'='*60}")
        print(f"运行方案 {scheme['index']}: {scheme_name}")
        print(f"{'='*60}")
        
        start_time = time.time()
        result = {
            'scheme_name': scheme_name,
            'scheme_index': scheme['index'],
            'sources': scheme['sources'],
            'success': False,
            'error': None,
            'output_dir': None,
            'summary': None,
            'economic': None,
            'runtime': 0
        }
        
        try:
            # 更新配置
            config = self.update_config_for_scheme(scheme)
            
            # 根据方案序号和配置参数决定是否绘图
            # 如果方案序号 <= max_plot_schemes，则绘图；否则不绘图
            should_plot = scheme['index'] <= self.max_plot_schemes
            config['output_config']['generate_plots'] = should_plot
            
            if not should_plot:
                print(f"  注意: 方案序号 {scheme['index']} > {self.max_plot_schemes}，跳过绘图以节省时间")
            
            # 保存临时配置文件
            temp_config_file = self.save_config_temp(config, scheme_name)
            
            # 修改输出目录，为每个方案创建独立目录
            output_dir_base = config['output_config']['output_dir']
            # 确保输出目录是绝对路径
            if not os.path.isabs(output_dir_base):
                output_dir_base = os.path.join(current_dir, output_dir_base)
            output_dir = os.path.join(output_dir_base, f"方案_{scheme['index']}_{scheme_name}")
            # 清理方案名称中的特殊字符，避免路径问题
            safe_name = scheme_name.replace('/', '_').replace('\\', '_').replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_')
            output_dir = os.path.join(output_dir_base, f"方案_{scheme['index']}_{safe_name}")
            config['output_config']['output_dir'] = output_dir
            result['output_dir'] = output_dir
            # 确保输出目录存在
            os.makedirs(output_dir, exist_ok=True)
            
            # 保存更新后的配置
            with open(temp_config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            
            # 运行主程序
            model = IntegratedModel(config_file=temp_config_file)
            model.run()
            
            # 提取结果
            if model.optimization_results:
                results_df = model.optimization_results.get('results_df')
                if results_df is not None:
                    # 生成汇总统计
                    summary_df = model.generate_summary_statistics(results_df)
                    # 将DataFrame转换为字典，键是指标名称，值是数值
                    if len(summary_df) > 0:
                        summary_dict = {}
                        for _, row in summary_df.iterrows():
                            indicator = row['指标']
                            value = row['数值']
                            unit = row.get('单位', '')
                            # 存储原始值，后续根据指标名称匹配
                            summary_dict[indicator] = {
                                'value': value,
                                'unit': unit
                            }
                        result['summary'] = summary_dict
                    else:
                        result['summary'] = None
                    
                    # 从输出文件中读取经济指标
                    output_file = os.path.join(output_dir, 'optimization_results.xlsx')
                    if os.path.exists(output_file):
                        try:
                            # 尝试读取经济指标摘要表
                            try:
                                economic_df = pd.read_excel(output_file, sheet_name='经济指标摘要')
                                if economic_df is not None and len(economic_df) > 0:
                                    economic_dict = dict(zip(economic_df['指标'], economic_df['数值']))
                                    
                                    # 解析经济指标
                                    result['economic'] = {}
                                    for key, value in economic_dict.items():
                                        value_str = str(value)
                                        if '电价' in key:
                                            # 提取数字（可能包含括号说明）
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['tariff'] = float(match.group(1))
                                        elif 'IRR' in key or '内部收益率' in key:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['irr'] = float(match.group(1)) / 100
                                        elif '回收期' in key:
                                            if '无法回收' not in value_str:
                                                match = re.search(r'(\d+\.?\d*)', value_str)
                                                if match:
                                                    result['economic']['payback_period'] = float(match.group(1))
                                        elif '投资' in key and '总' in key:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['total_investment'] = float(match.group(1))
                                        elif '上网电量' in key:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['annual_generation'] = float(match.group(1))
                                        elif '弃电率' in key:
                                            # 提取弃电率数值（可能包含百分号）
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                curtailment_value = float(match.group(1))
                                                # 如果数值看起来是百分比（大于1），则除以100；否则直接使用
                                                if curtailment_value > 1:
                                                    result['economic']['curtailment_rate'] = curtailment_value / 100
                                                else:
                                                    result['economic']['curtailment_rate'] = curtailment_value
                            except Exception as e1:
                                # 如果读取失败，尝试从汇总统计中提取部分信息
                                print(f"    注意: 无法读取经济指标摘要表: {e1}")
                        except Exception as e:
                            print(f"    警告: 读取经济指标失败: {e}")
                        
                        # 如果经济指标中没有弃电率，尝试从汇总统计中获取系统总弃电率作为备用
                        if result.get('economic') and 'curtailment_rate' not in result['economic']:
                            if result.get('summary') and '系统总弃电率' in result['summary']:
                                summary_curtailment = result['summary']['系统总弃电率']['value']
                                if summary_curtailment is not None:
                                    # 汇总统计中的弃电率已经是百分比，需要除以100
                                    result['economic']['curtailment_rate'] = summary_curtailment / 100
            
            result['success'] = True
            result['runtime'] = time.time() - start_time
            print(f"\n✓ 方案 {scheme_name} 运行成功，耗时 {result['runtime']:.2f} 秒")
            
        except Exception as e:
            result['success'] = False
            result['error'] = str(e)
            result['runtime'] = time.time() - start_time
            print(f"\n✗ 方案 {scheme_name} 运行失败: {str(e)}")
            traceback.print_exc()
        
        finally:
            # 清理临时配置文件
            if os.path.exists(temp_config_file):
                try:
                    os.remove(temp_config_file)
                except:
                    pass
        
        return result
    
    def _run_single_scheme_with_plot_control(self, scheme: Dict, should_plot: bool = False) -> Optional[Dict]:
        """
        运行单个方案（可控制是否绘图）
        
        参数:
        - scheme: 方案字典
        - should_plot: 是否绘图
        
        返回:
        - 结果字典，包含方案信息和运行结果
        """
        scheme_name = scheme['name']
        scheme_index = scheme['index']
        
        start_time = time.time()
        result = {
            'scheme_name': scheme_name,
            'scheme_index': scheme_index,
            'sources': scheme['sources'],
            'success': False,
            'error': None,
            'output_dir': None,
            'summary': None,
            'economic': None,
            'runtime': 0
        }
        
        try:
            # 更新配置
            config = self.update_config_for_scheme(scheme)
            
            # 根据参数决定是否绘图
            config['output_config']['generate_plots'] = should_plot
            
            # 保存临时配置文件
            temp_config_file = self.save_config_temp(config, scheme_name)
            
            # 修改输出目录，为每个方案创建独立目录
            output_dir_base = config['output_config']['output_dir']
            # 确保输出目录是绝对路径
            if not os.path.isabs(output_dir_base):
                output_dir_base = os.path.join(current_dir, output_dir_base)
            # 清理方案名称中的特殊字符，避免路径问题
            safe_name = scheme_name.replace('/', '_').replace('\\', '_').replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_')
            output_dir = os.path.join(output_dir_base, f"方案_{scheme_index}_{safe_name}")
            config['output_config']['output_dir'] = output_dir
            result['output_dir'] = output_dir
            # 确保输出目录存在
            os.makedirs(output_dir, exist_ok=True)
            
            # 保存更新后的配置
            with open(temp_config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            
            # 运行主程序
            model = IntegratedModel(config_file=temp_config_file)
            model.run()
            
            # 提取结果
            if model.optimization_results:
                results_df = model.optimization_results.get('results_df')
                if results_df is not None:
                    # 生成汇总统计
                    summary_df = model.generate_summary_statistics(results_df)
                    if len(summary_df) > 0:
                        summary_dict = {}
                        for _, row in summary_df.iterrows():
                            indicator = row['指标']
                            value = row['数值']
                            unit = row.get('单位', '')
                            summary_dict[indicator] = {
                                'value': value,
                                'unit': unit
                            }
                        result['summary'] = summary_dict
                    else:
                        result['summary'] = None
                    
                    # 从输出文件中读取经济指标
                    output_file = os.path.join(output_dir, 'optimization_results.xlsx')
                    if os.path.exists(output_file):
                        try:
                            try:
                                economic_df = pd.read_excel(output_file, sheet_name='经济指标摘要')
                                if economic_df is not None and len(economic_df) > 0:
                                    economic_dict = dict(zip(economic_df['指标'], economic_df['数值']))
                                    
                                    result['economic'] = {}
                                    for key, value in economic_dict.items():
                                        value_str = str(value)
                                        if '电价' in key:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['tariff'] = float(match.group(1))
                                        elif 'IRR' in key or '内部收益率' in key:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['irr'] = float(match.group(1)) / 100
                                        elif '回收期' in key:
                                            if '无法回收' not in value_str:
                                                match = re.search(r'(\d+\.?\d*)', value_str)
                                                if match:
                                                    result['economic']['payback_period'] = float(match.group(1))
                                        elif '投资' in key and '总' in key:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['total_investment'] = float(match.group(1))
                                        elif '上网电量' in key:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                result['economic']['annual_generation'] = float(match.group(1))
                                        elif '弃电率' in key:
                                            match = re.search(r'(\d+\.?\d*)', value_str)
                                            if match:
                                                curtailment_value = float(match.group(1))
                                                if curtailment_value > 1:
                                                    result['economic']['curtailment_rate'] = curtailment_value / 100
                                                else:
                                                    result['economic']['curtailment_rate'] = curtailment_value
                            except Exception as e1:
                                pass
                        except Exception as e:
                            pass
                        
                        # 如果经济指标中没有弃电率，尝试从汇总统计中获取
                        if result.get('economic') and 'curtailment_rate' not in result['economic']:
                            if result.get('summary') and '系统总弃电率' in result['summary']:
                                summary_curtailment = result['summary']['系统总弃电率']['value']
                                if summary_curtailment is not None:
                                    result['economic']['curtailment_rate'] = summary_curtailment / 100
            
            result['success'] = True
            result['runtime'] = time.time() - start_time
            
        except Exception as e:
            result['success'] = False
            error_type = type(e).__name__
            error_msg = str(e)
            # 记录完整的错误信息（包含类型和堆栈）
            try:
                import traceback
                error_traceback = traceback.format_exc()
                result['error'] = f"[{error_type}] {error_msg}"
                result['error_full'] = error_traceback
                result['error_type'] = error_type
            except:
                result['error'] = f"[{error_type}] {error_msg}"
                result['error_type'] = error_type
            result['runtime'] = time.time() - start_time
        
        finally:
            # 清理临时配置文件
            if 'temp_config_file' in locals() and os.path.exists(temp_config_file):
                try:
                    os.remove(temp_config_file)
                except:
                    pass
        
        return result
    
    def _retry_schemes_sequential(self, failed_schemes: List[Dict], should_plot: bool = False):
        """串行重试失败的方案（支持分批处理）"""
        total_schemes = len(failed_schemes)
        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size
        
        for batch_idx in range(num_batches):
            start_idx = batch_idx * self.batch_size
            end_idx = min(start_idx + self.batch_size, total_schemes)
            batch_schemes = failed_schemes[start_idx:end_idx]
            
            if num_batches > 1:
                print(f"\n  重试第 {batch_idx + 1}/{num_batches} 批方案 (方案 {start_idx + 1}-{end_idx}/{total_schemes})...")
            
            for scheme in batch_schemes:
                print(f"  重试方案 {scheme['index']}: {scheme['name']}")
                result = self._run_single_scheme_with_plot_control(scheme, should_plot=should_plot)
                if result:
                    # 更新结果（替换原来的失败结果）
                    for i, old_result in enumerate(self.results):
                        if old_result['scheme_index'] == result['scheme_index']:
                            result['_was_failed'] = True  # 标记这是重试的
                            self.results[i] = result
                            status = "✓" if result['success'] else "✗"
                            print(f"    {status} 方案 {scheme['index']}: {scheme['name']} "
                                  f"(耗时: {result['runtime']:.2f}秒)")
                            if not result['success']:
                                print(f"      错误: {result.get('error', '未知错误')}")
                            break
            
            # 如果不是最后一批，进行休息和资源清理
            if batch_idx < num_batches - 1:
                print(f"\n  第 {batch_idx + 1} 批重试完成，休息 {self.rest_time} 秒并清理资源...")
                self._cleanup_resources()
                time.sleep(self.rest_time)
                print(f"  休息结束，继续重试下一批...")
    
    def _retry_schemes_parallel(self, failed_schemes: List[Dict], should_plot: bool = False):
        """并行重试失败的方案（支持分批处理）"""
        if not failed_schemes:
            return
        
        total_schemes = len(failed_schemes)
        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size
        
        # 设置多进程启动方法
        if sys.platform == 'win32':
            try:
                multiprocessing.set_start_method('spawn', force=True)
            except RuntimeError:
                pass
        
        total_completed = 0
        
        for batch_idx in range(num_batches):
            start_idx = batch_idx * self.batch_size
            end_idx = min(start_idx + self.batch_size, total_schemes)
            batch_schemes = failed_schemes[start_idx:end_idx]
            
            if num_batches > 1:
                print(f"\n  重试第 {batch_idx + 1}/{num_batches} 批方案 (方案 {start_idx + 1}-{end_idx}/{total_schemes})...")
            
            # 准备当前批次的参数列表
            args_list = [
                (
                    scheme,
                    self.base_config,
                    self.config_file,
                    should_plot,
                    current_dir
                )
                for scheme in batch_schemes
            ]
            
            batch_completed = 0
            batch_total = len(batch_schemes)
            
            try:
                with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
                    future_to_scheme = {
                        executor.submit(_run_single_scheme_worker, args): args[0]
                        for args in args_list
                    }
                    
                    for future in as_completed(future_to_scheme):
                        scheme = future_to_scheme[future]
                        batch_completed += 1
                        total_completed += 1
                        
                        try:
                            result = future.result(timeout=None)
                            # 更新结果（替换原来的失败结果）
                            for i, old_result in enumerate(self.results):
                                if old_result['scheme_index'] == result['scheme_index']:
                                    result['_was_failed'] = True  # 标记这是重试的
                                    self.results[i] = result
                                    status = "✓" if result['success'] else "✗"
                                    print(f"  [{total_completed}/{total_schemes}] {status} 方案 {scheme['index']}: {scheme['name']} "
                                          f"(耗时: {result['runtime']:.2f}秒)")
                                    if not result['success']:
                                        print(f"      错误: {result.get('error', '未知错误')}")
                                    break
                        except Exception as e:
                            print(f"  [{total_completed}/{total_schemes}] ✗ 方案 {scheme['index']}: {scheme['name']} - 处理异常: {str(e)}")
            
            except Exception as e:
                print(f"\n第 {batch_idx + 1} 批并行重试出错: {str(e)}")
                print("回退到串行重试模式处理当前批次...")
                # 回退到串行处理当前批次
                for scheme in batch_schemes:
                    result = self._run_single_scheme_with_plot_control(scheme, should_plot=should_plot)
                    if result:
                        for i, old_result in enumerate(self.results):
                            if old_result['scheme_index'] == result['scheme_index']:
                                result['_was_failed'] = True
                                self.results[i] = result
                                total_completed += 1
                                break
            
            # 如果不是最后一批，进行休息和资源清理
            if batch_idx < num_batches - 1:
                print(f"\n  第 {batch_idx + 1} 批重试完成，休息 {self.rest_time} 秒并清理资源...")
                self._cleanup_resources()
                time.sleep(self.rest_time)
                print(f"  休息结束，继续重试下一批...")
    
    def _plot_schemes_sequential(self, schemes: List[Dict]):
        """串行为选定的方案重新运行并画图（支持分批处理）"""
        total_schemes = len(schemes)
        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size
        
        for batch_idx in range(num_batches):
            start_idx = batch_idx * self.batch_size
            end_idx = min(start_idx + self.batch_size, total_schemes)
            batch_schemes = schemes[start_idx:end_idx]
            
            if num_batches > 1:
                print(f"\n  绘图第 {batch_idx + 1}/{num_batches} 批方案 (方案 {start_idx + 1}-{end_idx}/{total_schemes})...")
            
            for scheme in batch_schemes:
                print(f"  为方案 {scheme['index']}: {scheme['name']} 生成图表...")
                result = self._run_single_scheme_with_plot_control(scheme, should_plot=True)
                if result and result['success']:
                    print(f"    ✓ 方案 {scheme['index']} 图表生成完成 (耗时: {result['runtime']:.2f}秒)")
                else:
                    print(f"    ✗ 方案 {scheme['index']} 图表生成失败: {result.get('error', '未知错误') if result else '无结果'}")
            
            # 如果不是最后一批，进行休息和资源清理
            if batch_idx < num_batches - 1:
                print(f"\n  第 {batch_idx + 1} 批绘图完成，休息 {self.rest_time} 秒并清理资源...")
                self._cleanup_resources()
                time.sleep(self.rest_time)
                print(f"  休息结束，继续绘制下一批...")
    
    def _plot_schemes_parallel(self, schemes: List[Dict]):
        """并行为选定的方案重新运行并画图（支持分批处理）"""
        if not schemes:
            return
        
        total_schemes = len(schemes)
        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size
        
        # 设置多进程启动方法
        if sys.platform == 'win32':
            try:
                multiprocessing.set_start_method('spawn', force=True)
            except RuntimeError:
                pass
        
        total_completed = 0
        
        for batch_idx in range(num_batches):
            start_idx = batch_idx * self.batch_size
            end_idx = min(start_idx + self.batch_size, total_schemes)
            batch_schemes = schemes[start_idx:end_idx]
            
            if num_batches > 1:
                print(f"\n  绘图第 {batch_idx + 1}/{num_batches} 批方案 (方案 {start_idx + 1}-{end_idx}/{total_schemes})...")
            
            # 准备当前批次的参数列表
            args_list = [
                (
                    scheme,
                    self.base_config,
                    self.config_file,
                    True,  # should_plot = True
                    current_dir
                )
                for scheme in batch_schemes
            ]
            
            batch_completed = 0
            batch_total = len(batch_schemes)
            
            try:
                with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
                    future_to_scheme = {
                        executor.submit(_run_single_scheme_worker, args): args[0]
                        for args in args_list
                    }
                    
                    for future in as_completed(future_to_scheme):
                        scheme = future_to_scheme[future]
                        batch_completed += 1
                        total_completed += 1
                        
                        try:
                            result = future.result(timeout=None)
                            status = "✓" if result['success'] else "✗"
                            print(f"  [{total_completed}/{total_schemes}] {status} 方案 {scheme['index']}: {scheme['name']} "
                                  f"(耗时: {result['runtime']:.2f}秒)")
                            if not result['success']:
                                print(f"      错误: {result.get('error', '未知错误')}")
                        except Exception as e:
                            print(f"  [{total_completed}/{total_schemes}] ✗ 方案 {scheme['index']}: {scheme['name']} - 处理异常: {str(e)}")
            
            except Exception as e:
                print(f"\n第 {batch_idx + 1} 批并行绘图出错: {str(e)}")
                print("回退到串行绘图模式处理当前批次...")
                # 回退到串行处理当前批次
                for scheme in batch_schemes:
                    result = self._run_single_scheme_with_plot_control(scheme, should_plot=True)
                    if result and result['success']:
                        total_completed += 1
                        print(f"    ✓ 方案 {scheme['index']} 图表生成完成 (耗时: {result['runtime']:.2f}秒)")
                    else:
                        print(f"    ✗ 方案 {scheme['index']} 图表生成失败: {result.get('error', '未知错误') if result else '无结果'}")
            
            # 如果不是最后一批，进行休息和资源清理
            if batch_idx < num_batches - 1:
                print(f"\n  第 {batch_idx + 1} 批绘图完成，休息 {self.rest_time} 秒并清理资源...")
                self._cleanup_resources()
                time.sleep(self.rest_time)
                print(f"  休息结束，继续绘制下一批...")
    
    def run_all_schemes(self):
        """
        运行所有方案（三步流程：第一步全部不画图，第二步重试失败方案，第三步为前N名方案画图）
        """
        if not self.schemes:
            print("错误: 没有可运行的方案")
            return
        
        print(f"\n{'='*60}")
        print(f"开始批量处理 {len(self.schemes)} 个方案（三步流程）")
        print(f"{'='*60}")
        
        # ========== 第一步：计算全部方案，统计上网电价，此时不画图 ==========
        print(f"\n【第一步】计算全部方案（不画图）...")
        print(f"{'='*60}")
        total_start_time = time.time()
        self.results = []
        
        # 决定是否使用并行处理
        use_parallel = self.max_workers > 1 and len(self.schemes) > 1
        
        if use_parallel:
            print(f"使用并行处理模式，并发数: {self.max_workers}")
            self._run_all_schemes_parallel(should_plot=False)
        else:
            print("使用串行处理模式")
            self._run_all_schemes_sequential(should_plot=False)
        
        first_step_time = time.time() - total_start_time
        successful_count = sum(1 for r in self.results if r['success'])
        failed_count = len(self.results) - successful_count
        print(f"\n第一步完成！成功: {successful_count}, 失败: {failed_count}, 耗时: {first_step_time:.2f}秒")
        
        # ========== 第二步：检查失败的方案，多次重试 ==========
        failed_schemes = []
        for i, result in enumerate(self.results):
            if not result['success']:
                # 找到对应的方案
                for scheme in self.schemes:
                    if scheme['index'] == result['scheme_index']:
                        failed_schemes.append(scheme)
                        break
        
        if failed_schemes:
            total_retry_times = self.parallel_retry_times + self.sequential_retry_times
            print(f"\n【第二步】重试失败的方案（共 {len(failed_schemes)} 个）...")
            print(f"  重试策略: 先并行重试 {self.parallel_retry_times} 次，再串行重试 {self.sequential_retry_times} 次")
            print(f"{'='*60}")
            retry_start_time = time.time()
            
            # 多次重试逻辑
            remaining_failed = failed_schemes.copy()
            total_retry_successful = 0
            retry_attempt = 0
            
            # ========== 第一阶段：并行重试 ==========
            if self.parallel_retry_times > 0:
                if not use_parallel:
                    print(f"\n【第二阶段-1】跳过并行重试：系统不支持并行处理（max_workers=1 或只有1个方案）")
                else:
                    print(f"\n【第二阶段-1】并行重试（共 {self.parallel_retry_times} 次）...")
            
            if self.parallel_retry_times > 0 and use_parallel:
                for parallel_attempt in range(1, self.parallel_retry_times + 1):
                    if not remaining_failed:
                        break
                    
                    retry_attempt += 1
                    print(f"\n  并行重试第 {parallel_attempt}/{self.parallel_retry_times} 次（剩余 {len(remaining_failed)} 个失败方案）...")
                    
                    # 在重试前清理资源和临时文件
                    print(f"  清理资源和临时文件...")
                    for scheme in remaining_failed:
                        self._cleanup_scheme_output(scheme)
                    self._cleanup_resources()
                    
                    if parallel_attempt > 1:
                        print(f"  等待 {self.retry_delay} 秒后继续...")
                        time.sleep(self.retry_delay)
                    
                    # 执行并行重试
                    self._retry_schemes_parallel(remaining_failed, should_plot=False)
                    
                    # 检查哪些方案重试成功
                    newly_successful = []
                    still_failed = []
                    for scheme in remaining_failed:
                        # 查找对应的结果
                        result_found = False
                        for result in self.results:
                            if result['scheme_index'] == scheme['index']:
                                if result['success']:
                                    newly_successful.append(scheme)
                                    result['_was_failed'] = True
                                    result['_retry_attempt'] = retry_attempt
                                    result['_retry_mode'] = 'parallel'
                                else:
                                    still_failed.append(scheme)
                                    # 记录重试次数
                                    if '_retry_attempts' not in result:
                                        result['_retry_attempts'] = []
                                    result['_retry_attempts'].append({
                                        'attempt': retry_attempt,
                                        'mode': 'parallel',
                                        'error': result.get('error', '未知错误')
                                    })
                                result_found = True
                                break
                        if not result_found:
                            still_failed.append(scheme)
                    
                    if newly_successful:
                        print(f"  ✓ 并行重试第 {parallel_attempt} 次成功: {len(newly_successful)} 个方案")
                        total_retry_successful += len(newly_successful)
                    
                    remaining_failed = still_failed
                    
                    if remaining_failed:
                        print(f"  ✗ 并行重试第 {parallel_attempt} 次后仍有 {len(remaining_failed)} 个方案失败")
                        if parallel_attempt < self.parallel_retry_times:
                            print(f"  将在 {self.retry_delay} 秒后进行下一次并行重试...")
            
            # ========== 第二阶段：串行重试 ==========
            if self.sequential_retry_times > 0:
                if not remaining_failed:
                    print(f"\n【第二阶段-2】跳过串行重试：所有失败方案已在并行重试中成功")
                else:
                    print(f"\n【第二阶段-2】串行重试（共 {self.sequential_retry_times} 次）...")
                    if self.parallel_retry_times > 0:
                        print(f"  并行重试后仍有 {len(remaining_failed)} 个失败方案，开始串行重试...")
                    else:
                        print(f"  仍有 {len(remaining_failed)} 个失败方案，开始串行重试...")
            
            if self.sequential_retry_times > 0 and remaining_failed:
                
                for sequential_attempt in range(1, self.sequential_retry_times + 1):
                    if not remaining_failed:
                        break
                    
                    retry_attempt += 1
                    print(f"\n  串行重试第 {sequential_attempt}/{self.sequential_retry_times} 次（剩余 {len(remaining_failed)} 个失败方案）...")
                    
                    # 在重试前清理资源和临时文件
                    print(f"  清理资源和临时文件...")
                    for scheme in remaining_failed:
                        self._cleanup_scheme_output(scheme)
                    self._cleanup_resources()
                    
                    if sequential_attempt > 1:
                        print(f"  等待 {self.retry_delay} 秒后继续...")
                        time.sleep(self.retry_delay)
                    
                    # 执行串行重试
                    self._retry_schemes_sequential(remaining_failed, should_plot=False)
                    
                    # 检查哪些方案重试成功
                    newly_successful = []
                    still_failed = []
                    for scheme in remaining_failed:
                        # 查找对应的结果
                        result_found = False
                        for result in self.results:
                            if result['scheme_index'] == scheme['index']:
                                if result['success']:
                                    newly_successful.append(scheme)
                                    result['_was_failed'] = True
                                    result['_retry_attempt'] = retry_attempt
                                    result['_retry_mode'] = 'sequential'
                                else:
                                    still_failed.append(scheme)
                                    # 记录重试次数
                                    if '_retry_attempts' not in result:
                                        result['_retry_attempts'] = []
                                    result['_retry_attempts'].append({
                                        'attempt': retry_attempt,
                                        'mode': 'sequential',
                                        'error': result.get('error', '未知错误')
                                    })
                                result_found = True
                                break
                        if not result_found:
                            still_failed.append(scheme)
                    
                    if newly_successful:
                        print(f"  ✓ 串行重试第 {sequential_attempt} 次成功: {len(newly_successful)} 个方案")
                        total_retry_successful += len(newly_successful)
                    
                    remaining_failed = still_failed
                    
                    if remaining_failed:
                        print(f"  ✗ 串行重试第 {sequential_attempt} 次后仍有 {len(remaining_failed)} 个方案失败")
                        if sequential_attempt < self.sequential_retry_times:
                            print(f"  将在 {self.retry_delay} 秒后进行下一次串行重试...")
            
            retry_time = time.time() - retry_start_time
            final_failed = len(remaining_failed)
            print(f"\n第二步完成！")
            print(f"  重试成功: {total_retry_successful} 个方案")
            print(f"  最终仍失败: {final_failed} 个方案")
            print(f"  总耗时: {retry_time:.2f}秒")
            
            if final_failed > 0:
                print(f"\n  最终失败的方案:")
                for scheme in remaining_failed:
                    for result in self.results:
                        if result['scheme_index'] == scheme['index']:
                            error_msg = result.get('error', '未知错误')
                            # 截断过长的错误信息
                            if len(error_msg) > 100:
                                error_msg = error_msg[:100] + "..."
                            print(f"    方案 {scheme['index']}: {scheme['name']} - {error_msg}")
                            break
        else:
            print(f"\n【第二步】跳过：没有失败的方案需要重试")
        
        # ========== 第三步：根据得到的上网电价，画图 ==========
        # 筛选出成功的方案，且包含上网电价数据
        successful_results = [
            result for result in self.results 
            if result['success'] and result.get('economic') and result['economic'].get('tariff') is not None
        ]
        
        if successful_results:
            # 按上网电价从低到高排序
            sorted_results = sorted(successful_results, key=lambda x: x['economic']['tariff'])
            
            # 取前N名方案进行绘图（N = max_plot_schemes，但不超过成功方案数）
            top_n = min(self.max_plot_schemes, len(sorted_results))
            top_schemes = sorted_results[:top_n]
            
            print(f"\n【第三步】为前 {top_n} 名方案重新运行并画图...")
            print(f"{'='*60}")
            print(f"  前 {top_n} 名方案（按上网电价从低到高）：")
            for rank, result in enumerate(top_schemes, start=1):
                print(f"    第{rank}名: 方案序号 {result['scheme_index']}, "
                      f"方案名称: {result['scheme_name']}, "
                      f"上网电价: {result['economic']['tariff']:.4f} 元/kWh")
            
            plot_start_time = time.time()
            
            # 找到对应的方案对象
            top_scheme_objects = []
            for result in top_schemes:
                for scheme in self.schemes:
                    if scheme['index'] == result['scheme_index']:
                        top_scheme_objects.append(scheme)
                        break
            
            if use_parallel:
                self._plot_schemes_parallel(top_scheme_objects)
            else:
                self._plot_schemes_sequential(top_scheme_objects)
            
            plot_time = time.time() - plot_start_time
            print(f"\n第三步完成！已为前 {top_n} 名方案生成图表，耗时: {plot_time:.2f}秒")
        else:
            print(f"\n【第三步】跳过：没有成功运行且包含上网电价数据的方案")
        
        total_time = time.time() - total_start_time
        self._print_summary(total_time)
    
    def _cleanup_resources(self):
        """清理资源（垃圾回收、matplotlib清理等）"""
        import gc
        try:
            # 强制垃圾回收
            gc.collect()
            # 清理matplotlib图形
            try:
                import matplotlib.pyplot as plt
                plt.close('all')
            except:
                pass
        except:
            pass
    
    def _cleanup_scheme_output(self, scheme: Dict):
        """
        清理方案相关的输出目录和临时文件
        
        参数:
        - scheme: 方案字典
        """
        try:
            scheme_index = scheme['index']
            scheme_name = scheme['name']
            safe_name = scheme_name.replace('/', '_').replace('\\', '_').replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_').replace('<', '_').replace('>', '_').replace('|', '_')
            
            # 清理输出目录
            if self.base_config and 'output_config' in self.base_config:
                output_dir_base = self.base_config['output_config'].get('output_dir', '')
                if output_dir_base:
                    if not os.path.isabs(output_dir_base):
                        output_dir_base = os.path.join(current_dir, output_dir_base)
                    output_dir = os.path.join(output_dir_base, f"方案_{scheme_index}_{safe_name}")
                    if os.path.exists(output_dir):
                        try:
                            shutil.rmtree(output_dir)
                            print(f"    已清理输出目录: {output_dir}")
                        except Exception as e:
                            print(f"    清理输出目录失败: {e}")
            
            # 清理临时配置文件
            import glob
            temp_patterns = [
                f'config_temp_{scheme_index}_*.json',
                f'config_temp_*_{scheme_index}_*.json'
            ]
            for pattern in temp_patterns:
                for temp_file in glob.glob(pattern):
                    try:
                        if os.path.exists(temp_file):
                            os.remove(temp_file)
                    except Exception as e:
                        pass  # 忽略清理临时文件时的错误
        except Exception as e:
            pass  # 忽略清理过程中的错误
    
    def _run_all_schemes_sequential(self, should_plot=False):
        """串行运行所有方案（支持分批处理）"""
        total_schemes = len(self.schemes)
        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size
        
        for batch_idx in range(num_batches):
            start_idx = batch_idx * self.batch_size
            end_idx = min(start_idx + self.batch_size, total_schemes)
            batch_schemes = self.schemes[start_idx:end_idx]
            
            print(f"\n处理第 {batch_idx + 1}/{num_batches} 批方案 (方案 {start_idx + 1}-{end_idx}/{total_schemes})...")
            
            # 处理当前批次
            for scheme in batch_schemes:
                result = self._run_single_scheme_with_plot_control(scheme, should_plot)
                if result:
                    self.results.append(result)
            
            # 如果不是最后一批，进行休息和资源清理
            if batch_idx < num_batches - 1:
                print(f"\n第 {batch_idx + 1} 批完成，休息 {self.rest_time} 秒并清理资源...")
                self._cleanup_resources()
                time.sleep(self.rest_time)
                print(f"休息结束，继续处理下一批...")
    
    def _run_all_schemes_parallel(self, should_plot=False):
        """并行运行所有方案（支持分批处理）"""
        total_schemes = len(self.schemes)
        num_batches = (total_schemes + self.batch_size - 1) // self.batch_size
        
        # 设置多进程启动方法（Windows需要spawn）
        # 注意：如果已经设置过，force=False会抛出异常，所以用try-except
        if sys.platform == 'win32':
            try:
                multiprocessing.set_start_method('spawn', force=True)
            except RuntimeError:
                # 已经设置过，忽略
                pass
        
        all_results_dict = {}
        total_completed = 0
        
        for batch_idx in range(num_batches):
            start_idx = batch_idx * self.batch_size
            end_idx = min(start_idx + self.batch_size, total_schemes)
            batch_schemes = self.schemes[start_idx:end_idx]
            
            print(f"\n处理第 {batch_idx + 1}/{num_batches} 批方案 (方案 {start_idx + 1}-{end_idx}/{total_schemes})...")
            
            # 准备当前批次的参数列表
            args_list = [
                (
                    scheme,
                    self.base_config,
                    self.config_file,
                    should_plot,
                    current_dir
                )
                for scheme in batch_schemes
            ]
            
            # 使用进程池并行处理当前批次
            batch_completed = 0
            batch_total = len(batch_schemes)
            batch_results_dict = {}
            
            try:
                with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
                    # 提交当前批次的所有任务
                    future_to_scheme = {
                        executor.submit(_run_single_scheme_worker, args): args[0]
                        for args in args_list
                    }
                    
                    # 收集当前批次的结果
                    for future in as_completed(future_to_scheme):
                        scheme = future_to_scheme[future]
                        batch_completed += 1
                        total_completed += 1
                        
                        try:
                            result = future.result(timeout=None)
                            batch_results_dict[scheme['index']] = result
                            
                            # 打印进度
                            status = "✓" if result['success'] else "✗"
                            print(f"[{total_completed}/{total_schemes}] {status} 方案 {scheme['index']}: {scheme['name']} "
                                  f"(耗时: {result['runtime']:.2f}秒)")
                            if not result['success']:
                                print(f"    错误: {result.get('error', '未知错误')}")
                        except Exception as e:
                            # 处理异常
                            print(f"[{total_completed}/{total_schemes}] ✗ 方案 {scheme['index']}: {scheme['name']} - 处理异常: {str(e)}")
                            batch_results_dict[scheme['index']] = {
                                'scheme_name': scheme['name'],
                                'scheme_index': scheme['index'],
                                'sources': scheme['sources'],
                                'success': False,
                                'error': str(e),
                                'output_dir': None,
                                'summary': None,
                                'economic': None,
                                'runtime': 0
                            }
            
            except Exception as e:
                print(f"\n第 {batch_idx + 1} 批并行处理出错: {str(e)}")
                print("回退到串行处理模式处理当前批次...")
                traceback.print_exc()
                # 回退到串行处理当前批次
                for scheme in batch_schemes:
                    result = self._run_single_scheme_with_plot_control(scheme, should_plot)
                    if result:
                        batch_results_dict[scheme['index']] = result
                        total_completed += 1
            
            # 合并当前批次的结果
            all_results_dict.update(batch_results_dict)
            
            # 如果不是最后一批，进行休息和资源清理
            if batch_idx < num_batches - 1:
                print(f"\n第 {batch_idx + 1} 批完成，休息 {self.rest_time} 秒并清理资源...")
                self._cleanup_resources()
                time.sleep(self.rest_time)
                print(f"休息结束，继续处理下一批...")
        
        # 按方案索引排序结果
        self.results = [all_results_dict[i] for i in sorted(all_results_dict.keys())]
    
    def _print_summary(self, total_time):
        """打印汇总信息"""
        print(f"\n{'='*60}")
        print(f"批量处理完成！")
        print(f"  总方案数: {len(self.schemes)}")
        print(f"  成功: {sum(1 for r in self.results if r['success'])}")
        print(f"  失败: {sum(1 for r in self.results if not r['success'])}")
        print(f"  总耗时: {total_time:.2f} 秒 ({total_time/60:.1f} 分钟)")
        if len(self.schemes) > 1:
            avg_time = total_time / len(self.schemes)
            print(f"  平均每个方案: {avg_time:.2f} 秒")
        print(f"{'='*60}")
    
    def generate_summary_report(self, output_file='批量处理结果汇总.xlsx'):
        """生成汇总报告"""
        if not self.results:
            print("没有结果可汇总")
            return
        
        print(f"\n生成汇总报告: {output_file}")
        
        # 找出前20名方案（先筛选弃电率和失负荷率都<10%，然后按上网电价从低到高排序）
        top_20_scheme_indices = set()
        top_20_results = []
        
        # 筛选出成功的方案，且包含上网电价数据
        successful_results = [
            result for result in self.results 
            if result['success'] and result.get('economic') and result['economic'].get('tariff') is not None
        ]
        
        if successful_results:
            # 第一步：筛选弃电率和失负荷率都低于10%的方案
            filtered_results = []
            for result in successful_results:
                curtailment_rate = None
                load_loss_rate = None
                
                # 从summary中获取弃电率
                if result.get('summary'):
                    summary = result['summary']
                    if '系统总弃电率' in summary:
                        curtailment_rate = summary['系统总弃电率']['value']
                
                # 从summary中获取主网支撑率
                if result.get('summary'):
                    summary = result['summary']
                    if '主网支撑率' in summary:
                        load_loss_rate = summary['主网支撑率']['value']
                    elif '失负荷率（主网支撑率）' in summary:
                        load_loss_rate = summary['失负荷率（主网支撑率）']['value']
                    elif '失负荷率' in summary:
                        load_loss_rate = summary['失负荷率']['value']
                
                # 检查是否满足条件：弃电率和主网支撑率都低于10%
                if curtailment_rate is not None and load_loss_rate is not None:
                    if curtailment_rate < 10.0 and load_loss_rate < 10.0:
                        filtered_results.append(result)
            
            print(f"\n【方案筛选】")
            print(f"  共找到 {len(successful_results)} 个有效方案")
            print(f"  筛选条件：弃电率 < 10% 且 主网支撑率 < 10%")
            print(f"  筛选后剩余 {len(filtered_results)} 个方案")
            
            if filtered_results:
                # 第二步：按上网电价从低到高排序
                sorted_results = sorted(filtered_results, key=lambda x: x['economic']['tariff'])
                
                # 取前20名
                top_20_results = sorted_results[:20]
                top_20_scheme_indices = {result['scheme_index'] for result in top_20_results}
                
                print(f"\n【前20名方案识别】")
                print(f"  前20名方案如下：")
                for rank, result in enumerate(top_20_results, start=1):
                    # 获取弃电率和主网支撑率用于显示
                    curtailment_rate = None
                    load_loss_rate = None
                    if result.get('summary'):
                        summary = result['summary']
                        if '系统总弃电率' in summary:
                            curtailment_rate = summary['系统总弃电率']['value']
                        if '主网支撑率' in summary:
                            load_loss_rate = summary['主网支撑率']['value']
                        elif '失负荷率（主网支撑率）' in summary:
                            load_loss_rate = summary['失负荷率（主网支撑率）']['value']
                        elif '失负荷率' in summary:
                            load_loss_rate = summary['失负荷率']['value']
                    
                    curtailment_str = f"{curtailment_rate:.2f}%" if curtailment_rate is not None else "N/A"
                    load_loss_str = f"{load_loss_rate:.2f}%" if load_loss_rate is not None else "N/A"
                    print(f"  第{rank}名: 方案序号 {result['scheme_index']}, "
                          f"方案名称: {result['scheme_name']}, "
                          f"弃电率: {curtailment_str}, "
                          f"主网支撑率: {load_loss_str}, "
                          f"上网电价: {result['economic']['tariff']:.4f} 元/kWh")
                
                # 最优方案信息
                if top_20_results:
                    optimal_result = top_20_results[0]
                    optimal_scheme_index = optimal_result['scheme_index']
                    optimal_tariff = optimal_result['economic']['tariff']
                    print(f"\n【最优方案】")
                    print(f"  方案序号: {optimal_scheme_index}")
                    print(f"  方案名称: {optimal_result['scheme_name']}")
                    print(f"  上网电价: {optimal_tariff:.4f} 元/kWh (最低)")
                    if optimal_result['economic'].get('irr'):
                        print(f"  IRR: {optimal_result['economic']['irr']*100:.2f}%")
                    if optimal_result['economic'].get('total_investment'):
                        print(f"  总投资: {optimal_result['economic']['total_investment']:.2f} 亿元")
            else:
                print(f"\n【注意】没有方案满足筛选条件（弃电率 < 10% 且 主网支撑率 < 10%）")
        else:
            print(f"\n【注意】无法识别前20名方案：没有成功运行且包含上网电价数据的方案")
        
        # 准备汇总数据
        summary_data = []
        for result in self.results:
            row = {
                '方案序号': result['scheme_index'],
                '方案名称': result['scheme_name'],
                '运行状态': '成功' if result['success'] else '失败',
                '运行时间(秒)': result['runtime'],
            }
            
            # 标记是否前20名方案
            if result['scheme_index'] in top_20_scheme_indices:
                # 找出排名
                rank = None
                for idx, top_result in enumerate(top_20_results, start=1):
                    if top_result['scheme_index'] == result['scheme_index']:
                        rank = idx
                        break
                if rank == 1:
                    row['是否最优方案'] = f'是（第{rank}名，上网电价最低）'
                else:
                    row['是否最优方案'] = f'是（第{rank}名）'
            else:
                row['是否最优方案'] = '否'
            
            # 添加电源配置
            for source_key, capacity in result['sources'].items():
                source_name_map = {
                    'hydro': '水电(万kW)',
                    'wind': '风电(万kW)',
                    'solar': '光伏(万kW)',
                    'thermal': '火电(万kW)',
                    'battery': '储能(万kW)',
                    'pumped_storage': '抽蓄(万kW)',
                    'gas': '气电(万kW)',
                    'csp': '光热(万kW)'
                }
                row[source_name_map.get(source_key, f'{source_key}(万kW)')] = capacity
            
            # 添加汇总统计
            if result['summary']:
                summary = result['summary']
                # 总装机容量：从"电源总装机规模"获取
                if '电源总装机规模' in summary:
                    row['总装机容量(万kW)'] = summary['电源总装机规模']['value']
                
                # 总发电量：从"系统总发电量"获取，单位是万kWh，转换为亿kWh (1亿kWh = 10000 万kWh)
                if '系统总发电量' in summary:
                    generation_万kwh = summary['系统总发电量']['value']  # 万kWh
                    row['总发电量(亿kWh)'] = generation_万kwh / 10000.0  # 万kWh转亿kWh
                
                # 弃电率：从"系统总弃电率"获取
                if '系统总弃电率' in summary:
                    row['弃电率(%)'] = summary['系统总弃电率']['value']
                
                # 主网支撑率：从"主网支撑率"获取
                if '主网支撑率' in summary:
                    row['主网支撑率(%)'] = summary['主网支撑率']['value']
                elif '失负荷率（主网支撑率）' in summary:
                    row['主网支撑率(%)'] = summary['失负荷率（主网支撑率）']['value']
                elif '失负荷率' in summary:
                    row['主网支撑率(%)'] = summary['失负荷率']['value']
                
                # 绿电占比：从"绿电占比"获取
                if '绿电占比' in summary:
                    row['绿电占比(%)'] = summary['绿电占比']['value']
                
                # 已移除：不再输出负荷率和绿电负荷率
                # # 负荷率：从"负荷率"获取
                # if '负荷率' in summary:
                #     row['负荷率(%)'] = summary['负荷率']['value']
                # 
                # # 绿电负荷率：从"绿电负荷率"获取
                # if '绿电负荷率' in summary:
                #     row['绿电负荷率(%)'] = summary['绿电负荷率']['value']
                
                # 火电利用小时数：从"火电年利用小时数"获取
                if '火电年利用小时数' in summary:
                    row['火电利用小时数(h)'] = summary['火电年利用小时数']['value']
                
                # 添加各电源的发电量（从汇总统计中获取，单位：万kWH，转换为亿kWh）
                source_generation_map = {
                    '水电总发电量': '水电发电量(亿kWh)',
                    '风电总发电量': '风电发电量(亿kWh)',
                    '光伏总发电量': '光伏发电量(亿kWh)',
                    '光热总发电量': '光热发电量(亿kWh)',
                    '火电总发电量': '火电发电量(亿kWh)',
                    '储能总放电量': '储能放电量(亿kWh)',
                    '储能总发电量': '储能放电量(亿kWh)',  # 兼容旧名称
                    '抽水蓄能总发电量': '抽蓄发电量(亿kWh)',
                    '气电总发电量': '气电发电量(亿kWh)'
                }
                for summary_key, row_key in source_generation_map.items():
                    if summary_key in summary:
                        generation_万kwh = summary[summary_key]['value']  # 万kWH
                        row[row_key] = generation_万kwh / 10000.0  # 转换为亿kWh
            
            # 添加经济指标
            if result['economic']:
                economic = result['economic']
                row['上网电价(元/kWh)'] = economic.get('tariff')
                row['IRR'] = economic.get('irr')
                row['投资回收期(年)'] = economic.get('payback_period')
                row['总投资(亿元)'] = economic.get('total_investment')
                row['年上网电量(亿kWh)'] = economic.get('annual_generation')
            
            summary_data.append(row)
        
        # 创建DataFrame
        df_summary = pd.DataFrame(summary_data)
        
        # 删除后三列（重试次数、是否重试成功、错误信息）
        columns_to_remove = ['重试次数', '是否重试成功', '错误信息', '重试历史']
        for col in columns_to_remove:
            if col in df_summary.columns:
                df_summary = df_summary.drop(columns=[col])
        
        # 调整列顺序，将"是否最优方案"列放在前面（方案序号和方案名称之后）
        columns = df_summary.columns.tolist()
        if '是否最优方案' in columns:
            columns.remove('是否最优方案')
            # 找到'方案名称'的位置
            if '方案名称' in columns:
                name_idx = columns.index('方案名称')
                columns.insert(name_idx + 1, '是否最优方案')
            else:
                columns.insert(2, '是否最优方案')
            df_summary = df_summary[columns]
        
        # 调整列顺序，将"火电利用小时数(h)"列放在倒数第二列，"上网电价(元/kWh)"列放在最后一列
        columns = df_summary.columns.tolist()
        # 先移除这两个列
        if '火电利用小时数(h)' in columns:
            columns.remove('火电利用小时数(h)')
        if '上网电价(元/kWh)' in columns:
            columns.remove('上网电价(元/kWh)')
        # 再添加到末尾
        if '火电利用小时数(h)' in df_summary.columns:
            columns.append('火电利用小时数(h)')
        if '上网电价(元/kWh)' in df_summary.columns:
            columns.append('上网电价(元/kWh)')
        df_summary = df_summary[columns]
        
        # 准备优选方案数据（前20名方案）
        df_top20 = None
        if top_20_scheme_indices:
            top20_rows = []
            for result in self.results:
                if result['scheme_index'] in top_20_scheme_indices:
                    # 找出排名
                    rank = None
                    for idx, top_result in enumerate(top_20_results, start=1):
                        if top_result['scheme_index'] == result['scheme_index']:
                            rank = idx
                            break
                    
                    # 从df_summary中提取对应行的数据
                    row_data = df_summary[df_summary['方案序号'] == result['scheme_index']].iloc[0].to_dict()
                    row_data['排名'] = rank
                    top20_rows.append(row_data)
            
            if top20_rows:
                df_top20 = pd.DataFrame(top20_rows)
                # 调整列顺序，将排名放在最前面
                top20_columns = df_top20.columns.tolist()
                if '排名' in top20_columns:
                    top20_columns.remove('排名')
                    top20_columns.insert(0, '排名')
                # 调整列顺序，将"火电利用小时数(h)"列放在倒数第二列，"上网电价(元/kWh)"列放在最后一列
                if '火电利用小时数(h)' in top20_columns:
                    top20_columns.remove('火电利用小时数(h)')
                if '上网电价(元/kWh)' in top20_columns:
                    top20_columns.remove('上网电价(元/kWh)')
                # 再添加到末尾
                if '火电利用小时数(h)' in df_top20.columns:
                    top20_columns.append('火电利用小时数(h)')
                if '上网电价(元/kWh)' in df_top20.columns:
                    top20_columns.append('上网电价(元/kWh)')
                df_top20 = df_top20[top20_columns]
                # 按排名列进行排序
                df_top20 = df_top20.sort_values(by='排名', ascending=True).reset_index(drop=True)
        
        # 保存到Excel，并添加格式化
        from openpyxl import load_workbook
        from openpyxl.styles import PatternFill, Font
        from zipfile import BadZipFile
        
        # 使用安全的Excel写入函数，支持多个sheet
        print(f"  正在保存汇总报告到: {output_file}")
        try:
            # 使用ExcelWriter支持多个sheet
            with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
                df_summary.to_excel(writer, index=False, sheet_name='全部方案')
                if df_top20 is not None and len(df_top20) > 0:
                    df_top20.to_excel(writer, index=False, sheet_name='优选方案')
            print(f"  ✓ Excel文件已成功保存")
        except Exception as e:
            print(f"  ✗ 保存Excel文件失败: {e}")
            # 如果安全写入失败，尝试直接写入（作为备用）
            try:
                with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
                    df_summary.to_excel(writer, index=False, sheet_name='全部方案')
                    if df_top20 is not None and len(df_top20) > 0:
                        df_top20.to_excel(writer, index=False, sheet_name='优选方案')
                print(f"  ✓ 使用备用方法成功保存")
            except Exception as e2:
                print(f"  ✗ 备用保存方法也失败: {e2}")
                raise
        
        # 加载工作簿以添加格式化
        try:
            wb = load_workbook(output_file)
            
            # 格式化"全部方案"sheet
            if '全部方案' in wb.sheetnames:
                ws = wb['全部方案']
                
                # 找到"是否最优方案"列的索引
                optimal_col_idx = None
                for idx, cell in enumerate(ws[1], start=1):
                    if cell.value and '是否最优方案' in str(cell.value):
                        optimal_col_idx = idx
                        break
                
                # 找到前20名方案所在的行（从第2行开始，第1行是标题）
                if optimal_col_idx and top_20_scheme_indices:
                    for row_idx, row in enumerate(ws.iter_rows(min_row=2, max_row=ws.max_row), start=2):
                        # 检查是否是前20名方案行
                        optimal_cell = row[optimal_col_idx - 1]  # 列索引从1开始，数组索引从0开始
                        if optimal_cell.value and '是' in str(optimal_cell.value):
                            # 高亮前20名方案行（浅黄色背景）
                            fill = PatternFill(start_color='FFFF99', end_color='FFFF99', fill_type='solid')
                            bold_font = Font(bold=True)
                            for cell in row:
                                cell.fill = fill
                                cell.font = bold_font
            
            # 格式化"优选方案"sheet
            if '优选方案' in wb.sheetnames:
                ws_top10 = wb['优选方案']
                # 高亮所有优选方案行（浅黄色背景）
                fill = PatternFill(start_color='FFFF99', end_color='FFFF99', fill_type='solid')
                bold_font = Font(bold=True)
                for row in ws_top10.iter_rows(min_row=2, max_row=ws_top10.max_row):
                    for cell in row:
                        cell.fill = fill
                        cell.font = bold_font
            
            # 保存格式化后的工作簿
            wb.save(output_file)
        except Exception as e:
            # 如果格式化失败，不影响Excel文件的保存
            print(f"  注意：无法添加Excel格式化: {e}")
        
        print(f"\n✓ 汇总报告已保存: {output_file}")
        print(f"  包含 {len(summary_data)} 个方案的结果")
        if top_20_scheme_indices:
            print(f"  前20名方案已在报告中标记并高亮显示（共 {len(top_20_scheme_indices)} 个方案）")
            if top_20_results:
                print(f"  最优方案: 方案序号 {top_20_results[0]['scheme_index']}，上网电价: {top_20_results[0]['economic']['tariff']:.4f} 元/kWh")
            if df_top20 is not None and len(df_top20) > 0:
                print(f"  优选方案已复制到Sheet2（共 {len(df_top20)} 个方案）")


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='批量处理电源配置方案')
    parser.add_argument('--excel', '-e', type=str, default='电源配置方案_共10种.xlsx',
                        help='Excel文件路径（包含多种电源配置方案）')
    parser.add_argument('--config', '-c', type=str, default='封装程序/config.json',
                        help='基础配置文件路径')
    parser.add_argument('--output', '-o', type=str, default='批量处理结果汇总.xlsx',
                        help='汇总报告输出文件路径')
    
    args = parser.parse_args()
    
    # 检查文件路径
    if not os.path.exists(args.config):
        print(f"错误: 配置文件不存在: {args.config}")
        return
    
    excel_path = args.excel
    if not os.path.isabs(excel_path):
        # 相对路径：尝试多个可能的位置
        possible_paths = [
            excel_path,
            os.path.join('封装程序', excel_path),
            os.path.join(os.path.dirname(args.config), excel_path)
        ]
        for path in possible_paths:
            if os.path.exists(path):
                excel_path = path
                break
    
    if not os.path.exists(excel_path):
        print(f"错误: Excel文件不存在: {excel_path}")
        print(f"请确保文件存在，或使用 --excel 参数指定完整路径")
        return
    
    # 创建批量处理器
    processor = BatchProcessor(config_file=args.config, excel_file=excel_path)
    
    try:
        # 加载基础配置
        processor.load_base_config()
        
        # 读取Excel方案
        processor.read_excel_schemes()
        
        # 运行所有方案
        processor.run_all_schemes()
        
        # 生成汇总报告
        processor.generate_summary_report(output_file=args.output)
        
        print("\n批量处理完成！")
        
    except Exception as e:
        print(f"\n错误: {str(e)}")
        traceback.print_exc()


if __name__ == '__main__':
    main()

