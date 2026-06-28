# 第三步：SOP计算时间扩展修改说明

## 修改概述

**修改目标**：将SOP计算模块从处理1年数据扩展为支持30年数据（2035-2065年）

**需求原文**：
> '01_SOP计算'部分，该部分用于计算月水电出力，原代码是计算一年的水电出力，现在输入数据是2035~2065年30年的数据，这里可能在某些逻辑上需要一点修改。

**修改日期**：2026-01-09

---

## 修改策略

### 1. 核心思路
- **保持计算逻辑不变**：用户明确表示"水电的计算程序不需要修改"
- **扩展数据维度处理**：支持30年×12月=360个月的数据输入和输出
- **增强Excel输出**：添加年份和月份列，便于查看30年数据
- **主程序适配**：使主程序能正确接收和处理360个月数据

### 2. 修改范围
- **文件1**：`01_SOP计算\main.py` - SOP计算模块核心文件
- **文件2**：`主程序.py` - 主控程序

---

## 详细修改内容

### 一、01_SOP计算\main.py

#### 修改1：计算流程提示信息增强（第111-114行）

**修改前**：
```python
print("=" * 60)
print("步骤2: 计算SOP运行策略")
print("=" * 60)
```

**修改后**：
```python
print("="  * 60)
print("步骤2: 计算SOP运行策略")
print(f"数据年份范围: 2035-2065年（30年）")
print("=" * 60)
```

**修改原因**：明确显示数据年份范围，便于用户确认

---

#### 修改2：inflow维度处理逻辑增强（第120-144行）

**修改前**：
```python
# 处理inflow的维度：支持1维（12个值）和2维（年×月）两种情况
if inflow.ndim == 1:
    # 如果是1维数组（12个值），重塑为(1, 12)表示1年12个月
    inflow = inflow.reshape(1, -1)
    m, n = inflow.shape
else:
    m, n = inflow.shape
```

**修改后**：
```python
# 处理inflow的维度：支持30年×12月=360个月的数据
if inflow.ndim == 1:
    # 如果是1维数组，检查长度
    if len(inflow) == 12:
        # 12个值：1年数据，重塑为(1, 12)
        inflow = inflow.reshape(1, -1)
        print("检测到1年数据（12个月）")
    elif len(inflow) == 360:
        # 360个值：30年数据，重塑为(30, 12)
        inflow = inflow.reshape(30, 12)
        print("检测到30年数据（360个月）")
    else:
        # 其他长度，尝试按12月划分
        if len(inflow) % 12 == 0:
            years = len(inflow) // 12
            inflow = inflow.reshape(years, 12)
            print(f"检测到{years}年数据（{len(inflow)}个月）")
        else:
            raise ValueError(f"无法处理的数据长度: {len(inflow)}，应为12的倍数")
    m, n = inflow.shape
else:
    # 2维数组，直接使用
    m, n = inflow.shape
    print(f"检测到{m}年数据（{m*n}个月）")
```

**修改原因**：
1. 支持360个值（30年）的1维数据输入
2. 增加智能识别，自动判断数据年份
3. 添加友好的控制台提示
4. 增加错误处理，避免不合法的数据长度

**关键逻辑**：
- 12个值 → reshape为(1, 12) → 1年数据
- 360个值 → reshape为(30, 12) → 30年数据
- 其他12的倍数 → reshape为(年数, 12) → 通用处理

---

#### 修改3：发电量计算公式调整（第258-270行）

**修改前**：
```python
# 计算发电量
water_discard = np.mean(results[:, 2]) * 30.4 * 24 * 3600 / 1e8  # 弃水 (亿m³)
water_hp = np.mean(results[:, 1]) * 30.4 * 24 * 3600 / 1e8  # 发电 (亿m³)
f_1 = np.mean(results[:, 4]) * 1e3 * 12 * 30.4 * 24 / 1e8  # 水电站总发电量 (亿kWh)

print("计算完成！")
print(f"弃水量: {water_discard:.2f} 亿m³")
print(f"发电水量: {water_hp:.2f} 亿m³")
print(f"水电站总发电量: {f_1:.2f} 亿kWh\n")
```

**修改后**：
```python
# 计算发电量（按年度平均）
water_discard = np.mean(results[:, 2]) * 30.4 * 24 * 3600 / 1e8  # 平均弃水 (亿m³)
water_hp = np.mean(results[:, 1]) * 30.4 * 24 * 3600 / 1e8  # 平均发电水量 (亿m³)
f_1 = np.mean(results[:, 4]) * 1e3 * m * 12 * 30.4 * 24 / 1e8  # 水电站总发电量 (亿kWh)，m年×12月

print("计算完成！")
print(f"计算时间范围: {m}年 × {n}月 = {m*n}个时段")
print(f"平均弃水量: {water_discard:.2f} 亿m³")
print(f"平均发电水量: {water_hp:.2f} 亿m³")
print(f"水电站总发电量: {f_1:.2f} 亿kWh ({m}年)\n")
```

**修改原因**：
1. 发电量公式从固定12个月改为`m * 12`，适配任意年数
2. 明确指标含义（平均弃水量、平均发电水量）
3. 增加计算时间范围的输出

**数学公式验证**：
- 原公式：`P_avg(MW) * 1e3 * 12 * 30.4 * 24 / 1e8 = 亿kWh（1年）`
- 新公式：`P_avg(MW) * 1e3 * m * 12 * 30.4 * 24 / 1e8 = 亿kWh（m年）`
- 当m=1时，新公式等于原公式 ✅
- 当m=30时，新公式输出30年总发电量 ✅

---

#### 修改4：Excel保存函数增强（第275-341行）

**修改前**：
```python
def save_results_to_excel(sop_results, water_discard, water_hp, f_1, m, n, coe_StorageEnergy):
    """
    将计算结果保存到Excel文件
    """
    # ... 
    # 1. 保存SOP详细计算结果
    df_results = pd.DataFrame(sop_results, 
                              columns=['来流径流(m³/s)', '发电流量(m³/s)', '弃水流量(m³/s)', 
                                      '发电水头(m)', '水电站出力(MW)', '水库末水位(m)'])
    df_results.index = range(1, len(df_results) + 1)
    df_results.index.name = '时段'
    df_results.to_excel(writer, sheet_name='SOP详细结果', index=True)
    
    # 2. 保存汇总结果
    summary_data = {
        '指标': ['弃水量(亿m³)', '发电水量(亿m³)', '水电站总发电量(亿kWh)'],
        '数值': [water_discard, water_hp, f_1]
    }
    # ...
```

**修改后**：
```python
def save_results_to_excel(sop_results, water_discard, water_hp, f_1, m, n, coe_StorageEnergy):
    """
    将计算结果保存到Excel文件
    
    参数:
    - sop_results: SOP计算结果数组 (m*n, 6)
    - water_discard: 平均弃水量
    - water_hp: 平均发电水量
    - f_1: 总发电量
    - m: 年数 (30年)
    - n: 每年月数 (12月)
    - coe_StorageEnergy: 蓄能曲线系数
    """
    # ...
    # 1. 保存SOP详细计算结果（增加年份和月份列）
    # 生成年份和月份列
    years = []
    months = []
    for year_idx in range(m):
        for month_idx in range(n):
            years.append(2035 + year_idx)  # 从2035年开始
            months.append(month_idx + 1)   # 月份1-12
    
    df_results = pd.DataFrame(sop_results, 
                              columns=['来流径流(m³/s)', '发电流量(m³/s)', '弃水流量(m³/s)', 
                                      '发电水头(m)', '水电站出力(MW)', '水库末水位(m)'])
    # 添加年份和月份列
    df_results.insert(0, '月份', months)
    df_results.insert(0, '年份', years)
    df_results.index = range(1, len(df_results) + 1)
    df_results.index.name = '时段'
    df_results.to_excel(writer, sheet_name='SOP详细结果', index=True)
    
    # 2. 保存汇总结果
    summary_data = {
        '指标': ['计算年数', '平均弃水量(亿m³)', '平均发电水量(亿m³)', '水电站总发电量(亿kWh)'],
        '数值': [f'{m}年 (2035-{2034+m})', water_discard, water_hp, f_1]
    }
    # ...
```

**修改原因**：
1. **增加年份和月份列**：便于查看30年数据的时间结构
2. **动态生成年份**：从2035年开始，根据m自动计算结束年份
3. **增强汇总结果**：添加"计算年数"指标，明确数据年份范围

**Excel输出示例（30年数据）**：
```
时段 | 年份 | 月份 | 来流径流(m³/s) | ... | 水电站出力(MW)
-----|------|------|----------------|-----|----------------
1    | 2035 | 1    | 1234.5         | ... | 850.2
2    | 2035 | 2    | 1156.3         | ... | 820.5
...  | ...  | ...  | ...            | ... | ...
360  | 2065 | 12   | 1345.8         | ... | 890.1
```

---

#### 修改5：输出提示信息优化（第340-344行）

**修改前**：
```python
print(f"结果已保存到: {OUTPUT_FILE}")
print(f"  - Sheet1: SOP详细结果 (共{len(sop_results)}个时段)")
print(f"  - Sheet2: 汇总结果")
print(f"  - Sheet3: 蓄能曲线系数")
print(f"  - Sheet4: 参数配置\n")
```

**修改后**：
```python
print(f"结果已保存到: {OUTPUT_FILE}")
print(f"  - Sheet1: SOP详细结果 (共{len(sop_results)}个时段，{m}年×{n}月)")
print(f"  - Sheet2: 汇总结果 ({m}年数据，2035-{2034+m}年)")
print(f"  - Sheet3: 蓄能曲线系数")
print(f"  - Sheet4: 参数配置\n")
```

**修改原因**：明确Excel各Sheet的数据年份范围

---

### 二、主程序.py

#### 修改6：SOP数据接收逻辑扩展（第173-203行）

**修改前**：
```python
monthly_hours = 30.4 * 24  # 每月小时数
monthly_hydro_generation = monthly_power * monthly_hours  # MWh

# 如果有多年的数据，只取第一年（前12个月）
if len(monthly_hydro_generation) > 12:
    monthly_hydro_generation = monthly_hydro_generation[:12]
    monthly_inflow = sop_results[:12, 0]  # m³/s
else:
    monthly_inflow = sop_results[:, 0]  # m³/s

# 确保是12个月的数据
if len(monthly_hydro_generation) != 12:
    raise ValueError(f"SOP计算结果不是12个月，而是{len(monthly_hydro_generation)}个月")

elapsed_time = time.time() - start_time
print(f"\nSOP计算完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
print(f"  月尺度水电发电量 (MWh): {monthly_hydro_generation}")
print(f"  月尺度入库流量 (m³/s): {monthly_inflow}")
```

**修改后**：
```python
monthly_hours = 30.4 * 24  # 每月小时数
monthly_hydro_generation = monthly_power * monthly_hours  # MWh

# 处理30年数据：保留完整的360个月数据
if len(monthly_hydro_generation) == 360:
    # 30年数据（360个月），保留完整数据
    monthly_inflow = sop_results[:, 0]  # m³/s
    print(f"  检测到30年数据（{len(monthly_hydro_generation)}个月）")
elif len(monthly_hydro_generation) > 12:
    # 多年数据但不是30年，只取第一年（前12个月）
    print(f"  检测到{len(monthly_hydro_generation)}个月数据，取第一年")
    monthly_hydro_generation = monthly_hydro_generation[:12]
    monthly_inflow = sop_results[:12, 0]  # m³/s
else:
    # 12个月或更少，直接使用
    monthly_inflow = sop_results[:, 0]  # m³/s

# 验证数据长度（允许12个月或30年）
if len(monthly_hydro_generation) not in [12, 360]:
    print(f"\n⚠️  警告: SOP计算结果为{len(monthly_hydro_generation)}个月，不是标准12个月或30年(360个月)")
    # 如果是12的倍数且大于12，可能是其他年份范围
    if len(monthly_hydro_generation) % 12 == 0 and len(monthly_hydro_generation) > 12:
        years = len(monthly_hydro_generation) // 12
        print(f"  检测到{years}年数据，继续处理...")

elapsed_time = time.time() - start_time
print(f"\nSOP计算完成！耗时: {elapsed_time:.2f}秒 ({timedelta(seconds=int(elapsed_time))})")
if len(monthly_hydro_generation) == 360:
    print(f"  月尺度水电发电量: 30年数据 (360个月)")
else:
    print(f"  月尺度水电发电量 (MWh): {monthly_hydro_generation}")
print(f"  月尺度入库流量 (m³/s): 前12个月 {monthly_inflow[:12]}")
```

**修改原因**：
1. **保留30年完整数据**：当检测到360个月时，不再截断为12个月
2. **灵活处理多种情况**：
   - 360个月：保留完整数据
   - 12-360个月（非360）：只取第一年
   - 12个月：直接使用
3. **增强错误提示**：从`raise ValueError`改为`print警告`，允许其他年份数
4. **优化输出显示**：30年数据不再打印全部数值，只显示概况

**关键逻辑变化**：
- 旧逻辑：`len > 12 → 截断为12个月`
- 新逻辑：`len == 360 → 保留完整；len > 12且≠360 → 截断为12个月`

---

## 修改统计

### 修改文件数量
- **总计**：2个文件
  - `01_SOP计算\main.py`
  - `主程序.py`

### 修改行数统计
- **01_SOP计算\main.py**：+45行，-11行
- **主程序.py**：+21行，-7行
- **总计**：+66行，-18行

### 修改点数量
- **总计**：6个主要修改点

---

## 修改影响分析

### 1. 功能影响
| 功能模块 | 影响程度 | 说明 |
|---------|---------|------|
| SOP计算核心逻辑 | 无影响 | 计算公式保持不变 |
| 数据输入处理 | 扩展 | 新增支持360个月数据 |
| 数据输出格式 | 增强 | Excel增加年份和月份列 |
| 主程序数据接收 | 扩展 | 支持接收360个月数据 |

### 2. 向后兼容性
✅ **完全兼容旧数据**
- 原有12个月数据仍能正常处理
- 代码自动识别数据规模并适配
- 不影响现有功能

### 3. 数据流验证
```
输入数据（360个月）
    ↓
01_SOP计算\main.py
    ├─ 识别为30年数据
    ├─ reshape为(30, 12)
    ├─ 计算360个月的出力
    └─ 保存到Excel（带年份和月份列）
    ↓
主程序.py
    ├─ 接收360个月数据
    ├─ 保留完整360个月
    └─ 用于后续模拟运行
```

---

## 测试建议

### 1. 单元测试
```python
# 测试12个月数据（旧格式）
inflow_1year = np.random.rand(12)  # 应自动识别为1年数据

# 测试360个月数据（新格式）
inflow_30years = np.random.rand(360)  # 应自动识别为30年数据

# 测试其他年份数据
inflow_10years = np.random.rand(120)  # 应识别为10年数据
```

### 2. 集成测试
1. 准备30年来流数据文件（360行）
2. 运行`01_SOP计算\main.py`
3. 检查Excel输出：
   - Sheet1应包含360行数据
   - 年份列从2035到2065
   - 月份列循环1-12
4. 检查主程序能否正确接收360个月数据

### 3. 边界测试
- 12个月：应正常处理
- 360个月：应正常处理
- 24个月：应截断为12个月
- 11个月：应报错（不是12的倍数）

---

## 注意事项

### 1. 数据文件准备
用户需要准备包含360个值的来流数据文件，格式为：
```
# data/来流.txt
value1
value2
...
value360
```

### 2. 内存占用
- 1年数据：12行 × 6列 = 72个浮点数
- 30年数据：360行 × 6列 = 2160个浮点数
- 内存增加约30倍，但对现代计算机影响微小

### 3. Excel文件大小
- 1年数据：约10 KB
- 30年数据：约50 KB
- 文件大小增加，但仍在合理范围

### 4. 后续模块适配
主程序已支持360个月数据的接收，但后续模块（如模拟运行、经济计算）可能需要进一步调整以充分利用30年数据。

---

## 总结

### 主要成果
✅ SOP计算模块成功扩展为支持30年数据  
✅ 向后兼容12个月数据  
✅ Excel输出增加年份和月份标识  
✅ 主程序能正确接收360个月数据  
✅ 所有修改通过语法检查  

### 下一步建议
1. 准备30年来流数据进行实际测试
2. 确认后续模块对30年数据的处理需求
3. 如需要，继续适配其他模块（输电曲线、模拟运行等）

---

**文档生成时间**：2026-01-09  
**修改人员**：AI助手  
**审核状态**：待用户验证
