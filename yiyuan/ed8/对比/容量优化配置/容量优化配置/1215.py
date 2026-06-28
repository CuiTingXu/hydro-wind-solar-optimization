# -*- coding: utf-8 -*-

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, filedialog
import os
import pandas as pd
import numpy as np
import numpy_financial as nf  # 必须安装: pip install numpy-financial
import matplotlib.pyplot as plt
import seaborn as sns
import matplotlib.font_manager as fm
from openpyxl.styles import Alignment, Border, Side, Font
from openpyxl.utils import get_column_letter
import threading
import time

# ==============================================================================
# SECTION 1: 全局配置与工具函数
# ==============================================================================

OUTPUT_ROOT = "输出结果"  # [配置] 结果文件保存的根目录名称
TARGET_NAME = "反算上网电价"  # [配置] 敏感性分析的目标指标名称


def configure_chart_style():
    """配置图表样式和中文字体"""
    available_fonts = set(f.name for f in fm.fontManager.ttflist)
    chinese_fonts = ['SimHei', 'Microsoft YaHei', 'SimSun', 'Arial Unicode MS', 'PingFang SC']

    selected_font = 'sans-serif'
    for font in chinese_fonts:
        if font in available_fonts:
            selected_font = font
            break

    plt.rcParams['font.sans-serif'] = [selected_font]
    plt.rcParams['axes.unicode_minus'] = False
    sns.set_style("whitegrid", {"font.sans-serif": [selected_font]})
    return selected_font


CHINESE_FONT = configure_chart_style()


# ==============================================================================
# SECTION 2: 财务模型适配器 (核心计算逻辑)
# ==============================================================================

class ExternalModelAdapter:
    """
    财务模型计算器。
    读取实际装机和发电量，基于全生命周期现金流 (DCF) 反算满足目标IRR的上网电价。
    """

    # === 1. 基础财务参数 (静态常量) ===
    VAT_RATE = 0.13  # 增值税率
    VAT_SURCHARGE = 0.12  # 附加税率
    INCOME_TAX_RATE = 0.25  # 企业所得税率

    EQUITY_RATIO = 0.20  # 资本金比例
    LOAN_YEARS = 20  # 贷款年限
    LOAN_RATE = 0.045  # 长期贷款利率

    N_YEARS = 30  # 测算期
    RESIDUAL_RATE = 0.05  # 残值率
    TARGET_IRR = 0.065  # 目标IRR

    # === 2. 动态数据 (由GUI加载) ===
    CURRENT_CAPS = {}
    CURRENT_GENS = {}

    # === 3. 约束参数 (独立存储) ===
    CONSTRAINT_PARAMS = {
        "benchmark_price": 0.45,  # 受端燃煤基准电价
        "initial_tariff": 0.30  # 初始上网电价
    }

    @staticmethod
    def update_scheme(caps: dict, gens: dict):
        """更新当前方案的数据"""
        ExternalModelAdapter.CURRENT_CAPS = caps.copy()
        ExternalModelAdapter.CURRENT_GENS = gens.copy()

    @staticmethod
    def update_constraints(benchmark, initial):
        """更新约束条件 (由GUI Step 3调用)"""
        ExternalModelAdapter.CONSTRAINT_PARAMS["benchmark_price"] = benchmark
        ExternalModelAdapter.CONSTRAINT_PARAMS["initial_tariff"] = initial

    @staticmethod
    def get_common_base_inputs() -> dict:
        """
        定义参与【敏感性分析】的参数基准值。
        """
        return {
            # --- 静态投资 (单位: 元/kW) ---
            "光伏单位投资": 3000.0,
            "风电单位投资": 3300.0,
            "气电单位投资": 2500.0,
            "储能单位投资": 3200.0,
            "抽水蓄能单位投资": 6300.0,
            "火电单位投资": 4000.0,
            "光热单位投资": 12000.0,
            "水电单位投资": 8000.0,

            # --- 燃料成本 (单位: 元/kWh) ---
            "煤电燃料成本": 0.10184,
            "气电燃料成本": 0.2304,

            # --- 运维成本 (单位: 元/kW·年) ---
            "水电运维成本": 80.0,
            "风电运维成本": 120.0,
            "光伏运维成本": 70.0,
            "储能运维成本": 30.0,
            "火电运维成本": 200.0,
            "气电运维成本": 100.0,
            "抽蓄运维成本": 40.0,
            "光热运维成本": 200.0,
        }

    @staticmethod
    def _loan_schedule(total_invest):
        """计算等额本息还款计划"""
        if total_invest <= 0: return [(0, 0)] * ExternalModelAdapter.LOAN_YEARS

        loan_amount = total_invest * (1 - ExternalModelAdapter.EQUITY_RATIO)
        annuity = -nf.pmt(ExternalModelAdapter.LOAN_RATE, ExternalModelAdapter.LOAN_YEARS, loan_amount)

        schedule = []
        remaining = loan_amount
        for _ in range(ExternalModelAdapter.LOAN_YEARS):
            interest = remaining * ExternalModelAdapter.LOAN_RATE
            principal = annuity - interest
            remaining -= principal
            schedule.append((principal, interest))
        return schedule

    @staticmethod
    def call_model(inputs: dict) -> float:
        """
        核心计算逻辑
        """
        # 0. 读取约束参数 (从静态变量读取)
        coal_price_recv = ExternalModelAdapter.CONSTRAINT_PARAMS["benchmark_price"]
        initial_tariff = ExternalModelAdapter.CONSTRAINT_PARAMS["initial_tariff"]

        # 计算电价上限
        p_max = coal_price_recv * 1.20

        # 1. 提取敏感性参数 (Invest)
        capex_unit = {
            "光伏": inputs.get("光伏单位投资", 3000), "风电": inputs.get("风电单位投资", 3300),
            "气电": inputs.get("气电单位投资", 2500), "储能": inputs.get("储能单位投资", 3200),
            "抽蓄": inputs.get("抽水蓄能单位投资", 6300), "火电": inputs.get("火电单位投资", 4000),
            "光热": inputs.get("光热单位投资", 12000), "水电": inputs.get("水电单位投资", 8000),
        }

        # 2. 提取敏感性参数 (Opex)
        opex_unit = {
            "水电": inputs.get("水电运维成本", 80.0),
            "风电": inputs.get("风电运维成本", 120.0),
            "光伏": inputs.get("光伏运维成本", 70.0),
            "储能": inputs.get("储能运维成本", 30.0),
            "火电": inputs.get("火电运维成本", 200.0),
            "气电": inputs.get("气电运维成本", 100.0),
            "抽蓄": inputs.get("抽蓄运维成本", 40.0),
            "光热": inputs.get("光热运维成本", 200.0),
        }

        # 3. 提取敏感性参数 (Fuel)
        fuel_cost_unit = {
            "火电": inputs.get("煤电燃料成本", 0.10184),
            "气电": inputs.get("气电燃料成本", 0.2304)
        }

        # 获取方案数据
        caps = ExternalModelAdapter.CURRENT_CAPS
        gens = ExternalModelAdapter.CURRENT_GENS

        # 4. 计算总指标
        total_investment = sum(caps.get(k, 0) * capex_unit.get(k, 0) for k in caps)
        total_opex = sum(caps.get(k, 0) * opex_unit.get(k, 0) for k in caps)
        total_gen_kwh = sum(gens.values())

        total_fuel_cost = 0.0
        if "火电" in gens: total_fuel_cost += gens["火电"] * fuel_cost_unit["火电"]
        if "气电" in gens: total_fuel_cost += gens["气电"] * fuel_cost_unit["气电"]

        if total_gen_kwh <= 0: return 0.0

        schedule = ExternalModelAdapter._loan_schedule(total_investment)

        # 5. IRR计算闭包
        def calculate_irr_for_price(test_price):
            equity_outflow = -total_investment * ExternalModelAdapter.EQUITY_RATIO
            cf_stream = [equity_outflow]

            for yr in range(1, ExternalModelAdapter.N_YEARS + 1):
                revenue = test_price * total_gen_kwh

                vat_out = revenue * ExternalModelAdapter.VAT_RATE
                vat_in = total_fuel_cost * ExternalModelAdapter.VAT_RATE
                vat_pay = max(vat_out - vat_in, 0)
                surcharge = vat_pay * ExternalModelAdapter.VAT_SURCHARGE

                if yr <= ExternalModelAdapter.LOAN_YEARS:
                    principal, interest = schedule[yr - 1]
                else:
                    principal, interest = 0, 0

                # 利润 (不减折旧，不减附加税)
                profit_bt = revenue - total_opex - total_fuel_cost - interest
                income_tax = max(profit_bt, 0) * ExternalModelAdapter.INCOME_TAX_RATE

                net_cf = (revenue - total_opex - total_fuel_cost -
                          vat_pay - surcharge - income_tax -
                          principal - interest)
                cf_stream.append(net_cf)

            cf_stream[-1] += total_investment * ExternalModelAdapter.RESIDUAL_RATE

            try:
                res = nf.irr(cf_stream)
                return -1.0 if (res is None or np.isnan(res)) else res
            except:
                return -1.0

        # 6. 二分法求解 (带约束)
        low = 0.0
        high = min(initial_tariff * 5.0, p_max)
        target = ExternalModelAdapter.TARGET_IRR

        if calculate_irr_for_price(high) < target:
            return high

        for _ in range(50):
            mid = (low + high) / 2
            irr_mid = calculate_irr_for_price(mid)
            if irr_mid < target:
                low = mid
            else:
                high = mid

        return high


# ==============================================================================
# SECTION 3: 业务逻辑引擎 (敏感性分析控制器)
# ==============================================================================

class SensitivityAnalyzer:
    def __init__(self, config: dict, sub_folder_name: str, log_callback=None):
        self.config = config
        self.log = log_callback if log_callback else print
        self.results_df = pd.DataFrame()

        data_category = self.config.get('data_category', '其他方案')

        self.scenario_dir = os.path.join(OUTPUT_ROOT, data_category, self.config['scenario_context'], sub_folder_name)
        self.charts_dir = os.path.join(self.scenario_dir, "图表")

        os.makedirs(self.charts_dir, exist_ok=True)

        self.param_excel_path = os.path.join(self.scenario_dir, "敏感性分析结果.xlsx")
        self.sort_excel_path = os.path.join(self.scenario_dir, "敏感性排序.xlsx")

    def run(self):
        caps = ExternalModelAdapter.CURRENT_CAPS
        if not caps:
            self.log("❌ 错误: 装机数据为空")
            return

        p_min, p_max, p_step = self.config['p_min'], self.config['p_max'], self.config['p_step']
        perturb_points = sorted(list(set(list(range(p_min, p_max + 1, p_step)) + [0])))

        base_inputs_template = self.config['params']
        records = []

        try:
            baseline_val_global = ExternalModelAdapter.call_model(base_inputs_template)
        except Exception as e:
            self.log(f"❌ 基准计算失败: {e}")
            return

        for idx, (param_name, user_base_val) in enumerate(base_inputs_template.items(), 1):
            for pct in perturb_points:
                new_val = user_base_val * (1 + pct / 100.0)
                curr_inputs = base_inputs_template.copy()
                curr_inputs[param_name] = new_val

                try:
                    curr_val = ExternalModelAdapter.call_model(curr_inputs)

                    change_pct = (
                                             curr_val - baseline_val_global) / baseline_val_global * 100.0 if baseline_val_global != 0 else 0.0

                    sensitivity_coef = abs(change_pct / pct) if pct != 0 else 0.0

                    records.append({
                        "参数": param_name,
                        "扰动幅度(%)": pct,
                        "指标基准值": baseline_val_global,
                        "扰动后指标值": curr_val,
                        "指标变化率(%)": change_pct,
                        "绝对变化率(%)": abs(change_pct),
                        "敏感性系数": sensitivity_coef
                    })
                except Exception as e:
                    pass

        self.results_df = pd.DataFrame(records)
        if not self.results_df.empty:
            self.save_excel_reports()
            self.plot_charts()

    def _format_excel_sheet(self, ws, sheet_rows):
        align_center = Alignment(horizontal='center', vertical='center', wrap_text=True)
        border_thin = Border(left=Side(style='thin'), right=Side(style='thin'),
                             top=Side(style='thin'), bottom=Side(style='thin'))
        font_bold = Font(name=CHINESE_FONT, bold=True, size=11)

        headers = ["参数", "变动幅度（%）", f"{TARGET_NAME}基准值", f"{TARGET_NAME}扰动值", "变化率（%）",
                   "敏感性系数 (|ΔY%/ΔX%|)"]
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = font_bold
            cell.alignment = align_center
            cell.border = border_thin
            ws.column_dimensions[get_column_letter(col_idx)].width = 20

        for row_idx, row_data in enumerate(sheet_rows, 2):
            for col_idx, val in enumerate(row_data, 1):
                cell = ws.cell(row=row_idx, column=col_idx, value=val)
                cell.alignment = align_center
                cell.border = border_thin
                if isinstance(val, (int, float)):
                    if col_idx == 6:
                        cell.number_format = '0.000'
                    elif col_idx == 5:
                        cell.number_format = '0.000'
                    else:
                        cell.number_format = '0.0000'

    def generate_param_excel(self):
        master_df = self.results_df
        with pd.ExcelWriter(self.param_excel_path, engine="openpyxl") as writer:
            enabled_params = master_df["参数"].unique()
            for param in enabled_params:
                param_df = master_df[master_df["参数"] == param].copy()
                if param_df.empty: continue
                sheet_rows = []
                sorted_pcts = sorted(param_df["扰动幅度(%)"].unique(), reverse=True)
                for pct in sorted_pcts:
                    row_data = param_df[param_df["扰动幅度(%)"] == pct].iloc[0]
                    sheet_rows.append([
                        param, pct, row_data["指标基准值"], row_data["扰动后指标值"],
                        row_data["指标变化率(%)"], row_data["敏感性系数"]
                    ])
                sheet_name = param[:28].replace("/", "_")
                wb = writer.book
                ws = wb.create_sheet(sheet_name)
                self._format_excel_sheet(ws, sheet_rows)

    def generate_sort_excel(self):
        master_df = self.results_df
        if master_df.empty: return

        agg_df = master_df[master_df["扰动幅度(%)"] != 0].groupby("参数")["敏感性系数"].mean().reset_index()
        agg_df = agg_df.rename(columns={"敏感性系数": "平均敏感性系数"})
        agg_df = agg_df.sort_values("平均敏感性系数", ascending=False).reset_index(drop=True)
        agg_df.insert(0, "排名", agg_df.index + 1)

        sort_df = master_df.copy()
        max_change = sort_df.groupby("参数")["绝对变化率(%)"].max().reset_index().rename(
            columns={"绝对变化率(%)": "最大变化率绝对值(%)"})

        final_df = pd.merge(agg_df, max_change, on="参数", how="left")
        columns_map = {
            "排名": "敏感性排名",
            "参数": "参数名称",
            "平均敏感性系数": "敏感性系数 (平均)",
            "最大变化率绝对值(%)": "最大扰动下电价变化率(%)"
        }
        final_df = final_df[list(columns_map.keys())].rename(columns=columns_map)

        with pd.ExcelWriter(self.sort_excel_path, engine="openpyxl") as writer:
            sheet_name = "敏感性排序"
            final_df.to_excel(writer, sheet_name=sheet_name, index=False)
            ws = writer.sheets[sheet_name]
            ws.column_dimensions['B'].width = 25
            master_df.to_excel(writer, sheet_name="原始数据", index=False)
        return agg_df

    def save_excel_reports(self):
        try:
            self.generate_param_excel()
            return self.generate_sort_excel()
        except Exception as e:
            self.log(f"❌ Excel生成失败: {e}")
            return None

    def plot_charts(self):
        master_df = self.results_df
        if master_df.empty: return
        enabled_params = master_df["参数"].unique()
        palette = sns.color_palette("tab10", n_colors=len(enabled_params))

        plt.figure(figsize=(12, 7))
        for idx, param in enumerate(enabled_params):
            p_df = master_df[master_df["参数"] == param].sort_values("扰动幅度(%)")
            if p_df.empty: continue
            plt.plot(p_df["扰动幅度(%)"], p_df["绝对变化率(%)"],
                     marker='o', label=param, linewidth=2.0, markersize=5, alpha=0.9, color=palette[idx])
        plt.axvline(x=0, color='black', linestyle='--', linewidth=1, alpha=0.5)
        plt.xlabel("参数扰动幅度(%)", fontsize=12)
        plt.ylabel(f"{TARGET_NAME} 变化率绝对值(%)", fontsize=12)
        plt.title(f"敏感性分析 - {os.path.basename(self.scenario_dir)}", fontsize=14, pad=15, fontweight='bold')
        plt.legend(bbox_to_anchor=(1.02, 1), loc='upper left', fontsize=10)
        plt.grid(True, alpha=0.3)
        plt.tight_layout()
        plt.savefig(os.path.join(self.charts_dir, "敏感性曲线.png"), dpi=120)
        plt.close()

        agg_df = master_df[master_df["扰动幅度(%)"] != 0].groupby("参数")["敏感性系数"].mean().reset_index()
        agg_df = agg_df.sort_values("敏感性系数", ascending=True)
        plt.figure(figsize=(10, 8))
        colors = sns.color_palette("Blues_d", n_colors=len(agg_df))
        bars = plt.barh(agg_df["参数"], agg_df["敏感性系数"], color=colors)

        # 修改：标签包含公式
        plt.xlabel("敏感性系数 (|ΔY%/ΔX%|)", fontsize=12)
        plt.title("关键参数敏感性排行", fontsize=14, pad=15, fontweight='bold')
        plt.grid(axis='x', alpha=0.3)
        for bar in bars:
            width = bar.get_width()
            plt.text(width * 1.01, bar.get_y() + bar.get_height() / 2,
                     f'{width:.3f}', va='center', fontsize=10)
        plt.tight_layout()
        plt.savefig(os.path.join(self.charts_dir, "敏感性排行.png"), dpi=120)
        plt.close()


# ==============================================================================
# SECTION 4: 图形用户界面 (GUI)
# ==============================================================================

class SensitivityGUI:
    def __init__(self, root):
        self.root = root
        self.root.title(f"电价敏感性分析工具 (V4.1 兼容修复版)")
        self.root.geometry("1050x900")

        self.row_check_vars = {}
        self.entry_vars = {}
        self.schemes_loaded = []
        self.scheme_file_path = tk.StringVar()
        self.data_category = "默认分类"

        self.default_params = ExternalModelAdapter.get_common_base_inputs()

        self._setup_ui()

    def _setup_ui(self):
        # === 1. 情景选择  ===
        step1_frame = ttk.LabelFrame(self.root, text="Step 1: 选择送电情景 (主文件夹名)", padding=15)
        step1_frame.pack(fill="x", padx=15, pady=5)
        f_s1 = ttk.Frame(step1_frame)
        f_s1.pack(fill="x")
        ttk.Label(f_s1, text="送电情景:").pack(side="left")
        self.combo_scenario = ttk.Combobox(f_s1, values=["送端友好", "受端友好", "送受端兼顾"],
                                           state="readonly", width=25)
        self.combo_scenario.current(0)
        self.combo_scenario.pack(side="left", padx=10)

        # === 2. 加载方案 ===
        step2_frame = ttk.LabelFrame(self.root, text="Step 2: 读取优选方案 (Sheet2)", padding=15)
        step2_frame.pack(fill="x", padx=15, pady=5)
        f_s2 = ttk.Frame(step2_frame)
        f_s2.pack(fill="x")
        ttk.Entry(f_s2, textvariable=self.scheme_file_path, width=50, state='readonly').pack(side="left")
        ttk.Button(f_s2, text="浏览...", command=self._browse_file).pack(side="left", padx=5)
        ttk.Button(f_s2, text="📥 读取并解析方案列表", command=self._load_scheme_logic).pack(side="left", padx=10)
        self.lbl_scheme_status = ttk.Label(step2_frame, text="未加载", foreground="red")
        self.lbl_scheme_status.pack(anchor="w", pady=(5, 0))

        # === 3. 分析设置 (约束+参数基准) ===
        step3_frame = ttk.LabelFrame(self.root, text="Step 3: 确认待分析参数基准值 & 电价约束", padding=10)
        step3_frame.pack(fill="both", expand=True, padx=15, pady=5)

        # 3.1 电价约束子区域
        f_constraints = ttk.Frame(step3_frame)
        f_constraints.pack(fill="x", pady=(0, 5))
        ttk.Label(f_constraints, text="【电价约束条件】", font=("SimHei", 9, "bold")).pack(side="left")
        ttk.Label(f_constraints, text="受端燃煤基准(元/kWh):").pack(side="left", padx=(5, 0))
        self.var_benchmark = tk.StringVar(value="0.45")
        ttk.Entry(f_constraints, textvariable=self.var_benchmark, width=8).pack(side="left", padx=5)
        ttk.Label(f_constraints, text="初始上网电价(元/kWh):").pack(side="left")
        self.var_initial = tk.StringVar(value="0.30")
        ttk.Entry(f_constraints, textvariable=self.var_initial, width=8).pack(side="left", padx=5)

        ttk.Separator(step3_frame, orient="horizontal").pack(fill="x", pady=5)

        # 3.2 参数表工具栏
        f_tools = ttk.Frame(step3_frame)
        f_tools.pack(fill="x", pady=(0, 5))
        ttk.Label(f_tools, text="【敏感性分析参数】", font=("SimHei", 9, "bold")).pack(side="left", padx=(0, 10))
        ttk.Button(f_tools, text="全选", command=self._select_all).pack(side="left", padx=5)
        ttk.Button(f_tools, text="清空", command=self._deselect_all).pack(side="left", padx=5)
        ttk.Button(f_tools, text="重置", command=self._reset_defaults).pack(side="left", padx=15)

        canvas = tk.Canvas(step3_frame, highlightthickness=0)
        scrollbar = ttk.Scrollbar(step3_frame, orient="vertical", command=canvas.yview)
        self.scroll_frame = ttk.Frame(canvas)
        self.scroll_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        self._load_table_rows()

        # === 4. 设置扰动范围 ===
        step4_frame = ttk.LabelFrame(self.root, text="Step 4: 设置扰动范围", padding=15)
        step4_frame.pack(fill="x", padx=15, pady=5)
        f_s4 = ttk.Frame(step4_frame)
        f_s4.pack(fill="x")
        ttk.Label(f_s4, text="扰动最小值(%):").pack(side="left")
        self.var_p_min = tk.StringVar(value="-20")
        ttk.Entry(f_s4, textvariable=self.var_p_min, width=8).pack(side="left", padx=5)
        ttk.Label(f_s4, text="扰动最大值(%):").pack(side="left", padx=(20, 0))
        self.var_p_max = tk.StringVar(value="20")
        ttk.Entry(f_s4, textvariable=self.var_p_max, width=8).pack(side="left", padx=5)
        ttk.Label(f_s4, text="步长(%):").pack(side="left", padx=(20, 0))
        self.var_p_step = tk.StringVar(value="5")
        ttk.Entry(f_s4, textvariable=self.var_p_step, width=8).pack(side="left", padx=5)

        # === 5. 运行控制 ===
        bot_frame = ttk.Frame(self.root, padding=15)
        bot_frame.pack(fill="x", padx=15, pady=5)
        self.btn_run = ttk.Button(bot_frame, text="▶ 批量运行分析", command=self._on_run_click)
        self.btn_run.pack(side="left", ipadx=30, ipady=8)

        ttk.Button(bot_frame, text="📂 打开结果目录",
                   command=lambda: os.startfile(OUTPUT_ROOT) if os.path.exists(OUTPUT_ROOT) else None).pack(side="left",
                                                                                                            padx=10)

        self.txt_log = scrolledtext.ScrolledText(bot_frame, height=8, state='disabled', font=("Consolas", 9))
        self.txt_log.pack(fill="x", pady=(10, 0))

    def _browse_file(self):
        filename = filedialog.askopenfilename(filetypes=[("Excel files", "*.xlsx")])
        if filename: self.scheme_file_path.set(filename)

    def _load_scheme_logic(self):
        """[修改版] 兼容 kW 和 KW 的表头识别"""
        path = self.scheme_file_path.get()
        if not path or not os.path.exists(path):
            messagebox.showerror("错误", "请先选择文件！")
            return

        fname = os.path.basename(path)
        if "不含水电" in fname:
            self.data_category = "不含水电"
        elif "含水电" in fname:
            self.data_category = "含水电"
        else:
            self.data_category = "其他方案"

        self.log(f"📂 识别到文件类型: 【{self.data_category}】")

        try:
            try:
                df = pd.read_excel(path, sheet_name="优选方案")
            except:
                try:
                    self.log("⚠️ 未找到'优选方案'Sheet，尝试读取Sheet2 (index=1)...")
                    df = pd.read_excel(path, sheet_name=1)
                except:
                    self.log("⚠️ 读取Sheet2失败，尝试读取第一个Sheet...")
                    df = pd.read_excel(path, sheet_name=0)

            columns = df.columns.astype(str)
            name_col = next((c for c in columns if "方案名称" in c), None)
            if not name_col: name_col = next((c for c in columns if "方案" in c), columns[0])

            type_keys = ["风电", "光伏", "火电", "气电", "储能", "抽蓄", "抽水蓄能", "光热", "水电"]

            self.schemes_loaded = []

            for idx, row in df.iterrows():
                s_name = str(row[name_col])
                caps = {}
                gens = {}

                for col in columns:
                    val = row[col]
                    try:
                        f_val = float(val)
                    except:
                        continue

                    # 修复：同时检查 (万KW) 和 (万kW)
                    if "(万KW)" in col or "(万kW)" in col:
                        for k in type_keys:
                            if k in col and "总" not in col:
                                std_k = "抽蓄" if k == "抽水蓄能" else k
                                caps[std_k] = f_val * 10000.0
                                break

                    if "(亿kWh)" in col:
                        for k in type_keys:
                            if k in col:
                                std_k = "抽蓄" if k == "抽水蓄能" else k
                                gens[std_k] = f_val * 100_000_000.0
                                break

                if caps and gens:
                    self.schemes_loaded.append({
                        "name": s_name,
                        "caps": caps,
                        "gens": gens
                    })

            count = len(self.schemes_loaded)
            if count == 0:
                raise ValueError("未解析到有效方案数据，请检查Excel表头单位写法 (万kW/万KW)")

            self.lbl_scheme_status.config(text=f"✅ 已加载 {count} 个方案 ({self.data_category})", foreground="green")
            self.log(f"成功解析 {count} 个方案。")

        except Exception as e:
            self.schemes_loaded = []
            self.lbl_scheme_status.config(text=f"解析失败", foreground="red")
            messagebox.showerror("解析错误", str(e))
            self.log(f"❌ 错误详情: {e}")

    def _load_table_rows(self):
        for widget in self.scroll_frame.winfo_children(): widget.destroy()
        self.entry_vars.clear()
        self.row_check_vars.clear()
        headers = ["启用", "参数名称", "基准数值", "单位"]
        for col, txt in enumerate(headers):
            ttk.Label(self.scroll_frame, text=txt, font=("SimHei", 10, "bold")).grid(row=0, column=col, padx=10, pady=5,
                                                                                     sticky="w")
        ttk.Separator(self.scroll_frame, orient="horizontal").grid(row=1, column=0, columnspan=4, sticky="ew", pady=5)

        for i, (key, val) in enumerate(self.default_params.items(), start=2):
            chk_var = tk.BooleanVar(value=True)
            ttk.Checkbutton(self.scroll_frame, variable=chk_var).grid(row=i, column=0, padx=15)
            self.row_check_vars[key] = chk_var

            ttk.Label(self.scroll_frame, text=key).grid(row=i, column=1, padx=10, pady=2, sticky="w")

            var = tk.StringVar(value=str(val))
            ttk.Entry(self.scroll_frame, textvariable=var, width=12).grid(row=i, column=2, padx=10, pady=2)
            self.entry_vars[key] = var

            if "投资" in key:
                unit = "元/kW"
            elif "运维" in key:
                unit = "元/kW·年"
            elif "成本" in key or "电价" in key:
                unit = "元/kWh"
            else:
                unit = "-"
            ttk.Label(self.scroll_frame, text=unit, foreground="gray").grid(row=i, column=3, padx=10, pady=2,
                                                                            sticky="w")

    def _reset_defaults(self):
        for key, val in self.default_params.items():
            if key in self.entry_vars: self.entry_vars[key].set(str(val))

    def _select_all(self):
        for var in self.row_check_vars.values(): var.set(True)

    def _deselect_all(self):
        for var in self.row_check_vars.values(): var.set(False)

    def log(self, msg):
        self.txt_log.config(state='normal')
        self.txt_log.insert(tk.END, ">> " + str(msg) + "\n")
        self.txt_log.see(tk.END)
        self.txt_log.config(state='disabled')
        self.root.update()

    def _on_run_click(self):
        self.txt_log.config(state='normal')
        self.txt_log.delete(1.0, tk.END)

        if not self.schemes_loaded:
            messagebox.showerror("错误", "请先加载方案数据！")
            return

        try:
            # 1. 更新全局约束参数 (从 Step 3 输入框读取)
            bench = float(self.var_benchmark.get())
            init_t = float(self.var_initial.get())
            ExternalModelAdapter.update_constraints(bench, init_t)
            self.log(f"约束设置: 受端基准={bench}, 初始电价={init_t}")

            # 2. 准备分析配置
            scenario_context = self.combo_scenario.get()
            config_base = {
                "scenario_context": scenario_context,
                "data_category": self.data_category,
                "p_min": int(self.var_p_min.get()),
                "p_max": int(self.var_p_max.get()),
                "p_step": int(self.var_p_step.get()),
                "params": {}
            }

            has_checked = False
            for key, var in self.entry_vars.items():
                if self.row_check_vars[key].get():
                    config_base["params"][key] = float(var.get())
                    has_checked = True
            if not has_checked:
                messagebox.showwarning("提示", "请至少勾选一个参数！")
                return

        except ValueError:
            messagebox.showerror("格式错误", "请输入有效的数字！")
            return

        self.btn_run.config(state="disabled")
        self.log(f"=== 开始批量处理 ({len(self.schemes_loaded)} 个方案 | {self.data_category}) ===")

        threading.Thread(target=self._run_batch_process, args=(config_base,)).start()

    def _run_batch_process(self, config_base):
        try:
            total = len(self.schemes_loaded)
            for i, scheme in enumerate(self.schemes_loaded, 1):
                name = scheme['name']
                self.log(f"[{i}/{total}] 分析: {name} ...")

                ExternalModelAdapter.update_scheme(scheme['caps'], scheme['gens'])

                analyzer = SensitivityAnalyzer(config_base, sub_folder_name=name, log_callback=None)
                analyzer.run()

            self.log("✅ 分析完成！")

            result_path = os.path.join(OUTPUT_ROOT, config_base['data_category'], config_base['scenario_context'])
            self.log(f"结果保存至: {result_path}")
            messagebox.showinfo("完成", f"批量分析已完成！\n保存在: {result_path}")

        except Exception as e:
            self.log(f"运行时错误: {e}")
            messagebox.showerror("错误", str(e))
        finally:
            self.btn_run.config(state="normal")


if __name__ == "__main__":
    root = tk.Tk()
    app = SensitivityGUI(root)
    root.mainloop()