"""
交互式参数配置编辑器
自动弹出配置界面，用于设置运行参数
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import json
from pathlib import Path


class ConfigEditor:
    """参数配置编辑器GUI"""
    
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("水风光储系统优化 - 参数配置")
        self.root.geometry("800x700")
        
        # 默认配置
        self.config = {
            "情景选择": "ssp126",
            "数据目录": "输入数据/输入数据",
            "输出目录": "output",
            "运行所有方案": True,
            "最优方案数量": 20,
            "绘图方案数量": 5,
            
            "水电参数": {
                "死水位(m)": 2950,
                "正常蓄水位(m)": 2990,
                "控制水位(m)": 2990,
                "初始水位(m)": 2975,
                "综合出力系数": 8.5,
                "最小发电流量(m³/s)": 113.4,
                "最大发电流量(m³/s)": 6000,
                "保证出力(MW)": 412.8,
                "装机容量(MW)": 4200,
                "最小库容(亿m³)": 26.38,
                "最大库容(亿m³)": 44.74
            },
            
            "储能参数": {
                "充电效率": 0.9,
                "放电效率": 0.9,
                "SOC最小值": 0.1,
                "SOC最大值": 0.9,
                "初始SOC": 0.5,
                "能量容量系数": 4
            },
            
            "负荷数据文件": "四季典型日负荷曲线.xlsx",
            "入库径流文件": "入库径流.xlsx",
            "风电出力文件": "风电小时尺度出力.xlsx",
            "光伏出力文件": "光伏小时尺度出力.xlsx",
            "方案配置文件": "电源配置方案_共630种.xlsx",
            "水位库容曲线": "水位-库容曲线.txt",
            "尾水位流量曲线": "尾水位-流量曲线.txt"
        }
        
        self.result = None
        self.create_widgets()
        
    def create_widgets(self):
        """创建界面控件"""
        # 创建笔记本（选项卡）
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill='both', expand=True, padx=10, pady=10)
        
        # 选项卡1：基本设置
        frame_basic = ttk.Frame(notebook)
        notebook.add(frame_basic, text='基本设置')
        self.create_basic_settings(frame_basic)
        
        # 选项卡2：水电参数
        frame_hydro = ttk.Frame(notebook)
        notebook.add(frame_hydro, text='水电参数')
        self.create_hydro_settings(frame_hydro)
        
        # 选项卡3：储能参数
        frame_storage = ttk.Frame(notebook)
        notebook.add(frame_storage, text='储能参数')
        self.create_storage_settings(frame_storage)
        
        # 选项卡4：数据文件
        frame_files = ttk.Frame(notebook)
        notebook.add(frame_files, text='数据文件')
        self.create_file_settings(frame_files)
        
        # 底部按钮
        button_frame = ttk.Frame(self.root)
        button_frame.pack(fill='x', padx=10, pady=10)
        
        ttk.Button(button_frame, text="开始运行", command=self.on_run, 
                  style='Accent.TButton').pack(side='right', padx=5)
        ttk.Button(button_frame, text="取消", command=self.on_cancel).pack(side='right', padx=5)
        ttk.Button(button_frame, text="保存配置", command=self.save_config).pack(side='left', padx=5)
        ttk.Button(button_frame, text="加载配置", command=self.load_config).pack(side='left', padx=5)
    
    def create_basic_settings(self, parent):
        """创建基本设置界面"""
        frame = ttk.LabelFrame(parent, text="运行参数", padding=10)
        frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        row = 0
        
        # 情景选择
        ttk.Label(frame, text="情景选择:").grid(row=row, column=0, sticky='w', pady=5)
        self.scenario_var = tk.StringVar(value=self.config["情景选择"])
        scenario_combo = ttk.Combobox(frame, textvariable=self.scenario_var, 
                                     values=['ssp126', 'ssp245', 'ssp370', 'ssp585'],
                                     state='readonly', width=30)
        scenario_combo.grid(row=row, column=1, sticky='ew', pady=5)
        row += 1
        
        # 数据目录
        ttk.Label(frame, text="数据目录:").grid(row=row, column=0, sticky='w', pady=5)
        self.data_dir_var = tk.StringVar(value=self.config["数据目录"])
        ttk.Entry(frame, textvariable=self.data_dir_var, width=40).grid(row=row, column=1, sticky='ew', pady=5)
        ttk.Button(frame, text="浏览", command=lambda: self.browse_directory(self.data_dir_var)).grid(row=row, column=2, padx=5)
        row += 1
        
        # 输出目录
        ttk.Label(frame, text="输出目录:").grid(row=row, column=0, sticky='w', pady=5)
        self.output_dir_var = tk.StringVar(value=self.config["输出目录"])
        ttk.Entry(frame, textvariable=self.output_dir_var, width=40).grid(row=row, column=1, sticky='ew', pady=5)
        ttk.Button(frame, text="浏览", command=lambda: self.browse_directory(self.output_dir_var)).grid(row=row, column=2, padx=5)
        row += 1
        
        # 运行所有方案
        self.run_all_var = tk.BooleanVar(value=self.config["运行所有方案"])
        ttk.Checkbutton(frame, text="运行所有方案", variable=self.run_all_var).grid(row=row, column=0, columnspan=2, sticky='w', pady=5)
        row += 1
        
        # 最优方案数量
        ttk.Label(frame, text="筛选最优方案数量:").grid(row=row, column=0, sticky='w', pady=5)
        self.top_n_var = tk.IntVar(value=self.config["最优方案数量"])
        ttk.Spinbox(frame, from_=1, to=100, textvariable=self.top_n_var, width=30).grid(row=row, column=1, sticky='ew', pady=5)
        row += 1
        
        # 绘图方案数量
        ttk.Label(frame, text="绘图方案数量:").grid(row=row, column=0, sticky='w', pady=5)
        self.plot_n_var = tk.IntVar(value=self.config["绘图方案数量"])
        ttk.Spinbox(frame, from_=1, to=20, textvariable=self.plot_n_var, width=30).grid(row=row, column=1, sticky='ew', pady=5)
        
        frame.columnconfigure(1, weight=1)
    
    def create_hydro_settings(self, parent):
        """创建水电参数设置界面"""
        frame = ttk.LabelFrame(parent, text="水电站参数（请勿随意修改）", padding=10)
        frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        self.hydro_vars = {}
        row = 0
        
        for key, value in self.config["水电参数"].items():
            ttk.Label(frame, text=f"{key}:").grid(row=row, column=0, sticky='w', pady=5)
            var = tk.DoubleVar(value=value)
            self.hydro_vars[key] = var
            ttk.Entry(frame, textvariable=var, width=30).grid(row=row, column=1, sticky='ew', pady=5)
            row += 1
        
        frame.columnconfigure(1, weight=1)
    
    def create_storage_settings(self, parent):
        """创建储能参数设置界面"""
        frame = ttk.LabelFrame(parent, text="储能参数", padding=10)
        frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        self.storage_vars = {}
        row = 0
        
        for key, value in self.config["储能参数"].items():
            ttk.Label(frame, text=f"{key}:").grid(row=row, column=0, sticky='w', pady=5)
            var = tk.DoubleVar(value=value)
            self.storage_vars[key] = var
            ttk.Entry(frame, textvariable=var, width=30).grid(row=row, column=1, sticky='ew', pady=5)
            row += 1
        
        frame.columnconfigure(1, weight=1)
    
    def create_file_settings(self, parent):
        """创建数据文件设置界面"""
        frame = ttk.LabelFrame(parent, text="数据文件路径", padding=10)
        frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        self.file_vars = {}
        row = 0
        
        file_keys = [
            "负荷数据文件", "入库径流文件", "风电出力文件", "光伏出力文件",
            "方案配置文件", "水位库容曲线", "尾水位流量曲线"
        ]
        
        for key in file_keys:
            ttk.Label(frame, text=f"{key}:").grid(row=row, column=0, sticky='w', pady=5)
            var = tk.StringVar(value=self.config[key])
            self.file_vars[key] = var
            ttk.Entry(frame, textvariable=var, width=40).grid(row=row, column=1, sticky='ew', pady=5)
            row += 1
        
        frame.columnconfigure(1, weight=1)
    
    def browse_directory(self, var):
        """浏览目录"""
        directory = filedialog.askdirectory()
        if directory:
            var.set(directory)
    
    def save_config(self):
        """保存配置到JSON文件"""
        file_path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if file_path:
            config = self.get_current_config()
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            messagebox.showinfo("成功", "配置已保存！")
    
    def load_config(self):
        """从JSON文件加载配置"""
        file_path = filedialog.askopenfilename(
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if file_path:
            with open(file_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
                self.apply_config(config)
            messagebox.showinfo("成功", "配置已加载！")
    
    def get_current_config(self):
        """获取当前配置"""
        config = {
            "情景选择": self.scenario_var.get(),
            "数据目录": self.data_dir_var.get(),
            "输出目录": self.output_dir_var.get(),
            "运行所有方案": self.run_all_var.get(),
            "最优方案数量": self.top_n_var.get(),
            "绘图方案数量": self.plot_n_var.get(),
            
            "水电参数": {key: var.get() for key, var in self.hydro_vars.items()},
            "储能参数": {key: var.get() for key, var in self.storage_vars.items()}
        }
        
        for key, var in self.file_vars.items():
            config[key] = var.get()
        
        return config
    
    def apply_config(self, config):
        """应用配置到界面"""
        self.scenario_var.set(config.get("情景选择", "ssp126"))
        self.data_dir_var.set(config.get("数据目录", "输入数据/输入数据"))
        self.output_dir_var.set(config.get("输出目录", "output"))
        self.run_all_var.set(config.get("运行所有方案", True))
        self.top_n_var.set(config.get("最优方案数量", 20))
        self.plot_n_var.set(config.get("绘图方案数量", 5))
        
        for key, var in self.hydro_vars.items():
            if key in config.get("水电参数", {}):
                var.set(config["水电参数"][key])
        
        for key, var in self.storage_vars.items():
            if key in config.get("储能参数", {}):
                var.set(config["储能参数"][key])
        
        for key, var in self.file_vars.items():
            if key in config:
                var.set(config[key])
    
    def on_run(self):
        """点击运行按钮"""
        self.result = self.get_current_config()
        self.root.quit()
        self.root.destroy()
    
    def on_cancel(self):
        """点击取消按钮"""
        self.result = None
        self.root.quit()
        self.root.destroy()
    
    def show(self):
        """显示对话框并返回结果"""
        # 居中显示
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() // 2) - (width // 2)
        y = (self.root.winfo_screenheight() // 2) - (height // 2)
        self.root.geometry(f'{width}x{height}+{x}+{y}')
        
        self.root.mainloop()
        return self.result


def show_config_dialog():
    """显示配置对话框"""
    editor = ConfigEditor()
    config = editor.show()
    return config


if __name__ == '__main__':
    config = show_config_dialog()
    if config:
        print("配置结果：")
        print(json.dumps(config, indent=2, ensure_ascii=False))
    else:
        print("用户取消了配置")
