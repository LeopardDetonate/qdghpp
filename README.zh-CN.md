# polymarket-checks

[English](README.md) | **简体中文**

**离线核验 Polymarket 回测成交与信号记录。不用改写现有代码，直接把导出表格丢进来，逐笔排查历史费率错用、秒级时间桶越界、TWAP 结算反转和 V1/V2 资产反买。**

[![CI](https://github.com/millibook/polymarket-checks/actions/workflows/ci.yml/badge.svg)](https://github.com/millibook/polymarket-checks/actions/workflows/ci.yml)
[![Upstream Probe](https://github.com/millibook/polymarket-checks/actions/workflows/upstream.yml/badge.svg)](https://github.com/millibook/polymarket-checks/actions/workflows/upstream.yml)
[![Status](https://img.shields.io/badge/status-持续维护-0f766e.svg)](https://github.com/millibook/polymarket-checks/issues)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0f766e.svg)](pyproject.toml)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-无第三方依赖-334155.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-64748b.svg)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg">
  <img alt="Polymarket 回测常见误差：秒级快照时间桶偏移 +998ms、L2 深度与延迟衰减曲线、Chainlink 60 秒 TWAP 窄幅反转分布" src="assets/hero-light.svg" width="100%">
</picture>

## 快速开始

只依赖 Python 3.11+ 标准库，不发网络请求，也不需要注册账号。先跑一遍内置实测案例和 44 条标准测试向量：

```bash
uvx polymarket-checks demo
```

核验你自己导出的成交表或信号表，支持 CSV、JSONL、JSON 和标准输入管道：

```bash
uvx polymarket-checks check my_trades.csv
```

---

## 三个常见回测误差

短周期预测市场回测里，账面利润常被三类数据口径问题虚增。完整复核步骤见 [docs/evidence.md](docs/evidence.md)。

- **Gamma 历史费率回溯漂移**：今天去查 2026 年 8 月 14 日的 BTC 5 分钟市场 `btc-updown-5m-1786665600`，Gamma 接口返回的 `feeSchedule.rate` 是 0.01，100 股 0.50 美元的买单只算 0.25 美元手续费。核对 `/v2/activity` 里 122 笔真实吃单交割差额，当时实际收取的费率全部是 0.07，实扣 1.75 美元，直接漏算了 85.7%。反过来，如果误把已废弃 `/fee-rate` 接口返回的开关值 `base_fee = 1000` 当成基点，手续费又会被放大 4 到 40 倍。
- **秒级快照时间桶越界**：抽查 2026 年 12 月 18 日全天 172,800 行 1 秒盘口快照，按整秒 `ts_s` 打标的行记录的是这一秒结束时的盘口，`exchange_ts_ms` 中位数落在 `ts_s` 后 998 毫秒。信号在 `12:00:01.004` 触发时如果直接匹配 `12:00:01` 这一行，相当于提前偷看了 994 毫秒之后的挂单簿。
- **60 秒 TWAP 结算反转与盘口深度消耗**：BTC 5 分钟合约在 2026 年 8 月 6 日前按 Chainlink 整秒现价结算，8 月 7 日起改为 30 秒 TWAP，8 月 14 日零点起改为 60 秒 TWAP。在 12 月 18 日全天 287 场可对齐样本里，收盘现价与官方 60 秒 TWAP 结果相反的有 23 场，占 8.01%；收盘价距开盘锚点不足 5 个基点的 63 场焦灼局里，有 20 场反转，占 31.7%。把同一批 21 个配对信号放进 211 万条 `book_deltas` 按 500 美元逐档吃单并扣费，原本按最近成交价算出的每股 +2.24 美分账面优势，在 205 毫秒到达延迟下变成每股 -0.86 美分。

---

## 接入方式

不需要重写现有回测逻辑，也不用继承任何框架基类，按你的技术栈挑一种即可：

| 方式 | 入口 | 适用场景 |
|---|---|---|
| **1. 命令行核验** | `uvx polymarket-checks check trades.csv` | 任意语言导出的 CSV 或 JSONL 成交表，逐笔跑完核验 |
| **2. Python 函数库** | `pip install polymarket-checks` | 在 Python 脚本里调用定点费率、时钟、结算和整数盘口核验 |
| **3. Agent 规则包** | [skills/polymarket-checks/SKILL.md](skills/polymarket-checks/SKILL.md) | 给 Claude Code、Codex、Cursor 补充不到 500 Token 的最新规则 |
| **4. 跨语言测试向量** | [cases/](cases/) | 用 Rust、TypeScript、Go 写回测时，直接读取 44 条 JSON 标准答案对账 |

### 1. 命令行查表

```bash
# 先试跑仓库自带的 5 行错误样本
uvx polymarket-checks check examples/sample_trades.csv

# 列名不同也不用改原表，配一个 5 行 TOML 映射即可
uvx polymarket-checks check my_backtest.csv --map columns.toml --json
```

<details>
<summary>查看 <code>examples/sample_trades.csv</code> 的终端输出</summary>

```text
Polymarket Backtest Verification Report · rows=5 · PASS=14 FAIL=4 WARN=0 UNKNOWN=1
------------------------------------------------------------------------------
[FAIL   ] HISTORICAL_FEE_MISMATCH: [ord_aug_gamma_fee] Claimed fee $0.25000 disagrees with historical rule crypto-updown-short-pre-20261120 (rate=0.07 -> expected $1.75000, delta -1.50000 USDC / -85.7%).
[UNKNOWN] MISSING_MILLISECOND_L2_BOOK: Execution feasibility at +205ms cannot be verified from trade rows or 1s snapshots alone; supply millisecond L2 book events (--book-events).
[FAIL   ] BUCKET_LABEL_LOOKAHEAD: [ord_bucket_peek] exchange_ts_ms (1797595201998) is 998.0ms after recv_ts_ns; recv_ts_ns acts as a bucket start label (leaks +994.0ms vs decision).
[FAIL   ] SPOT_VS_TWAP_SETTLEMENT_FLIP: [ord_twap_flip] Claimed winner UP contradicts official 60s TWAP outcome DOWN (price_to_beat=104500.00, settlement_price=104496.20).
[FAIL   ] OUTCOME_TOKEN_INVERTED: [ord_inverted_token0] Claimed asset pos_down does not match outcome 'Up' (expected pos_up; check reversed outcomes ordering or index-0 assumption).
[PASS   ] FEE_OK / IDENTITY_OK / CLOCK_OK / SETTLEMENT_OK: [ord_clean_pass] All checks passed.
```

</details>

<details>
<summary>查看自定义列名映射与 Parquet 支持</summary>

```toml
[columns]
trade_id = "my_order_id"
trade_time = "exec_utc"
shares = "contracts"
price = "entry_px"
claimed_fee = "commission_usdc"
```

默认识别的列别名与可选 Parquet 直读方式见 [docs/inputs.md](docs/inputs.md)。

</details>

### 2. Python 函数调用

```python
import polymarket_checks as pmc

# 按交易当期生效的历史规则核验 5 位小数手续费
res = pmc.check_fee(
    shares="100",
    price="0.50",
    claimed_fee="0.25000",          # 误用了今天 Gamma 返回的 0.01
    trade_time="2026-08-14T00:02:10Z",
    category="crypto_updown_short",
    asset="BTC",
    period="5m",
)
print(res.status, res.code, res.details["expected_fee"])
# -> FAIL HISTORICAL_FEE_MISMATCH 1.75000

# 核对 V1/V2 资产字段与 outcomes 顺序，防止写死下标 0 买反方向
id_res = pmc.resolve_outcome_asset(
    version="v2",
    outcomes=["Down", "Up"],
    position_ids=["pos_dn", "pos_up"],
    target_outcome="Up",
    claimed_asset_id="pos_dn",
)
print(id_res.status, id_res.code, id_res.details["resolved_asset_id"])
# -> FAIL OUTCOME_TOKEN_INVERTED pos_up
```

完整脚本见 [examples/check_my_data.py](examples/check_my_data.py) 和 [examples/execution_cost_matrix.py](examples/execution_cost_matrix.py)，包含微单位整数价格、世界杯 0.0025 最小报价单位、逐档舍入计费和连续订单深度自扣减。

### 3. Agent 规则文件

主文件 [SKILL.md](skills/polymarket-checks/SKILL.md) 控制在 500 Token 以内，按需读取 `references/` 目录下的费率切点与接口迁移表，避免 AI 写出已返回 HTTP 410 的旧版 `/trades` 接口或直接取 `clobTokenIds[0]`：

```bash
mkdir -p ~/.claude/skills && cp -R skills/polymarket-checks ~/.claude/skills/
```

### 4. 跨语言 JSON 测试向量

[cases/](cases/) 目录下整理了 44 条独立 JSON 用例，跨语言自研引擎可以直接拿来跑回归测试：

- [cases/fees.json](cases/fees.json)：14 条，覆盖历史费率分期、5 位小数四舍五入、Maker 零费率与 `/fee-rate` 开关值误用。
- [cases/identity.json](cases/identity.json)：8 条，覆盖 V1/V2 字段切换、`["Down", "Up"]` 倒序配对与 `/markets/keyset` 默认漏查 V2 市场。
- [cases/settlement.json](cases/settlement.json)：7 条，覆盖现价、30 秒 TWAP、60 秒 TWAP 切换边界、平局判涨规则与尾盘反转。
- [cases/clocks.json](cases/clocks.json)：8 条，覆盖秒级时间桶越界、未封盘时间桶读取与早于 `resolved_ts_ms` 提前复用资金。
- [cases/book.json](cases/book.json)：7 条，覆盖多档 FAK/FOK、0.0025 报价单位、序号跳号失效保护与深度自扣减。

---

## 五项核验与 UNKNOWN 状态

| 模块 | 拦截的错误 | 何时返回 `UNKNOWN` |
|---|---|---|
| `fees` | Gamma 历史费率漂移、把 `/fee-rate` 的 1000 当费率、给 Maker 错扣费、逐档舍入误差 | 属于未收录的特殊自定义费率时期且未传入显式费率 |
| `identity` | 遇到 `["Down", "Up"]` 硬取下标 0、漏读 `version="v2"` 的 `positionIds`、查 keyset 误传 `offset` | 协议版本号不在已知列表内 |
| `settlement` | 2026 年 8 月后的加密涨跌盘仍按秒级现价结算、平局比较符写错 | TWAP 合约缺少权威结算价且无完整价格流 |
| `clocks` | `exchange_ts_ms` 晚于 `recv_ts_ns` 的伪接收时间、读取未走完的时间桶、提前复用未决资金 | 输入行未提供物理 `recv_ts_ns` 或可用时间上界 |
| `book` | 非整 Tick 报价、连续虚拟单重复消耗同一批静止挂单 | 未提供毫秒级 `book_events`，或盘口因 `seq` 跳号等待新快照重锚 |

成交表里只有历史成交价、缺少当时的毫秒级挂单簿时，程序不按固定基点硬猜滑点。这类记录会直接标成 `UNKNOWN`，把“已核验通过”和“缺少盘口证据”拆开。

---

## 局限与边界

详细说明见 [docs/limitations.md](docs/limitations.md)：

- **反事实冲击不可观测**：深度自扣减只能防止你自己的连续虚拟单把同一档挂单吃两次。如果真实订单打进市场，其他做市商会不会立刻撤单改价，历史数据回答不了。
- **单日样本只说明执行损耗机制**：`demo` 内置的 21 个配对信号来自同一天 3 场市场，用来展示成交成本如何吞掉账面价差，不能外推任何策略的长期收益。
- **暂不模拟被动挂单排队**：当前版本校验 Maker 零手续费和时钟因果性，不估计被动限价单在队列里的成交概率。

---

## 数据与维护

Polymarket 的费率系数、结算窗口和接口字段经常调整。本仓库配置了每周定时运行的线上接口巡检工作流 [upstream.yml](.github/workflows/upstream.yml)，自动探测 Gamma 与 Data API v2 字段变更。遇到未覆盖的市场类型或边界问题，欢迎直接提 [GitHub Issue](https://github.com/millibook/polymarket-checks/issues)，附上市场 `slug` 或样例行即可，确认后会及时修复并补入测试题库。

工具本身离线运行，兼容任何自录 CSV、JSONL 或 Parquet 数据：

- **免注册公开 Parquet 样本**：[millibook/polymarket-l2-starter](https://github.com/millibook/polymarket-l2-starter) 提供 1 整天 288 场 BTC 5 分钟秒级快照、3 场共 211 万条毫秒级 `book_deltas`、Chainlink `twap_60s` 与脱敏链上交割样本。
- **跨月历史归档**：本项目由 [Millibook](https://millibook.com/pricing?ref=GITHUB90) 维护，提供多月连续毫秒级 `book_deltas`、秒级快照与 Chainlink 结算参考归档，交流反馈可加 Telegram [@millibook_data](https://t.me/millibook_data)。

## 开源协议

[MIT](LICENSE)


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
