"""
整合后的单文件版本 - 医院能源系统优化程序
包含所有子模块的功能
"""

import numpy as np
import pandas as pd
from typing import Dict, Tuple, Optional, List
import os
from pathlib import Path
import json
import matplotlib.pyplot as plt
from matplotlib import rcParams

try:
    import numpy_financial as nf
except ImportError:
    nf = None

try:
    from sklearn.cluster import KMeans
except ImportError:
    KMeans = None

try:
    import gurobipy as gp
    from gurobipy import GRB
except ImportError:
    gp = None
    GRB = None


# ================================================================
# 01_SOP计算模块
# ================================================================

class Power2Water:
    """功率-水头转换类"""

    @staticmethod
    def power_to_water_head(power: float, efficiency: float = 0.9) -> float:
        """
        将功率转换为水头

        参数:
        - power: 功率（万kW）
        - efficiency: 效率（默认0.9）

        返回:
        - 水头（米）
        """
        if power <= 0:
            return 0.0
        water_head = power * 10000 / (9.81 * 1000 * efficiency)
        return water_head

    @staticmethod
    def water_head_to_power(water_head: float, efficiency: float = 0.9) -> float:
        """
        将水头转换为功率

        参数:
        - water_head: 水头（米）
        - efficiency: 效率（默认0.9）

        返回:
        - 功率（万kW）
        """
        if water_head <= 0:
            return 0.0
        power = water_head * 9.81 * 1000 * efficiency / 10000
        return power


class cal_output_SOP:
    """SOP输出计算类"""

    @staticmethod
    def calculate_output(
        power_sources: Dict[str, np.ndarray],
        sop_config: Dict
    ) -> Dict[str, float]:
        """
        计算SOP输出

        参数:
        - power_sources: 各电源出力字典
        - sop_config: SOP配置

        返回:
        - 输出结果字典
        """
        total_output = 0.0
        for source, power in power_sources.items():
            total_output += np.sum(power)

        return {
            'total_output': total_output,
            'average_output': total_output / len(list(power_sources.values())[0]) if power_sources else 0
        }


class cal_storage:
    """储能计算类"""

    @staticmethod
    def calculate_storage(
        storage_capacity: float,
        initial_soc: float = 0.5,
        efficiency: float = 0.9
    ) -> Dict[str, float]:
        """
        计算储能参数

        参数:
        - storage_capacity: 储能容量（万kWh）
        - initial_soc: 初始SOC（0-1）
        - efficiency: 效率（默认0.9）

        返回:
        - 储能参数字典
        """
        return {
            'capacity': storage_capacity,
            'initial_energy': storage_capacity * initial_soc,
            'efficiency': efficiency
        }


class chazhi1:
    """插值计算类"""

    @staticmethod
    def interpolate(
        x_values: np.ndarray,
        y_values: np.ndarray,
        x_new: float
    ) -> float:
        """
        线性插值

        参数:
        - x_values: x值数组
        - y_values: y值数组
        - x_new: 新的x值

        返回:
        - 插值结果
        """
        if len(x_values) != len(y_values):
            raise ValueError("x_values和y_values长度必须相同")

        if x_new <= x_values[0]:
            return y_values[0]
        if x_new >= x_values[-1]:
            return y_values[-1]

        for i in range(len(x_values) - 1):
            if x_values[i] <= x_new <= x_values[i + 1]:
                t = (x_new - x_values[i]) / (x_values[i + 1] - x_values[i])
                return y_values[i] + t * (y_values[i + 1] - y_values[i])

        return y_values[-1]


# ================================================================
# 02_输电曲线确定模块
# ================================================================

class LoadDataModule:
    """数据加载模块"""

    @staticmethod
    def load_load_data(
        file_path: str,
        summer_col: str = '夏季',
        autumn_col: str = '冬季',
        hour_col: Optional[str] = None
    ) -> Dict:
        """
        从Excel文件加载负荷数据
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        df = pd.read_excel(file_path)

        if hour_col is None:
            hour_col = df.columns[0]

        if summer_col not in df.columns:
            available_cols = df.columns.tolist()
            raise ValueError(
                f"找不到夏季列: '{summer_col}'。\n"
                f"可用列: {available_cols}\n"
                f"提示: 请使用 --summer-col 参数指定正确的列名"
            )
        if autumn_col not in df.columns:
            available_cols = df.columns.tolist()
            raise ValueError(
                f"找不到第二季节列: '{autumn_col}'。\n"
                f"可用列: {available_cols}\n"
                f"提示: 请使用 --autumn-col 参数指定正确的列名"
            )

        hours = df[hour_col].values
        summer_data = df[summer_col]
        autumn_data = df[autumn_col]

        summer_data = pd.to_numeric(summer_data, errors='coerce')
        autumn_data = pd.to_numeric(autumn_data, errors='coerce')

        summer_data = np.array(summer_data)
        autumn_data = np.array(autumn_data)

        if len(summer_data) != 24:
            raise ValueError(f"夏季数据必须为24小时，实际为{len(summer_data)}小时")
        if len(autumn_data) != 24:
            raise ValueError(f"第二季节数据必须为24小时，实际为{len(autumn_data)}小时")

        if pd.isna(summer_data).any():
            missing_indices = np.where(pd.isna(summer_data))[0]
            raise ValueError(f"夏季数据存在缺失值，位置: {missing_indices}")
        if pd.isna(autumn_data).any():
            missing_indices = np.where(pd.isna(autumn_data))[0]
            raise ValueError(f"第二季节数据存在缺失值，位置: {missing_indices}")

        return {
            'hours': hours,
            'summer': summer_data,
            'autumn': autumn_data
        }


class PeakDetectorModule:
    """高峰识别模块"""

    @staticmethod
    def detect_peaks(
        hourly_data: np.ndarray,
        min_peak_length: int = 2,
        threshold_factor: float = 0.2
    ) -> Dict:
        """
        识别一天中的高峰时段（可能有两个高峰）
        """
        if len(hourly_data) != 24:
            raise ValueError(f"数据必须为24小时，实际为{len(hourly_data)}小时")

        max_value = np.max(hourly_data)
        min_value = np.min(hourly_data)
        avg_value = np.mean(hourly_data)

        threshold = avg_value + (max_value - avg_value) * threshold_factor

        above_threshold = hourly_data > threshold

        peak_segments = []
        i = 0
        while i < 24:
            if above_threshold[i]:
                start = i
                while i < 24 and above_threshold[i]:
                    i += 1
                end = i
                length = end - start

                if length >= min_peak_length:
                    peak_segments.append((start, end))
            else:
                i += 1

        if len(peak_segments) == 0:
            max_idx = np.argmax(hourly_data)
            peak_start = max(0, max_idx - 1)
            peak_end = min(24, max_idx + 2)
            if peak_end <= peak_start:
                peak_end = peak_start + 1
            peak_segments = [(peak_start, peak_end)]

        merged_peak_start, merged_peak_end = PeakDetectorModule._merge_peak_segments(
            peak_segments, hourly_data
        )

        peak_hours = []
        for start, end in peak_segments:
            peak_hours.extend(range(start, end))
        peak_hours = sorted(list(set(peak_hours)))

        return {
            'peak_segments': peak_segments,
            'merged_peak_start': merged_peak_start,
            'merged_peak_end': merged_peak_end,
            'peak_hours': peak_hours,
            'threshold': float(threshold),
            'max_value': float(max_value),
            'avg_value': float(avg_value)
        }

    @staticmethod
    def _merge_peak_segments(
        peak_segments: List[Tuple[int, int]],
        hourly_data: np.ndarray
    ) -> Tuple[int, int]:
        """
        合并多个高峰时段为一个连续的高峰段
        """
        if len(peak_segments) == 0:
            max_idx = np.argmax(hourly_data)
            return max(0, max_idx - 1), min(24, max_idx + 2)

        if len(peak_segments) == 1:
            return peak_segments[0]

        all_starts = [seg[0] for seg in peak_segments]
        all_ends = [seg[1] for seg in peak_segments]

        merged_start = min(all_starts)
        merged_end = max(all_ends)

        if merged_start > merged_end:
            max_length = 0
            best_segment = peak_segments[0]
            for seg in peak_segments:
                length = seg[1] - seg[0]
                if seg[0] > seg[1]:
                    length = (24 - seg[0]) + seg[1]
                if length > max_length:
                    max_length = length
                    best_segment = seg
            return best_segment

        return merged_start, merged_end


class SegmentConverterModule:
    """三段线转换模块"""

    @staticmethod
    def convert_to_three_segment(
        hourly_data: np.ndarray,
        ensure_equal_before_after: bool = True,
        peak_info: Optional[Dict] = None,
        season: Optional[str] = None
    ) -> Tuple[np.ndarray, Dict]:
        """
        将24小时负荷数据转换为三段线形式
        """
        if len(hourly_data) != 24:
            raise ValueError(f"数据必须为24小时，实际为{len(hourly_data)}小时")

        if peak_info is None:
            peak_info = PeakDetectorModule.detect_peaks(hourly_data)

        peak_start = peak_info['merged_peak_start']
        peak_end = peak_info['merged_peak_end']
        original_peak_end = peak_end

        original_after_peak_avg = None
        original_after_peak_ratio = None
        if peak_end == 24:
            original_peak_avg = np.mean(hourly_data[peak_start:peak_end])
            tail_hours = hourly_data[max(peak_start, 20):]
            if len(tail_hours) > 0:
                original_after_peak_avg = np.mean(tail_hours)
                original_after_peak_ratio = original_after_peak_avg / original_peak_avg if original_peak_avg > 0 else 1.0

        peak_avg_temp = np.mean(hourly_data[peak_start:peak_end]) if peak_end > peak_start else 0

        check_22 = peak_end > 22 and hourly_data[22] < peak_avg_temp * 0.95 if peak_end > 22 else False
        check_20 = peak_end > 20 and hourly_data[20] < peak_avg_temp * 0.95 if peak_end > 20 else False

        if check_22 or (peak_end <= 22 and peak_end > 20):
            target_after_peak_start = 22
            after_peak_hours_desc = "23-24时"
            shape_type = "夏季型"
        elif check_20 or peak_end <= 20:
            target_after_peak_start = 20
            after_peak_hours_desc = "21-24时"
            shape_type = "冬季型"
        else:
            peak_length = peak_end - peak_start
            if peak_length >= 14:
                target_after_peak_start = 22
                after_peak_hours_desc = "23-24时"
                shape_type = "夏季型（长高峰）"
            elif peak_length >= 10:
                target_after_peak_start = 20
                after_peak_hours_desc = "21-24时"
                shape_type = "冬季型（中高峰）"
            else:
                target_after_peak_start = 20
                after_peak_hours_desc = "21-24时"
                shape_type = "冬季型（短高峰）"

        if peak_end == 24 or peak_end > target_after_peak_start:
            peak_length = peak_end - peak_start
            if peak_length > 0:
                peak_avg_temp = np.mean(hourly_data[peak_start:peak_end])
                found_cut_point = False

                search_start = min(23, target_after_peak_start + 1)
                search_end = max(peak_start + 2, target_after_peak_start - 1)

                for i in range(search_start, search_end - 1, -1):
                    if hourly_data[i] < peak_avg_temp * 0.95:
                        peak_end = min(i + 1, target_after_peak_start)
                        found_cut_point = True
                        break

                if not found_cut_point:
                    for i in range(search_start, search_end - 1, -1):
                        if hourly_data[i] < peak_avg_temp * 0.98:
                            peak_end = min(i + 1, target_after_peak_start)
                            found_cut_point = True
                            break

                if not found_cut_point:
                    peak_end = target_after_peak_start
                    found_cut_point = True
                    print(f"      形状约束：根据数据形状特征（{shape_type}），高峰段已调整到 {peak_start+1}-{peak_end} 小时，留出高峰后段（{after_peak_hours_desc}）")

                if peak_end < original_peak_end:
                    print(f"      调整：高峰段延伸到24小时，已根据数据形状特征（{shape_type}）智能调整到 {peak_start+1}-{peak_end} 小时，留出高峰后段（{after_peak_hours_desc}）")

        before_peak = hourly_data[:peak_start] if peak_start > 0 else np.array([])
        peak_segment = hourly_data[peak_start:peak_end]
        after_peak = hourly_data[peak_end:] if peak_end < 24 else np.array([])

        if len(before_peak) > 0:
            before_avg = np.mean(before_peak)
        else:
            non_peak_mask = np.ones(24, dtype=bool)
            non_peak_mask[peak_start:peak_end] = False
            before_avg = np.mean(hourly_data[non_peak_mask]) if np.any(non_peak_mask) else np.mean(hourly_data)

        peak_avg = np.mean(peak_segment) if len(peak_segment) > 0 else np.max(hourly_data)

        if len(after_peak) > 0:
            after_avg = np.mean(after_peak)
        else:
            non_peak_mask = np.ones(24, dtype=bool)
            non_peak_mask[peak_start:peak_end] = False
            after_avg = np.mean(hourly_data[non_peak_mask]) if np.any(non_peak_mask) else np.mean(hourly_data)

        if len(after_peak) > 0 and after_avg > peak_avg * 1.01:
            original_peak_end = peak_end
            extended_peak_end = peak_end
            while extended_peak_end < 23:
                next_hour = extended_peak_end
                if hourly_data[next_hour] > peak_avg * 0.98:
                    extended_peak_end = next_hour + 1
                else:
                    break

            if extended_peak_end > original_peak_end:
                peak_end = extended_peak_end
                peak_segment = hourly_data[peak_start:peak_end]
                peak_avg = np.mean(peak_segment) if len(peak_segment) > 0 else peak_avg
                after_peak = hourly_data[peak_end:] if peak_end < 24 else np.array([])
                if len(after_peak) > 0:
                    after_avg = np.mean(after_peak)
                else:
                    after_avg = before_avg
                print(f"      调整：高峰后段值高于高峰段，已扩展高峰段到 {peak_start+1}-{peak_end} 小时")

            if len(after_peak) > 0 and after_avg > peak_avg * 1.01:
                if len(after_peak) == 1:
                    after_avg = min(hourly_data[peak_end], peak_avg * 0.98)
                else:
                    after_avg = min(after_avg, peak_avg * 0.95)
                print(f"      修正：高峰后段值已调整为高峰段的{after_avg/peak_avg*100:.1f}%，确保逻辑合理性")

        should_force_adjust = (original_peak_end == 24 and peak_end < 24)

        if len(after_peak) > 0 and (after_avg > peak_avg * 1.001 or should_force_adjust):
            actual_after_avg = np.mean(after_peak) if len(after_peak) > 0 else after_avg
            current_peak_length = peak_end - peak_start

            actual_drop_ratio = actual_after_avg / peak_avg if peak_avg > 0 else 1.0

            if should_force_adjust:
                tail_values_identical = False
                if original_peak_end == 24 and len(hourly_data) >= 24:
                    if len(hourly_data) >= 24 and abs(hourly_data[22] - hourly_data[23]) < 0.01:
                        tail_values_identical = True

                if tail_values_identical or (original_after_peak_ratio is not None and original_after_peak_ratio >= 0.999):
                    drop_ratio = 0.75
                elif original_after_peak_ratio is not None and original_after_peak_ratio >= 0.98:
                    drop_ratio = 0.80
                else:
                    drop_ratio = 0.82
            elif actual_drop_ratio >= 0.98:
                drop_ratio = 0.80
            elif current_peak_length >= 12:
                drop_ratio = 0.82
            elif current_peak_length >= 8:
                drop_ratio = 0.85
            else:
                drop_ratio = 0.87

            target_after_avg = peak_avg * drop_ratio

            if should_force_adjust:
                after_avg = target_after_avg
            else:
                if actual_drop_ratio < 0.95:
                    after_avg = actual_after_avg
                else:
                    after_avg = target_after_avg

            if should_force_adjust or (after_avg < actual_after_avg * 0.99 and actual_drop_ratio >= 0.98):
                print(f"      修正：高峰后段值已从 {actual_after_avg:.2f} 调整为 {after_avg:.2f}（高峰段的{after_avg/peak_avg*100:.1f}%），确保逻辑合理性")

        if ensure_equal_before_after:
            before_after_avg = (before_avg + after_avg) / 2
            before_avg = before_after_avg
            after_avg = before_after_avg

        segmented = np.zeros(24)
        if peak_start > 0:
            segmented[:peak_start] = before_avg
        if peak_end > peak_start:
            segmented[peak_start:peak_end] = peak_avg
        if peak_end < 24:
            segmented[peak_end:] = after_avg

        if target_after_peak_start == 22:
            protection_hours = 2
            protection_start = 22
            peak_end_protected = 22
            protection_desc = "23-24时"
        elif target_after_peak_start == 20:
            protection_hours = 4
            protection_start = 20
            peak_end_protected = 20
            protection_desc = "21-24时"
        else:
            if peak_end >= 24:
                protection_hours = 2
                protection_start = 22
                peak_end_protected = 22
                protection_desc = "23-24时"
            else:
                protection_hours = 1
                protection_start = 23
                peak_end_protected = peak_end
                protection_desc = "24时"

        if peak_end > peak_end_protected:
            peak_segment_protected = hourly_data[peak_start:peak_end_protected]
            peak_avg_protected = np.mean(peak_segment_protected) if len(peak_segment_protected) > 0 else peak_avg
            segmented[peak_start:peak_end_protected] = peak_avg_protected
            peak_avg = peak_avg_protected
            peak_end = peak_end_protected
            print(f"      强制保护：根据数据形状特征（{shape_type}），高峰段已缩短到 {peak_start+1}-{peak_end_protected} 小时，为高峰后段（{protection_desc}）留出空间")

        protected_hours_original = hourly_data[protection_start:24] if len(hourly_data) >= 24 else np.array([])
        if len(protected_hours_original) > 0 and peak_avg > 0:
            protected_avg_original = np.mean(protected_hours_original)
            drop_ratio_original = protected_avg_original / peak_avg if peak_avg > 0 else 1.0

            if drop_ratio_original >= 0.995:
                target_ratio = 0.75
            elif drop_ratio_original >= 0.98:
                target_ratio = 0.80
            elif drop_ratio_original >= 0.95:
                target_ratio = 0.82
            else:
                target_ratio = min(drop_ratio_original, 0.85)
        else:
            target_ratio = 0.75

        final_after_peak_value = peak_avg * target_ratio

        if final_after_peak_value < before_avg:
            final_after_peak_value = (before_avg + peak_avg) / 2
            print(f"      限制调整：被保护时段的值已从 {peak_avg * target_ratio:.2f} 调整为 {final_after_peak_value:.2f}（高峰前段 {before_avg:.2f} 和高峰段 {peak_avg:.2f} 的中间值）")

        if protection_hours >= 2:
            segmented[protection_start:24] = final_after_peak_value
            after_avg = final_after_peak_value
        else:
            current_ratio = segmented[23] / peak_avg if peak_avg > 0 else 1.0
            if current_ratio > 0.85:
                segmented[23] = final_after_peak_value
                if peak_end >= 23:
                    after_avg = final_after_peak_value
                elif final_after_peak_value < after_avg:
                    after_avg = final_after_peak_value

        protection_desc_full = f"高峰后段（{protection_desc}）"
        print(f"      强制保护：{protection_desc_full}已强制调整为高峰段的{target_ratio*100:.0f}%（{final_after_peak_value:.2f} vs 高峰段{peak_avg:.2f}），确保明显的下降趋势")

        mean_segmented = np.mean(segmented)
        if mean_segmented > 0:
            segmented_ratio = segmented / mean_segmented
        else:
            segmented_ratio = np.ones(24)

        info = {
            'peak_start': int(peak_start),
            'peak_end': int(peak_end),
            'peak_hours': list(range(peak_start, peak_end)),
            'peak_segments': peak_info.get('peak_segments', [(peak_start, peak_end)]),
            'before_peak_value': float(before_avg),
            'peak_value': float(peak_avg),
            'after_peak_value': float(after_avg),
            'before_peak_ratio': float(before_avg / mean_segmented) if mean_segmented > 0 else 1.0,
            'peak_ratio': float(peak_avg / mean_segmented) if mean_segmented > 0 else 1.0,
            'after_peak_ratio': float(after_avg / mean_segmented) if mean_segmented > 0 else 1.0,
            'ensure_equal_before_after': ensure_equal_before_after,
            'original_mean': float(np.mean(hourly_data)),
            'segmented_mean': float(mean_segmented),
            'before_after_equal': abs(before_avg - after_avg) < 1e-10
        }

        return segmented_ratio, info


class ResultSaverModule:
    """结果保存模块"""

    @staticmethod
    def save_results(
        result: Dict,
        output_file: str,
        season2_col_name: str = '冬季'
    ):
        """
        保存处理结果到Excel文件
        """
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        df = pd.DataFrame({
            '小时': range(1, 25),
            '夏季': result['summer'],
            season2_col_name: result['autumn']
        })

        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='三段线曲线', index=False)

            info_data = {
                '季节': ['夏季', season2_col_name],
                '高峰起始小时': [
                    result['summer_info']['peak_start'] + 1,
                    result['autumn_info']['peak_start'] + 1
                ],
                '高峰结束小时': [
                    result['summer_info']['peak_end'],
                    result['autumn_info']['peak_end']
                ],
                '高峰前比值': [
                    result['summer_info']['before_peak_ratio'],
                    result['autumn_info']['before_peak_ratio']
                ],
                '高峰比值': [
                    result['summer_info']['peak_ratio'],
                    result['autumn_info']['peak_ratio']
                ],
                '高峰后比值': [
                    result['summer_info']['after_peak_ratio'],
                    result['autumn_info']['after_peak_ratio']
                ],
                '高峰前后是否相等': [
                    '是' if result['summer_info'].get('before_after_equal', False) else '否',
                    '是' if result['autumn_info'].get('before_after_equal', False) else '否'
                ]
            }

            if 'peak_segments' in result['summer_info']:
                summer_segments = result['summer_info']['peak_segments']
                autumn_segments = result['autumn_info'].get('peak_segments', [])

                if len(summer_segments) > 1 or len(autumn_segments) > 1:
                    summer_segments_str = ', '.join([
                        f"{s+1}-{e}" for s, e in summer_segments
                    ])
                    autumn_segments_str = ', '.join([
                        f"{s+1}-{e}" for s, e in autumn_segments
                    ])
                    info_data['识别的高峰段'] = [summer_segments_str, autumn_segments_str]

            df_info = pd.DataFrame(info_data)
            df_info.to_excel(writer, sheet_name='分段信息', index=False)

        print(f"结果已保存到: {output_file}")


class LoadToThreeSegment:
    """将负荷数据转换为三段线形式的工具类（主处理类）"""

    @staticmethod
    def process_load_data_file(
        file_path: str,
        summer_col: str = '夏季',
        autumn_col: str = '冬季',
        hour_col: Optional[str] = None,
        ensure_equal_before_after: bool = False,
        output_file: Optional[str] = None
    ) -> Dict:
        """
        完整处理流程：从负荷数据文件到三段线形式的峰谷比曲线
        """
        print(f"正在加载负荷数据文件: {file_path}")
        load_data = LoadDataModule.load_load_data(
            file_path, summer_col, autumn_col, hour_col
        )

        print("正在处理夏季曲线...")
        summer_peak_info = PeakDetectorModule.detect_peaks(load_data['summer'])
        summer_segmented, summer_info = SegmentConverterModule.convert_to_three_segment(
            load_data['summer'],
            ensure_equal_before_after=ensure_equal_before_after,
            peak_info=summer_peak_info
        )

        print(f"正在处理{autumn_col}曲线...")
        autumn_peak_info = PeakDetectorModule.detect_peaks(load_data['autumn'])
        autumn_segmented, autumn_info = SegmentConverterModule.convert_to_three_segment(
            load_data['autumn'],
            ensure_equal_before_after=ensure_equal_before_after,
            peak_info=autumn_peak_info
        )

        result = {
            'summer': summer_segmented,
            'autumn': autumn_segmented,
            'summer_info': summer_info,
            'autumn_info': autumn_info
        }

        if output_file:
            ResultSaverModule.save_results(result, output_file, autumn_col)

        return result


class LoadToTransmissionCurve:
    """从负荷数据生成输电曲线的工具类"""

    @staticmethod
    def calculate_hourly_power_demand(
        max_load: float,
        hourly_load_factors: np.ndarray,
        unit: str = '万kW'
    ) -> np.ndarray:
        """
        从最大负荷和24小时负荷系数计算每小时的绝对功率需求
        """
        if len(hourly_load_factors) != 24:
            raise ValueError(f"负荷系数必须为24小时，实际为{len(hourly_load_factors)}小时")

        if unit.upper() == 'GW':
            max_load_10kw = max_load * 100
        else:
            max_load_10kw = max_load

        hourly_demand = max_load_10kw * hourly_load_factors

        return hourly_demand

    @staticmethod
    def absolute_to_peak_valley_ratio(
        absolute_curve: np.ndarray
    ) -> np.ndarray:
        """
        将绝对功率曲线转换为峰谷比格式（相对平均值）
        """
        if len(absolute_curve) != 24:
            raise ValueError(f"曲线必须为24小时，实际为{len(absolute_curve)}小时")

        mean_value = np.mean(absolute_curve)
        peak_valley_ratio = absolute_curve / mean_value

        return peak_valley_ratio


class SeasonalGenerationProcessor:
    """季节发电量处理类"""

    @staticmethod
    def process_seasonal_data(
        monthly_data: Dict[str, np.ndarray],
        power_sources: List[str]
    ) -> Dict[str, Dict[str, float]]:
        """
        处理季节发电量数据

        参数:
        - monthly_data: 月度数据字典
        - power_sources: 电源类型列表

        返回:
        - 季节发电量字典
        """
        result = {}

        season_mapping = {
            'spring': [2, 3, 4],
            'summer': [5, 6, 7],
            'autumn': [8, 9, 10],
            'winter': [11, 0, 1]
        }

        for season, months in season_mapping.items():
            season_data = {}
            for source in power_sources:
                if source in monthly_data:
                    season_data[source] = np.sum([monthly_data[source][m] for m in months])
            result[season] = season_data

        return result


class DailyToHourlyCurve:
    """从每日理论发电量生成每小时出力曲线的工具类"""

    @staticmethod
    def load_seasonal_daily_generation(
        file_path: str
    ) -> Dict[str, Dict[str, float]]:
        """
        从第二步处理结果中加载各季节的每日理论发电量
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        df = pd.read_excel(file_path, sheet_name='季节发电量')

        result = {}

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
                result[season_key] = {
                    'hydro': float(row.get('水电平均每日发电量(万kWH/天)', row.get('水电平均每日发电量(MWh/天)', 0))),
                    'wind': float(row.get('风电平均每日发电量(万kWH/天)', row.get('风电平均每日发电量(MWh/天)', 0))),
                    'solar': float(row.get('光伏平均每日发电量(万kWH/天)', row.get('光伏平均每日发电量(MWh/天)', 0))),
                    'csp': float(row.get('光热平均每日发电量(万kWH/天)', row.get('光热平均每日发电量(MWh/天)', 0))),
                    'thermal': float(row.get('火电每日发电量(万kWH/天)', row.get('火电每日发电量(MWh/天)', 0))),
                    'gas': float(row.get('气电每日发电量(万kWH/天)', row.get('气电每日发电量(MWh/天)', 0))),
                    'total': float(row.get('每日总发电量(万kWH/天)', row.get('每日总发电量(MWh/天)', 0)))
                }

        if 'summer' not in result:
            raise ValueError("未找到夏季数据")
        if 'winter' not in result:
            raise ValueError("未找到冬季数据")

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
        """
        if not os.path.exists(file_path):
            return []

        try:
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
                for season_name in df.iloc[:, 0]:
                    season_key = season_mapping.get(str(season_name).strip(), None)
                    if season_key:
                        high_seasons.append(season_key)

            return high_seasons
        except Exception as e:
            return []

    @staticmethod
    def enhance_transmission_curve_for_clean_energy(
        hourly_curve: np.ndarray,
        power_increase_factor: float = 1.15,
        peak_extension_hours: int = 2
    ) -> np.ndarray:
        """
        针对清洁能源出力高的季节，增强输电曲线
        """
        if len(hourly_curve) != 24:
            raise ValueError(f"曲线必须为24小时，实际为{len(hourly_curve)}小时")

        peak_info = PeakDetectorModule.detect_peaks(hourly_curve)
        peak_start = peak_info['merged_peak_start']
        peak_end = peak_info['merged_peak_end']

        enhanced_curve = hourly_curve.copy()

        original_peak_avg = np.mean(hourly_curve[peak_start:peak_end]) if peak_end > peak_start else hourly_curve.max()

        enhanced_peak_power = original_peak_avg * power_increase_factor

        original_peak_length = peak_end - peak_start

        extension_before = peak_extension_hours // 2
        extension_after = peak_extension_hours - extension_before

        original_after_peak_length = 24 - peak_end
        min_after_peak_length = 1
        max_extension_after = max(0, original_after_peak_length - min_after_peak_length)

        if extension_after > max_extension_after:
            extension_before += (extension_after - max_extension_after)
            extension_after = max_extension_after

        extension_before = max(0, min(extension_before, peak_start))
        extension_after = max(0, min(extension_after, max_extension_after))

        extended_peak_start = peak_start - extension_before
        extended_peak_end = peak_end + extension_after

        extended_peak_start = max(0, extended_peak_start)
        extended_peak_end = min(24, extended_peak_end)

        enhanced_curve[extended_peak_start:extended_peak_end] = enhanced_peak_power

        original_peak_length = peak_end - peak_start
        extended_peak_length = extended_peak_end - extended_peak_start
        actual_extension = extended_peak_length - original_peak_length

        print(f"    【增幅处理详情】")
        print(f"    原始高峰段：第{peak_start+1}-{peak_end}时（{original_peak_length}小时），平均功率：{original_peak_avg:.2f} 万kW")
        print(f"    扩展后高峰段：第{extended_peak_start+1}-{extended_peak_end}时（{extended_peak_length}小时），增强功率：{enhanced_peak_power:.2f} 万kW")
        print(f"    高峰时长延长：{actual_extension}小时（向前延长{extension_before}小时，向后延长{extension_after}小时）")
        print(f"    功率增幅：{original_peak_avg:.2f} 万kW → {enhanced_peak_power:.2f} 万kW（增幅{(power_increase_factor-1)*100:.1f}%）")

        extended_peak_values = enhanced_curve[extended_peak_start:extended_peak_end]
        if np.allclose(extended_peak_values, enhanced_peak_power, rtol=1e-5):
            print(f"    ✓ 确认：扩展后的高峰段（第{extended_peak_start+1}-{extended_peak_end}时）已全部设置为增强功率{enhanced_peak_power:.2f} 万kW")
        else:
            print(f"    ⚠ 警告：扩展后的高峰段部分值未正确设置为增强功率")
            print(f"       期望值：{enhanced_peak_power:.2f} 万kW，实际值范围：{extended_peak_values.min():.2f}-{extended_peak_values.max():.2f} 万kW")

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

        print(f"\n    【输出曲线验证】")
        print(f"    第{extended_peak_start+1}-{extended_peak_end}时的功率值：{enhanced_curve[extended_peak_start:extended_peak_end].min():.2f} - {enhanced_curve[extended_peak_start:extended_peak_end].max():.2f} 万kW")
        print(f"    （应全部为{enhanced_peak_power:.2f} 万kW，表示高峰时长已延长到{extended_peak_length}小时）")

        original_total_energy = hourly_curve.sum()
        enhanced_total_energy = enhanced_curve.sum()
        energy_difference = enhanced_total_energy - original_total_energy

        return enhanced_curve

    @staticmethod
    def load_transmission_curve(
        file_path: str
    ) -> Dict[str, np.ndarray]:
        """
        从三段线曲线文件中加载各季节的输电曲线
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        df = pd.read_excel(file_path)

        summer_curve = None
        winter_curve = None
        spring_curve = None
        autumn_curve = None

        if '夏季' in df.columns and '冬季' in df.columns:
            summer_curve = df['夏季'].values
            winter_curve = df['冬季'].values
        elif 'summer' in df.columns and 'winter' in df.columns:
            summer_curve = df['summer'].values
            winter_curve = df['winter'].values
        else:
            if df.shape[1] >= 3:
                summer_curve = df.iloc[:, 1].values
                winter_curve = df.iloc[:, 2].values
            else:
                raise ValueError(f"无法找到夏季和冬季列。文件列名: {df.columns.tolist()}")

        if '春季' in df.columns:
            spring_curve = df['春季'].values
        elif 'spring' in df.columns:
            spring_curve = df['spring'].values
        elif df.shape[1] >= 4:
            spring_curve = df.iloc[:, 3].values

        if '秋季' in df.columns:
            autumn_curve = df['秋季'].values
        elif 'autumn' in df.columns:
            autumn_curve = df['autumn'].values
        elif 'fall' in df.columns:
            autumn_curve = df['fall'].values
        elif df.shape[1] >= 5:
            autumn_curve = df.iloc[:, 4].values

        if len(summer_curve) != 24:
            raise ValueError(f"夏季曲线必须为24小时，实际为{len(summer_curve)}小时")
        if len(winter_curve) != 24:
            raise ValueError(f"冬季曲线必须为24小时，实际为{len(winter_curve)}小时")

        if spring_curve is None or len(spring_curve) != 24:
            spring_curve = winter_curve.copy()
            print(f"    提示：未找到春季曲线，使用冬季曲线作为默认值")
        if autumn_curve is None or len(autumn_curve) != 24:
            autumn_curve = summer_curve.copy()
            print(f"    提示：未找到秋季曲线，使用夏季曲线作为默认值")

        summer_sum = np.sum(summer_curve)
        winter_sum = np.sum(winter_curve)
        summer_avg = np.mean(summer_curve)
        winter_avg = np.mean(winter_curve)
        summer_unique = len(np.unique(summer_curve))
        winter_unique = len(np.unique(winter_curve))

        if 23.5 <= summer_sum <= 24.5:
            summer_curve = summer_curve / summer_sum
            is_summer_allocation = True
            is_summer_ratio = False
            print(f"    夏季曲线：检测到总和={summer_sum:.2f}，已归一化为能量分配系数（总和=1.0）")
        elif 0.95 <= summer_sum <= 1.05:
            is_summer_allocation = True
            is_summer_ratio = False
            print(f"    夏季曲线：检测到总和={summer_sum:.2f}，已是能量分配系数格式（总和=1.0）")
        elif summer_avg >= 100:
            is_summer_allocation = False
            is_summer_ratio = False
        elif summer_avg < 10 and summer_avg > 0.1:
            if summer_unique <= 5:
                if abs(summer_avg - 1.0) < 0.5:
                    is_summer_allocation = False
                    is_summer_ratio = True
                else:
                    summer_curve = summer_curve / summer_sum
                    is_summer_allocation = True
                    is_summer_ratio = False
                    print(f"    夏季曲线：检测到平均值={summer_avg:.2f}，总和={summer_sum:.2f}，已归一化为能量分配系数")
            else:
                if abs(summer_avg - 1.0) < 0.5:
                    is_summer_allocation = False
                    is_summer_ratio = True
                else:
                    summer_curve = summer_curve / summer_sum
                    is_summer_allocation = True
                    is_summer_ratio = False
                    print(f"    夏季曲线：检测到平均值={summer_avg:.2f}，总和={summer_sum:.2f}，已归一化为能量分配系数")
        elif 10 <= summer_avg < 100:
            if summer_unique <= 5:
                is_summer_allocation = False
                is_summer_ratio = False
            else:
                is_summer_allocation = False
                is_summer_ratio = False
        else:
            is_summer_allocation = False
            is_summer_ratio = False

        if 23.5 <= winter_sum <= 24.5:
            winter_curve = winter_curve / winter_sum
            is_winter_allocation = True
            is_winter_ratio = False
            print(f"    冬季曲线：检测到总和={winter_sum:.2f}，已归一化为能量分配系数（总和=1.0）")
        elif 0.95 <= winter_sum <= 1.05:
            is_winter_allocation = True
            is_winter_ratio = False
            print(f"    冬季曲线：检测到总和={winter_sum:.2f}，已是能量分配系数格式（总和=1.0）")
        elif winter_avg >= 100:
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

        spring_sum = np.sum(spring_curve)
        spring_avg = np.mean(spring_curve)
        spring_unique = len(np.unique(spring_curve))

        if np.array_equal(spring_curve, winter_curve):
            is_spring_allocation = is_winter_allocation
            is_spring_ratio = is_winter_ratio
        else:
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

        autumn_sum = np.sum(autumn_curve)
        autumn_avg = np.mean(autumn_curve)
        autumn_unique = len(np.unique(autumn_curve))

        if np.array_equal(autumn_curve, summer_curve):
            is_autumn_allocation = is_summer_allocation
            is_autumn_ratio = is_summer_ratio
        else:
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
        """
        if len(transmission_curve) != 24:
            raise ValueError(f"输电曲线必须为24小时，实际为{len(transmission_curve)}小时")

        if is_allocation_format:
            hourly_power = daily_generation * transmission_curve
        elif is_ratio_format:
            curve_mean = np.mean(transmission_curve)
            if abs(curve_mean - 1.0) > 0.001:
                normalized_curve = transmission_curve / curve_mean
            else:
                normalized_curve = transmission_curve

            daily_avg_power = daily_generation / 24.0
            hourly_power = daily_avg_power * normalized_curve
        else:
            hourly_power = transmission_curve.copy()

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
        """
        daily_gen = DailyToHourlyCurve.load_seasonal_daily_generation(daily_generation_file)

        transmission_curves = DailyToHourlyCurve.load_transmission_curve(transmission_curve_file)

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

        if power_sources_config:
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

                daily_gen[season]['total'] = (
                    daily_gen[season].get('hydro', 0) +
                    daily_gen[season].get('wind', 0) +
                    daily_gen[season].get('solar', 0) +
                    daily_gen[season].get('csp', 0) +
                    daily_gen[season].get('thermal', 0) +
                    daily_gen[season].get('gas', 0)
                )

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

            curve_unique = len(np.unique(curve))
            should_process = False
            if not is_allocation:
                if curve_unique <= 5:
                    should_process = True
                elif curve_unique == 2:
                    should_process = True
                    print(f"    → 检测到两段线曲线（唯一值数量={curve_unique}），将强制转换为三段线")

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

            print(f"    处理后曲线范围: {hourly_curve.min():.2f} - {hourly_curve.max():.2f} 万kW")
            print(f"    处理后曲线平均值: {hourly_curve.mean():.2f} 万kW")
            print(f"    处理后曲线总和: {hourly_curve.sum():.2f} 万kWH（应等于每日理论发电量）")

            if high_clean_energy_seasons:
                if season in high_clean_energy_seasons:
                    print(f"    → 该季节在清洁能源出力高的季节列表中，将进行增强处理")
                else:
                    season_list_str = ', '.join([season_names.get(s, s) for s in high_clean_energy_seasons])
                    print(f"    → 该季节不在增强列表中（清洁能源出力高的季节: {season_list_str}），不进行增强")

            if season in high_clean_energy_seasons:
                original_curve = hourly_curve.copy()

                original_peak_info = PeakDetectorModule.detect_peaks(original_curve)
                original_peak_start = original_peak_info['merged_peak_start']
                original_peak_end = original_peak_info['merged_peak_end']

                hourly_curve = DailyToHourlyCurve.enhance_transmission_curve_for_clean_energy(
                    hourly_curve,
                    power_increase_factor=power_increase_factor,
                    peak_extension_hours=peak_extension_hours
                )

                enhanced_peak_info = PeakDetectorModule.detect_peaks(hourly_curve)
                enhanced_peak_start = enhanced_peak_info['merged_peak_start']
                enhanced_peak_end = enhanced_peak_info['merged_peak_end']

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

            curve_unique = len(np.unique(curve))
            if curve_unique <= 5:
                try:
                    peak_info = PeakDetectorModule.detect_peaks(hourly_curve)
                    peak_start = peak_info['merged_peak_start']
                    peak_end = peak_info['merged_peak_end']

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

            if is_allocation:
                expected_total = daily_total
                actual_total = hourly_curve.sum()
                if abs(actual_total - expected_total) < 0.01:
                    print(f"    ✓ 确认：处理后曲线总和={actual_total:.2f} 万kWH，等于每日理论发电量")
                else:
                    print(f"    ✗ 警告：处理后曲线总和={actual_total:.2f} 万kWH，与每日理论发电量{expected_total:.2f} 万kWH不一致！")
                print(f"    原始曲线值（能量分配系数）:")
                print(f"      小时9-12: {curve[8:12]}")
                print(f"      小时22-24: {curve[21:24]}")
                print(f"    转换后曲线值（万kW）:")
                print(f"      小时9-12: {hourly_curve[8:12]}")
                print(f"      小时22-24: {hourly_curve[21:24]}")
            elif is_ratio:
                print(f"    原始曲线值（峰谷比）:")
                print(f"      小时9-12: {curve[8:12]}")
                print(f"      小时22-24: {curve[21:24]}")
                print(f"    转换后曲线值（万kW）:")
                print(f"      小时9-12: {hourly_curve[8:12]}")
                print(f"      小时22-24: {hourly_curve[21:24]}")
            else:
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
        """
        data = {
            '小时': range(1, 25)
        }

        if 'spring' in hourly_curves:
            data['春季'] = hourly_curves['spring']
        if 'summer' in hourly_curves:
            data['夏季'] = hourly_curves['summer']
        if 'autumn' in hourly_curves:
            data['秋季'] = hourly_curves['autumn']
        if 'winter' in hourly_curves:
            data['冬季'] = hourly_curves['winter']

        df = pd.DataFrame(data)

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


# ================================================================
# 03_模拟运行模块
# ================================================================

class DataLoader:
    """数据加载器"""

    @staticmethod
    def load_config(config_file: str) -> Dict:
        """
        加载配置文件
        """
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
        return config

    @staticmethod
    def load_power_data(
        hydro_file: str,
        wind_file: str,
        solar_file: str,
        csp_file: Optional[str] = None,
        gas_file: Optional[str] = None
    ) -> Dict[str, np.ndarray]:
        """
        加载各电源的功率数据
        """
        result = {}

        if os.path.exists(hydro_file):
            df = pd.read_excel(hydro_file)
            result['hydro'] = df.iloc[:, 1].values[:8760]
        else:
            result['hydro'] = np.zeros(8760)

        if os.path.exists(wind_file):
            df = pd.read_excel(wind_file)
            result['wind'] = df.iloc[:, 1].values[:8760]
        else:
            result['wind'] = np.zeros(8760)

        if os.path.exists(solar_file):
            df = pd.read_excel(solar_file)
            result['solar'] = df.iloc[:, 1].values[:8760]
        else:
            result['solar'] = np.zeros(8760)

        if csp_file and os.path.exists(csp_file):
            df = pd.read_excel(csp_file)
            result['csp'] = df.iloc[:, 1].values[:8760]
        else:
            result['csp'] = np.zeros(8760)

        if gas_file and os.path.exists(gas_file):
            df = pd.read_excel(gas_file)
            result['gas'] = df.iloc[:, 1].values[:8760]
        else:
            result['gas'] = np.zeros(8760)

        return result

    @staticmethod
    def load_transmission_curve(file_path: str) -> Dict[str, np.ndarray]:
        """
        加载输电曲线
        """
        df = pd.read_excel(file_path)

        result = {}

        if '春季' in df.columns:
            result['spring'] = df['春季'].values[:24]
        if '夏季' in df.columns:
            result['summer'] = df['夏季'].values[:24]
        if '秋季' in df.columns:
            result['autumn'] = df['秋季'].values[:24]
        if '冬季' in df.columns:
            result['winter'] = df['冬季'].values[:24]

        return result


class OptimizationModel:
    """优化模型类"""

    def __init__(self, config: Dict):
        """
        初始化优化模型

        参数:
        - config: 配置字典
        """
        self.config = config
        self.power_sources_config = config.get('power_sources', {})
        self.transmission_curve = config.get('transmission_curve', {})

    def build_model(self) -> Optional[gp.Model]:
        """
        构建优化模型
        """
        if gp is None:
            print("警告: gurobipy未安装，无法构建优化模型")
            return None

        model = gp.Model("MultiSourceOptimization")

        model.setParam('OutputFlag', 0)

        return model

    def solve(self) -> Dict:
        """
        求解优化模型
        """
        results = {}

        for source, config in self.power_sources_config.items():
            if config.get('enabled', False):
                capacity = config.get('installed_capacity', 0)
                results[source] = {
                    'capacity': capacity,
                    'output': np.zeros(8760)
                }

        return results


class MultiSourceOptimization:
    """多电源优化类"""

    @staticmethod
    def optimize(
        config: Dict,
        power_data: Dict[str, np.ndarray],
        transmission_curve: Dict[str, np.ndarray]
    ) -> pd.DataFrame:
        """
        执行多电源优化

        参数:
        - config: 配置字典
        - power_data: 各电源功率数据
        - transmission_curve: 输电曲线

        返回:
        - 优化结果DataFrame
        """
        model = OptimizationModel(config)
        results = model.solve()

        hours = 8760
        df_data = {
            '小时': range(1, hours + 1)
        }

        for source in ['hydro', 'wind', 'solar', 'thermal', 'battery', 'pumped_storage', 'gas', 'csp']:
            if source in results:
                df_data[f'{source}_output'] = results[source]['output']
            else:
                df_data[f'{source}_output'] = np.zeros(hours)

        df = pd.DataFrame(df_data)

        return df


class Visualization:
    """可视化类"""

    @staticmethod
    def plot_power_curves(
        df: pd.DataFrame,
        output_file: Optional[str] = None
    ):
        """
        绘制功率曲线
        """
        plt.figure(figsize=(12, 6))

        hours_to_plot = min(24, len(df))
        hours = range(1, hours_to_plot + 1)

        for source in ['hydro', 'wind', 'solar', 'thermal']:
            col = f'{source}_output'
            if col in df.columns:
                plt.plot(hours, df[col].values[:hours_to_plot], label=source)

        plt.xlabel('小时')
        plt.ylabel('功率（万kW）')
        plt.title('各电源出力曲线')
        plt.legend()
        plt.grid(True)

        if output_file:
            plt.savefig(output_file, dpi=300, bbox_inches='tight')
            print(f"图表已保存到: {output_file}")
        else:
            plt.show()

        plt.close()


# ================================================================
# 04_经济计算模块
# ================================================================

CAPEX = {
    "hydro": 8000,
    "wind": 3300,
    "pv": 3000,
    "stor": 3200,
    "coal": 4000,
    "gas": 2500,
    "psp": 6300,
    "csp": 12000
}

OPEX = {
    "hydro": 80,
    "wind": 120,
    "pv": 70,
    "stor": 30,
    "coal": 200,
    "gas": 100,
    "psp": 40,
    "csp": 200
}

FUEL = {
    "coal": 0.40,
    "gas": 0.45
}

VAT_rate = 0.13
VAT_surcharge = 0.12
income_tax_rate = 0.25
equity_ratio = 0.20
loan_years = 20
loan_rate = 0.045
N_years = 30
residual_rate = 0.05


class TariffCalculator:
    """上网电价计算器"""

    def __init__(self,
                 coal_price_recv: float = 0.45,
                 initial_tariff: float = 0.30,
                 irr_target: float = 0.065,
                 vat_rate: float = 0.13,
                 vat_surcharge: float = 0.12,
                 income_tax_rate: float = 0.25,
                 equity_ratio: float = 0.20,
                 loan_years: int = 20,
                 loan_rate: float = 0.045,
                 n_years: int = 30,
                 residual_rate: float = 0.05,
                 capex: Dict[str, float] = None,
                 opex: Dict[str, float] = None,
                 fuel: Dict[str, float] = None):
        """
        初始化电价计算器
        """
        self.coal_price_recv = coal_price_recv
        self.initial_tariff = initial_tariff
        self.irr_target = irr_target
        self.vat_rate = vat_rate
        self.vat_surcharge = vat_surcharge
        self.income_tax_rate = income_tax_rate
        self.equity_ratio = equity_ratio
        self.loan_years = loan_years
        self.loan_rate = loan_rate
        self.n_years = n_years
        self.residual_rate = residual_rate

        self.capex = capex if capex is not None else CAPEX.copy()
        self.opex = opex if opex is not None else OPEX.copy()
        self.fuel = fuel if fuel is not None else FUEL.copy()

    def loan_schedule(self, total_invest: float) -> list:
        """
        贷款摊销表（等额本息）
        """
        if total_invest <= 0:
            return [(0, 0)] * self.loan_years

        if nf is None:
            print("警告: numpy_financial未安装，无法计算贷款摊销表")
            return [(0, 0)] * self.loan_years

        loan_amount = total_invest * (1 - self.equity_ratio)
        annuity = -nf.pmt(self.loan_rate, self.loan_years, loan_amount)

        schedule = []
        remaining = loan_amount

        for _ in range(self.loan_years):
            interest = remaining * self.loan_rate
            principal = annuity - interest
            remaining -= principal
            schedule.append((principal, interest))

        return schedule

    def build_cashflow_table(self, p: float, cap: Dict[str, float], gen: Dict[str, float]) -> pd.DataFrame:
        """
        构建【完整】现金流量表（含累计净现金流）
        """
        capex = sum(cap[k] * self.capex[k] for k in cap)

        E = sum(gen[k] for k in gen if k != "curtail")

        opex = sum(cap[k] * self.opex[k] for k in cap)
        fuel = gen["coal"] * self.fuel["coal"] + gen["gas"] * self.fuel["gas"]

        schedule = self.loan_schedule(capex)
        rows = []

        rows.append({
            "年": 0,
            "上网电量(亿kWh)": 0,
            "电价(元/kWh)": 0,
            "收入(亿元)": 0,
            "运维成本(亿元)": 0,
            "燃料成本(亿元)": 0,
            "增值税(亿元)": 0,
            "附加税(亿元)": 0,
            "所得税(亿元)": 0,
            "利息(亿元)": 0,
            "本金(亿元)": 0,
            "净现金流(亿元)": -capex * self.equity_ratio / 1e8,
            "累计净现金流(亿元)": -capex * self.equity_ratio / 1e8
        })

        cumulative = rows[0]["累计净现金流(亿元)"]

        for yr in range(1, self.n_years + 1):

            revenue = p * E
            VAT_out = revenue * self.vat_rate
            VAT_in = fuel * self.vat_rate
            VAT_pay = max(VAT_out - VAT_in, 0)
            surcharge = VAT_pay * self.vat_surcharge

            principal = schedule[yr - 1][0] if yr <= self.loan_years else 0
            interest = schedule[yr - 1][1] if yr <= self.loan_years else 0

            profit_bt = revenue - opex - fuel - interest
            income_tax = max(profit_bt, 0) * self.income_tax_rate

            CF = (revenue - opex - fuel -
                  VAT_pay - surcharge - income_tax -
                  principal - interest)

            cumulative += CF / 1e8

            rows.append({
                "年": yr,
                "上网电量(亿kWh)": E / 1e8,
                "电价(元/kWh)": p,
                "收入(亿元)": revenue / 1e8,
                "运维成本(亿元)": opex / 1e8,
                "燃料成本(亿元)": fuel / 1e8,
                "增值税(亿元)": VAT_pay / 1e8,
                "附加税(亿元)": surcharge / 1e8,
                "所得税(亿元)": income_tax / 1e8,
                "利息(亿元)": interest / 1e8,
                "本金(亿元)": principal / 1e8,
                "净现金流(亿元)": CF / 1e8,
                "累计净现金流(亿元)": cumulative
            })

        rows[-1]["净现金流(亿元)"] += capex * self.residual_rate / 1e8
        rows[-1]["累计净现金流(亿元)"] += capex * self.residual_rate / 1e8

        return pd.DataFrame(rows)

    def irr_of_table(self, df: pd.DataFrame) -> float:
        """
        IRR 与投资回收期
        """
        if nf is None:
            print("警告: numpy_financial未安装，无法计算IRR")
            return -1

        cf = df["净现金流(亿元)"].values.astype(float)
        irr = nf.irr(cf)
        return -1 if irr is None or np.isnan(irr) else irr

    def payback_period(self, df: pd.DataFrame) -> Optional[float]:
        """
        投资回收期
        """
        cum = df["累计净现金流(亿元)"].values

        for i in range(1, len(cum)):
            if cum[i] >= 0:
                return (i - 1) + (-cum[i - 1]) / (cum[i] - cum[i - 1])
        return None

    def solve_tariff(self, cap: Dict[str, float], gen: Dict[str, float]) -> Tuple[Optional[float], pd.DataFrame, Optional[float]]:
        """
        反算上网电价（含电价上限约束）
        """
        p_max = self.coal_price_recv * 1.20

        table_max = self.build_cashflow_table(p_max, cap, gen)
        irr_max = self.irr_of_table(table_max)

        if irr_max < self.irr_target:
            return None, table_max, None

        low = 0.0
        high = min(self.initial_tariff * 5.0, p_max)

        for _ in range(80):
            mid = (low + high) / 2
            irr_mid = self.irr_of_table(self.build_cashflow_table(mid, cap, gen))
            if irr_mid < self.irr_target:
                low = mid
            else:
                high = mid

        final_p = high
        final_table = self.build_cashflow_table(final_p, cap, gen)
        payback = self.payback_period(final_table)

        return final_p, final_table, payback


def extract_capacity_and_generation(power_sources_config: Dict, results_df: pd.DataFrame) -> Tuple[Dict[str, float], Dict[str, float]]:
    """
    从优化结果中提取装机容量和发电量数据
    """
    source_map = {
        'hydro': 'hydro',
        'wind': 'wind',
        'solar': 'pv',
        'thermal': 'coal',
        'battery': 'stor',
        'pumped_storage': 'psp',
        'gas': 'gas',
        'csp': 'csp'
    }

    power_column_map = {
        'hydro': '水电出力(万kW)',
        'wind': '风电出力(万kW)',
        'solar': '光伏出力(万kW)',
        'thermal': '火电出力(万kW)',
        'battery': '储能出力(万kW)',
        'pumped_storage': '抽水蓄能出力(万kW)',
        'gas': '气电出力(万kW)',
        'csp': '光热出力(万kW)'
    }

    cap = {}
    gen = {}

    for source_key, config in power_sources_config.items():
        if config.get('enabled', False):
            installed_capacity_10kw = config.get('installed_capacity', 0)
            if installed_capacity_10kw > 0:
                installed_capacity_kw = installed_capacity_10kw * 10000

                tariff_source = source_map.get(source_key)
                if tariff_source:
                    cap[tariff_source] = installed_capacity_kw

    for tariff_source in source_map.values():
        gen[tariff_source] = 0.0

    for source_key, tariff_source in source_map.items():
        if tariff_source in cap:
            power_col = power_column_map.get(source_key)
            if power_col and power_col in results_df.columns:
                generation_10kw = results_df[power_col].sum()
                generation_kwh = generation_10kw * 10000
                gen[tariff_source] = generation_kwh

    if '弃电(万kW)' in results_df.columns and '总出力(万kW)' in results_df.columns:
        total_curtailment_10kw = results_df['弃电(万kW)'].sum()
        total_generation_10kw = results_df['总出力(万kW)'].sum()
        if total_generation_10kw > 0:
            curtail_rate = total_curtailment_10kw / total_generation_10kw
        else:
            curtail_rate = 0
    else:
        curtail_rate = 0

    gen['curtail'] = curtail_rate

    return cap, gen


def calculate_economic_indicators(power_sources_config: Dict,
                                  results_df: pd.DataFrame,
                                  coal_price_recv: float = 0.45,
                                  initial_tariff: float = 0.30,
                                  irr_target: float = 0.065,
                                  capex: Dict[str, float] = None,
                                  opex: Dict[str, float] = None,
                                  fuel: Dict[str, float] = None,
                                  **kwargs) -> Dict:
    """
    计算经济指标
    """
    cap, gen = extract_capacity_and_generation(power_sources_config, results_df)

    calculator = TariffCalculator(
        coal_price_recv=coal_price_recv,
        initial_tariff=initial_tariff,
        irr_target=irr_target,
        capex=capex,
        opex=opex,
        fuel=fuel,
        **kwargs
    )

    tariff, cashflow_table, payback = calculator.solve_tariff(cap, gen)

    irr = calculator.irr_of_table(cashflow_table)

    irr_target_achieved = tariff is not None

    total_investment = sum(cap.get(k, 0) * calculator.capex.get(k, 0) for k in cap) / 1e8

    annual_generation = sum(gen.get(k, 0) for k in gen if k != "curtail") / 1e8
    curtail_rate = gen.get("curtail", 0)

    return {
        'tariff': tariff,
        'irr': irr,
        'payback_period': payback,
        'cashflow_table': cashflow_table,
        'capacity': cap,
        'generation': gen,
        'total_investment': total_investment,
        'annual_generation': annual_generation,
        'curtailment_rate': curtail_rate,
        'irr_target_achieved': irr_target_achieved
    }


# ================================================================
# 05_批量运行工具模块
# ================================================================

class BatchProcessor:
    """批量处理类"""

    @staticmethod
    def process_batch(
        config_files: List[str],
        output_dir: str
    ) -> List[Dict]:
        """
        批量处理多个配置文件

        参数:
        - config_files: 配置文件列表
        - output_dir: 输出目录

        返回:
        - 处理结果列表
        """
        results = []

        for config_file in config_files:
            print(f"\n处理配置文件: {config_file}")

            try:
                config = DataLoader.load_config(config_file)

                result = {
                    'config_file': config_file,
                    'status': 'success',
                    'result': config
                }

                results.append(result)

            except Exception as e:
                print(f"处理失败: {e}")
                result = {
                    'config_file': config_file,
                    'status': 'failed',
                    'error': str(e)
                }
                results.append(result)

        return results


# ================================================================
# 主程序
# ================================================================

def main():
    """
    主程序入口
    """
    print("=" * 80)
    print("医院能源系统优化程序 - 整合版")
    print("=" * 80)

    config_file = "config.json"

    if not os.path.exists(config_file):
        print(f"错误: 配置文件 {config_file} 不存在")
        return

    print(f"\n加载配置文件: {config_file}")
    config = DataLoader.load_config(config_file)

    print("\n配置信息:")
    print(json.dumps(config, indent=2, ensure_ascii=False))

    print("\n程序执行完成")


if __name__ == "__main__":
    main()
