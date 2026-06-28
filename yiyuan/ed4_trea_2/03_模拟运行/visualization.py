"""
结果可视化模块
"""

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta
import pandas as pd
from typing import Optional, Tuple, Dict, List

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS']
plt.rcParams['axes.unicode_minus'] = False


class ResultVisualizer:
    """结果可视化类"""
    
    # 电源类型映射表：优先级键 -> (列名, 标签, 颜色)
    # 只保留水风光储4种电源
    SOURCE_MAPPING = {
        'wind': ('风电', '风电', '#00CC66'),
        'solar': ('光伏', '光伏', '#FFCC00'),
        'hydro': ('水电', '水电', '#4169E1'),
        'battery': ('储能', '储能', '#9966CC')
    }
    
    # 用于 plot_daily_pattern 的标签映射（使用不同的标签格式）
    SOURCE_MAPPING_DAILY = {
        'wind': ('风电', '风电出力', '#00CED1'),
        'solar': ('光伏', '光伏出力', '#32CD32'),
        'hydro': ('水电', '水电出力', '#4169E1'),
        'battery': ('储能', '储能出力', '#9966CC')
    }
    
    # 用于 plot_monthly_summary 的颜色映射
    SOURCE_MAPPING_MONTHLY = {
        'wind': ('风电', '风电', '#A23B72'),
        'solar': ('光伏', '光伏', '#F18F01'),
        'hydro': ('水电', '水电', '#2E86AB'),
        'battery': ('储能', '储能', '#9966CC')
    }
    
    def __init__(self, results: pd.DataFrame, curve_type: str = 'three_segment', 
                 dispatch_priority: Optional[List[str]] = None):
        """
        初始化可视化器
        
        参数:
        - results: 包含8760小时出力过程的DataFrame
        - curve_type: 曲线类型，'three_segment' 或 'five_segment'
        - dispatch_priority: 电源调度优先级列表，如 ['thermal', 'wind', 'solar']
                           优先级高的在前，优先级低的在后
        """
        self.results = results
        self.hours_per_year = len(results)
        self.curve_type = curve_type
        self.dispatch_priority = dispatch_priority or []
    
    def _get_source_order(self, mapping_dict: Dict) -> List[Tuple[str, str, str]]:
        """
        根据 dispatch_priority 生成电源顺序列表
        
        参数:
        - mapping_dict: 映射字典（SOURCE_MAPPING, SOURCE_MAPPING_DAILY, 或 SOURCE_MAPPING_MONTHLY）
        
        返回:
        - source_order: [(列名, 标签, 颜色), ...] 列表，按优先级顺序排列
        """
        if not self.dispatch_priority:
            # 如果没有设置优先级，使用默认顺序（只保留水风光储）
            default_priority = ['wind', 'solar', 'hydro', 'battery']
            source_order = []
            for source_key in default_priority:
                if source_key in mapping_dict:
                    source_order.append(mapping_dict[source_key])
            return source_order
        
        # 根据 dispatch_priority 生成顺序
        # 优先级高的在前（在堆叠图中显示在底层）
        source_order = []
        for source_key in self.dispatch_priority:
            if source_key in mapping_dict:
                source_order.append(mapping_dict[source_key])
        
        # 添加未在优先级列表中的其他电源（如果有）
        all_sources = set(mapping_dict.keys())
        priority_sources = set(self.dispatch_priority)
        remaining_sources = all_sources - priority_sources
        for source_key in sorted(remaining_sources):
            source_order.append(mapping_dict[source_key])
        
        return source_order
        
    def plot_stacked_power(self, 
                          start_hour: int = 0,
                          end_hour: Optional[int] = None,
                          save_path: Optional[str] = None,
                          figsize: Tuple[int, int] = (14, 8)):
        """
        绘制出力堆积图
        
        参数:
        - start_hour: 起始小时（0-8759）
        - end_hour: 结束小时（0-8759），None表示到8760
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        """
        if end_hour is None:
            end_hour = self.hours_per_year
        
        data = self.results.iloc[start_hour:end_hour].copy()
        
        fig, ax = plt.subplots(figsize=figsize)
        
        # 创建时间轴
        start_date = datetime(2024, 1, 1)
        hours = [start_date + timedelta(hours=i) for i in range(len(data))]
        
        # 绘制堆积面积图（支持8种电源）
        # 根据优先级动态生成电源顺序（优先级高的在底层）
        source_order = self._get_source_order(self.SOURCE_MAPPING)
        
        bottom = np.zeros(len(data))
        for col_name, label, color in source_order:
            if col_name in data.columns:
                values = data[col_name].values
                ax.fill_between(hours, bottom, bottom + values, 
                               label=label, color=color, alpha=0.8)
                bottom += values
        
        # 绘制通道出力线（如果有）
        if '通道出力(万kW)' in data.columns:
            ax.plot(hours, data['通道出力(万kW)'] * 10, 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        elif '通道需求(万kW)' in data.columns:
            ax.plot(hours, data['通道需求(万kW)'] * 10, 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        elif '总出力(万kW)' in data.columns:
            ax.plot(hours, data['总出力(万kW)'] * 10, 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        elif '总出力(MW)' in data.columns:
            ax.plot(hours, data['总出力(MW)'], 
                   label='通道', color='black', linewidth=1.5, linestyle='--')
        
        # 绘制弃电
        curtailment_has_data = False
        if '弃电(万kW)' in data.columns:
            curtailment = data['弃电(万kW)'].values * 10  # 转换为MW
            if np.any(curtailment > 1e-6):
                # 绘制弃电（在总出力之上）
                valid_curtailment = np.where(curtailment > 1e-6, curtailment, 0)
                ax.bar(hours, valid_curtailment, width=0.05, align='edge', bottom=bottom, 
                       label='弃电', color='magenta', alpha=0.6, zorder=5)
                curtailment_has_data = True
        elif '弃电(MW)' in data.columns:
            curtailment = data['弃电(MW)'].values
            if np.any(curtailment > 1e-6):
                valid_curtailment = np.where(curtailment > 1e-6, curtailment, 0)
                ax.bar(hours, valid_curtailment, width=0.05, align='edge', bottom=bottom, 
                       label='弃电', color='magenta', alpha=0.6, zorder=5)
                curtailment_has_data = True
        
        # 绘制风光预测出力（如果有）
        for source in ['风电', '光伏']:
            forecast_col = f'{source}预测出力(万kW)'
            if forecast_col in data.columns:
                forecast_values = data[forecast_col].values * 10  # 转换为MW
                ax.plot(hours, forecast_values, 
                       label=f'{source}预测出力', color='gray', linewidth=1.0, linestyle=':')
            forecast_col = f'{source}预测出力(MW)'
            if forecast_col in data.columns:
                forecast_values = data[forecast_col].values
                ax.plot(hours, forecast_values, 
                       label=f'{source}预测出力', color='gray', linewidth=1.0, linestyle=':')
        
        # 绘制储能充电（显示在横坐标轴下方，即负值区域）
        charge_bottom = np.zeros(len(data))  # 充电堆叠的底部（从0开始向下）
        
        # 储能充电
        if '储能充电(万kW)' in data.columns:
            battery_charge = data['储能充电(万kW)'].values * 10  # 转换为MW
            if np.any(battery_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.fill_between(hours, charge_bottom, charge_bottom - battery_charge,
                               label='储能充电', color='#0000FF', alpha=0.7, zorder=2)
                charge_bottom -= battery_charge
        elif '储能充电(MW)' in data.columns:
            battery_charge = data['储能充电(MW)'].values
            if np.any(battery_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.fill_between(hours, charge_bottom, charge_bottom - battery_charge,
                               label='储能充电', color='#0000FF', alpha=0.7, zorder=2)
                charge_bottom -= battery_charge
        elif '储能充电' in data.columns:
            battery_charge = data['储能充电'].values  # 直接使用数据中的单位（假设是MW）
            if np.any(battery_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.fill_between(hours, charge_bottom, charge_bottom - battery_charge,
                               label='储能充电', color='#0000FF', alpha=0.7, zorder=2)
                charge_bottom -= battery_charge
        
        # 计算y轴范围（需要考虑充电的负值）
        y_max = max(bottom) * 1.1 if len(bottom) > 0 else 1000
        y_min = 0
        if '储能充电(万kW)' in data.columns:
            charge_total = data['储能充电(万kW)'].values * 10  # 转换为MW
            if np.any(charge_total > 1e-6):
                y_min = -max(charge_total) * 1.15
        elif '储能充电(MW)' in data.columns:
            charge_total = data['储能充电(MW)'].values
            if np.any(charge_total > 1e-6):
                y_min = -max(charge_total) * 1.15
        elif '储能充电' in data.columns:
            charge_total = data['储能充电'].values  # 直接使用数据中的单位（假设是MW）
            if np.any(charge_total > 1e-6):
                y_min = -max(charge_total) * 1.15
        
        ax.set_ylim(y_min, y_max)
        
        ax.set_xlabel('时间', fontsize=12)
        ax.set_ylabel('出力 (MW)', fontsize=12)
        ax.set_title('多电源系统出力堆积图', fontsize=14, fontweight='bold')
        ax.legend(loc='upper right', fontsize=10)
        ax.grid(True, alpha=0.3)
        
        # 格式化x轴日期
        if end_hour - start_hour <= 168:  # 一周以内
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d %H:%M'))
            ax.xaxis.set_major_locator(mdates.HourLocator(interval=6))
        elif end_hour - start_hour <= 720:  # 一个月以内
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d'))
            ax.xaxis.set_major_locator(mdates.DayLocator(interval=1))
        else:
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
            ax.xaxis.set_major_locator(mdates.MonthLocator())
        
        plt.xticks(rotation=45)
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=200, bbox_inches='tight')  # 降低DPI以加快保存速度
            print(f"图形已保存至: {save_path}")
        
        plt.close()  # 关闭图形以释放内存，不显示
    
    def plot_daily_pattern(self, 
                          day: int = 0,
                          save_path: Optional[str] = None,
                          figsize: Tuple[int, int] = (14, 8),
                          season: Optional[str] = None):
        """
        绘制单日出力模式（柱状图形式：堆叠柱状图+发电计划线+弃电/失负荷柱状图）
        
        参数:
        - day: 第几天（0-364）
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        - season: 季节名称（如"春季"、"夏季"等），用于标题
        """
        # 清除matplotlib缓存，确保图片更新
        plt.close('all')
        
        start_hour = day * 24
        end_hour = start_hour + 24
        
        data = self.results.iloc[start_hour:end_hour].copy()
        
        fig, ax = plt.subplots(figsize=figsize)
        
        # 时间轴：0-24小时（柱状图的x坐标，使用柱状图的左边缘）
        # 修正：0~1之间的柱状对应小时1点的值，即横坐标向右移动一个单位
        hours = np.arange(0, 24)  # [0, 1, 2, ..., 23]，对应小时1-24
        
        # 根据优先级动态获取各电源出力（优先级高的在底层）
        source_order = self._get_source_order(self.SOURCE_MAPPING_DAILY)
        
        # 排除弃电和失负荷相关的列，避免被当作电源绘制
        excluded_columns = {'弃电(万kW)', '总弃电(万kW)', '失负荷(万kW)', 
                           '风电弃电(万kW)', '光伏弃电(万kW)', '水电弃电(万kW)',
                           '弃电(MW)', '总弃电(MW)', '失负荷(MW)',
                           '风电弃电(MW)', '光伏弃电(MW)', '水电弃电(MW)',
                           '总出力(万kW)', '通道需求(万kW)', '通道出力(万kW)', '通道容量上限(万kW)',
                           '总出力(MW)', '通道需求(MW)', '通道出力(MW)', '通道容量上限(MW)',
                           '水电上网(万kW)', '风电上网(万kW)', '光伏上网(万kW)',
                           '水电上网(MW)', '风电上网(MW)', '光伏上网(MW)'}
        
        source_data = {}
        for col_name, label, color in source_order:
            if col_name in data.columns and col_name not in excluded_columns:
                source_data[label] = {
                    'values': data[col_name].values,  # 直接使用MW单位
                    'color': color
                }
        
        # 获取总出力（处理万kW和MW两种单位）
        if '总出力(万kW)' in data.columns:
            total = data['总出力(万kW)'].values * 10  # 转换为MW
        elif '总出力(MW)' in data.columns:
            total = data['总出力(MW)'].values  # 直接使用MW单位
        else:
            total = np.zeros(24)
        
        # 检查是否有通道出力数据（发电计划）
        # 优先使用通道需求，如果没有则使用通道出力
        channel = None
        if '通道需求(万kW)' in data.columns:
            channel = data['通道需求(万kW)'].values * 10  # 转换为MW
        elif '通道需求(MW)' in data.columns:
            channel = data['通道需求(MW)'].values  # 直接使用MW单位
        elif '通道出力(万kW)' in data.columns:
            channel = data['通道出力(万kW)'].values * 10  # 转换为MW
        elif '通道出力(MW)' in data.columns:
            channel = data['通道出力(MW)'].values  # 直接使用MW单位
        
        # 根据用户规定重新计算弃电和失负荷：
        # 若系统总出力 > 通道对应出力，超出部分 = 弃电
        # 若系统总出力 < 通道对应出力，不足部分 = 失负荷
        # 注意：弃电和失负荷是互斥的，不会同时出现
        # 强制处理：确保每个时刻只有弃电或失负荷，不会同时出现
        if channel is not None:
            # 计算差值（已经是万kW）
            diff = total - channel
            
            # 强制处理：每个时刻只能有弃电或失负荷，不能同时存在
            # 如果总出力 > 通道出力，则为弃电；否则为失负荷
            curtailment = np.where(diff > 0, diff, 0)  # 只保留正值（弃电，单位：万kW）
            load_loss_values = np.where(diff < 0, -diff, 0)  # 只保留负值的绝对值（失负荷，单位：万kW）
            
            # 确保数值精度：将小于阈值的值设为0
            curtailment = np.where(curtailment < 1e-6, 0, curtailment)
            load_loss_values = np.where(load_loss_values < 1e-6, 0, load_loss_values)
            
            # 最终验证：确保弃电和失负荷不会同时出现（理论上不应该发生，但强制检查）
            conflict_mask = (curtailment > 1e-6) & (load_loss_values > 1e-6)
            if np.any(conflict_mask):
                print(f"警告：检测到弃电和失负荷同时出现（{np.sum(conflict_mask)}个时刻），强制处理为弃电优先")
                # 强制处理：如果同时出现，优先保留弃电，清除失负荷
                load_loss_values = np.where(conflict_mask, 0, load_loss_values)
        else:
            curtailment = None
            load_loss_values = None
        
        # 绘制堆叠柱状图（按顺序堆叠）
        # 重要：如果总出力超过通道线，需要限制堆叠高度，避免超出部分显示为电源颜色
        # width=1.0 表示柱状图宽度为1小时，align='edge' 表示从x坐标开始（无空白）
        bottom = np.zeros(24)
        zorder = 1
        
        # 如果有通道线，计算每个时刻的限制高度（不超过通道线）
        if channel is not None:
            # 计算每个时刻各电源的累积高度，但不超过通道线
            cumulative_bottom = np.zeros(24)
            for label, info in source_data.items():
                values = info['values']
                color = info['color']
                # 计算这个电源应该绘制的高度
                # 如果累积高度已经达到或超过通道线，则不再绘制
                remaining_space = channel - cumulative_bottom
                # 只绘制不超过剩余空间的部分
                draw_values = np.minimum(values, np.maximum(0, remaining_space))
                
                if np.any(draw_values > 1e-6):  # 只绘制有值的部分
                    ax.bar(hours, draw_values, width=1.0, align='edge', bottom=cumulative_bottom,
                           label=label, color=color, alpha=0.8, edgecolor='none', zorder=zorder)
                
                cumulative_bottom += values  # 累积实际出力（用于计算弃电）
                zorder += 1
        else:
            # 没有通道线时，正常绘制所有电源
            for label, info in source_data.items():
                values = info['values']
                color = info['color']
                ax.bar(hours, values, width=1.0, align='edge', bottom=bottom,
                       label=label, color=color, alpha=0.8, edgecolor='none', zorder=zorder)
                bottom += values
                zorder += 1
        
        # 绘制发电计划线（通道线，黑色粗线）
        if channel is not None:
            # 根据curve_type决定是否显示为阶梯函数
            if self.curve_type in ['three_segment', 'five_segment']:
                # 对于阶梯函数，需要正确显示转折点
                # 小时i的值应该显示在时间段[i, i+1)内
                # 使用steps-post：在每个数据点之后保持水平，直到下一个数据点
                extended_hours = []
                extended_channel = []
                
                # 第一个点：小时1的开始（x=0，对应0~1之间的柱状）
                extended_hours.append(0.0)
                extended_channel.append(channel[0])
                
                for i in range(24):
                    # 添加当前小时的结束点（下一个小时的开始点）
                    # 如果下一个小时的值不同，需要在转折点处添加两个点
                    if i < 23 and abs(channel[i+1] - channel[i]) > 0.01:
                        # 有转折：先保持当前值到转折点，然后跳到新值
                        extended_hours.append(i + 1.0)  # 下一个小时的开始
                        extended_channel.append(channel[i])  # 保持当前值到转折点
                        extended_hours.append(i + 1.0)  # 下一个小时的开始（相同位置）
                        extended_channel.append(channel[i+1])  # 跳到新值
                    else:
                        # 无转折：直接添加下一个点
                        extended_hours.append(i + 1.0)  # 下一个小时的开始
                        extended_channel.append(channel[i])  # 保持当前值
                
                # 最后一个点：小时24的结束（x=24，对应24~25之间的柱状）
                extended_hours.append(24.0)
                extended_channel.append(channel[23])
                
                # 绘制通道线：使用steps-post绘制成阶梯状
                ax.plot(extended_hours, extended_channel, 
                       label='通道', 
                       color='black',  # 黑色
                       linewidth=3.0,  # 粗线
                       linestyle='-',
                       zorder=10,
                       drawstyle='steps-post')  # 使用steps-post绘制成梯形
            else:
                # 默认平滑线：需要调整x坐标以匹配新的hours范围
                # 对于平滑线，使用柱状图的中心位置
                plot_hours = hours + 0.5  # 柱状图中心位置 [0.5, 1.5, 2.5, ..., 23.5]
                ax.plot(plot_hours, channel, 
                       label='通道', 
                       color='black',  # 黑色
                       linewidth=3.0,  # 粗线
                       linestyle='-',
                       zorder=10)
        
        # 绘制风光预测出力（如果有）
        forecast_plotted = {}
        for source in ['风电', '光伏']:
            forecast_col = f'{source}预测出力(万kW)'
            if forecast_col in data.columns:
                forecast_values = data[forecast_col].values * 10  # 转换为MW
                if np.any(forecast_values > 1e-6):
                    # 使用柱状图中心位置绘制预测出力线
                    plot_hours = hours + 0.5  # [0.5, 1.5, 2.5, ..., 23.5]
                    ax.plot(plot_hours, forecast_values, 
                           label=f'{source}预测出力', color='gray', linewidth=1.5, linestyle=':', zorder=8)
                    forecast_plotted[source] = True
            forecast_col = f'{source}预测出力(MW)'
            if forecast_col in data.columns:
                forecast_values = data[forecast_col].values
                if np.any(forecast_values > 1e-6):
                    plot_hours = hours + 0.5  # [0.5, 1.5, 2.5, ..., 23.5]
                    ax.plot(plot_hours, forecast_values, 
                           label=f'{source}预测出力', color='gray', linewidth=1.5, linestyle=':', zorder=8)
                    forecast_plotted[source] = True
        
        # 绘制弃电和失负荷柱状图（强制处理，确保不会同时出现）
        # 根据用户规定：
        # - 若系统总出力 > 通道对应出力，超出部分 = 弃电（绘制在通道线之上，使用洋红色）
        # - 若系统总出力 < 通道对应出力，不足部分 = 失负荷（绘制在总出力之上、通道线之下，使用浅红色）
        curtailment_has_data = False
        load_loss_has_data = False
        
        if channel is not None and curtailment is not None and load_loss_values is not None:
            # 强制过滤：确保弃电只在总出力 > 通道出力的时刻绘制
            curtailment_mask = (total > channel) & (curtailment > 1e-6)
            # 强制过滤：确保失负荷只在总出力 < 通道出力的时刻绘制
            load_loss_mask = (total < channel) & (load_loss_values > 1e-6)
            
            # 绘制弃电（在通道线之上，使用洋红色magenta）
            if np.any(curtailment_mask):
                valid_curtailment = np.where(curtailment_mask, curtailment, 0)
                # 柱状图的底部是通道线，高度是总弃电量
                ax.bar(hours, valid_curtailment, width=1.0, align='edge', bottom=channel,
                       label='弃电', color='magenta', alpha=0.6, edgecolor='none', zorder=5)
                curtailment_has_data = True
            
            # 绘制失负荷（在总出力之上、通道线之下，使用浅红色lightcoral）
            if np.any(load_loss_mask):
                valid_load_loss = np.where(load_loss_mask, load_loss_values, 0)
                # 柱状图的底部是总出力，高度是失负荷量
                # 失负荷应该从总出力延伸到通道线
                ax.bar(hours, valid_load_loss, width=1.0, align='edge', bottom=total,
                       label='失负荷', color='lightcoral', alpha=0.7, edgecolor='none', zorder=4)
                load_loss_has_data = True
        
        # 绘制储能充电（显示在横坐标轴下方，即负值区域）
        charge_bottom = np.zeros(24)  # 充电堆叠的底部（从0开始向下）
        
        # 储能充电
        if '储能充电(万kW)' in data.columns:
            battery_charge = data['储能充电(万kW)'].values * 10  # 转换为MW
            if np.any(battery_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.bar(hours, -battery_charge, width=1.0, align='edge', bottom=charge_bottom,
                       label='储能充电', color='#0000FF', alpha=0.7, edgecolor='none', zorder=2)
                charge_bottom -= battery_charge
        elif '储能充电(MW)' in data.columns:
            battery_charge = data['储能充电(MW)'].values  # 直接使用MW单位
            if np.any(battery_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.bar(hours, -battery_charge, width=1.0, align='edge', bottom=charge_bottom,
                       label='储能充电', color='#0000FF', alpha=0.7, edgecolor='none', zorder=2)
                charge_bottom -= battery_charge
        elif '储能充电' in data.columns:
            battery_charge = data['储能充电'].values  # 直接使用数据中的单位（假设是MW）
            if np.any(battery_charge > 1e-6):
                # 绘制为负值（在横坐标轴下方）
                ax.bar(hours, -battery_charge, width=1.0, align='edge', bottom=charge_bottom,
                       label='储能充电', color='#0000FF', alpha=0.7, edgecolor='none', zorder=2)
                charge_bottom -= battery_charge
        
        # 设置坐标轴标签
        ax.set_xlabel('时间 (h)', fontsize=12, fontweight='bold')
        ax.set_ylabel('出力 (MW)', fontsize=12, fontweight='bold')
        
        # 设置标题
        if season:
            title = f'{season}典型日时序生产模拟'
        else:
            # 根据月份判断季节
            month = (day // 30) + 1
            if month in [3, 4, 5]:
                season_name = '春季'
            elif month in [6, 7, 8]:
                season_name = '夏季'
            elif month in [9, 10, 11]:
                season_name = '秋季'
            else:
                season_name = '冬季'
            title = f'{season_name}典型日时序生产模拟'
        
        ax.set_title(title, fontsize=14, fontweight='bold', pad=15)
        
        # 设置x轴刻度（1-25小时，匹配示例图的显示）
        # 修正：将横坐标轴向右移动半个单位，使刻度标签位于柱状图中心
        # 刻度位置：0.5, 1.5, 2.5, ..., 24.5（对应柱状图的中心位置）
        # 刻度标签：1, 2, 3, ..., 25（对应小时1-25）
        ax.set_xticks(np.arange(0.5, 25.5))  # [0.5, 1.5, 2.5, ..., 24.5]
        ax.set_xticklabels(np.arange(1, 26))  # 标签显示为 [1, 2, 3, ..., 25]
        ax.set_xlim(-0.5, 24.5)  # 扩展到24.5，确保最后一个柱状图完整显示
        ax.tick_params(axis='x', labelsize=10)
        ax.tick_params(axis='y', labelsize=10)
        
        # 设置y轴范围（根据数据自动调整，需要考虑充电的负值）
        all_values = list(total)
        if channel is not None:
            all_values.extend(channel)
        y_max = max(all_values) * 1.15
        
        # 计算充电的最大负值
        y_min = 0
        if '储能充电(万kW)' in data.columns:
            battery_charge = data['储能充电(万kW)'].values * 10  # 转换为MW
            if np.any(battery_charge > 1e-6):
                y_min = -max(battery_charge) * 1.15
        elif '储能充电(MW)' in data.columns:
            battery_charge = data['储能充电(MW)'].values  # 直接使用MW单位
            if np.any(battery_charge > 1e-6):
                y_min = -max(battery_charge) * 1.15
        
        ax.set_ylim(y_min, y_max)
        
        # 添加图例（位置在顶部，匹配示例图）
        handles, labels = ax.get_legend_handles_labels()
        # 去重（保持顺序）
        seen = set()
        unique_handles = []
        unique_labels = []
        for h, l in zip(handles, labels):
            if l not in seen:
                seen.add(l)
                unique_handles.append(h)
                unique_labels.append(l)
        
        # 确保弃电和失负荷的图例项存在（如果绘制了但图例缺失，添加占位符）
        from matplotlib.patches import Rectangle
        if '弃电' not in unique_labels and curtailment_has_data:
            # 如果弃电有数据但图例缺失，添加占位符
            # 统一使用洋红色（magenta）
            placeholder = Rectangle((0, 0), 1, 1, facecolor='magenta', alpha=0.6, edgecolor='none')
            unique_handles.append(placeholder)
            unique_labels.append('弃电')
        
        if '失负荷' not in unique_labels and load_loss_has_data:
            # 如果失负荷有数据但图例缺失，添加占位符
            # 使用明确的浅红色（lightcoral）而不是pink，避免与紫色混淆
            placeholder = Rectangle((0, 0), 1, 1, facecolor='lightcoral', alpha=0.7, edgecolor='none')
            unique_handles.append(placeholder)
            unique_labels.append('失负荷')
        
        # 重新排序：按照优先级顺序排列电源，然后是通道、弃电、失负荷
        # 根据 dispatch_priority 生成电源标签的优先顺序
        if self.dispatch_priority:
            source_labels_order = []
            for source_key in self.dispatch_priority:
                if source_key in self.SOURCE_MAPPING_DAILY:
                    _, label, _ = self.SOURCE_MAPPING_DAILY[source_key]
                    source_labels_order.append(label)
            # 添加未在优先级列表中的其他电源
            for source_key in self.SOURCE_MAPPING_DAILY:
                if source_key not in self.dispatch_priority:
                    _, label, _ = self.SOURCE_MAPPING_DAILY[source_key]
                    if label not in source_labels_order:
                        source_labels_order.append(label)
        else:
            # 默认顺序
            source_labels_order = ['光伏出力', '风电出力', '水电出力', '储能出力']
        
        # 构建完整的优先顺序：电源（按优先级）-> 通道 -> 风光预测出力 -> 弃电 -> 失负荷 -> 充电项
        preferred_order = source_labels_order + ['通道', '风电预测出力', '光伏预测出力', '弃电', '失负荷', '储能充电']
        ordered_handles = []
        ordered_labels = []
        for label in preferred_order:
            if label in unique_labels:
                idx = unique_labels.index(label)
                ordered_handles.append(unique_handles[idx])
                ordered_labels.append(unique_labels[idx])
        # 添加剩余的
        for h, l in zip(unique_handles, unique_labels):
            if l not in ordered_labels:
                ordered_handles.append(h)
                ordered_labels.append(l)
        
        # 将图例放在顶部
        if ordered_labels:  # 只有当有序标签列表非空时才创建图例
            ncol = min(len(ordered_labels), 8)  # 限制最大列数为8，避免图例过于分散
            legend = ax.legend(ordered_handles, ordered_labels, 
                              loc='upper center',
                              bbox_to_anchor=(0.5, 1.02),
                              ncol=ncol,
                              fontsize=9,
                              framealpha=0.9,
                              edgecolor='gray',
                              facecolor='white',
                              frameon=True,
                              columnspacing=1.0,
                              handlelength=1.5)
            legend.get_frame().set_linewidth(0.8)
        
        # 添加网格
        ax.grid(True, alpha=0.3, linestyle='--', linewidth=0.5, color='gray', axis='both')
        ax.set_axisbelow(True)
        
        # 设置坐标轴样式
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        ax.spines['left'].set_color('gray')
        ax.spines['left'].set_linewidth(0.8)
        ax.spines['bottom'].set_color('gray')
        ax.spines['bottom'].set_linewidth(0.8)
        
        plt.tight_layout()
        
        if save_path:
            # 确保保存前清除缓存并强制刷新
            plt.savefig(save_path, dpi=300, bbox_inches='tight', facecolor='white')
            print(f"图形已保存至: {save_path}")
        
        # 强制刷新显示
        plt.draw()
        plt.pause(0.1)  # 短暂暂停以确保显示更新
        plt.show(block=False)  # 非阻塞显示，确保图片更新
    
    def plot_monthly_summary(self, 
                            save_path: Optional[str] = None,
                            figsize: Tuple[int, int] = (14, 8)):
        """
        绘制月度发电量汇总
        
        参数:
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        """
        # 计算每月发电量
        days_in_month = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        
        # 动态获取所有电源的列名（根据优先级顺序）
        source_columns = []
        source_names = []
        source_colors = []
        source_order = self._get_source_order(self.SOURCE_MAPPING_MONTHLY)
        
        for col_name, name, color in source_order:
            if col_name in self.results.columns:
                source_columns.append(col_name)
                source_names.append(name)
                source_colors.append(color)
        
        # 计算每月各电源发电量
        monthly_data = {name: [] for name in source_names}
        monthly_total = []
        
        hour_idx = 0
        for days in days_in_month:
            month_hours = days * 24
            month_data = self.results.iloc[hour_idx:hour_idx + month_hours]
            for col_name, name in zip(source_columns, source_names):
                monthly_data[name].append(month_data[col_name].sum())
            # 计算月度总出力，优先使用已有的总出力列，否则从各电源出力总和计算
            if '总出力(MW)' in month_data.columns:
                monthly_total.append(month_data['总出力(MW)'].sum())
            else:
                # 从各电源出力总和计算总出力
                total_output = 0.0
                for col_name in source_columns:
                    if col_name in month_data.columns:
                        total_output += month_data[col_name].sum()
                monthly_total.append(total_output)
            hour_idx += month_hours
        
        months = ['1月', '2月', '3月', '4月', '5月', '6月',
                 '7月', '8月', '9月', '10月', '11月', '12月']
        
        fig, ax = plt.subplots(figsize=figsize)
        
        x = np.arange(len(months))
        width = 0.6
        
        # 绘制堆积柱状图
        bottom = np.zeros(len(months))
        for name, color in zip(source_names, source_colors):
            values = np.array(monthly_data[name])
            ax.bar(x, values, width, bottom=bottom, label=name, color=color, alpha=0.8)
            bottom += values
        
        ax.set_xlabel('月份', fontsize=12)
        ax.set_ylabel('发电量 (MWh)', fontsize=12)
        ax.set_title('月度发电量汇总', fontsize=14, fontweight='bold')
        ax.set_xticks(x)
        ax.set_xticklabels(months)
        ax.legend(loc='upper left', fontsize=10)
        ax.grid(True, alpha=0.3, axis='y')
        
        # 添加数值标签
        for i, t in enumerate(monthly_total):
            ax.text(i, t, f'{t:.1f} MWh', 
                   ha='center', va='bottom', fontsize=8)
        
        plt.tight_layout()
        
        if save_path:
            plt.savefig(save_path, dpi=200, bbox_inches='tight')  # 降低DPI以加快保存速度
            print(f"图形已保存至: {save_path}")
        
        plt.close()  # 关闭图形以释放内存，不显示
    
    def find_day_with_curtailment_or_load_loss(self, 
                                               min_curtailment: float = 0.1,
                                               min_load_loss: float = 0.1) -> Optional[Dict]:
        """
        找出有弃电或失负荷的一天（向量化优化）
        
        参数:
        - min_curtailment: 最小弃电量阈值 (万kWH)
        - min_load_loss: 最小失负荷阈值 (万kWH)
        
        返回:
        - 包含天数和统计信息的字典，如果没有找到则返回None
        """
        if '弃电(万kW)' not in self.results.columns or '失负荷(万kW)' not in self.results.columns:
            return None
        
        hours_per_day = 24
        n_hours = len(self.results)
        n_days = n_hours // hours_per_day
        
        # 向量化计算每日的弃电和失负荷
        curtailment = self.results['弃电(万kW)'].values
        load_loss = self.results['失负荷(万kW)'].values
        
        # 重塑为 (n_days, 24) 并求和
        curtailment_reshaped = curtailment[:n_days * hours_per_day].reshape(n_days, hours_per_day)
        load_loss_reshaped = load_loss[:n_days * hours_per_day].reshape(n_days, hours_per_day)
        
        daily_curtailment = np.sum(curtailment_reshaped, axis=1)
        daily_load_loss = np.sum(load_loss_reshaped, axis=1)
        
        # 找到满足条件的天
        valid_mask = (daily_curtailment >= min_curtailment) | (daily_load_loss >= min_load_loss)
        
        if np.any(valid_mask):
            # 优先选择弃电或失负荷最大的天
            scores = daily_curtailment + daily_load_loss
            scores[~valid_mask] = -1
            best_day_idx = np.argmax(scores)
        else:
            # 如果没找到，返回弃电或失负荷最大的那一天
            scores = daily_curtailment + daily_load_loss
            best_day_idx = np.argmax(scores)
        
        best_day = {
            'day': best_day_idx,
            'day_number': best_day_idx + 1,
            'curtailment': daily_curtailment[best_day_idx],
            'load_loss': daily_load_loss[best_day_idx],
            'start_hour': best_day_idx * hours_per_day,
            'end_hour': (best_day_idx + 1) * hours_per_day
        }
        
        return best_day
    
    def plot_day_with_issues(self, 
                             min_curtailment: float = 0.1,
                             min_load_loss: float = 0.1,
                             save_path: Optional[str] = None,
                             figsize: Tuple[int, int] = (14, 8)):
        """
        绘制有弃电或失负荷的一天
        
        参数:
        - min_curtailment: 最小弃电量阈值 (万kWH)
        - min_load_loss: 最小失负荷阈值 (万kWH)
        - save_path: 保存路径（可选）
        - figsize: 图形大小
        """
        # 检查是否有弃电或失负荷列
        if '弃电(万kW)' not in self.results.columns or '失负荷(万kW)' not in self.results.columns:
            print("警告: 结果数据中没有弃电或失负荷列，将绘制第一天")
            day_info = {'day': 0, 'day_number': 1}
        else:
            day_info = self.find_day_with_curtailment_or_load_loss(min_curtailment, min_load_loss)
            
            if day_info is None:
                print("未找到有弃电或失负荷的天，将绘制弃电或失负荷最大的一天")
                day_info = self.find_day_with_curtailment_or_load_loss(0, 0)
            
            if day_info is None:
                print("未找到有弃电或失负荷的天，将绘制第一天")
                day_info = {'day': 0, 'day_number': 1}
        
        # 根据月份判断季节
        month = (day_info['day'] // 30) + 1
        if month in [3, 4, 5]:
            season_name = '春季'
        elif month in [6, 7, 8]:
            season_name = '夏季'
        elif month in [9, 10, 11]:
            season_name = '秋季'
        else:
            season_name = '冬季'
        
        print(f"\n绘制第 {day_info['day_number']} 天（{season_name}）的出力模式...")
        self.plot_daily_pattern(day=day_info['day'], 
                               save_path=save_path,
                               figsize=figsize,
                               season=season_name)
    
    def plot_all_seasons(self, 
                         save_dir: Optional[str] = None,
                         figsize: Tuple[int, int] = (28, 20)):
        """
        绘制四个季节的连续7天时序生产模拟图，组合成一张大图，并生成单个季节的图表
        
        参数:
        - save_dir: 保存目录（可选），如果提供，将保存组合图表和单个季节图表
        - figsize: 图形大小
        """
        # 定义四个季节的月份范围（8760小时，365天）
        # 春季：3-5月（3月1日-5月31日）
        # 夏季：6-8月（6月1日-8月31日）
        # 秋季：9-11月（9月1日-11月30日）
        # 冬季：12-2月（12月1日-2月28日）
        
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]  # 每月天数（365天）
        
        # 计算每个季节的起始天数和天数
        seasons_info = {
            '春季': {
                'months': [3, 4, 5],  # 3-5月
                'start_day': sum(monthly_days[:2]),  # 1-2月的天数
                'days': sum(monthly_days[2:5])  # 3-5月的天数
            },
            '夏季': {
                'months': [6, 7, 8],  # 6-8月
                'start_day': sum(monthly_days[:5]),  # 1-5月的天数
                'days': sum(monthly_days[5:8])  # 6-8月的天数
            },
            '秋季': {
                'months': [9, 10, 11],  # 9-11月
                'start_day': sum(monthly_days[:8]),  # 1-8月的天数
                'days': sum(monthly_days[8:11])  # 9-11月的天数
            },
            '冬季': {
                'months': [12, 1, 2],  # 12-2月
                'start_day': sum(monthly_days[:11]),  # 1-11月的天数
                'days': sum([monthly_days[11], monthly_days[0], monthly_days[1]])  # 12月+1月+2月的天数
            }
        }
        
        # 为每个季节选择连续7天（选择季节中间的7天）
        season_date_ranges = {}
        for season_name, info in seasons_info.items():
            # 选择季节中间的7天
            mid_season_day = info['start_day'] + info['days'] // 2
            # 确保选择的7天不超出季节范围
            start_day = max(info['start_day'], mid_season_day - 3)
            end_day = min(info['start_day'] + info['days'] - 1, start_day + 6)
            
            # 确保不超过总天数（365天，索引0-364）
            if end_day >= 365:
                end_day = 364
                start_day = end_day - 6
            
            season_date_ranges[season_name] = (start_day, end_day)
            print(f"{season_name}连续7天：第{start_day + 1}-{end_day + 1}天（{info['months']}月）")
        
        # 创建2x2的子图布局
        fig, axes = plt.subplots(2, 2, figsize=figsize)
        axes = axes.flatten()
        
        # 绘制每个季节的连续7天图表
        for i, (season_name, (start_day, end_day)) in enumerate(season_date_ranges.items()):
            print(f"\n正在绘制{season_name}连续7天时序生产模拟图...")
            
            # 计算对应的小时范围
            start_hour = start_day * 24
            end_hour = (end_day + 1) * 24
            
            # 获取数据
            data = self.results.iloc[start_hour:end_hour].copy()
            
            # 创建时间轴
            start_date = datetime(2024, 1, 1) + timedelta(days=start_day)
            hours = [start_date + timedelta(hours=i) for i in range(len(data))]
            
            # 绘制堆积面积图
            ax = axes[i]
            
            # 获取电源顺序
            source_order = self._get_source_order(self.SOURCE_MAPPING)
            
            bottom = np.zeros(len(data))
            for col_name, label, color in source_order:
                if col_name in data.columns:
                    values = data[col_name].values
                    # 转换为MW单位
                    if col_name.endswith('(万kW)'):
                        values = values * 10
                    ax.fill_between(hours, bottom, bottom + values, 
                                   label=label, color=color, alpha=0.8)
                    bottom += values
            
            # 绘制通道出力线
            if '通道出力(万kW)' in data.columns:
                channel_values = data['通道出力(万kW)'].values * 10  # 转换为MW
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            elif '通道需求(万kW)' in data.columns:
                channel_values = data['通道需求(万kW)'].values * 10  # 转换为MW
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            elif '通道出力(MW)' in data.columns:
                channel_values = data['通道出力(MW)'].values
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            elif '通道需求(MW)' in data.columns:
                channel_values = data['通道需求(MW)'].values
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            
            # 添加纵轴标签，统一使用MW单位
            ax.set_ylabel('出力 (MW)', fontsize=12)
            
            # 绘制弃电
            if '弃电(万kW)' in data.columns:
                curtailment = data['弃电(万kW)'].values * 10  # 转换为MW
                if np.any(curtailment > 1e-6):
                    # 绘制弃电（在总出力之上）
                    valid_curtailment = np.where(curtailment > 1e-6, curtailment, 0)
                    ax.bar(hours, valid_curtailment, width=0.05, align='edge', bottom=bottom, 
                           label='弃电', color='magenta', alpha=0.6, zorder=5)
            
            # 绘制风光预测出力（如果有）
            for source in ['风电', '光伏']:
                forecast_col = f'{source}预测出力(万kW)'
                if forecast_col in data.columns:
                    forecast_values = data[forecast_col].values * 10  # 转换为MW
                    ax.plot(hours, forecast_values, 
                           label=f'{source}预测出力', color='gray', linewidth=1.0, linestyle=':')
            
            # 设置图表属性
            ax.set_title(f'{season_name}连续7天时序生产模拟', fontsize=16, fontweight='bold')
            ax.set_xlabel('时间', fontsize=14)
            ax.set_ylabel('出力 (MW)', fontsize=14)
            ax.legend(loc='upper right', fontsize=12)
            ax.grid(True, alpha=0.3)
            
            # 格式化x轴日期
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d %H:%M'))
            ax.xaxis.set_major_locator(mdates.HourLocator(interval=12))
            plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')
        
        # 调整子图间距
        plt.tight_layout(pad=3.0)
        
        # 保存组合图表
        if save_dir:
            import os
            os.makedirs(save_dir, exist_ok=True)
            save_path = os.path.join(save_dir, '四季连续7天组合时序生产模拟.png')
            plt.savefig(save_path, dpi=200, bbox_inches='tight')
            print(f"组合图表已保存至: {save_path}")
        
        plt.close()  # 关闭图形以释放内存
        
        # 为每个季节单独生成图表
        for season_name, (start_day, end_day) in season_date_ranges.items():
            print(f"\n正在生成{season_name}单独连续7天图表...")
            
            # 计算对应的小时范围
            start_hour = start_day * 24
            end_hour = (end_day + 1) * 24
            
            # 获取数据
            data = self.results.iloc[start_hour:end_hour].copy()
            
            # 创建时间轴
            start_date = datetime(2024, 1, 1) + timedelta(days=start_day)
            hours = [start_date + timedelta(hours=i) for i in range(len(data))]
            
            # 创建单独的图
            fig, ax = plt.subplots(figsize=(14, 8))
            
            # 获取电源顺序
            source_order = self._get_source_order(self.SOURCE_MAPPING)
            
            bottom = np.zeros(len(data))
            for col_name, label, color in source_order:
                if col_name in data.columns:
                    values = data[col_name].values
                    # 转换为MW单位
                    if col_name.endswith('(万kW)'):
                        values = values * 10
                    ax.fill_between(hours, bottom, bottom + values, 
                                   label=label, color=color, alpha=0.8)
                    bottom += values
            
            # 绘制通道出力线
            if '通道出力(万kW)' in data.columns:
                channel_values = data['通道出力(万kW)'].values * 10  # 转换为MW
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            elif '通道需求(万kW)' in data.columns:
                channel_values = data['通道需求(万kW)'].values * 10  # 转换为MW
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            elif '通道出力(MW)' in data.columns:
                channel_values = data['通道出力(MW)'].values
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            elif '通道需求(MW)' in data.columns:
                channel_values = data['通道需求(MW)'].values
                ax.plot(hours, channel_values, 
                       label='通道需求', color='black', linewidth=1.5, linestyle='--')
            
            # 绘制弃电
            if '弃电(万kW)' in data.columns:
                curtailment = data['弃电(万kW)'].values * 10  # 转换为MW
                if np.any(curtailment > 1e-6):
                    # 绘制弃电（在总出力之上）
                    valid_curtailment = np.where(curtailment > 1e-6, curtailment, 0)
                    ax.bar(hours, valid_curtailment, width=0.05, align='edge', bottom=bottom, 
                           label='弃电', color='magenta', alpha=0.6, zorder=5)
            
            # 绘制风光预测出力（如果有）
            for source in ['风电', '光伏']:
                forecast_col = f'{source}预测出力(万kW)'
                if forecast_col in data.columns:
                    forecast_values = data[forecast_col].values * 10  # 转换为MW
                    ax.plot(hours, forecast_values, 
                           label=f'{source}预测出力', color='gray', linewidth=1.0, linestyle=':')
            
            # 设置图表属性
            ax.set_title(f'{season_name}连续7天时序生产模拟', fontsize=16, fontweight='bold')
            ax.set_xlabel('时间', fontsize=14)
            ax.set_ylabel('出力 (MW)', fontsize=14)
            ax.legend(loc='upper right', fontsize=12)
            ax.grid(True, alpha=0.3)
            
            # 格式化x轴日期
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d %H:%M'))
            ax.xaxis.set_major_locator(mdates.HourLocator(interval=12))
            plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right')
            
            plt.tight_layout()
            
            # 保存单个季节图表
            if save_dir:
                save_path = os.path.join(save_dir, f'{season_name}典型日时序生产模拟.png')
                plt.savefig(save_path, dpi=200, bbox_inches='tight')
                print(f"{season_name}图表已保存至: {save_path}")
            
            plt.close()  # 关闭图形以释放内存
        
        print(f"\n✅ 四个季节的典型日图表已全部生成！")
        if save_dir:
            print(f"   保存目录: {save_dir}")
    
    def export_results(self, file_path: str):
        """
        导出结果到Excel文件
        
        参数:
        - file_path: 输出文件路径
        """
        self.results.to_excel(file_path, index=False, engine='openpyxl')
        print(f"结果已导出至: {file_path}")

