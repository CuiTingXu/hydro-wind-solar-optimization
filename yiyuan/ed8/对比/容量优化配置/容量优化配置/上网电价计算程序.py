import numpy as np
import numpy_financial as nf
import pandas as pd
import os


# ================================================================
# 1. 基础参数设置
# ================================================================

# 各类电源单位静态投资成本（元/kW）
CAPEX = {
    "hydro": 8000,     # 水电
    "wind":  3300,     # 风电
    "pv":    3000,     # 光伏
    "stor":  3200,     # 储能
    "coal":  4000,     # 煤电
    "gas":   2500,     # 气电
    "psp":   6300,     # 抽水蓄能
    "csp":   12000     # 光热
}

# 各类电源单位运维成本（元/kW·年）
OPEX = {
    "hydro": 80,
    "wind":  120,
    "pv":    70,
    "stor":  30,
    "coal":  200,
    "gas":   100,
    "psp":   40,
    "csp":   200
}

# 燃料成本（元/kWh）
# 风、光、水、储能、抽蓄、光热不计燃料
FUEL = {
    "coal": 0.40,
    "gas":  0.45
}

# 税费参数
VAT_rate = 0.13          # 增值税税率
VAT_surcharge = 0.12     # 附加税率
income_tax_rate = 0.25   # 企业所得税税率

# 融资与财务参数
equity_ratio = 0.20      # 资本金比例
loan_years = 20          # 贷款年限
loan_rate = 0.045        # 贷款利率
N_years = 30             # 财务测算期
residual_rate = 0.05     # 固定资产残值率（期末）


# ================================================================
# 2. 贷款摊销表（等额本息）
# ================================================================

def loan_schedule(total_invest):

    if total_invest <= 0:
        return [(0, 0)] * loan_years

    loan_amount = total_invest * (1 - equity_ratio)
    annuity = -nf.pmt(loan_rate, loan_years, loan_amount)

    schedule = []
    remaining = loan_amount

    for _ in range(loan_years):
        interest = remaining * loan_rate
        principal = annuity - interest
        remaining -= principal
        schedule.append((principal, interest))

    return schedule


# ================================================================
# 3. 构建【完整】现金流量表（含累计净现金流）
# ================================================================

def build_cashflow_table(p, cap, gen):

    # ---- 总投资 ----
    capex = sum(cap[k] * CAPEX[k] for k in cap)

    # ---- 上网电量 ----
    rawE = sum(gen[k] for k in gen if k != "curtail")
    E = rawE * (1 - gen["curtail"])

    # ---- 成本 ----
    opex = sum(cap[k] * OPEX[k] for k in cap)
    fuel = gen["coal"] * FUEL["coal"] + gen["gas"] * FUEL["gas"]

    schedule = loan_schedule(capex)
    rows = []

    # ===== 年 0：资本金投入 =====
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
        "净现金流(亿元)": -capex * equity_ratio / 1e8,
        "累计净现金流(亿元)": -capex * equity_ratio / 1e8
    })

    cumulative = rows[0]["累计净现金流(亿元)"]

    # ===== 运营期 =====
    for yr in range(1, N_years + 1):

        revenue = p * E
        VAT_out = revenue * VAT_rate
        VAT_in = fuel * VAT_rate
        VAT_pay = max(VAT_out - VAT_in, 0)
        surcharge = VAT_pay * VAT_surcharge

        principal = schedule[yr - 1][0] if yr <= loan_years else 0
        interest = schedule[yr - 1][1] if yr <= loan_years else 0

        profit_bt = revenue - opex - fuel - interest
        income_tax = max(profit_bt, 0) * income_tax_rate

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

    # ---- 期末残值 ----
    rows[-1]["净现金流(亿元)"] += capex * residual_rate / 1e8
    rows[-1]["累计净现金流(亿元)"] += capex * residual_rate / 1e8

    return pd.DataFrame(rows)


# ================================================================
# 4. IRR 与投资回收期
# ================================================================

def irr_of_table(df):
    cf = df["净现金流(亿元)"].values.astype(float)
    irr = nf.irr(cf)
    return -1 if irr is None or np.isnan(irr) else irr

def payback_period(df):
    cum = df["累计净现金流(亿元)"].values

    for i in range(1, len(cum)):
        if cum[i] >= 0:
            return (i - 1) + (-cum[i - 1]) / (cum[i] - cum[i - 1])
    return None


# ================================================================
# 5. 反算上网电价（含电价上限约束）
# ================================================================

def solve_tariff(cap, gen, coal_price_recv,
                 initial_tariff=0.30, irr_target=0.065):
    """
    电价上限 = 受端燃煤基准电价 × 1.2
    目标：找到 IRR = 6.5% 的最小上网电价
    """

    p_max = coal_price_recv * 1.20

    table_max = build_cashflow_table(p_max, cap, gen)
    irr_max = irr_of_table(table_max)

    # 在电价上限下仍达不到 IRR 目标
    if irr_max < irr_target:
        return None, table_max, None

    low = 0.0
    high = min(initial_tariff * 5.0, p_max)

    for _ in range(80):
        mid = (low + high) / 2
        irr_mid = irr_of_table(build_cashflow_table(mid, cap, gen))
        if irr_mid < irr_target:
            low = mid
        else:
            high = mid

    final_p = high
    final_table = build_cashflow_table(final_p, cap, gen)
    payback = payback_period(final_table)

    return final_p, final_table, payback

# ================================================================
# 6. Excel 数据读取
# ================================================================

def safe_get(df, rowname, col):
    try:
        v = df.loc[df[0] == rowname, col].values
        return 0.0 if len(v) == 0 or pd.isna(v[0]) else float(v[0])
    except:
        return 0.0

def read_excel_table(path):

    df = pd.read_excel(path, header=None)

    cap = {
        "hydro": safe_get(df, "水电(万kW)", 1) * 1e4,
        "wind":  safe_get(df, "风电(万kW)", 1) * 1e4,
        "pv":    safe_get(df, "光伏(万kW)", 1) * 1e4,
        "stor":  safe_get(df, "储能(万kW)", 1) * 1e4,
        "psp":   safe_get(df, "抽蓄(万kW)", 1) * 1e4,
        "coal":  safe_get(df, "火电(万kW)", 1) * 1e4,
        "gas":   safe_get(df, "气电(万kW)", 1) * 1e4,
        "csp":   safe_get(df, "光热(万kW)", 1) * 1e4,
    }

    def read_gen(col):
        return {
            "hydro": safe_get(df, "水电发电量(万kWh)", col) * 1e4,
            "wind":  safe_get(df, "风电发电量(万kWh)", col) * 1e4,
            "pv":    safe_get(df, "光伏发电量(万kWh)", col) * 1e4,
            "stor":  safe_get(df, "储能放电量(万kWh)", col) * 1e4,
            "psp":   safe_get(df, "抽蓄发电量(万kWh)", col) * 1e4,
            "coal":  safe_get(df, "火电发电量(万kWh)", col) * 1e4,
            "gas":   safe_get(df, "气电发电量(万kWh)", col) * 1e4,
            "csp":   safe_get(df, "光热发电量(万kWh)", col) * 1e4,
            "curtail": safe_get(df, "弃电率", col)
        }

    return cap, {
        "送端友好": read_gen(1),
        "受端友好": read_gen(2),
        "送受端兼顾": read_gen(3)
    }

# ================================================================
# 7. 批量运行并输出完整现金流量表
# ================================================================

def batch_run(model_dir, output_dir, coal_price_recv, initial_tariff=0.30):

    files = [f for f in os.listdir(model_dir) if f.endswith(".xlsx")]

    for f in files:

        print(f"\n处理方案：{f}")
        cap, scenarios = read_excel_table(os.path.join(model_dir, f))

        out_path = os.path.join(
            output_dir,
            f"{os.path.splitext(f)[0]}_现金流量表.xlsx"
        )
        writer = pd.ExcelWriter(out_path, engine="xlsxwriter")

        for mode, gen in scenarios.items():

            p, table, pb = solve_tariff(
                cap, gen, coal_price_recv, initial_tariff
            )

            if p is None:
                info = pd.DataFrame({
                    "年": [
                        "在电价上限下 IRR < 6.5%",
                        "未达到收益率要求",
                        ""
                    ]
                })
            else:
                info = pd.DataFrame({
                    "年": [
                        f"最终上网电价：{p:.4f} 元/kWh",
                        f"投资回收期：{pb:.2f} 年",
                        ""
                    ]
                })

            df_out = pd.concat(
                [info, pd.DataFrame({"年": [""]}), table],
                ignore_index=True
            )

            df_out.to_excel(writer, sheet_name=mode, index=False)

        writer.close()

    print("\n全部方案现金流量表（含累计净现金流）已生成")


# ================================================================
# 8. 主程序入口
# ================================================================

if __name__ == "__main__":

    model_dir = r"d:\Users\ASUS\Desktop\贵阳院容量配置项目\代码\上网电价\模型输出结果"
    output_dir = r"d:\Users\ASUS\Desktop\贵阳院容量配置项目\代码\上网电价\现金流结果"

    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    coal_price_recv = 0.45   # 受端燃煤基准电价（元/kWh）
    initial_tariff = 0.30    # 初始上网电价（元/kWh）

    batch_run(
        model_dir,
        output_dir,
        coal_price_recv,
        initial_tariff
    )
