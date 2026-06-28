"""
从每日理论发电量和三段线曲线生成每小时出力曲线工具

功能：
1. 读取各季节的每日理论发电量（万kWH/天）
2. 读取三段线曲线（各季节的24小时输电曲线）
3. 将每日理论发电量转换为24小时出力曲线（万kW）
4. 考虑电源开启/关闭状态
"""

import numpy as np
import pandas as pd
from typing import Dict, Optional, Tuple, List
import os
from pathlib import Path
try:
    from .段转换模块 import SegmentConverterModule
    from .峰值检测模块 import PeakDetectorModule
except ImportError:
    from 段转换模块 import SegmentConverterModule
    from 峰值检测模块 import PeakDetectorModule


class DailyToHourlyCurve:
    """从每日理论发电量生成每小时出力曲线的工具类"""
    
    @staticmethod
    def load_seasonal_daily_generation(
        file_path: str
    ) -> Dict[str, Dict[str, float]]:
        """
        从第二步处理结果中加载各季节的每日理论发电量
        
        参数:
        - file_path: 第二步处理结果Excel文件路径（季节发电量统计.xlsx）
        
        返回:
        - 字典，格式为：
          {
              'summer': {
                  'hydro': float,  # 万kWH/天
                  'wind': float,
                  'solar': float,
                  'thermal': float,
                  'total': float
              },
              'winter': {...}
          }
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        df = pd.read_excel(file_path, sheet_name='季节发电量')
        
        result = {}
        
        # 查找各季节行
        for _, row in df.iterrows():
            season_name = str(row.get('季节', '')).strip().lower()
            season_key = None
            
            if '春季' in str(row.get('季节', '')) or 'spring' in season_name:
                season_key = 'spring'
            elif '夏季' in str(row.get('季节', '')) or 'summer' in season_name:
                season_key = 'summer'
            elif '秋季' in str(row.get('季节', '')) or 'autumn' in season_name or 'fall' in season_name:
                season_key = 'autumn'
            elif '冬季' in str(row.get('季节', '')) or 'winter' in season_name:
                season_key = 'winter'
            
            if season_key:
                # 兼容旧版本的列名（MWh/天）和新版本的列名（万kWH/天）
                result[season_key] = {
                    'hydro': float(row.get('水电平均每日发电量(万kWH/天)', row.get('水电平均每日发电量(MWh/天)', 0))),
                    'wind': float(row.get('风电平均每日发电量(万kWH/天)', row.get('风电平均每日发电量(MWh/天)', 0))),
                    'solar': float(row.get('光伏平均每日发电量(万kWH/天)', row.get('光伏平均每日发电量(MWh/天)', 0))),
                    'csp': float(row.get('光热平均每日发电量(万kWH/天)', row.get('光热平均每日发电量(MWh/天)', 0))),
                    'thermal': float(row.get('火电每日发电量(万kWH/天)', row.get('火电每日发电量(MWh/天)', 0))),
                    'gas': float(row.get('气电每日发电量(万kWH/天)', row.get('气电每日发电量(MWh/天)', 0))),
                    'total': float(row.get('每日总发电量(万kWH/天)', row.get('每日总发电量(MWh/天)', 0)))
                }
        
        # 检查必需的数据（至少需要夏季和冬季）
        if 'summer' not in result:
            raise ValueError("未找到夏季数据")
        if 'winter' not in result:
            raise ValueError("未找到冬季数据")
        
        # 如果没有春季和秋季数据，使用冬季和夏季数据作为默认值
        if 'spring' not in result:
            result['spring'] = result['winter'].copy()
        if 'autumn' not in result:
            result['autumn'] = result['summer'].copy()
        
        return result
    
    @staticmethod
    def load_clean_energy_high_seasons(
        file_path: str
    ) -> List[str]:
        """
        从第二步处理结果文件中读取清洁能源出力高的季节
        
        参数:
        - file_path: 第二步处理结果Excel文件路径（季节发电量统计.xlsx）
        
        返回:
        - 季节列表，例如 ['summer'] 或 ['winter'] 或 ['summer', 'winter']
        """
        if not os.path.exists(file_path):
            return []
        
        try:
            # 尝试读取"清洁能源识别"sheet
            df = pd.read_excel(file_path, sheet_name='清洁能源识别')
            
            season_mapping = {
                '春季': 'spring',
                '夏季': 'summer',
                '秋季': 'autumn',
                '冬季': 'winter',
                'spring': 'spring',
                'summer': 'summer',
                'autumn': 'autumn',
                'winter': 'winter'
            }
            
            high_seasons = []
            if '清洁能源出力高的季节' in df.columns:
                for season_name in df['清洁能源出力高的季节']:
                    season_key = season_mapping.get(str(season_name).strip(), None)
                    if season_key:
                        high_seasons.append(season_key)
            else:
                # 如果没有找到列，尝试读取第一列
                for season_name in df.iloc[:, 0]:
                    season_key = season_mapping.get(str(season_name).strip(), None)
                    if season_key:
                        high_seasons.append(season_key)
            
            return high_seasons
        except Exception as e:
            # 如果读取失败（例如sheet不存在），返回空列表
            return []
    
    @staticmethod
    def enhance_transmission_curve_for_clean_energy(
        hourly_curve: np.ndarray,
        power_increase_factor: float = 1.15,
        peak_extension_hours: int = 2
    ) -> np.ndarray:
        """
        针对清洁能源出力高的季节，增强输电曲线：
        1. 提高送电功率（增加高峰段的功率值）
        2. 延长出力高峰时长（扩展高峰时段范围）
        
        参数:
        - hourly_curve: 原始24小时出力曲线（万kW）
        - power_increase_factor: 功率增加因子（默认1.15，即增加15%）
        - peak_extension_hours: 高峰时长延长小时数（默认2小时，向两侧各延长1小时）
        
        返回:
        - 增强后的24小时出力曲线（万kW）
        """
        if len(hourly_curve) != 24:
            raise ValueError(f"曲线必须为24小时，实际为{len(hourly_curve)}小时")
        
        # 识别原始高峰时段
        peak_info = PeakDetectorModule.detect_peaks(hourly_curve)
        peak_start = peak_info['merged_peak_start']
        peak_end = peak_info['merged_peak_end']
        
        # 创建增强后的曲线副本
        enhanced_curve = hourly_curve.copy()
        
        # 计算原始高峰段的平均值
        original_peak_avg = np.mean(hourly_curve[peak_start:peak_end]) if peak_end > peak_start else hourly_curve.max()
        
        # 计算增强后的高峰功率值
        enhanced_peak_power = original_peak_avg * power_increase_factor
        
        # 延长高峰时段（向两侧扩展），但要确保保持三段线结构
        # 关键：要保留高峰后段，不能延伸到24小时
        
        # 计算原始高峰段的长度
        original_peak_length = peak_end - peak_start
        
        # 分配延长小时数（优先平均分配，如果向后延长空间不足则向前延长）
        extension_before = peak_extension_hours // 2
        extension_after = peak_extension_hours - extension_before
        
        # 计算可用的向后延长空间（至少保留1小时作为高峰后段）
        original_after_peak_length = 24 - peak_end  # 原始高峰后段长度
        min_after_peak_length = 1  # 至少保留1小时作为高峰后段（放宽限制，确保高峰时长能延长）
        max_extension_after = max(0, original_after_peak_length - min_after_peak_length)  # 最多可向后延长的小时数
        
        # 如果向后延长空间不足，将多余的延长小时数加到向前延长
        if extension_after > max_extension_after:
            extension_before += (extension_after - max_extension_after)
            extension_after = max_extension_after
        
        # 确保延长小时数不超过边界
        extension_before = max(0, min(extension_before, peak_start))  # 不能向前超过0
        extension_after = max(0, min(extension_after, max_extension_after))  # 不能向后超过限制
        
        # 计算扩展后的高峰段位置
        extended_peak_start = peak_start - extension_before
        extended_peak_end = peak_end + extension_after  # 直接延长，不限制最小后段长度
        
        # 确保扩展后的高峰段不超过24小时
        extended_peak_start = max(0, extended_peak_start)
        extended_peak_end = min(24, extended_peak_end)
        
        # 将扩展后的整个高峰段（从extended_peak_start到extended_peak_end）都设为增强功率
        # 这样可以确保高峰时长确实延长了peak_extension_hours小时
        enhanced_curve[extended_peak_start:extended_peak_end] = enhanced_peak_power
        
        # 重要：确保扩展部分（向前和向后延长的小时）的功率值足够高，能够被高峰检测算法识别
        # 如果扩展前的原始值较低，即使提升到增强功率，也可能因为整体平均值提升而阈值提高
        # 因此，我们确保扩展后的整个高峰段都使用统一的增强功率值
        # 这样可以保证峰值检测算法能够识别出延长后的完整高峰段
        
        # 打印增幅处理的详细信息
        original_peak_length = peak_end - peak_start
        extended_peak_length = extended_peak_end - extended_peak_start
        actual_extension = extended_peak_length - original_peak_length
        
        print(f"    【增幅处理详情】")
        print(f"    原始高峰段：第{peak_start+1}-{peak_end}时（{original_peak_length}小时），平均功率：{original_peak_avg:.2f} 万kW")
        print(f"    扩展后高峰段：第{extended_peak_start+1}-{extended_peak_end}时（{extended_peak_length}小时），增强功率：{enhanced_peak_power:.2f} 万kW")
        print(f"    高峰时长延长：{actual_extension}小时（向前延长{extension_before}小时，向后延长{extension_after}小时）")
        print(f"    功率增幅：{original_peak_avg:.2f} 万kW → {enhanced_peak_power:.2f} 万kW（增幅{(power_increase_factor-1)*100:.1f}%）")
        
        # 验证增幅后的曲线：检查扩展后的高峰段是否都设置为增强功率
        extended_peak_values = enhanced_curve[extended_peak_start:extended_peak_end]
        if np.allclose(extended_peak_values, enhanced_peak_power, rtol=1e-5):
            print(f"    ✓ 确认：扩展后的高峰段（第{extended_peak_start+1}-{extended_peak_end}时）已全部设置为增强功率{enhanced_peak_power:.2f} 万kW")
        else:
            print(f"    ⚠ 警告：扩展后的高峰段部分值未正确设置为增强功率")
            print(f"       期望值：{enhanced_peak_power:.2f} 万kW，实际值范围：{extended_peak_values.min():.2f}-{extended_peak_values.max():.2f} 万kW")
        
        # 用增幅后的曲线重新检测高峰段，用于对比验证
        enhanced_peak_info = PeakDetectorModule.detect_peaks(enhanced_curve)
        detected_peak_start = enhanced_peak_info['merged_peak_start']
        detected_peak_end = enhanced_peak_info['merged_peak_end']
        detected_peak_length = detected_peak_end - detected_peak_start
        
        if detected_peak_start == extended_peak_start and detected_peak_end == extended_peak_end:
            print(f"    ✓ 确认：重新检测的高峰段与扩展后的高峰段一致（第{detected_peak_start+1}-{detected_peak_end}时）")
            print(f"    ✓ 高峰时长延长成功：从{original_peak_length}小时延长到{detected_peak_length}小时")
        else:
            print(f"    ⚠ 注意：重新检测的高峰段为第{detected_peak_start+1}-{detected_peak_end}时（{detected_peak_length}小时）")
            print(f"       与扩展后的高峰段（第{extended_peak_start+1}-{extended_peak_end}时）不一致")
            print(f"       但扩展后的高峰段（第{extended_peak_start+1}-{extended_peak_end}时）已正确设置为增强功率{enhanced_peak_power:.2f} 万kW")
            print(f"       【重要】输出曲线中第{extended_peak_start+1}-{extended_peak_end}时的功率值均为{enhanced_peak_power:.2f} 万kW，高峰时长已实际延长")
            
        # 额外验证：检查输出曲线中扩展高峰段的实际数值
        print(f"\n    【输出曲线验证】")
        print(f"    第{extended_peak_start+1}-{extended_peak_end}时的功率值：{enhanced_curve[extended_peak_start:extended_peak_end].min():.2f} - {enhanced_curve[extended_peak_start:extended_peak_end].max():.2f} 万kW")
        print(f"    （应全部为{enhanced_peak_power:.2f} 万kW，表示高峰时长已延长到{extended_peak_length}小时）")
        
        # 保持总能量不变（调整非高峰时段以补偿高峰段的增加）
        # 计算能量差异
        original_total_energy = hourly_curve.sum()
        enhanced_total_energy = enhanced_curve.sum()
        energy_difference = enhanced_total_energy - original_total_energy
        
        # 如果能量增加了，需要调整非高峰时段来保持总能量不变
        # 或者可以选择不调整，让总能量增加（这更符合"提高送电功率"的需求）
        # 这里我们选择不调整总能量，允许总能量增加
        
        return enhanced_curve
    
    @staticmethod
    def load_transmission_curve(
        file_path: str
    ) -> Dict[str, np.ndarray]:
        """
        从三段线曲线文件中加载各季节的输电曲线
        
        参数:
        - file_path: 三段线曲线Excel文件路径
        
        返回:
        - 字典，包含 'summer' 和 'winter' 两个键，每个值为24小时曲线数组
        - 曲线可能是峰谷比格式（相对值）或固定出力值格式（万kW）
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        df = pd.read_excel(file_path)
        
        # 查找各季节列（优先查找中文列名，然后查找英文列名）
        summer_curve = None
        winter_curve = None
        spring_curve = None
        autumn_curve = None
        
        # 查找夏季和冬季列（必需）
        if '夏季' in df.columns and '冬季' in df.columns:
            summer_curve = df['夏季'].values
            winter_curve = df['冬季'].values
        elif 'summer' in df.columns and 'winter' in df.columns:
            summer_curve = df['summer'].values
            winter_curve = df['winter'].values
        else:
            # 尝试使用位置索引（假设第一列是小时，第二列是夏季，第三列是冬季）
            if df.shape[1] >= 3:
                summer_curve = df.iloc[:, 1].values  # 第二列
                winter_curve = df.iloc[:, 2].values  # 第三列
            else:
                raise ValueError(f"无法找到夏季和冬季列。文件列名: {df.columns.tolist()}")
        
        # 查找春季和秋季列（可选）
        if '春季' in df.columns:
            spring_curve = df['春季'].values
        elif 'spring' in df.columns:
            spring_curve = df['spring'].values
        elif df.shape[1] >= 4:
            spring_curve = df.iloc[:, 3].values  # 第四列（如果存在）
        
        if '秋季' in df.columns:
            autumn_curve = df['秋季'].values
        elif 'autumn' in df.columns:
            autumn_curve = df['autumn'].values
        elif 'fall' in df.columns:
            autumn_curve = df['fall'].values
        elif df.shape[1] >= 5:
            autumn_curve = df.iloc[:, 4].values  # 第五列（如果存在）
        
        # 验证曲线长度
        if len(summer_curve) != 24:
            raise ValueError(f"夏季曲线必须为24小时，实际为{len(summer_curve)}小时")
        if len(winter_curve) != 24:
            raise ValueError(f"冬季曲线必须为24小时，实际为{len(winter_curve)}小时")
        
        # 如果没有春季和秋季曲线，使用冬季和夏季曲线作为默认值
        if spring_curve is None or len(spring_curve) != 24:
            spring_curve = winter_curve.copy()
            print(f"    提示：未找到春季曲线，使用冬季曲线作为默认值")
        if autumn_curve is None or len(autumn_curve) != 24:
            autumn_curve = summer_curve.copy()
            print(f"    提示：未找到秋季曲线，使用夏季曲线作为默认值")
        
        # 检测曲线格式：能量分配系数、峰谷比格式或固定出力值格式
        # 能量分配系数格式：24小时总和接近1.0（或接近24，需要归一化）
        # 峰谷比格式：平均值接近1.0，且值通常在0.5-2.0之间
        # 固定出力值格式：值通常较大（>100），且平均值远大于1.0
        
        summer_sum = np.sum(summer_curve)
        winter_sum = np.sum(winter_curve)
        summer_avg = np.mean(summer_curve)
        winter_avg = np.mean(winter_curve)
        summer_unique = len(np.unique(summer_curve))
        winter_unique = len(np.unique(winter_curve))
        
        # 格式检测逻辑：
        # 1. 首先检查总和：如果总和接近24（23.5-24.5），则视为能量分配系数格式（需要归一化）
        # 2. 如果总和接近1.0（0.95-1.05），则视为能量分配系数格式（已经是归一化的）
        # 3. 如果平均值 >= 100，肯定是固定出力值格式
        # 4. 其他情况，根据平均值和唯一值数量判断
        
        # 夏季曲线格式检测
        if 23.5 <= summer_sum <= 24.5:
            # 总和接近24，需要归一化为能量分配系数（总和=1）
            summer_curve = summer_curve / summer_sum
            is_summer_allocation = True
            is_summer_ratio = False
            print(f"    夏季曲线：检测到总和={summer_sum:.2f}，已归一化为能量分配系数（总和=1.0）")
        elif 0.95 <= summer_sum <= 1.05:
            # 总和接近1，已经是能量分配系数格式
            is_summer_allocation = True
            is_summer_ratio = False
            print(f"    夏季曲线：检测到总和={summer_sum:.2f}，已是能量分配系数格式（总和=1.0）")
        elif summer_avg >= 100:
            # 固定出力值格式
            is_summer_allocation = False
            is_summer_ratio = False
        elif summer_avg < 10 and summer_avg > 0.1:
            # 平均值在0.1-10之间，可能是峰谷比格式
            if summer_unique <= 5:
                # 唯一值数量少，可能是能量分配系数格式（但总和不是24或1）
                # 检查是否接近平均值1.0
                if abs(summer_avg - 1.0) < 0.5:
                    is_summer_allocation = False
                    is_summer_ratio = True
                else:
                    # 可能是能量分配系数格式，但需要归一化
                    summer_curve = summer_curve / summer_sum
                    is_summer_allocation = True
                    is_summer_ratio = False
                    print(f"    夏季曲线：检测到平均值={summer_avg:.2f}，总和={summer_sum:.2f}，已归一化为能量分配系数")
            else:
                # 检查是否接近1.0（峰谷比格式的特征）
                if abs(summer_avg - 1.0) < 0.5:
                    is_summer_allocation = False
                    is_summer_ratio = True
                else:
                    # 可能是能量分配系数格式
                    summer_curve = summer_curve / summer_sum
                    is_summer_allocation = True
                    is_summer_ratio = False
                    print(f"    夏季曲线：检测到平均值={summer_avg:.2f}，总和={summer_sum:.2f}，已归一化为能量分配系数")
        elif 10 <= summer_avg < 100:
            # 平均值在10-100之间
            if summer_unique <= 5:
                # 唯一值数量少，判定为固定出力值格式（三段线特征）
                is_summer_allocation = False
                is_summer_ratio = False
            else:
                # 唯一值数量多，但平均值较大，可能是固定出力值格式
                is_summer_allocation = False
                is_summer_ratio = False
        else:
            # 其他情况
            is_summer_allocation = False
            is_summer_ratio = False
        
        # 冬季曲线格式检测（逻辑相同）
        if 23.5 <= winter_sum <= 24.5:
            # 总和接近24，需要归一化为能量分配系数（总和=1）
            winter_curve = winter_curve / winter_sum
            is_winter_allocation = True
            is_winter_ratio = False
            print(f"    冬季曲线：检测到总和={winter_sum:.2f}，已归一化为能量分配系数（总和=1.0）")
        elif 0.95 <= winter_sum <= 1.05:
            # 总和接近1，已经是能量分配系数格式
            is_winter_allocation = True
            is_winter_ratio = False
            print(f"    冬季曲线：检测到总和={winter_sum:.2f}，已是能量分配系数格式（总和=1.0）")
        elif winter_avg >= 100:
            # 固定出力值格式
            is_winter_allocation = False
            is_winter_ratio = False
        elif winter_avg < 10 and winter_avg > 0.1:
            if winter_unique <= 5:
                if abs(winter_avg - 1.0) < 0.5:
                    is_winter_allocation = False
                    is_winter_ratio = True
                else:
                    winter_curve = winter_curve / winter_sum
                    is_winter_allocation = True
                    is_winter_ratio = False
                    print(f"    冬季曲线：检测到平均值={winter_avg:.2f}，总和={winter_sum:.2f}，已归一化为能量分配系数")
            else:
                if abs(winter_avg - 1.0) < 0.5:
                    is_winter_allocation = False
                    is_winter_ratio = True
                else:
                    winter_curve = winter_curve / winter_sum
                    is_winter_allocation = True
                    is_winter_ratio = False
                    print(f"    冬季曲线：检测到平均值={winter_avg:.2f}，总和={winter_sum:.2f}，已归一化为能量分配系数")
        elif 10 <= winter_avg < 100:
            if winter_unique <= 5:
                is_winter_allocation = False
                is_winter_ratio = False
            else:
                is_winter_allocation = False
                is_winter_ratio = False
        else:
            is_winter_allocation = False
            is_winter_ratio = False
        
        # 对春季和秋季曲线进行格式检测（复用相同的逻辑）
        # 春季曲线使用与冬季相同的格式标识
        spring_sum = np.sum(spring_curve)
        spring_avg = np.mean(spring_curve)
        spring_unique = len(np.unique(spring_curve))
        
        # 如果春季曲线是从冬季复制的，使用相同的格式标识
        if np.array_equal(spring_curve, winter_curve):
            is_spring_allocation = is_winter_allocation
            is_spring_ratio = is_winter_ratio
        else:
            # 对春季曲线进行格式检测（简化版，使用与冬季相同的逻辑）
            if 23.5 <= spring_sum <= 24.5:
                spring_curve = spring_curve / spring_sum
                is_spring_allocation = True
                is_spring_ratio = False
            elif 0.95 <= spring_sum <= 1.05:
                is_spring_allocation = True
                is_spring_ratio = False
            elif spring_avg >= 100:
                is_spring_allocation = False
                is_spring_ratio = False
            else:
                is_spring_allocation = False
                is_spring_ratio = False
        
        # 秋季曲线使用与夏季相同的格式标识
        autumn_sum = np.sum(autumn_curve)
        autumn_avg = np.mean(autumn_curve)
        autumn_unique = len(np.unique(autumn_curve))
        
        # 如果秋季曲线是从夏季复制的，使用相同的格式标识
        if np.array_equal(autumn_curve, summer_curve):
            is_autumn_allocation = is_summer_allocation
            is_autumn_ratio = is_summer_ratio
        else:
            # 对秋季曲线进行格式检测（简化版，使用与夏季相同的逻辑）
            if 23.5 <= autumn_sum <= 24.5:
                autumn_curve = autumn_curve / autumn_sum
                is_autumn_allocation = True
                is_autumn_ratio = False
            elif 0.95 <= autumn_sum <= 1.05:
                is_autumn_allocation = True
                is_autumn_ratio = False
            elif autumn_avg >= 100:
                is_autumn_allocation = False
                is_autumn_ratio = False
            else:
                is_autumn_allocation = False
                is_autumn_ratio = False
        
        result = {
            'spring': spring_curve,
            'summer': summer_curve,
            'autumn': autumn_curve,
            'winter': winter_curve,
            'spring_is_ratio': is_spring_ratio,
            'summer_is_ratio': is_summer_ratio,
            'autumn_is_ratio': is_autumn_ratio,
            'winter_is_ratio': is_winter_ratio,
            'spring_is_allocation': is_spring_allocation,
            'summer_is_allocation': is_summer_allocation,
            'autumn_is_allocation': is_autumn_allocation,
            'winter_is_allocation': is_winter_allocation
        }
        
        # 打印格式检测详细信息
        print(f"\n  格式检测结果:")
        if is_spring_allocation:
            print(f"    春季曲线: 总和={np.sum(spring_curve):.4f}, 格式=能量分配系数")
        elif is_spring_ratio:
            print(f"    春季曲线: 平均值={spring_avg:.2f}, 唯一值数量={spring_unique}, 格式=峰谷比")
        else:
            print(f"    春季曲线: 平均值={spring_avg:.2f}, 唯一值数量={spring_unique}, 格式=固定出力值")
        
        if is_summer_allocation:
            print(f"    夏季曲线: 总和={np.sum(summer_curve):.4f}, 格式=能量分配系数")
        elif is_summer_ratio:
            print(f"    夏季曲线: 平均值={summer_avg:.2f}, 唯一值数量={summer_unique}, 格式=峰谷比")
        else:
            print(f"    夏季曲线: 平均值={summer_avg:.2f}, 唯一值数量={summer_unique}, 格式=固定出力值")
        
        if is_autumn_allocation:
            print(f"    秋季曲线: 总和={np.sum(autumn_curve):.4f}, 格式=能量分配系数")
        elif is_autumn_ratio:
            print(f"    秋季曲线: 平均值={autumn_avg:.2f}, 唯一值数量={autumn_unique}, 格式=峰谷比")
        else:
            print(f"    秋季曲线: 平均值={autumn_avg:.2f}, 唯一值数量={autumn_unique}, 格式=固定出力值")
        
        if is_winter_allocation:
            print(f"    冬季曲线: 总和={np.sum(winter_curve):.4f}, 格式=能量分配系数")
        elif is_winter_ratio:
            print(f"    冬季曲线: 平均值={winter_avg:.2f}, 唯一值数量={winter_unique}, 格式=峰谷比")
        else:
            print(f"    冬季曲线: 平均值={winter_avg:.2f}, 唯一值数量={winter_unique}, 格式=固定出力值")
        
        return result
    
    @staticmethod
    def convert_daily_to_hourly(
        daily_generation: float,
        transmission_curve: np.ndarray,
        is_ratio_format: bool = True,
        is_allocation_format: bool = False
    ) -> np.ndarray:
        """
        将每日理论发电量转换为24小时出力曲线
        
        参数:
        - daily_generation: 每日理论发电量（万kWH/天）
        - transmission_curve: 24小时输电曲线（能量分配系数、峰谷比格式或固定出力值格式）
        - is_ratio_format: 是否为峰谷比格式（True：峰谷比，False：固定出力值）
        - is_allocation_format: 是否为能量分配系数格式（True：能量分配系数，总和=1.0）
        
        返回:
        - 24小时出力曲线（万kW）
        
        说明:
        - 如果transmission_curve是能量分配系数格式（总和=1.0）：
          每小时出力 = 每日理论发电量 × 能量分配系数[小时]
        - 如果transmission_curve是峰谷比格式（相对值，平均值=1.0）：
          每小时出力 = 每日理论发电量 / 24 * 峰谷比[小时]
        - 如果transmission_curve是固定出力值格式（万kW）：
          每小时出力 = 固定出力值[小时]（直接使用）
        """
        if len(transmission_curve) != 24:
            raise ValueError(f"输电曲线必须为24小时，实际为{len(transmission_curve)}小时")
        
        if is_allocation_format:
            # 能量分配系数格式：直接乘以每日理论发电量
            # 每小时出力 = 每日理论发电量 × 能量分配系数[小时]
            hourly_power = daily_generation * transmission_curve  # 万kW
        elif is_ratio_format:
            # 峰谷比格式：先归一化曲线（确保平均值=1.0），然后乘以每日平均出力
            # 归一化：将曲线值除以平均值，使得新曲线的平均值=1.0
            curve_mean = np.mean(transmission_curve)
            if abs(curve_mean - 1.0) > 0.001:  # 如果平均值不是1.0，进行归一化
                normalized_curve = transmission_curve / curve_mean
            else:
                normalized_curve = transmission_curve
            
            # 每日平均出力 = 每日理论发电量 / 24小时
            daily_avg_power = daily_generation / 24.0  # 万kW
            
            # 使用归一化后的峰谷比曲线
            hourly_power = daily_avg_power * normalized_curve  # 万kW
        else:
            # 固定出力值格式：直接使用曲线值（已经是万kW）
            hourly_power = transmission_curve.copy()  # 万kW
        
        return hourly_power
    
    @staticmethod
    def process_all_seasons(
        daily_generation_file: str,
        transmission_curve_file: str,
        power_sources_config: Optional[Dict] = None,
        enhance_clean_energy_seasons: bool = True,
        power_increase_factor: float = 1.15,
        peak_extension_hours: int = 2
    ) -> Dict[str, np.ndarray]:
        """
        处理所有季节，生成最终的每小时出力曲线
        
        参数:
        - daily_generation_file: 第二步处理结果文件路径
        - transmission_curve_file: 三段线曲线文件路径
        - power_sources_config: 电源配置字典（可选，用于验证电源状态）
        
        返回:
        - 字典，包含 'spring'、'summer'、'autumn'、'winter' 四个键，每个值为24小时出力曲线（万kW）
        """
        # 1. 加载各季节的每日理论发电量
        daily_gen = DailyToHourlyCurve.load_seasonal_daily_generation(daily_generation_file)
        
        # 2. 加载三段线曲线
        transmission_curves = DailyToHourlyCurve.load_transmission_curve(transmission_curve_file)
        
        # 2.5. 读取清洁能源出力高的季节（如果需要增强）
        high_clean_energy_seasons = []
        if enhance_clean_energy_seasons:
            high_clean_energy_seasons = DailyToHourlyCurve.load_clean_energy_high_seasons(daily_generation_file)
            if high_clean_energy_seasons:
                season_names_map = {
                    'spring': '春季',
                    'summer': '夏季',
                    'autumn': '秋季',
                    'winter': '冬季'
                }
                print(f"\n【清洁能源增强】检测到清洁能源出力高的季节: {', '.join([season_names_map.get(s, s) for s in high_clean_energy_seasons])}")
                print(f"  这些季节的输电曲线将被增强（功率增加{(power_increase_factor-1)*100:.0f}%，高峰时长延长{peak_extension_hours}小时）")
        
        # 3. 考虑电源开启/关闭状态（如果提供了配置）
        if power_sources_config:
            # 检查各电源是否启用，如果未启用则设为0
            for season in ['spring', 'summer', 'autumn', 'winter']:
                if not power_sources_config.get('hydro', {}).get('enabled', False):
                    daily_gen[season]['hydro'] = 0
                if not power_sources_config.get('wind', {}).get('enabled', False):
                    daily_gen[season]['wind'] = 0
                if not power_sources_config.get('solar', {}).get('enabled', False):
                    daily_gen[season]['solar'] = 0
                if not power_sources_config.get('csp', {}).get('enabled', False):
                    daily_gen[season]['csp'] = 0
                if not power_sources_config.get('thermal', {}).get('enabled', False):
                    daily_gen[season]['thermal'] = 0
                if not power_sources_config.get('gas', {}).get('enabled', False):
                    daily_gen[season]['gas'] = 0
                
                # 重新计算总发电量（只包含实际产生能量的电源，不包括储能和抽水蓄能）
                daily_gen[season]['total'] = (
                    daily_gen[season].get('hydro', 0) +
                    daily_gen[season].get('wind', 0) +
                    daily_gen[season].get('solar', 0) +
                    daily_gen[season].get('csp', 0) +
                    daily_gen[season].get('thermal', 0) +
                    daily_gen[season].get('gas', 0)
                )
        
        # 4. 转换为每小时出力曲线
        result = {}
        season_names = {
            'spring': '春季',
            'summer': '夏季',
            'autumn': '秋季',
            'winter': '冬季'
        }
        for season in ['spring', 'summer', 'autumn', 'winter']:
            daily_total = daily_gen[season]['total']
            curve = transmission_curves[season]
            is_ratio = transmission_curves[f'{season}_is_ratio']
            is_allocation = transmission_curves[f'{season}_is_allocation']
            
            # 打印调试信息
            season_name = season_names.get(season, season)
            if is_allocation:
                format_type = '能量分配系数格式'
            elif is_ratio:
                format_type = '峰谷比格式'
            else:
                format_type = '固定出力值格式'
            
            print(f"\n  {season_name}曲线处理:")
            print(f"    格式: {format_type}")
            print(f"    曲线范围: {curve.min():.2f} - {curve.max():.2f}")
            if is_allocation:
                print(f"    曲线总和: {curve.sum():.4f}")
            else:
                print(f"    曲线平均值: {curve.mean():.2f}")
            
            # 强制确保高峰前后值相等（对三段线曲线进行后处理）
            # 如果曲线是峰谷比格式或固定出力值格式，且唯一值数量少（三段线特征），则进行处理
            # 对于固定出力值格式，无论唯一值数量多少，都强制进行三段线处理
            curve_unique = len(np.unique(curve))
            should_process = False
            if not is_allocation:
                # 固定出力值格式或峰谷比格式，且唯一值数量少（三段线特征）
                if curve_unique <= 5:
                    should_process = True
                # 特别处理：如果曲线只有2个唯一值（两段），也强制处理成三段线
                elif curve_unique == 2:
                    should_process = True
                    print(f"    → 检测到两段线曲线（唯一值数量={curve_unique}），将强制转换为三段线")
            
            # 注释掉强制确保高峰前后值相等的处理，允许三条水平线高度不同
            # if should_process:
            #     print(f"    → 检测到三段线曲线（唯一值数量={curve_unique}），强制确保高峰前后值相等")
            #     print(f"      说明：此处理会重新识别高峰时段，确保高峰前后段的值相等（三段线结构要求）")
            #     # 使用SegmentConverterModule重新处理曲线，确保高峰前后值相等
            #     try:
            #         processed_curve, curve_info = SegmentConverterModule.convert_to_three_segment(
            #             hourly_data=curve,
            #             ensure_equal_before_after=True,
            #             peak_info=None  # 自动识别高峰
            #         )
            #         # 检查是否成功处理
            #         if curve_info.get('before_after_equal', False):
            #             print(f"    ✓ 已强制确保高峰前后值相等")
            #             print(f"      识别的高峰时段: {curve_info['peak_start']+1}-{curve_info['peak_end']} 小时（共{curve_info['peak_end']-curve_info['peak_start']}小时）")
            #             print(f"      高峰前比值: {curve_info['before_peak_ratio']:.6f}")
            #             print(f"      高峰后比值: {curve_info['after_peak_ratio']:.6f}")
            #             print(f"      说明：高峰时段由高峰检测算法自动识别，可能与原始曲线的视觉观察略有不同")
            #             # 使用处理后的曲线
            #             curve = processed_curve
            #             # 更新格式标识（处理后应该是峰谷比格式）
            #             is_ratio = True
            #             is_allocation = False
            #         else:
            #             print(f"    ⚠ 警告：未能确保高峰前后值相等")
            #     except Exception as e:
            #         print(f"    ⚠ 警告：处理曲线时出错: {e}，使用原始曲线")
            
            if is_allocation:
                print(f"    → 将使用能量分配系数格式（总和=1.0）")
                print(f"    → 每日理论发电量: {daily_total:.2f} 万kWH/天")
                print(f"    → 每小时出力 = 每日理论发电量 × 能量分配系数[小时]")
            elif not is_ratio:
                print(f"    → 将直接使用三段线曲线的固定出力值（万kW），不进行缩放")
                print(f"    → 每日理论发电量参数将被忽略（固定出力值格式）")
            else:
                print(f"    → 将使用每日理论发电量进行缩放（峰谷比格式）")
                print(f"    → 每日理论发电量: {daily_total:.2f} 万kWH/天")
                print(f"    → 每日平均出力: {daily_total/24:.2f} 万kW")
            
            hourly_curve = DailyToHourlyCurve.convert_daily_to_hourly(
                daily_total, curve, is_ratio, is_allocation
            )
            
            # 打印处理后的结果和详细的小时值（用于调试）
            print(f"    处理后曲线范围: {hourly_curve.min():.2f} - {hourly_curve.max():.2f} 万kW")
            print(f"    处理后曲线平均值: {hourly_curve.mean():.2f} 万kW")
            print(f"    处理后曲线总和: {hourly_curve.sum():.2f} 万kWH（应等于每日理论发电量）")
            
            # 如果该季节是清洁能源出力高的季节，进行增强处理
            if high_clean_energy_seasons:
                if season in high_clean_energy_seasons:
                    print(f"    → 该季节在清洁能源出力高的季节列表中，将进行增强处理")
                else:
                    season_list_str = ', '.join([season_names.get(s, s) for s in high_clean_energy_seasons])
                    print(f"    → 该季节不在增强列表中（清洁能源出力高的季节: {season_list_str}），不进行增强")
            
            if season in high_clean_energy_seasons:
                original_curve = hourly_curve.copy()
                
                # 识别原始高峰时段（用于显示）
                try:
                    from .峰值检测模块 import PeakDetectorModule
                except ImportError:
                    from 峰值检测模块 import PeakDetectorModule
                original_peak_info = PeakDetectorModule.detect_peaks(original_curve)
                original_peak_start = original_peak_info['merged_peak_start']
                original_peak_end = original_peak_info['merged_peak_end']
                
                hourly_curve = DailyToHourlyCurve.enhance_transmission_curve_for_clean_energy(
                    hourly_curve,
                    power_increase_factor=power_increase_factor,
                    peak_extension_hours=peak_extension_hours
                )
                
                # 识别增强后的高峰时段（用于显示）
                enhanced_peak_info = PeakDetectorModule.detect_peaks(hourly_curve)
                enhanced_peak_start = enhanced_peak_info['merged_peak_start']
                enhanced_peak_end = enhanced_peak_info['merged_peak_end']
                
                # 计算延长详情（用于调试输出）
                extension_before_actual = original_peak_start - enhanced_peak_start
                extension_after_actual = enhanced_peak_end - original_peak_end
                original_after_length = 24 - original_peak_end
                enhanced_after_length = 24 - enhanced_peak_end
                
                print(f"\n  ✓ {season_name}曲线已增强:")
                print(f"    原始高峰时段: {original_peak_start+1}-{original_peak_end} 小时（共{original_peak_end-original_peak_start}小时）")
                print(f"    增强后高峰时段: {enhanced_peak_start+1}-{enhanced_peak_end} 小时（共{enhanced_peak_end-enhanced_peak_start}小时）")
                print(f"    高峰时长延长: 向前延长{extension_before_actual}小时, 向后延长{extension_after_actual}小时（总计{extension_before_actual+extension_after_actual}小时）")
                print(f"    原始高峰后段: {original_peak_end+1}-24 小时（共{original_after_length}小时）")
                print(f"    增强后高峰后段: {enhanced_peak_end+1}-24 小时（共{enhanced_after_length}小时）")
                print(f"    增强前平均出力: {original_curve.mean():.2f} 万kW")
                print(f"    增强后平均出力: {hourly_curve.mean():.2f} 万kW")
                print(f"    增强前高峰功率: {original_curve.max():.2f} 万kW")
                print(f"    增强后高峰功率: {hourly_curve.max():.2f} 万kW")
                print(f"    增强前总发电量: {original_curve.sum():.2f} 万kWH/天")
                print(f"    增强后总发电量: {hourly_curve.sum():.2f} 万kWH/天")
            
            # 验证高峰前后值是否相等（对三段线曲线）
            # 注意：此验证基于最终输出的hourly_curve，用于确认三段线结构的正确性
            curve_unique = len(np.unique(curve))
            if curve_unique <= 5:
                # 尝试识别最终输出曲线的高峰时段并验证高峰前后值
                try:
                    try:
                        from .峰值检测模块 import PeakDetectorModule
                    except ImportError:
                        from 峰值检测模块 import PeakDetectorModule
                    # 使用最终输出的hourly_curve来识别高峰时段（而不是原始curve）
                    peak_info = PeakDetectorModule.detect_peaks(hourly_curve)
                    peak_start = peak_info['merged_peak_start']
                    peak_end = peak_info['merged_peak_end']
                    
                    # 计算高峰前后的平均值
                    if peak_start > 0:
                        before_peak_avg = np.mean(hourly_curve[:peak_start])
                    else:
                        before_peak_avg = None
                    
                    if peak_end < 24:
                        after_peak_avg = np.mean(hourly_curve[peak_end:])
                    else:
                        after_peak_avg = None
                    
                    if before_peak_avg is not None and after_peak_avg is not None:
                        diff = abs(before_peak_avg - after_peak_avg)
                        if diff < 0.01:
                            print(f"    ✓ 确认：高峰前后值相等（差值={diff:.6f} MW）")
                            print(f"      最终输出曲线的高峰时段: {peak_start+1}-{peak_end} 小时（共{peak_end-peak_start}小时）")
                            print(f"      高峰前平均值: {before_peak_avg:.2f} MW")
                            print(f"      高峰后平均值: {after_peak_avg:.2f} MW")
                            print(f"      说明：此高峰时段由算法自动识别")
                        else:
                            print(f"    ✓ 确认：三条水平线高度不同（符合要求）")
                            print(f"      最终输出曲线的高峰时段: {peak_start+1}-{peak_end} 小时（共{peak_end-peak_start}小时）")
                            print(f"      高峰前平均值: {before_peak_avg:.2f} MW")
                            print(f"      高峰后平均值: {after_peak_avg:.2f} MW")
                            print(f"      说明：三条水平线高度不同，符合三段线曲线形状要求")
                except Exception as e:
                    print(f"    ⚠ 无法验证高峰前后值: {e}")
            
            # 验证能量分配系数格式的转换结果
            if is_allocation:
                expected_total = daily_total
                actual_total = hourly_curve.sum()
                if abs(actual_total - expected_total) < 0.01:
                    print(f"    ✓ 确认：处理后曲线总和={actual_total:.2f} 万kWH，等于每日理论发电量")
                else:
                    print(f"    ✗ 警告：处理后曲线总和={actual_total:.2f} 万kWH，与每日理论发电量{expected_total:.2f} 万kWH不一致！")
                # 打印高峰时段前后的详细值
                print(f"    原始曲线值（能量分配系数）:")
                print(f"      小时9-12: {curve[8:12]}")
                print(f"      小时22-24: {curve[21:24]}")
                print(f"    转换后曲线值（万kW）:")
                print(f"      小时9-12: {hourly_curve[8:12]}")
                print(f"      小时22-24: {hourly_curve[21:24]}")
            elif is_ratio:
                # 打印高峰时段前后的详细值（用于调试边界问题）
                print(f"    原始曲线值（峰谷比）:")
                print(f"      小时9-12: {curve[8:12]}")
                print(f"      小时22-24: {curve[21:24]}")
                print(f"    转换后曲线值（万kW）:")
                print(f"      小时9-12: {hourly_curve[8:12]}")
                print(f"      小时22-24: {hourly_curve[21:24]}")
            else:
                # 检查是否与原始曲线一致
                if np.allclose(hourly_curve, curve, atol=0.01):
                    print(f"    ✓ 确认：处理后曲线与原始曲线完全一致（固定出力值格式）")
                else:
                    print(f"    ✗ 警告：处理后曲线与原始曲线不一致！")
                    diff = np.abs(hourly_curve - curve)
                    print(f"    最大差异: {diff.max():.2f} 万kW，位置: {np.where(diff > 0.01)[0]}")
            
            result[season] = hourly_curve
        
        return result
    
    @staticmethod
    def save_to_excel(
        hourly_curves: Dict[str, np.ndarray],
        output_file: str,
        sheet_name: str = '曲线数据'
    ):
        """
        保存每小时出力曲线到Excel文件
        
        参数:
        - hourly_curves: 各季节的24小时出力曲线字典
        - output_file: 输出文件路径
        - sheet_name: Excel sheet名称，默认为'曲线数据'
        """
        # 创建DataFrame，按顺序包含所有季节
        data = {
            '小时': range(1, 25)
        }
        
        # 按顺序添加各季节列（春季、夏季、秋季、冬季）
        if 'spring' in hourly_curves:
            data['春季'] = hourly_curves['spring']
        if 'summer' in hourly_curves:
            data['夏季'] = hourly_curves['summer']
        if 'autumn' in hourly_curves:
            data['秋季'] = hourly_curves['autumn']
        if 'winter' in hourly_curves:
            data['冬季'] = hourly_curves['winter']
        
        df = pd.DataFrame(data)
        
        # 保存到Excel
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        df.to_excel(output_file, index=False, sheet_name=sheet_name)
        
        file_type = '曲线' if '最终' not in str(output_file) else ('最终发电曲线' if '最终发电曲线' in str(output_file) else '最终输电曲线')
        print(f"\n{file_type}已保存到: {output_file}")
        if 'spring' in hourly_curves:
            print(f"  春季曲线范围: {hourly_curves['spring'].min():.2f} - {hourly_curves['spring'].max():.2f} 万kW")
            print(f"  春季平均出力: {hourly_curves['spring'].mean():.2f} 万kW")
        if 'summer' in hourly_curves:
            print(f"  夏季曲线范围: {hourly_curves['summer'].min():.2f} - {hourly_curves['summer'].max():.2f} 万kW")
            print(f"  夏季平均出力: {hourly_curves['summer'].mean():.2f} 万kW")
        if 'autumn' in hourly_curves:
            print(f"  秋季曲线范围: {hourly_curves['autumn'].min():.2f} - {hourly_curves['autumn'].max():.2f} 万kW")
            print(f"  秋季平均出力: {hourly_curves['autumn'].mean():.2f} 万kW")
        if 'winter' in hourly_curves:
            print(f"  冬季曲线范围: {hourly_curves['winter'].min():.2f} - {hourly_curves['winter'].max():.2f} 万kW")
            print(f"  冬季平均出力: {hourly_curves['winter'].mean():.2f} 万kW")

    @staticmethod
    def process_all_seasons_without_enhancement(
        daily_generation_file: str,
        transmission_curve_file: str,
        power_sources_config: Optional[Dict] = None
    ) -> Dict[str, np.ndarray]:
        """
        处理所有季节，生成增幅前的每小时出力曲线（不进行增幅处理）
        这是第二步的功能：根据负荷数据和各季节系统发电量，得到各个季节的发电曲线
        
        参数:
        - daily_generation_file: 第二步处理结果文件路径（季节发电量统计.xlsx）
        - transmission_curve_file: 三段线曲线文件路径
        - power_sources_config: 电源配置字典（可选，用于验证电源状态）
        
        返回:
        - 字典，包含 'spring'、'summer'、'autumn'、'winter' 四个键，每个值为24小时出力曲线（万kW，增幅前）
        """
        # 调用原有的process_all_seasons方法，但不进行增幅处理
        return DailyToHourlyCurve.process_all_seasons(
            daily_generation_file=daily_generation_file,
            transmission_curve_file=transmission_curve_file,
            power_sources_config=power_sources_config,
            enhance_clean_energy_seasons=False,  # 不进行增幅处理
            power_increase_factor=1.0,
            peak_extension_hours=0
        )
    
    @staticmethod
    def enhance_existing_curves(
        input_curve_file: str,
        daily_generation_file: str,
        power_increase_factor: float = 1.15,
        peak_extension_hours: int = 2
    ) -> Tuple[Dict[str, np.ndarray], Dict[str, np.ndarray], List[str]]:
        """
        对已有的发电曲线进行增幅处理（第三步）
        
        参数:
        - input_curve_file: 增幅前的曲线文件路径（最终发电曲线.xlsx）
        - daily_generation_file: 第二步处理结果文件路径（用于识别清洁能源出力高的季节）
        - power_increase_factor: 功率增加系数，默认1.15（增加15%）
        - peak_extension_hours: 高峰时长延长小时数，默认2小时
        
        返回:
        - (增幅前曲线字典, 增幅后曲线字典, 进行了增幅的季节列表)
        """
        # 读取增幅前的曲线（尝试读取'最终发电曲线'sheet，如果不存在则读取第一个sheet）
        try:
            df = pd.read_excel(input_curve_file, sheet_name='最终发电曲线')
        except (ValueError, KeyError):
            # 如果指定sheet不存在，读取第一个sheet
            df = pd.read_excel(input_curve_file, sheet_name=0)
        
        # 读取清洁能源出力高的季节
        high_clean_energy_seasons = DailyToHourlyCurve.load_clean_energy_high_seasons(daily_generation_file)
        
        # 季节列名映射
        season_col_map = {
            '春季': 'spring',
            '夏季': 'summer',
            '秋季': 'autumn',
            '冬季': 'winter'
        }
        
        # 季节名称映射（用于显示）
        season_names_map = {
            'spring': '春季',
            'summer': '夏季',
            'autumn': '秋季',
            'winter': '冬季'
        }
        
        original_curves = {}
        enhanced_curves = {}
        enhanced_seasons = []
        
        # 处理每个季节
        for col_name, season_key in season_col_map.items():
            if col_name in df.columns:
                original_curve = df[col_name].values[:24]
                original_curves[season_key] = original_curve
                
                # 如果该季节是清洁能源出力高的季节，进行增幅处理
                if season_key in high_clean_energy_seasons:
                    enhanced_seasons.append(season_key)
                    season_name = season_names_map.get(season_key, season_key)
                    print(f"\n【增幅处理】{season_name}: 清洁能源出力高，进行增幅处理")
                    print(f"  增幅参数: 功率增加{(power_increase_factor-1)*100:.0f}%，高峰时长延长{peak_extension_hours}小时")
                    
                    enhanced_curve = DailyToHourlyCurve.enhance_transmission_curve_for_clean_energy(
                        original_curve.copy(),
                        power_increase_factor=power_increase_factor,
                        peak_extension_hours=peak_extension_hours
                    )
                    enhanced_curves[season_key] = enhanced_curve
                    
                    # 打印增幅前后对比
                    print(f"  增幅前平均出力: {original_curve.mean():.2f} 万kW")
                    print(f"  增幅后平均出力: {enhanced_curve.mean():.2f} 万kW")
                    print(f"  增幅前高峰功率: {original_curve.max():.2f} 万kW")
                    print(f"  增幅后高峰功率: {enhanced_curve.max():.2f} 万kW")
                    print(f"  增幅前总发电量: {original_curve.sum():.2f} 万kWH/天")
                    print(f"  增幅后总发电量: {enhanced_curve.sum():.2f} 万kWH/天")
                else:
                    # 不进行增幅处理，直接使用原曲线
                    enhanced_curves[season_key] = original_curve.copy()
        
        return original_curves, enhanced_curves, enhanced_seasons
    
    @staticmethod
    def save_comparison_table(
        original_curves: Dict[str, np.ndarray],
        enhanced_curves: Dict[str, np.ndarray],
        enhanced_seasons: List[str],
        output_file: str
    ):
        """
        保存增幅前后的对比表
        
        参数:
        - original_curves: 增幅前的曲线字典
        - enhanced_curves: 增幅后的曲线字典
        - enhanced_seasons: 进行了增幅的季节列表
        - output_file: 输出文件路径
        """
        # 季节名称映射
        season_names_map = {
            'spring': '春季',
            'summer': '夏季',
            'autumn': '秋季',
            'winter': '冬季'
        }
        
        # 确保输出目录存在
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 使用ExcelWriter创建多个sheet
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            # 为每个季节创建对比表
            for season_key in ['spring', 'summer', 'autumn', 'winter']:
                if season_key in original_curves and season_key in enhanced_curves:
                    season_name = season_names_map.get(season_key, season_key)
                    original = original_curves[season_key]
                    enhanced = enhanced_curves[season_key]
                    
                    # 计算差异
                    difference = enhanced - original
                    percent_change = np.where(original != 0, (difference / original) * 100, 0)
                    
                    # 创建对比表
                    comparison_df = pd.DataFrame({
                        '小时': range(1, 25),
                        '增幅前出力(万kW)': original,
                        '增幅后出力(万kW)': enhanced,
                        '变化量(万kW)': difference,
                        '变化率(%)': percent_change
                    })
                    
                    # 确定sheet名称
                    if season_key in enhanced_seasons:
                        sheet_name = f'{season_name}（已增幅）'
                    else:
                        sheet_name = f'{season_name}（未增幅）'
                    
                    # 保存到Excel
                    comparison_df.to_excel(writer, sheet_name=sheet_name, index=False)
            
            # 创建汇总表
            summary_data = []
            for season_key in ['spring', 'summer', 'autumn', 'winter']:
                if season_key in original_curves and season_key in enhanced_curves:
                    season_name = season_names_map.get(season_key, season_key)
                    original = original_curves[season_key]
                    enhanced = enhanced_curves[season_key]
                    
                    is_enhanced = season_key in enhanced_seasons
                    
                    summary_data.append({
                        '季节': season_name,
                        '是否增幅': '是' if is_enhanced else '否',
                        '增幅前平均出力(万kW)': original.mean(),
                        '增幅后平均出力(万kW)': enhanced.mean(),
                        '平均出力变化(万kW)': enhanced.mean() - original.mean(),
                        '平均出力变化率(%)': ((enhanced.mean() - original.mean()) / original.mean() * 100) if original.mean() != 0 else 0,
                        '增幅前高峰功率(万kW)': original.max(),
                        '增幅后高峰功率(万kW)': enhanced.max(),
                        '高峰功率变化(万kW)': enhanced.max() - original.max(),
                        '高峰功率变化率(%)': ((enhanced.max() - original.max()) / original.max() * 100) if original.max() != 0 else 0,
                        '增幅前总发电量(万kWH/天)': original.sum(),
                        '增幅后总发电量(万kWH/天)': enhanced.sum(),
                        '总发电量变化(万kWH/天)': enhanced.sum() - original.sum(),
                        '总发电量变化率(%)': ((enhanced.sum() - original.sum()) / original.sum() * 100) if original.sum() != 0 else 0
                    })
            
            summary_df = pd.DataFrame(summary_data)
            summary_df.to_excel(writer, sheet_name='增幅对比汇总', index=False)
        
        print(f"\n增幅前后对比表已保存到: {output_file}")
        if enhanced_seasons:
            enhanced_season_names = [season_names_map.get(s, s) for s in enhanced_seasons]
            print(f"  已增幅的季节: {', '.join(enhanced_season_names)}")
        else:
            print(f"  注意：没有季节进行了增幅处理")
    
    @staticmethod
    def save_daily_comparison_table(
        original_curves: np.ndarray,
        enhanced_curves: np.ndarray,
        output_file: str
    ):
        """
        保存8760小时增幅前后的对比表（按天展示：每天一行，24小时横向排列）
        
        参数:
        - original_curves: 8760小时的增幅前曲线数组（万kW）
        - enhanced_curves: 8760小时的增幅后曲线数组（万kW）
        - output_file: 输出文件路径
        """
        hours_per_year = 8760
        if len(original_curves) != hours_per_year or len(enhanced_curves) != hours_per_year:
            raise ValueError(f"曲线必须为8760小时，实际为{len(original_curves)}和{len(enhanced_curves)}小时")
        
        year_days = 365
        
        # 季节判断函数
        def get_season_from_month(month: int) -> str:
            """根据月份返回季节名称"""
            if month in [2, 3, 4]:  # 3-5月
                return '春季'
            elif month in [5, 6, 7]:  # 6-8月
                return '夏季'
            elif month in [8, 9, 10]:  # 9-11月
                return '秋季'
            else:  # 12-2月: month in [11, 0, 1]
                return '冬季'
        
        # 生成日期信息（固定365天）
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        
        # 创建横向排列的数据：每天一行
        data = {
            '日期索引': [],
            '日期': [],
            '月份': [],
            '季节': []
        }
        
        # 添加增幅前和增幅后的24小时列名
        for hour in range(1, 25):
            data[f'增幅前_小时{hour}时(万kW)'] = []
            data[f'增幅后_小时{hour}时(万kW)'] = []
            data[f'变化量_小时{hour}时(万kW)'] = []
            data[f'变化率_小时{hour}时(%)'] = []
        
        # 添加汇总列
        data['增幅前平均出力(万kW)'] = []
        data['增幅后平均出力(万kW)'] = []
        data['平均出力变化(万kW)'] = []
        data['平均出力变化率(%)'] = []
        data['增幅前总发电量(万kWH)'] = []
        data['增幅后总发电量(万kWH)'] = []
        data['总发电量变化(万kWH)'] = []
        data['总发电量变化率(%)'] = []
        
        # 记录每个季节对应的hour_idx范围，用于后续统计
        season_hour_ranges = {'春季': [], '夏季': [], '秋季': [], '冬季': []}
        
        day_idx = 0
        hour_idx = 0
        for month in range(12):
            season = get_season_from_month(month)
            for day in range(monthly_days[month]):
                # 日期信息
                data['日期索引'].append(day_idx)
                data['日期'].append(f"{month+1}月{day+1}日")
                data['月份'].append(month + 1)
                data['季节'].append(season)
                
                # 记录该天所属季节的小时范围
                season_hour_ranges[season].append((hour_idx, hour_idx + 24))
                
                # 获取该天的24小时数据
                day_original = original_curves[hour_idx:hour_idx+24]
                day_enhanced = enhanced_curves[hour_idx:hour_idx+24]
                day_diff = day_enhanced - day_original
                day_percent = np.where(day_original != 0, (day_diff / day_original) * 100, 0)
                
                # 填充24小时数据
                for hour in range(24):
                    data[f'增幅前_小时{hour+1}时(万kW)'].append(day_original[hour])
                    data[f'增幅后_小时{hour+1}时(万kW)'].append(day_enhanced[hour])
                    data[f'变化量_小时{hour+1}时(万kW)'].append(day_diff[hour])
                    data[f'变化率_小时{hour+1}时(%)'].append(day_percent[hour])
                
                # 计算汇总统计
                avg_original = day_original.mean()
                avg_enhanced = day_enhanced.mean()
                total_original = day_original.sum()
                total_enhanced = day_enhanced.sum()
                
                data['增幅前平均出力(万kW)'].append(avg_original)
                data['增幅后平均出力(万kW)'].append(avg_enhanced)
                data['平均出力变化(万kW)'].append(avg_enhanced - avg_original)
                data['平均出力变化率(%)'].append(((avg_enhanced - avg_original) / avg_original * 100) if avg_original != 0 else 0)
                data['增幅前总发电量(万kWH)'].append(total_original)
                data['增幅后总发电量(万kWH)'].append(total_enhanced)
                data['总发电量变化(万kWH)'].append(total_enhanced - total_original)
                data['总发电量变化率(%)'].append(((total_enhanced - total_original) / total_original * 100) if total_original != 0 else 0)
                
                day_idx += 1
                hour_idx += 24
                if day_idx >= year_days:
                    break
            if day_idx >= year_days:
                break
        
        df = pd.DataFrame(data)
        
        # 保存到Excel，按季节分组到不同的sheet
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 按季节分组
        seasons = ['春季', '夏季', '秋季', '冬季']
        season_data = {season: df[df['季节'] == season].copy() for season in seasons}
        
        # 使用ExcelWriter保存多个sheet
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            for season in seasons:
                if len(season_data[season]) > 0:
                    # 删除季节列（因为sheet名已经表示季节）
                    season_df = season_data[season].drop(columns=['季节'])
                    season_df.to_excel(writer, sheet_name=season, index=False)
                    
                    # 计算每个季节的统计信息（基于8760小时数组）
                    season_hours = []
                    for start_hour, end_hour in season_hour_ranges[season]:
                        season_hours.extend(range(start_hour, min(end_hour, len(original_curves))))
                    if len(season_hours) > 0:
                        season_original = original_curves[season_hours]
                        season_enhanced = enhanced_curves[season_hours]
                        print(f"  {season}: {len(season_data[season])}天")
                        print(f"    增幅前平均出力: {season_original.mean():.2f} 万kW")
                        print(f"    增幅后平均出力: {season_enhanced.mean():.2f} 万kW")
                        print(f"    增幅前总发电量: {season_original.sum():.2f} 万kWH")
                        print(f"    增幅后总发电量: {season_enhanced.sum():.2f} 万kWH")
        
        print(f"\n增幅前后对比表（按天，按季节分sheet）已保存到: {output_file}")
        print(f"  格式：按天展示（每天一行，24小时横向排列）")
        print(f"  总天数: {year_days} 天")
        print(f"  增幅前平均出力: {original_curves.mean():.2f} 万kW")
        print(f"  增幅后平均出力: {enhanced_curves.mean():.2f} 万kW")
        print(f"  增幅前总发电量: {original_curves.sum():.2f} 万kWH")
        print(f"  增幅后总发电量: {enhanced_curves.sum():.2f} 万kWH")
    
    @staticmethod
    def process_daily_transmission_curves(
        monthly_hydro_generation: np.ndarray,
        hourly_wind_power: np.ndarray,
        hourly_solar_power: np.ndarray,
        transmission_curves: Dict[str, np.ndarray],
        power_sources_config: Optional[Dict] = None,
        thermal_installed_capacity: float = 0,
        thermal_utilization_rate: float = 0.32,
        gas_installed_capacity: float = 0,
        hourly_csp_power: Optional[np.ndarray] = None,
        hourly_gas_power: Optional[np.ndarray] = None,
        enhance_clean_energy_seasons: bool = True,
        high_clean_energy_seasons: Optional[List[str]] = None,
        power_increase_factor: float = 1.15,
        peak_extension_hours: int = 2,
        return_before_enhancement: bool = False
    ):
        """
        生成每日输电曲线（8760小时，每天24小时）
        
        参数:
        - monthly_hydro_generation: 12个月的水电发电量（万kWH）
        - hourly_wind_power: 8760小时的风电出力（万kW）
        - hourly_solar_power: 8760小时的光伏出力（万kW）
        - transmission_curves: 各季节的三段线曲线字典（包含'spring', 'summer', 'autumn', 'winter'）
        - power_sources_config: 电源配置字典（可选）
        - thermal_installed_capacity: 火电装机容量（万kW）
        - thermal_utilization_rate: 火电利用率，默认32%
        - gas_installed_capacity: 气电装机容量（万kW）
        - hourly_csp_power: 8760小时的光热出力（万kW，可选）
        - hourly_gas_power: 8760小时的气电出力（万kW，可选）。如果提供，将从8760小时数据计算每日发电量
        - enhance_clean_energy_seasons: 是否对清洁能源出力高的季节进行增幅处理
        - high_clean_energy_seasons: 清洁能源出力高的季节列表（可选）
        - power_increase_factor: 功率增加系数，默认1.15
        - peak_extension_hours: 高峰时长延长小时数，默认2小时
        - return_before_enhancement: 是否返回增幅前的曲线，默认False。如果为True，返回(增幅前曲线, 增幅后曲线)的元组
        
        返回:
        - 如果return_before_enhancement=False: 8760小时的输电曲线数组（万kW，增幅后）
        - 如果return_before_enhancement=True: (增幅前曲线, 增幅后曲线) 的元组
        """
        # 每月天数（固定365天，8760小时）
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        
        # 季节月份映射（month索引：0=1月, 1=2月, ..., 11=12月）
        # 春季(3-5月): month=2,3,4
        # 夏季(6-8月): month=5,6,7
        # 秋季(9-11月): month=8,9,10
        # 冬季(12-2月): month=11,0,1
        def get_season_from_month(month: int) -> str:
            if month in [2, 3, 4]:  # 3-5月
                return 'spring'
            elif month in [5, 6, 7]:  # 6-8月
                return 'summer'
            elif month in [8, 9, 10]:  # 9-11月
                return 'autumn'
            else:  # 12-2月: month in [11, 0, 1]
                return 'winter'
        
        # 检查曲线格式标识
        spring_is_ratio = transmission_curves.get('spring_is_ratio', True)
        spring_is_allocation = transmission_curves.get('spring_is_allocation', False)
        summer_is_ratio = transmission_curves.get('summer_is_ratio', True)
        summer_is_allocation = transmission_curves.get('summer_is_allocation', False)
        autumn_is_ratio = transmission_curves.get('autumn_is_ratio', True)
        autumn_is_allocation = transmission_curves.get('autumn_is_allocation', False)
        winter_is_ratio = transmission_curves.get('winter_is_ratio', True)
        winter_is_allocation = transmission_curves.get('winter_is_allocation', False)
        
        # 计算火电每日发电量（所有天都一样）
        thermal_daily = thermal_installed_capacity * thermal_utilization_rate * 24 if thermal_installed_capacity > 0 else 0
        
        # 气电每日发电量将从8760小时数据中逐日计算（如果提供了数据）
        # 这里先设为0，后续在循环中计算
        use_gas_hourly_data = hourly_gas_power is not None and len(hourly_gas_power) == 8760
        
        # 初始化8760小时曲线（固定365天）
        hours_per_year = 8760
        daily_curves = np.zeros(hours_per_year)
        if return_before_enhancement:
            daily_curves_before = np.zeros(hours_per_year)
        
        # 逐月、逐日处理
        hour_idx = 0
        for month in range(12):
            month_days_count = monthly_days[month]
            season = get_season_from_month(month)
            
            # 获取该季节的三段线曲线
            season_curve = transmission_curves[season]
            season_is_ratio = transmission_curves.get(f'{season}_is_ratio', True)
            season_is_allocation = transmission_curves.get(f'{season}_is_allocation', False)
            
            # 计算该月每日平均水电发电量
            monthly_hydro = monthly_hydro_generation[month]
            daily_hydro = monthly_hydro / month_days_count  # 万kWH/天
            
            # 逐日处理
            for day in range(month_days_count):
                day_start_hour = hour_idx
                day_end_hour = min(hour_idx + 24, len(daily_curves))
                
                if day_start_hour >= len(daily_curves):
                    break
                
                # 计算该日的风光发电量（24小时总和，万kWH/天）
                day_wind_generation = np.sum(hourly_wind_power[day_start_hour:day_end_hour])  # 万kWH
                day_solar_generation = np.sum(hourly_solar_power[day_start_hour:day_end_hour])  # 万kWH
                
                # 计算该日的光热发电量（如果有）
                day_csp_generation = 0
                if hourly_csp_power is not None:
                    day_csp_generation = np.sum(hourly_csp_power[day_start_hour:day_end_hour])  # 万kWH
                
                # 计算该日的气电发电量（如果有8760小时数据，则从数据中计算；否则为0）
                if use_gas_hourly_data:
                    day_gas_generation = np.sum(hourly_gas_power[day_start_hour:day_end_hour])  # 万kWH
                else:
                    day_gas_generation = 0  # 未提供8760小时数据时，气电发电量为0
                
                # 每日总发电量 = 水电 + 风电 + 光伏 + 光热 + 火电 + 气电
                daily_total_generation = (
                    daily_hydro + 
                    day_wind_generation + 
                    day_solar_generation + 
                    day_csp_generation + 
                    thermal_daily + 
                    day_gas_generation
                )  # 万kWH/天
                
                # 根据每日发电量和季节三段线曲线，生成该天的24小时曲线（增幅前）
                day_24h_curve_before = DailyToHourlyCurve.convert_daily_to_hourly(
                    daily_total_generation,
                    season_curve,
                    is_ratio_format=season_is_ratio,
                    is_allocation_format=season_is_allocation
                )
                
                # 如果该季节是清洁能源出力高的季节，进行增幅处理
                if enhance_clean_energy_seasons and high_clean_energy_seasons and season in high_clean_energy_seasons:
                    day_24h_curve_after = DailyToHourlyCurve.enhance_transmission_curve_for_clean_energy(
                        day_24h_curve_before.copy(),
                        power_increase_factor=power_increase_factor,
                        peak_extension_hours=peak_extension_hours
                    )
                else:
                    day_24h_curve_after = day_24h_curve_before.copy()
                
                # 存储增幅前的24小时曲线（如果需要）
                day_hours = day_end_hour - day_start_hour
                if return_before_enhancement:
                    daily_curves_before[day_start_hour:day_end_hour] = day_24h_curve_before[:day_hours]
                
                # 存储增幅后的24小时曲线
                daily_curves[day_start_hour:day_end_hour] = day_24h_curve_after[:day_hours]
                
                hour_idx += 24
                if hour_idx >= len(daily_curves):
                    break
        
        if return_before_enhancement:
            return daily_curves_before, daily_curves
        else:
            return daily_curves
    
    @staticmethod
    def save_daily_curves_to_excel(
        daily_curves: np.ndarray,
        output_file: str,
        sheet_name: str = '最终输电曲线'
    ):
        """
        保存每日输电曲线（8760小时）到Excel文件（横向排列：每天一行，24小时作为24列）
        
        参数:
        - daily_curves: 8760小时的输电曲线数组（万kW）
        - output_file: 输出文件路径
        - sheet_name: Excel sheet名称
        """
        hours_per_year = 8760
        if len(daily_curves) != hours_per_year:
            raise ValueError(f"每日曲线必须为8760小时（365天），实际为{len(daily_curves)}小时")
        
        year_days = 365
        
        # 季节判断函数
        def get_season_from_month(month: int) -> str:
            """根据月份返回季节名称"""
            if month in [2, 3, 4]:  # 3-5月
                return '春季'
            elif month in [5, 6, 7]:  # 6-8月
                return '夏季'
            elif month in [8, 9, 10]:  # 9-11月
                return '秋季'
            else:  # 12-2月: month in [11, 0, 1]
                return '冬季'
        
        # 生成日期信息（固定365天）
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        
        # 创建横向排列的数据：每天一行，24小时作为24列
        data = {
            '日期索引': [],
            '日期': [],
            '月份': [],
            '季节': []
        }
        
        # 添加24小时列名
        for hour in range(1, 25):
            data[f'小时{hour}时(万kW)'] = []
        
        day_idx = 0
        hour_idx = 0
        for month in range(12):
            season = get_season_from_month(month)
            for day in range(monthly_days[month]):
                # 日期信息
                data['日期索引'].append(day_idx)
                data['日期'].append(f"{month+1}月{day+1}日")
                data['月份'].append(month + 1)
                data['季节'].append(season)
                
                # 该天的24小时数据
                for hour in range(24):
                    data[f'小时{hour+1}时(万kW)'].append(daily_curves[hour_idx])
                    hour_idx += 1
                
                day_idx += 1
                if day_idx >= year_days:
                    break
            if day_idx >= year_days:
                break
        
        df = pd.DataFrame(data)
        
        # 保存到Excel（同时保存两个sheet：每日曲线和典型日曲线）
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 从8760小时曲线中提取4个季节的典型日曲线
        # 春季(3-5月): month=2,3,4
        # 夏季(6-8月): month=5,6,7
        # 秋季(9-11月): month=8,9,10
        # 冬季(12-2月): month=11,0,1
        monthly_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        cumulative_days = [0]
        for i in range(11):
            cumulative_days.append(cumulative_days[-1] + monthly_days[i])
        
        # 提取春季典型日（3-5月，共92天）
        spring_hours = []
        for month in [2, 3, 4]:  # 3-5月（0-based）
            start_day = cumulative_days[month]
            end_day = cumulative_days[month] + monthly_days[month]
            for day in range(start_day, end_day):
                start_hour = day * 24
                end_hour = start_hour + 24
                spring_hours.extend(daily_curves[start_hour:end_hour])
        
        # 提取夏季典型日（6-8月，共92天）
        summer_hours = []
        for month in [5, 6, 7]:  # 6-8月（0-based）
            start_day = cumulative_days[month]
            end_day = cumulative_days[month] + monthly_days[month]
            for day in range(start_day, end_day):
                start_hour = day * 24
                end_hour = start_hour + 24
                summer_hours.extend(daily_curves[start_hour:end_hour])
        
        # 提取秋季典型日（9-11月，共91天）
        autumn_hours = []
        for month in [8, 9, 10]:  # 9-11月（0-based）
            start_day = cumulative_days[month]
            end_day = cumulative_days[month] + monthly_days[month]
            for day in range(start_day, end_day):
                start_hour = day * 24
                end_hour = start_hour + 24
                autumn_hours.extend(daily_curves[start_hour:end_hour])
        
        # 提取冬季典型日（12-2月，共90天）
        winter_hours = []
        # 12月
        start_day = cumulative_days[11]
        end_day = cumulative_days[11] + monthly_days[11]
        for day in range(start_day, end_day):
            start_hour = day * 24
            end_hour = start_hour + 24
            winter_hours.extend(daily_curves[start_hour:end_hour])
        # 1月
        start_day = 0
        end_day = monthly_days[0]
        for day in range(start_day, end_day):
            start_hour = day * 24
            end_hour = start_hour + 24
            winter_hours.extend(daily_curves[start_hour:end_hour])
        # 2月
        start_day = cumulative_days[1]
        end_day = cumulative_days[1] + monthly_days[1]
        for day in range(start_day, end_day):
            start_hour = day * 24
            end_hour = start_hour + 24
            winter_hours.extend(daily_curves[start_hour:end_hour])
        
        # 计算4个季节的平均典型日曲线（24小时）
        spring_typical = np.array(spring_hours).reshape(-1, 24).mean(axis=0)
        summer_typical = np.array(summer_hours).reshape(-1, 24).mean(axis=0)
        autumn_typical = np.array(autumn_hours).reshape(-1, 24).mean(axis=0)
        winter_typical = np.array(winter_hours).reshape(-1, 24).mean(axis=0)
        
        # 创建典型日曲线DataFrame（24行，包含4个季节，用于加载程序）
        typical_day_df = pd.DataFrame({
            '小时': range(1, 25),
            '春季': spring_typical,
            '夏季': summer_typical,
            '秋季': autumn_typical,
            '冬季': winter_typical
        })
        
        # 创建纵向格式的DataFrame（8760行，用于优化模型加载）
        hourly_df = pd.DataFrame({
            '小时': range(1, hours_per_year + 1),
            '输电曲线(万kW)': daily_curves
        })
        
        # 使用ExcelWriter保存多个sheet
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            # Sheet 1: 每日曲线（横向排列，365行）
            df.to_excel(writer, sheet_name='每日曲线', index=False)
            # Sheet 2: 典型日曲线（24行，包含4个季节，用于加载程序）
            typical_day_df.to_excel(writer, sheet_name='典型日曲线', index=False)
            # Sheet 3: 8760小时纵向格式（用于优化模型加载，确保每日通道出力不同）
            hourly_df.to_excel(writer, sheet_name=sheet_name, index=False)
        
        print(f"\n每日输电曲线已保存到: {output_file}")
        print(f"  Sheet 1 '每日曲线'：横向排列（每天一行，24小时作为24列）")
        print(f"  Sheet 2 '典型日曲线'：传统格式（24行，包含春季/夏季/秋季/冬季4列，用于加载程序）")
        print(f"  Sheet 3 '{sheet_name}'：纵向格式（8760行，列名'输电曲线(万kW)'，用于优化模型加载）")
        print(f"  总小时数: {len(daily_curves)} 小时")
        print(f"  总天数: {year_days} 天")
        print(f"  曲线范围: {daily_curves.min():.2f} - {daily_curves.max():.2f} 万kW")
        print(f"  平均出力: {daily_curves.mean():.2f} 万kW")
        print(f"  总发电量: {daily_curves.sum():.2f} 万kWH")
        print(f"  春季典型日平均出力: {spring_typical.mean():.2f} 万kW")
        print(f"  夏季典型日平均出力: {summer_typical.mean():.2f} 万kW")
        print(f"  秋季典型日平均出力: {autumn_typical.mean():.2f} 万kW")
        print(f"  冬季典型日平均出力: {winter_typical.mean():.2f} 万kW")



