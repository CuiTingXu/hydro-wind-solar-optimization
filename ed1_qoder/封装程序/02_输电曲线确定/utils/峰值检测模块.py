"""
高峰识别模块

功能：识别一天中的两个高峰时段，并合并为一个高峰段
"""

import numpy as np
from typing import Tuple, List, Dict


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
        
        参数:
        - hourly_data: 24小时的负荷数据
        - min_peak_length: 最小高峰长度（小时数）
        - threshold_factor: 高峰阈值因子（相对于平均值和最大值的差异）
        
        返回:
        - 包含高峰信息的字典：
          - 'peak_segments': 高峰时段列表，每个元素为(start, end)
          - 'merged_peak_start': 合并后的高峰起始位置
          - 'merged_peak_end': 合并后的高峰结束位置
          - 'peak_hours': 所有高峰小时列表
        """
        if len(hourly_data) != 24:
            raise ValueError(f"数据必须为24小时，实际为{len(hourly_data)}小时")
        
        # 计算统计值
        max_value = np.max(hourly_data)
        min_value = np.min(hourly_data)
        avg_value = np.mean(hourly_data)
        
        # 计算高峰阈值
        threshold = avg_value + (max_value - avg_value) * threshold_factor
        
        # 找到所有高于阈值的时段
        above_threshold = hourly_data > threshold
        
        # 找到所有连续的高峰时段
        peak_segments = []
        i = 0
        while i < 24:
            if above_threshold[i]:
                # 找到连续高峰的起始位置
                start = i
                # 找到连续高峰的结束位置
                while i < 24 and above_threshold[i]:
                    i += 1
                end = i
                length = end - start
                
                # 如果这个连续段长度满足最小要求，记录它
                if length >= min_peak_length:
                    peak_segments.append((start, end))
            else:
                i += 1
        
        # 如果没有找到明显的高峰，使用最大值附近的时段
        if len(peak_segments) == 0:
            max_idx = np.argmax(hourly_data)
            # 扩展高峰时段：向前和向后各扩展1-2小时
            peak_start = max(0, max_idx - 1)
            peak_end = min(24, max_idx + 2)
            # 确保高峰时段至少包含最大值
            if peak_end <= peak_start:
                peak_end = peak_start + 1
            peak_segments = [(peak_start, peak_end)]
        
        # 合并所有高峰时段为一个连续的高峰段
        # 如果高峰时段跨越了24小时（例如从23时到1时），需要特殊处理
        merged_peak_start, merged_peak_end = PeakDetectorModule._merge_peak_segments(
            peak_segments, hourly_data
        )
        
        # 生成所有高峰小时列表
        peak_hours = []
        for start, end in peak_segments:
            peak_hours.extend(range(start, end))
        peak_hours = sorted(list(set(peak_hours)))  # 去重并排序
        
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
        
        参数:
        - peak_segments: 高峰时段列表，每个元素为(start, end)
        - hourly_data: 24小时数据（用于判断是否需要跨越24小时）
        
        返回:
        - (merged_start, merged_end): 合并后的高峰起始和结束位置
        """
        if len(peak_segments) == 0:
            # 如果没有高峰，使用最大值附近
            max_idx = np.argmax(hourly_data)
            return max(0, max_idx - 1), min(24, max_idx + 2)
        
        if len(peak_segments) == 1:
            # 只有一个高峰，直接返回
            return peak_segments[0]
        
        # 多个高峰：合并为从第一个高峰开始到最后一个高峰结束
        all_starts = [seg[0] for seg in peak_segments]
        all_ends = [seg[1] for seg in peak_segments]
        
        merged_start = min(all_starts)
        merged_end = max(all_ends)
        
        # 检查是否跨越24小时（例如从23时到1时）
        # 如果第一个高峰在末尾（如22-24），最后一个高峰在开头（如0-2），需要特殊处理
        if merged_start > merged_end:
            # 这种情况表示高峰跨越了24小时边界
            # 例如：第一个高峰在23-24，第二个高峰在0-2
            # 我们需要将这种情况转换为一个连续的高峰段
            # 但为了简化，我们使用从第一个高峰开始到24，然后从0到最后一个高峰结束
            # 实际上，对于三段线，我们只需要一个连续的高峰段
            # 所以选择最长的那个高峰段
            max_length = 0
            best_segment = peak_segments[0]
            for seg in peak_segments:
                length = seg[1] - seg[0]
                if seg[0] > seg[1]:  # 跨越边界
                    length = (24 - seg[0]) + seg[1]
                if length > max_length:
                    max_length = length
                    best_segment = seg
            return best_segment
        
        return merged_start, merged_end

