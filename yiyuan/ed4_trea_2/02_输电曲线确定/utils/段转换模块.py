"""
三段线转换模块

功能：将24小时负荷数据转换为三段线形式（高峰前、高峰、高峰后三段）
支持两种模式：
- ensure_equal_before_after=True：强制高峰前后的值相等
- ensure_equal_before_after=False：允许三条水平线高度不同（默认）
"""

import numpy as np
from typing import Tuple, Dict, Optional
try:
    from .峰值检测模块 import PeakDetectorModule
except ImportError:
    from 峰值检测模块 import PeakDetectorModule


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
        
        参数:
        - hourly_data: 24小时的负荷数据（可以是绝对功率值或负荷系数）
        - ensure_equal_before_after: 是否确保高峰前后的值相等（默认False，允许三条水平线高度不同）
        - peak_info: 高峰信息字典（如果提供，则使用该信息；否则自动识别）
        - season: 季节信息（已废弃，保留以兼容旧代码，实际根据数据形状自动判断）
        
        返回:
        - (segmented_curve, info): 分段后的曲线数组和分段信息字典
          - segmented_curve: 24小时的分段曲线（峰谷比格式，平均值归一化为1.0）
          - info: 包含分段点的详细信息
        
        注意：系统会根据数据形状自动判断识别逻辑：
        - 如果数据形状显示高峰段在22时或之前结束，使用夏季逻辑（高峰后23-24时）
        - 如果数据形状显示高峰段在20时或之前结束，使用冬季逻辑（高峰后21-24时）
        """
        if len(hourly_data) != 24:
            raise ValueError(f"数据必须为24小时，实际为{len(hourly_data)}小时")
        
        # 步骤1: 识别高峰时段（如果未提供）
        if peak_info is None:
            peak_info = PeakDetectorModule.detect_peaks(hourly_data)
        
        peak_start = peak_info['merged_peak_start']
        peak_end = peak_info['merged_peak_end']
        original_peak_end = peak_end
        
        # 记录原始高峰后段的数据特征（如果高峰段延伸到24小时）
        original_after_peak_avg = None
        original_after_peak_ratio = None
        if peak_end == 24:
            # 假设高峰后段是最后2-3小时，计算其平均值和相对于高峰段的比率
            original_peak_avg = np.mean(hourly_data[peak_start:peak_end])
            # 检查最后几小时的数据
            tail_hours = hourly_data[max(peak_start, 20):]  # 从20小时到24小时
            if len(tail_hours) > 0:
                original_after_peak_avg = np.mean(tail_hours)
                original_after_peak_ratio = original_after_peak_avg / original_peak_avg if original_peak_avg > 0 else 1.0
        
        # 特殊处理：智能识别高峰后时段（根据数据形状自动判断）
        # 对于三段线，我们需要确保有高峰前、高峰、高峰后三段
        
        # 根据数据形状自动判断应该使用哪种识别逻辑
        # 先分析数据特征，判断高峰段的自然结束位置
        # 如果高峰段在22时或之前结束，使用夏季逻辑（高峰后23-24时）
        # 如果高峰段在20时或之前结束，使用冬季逻辑（高峰后21-24时）
        
        # 分析数据形状：检查22时和20时的数据特征
        peak_avg_temp = np.mean(hourly_data[peak_start:peak_end]) if peak_end > peak_start else 0
        
        # 判断数据形状特征
        # 检查22时附近是否有明显下降（夏季特征）
        check_22 = peak_end > 22 and hourly_data[22] < peak_avg_temp * 0.95 if peak_end > 22 else False
        # 检查20时附近是否有明显下降（冬季特征）
        check_20 = peak_end > 20 and hourly_data[20] < peak_avg_temp * 0.95 if peak_end > 20 else False
        
        # 根据数据形状自动判断目标高峰后时段起始位置
        # 如果22时附近有明显下降，使用夏季逻辑（高峰后23-24时）
        # 如果20时附近有明显下降，使用冬季逻辑（高峰后21-24时）
        # 否则根据高峰段长度智能判断
        if check_22 or (peak_end <= 22 and peak_end > 20):
            # 数据形状显示高峰段在22时或之前结束，使用夏季逻辑
            target_after_peak_start = 22  # 夏季：高峰后时段为23、24时
            after_peak_hours_desc = "23-24时"
            shape_type = "夏季型"
        elif check_20 or peak_end <= 20:
            # 数据形状显示高峰段在20时或之前结束，使用冬季逻辑
            target_after_peak_start = 20  # 冬季：高峰后时段为21~24时
            after_peak_hours_desc = "21-24时"
            shape_type = "冬季型"
        else:
            # 根据高峰段长度智能判断
            peak_length = peak_end - peak_start
            if peak_length >= 14:
                # 高峰段很长，使用夏季逻辑
                target_after_peak_start = 22
                after_peak_hours_desc = "23-24时"
                shape_type = "夏季型（长高峰）"
            elif peak_length >= 10:
                # 高峰段中等，使用冬季逻辑
                target_after_peak_start = 20
                after_peak_hours_desc = "21-24时"
                shape_type = "冬季型（中高峰）"
            else:
                # 高峰段较短，使用冬季逻辑
                target_after_peak_start = 20
                after_peak_hours_desc = "21-24时"
                shape_type = "冬季型（短高峰）"
        
        # 如果高峰段延伸到24小时或超过目标位置，需要智能缩短高峰段
        if peak_end == 24 or peak_end > target_after_peak_start:
            peak_length = peak_end - peak_start
            if peak_length > 0:
                peak_avg_temp = np.mean(hourly_data[peak_start:peak_end])
                found_cut_point = False
                
                # 根据数据形状特征，从目标位置往前查找，寻找下降点
                search_start = min(23, target_after_peak_start + 1)  # 从目标位置+1开始往前查找
                search_end = max(peak_start + 2, target_after_peak_start - 1)  # 至少保留高峰前段和2小时的高峰段
                
                # 首先尝试找到明显下降点（值低于高峰段平均值的95%）
                for i in range(search_start, search_end - 1, -1):
                    if hourly_data[i] < peak_avg_temp * 0.95:
                        # 确保高峰段在目标位置或之前结束
                        peak_end = min(i + 1, target_after_peak_start)
                        found_cut_point = True
                        break
                
                # 如果没有找到明显的下降点，使用更宽松的标准（98%）
                if not found_cut_point:
                    for i in range(search_start, search_end - 1, -1):
                        if hourly_data[i] < peak_avg_temp * 0.98:
                            peak_end = min(i + 1, target_after_peak_start)
                            found_cut_point = True
                            break
                
                # 如果仍然没找到合适的点，直接使用形状约束
                if not found_cut_point:
                    peak_end = target_after_peak_start
                    found_cut_point = True
                    print(f"      形状约束：根据数据形状特征（{shape_type}），高峰段已调整到 {peak_start+1}-{peak_end} 小时，留出高峰后段（{after_peak_hours_desc}）")
                
                if peak_end < original_peak_end:
                    print(f"      调整：高峰段延伸到24小时，已根据数据形状特征（{shape_type}）智能调整到 {peak_start+1}-{peak_end} 小时，留出高峰后段（{after_peak_hours_desc}）")
        
        # 步骤2: 计算各段的平均值
        # 高峰前（0到peak_start）
        before_peak = hourly_data[:peak_start] if peak_start > 0 else np.array([])
        # 高峰段（peak_start到peak_end）
        peak_segment = hourly_data[peak_start:peak_end]
        # 高峰后（peak_end到24）
        after_peak = hourly_data[peak_end:] if peak_end < 24 else np.array([])
        
        # 计算各段的平均值
        if len(before_peak) > 0:
            before_avg = np.mean(before_peak)
        else:
            # 如果没有高峰前，使用非高峰时段的平均值
            non_peak_mask = np.ones(24, dtype=bool)
            non_peak_mask[peak_start:peak_end] = False
            before_avg = np.mean(hourly_data[non_peak_mask]) if np.any(non_peak_mask) else np.mean(hourly_data)
        
        peak_avg = np.mean(peak_segment) if len(peak_segment) > 0 else np.max(hourly_data)
        
        if len(after_peak) > 0:
            after_avg = np.mean(after_peak)
        else:
            # 如果没有高峰后，使用非高峰时段的平均值
            non_peak_mask = np.ones(24, dtype=bool)
            non_peak_mask[peak_start:peak_end] = False
            after_avg = np.mean(hourly_data[non_peak_mask]) if np.any(non_peak_mask) else np.mean(hourly_data)
        
        # 步骤3: 修正逻辑不合理的情况
        # 3.1: 确保高峰后段的值不高于高峰段（逻辑修正）
        # 如果高峰后段值高于高峰段，说明分段可能不合理，需要修正
        if len(after_peak) > 0 and after_avg > peak_avg * 1.01:  # 允许1%的容差
            # 尝试将高峰后段中高于高峰段的部分逐步纳入高峰段
            # 从前往后检查高峰后段的每个值，如果高于高峰段平均值，则纳入高峰段
            original_peak_end = peak_end
            extended_peak_end = peak_end
            while extended_peak_end < 23:  # 至少保留1小时作为高峰后段
                next_hour = extended_peak_end
                if hourly_data[next_hour] > peak_avg * 0.98:  # 如果该小时的值接近或高于高峰段平均值
                    # 将该小时纳入高峰段
                    extended_peak_end = next_hour + 1
                else:
                    break
            
            # 如果成功扩展了高峰段，重新计算各段平均值
            if extended_peak_end > original_peak_end:
                peak_end = extended_peak_end
                peak_segment = hourly_data[peak_start:peak_end]
                peak_avg = np.mean(peak_segment) if len(peak_segment) > 0 else peak_avg
                after_peak = hourly_data[peak_end:] if peak_end < 24 else np.array([])
                if len(after_peak) > 0:
                    after_avg = np.mean(after_peak)
                else:
                    # 如果没有高峰后了，使用高峰前段的值
                    after_avg = before_avg
                print(f"      调整：高峰后段值高于高峰段，已扩展高峰段到 {peak_start+1}-{peak_end} 小时")
            
            # 如果调整分段点后仍然有问题（高峰后段平均值仍高于高峰段），则修正高峰后段的值
            if len(after_peak) > 0 and after_avg > peak_avg * 1.01:
                # 将高峰后段的值修正为不超过高峰段的95%（保留一定的下降空间）
                # 但如果高峰后段只有一个小时且该小时的值很高，则使用该小时的值，但不超过高峰段的98%
                if len(after_peak) == 1:
                    after_avg = min(hourly_data[peak_end], peak_avg * 0.98)
                else:
                    after_avg = min(after_avg, peak_avg * 0.95)
                print(f"      修正：高峰后段值已调整为高峰段的{after_avg/peak_avg*100:.1f}%，确保逻辑合理性")
        
        # 3.2: 额外修正：确保高峰后段的值不高于高峰段（即使实际数据如此也要修正）
        # 这对于高峰延伸到24小时的情况特别重要（如夏季）
        # 如果高峰段原本延伸到24小时（original_peak_end == 24），说明高峰后段的实际数据可能和高峰段一样高
        # 这种情况下，即使高峰后段值等于或略低于高峰段，也应该修正为明显低于高峰段
        should_force_adjust = (original_peak_end == 24 and peak_end < 24)
        
        if len(after_peak) > 0 and (after_avg > peak_avg * 1.001 or should_force_adjust):
            # 如果高峰后段的值仍然高于或接近高峰段，说明实际数据中高峰后段没有明显下降
            # 这种情况下，将高峰后段的值修正为高峰段的75-85%，使下降趋势更明显
            actual_after_avg = np.mean(after_peak) if len(after_peak) > 0 else after_avg
            current_peak_length = peak_end - peak_start  # 计算当前高峰段长度
            
            # 判断实际数据中高峰后段相对于高峰段的下降程度
            actual_drop_ratio = actual_after_avg / peak_avg if peak_avg > 0 else 1.0
            
            # 根据原始高峰后段数据的特征决定下降比例
            if should_force_adjust:
                # 检查原始数据的末尾几小时（23-24小时）是否完全相同
                # 如果完全相同（如夏季），使用更激进的下降（75%）
                # 如果有轻微下降（如秋季24小时的值略低于22-23小时），使用较温和的下降（80%）
                tail_values_identical = False
                if original_peak_end == 24 and len(hourly_data) >= 24:
                    # 检查最后2-3小时的值是否完全相同
                    if hourly_data[22] == hourly_data[23] and (len(hourly_data) == 24 or hourly_data[23] == hourly_data[23] if len(hourly_data) > 24 else True):
                        # 如果23-24小时都存在且值相同
                        if len(hourly_data) >= 24 and abs(hourly_data[22] - hourly_data[23]) < 0.01:
                            tail_values_identical = True
                
                if tail_values_identical or (original_after_peak_ratio is not None and original_after_peak_ratio >= 0.999):
                    # 所有值完全相同（如夏季），使用更激进的下降（75%），使效果更明显
                    drop_ratio = 0.75
                elif original_after_peak_ratio is not None and original_after_peak_ratio >= 0.98:
                    # 有轻微下降（如秋季），使用较温和的下降（80%）
                    drop_ratio = 0.80
                else:
                    # 有一定下降，使用更温和的下降（82%）
                    drop_ratio = 0.82
            elif actual_drop_ratio >= 0.98:
                # 如果实际数据中高峰后段值非常接近高峰段（>=98%），使用较明显的下降（80%）
                drop_ratio = 0.80
            elif current_peak_length >= 12:  # 长高峰段，下降更多（82%）
                drop_ratio = 0.82
            elif current_peak_length >= 8:  # 中等高峰段（85%）
                drop_ratio = 0.85
            else:  # 短高峰段（87%）
                drop_ratio = 0.87
            
            target_after_avg = peak_avg * drop_ratio
            
            if should_force_adjust:
                # 强制调整：使用目标值
                after_avg = target_after_avg
            else:
                # 非强制调整：如果实际数据已经明显低于高峰段（<95%），则保持实际数据
                # 否则使用目标值
                if actual_drop_ratio < 0.95:
                    # 实际数据已经明显下降，保持实际数据
                    after_avg = actual_after_avg
                else:
                    # 实际数据接近高峰段，使用目标值
                    after_avg = target_after_avg
            
            if should_force_adjust or (after_avg < actual_after_avg * 0.99 and actual_drop_ratio >= 0.98):  # 如果进行了修正
                print(f"      修正：高峰后段值已从 {actual_after_avg:.2f} 调整为 {after_avg:.2f}（高峰段的{after_avg/peak_avg*100:.1f}%），确保逻辑合理性")
        
        # 3.3: 确保高峰前后的值相等（如果设置了该选项）
        if ensure_equal_before_after:
            # 使用高峰前后的平均值
            before_after_avg = (before_avg + after_avg) / 2
            before_avg = before_after_avg
            after_avg = before_after_avg
        
        # 步骤4: 生成分段曲线（使用原始数据的平均值）
        segmented = np.zeros(24)
        if peak_start > 0:
            segmented[:peak_start] = before_avg
        if peak_end > peak_start:
            segmented[peak_start:peak_end] = peak_avg
        if peak_end < 24:
            segmented[peak_end:] = after_avg
        
        # 步骤4.5: 强制保护措施 - 根据数据形状特征智能保护高峰后时段（与增幅模块兼容）
        # 这是一个强制保护措施，确保三段线的逻辑合理性
        # 保护策略根据数据形状特征自动判断：
        # - 夏季型：保护23-24时（2小时），高峰段在22时或之前结束
        # - 冬季型：保护21-24时（4小时），高峰段在20时或之前结束
        
        # 根据数据形状特征确定保护的小时数
        if target_after_peak_start == 22:
            # 夏季型：保护23-24时（2小时）
            protection_hours = 2
            protection_start = 22
            peak_end_protected = 22
            protection_desc = "23-24时"
        elif target_after_peak_start == 20:
            # 冬季型：保护21-24时（4小时）
            protection_hours = 4
            protection_start = 20
            peak_end_protected = 20
            protection_desc = "21-24时"
        else:
            # 如果未确定形状类型，根据高峰段位置智能判断
            if peak_end >= 24:
                # 高峰段延伸到24小时，保护最后2小时（23-24小时），缩短高峰段到22小时
                protection_hours = 2
                protection_start = 22
                peak_end_protected = 22
                protection_desc = "23-24时"
            else:
                # 高峰段在23小时或之前结束，保护最后1小时（24小时）
                protection_hours = 1
                protection_start = 23
                peak_end_protected = peak_end  # 不需要缩短
                protection_desc = "24时"
        
        # 如果高峰段超过了保护位置，需要缩短高峰段
        if peak_end > peak_end_protected:
            # 缩短高峰段：重新计算高峰段的平均值
            peak_segment_protected = hourly_data[peak_start:peak_end_protected]
            peak_avg_protected = np.mean(peak_segment_protected) if len(peak_segment_protected) > 0 else peak_avg
            segmented[peak_start:peak_end_protected] = peak_avg_protected
            peak_avg = peak_avg_protected
            peak_end = peak_end_protected
            print(f"      强制保护：根据数据形状特征（{shape_type}），高峰段已缩短到 {peak_start+1}-{peak_end_protected} 小时，为高峰后段（{protection_desc}）留出空间")
        
        # 计算被保护时段的目标值
        # 根据原始数据中被保护时段相对于高峰段的值来决定下降比例
        protected_hours_original = hourly_data[protection_start:24] if len(hourly_data) >= 24 else np.array([])
        if len(protected_hours_original) > 0 and peak_avg > 0:
            protected_avg_original = np.mean(protected_hours_original)
            drop_ratio_original = protected_avg_original / peak_avg if peak_avg > 0 else 1.0
            
            # 根据原始数据的下降程度决定目标比例
            if drop_ratio_original >= 0.995:  # 几乎完全相同（如夏季：所有值都是794.17）
                target_ratio = 0.75  # 下降25%，效果明显
            elif drop_ratio_original >= 0.98:  # 非常接近（如秋季：606.19 vs 600.27）
                target_ratio = 0.80  # 下降20%
            elif drop_ratio_original >= 0.95:
                target_ratio = 0.82  # 下降18%
            else:
                # 已经有明显下降，但确保不超过高峰段的85%
                target_ratio = min(drop_ratio_original, 0.85)
        else:
            # 如果无法获取原始数据，默认使用75%
            target_ratio = 0.75
        
        # 强制设置被保护时段（最后1-2小时）的值为高峰段的target_ratio
        final_after_peak_value = peak_avg * target_ratio
        
        # 重要限制：确保被保护时段的值不低于高峰前段的值（保证逻辑合理性）
        # 24小时是过渡值，不应该低于早上的低值
        if final_after_peak_value < before_avg:
            # 如果计算的值低于高峰前段，则使用高峰前段和高峰段的中间值作为过渡
            final_after_peak_value = (before_avg + peak_avg) / 2
            print(f"      限制调整：被保护时段的值已从 {peak_avg * target_ratio:.2f} 调整为 {final_after_peak_value:.2f}（高峰前段 {before_avg:.2f} 和高峰段 {peak_avg:.2f} 的中间值）")
        
        # 强制设置被保护时段的值
        if protection_hours >= 2:
            # 保护2小时或更多（夏季2小时：23-24时，冬季4小时：21-24时）
            segmented[protection_start:24] = final_after_peak_value
            after_avg = final_after_peak_value
        else:
            # 保护1小时：确保24小时明显低于高峰段
            # 如果24小时相对于高峰段的比例超过85%，则强制降低
            current_ratio = segmented[23] / peak_avg if peak_avg > 0 else 1.0
            if current_ratio > 0.85:
                # 24小时相对于高峰段的比例过高，强制降低
                segmented[23] = final_after_peak_value
                # 如果高峰段延伸到23小时，24小时是新增的高峰后段
                if peak_end >= 23:
                    after_avg = final_after_peak_value
                # 如果高峰段在22小时或之前结束，24小时是高峰后段的延续
                # 只有当强制值低于原after_avg时才更新
                elif final_after_peak_value < after_avg:
                    after_avg = final_after_peak_value
        
        # 打印保护信息
        protection_desc_full = f"高峰后段（{protection_desc}）"
        print(f"      强制保护：{protection_desc_full}已强制调整为高峰段的{target_ratio*100:.0f}%（{final_after_peak_value:.2f} vs 高峰段{peak_avg:.2f}），确保明显的下降趋势")
        
        # 步骤5: 转换为峰谷比格式（平均值归一化为1.0）
        mean_segmented = np.mean(segmented)
        if mean_segmented > 0:
            segmented_ratio = segmented / mean_segmented
        else:
            segmented_ratio = np.ones(24)
        
        # 保存信息（使用归一化后的比值）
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

