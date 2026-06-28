#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
参数配置编辑器（完整版）
用于方便地修改config.json中的参数，包括完整的电源配置和优先级设置
"""

import json
import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from typing import List
import numpy as np

# 添加路径以便导入DataLoader
current_dir = Path(__file__).parent
base_dir = current_dir.parent
sys.path.insert(0, str(base_dir / '03_模拟运行'))
try:
    from data_loader import DataLoader
except ImportError:
    # 如果导入失败，在测试时会提示
    DataLoader = None


class SimpleConfigEditor:
    def __init__(self, root):
        self.root = root
        self.root.title("参数配置编辑器")
        self.root.geometry("900x800")
        
        self.config_file = "config.json"
        self.config = {}
        self.entries = {}
        
        self.create_widgets()
        self.load_config()
        
    def create_widgets(self):
        # 主框架
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # 顶部按钮
        button_frame = ttk.Frame(main_frame)
        button_frame.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Button(button_frame, text="加载参数", command=self.load_config).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="保存参数", command=self.save_config).pack(side=tk.LEFT, padx=5)
        
        # 创建Notebook（标签页）
        notebook = ttk.Notebook(main_frame)
        notebook.pack(fill=tk.BOTH, expand=True)
        
        # 水电参数设置标签页
        sop_frame = ttk.Frame(notebook, padding="10")
        notebook.add(sop_frame, text="水电参数设置")
        self.create_sop_tab(sop_frame)
        
        # 电源参数设置标签页
        power_frame = ttk.Frame(notebook, padding="10")
        notebook.add(power_frame, text="电源参数设置")
        self.create_power_tab(power_frame)
        
        # 情景参数设置标签页
        opt_frame = ttk.Frame(notebook, padding="10")
        notebook.add(opt_frame, text="情景参数设置")
        self.create_simulation_tab(opt_frame)
        
        # 效益参数设置标签页
        out_frame = ttk.Frame(notebook, padding="10")
        notebook.add(out_frame, text="效益参数设置")
        self.create_output_tab(out_frame)
        
        # 方案设置标签页
        batch_frame = ttk.Frame(notebook, padding="10")
        notebook.add(batch_frame, text="方案设置")
        self.create_batch_tab(batch_frame)
    
    def create_sop_tab(self, parent):
        # 数据文件
        ttk.Label(parent, text="数据文件:", font=("", 10, "bold")).grid(row=0, column=0, sticky=tk.W, pady=5)
        
        self.create_entry_row(parent, "inflow_file", "入库流量文件:", 1, 
                             "sop_config.data_files.inflow_file")
        self.create_entry_row(parent, "lgZV_file", "水位-库容文件:", 2,
                             "sop_config.data_files.lgZV_file")
        self.create_entry_row(parent, "lgZQ_file", "水位-流量文件:", 3,
                             "sop_config.data_files.lgZQ_file")
        
        # 水位参数
        ttk.Label(parent, text="水位参数:", font=("", 10, "bold")).grid(row=4, column=0, sticky=tk.W, pady=(15, 5))
        
        self.create_entry_row(parent, "Z_dead", "死水位 (m):", 5,
                             "sop_config.water_level_params.Z_dead")
        self.create_entry_row(parent, "Z_normal", "正常蓄水位 (m):", 6,
                             "sop_config.water_level_params.Z_normal")
        self.create_entry_row(parent, "Z_control", "控制水位 (m):", 7,
                             "sop_config.water_level_params.Z_control")
        self.create_entry_row(parent, "Zstr", "初始水位 (m):", 8,
                             "sop_config.water_level_params.Zstr")
        
        # 电站参数
        ttk.Label(parent, text="电站参数:", font=("", 10, "bold")).grid(row=9, column=0, sticky=tk.W, pady=(15, 5))
        
        self.create_entry_row(parent, "K1", "出力系数:", 10,
                             "sop_config.power_station_params.K1")
        self.create_entry_row(parent, "qmin", "最小下泄流量 (m³/s):", 11,
                             "sop_config.power_station_params.qmin")
        self.create_entry_row(parent, "qmax", "最大下泄流量 (m³/s):", 12,
                             "sop_config.power_station_params.qmax")
        self.create_entry_row(parent, "Nfirm1", "保证出力 (万kW):", 13,
                             "sop_config.power_station_params.Nfirm1")
        self.create_entry_row(parent, "Nmax1", "最大出力 (万kW):", 14,
                             "sop_config.power_station_params.Nmax1")
        
        # 库容参数
        ttk.Label(parent, text="库容参数:", font=("", 10, "bold")).grid(row=15, column=0, sticky=tk.W, pady=(15, 5))
        
        self.create_entry_row(parent, "accuracy_storage", "库容计算精度 (m):", 16,
                             "sop_config.storage_params.accuracy_storage")
        self.create_entry_row(parent, "V_lower", "防洪库容 (亿m³):", 17,
                             "sop_config.power2water_params.V_lower")
        self.create_entry_row(parent, "V_upper", "正常蓄水位以下库容 (亿m³):", 18,
                             "sop_config.power2water_params.V_upper")
        
        parent.columnconfigure(1, weight=1)
    
    def create_power_tab(self, parent):
        # 创建滚动框架
        canvas = tk.Canvas(parent)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        # 电源配置
        power_sources = {
            'hydro': {'name': '水电', 'row': 0},
            'wind': {'name': '风电', 'row': 1},
            'solar': {'name': '光伏', 'row': 2},
            'thermal': {'name': '火电', 'row': 3},
            'battery': {'name': '储能', 'row': 4},
            'pumped_storage': {'name': '抽水蓄能', 'row': 5},
            'gas': {'name': '气电', 'row': 6},
            'csp': {'name': '光热', 'row': 7}
        }
        
        for source_key, source_info in power_sources.items():
            frame = ttk.LabelFrame(scrollable_frame, text=source_info['name'], padding="10")
            frame.grid(row=source_info['row'], column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
            
            # 启用开关
            self.create_checkbox_row(frame, f"{source_key}_enabled", "启用", 0,
                                    f"optimization_config.power_sources.{source_key}.enabled")
            
            # 优先级（数值越小优先级越高）
            self.create_entry_row(frame, f"{source_key}_priority", "优先级 (数值越小优先级越高):", 1,
                                 path_key=None)  # 优先级不直接存储在power_sources中，需要特殊处理
            
            # 装机容量
            self.create_entry_row(frame, f"{source_key}_capacity", "装机容量 (万kW):", 2,
                                 f"optimization_config.power_sources.{source_key}.installed_capacity")
            
            # 出力系数文件路径（新方法，根据《各电源出力计算方法》）
            row_offset = 3
            if source_key in ['wind', 'solar', 'csp']:
                # 出力系数文件路径（新方法：从Excel第1列读取出力系数，计算出力 = 出力系数 × 装机容量）
                # 注意：气电不再使用出力系数文件，而是作为调节电源根据通道需求动态出力
                self.create_entry_row(frame, f"{source_key}_coefficient_file", "出力系数文件路径 (Excel，第1列):", row_offset,
                                     f"optimization_config.power_sources.{source_key}.coefficient_file")
                row_offset += 1
            
            # 特定参数
            if source_key == 'battery':
                self.create_entry_row(frame, f"{source_key}_energy", "储能容量 (万kWH):", row_offset,
                                     f"optimization_config.power_sources.{source_key}.energy_capacity")
                self.create_entry_row(frame, f"{source_key}_charge_eff", "充电效率:", row_offset + 1,
                                     f"optimization_config.power_sources.{source_key}.charge_efficiency")
                self.create_entry_row(frame, f"{source_key}_discharge_eff", "放电效率:", row_offset + 2,
                                     f"optimization_config.power_sources.{source_key}.discharge_efficiency")
            elif source_key == 'pumped_storage':
                self.create_entry_row(frame, f"{source_key}_energy", "储能容量 (万kWH):", row_offset,
                                     f"optimization_config.power_sources.{source_key}.energy_capacity")
                self.create_entry_row(frame, f"{source_key}_charge_eff", "抽水效率:", row_offset + 1,
                                     f"optimization_config.power_sources.{source_key}.charge_efficiency")
                self.create_entry_row(frame, f"{source_key}_discharge_eff", "发电效率:", row_offset + 2,
                                     f"optimization_config.power_sources.{source_key}.discharge_efficiency")
            elif source_key == 'thermal':
                # 火电调节参数（根据《各电源出力计算方法》：固定出力 = 容量 × 调节参数）
                self.create_entry_row(frame, f"{source_key}_regulation_factor", "出力系数 (如0.40表示40%):", row_offset,
                                     f"optimization_config.power_sources.{source_key}.regulation_factor")
                # 火电利用小时数
                self.create_entry_row(frame, f"{source_key}_utilization_hours", "利用小时数 (小时/年):", row_offset + 1,
                                     f"optimization_config.power_sources.{source_key}.utilization_hours")
                # 火电最小出力系数（50%）
                self.create_entry_row(frame, f"{source_key}_min_output_factor", "最小出力系数 (如0.50表示50%):", row_offset + 2,
                                     f"optimization_config.power_sources.{source_key}.min_output_factor")
            elif source_key == 'gas':
                # 气电作为调节电源，不再使用出力系数文件
                # 气电出力 = min(通道需求 - 其他电源总出力, 气电装机容量)
                pass
            elif source_key == 'csp':
                # 光热出力系数文件路径已经在上面添加了（新方法：出力 = 出力系数 × 装机容量）
                pass
        
        # 输电曲线生成参数
        transmission_curve_frame = ttk.LabelFrame(scrollable_frame, text="输电曲线生成参数", padding="10")
        transmission_curve_frame.grid(row=8, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)
        
        hint_label = ttk.Label(transmission_curve_frame, 
                              text="用于计算输电曲线时，火电的利用率参数。\n"
                                   "火电每日发电量 = 装机容量 × 火电利用率 × 24小时\n"
                                   "气电作为调节电源，在优化运行时根据通道需求动态出力，不在此处计算每日发电量",
                              foreground="gray", font=("", 9), justify=tk.LEFT)
        hint_label.grid(row=0, column=0, columnspan=2, sticky=tk.W, padx=5, pady=5)
        
        self.create_entry_row(transmission_curve_frame, "thermal_utilization_rate", "火电利用率 (如0.32表示32%):", 1,
                             "optimization_config.transmission_curve_generation.thermal_utilization_rate")
        
        # 优先级说明
        priority_info_frame = ttk.LabelFrame(scrollable_frame, text="优先级说明", padding="10")
        priority_info_frame.grid(row=9, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)
        
        info_label = ttk.Label(priority_info_frame, 
                              text="优先级设置：在每个电源配置中输入优先级数字（1、2、3等），数值越小优先级越高。\n"
                                   "优先级高的电源优先上网，优先级低的电源优先弃电。",
                              foreground="gray", font=("", 9), justify=tk.LEFT)
        info_label.grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        scrollable_frame.columnconfigure(1, weight=1)
    
    def create_simulation_tab(self, parent):
        # 负荷数据文件
        ttk.Label(parent, text="负荷数据文件:", font=("", 10, "bold")).grid(row=0, column=0, sticky=tk.W, pady=5)
        
        # 说明
        hint_label1 = ttk.Label(parent, 
                               text="读取负荷数据.xlsx文件，包含最大负荷、夏季和冬季负荷系数（每列24小时数据）以及通道容量。\n程序将自动从该文件提取参数并生成输电曲线。",
                               foreground="gray", font=("", 9), justify=tk.LEFT)
        hint_label1.grid(row=1, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        
        # 负荷数据文件路径输入行
        ttk.Label(parent, text="文件路径:", width=30).grid(row=2, column=0, sticky=tk.W, padx=5, pady=2)
        load_file_frame = ttk.Frame(parent)
        load_file_frame.grid(row=2, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        
        load_data_entry = ttk.Entry(load_file_frame, width=35)
        load_data_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        # 默认路径
        default_path = os.path.join("示例数据", "负荷数据（参数）.xlsx")
        load_data_entry.insert(0, default_path)
        load_data_entry.path_key = "optimization_config.load_data_file"  # 保存到配置文件
        self.entries["load_data_file"] = load_data_entry
        
        # 添加浏览按钮
        browse_button = ttk.Button(load_file_frame, text="浏览", width=10,
                                  command=lambda: self.browse_file(load_data_entry, [("Excel文件", "*.xlsx"), ("所有文件", "*.*")]))
        browse_button.pack(side=tk.LEFT, padx=(5, 0))
        
        # 通道出力值拟定方法（仅当水电开启时可用）
        ttk.Label(parent, text="通道出力值拟定方法:", font=("", 10, "bold")).grid(row=3, column=0, sticky=tk.W, pady=(15, 5))
        
        hint_label_channel = ttk.Label(parent, 
                               text="选择通道出力值的拟定方法。仅当水电开启时，可以使用固定值方法。\n"
                                    "方法1（现有方法）：根据负荷数据或典型日曲线生成8760小时通道出力曲线。\n"
                                    "方法2（固定值方法）：直接设置一个固定出力值，8760个小时全部等于此值（仅当水电开启时可用）。",
                               foreground="gray", font=("", 9), justify=tk.LEFT)
        hint_label_channel.grid(row=4, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        
        # 创建单选按钮组
        channel_method_frame = ttk.Frame(parent)
        channel_method_frame.grid(row=5, column=0, columnspan=2, sticky=tk.W, padx=5, pady=5)
        
        channel_method_var = tk.StringVar(value="existing")  # 默认使用现有方法
        channel_method_var.path_key = "optimization_config.channel_output_method.method"
        
        ttk.Radiobutton(channel_method_frame, text="方法1：现有方法（根据负荷数据或典型日曲线生成）", 
                       variable=channel_method_var, value="existing",
                       command=lambda: self._update_channel_output_ui()).pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(channel_method_frame, text="方法2：固定值方法（8760小时全等于固定值，仅水电开启时可用）", 
                       variable=channel_method_var, value="fixed",
                       command=lambda: self._update_channel_output_ui()).pack(side=tk.LEFT, padx=5)
        
        self.entries["channel_output_method"] = channel_method_var
        
        # 固定出力值输入框（仅当选择固定值方法且水电开启时显示）
        self.fixed_output_frame = ttk.Frame(parent)
        self.fixed_output_frame.grid(row=6, column=0, columnspan=2, sticky=(tk.W, tk.E), padx=5, pady=5)
        self.fixed_output_frame.grid_remove()  # 默认隐藏
        
        ttk.Label(self.fixed_output_frame, text="固定出力值 (万kW):", width=25).grid(row=0, column=0, sticky=tk.W, padx=5)
        fixed_output_entry = ttk.Entry(self.fixed_output_frame, width=20)
        fixed_output_entry.grid(row=0, column=1, sticky=tk.W, padx=5)
        fixed_output_entry.path_key = "optimization_config.channel_output_method.fixed_value"
        self.entries["channel_fixed_output"] = fixed_output_entry
        
        # 通道容量上限
        ttk.Label(parent, text="通道容量上限:", font=("", 10, "bold")).grid(row=7, column=0, sticky=tk.W, pady=(15, 5))
        
        hint_label2 = ttk.Label(parent, 
                               text="通道容量上限（万kW）。可以是单个数值（恒定值）或8760小时数据文件路径。\n如果负荷数据文件中包含通道容量，将自动读取；否则请手动输入。",
                               foreground="gray", font=("", 9), justify=tk.LEFT)
        hint_label2.grid(row=8, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        
        self.create_entry_row(parent, "channel_capacity", "通道容量上限 (万kW) 或文件路径:", 9,
                             "optimization_config.channel_capacity.value")
        
        # 通道容量启用开关
        self.create_checkbox_row(parent, "channel_capacity_enabled", "启用通道容量约束", 10,
                                "optimization_config.channel_capacity.enabled")
        
        # 清洁能源增强配置
        ttk.Label(parent, text="清洁能源增强配置:", font=("", 10, "bold")).grid(row=11, column=0, sticky=tk.W, pady=(15, 5))
        
        hint_label3 = ttk.Label(parent, 
                               text="针对清洁能源出力高的季节，增强输电曲线的参数设置。\n功率增加因子：高峰段功率增加的倍数（例如1.15表示增加15%）。\n高峰时长延长：高峰时段向两侧扩展的小时数（例如2表示总共延长2小时，两侧各延长1小时）。",
                               foreground="gray", font=("", 9), justify=tk.LEFT)
        hint_label3.grid(row=12, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        
        self.create_entry_row(parent, "power_increase_factor", "功率增加因子:", 13,
                             "optimization_config.clean_energy_enhancement.power_increase_factor")
        
        self.create_entry_row(parent, "peak_extension_hours", "高峰时长延长 (小时):", 14,
                             "optimization_config.clean_energy_enhancement.peak_extension_hours")
        
        # 通道出力抬升配置（用于减少弃电）
        ttk.Label(parent, text="通道出力抬升配置:", font=("", 10, "bold")).grid(row=15, column=0, sticky=tk.W, pady=(15, 5))
        
        hint_label4 = ttk.Label(parent, 
                               text="当关闭水电时，如果弃电率过高，可以通过迭代抬升通道出力来减少弃电。\n"
                                    "弃电率阈值：如果弃电率超过此值，将触发通道出力抬升（例如5.0表示5%）。\n"
                                    "抬升百分比：每次迭代时，有弃电的时段按此百分比抬升通道出力（例如5.0表示5%）。\n"
                                    "最大迭代次数：最多进行多少次抬升迭代（例如5表示最多5次）。\n"
                                    "注意：只抬升有弃电的时段，避免在低出力时段造成失负荷增加。",
                               foreground="gray", font=("", 9), justify=tk.LEFT)
        hint_label4.grid(row=16, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        
        # 启用通道出力抬升开关
        self.create_checkbox_row(parent, "channel_lift_enabled", "启用通道出力抬升", 17,
                                "optimization_config.channel_lift.enabled")
        
        self.create_entry_row(parent, "curtailment_rate_threshold", "弃电率阈值 (%):", 18,
                             "optimization_config.channel_lift.curtailment_rate_threshold")
        
        self.create_entry_row(parent, "lift_percentage", "抬升百分比 (%):", 19,
                             "optimization_config.channel_lift.lift_percentage")
        
        self.create_entry_row(parent, "max_iterations", "最大迭代次数:", 20,
                             "optimization_config.channel_lift.max_iterations")
        
        parent.columnconfigure(1, weight=1)
    
    def create_output_tab(self, parent):
        # 创建滚动框架
        canvas = tk.Canvas(parent)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        row = 0
        
        # 经济分析配置
        ttk.Label(scrollable_frame, text="经济分析配置:", font=("", 10, "bold")).grid(row=row, column=0, sticky=tk.W, pady=(15, 5))
        row += 1
        
        hint_label = ttk.Label(scrollable_frame, 
                              text="经济分析用于计算上网电价和经济指标（IRR、投资回收期等）。\n"
                                   "目标IRR（内部收益率）：使项目净现值为零的折现率，反映项目的盈利能力。\n"
                                   "例如0.065表示6.5%，即项目在30年财务测算期内，考虑所有成本和收益后，\n"
                                   "能够达到6.5%的年化收益率。程序会反算达到该IRR所需的最低上网电价。",
                              foreground="gray", font=("", 9), justify=tk.LEFT)
        hint_label.grid(row=row, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        row += 1
        
        self.create_checkbox_row(scrollable_frame, "calculate_economic_indicators", "计算经济指标", row,
                                "output_config.calculate_economic_indicators")
        row += 1
        self.create_entry_row(scrollable_frame, "coal_price_recv", "受端燃煤基准电价 (元/kWh):", row,
                             "output_config.economic_config.coal_price_recv")
        row += 1
        self.create_entry_row(scrollable_frame, "initial_tariff", "初始上网电价 (元/kWh):", row,
                             "output_config.economic_config.initial_tariff")
        row += 1
        self.create_entry_row(scrollable_frame, "irr_target", "目标IRR (例如0.065表示6.5%):", row,
                             "output_config.economic_config.irr_target")
        row += 1
        
        # CAPEX（单位静态投资成本）
        ttk.Label(scrollable_frame, text="单位静态投资成本 (元/kW):", font=("", 10, "bold")).grid(row=row, column=0, sticky=tk.W, pady=(15, 5))
        row += 1
        
        capex_sources = [
            ("capex_hydro", "水电 (hydro):", "output_config.economic_config.capex.hydro"),
            ("capex_wind", "风电 (wind):", "output_config.economic_config.capex.wind"),
            ("capex_pv", "光伏 (pv):", "output_config.economic_config.capex.pv"),
            ("capex_stor", "储能 (stor):", "output_config.economic_config.capex.stor"),
            ("capex_coal", "煤电 (coal):", "output_config.economic_config.capex.coal"),
            ("capex_gas", "气电 (gas):", "output_config.economic_config.capex.gas"),
            ("capex_psp", "抽水蓄能 (psp):", "output_config.economic_config.capex.psp"),
            ("capex_csp", "光热 (csp):", "output_config.economic_config.capex.csp")
        ]
        
        for key, label, path_key in capex_sources:
            self.create_entry_row(scrollable_frame, key, label, row, path_key)
            row += 1
        
        # OPEX（单位运维成本）
        ttk.Label(scrollable_frame, text="单位运维成本 (元/kW·年):", font=("", 10, "bold")).grid(row=row, column=0, sticky=tk.W, pady=(15, 5))
        row += 1
        
        opex_sources = [
            ("opex_hydro", "水电 (hydro):", "output_config.economic_config.opex.hydro"),
            ("opex_wind", "风电 (wind):", "output_config.economic_config.opex.wind"),
            ("opex_pv", "光伏 (pv):", "output_config.economic_config.opex.pv"),
            ("opex_stor", "储能 (stor):", "output_config.economic_config.opex.stor"),
            ("opex_coal", "煤电 (coal):", "output_config.economic_config.opex.coal"),
            ("opex_gas", "气电 (gas):", "output_config.economic_config.opex.gas"),
            ("opex_psp", "抽水蓄能 (psp):", "output_config.economic_config.opex.psp"),
            ("opex_csp", "光热 (csp):", "output_config.economic_config.opex.csp")
        ]
        
        for key, label, path_key in opex_sources:
            self.create_entry_row(scrollable_frame, key, label, row, path_key)
            row += 1
        
        # FUEL（燃料成本）
        ttk.Label(scrollable_frame, text="燃料成本 (元/kWh):", font=("", 10, "bold")).grid(row=row, column=0, sticky=tk.W, pady=(15, 5))
        row += 1
        
        self.create_entry_row(scrollable_frame, "fuel_coal", "煤电 (coal):", row,
                             "output_config.economic_config.fuel.coal")
        row += 1
        self.create_entry_row(scrollable_frame, "fuel_gas", "气电 (gas):", row,
                             "output_config.economic_config.fuel.gas")
        row += 1
        
        # 税费参数
        ttk.Label(scrollable_frame, text="税费参数:", font=("", 10, "bold")).grid(row=row, column=0, sticky=tk.W, pady=(15, 5))
        row += 1
        
        self.create_entry_row(scrollable_frame, "vat_rate", "增值税税率 (例如0.13表示13%):", row,
                             "output_config.economic_config.vat_rate")
        row += 1
        self.create_entry_row(scrollable_frame, "vat_surcharge", "附加税率 (例如0.12表示12%):", row,
                             "output_config.economic_config.vat_surcharge")
        row += 1
        self.create_entry_row(scrollable_frame, "income_tax_rate", "企业所得税税率 (例如0.25表示25%):", row,
                             "output_config.economic_config.income_tax_rate")
        row += 1
        
        # 融资与财务参数
        ttk.Label(scrollable_frame, text="融资与财务参数:", font=("", 10, "bold")).grid(row=row, column=0, sticky=tk.W, pady=(15, 5))
        row += 1
        
        self.create_entry_row(scrollable_frame, "equity_ratio", "资本金比例 (例如0.20表示20%):", row,
                             "output_config.economic_config.equity_ratio")
        row += 1
        self.create_entry_row(scrollable_frame, "loan_years", "贷款年限 (年):", row,
                             "output_config.economic_config.loan_years")
        row += 1
        self.create_entry_row(scrollable_frame, "loan_rate", "贷款利率 (例如0.045表示4.5%):", row,
                             "output_config.economic_config.loan_rate")
        row += 1
        self.create_entry_row(scrollable_frame, "n_years", "财务测算期 (年):", row,
                             "output_config.economic_config.n_years")
        row += 1
        self.create_entry_row(scrollable_frame, "residual_rate", "固定资产残值率 (例如0.05表示5%):", row,
                             "output_config.economic_config.residual_rate")
        row += 1
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        scrollable_frame.columnconfigure(1, weight=1)
    
    def create_batch_tab(self, parent):
        """创建方案设置标签页"""
        # 说明
        hint_label = ttk.Label(parent, 
                              text="方案设置功能：可以从Excel文件读取多种电源配置方案，批量运行主程序并生成汇总报告。\n"
                                   "如果填写了Excel文件路径，主程序将自动进入批量处理模式；\n"
                                   "如果留空，则使用手动配置的电源参数运行单方案。",
                              foreground="gray", font=("", 9), justify=tk.LEFT, wraplength=800)
        hint_label.grid(row=0, column=0, columnspan=3, sticky=tk.W, padx=5, pady=10)
        
        # Excel文件路径
        ttk.Label(parent, text="方案集文件路径:", font=("", 10, "bold")).grid(row=1, column=0, sticky=tk.W, pady=5)
        
        excel_file_frame = ttk.Frame(parent)
        excel_file_frame.grid(row=1, column=1, columnspan=2, sticky=(tk.W, tk.E), padx=5, pady=5)
        
        excel_file_entry = ttk.Entry(excel_file_frame, width=50)
        excel_file_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        excel_file_entry.path_key = "batch_config.excel_file"  # 保存到配置文件
        self.entries["batch_excel_file"] = excel_file_entry
        
        # 添加浏览按钮
        browse_button = ttk.Button(excel_file_frame, text="浏览", width=10,
                                  command=lambda: self.browse_file(excel_file_entry, [("Excel文件", "*.xlsx"), ("所有文件", "*.*")]))
        browse_button.pack(side=tk.LEFT, padx=(5, 0))
        
        # Excel文件格式说明
        format_label = ttk.Label(parent, 
                                text="Excel文件格式要求：\n"
                                     "• 必须包含方案名称列（列名可以是'方案'、'方案名称'、'名称'等）\n"
                                     "• 必须包含电源容量列（列名应包含电源类型和容量关键词，如'水电(万kW)'、'风电(万kW)'等）\n"
                                     "• 支持的电源类型：水电、风电、光伏、火电、储能、抽蓄、气电、光热",
                                foreground="gray", font=("", 9), justify=tk.LEFT, wraplength=800)
        format_label.grid(row=2, column=0, columnspan=3, sticky=tk.W, padx=5, pady=10)
        
        # 输出文件路径（可选）
        ttk.Label(parent, text="汇总报告文件名（可选）:", font=("", 10, "bold")).grid(row=3, column=0, sticky=tk.W, pady=5)
        
        output_file_entry = ttk.Entry(parent, width=50)
        output_file_entry.grid(row=3, column=1, columnspan=2, sticky=(tk.W, tk.E), padx=5, pady=5)
        output_file_entry.path_key = "batch_config.output_file"  # 保存到配置文件
        self.entries["batch_output_file"] = output_file_entry
        
        hint_output = ttk.Label(parent, 
                               text="如果不填写，将使用默认文件名：方案结果汇总.xlsx",
                               foreground="gray", font=("", 9), justify=tk.LEFT)
        hint_output.grid(row=4, column=0, columnspan=3, sticky=tk.W, padx=5, pady=2)
        
        # 绘图方案数量限制
        ttk.Label(parent, text="绘图方案数量限制:", font=("", 10, "bold")).grid(row=5, column=0, sticky=tk.W, pady=5)
        
        max_plot_entry = ttk.Entry(parent, width=50)
        max_plot_entry.grid(row=5, column=1, columnspan=2, sticky=(tk.W, tk.E), padx=5, pady=5)
        max_plot_entry.path_key = "batch_config.max_plot_schemes"  # 保存到配置文件
        self.entries["batch_max_plot_schemes"] = max_plot_entry
        
        hint_plot = ttk.Label(parent, 
                             text="当方案数量大于此数值时，仅对前N个方案进行绘图，其余方案不绘图（默认10）。\n"
                                  "例如：设置为10时，前10个方案会生成图表，第11个及以后的方案不生成图表。",
                             foreground="gray", font=("", 9), justify=tk.LEFT, wraplength=800)
        hint_plot.grid(row=6, column=0, columnspan=3, sticky=tk.W, padx=5, pady=2)
        
        # 并行处理数量
        ttk.Label(parent, text="并行处理数量:", font=("", 10, "bold")).grid(row=7, column=0, sticky=tk.W, pady=5)
        
        max_workers_entry = ttk.Entry(parent, width=50)
        max_workers_entry.grid(row=7, column=1, columnspan=2, sticky=(tk.W, tk.E), padx=5, pady=5)
        max_workers_entry.path_key = "batch_config.max_workers"  # 保存到配置文件
        self.entries["batch_max_workers"] = max_workers_entry
        
        hint_workers = ttk.Label(parent, 
                                text="同时处理的方案数量（默认2）。建议设置为2-4之间，过多可能导致系统资源不足。\n"
                                     "设置为1时使用串行处理模式。",
                                foreground="gray", font=("", 9), justify=tk.LEFT, wraplength=800)
        hint_workers.grid(row=8, column=0, columnspan=3, sticky=tk.W, padx=5, pady=2)
        
        # 输出设置
        ttk.Label(parent, text="自定义方案输出设置:", font=("", 10, "bold")).grid(row=9, column=0, sticky=tk.W, pady=(15, 5))
        
        self.create_entry_row(parent, "output_dir", "输出目录:", 10,
                             "output_config.output_dir")
        self.create_checkbox_row(parent, "save_sop_results", "保存SOP结果", 11,
                                "output_config.save_sop_results")
        self.create_checkbox_row(parent, "save_optimization_results", "保存优化结果", 12,
                                "output_config.save_optimization_results")
        self.create_checkbox_row(parent, "generate_plots", "生成图表", 13,
                                "output_config.generate_plots")
        
        # 图表设置
        ttk.Label(parent, text="自定义方案图表设置:", font=("", 10, "bold")).grid(row=14, column=0, sticky=tk.W, pady=(15, 5))
        
        self.create_entry_row(parent, "stacked_power_days", "堆叠功率图天数:", 15,
                             "output_config.plot_settings.stacked_power_days")
        self.create_entry_row(parent, "daily_pattern_day", "典型日选择日期:", 16,
                             "output_config.plot_settings.daily_pattern_day")
        
        parent.columnconfigure(1, weight=1)
    
    def create_entry_row(self, parent, key, label, row, path_key):
        """创建输入行"""
        ttk.Label(parent, text=label, width=30).grid(row=row, column=0, sticky=tk.W, padx=5, pady=2)
        entry = ttk.Entry(parent, width=40)
        entry.grid(row=row, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        entry.path_key = path_key
        self.entries[key] = entry
    
    def create_checkbox_row(self, parent, key, label, row, path_key):
        """创建复选框行"""
        var = tk.BooleanVar()
        checkbox = ttk.Checkbutton(parent, text=label, variable=var)
        checkbox.grid(row=row, column=0, columnspan=2, sticky=tk.W, padx=5, pady=2)
        checkbox.path_key = path_key
        checkbox.var = var
        self.entries[key] = checkbox
        
        # 如果这是水电启用复选框，添加回调以更新通道出力值拟定方法的UI
        if key == "hydro_enabled":
            var.trace('w', lambda *args: self._update_channel_output_ui())
    
    def load_config(self):
        """加载配置文件"""
        if not os.path.exists(self.config_file):
            messagebox.showerror("错误", f"配置文件不存在: {self.config_file}")
            return
        
        try:
            with open(self.config_file, 'r', encoding='utf-8') as f:
                self.config = json.load(f)
            self.update_ui()
            messagebox.showinfo("成功", "配置文件加载成功！")
        except Exception as e:
            messagebox.showerror("错误", f"加载配置文件失败: {str(e)}")
    
    def _get_priority_from_entries(self) -> List[str]:
        """从输入框获取优先级并排序，返回排序后的电源列表"""
        priority_map = {}
        for source_key in ['hydro', 'wind', 'solar', 'thermal', 'battery', 'pumped_storage', 'gas', 'csp']:
            priority_key = f"{source_key}_priority"
            if priority_key in self.entries:
                priority_value = self.get_entry_value(priority_key)
                try:
                    priority = int(priority_value) if priority_value else 99
                except:
                    priority = 99
                # 只包含启用的电源
                enabled_key = f"{source_key}_enabled"
                if enabled_key in self.entries and self.get_checkbox_value(enabled_key):
                    priority_map[source_key] = priority
        
        # 按优先级排序（数值小的在前）
        sorted_sources = sorted(priority_map.items(), key=lambda x: x[1])
        return [source for source, _ in sorted_sources]
    
    def get_entry_value(self, key):
        """获取输入框值"""
        if key in self.entries:
            if isinstance(self.entries[key], ttk.Entry):
                return self.entries[key].get()
        return ""
    
    def get_checkbox_value(self, key):
        """获取复选框值"""
        if key in self.entries:
            if hasattr(self.entries[key], 'var'):
                return self.entries[key].var.get()
        return False
    
    def get_radiobutton_value(self, key):
        """获取单选按钮值"""
        if key in self.entries:
            if hasattr(self.entries[key], 'get'):
                return self.entries[key].get()
        return None
    
    def _update_channel_output_ui(self):
        """更新通道出力值拟定方法相关的UI显示"""
        # 检查是否选择了固定值方法
        method = self.get_radiobutton_value("channel_output_method")
        # 检查水电是否开启
        hydro_enabled = self.get_checkbox_value("hydro_enabled")
        
        # 如果水电未开启但选择了固定值方法，自动切换回现有方法
        if method == "fixed" and not hydro_enabled:
            if "channel_output_method" in self.entries:
                self.entries["channel_output_method"].set("existing")
            method = "existing"
        
        # 仅当选择固定值方法且水电开启时，显示固定出力值输入框
        if method == "fixed" and hydro_enabled:
            self.fixed_output_frame.grid()
        else:
            self.fixed_output_frame.grid_remove()
    
    def update_ui(self):
        """更新UI显示"""
        for key, widget in self.entries.items():
            # 跳过优先级字段，需要特殊处理
            if key.endswith('_priority'):
                continue
            
            # 跳过气电的出力系数文件字段（已移除，不再使用）
            if key == 'gas_coefficient_file':
                continue
                
            path_key = widget.path_key
            if path_key is None:
                continue
                
            value = self.get_value_from_path(path_key)
            
            # 特殊处理：如果水电装机容量在 power_sources 中不存在，从 reservoir_params 读取
            if key == 'hydro_capacity' and value is None:
                # 尝试从 reservoir_params 读取
                reservoir_capacity = self.get_value_from_path("optimization_config.reservoir_params.installed_capacity")
                if reservoir_capacity is not None:
                    value = reservoir_capacity
                    # 同时同步到 power_sources.hydro.installed_capacity（如果不存在）
                    if "optimization_config" in self.config:
                        opt = self.config["optimization_config"]
                        if "power_sources" not in opt:
                            opt["power_sources"] = {}
                        if "hydro" not in opt["power_sources"]:
                            opt["power_sources"]["hydro"] = {}
                        if "installed_capacity" not in opt["power_sources"]["hydro"]:
                            opt["power_sources"]["hydro"]["installed_capacity"] = reservoir_capacity
            
            # 为新添加的火电参数设置默认值（如果不存在）
            if key == 'thermal_utilization_hours' and value is None:
                value = None  # 利用小时数默认为空，由用户输入
            elif key == 'thermal_min_output_factor' and value is None:
                value = 0.5  # 最小出力系数默认50%
            
            if isinstance(widget, ttk.Entry):
                widget.delete(0, tk.END)
                if value is not None:
                    # 对于数据文件路径，如果值为None，显示为空字符串
                    if value == "None" or (isinstance(value, str) and value.lower() == "none"):
                        widget.insert(0, "")
                    else:
                        # 特殊处理：负荷系数如果是列表，转换为逗号分隔字符串
                        if key in ['summer_load_factors', 'winter_load_factors']:
                            if isinstance(value, list):
                                value = ','.join(str(v) for v in value)
                            widget.insert(0, str(value))
                        else:
                            widget.insert(0, str(value))
            elif hasattr(widget, 'var'):
                widget.var.set(bool(value) if value is not None else False)
            elif isinstance(widget, tk.StringVar):
                # 处理单选按钮变量
                if value is not None:
                    widget.set(str(value))
                else:
                    widget.set("existing")  # 默认使用现有方法
        
        # 更新通道出力值拟定方法相关的UI显示
        self._update_channel_output_ui()
        
        # 加载优先级配置（在加载完所有电源配置后）
        if "optimization_config" in self.config:
            opt = self.config["optimization_config"]
            dispatch_priority = opt.get("dispatch_priority", [])
            
            # 为每个电源设置优先级值
            if dispatch_priority:
                for idx, source_key in enumerate(dispatch_priority, 1):
                    priority_key = f"{source_key}_priority"
                    if priority_key in self.entries:
                        self.set_entry_value(priority_key, str(idx))
            else:
                # 如果没有配置，设置默认优先级
                default_priority_map = {
                    'wind': 1,
                    'solar': 2,
                    'hydro': 3,
                    'csp': 4,
                    'battery': 5,
                    'pumped_storage': 6,
                    'gas': 7,
                    'thermal': 8
                }
                for source_key, default_priority in default_priority_map.items():
                    priority_key = f"{source_key}_priority"
                    if priority_key in self.entries:
                        # 只设置启用的电源的优先级
                        enabled_key = f"{source_key}_enabled"
                        if enabled_key in self.entries:
                            enabled = self.get_checkbox_value(enabled_key)
                            if enabled:
                                self.set_entry_value(priority_key, str(default_priority))
    
    def set_entry_value(self, key, value):
        """设置输入框值"""
        if key in self.entries:
            if isinstance(self.entries[key], ttk.Entry):
                self.entries[key].delete(0, tk.END)
                self.entries[key].insert(0, str(value))
    
    def get_value_from_path(self, path):
        """从配置路径获取值"""
        keys = path.split('.')
        value = self.config
        try:
            for key in keys:
                value = value[key]
            return value
        except (KeyError, TypeError):
            return None
    
    def set_value_to_path(self, path, value):
        """设置值到配置路径"""
        keys = path.split('.')
        config = self.config
        for key in keys[:-1]:
            if key not in config:
                config[key] = {}
            config = config[key]
        config[keys[-1]] = value
    
    def browse_file(self, entry_widget, filetypes=None):
        """浏览文件（通用方法）"""
        if filetypes is None:
            filetypes = [("所有文件", "*.*")]
        file_path = filedialog.askopenfilename(
            title="选择文件",
            filetypes=filetypes
        )
        if file_path:
            # 如果entry_widget有path_key，将相对路径保存到配置文件
            if hasattr(entry_widget, 'path_key') and entry_widget.path_key:
                config_dir = os.path.dirname(os.path.abspath(self.config_file))
                try:
                    rel_path = os.path.relpath(file_path, config_dir)
                    entry_widget.delete(0, tk.END)
                    entry_widget.insert(0, rel_path)
                except ValueError:
                    # 如果无法计算相对路径（在不同驱动器），使用绝对路径
                    entry_widget.delete(0, tk.END)
                    entry_widget.insert(0, file_path)
            else:
                entry_widget.delete(0, tk.END)
                entry_widget.insert(0, file_path)
    
    def browse_load_data_file(self, entry_widget):
        """浏览负荷数据参数文件"""
        file_path = filedialog.askopenfilename(
            title="选择负荷数据参数文件",
            filetypes=[("Excel文件", "*.xlsx *.xls"), ("所有文件", "*.*")]
        )
        if file_path:
            entry_widget.delete(0, tk.END)
            entry_widget.insert(0, file_path)
    
    def load_load_data_file(self, entry_widget):
        """加载负荷数据参数文件并解析数据"""
        if DataLoader is None:
            messagebox.showerror("错误", "无法导入DataLoader模块，请检查模块路径")
            return
        
        file_path = entry_widget.get().strip()
        if not file_path:
            messagebox.showwarning("警告", "文件路径为空")
            return
        
        # 检查文件是否存在
        if not os.path.isabs(file_path):
            # 相对路径：相对于配置文件所在目录
            config_dir = os.path.dirname(os.path.abspath(self.config_file))
            file_path = os.path.join(config_dir, file_path)
        
        if not os.path.exists(file_path):
            messagebox.showerror("错误", f"文件不存在:\n{file_path}")
            return
        
        try:
            import pandas as pd
            
            # 读取Excel文件的所有工作表
            df_dict = pd.read_excel(file_path, sheet_name=None)
            sheet_names = list(df_dict.keys())
            
            info_text = f"文件加载成功！\n工作表: {', '.join(sheet_names)}\n\n"
            
            # 不再从负荷数据文件中提取典型日曲线，改为使用独立的典型发电曲线.xlsx文件
            # 如果文件中包含典型日曲线数据，只显示提示信息
            typical_day_curve_found = False
            for sheet_name, df in df_dict.items():
                if '夏季' in df.columns and '冬季' in df.columns:
                    typical_day_curve_found = True
                    info_text += f"⚠ 注意：该文件包含典型日曲线数据（工作表: {sheet_name}）\n"
                    info_text += f"   请使用独立的《典型发电曲线.xlsx》文件，而不是从此文件提取\n"
                    break
            
            # 查找负荷数据参数
            load_params_found = False
            for sheet_name, df in df_dict.items():
                # 查找包含最大负荷、夏季负荷系数、冬季负荷系数的工作表
                if '最大负荷' in df.columns or '最大负荷(万kW)' in df.columns or '最大负荷（万kW）' in df.columns or '最大负荷(MW)' in df.columns or '最大负荷（MW）' in df.columns:
                    load_params_found = True
                    
                    # 读取最大负荷
                    max_load_col = None
                    for col in ['最大负荷', '最大负荷(万kW)', '最大负荷（万kW）', '最大负荷(MW)', '最大负荷（MW）', 'max_load']:
                        if col in df.columns:
                            max_load_col = col
                            break
                    
                    if max_load_col:
                        max_load = df[max_load_col].iloc[0]
                        # 如果列名包含MW，需要转换为万kW（1 MW = 0.1 万kW）
                        if 'MW' in max_load_col or '（MW）' in max_load_col:
                            max_load = float(max_load) * 0.1
                            info_text += f"✓ 最大负荷: {max_load} 万kW（已从MW转换）\n"
                        else:
                            info_text += f"✓ 最大负荷: {max_load} 万kW\n"
                        self.set_value_to_path("optimization_config.transmission_curve.max_load", float(max_load))
                    
                    # 读取负荷单位
                    load_unit_col = None
                    for col in ['负荷单位', '单位', 'unit', 'load_unit']:
                        if col in df.columns:
                            load_unit_col = col
                            break
                    
                    if load_unit_col:
                        load_unit = str(df[load_unit_col].iloc[0]).strip()
                        if load_unit:
                            # 如果单位是MW，转换为万kW
                            if load_unit.upper() == 'MW':
                                load_unit = '万kW'
                            self.set_value_to_path("optimization_config.transmission_curve.load_unit", load_unit)
                            info_text += f"✓ 负荷单位: {load_unit}\n"
                    else:
                        self.set_value_to_path("optimization_config.transmission_curve.load_unit", "万kW")
                    
                    # 读取夏季和冬季负荷系数（24小时数据）
                    if '夏季' in df.columns:
                        summer_factors = df['夏季'].dropna().values[:24]
                        if len(summer_factors) == 24:
                            summer_str = ','.join([str(x) for x in summer_factors])
                            self.set_value_to_path("optimization_config.transmission_curve.summer_load_factors", summer_str)
                            info_text += f"✓ 夏季负荷系数: 已读取24小时数据\n"
                    
                    if '冬季' in df.columns:
                        winter_factors = df['冬季'].dropna().values[:24]
                        if len(winter_factors) == 24:
                            winter_str = ','.join([str(x) for x in winter_factors])
                            self.set_value_to_path("optimization_config.transmission_curve.winter_load_factors", winter_str)
                            info_text += f"✓ 冬季负荷系数: 已读取24小时数据\n"
                    
                    # 启用使用负荷数据计算输电曲线
                    self.set_value_to_path("optimization_config.transmission_curve.use_load_data", True)
                    info_text += f"✓ 已启用使用负荷数据计算输电曲线\n"
                    break
            
            if not load_params_found:
                info_text += "⚠ 未找到负荷数据参数（最大负荷、负荷系数等）\n"
            
            # 查找通道容量数据
            channel_capacity_found = False
            for sheet_name, df in df_dict.items():
                    # 查找包含通道容量或容量上限的工作表
                if '通道容量' in df.columns or '容量上限' in df.columns or 'channel_capacity' in df.columns:
                    channel_capacity_found = True
                    cap_col = None
                    for col in ['通道容量', '容量上限', 'channel_capacity', '容量(万kW)', '容量（万kW）', '容量(MW)', '容量（MW）']:
                        if col in df.columns:
                            cap_col = col
                            break
                    
                    if cap_col:
                        # 判断是8760小时数据还是单个数值
                        cap_data = df[cap_col].dropna().values
                        if len(cap_data) == 8760:
                            # 8760小时数据，保存为临时CSV文件
                            # 如果列名包含MW，需要转换为万kW
                            if 'MW' in cap_col or '（MW）' in cap_col:
                                cap_data = cap_data * 0.1  # 1 MW = 0.1 万kW
                                info_text += f"✓ 通道容量: 已读取8760小时数据（已从MW转换为万kW）\n"
                            else:
                                info_text += f"✓ 通道容量: 已读取8760小时数据\n"
                            temp_dir = os.path.dirname(os.path.abspath(self.config_file))
                            temp_file = os.path.join(temp_dir, "通道容量_temp.csv")
                            pd.DataFrame({'通道容量(万kW)': cap_data}).to_csv(temp_file, index=False)
                            config_dir = os.path.dirname(os.path.abspath(self.config_file))
                            rel_path = os.path.relpath(temp_file, config_dir)
                            self.set_value_to_path("optimization_config.channel_capacity.value", rel_path)
                            self.set_value_to_path("optimization_config.channel_capacity.enabled", True)
                        elif len(cap_data) == 1:
                            # 单个数值
                            cap_value = float(cap_data[0])
                            # 如果列名包含MW，需要转换为万kW
                            if 'MW' in cap_col or '（MW）' in cap_col:
                                cap_value = cap_value * 0.1  # 1 MW = 0.1 万kW
                                info_text += f"✓ 通道容量: {cap_value} 万kW（恒定值，已从MW转换）\n"
                            else:
                                info_text += f"✓ 通道容量: {cap_value} 万kW（恒定值）\n"
                            self.set_value_to_path("optimization_config.channel_capacity.value", cap_value)
                            self.set_value_to_path("optimization_config.channel_capacity.enabled", True)
                    break
            
            if not channel_capacity_found:
                info_text += "⚠ 未找到通道容量数据\n"
            
            # 更新显示
            self.load_data_info_text.config(state=tk.NORMAL)
            self.load_data_info_text.delete(1.0, tk.END)
            self.load_data_info_text.insert(1.0, info_text)
            self.load_data_info_text.config(state=tk.DISABLED)
            
            # 重新加载配置以更新界面
            self.load_config()
            
            messagebox.showinfo("成功", "数据加载完成！\n配置已自动更新。")
            
        except Exception as e:
            error_msg = f"加载文件失败:\n{str(e)}"
            self.load_data_info_text.config(state=tk.NORMAL)
            self.load_data_info_text.delete(1.0, tk.END)
            self.load_data_info_text.insert(1.0, error_msg)
            self.load_data_info_text.config(state=tk.DISABLED)
            messagebox.showerror("错误", error_msg)
    
    def save_config(self):
        """保存配置文件"""
        try:
            # 从UI更新配置
            for key, widget in self.entries.items():
                # 跳过优先级字段，需要特殊处理
                if key.endswith('_priority'):
                    continue
                
                # 跳过气电的出力系数文件字段（已移除，不再使用）
                if key == 'gas_coefficient_file':
                    continue
                    
                path_key = widget.path_key
                if path_key is None:
                    continue
                
                if isinstance(widget, ttk.Entry):
                    value = widget.get()
                    # 特殊处理：负荷系数和通道容量保持字符串格式
                    if key in ['summer_load_factors', 'winter_load_factors']:
                        # 负荷系数保持为逗号分隔的字符串
                        value = value.strip() if value else None
                    elif key == 'channel_capacity':
                        # 通道容量：尝试转换为数字，失败则保持字符串（可能是文件路径）
                        try:
                            if '.' in value:
                                value = float(value)
                            else:
                                value = int(value) if value else None
                        except ValueError:
                            # 如果不是数字，保持字符串（可能是文件路径）
                            value = value.strip() if value else None
                    elif key in ['power_increase_factor', 'peak_extension_hours']:
                        # 清洁能源增强参数：必须转换为数字
                        try:
                            if key == 'power_increase_factor':
                                value = float(value) if value else 1.15
                            else:  # peak_extension_hours
                                value = int(float(value)) if value else 2
                        except ValueError:
                            # 如果转换失败，使用默认值
                            value = 1.15 if key == 'power_increase_factor' else 2
                    elif key in ['coal_price_recv', 'initial_tariff', 'irr_target', 
                                 'vat_rate', 'vat_surcharge', 'income_tax_rate',
                                 'equity_ratio', 'loan_rate', 'residual_rate',
                                 'capex_hydro', 'capex_wind', 'capex_pv', 'capex_stor',
                                 'capex_coal', 'capex_gas', 'capex_psp', 'capex_csp',
                                 'opex_hydro', 'opex_wind', 'opex_pv', 'opex_stor',
                                 'opex_coal', 'opex_gas', 'opex_psp', 'opex_csp',
                                 'fuel_coal', 'fuel_gas']:
                        # 经济分析参数：必须转换为浮点数
                        try:
                            value = float(value) if value else None
                        except ValueError:
                            # 如果转换失败，使用默认值
                            if key == 'coal_price_recv':
                                value = 0.45
                            elif key == 'initial_tariff':
                                value = 0.30
                            elif key == 'irr_target':
                                value = 0.065
                            elif key == 'vat_rate':
                                value = 0.13
                            elif key == 'vat_surcharge':
                                value = 0.12
                            elif key == 'income_tax_rate':
                                value = 0.25
                            elif key == 'equity_ratio':
                                value = 0.20
                            elif key == 'loan_rate':
                                value = 0.045
                            elif key == 'residual_rate':
                                value = 0.05
                            else:
                                value = 0.0
                    elif key in ['loan_years', 'n_years']:
                        # 贷款年限和财务测算期：必须转换为整数
                        try:
                            value = int(float(value)) if value else None
                        except ValueError:
                            # 如果转换失败，使用默认值
                            if key == 'loan_years':
                                value = 20
                            else:  # n_years
                                value = 30
                    elif key == 'batch_max_plot_schemes':
                        # 绘图方案数量限制：必须转换为整数
                        try:
                            value = int(float(value)) if value else 10
                        except ValueError:
                            # 如果转换失败，使用默认值
                            value = 10
                    elif key == 'batch_max_workers':
                        # 并行处理数量：必须转换为整数
                        try:
                            value = int(float(value)) if value else 2
                            # 限制范围在1-4之间
                            if value < 1:
                                value = 1
                            elif value > 4:
                                value = 4
                        except ValueError:
                            # 如果转换失败，使用默认值
                            value = 2
                    elif key == 'thermal_utilization_hours':
                        # 火电利用小时数：必须转换为整数
                        try:
                            value = int(float(value)) if value else None
                        except ValueError:
                            # 如果转换失败，使用默认值
                            value = None
                    elif key == 'thermal_min_output_factor':
                        # 火电最小出力系数：必须转换为浮点数，默认0.5（50%）
                        try:
                            value = float(value) if value else 0.5
                        except ValueError:
                            # 如果转换失败，使用默认值
                            value = 0.5
                    else:
                        # 其他字段：尝试转换为数字
                        # 特殊处理：批量处理输出文件名保持字符串格式（空字符串也保留）
                        if key in ['batch_output_file', 'batch_excel_file']:
                            value = value.strip() if value else ''
                        else:
                            try:
                                if '.' in value:
                                    value = float(value)
                                else:
                                    value = int(value) if value else None
                            except ValueError:
                                # 如果不是数字，保持字符串
                                value = value if value else None
                elif hasattr(widget, 'var'):
                    value = widget.var.get()
                elif isinstance(widget, tk.StringVar):
                    # 处理单选按钮变量
                    value = widget.get()
                
                self.set_value_to_path(path_key, value)
            
            # 验证通道出力值拟定方法配置
            if "optimization_config" not in self.config:
                self.config["optimization_config"] = {}
            opt = self.config["optimization_config"]
            
            # 检查固定值方法是否在水电未开启时被选择
            channel_method = opt.get("channel_output_method", {})
            method = channel_method.get("method", "existing")
            hydro_enabled = opt.get("power_sources", {}).get("hydro", {}).get("enabled", False)
            
            if method == "fixed" and not hydro_enabled:
                # 如果选择了固定值方法但水电未开启，自动切换回现有方法
                channel_method["method"] = "existing"
                messagebox.showwarning("警告", "固定值方法仅当水电开启时可用。\n当前水电未开启，已自动切换为现有方法。")
            
            # 保存优先级配置（从输入框获取并排序）
            dispatch_priority = self._get_priority_from_entries()
            if dispatch_priority:
                opt["dispatch_priority"] = dispatch_priority
            
            # 自动同步参数到 reservoir_params（确保参数编辑器完全控制程序）
            # 如果启用了水电，自动同步相关参数
            hydro_enabled = opt.get("power_sources", {}).get("hydro", {}).get("enabled", False)
            if hydro_enabled:
                # 确保 reservoir_params 存在
                if "reservoir_params" not in opt:
                    opt["reservoir_params"] = {}
                
                # 同步装机容量（从 power_sources.hydro.installed_capacity）
                # 这是最重要的参数，确保优化模型使用参数编辑器设置的值
                hydro_capacity = opt.get("power_sources", {}).get("hydro", {}).get("installed_capacity")
                if hydro_capacity is not None:
                    opt["reservoir_params"]["installed_capacity"] = float(hydro_capacity)
                
                # 同步水位参数（从 sop_config.water_level_params）
                if "sop_config" in self.config:
                    sop = self.config["sop_config"]
                    water_level = sop.get("water_level_params", {})
                    if "Z_dead" in water_level:
                        opt["reservoir_params"]["Z_dead"] = water_level["Z_dead"]
                    if "Z_normal" in water_level:
                        opt["reservoir_params"]["Z_normal"] = water_level["Z_normal"]
                    if "Zstr" in water_level:
                        opt["reservoir_params"]["Zstr"] = water_level["Zstr"]
                    
                    # 同步流量参数（从 sop_config.power_station_params）
                    power_station = sop.get("power_station_params", {})
                    if "qmin" in power_station:
                        opt["reservoir_params"]["min_discharge"] = power_station["qmin"]
                    if "qmax" in power_station:
                        opt["reservoir_params"]["max_discharge"] = power_station["qmax"]
                    
                    # 同步曲线文件路径（从 sop_config.data_files）
                    data_files = sop.get("data_files", {})
                    if "lgZV_file" in data_files and data_files["lgZV_file"]:
                        # 转换为相对路径（相对于配置文件目录）
                        zv_file = data_files["lgZV_file"]
                        if os.path.isabs(zv_file):
                            config_dir = os.path.dirname(os.path.abspath(self.config_file))
                            try:
                                rel_path = os.path.relpath(zv_file, config_dir)
                                opt["reservoir_params"]["zv_curve_file"] = rel_path
                            except ValueError:
                                opt["reservoir_params"]["zv_curve_file"] = zv_file
                        else:
                            opt["reservoir_params"]["zv_curve_file"] = zv_file
                    if "lgZQ_file" in data_files and data_files["lgZQ_file"]:
                        # 转换为相对路径（相对于配置文件目录）
                        zq_file = data_files["lgZQ_file"]
                        if os.path.isabs(zq_file):
                            config_dir = os.path.dirname(os.path.abspath(self.config_file))
                            try:
                                rel_path = os.path.relpath(zq_file, config_dir)
                                opt["reservoir_params"]["zq_curve_file"] = rel_path
                            except ValueError:
                                opt["reservoir_params"]["zq_curve_file"] = zq_file
                        else:
                            opt["reservoir_params"]["zq_curve_file"] = zq_file
                
                # 保留其他 reservoir_params 参数（如果已存在）
                existing_params = opt.get("reservoir_params", {})
                for key in ["reservoir_area", "efficiency"]:
                    if key in existing_params:
                        opt["reservoir_params"][key] = existing_params[key]
            
            # 保存到文件
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            messagebox.showinfo("成功", "配置文件保存成功！")
        except Exception as e:
            messagebox.showerror("错误", f"保存配置文件失败: {str(e)}")


def main():
    root = tk.Tk()
    app = SimpleConfigEditor(root)
    root.mainloop()


if __name__ == "__main__":
    main()

