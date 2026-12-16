# 实验三多场景按需局部修复评测集（`exp3_multiscene`）

> 配套规格：[第五版实验三多场景评测集规格](../../../design/research/第五版实验三_多场景局部修复评测集规格_2026-12-14.md) · 数据契约：[SCHEMA_CONTRACT.json](SCHEMA_CONTRACT.json)

本目录在**不修改六个 `v0.3.0` 冻结核心文件及主干 `v0.sqlite`** 的前提下，独立构建第五版第一章第 1.3.2 节与第 1.4.4 节的多场景按需局部修复评测集：

- **规模**：覆盖 4 类执行结构，共 6 个跨业务任务 × 每任务 3 次独立更新 = **18 个更新事件（`E01`–`E18`）** + **4 条受控短流（`SS01`–`SS04`）** + **6 项正确性边界检查（`BC01`–`BC06`）**。
- **三层显式版本模型**：默认表级独立版本向量 + 显式声明物理分区（`fact_deliveries`/`fact_inventory_snapshot`/`fact_supplier_orders` 按 `region_code` 分区；`fact_invoices`/`fact_costs` 按 `date_month` 分区，不可证明单分区时全组安全回退表级失效）+ 整库快照换版全局边界。
- **在线与离线硬隔离**：每个事件严格拆分为 `online_visible` 与 `eval_only`，禁止向在线算法暴露 `gold`、`answer_impact` 或预期分支标签。
- **真值与版本哈希严格耦合**：所有 `eval_only` SQL 真值由 [executor.py](../../db/executor.py) 在独立只读 SQLite 副本上实际执行生成；所有未升版表/分区的物理行哈希在 [verify_exp3_multiscene.py](verify_exp3_multiscene.py) 中逐项校验。

## 目录与运行产物分类

| 文件 / 目录 | 用途 | 状态 |
|---|---|---|
| `build_exp3_multiscene.py` / `verify_exp3_multiscene.py` | 18 事件、只读副本及 4 短流构建与 `7/7` 隔离/真值哈希核验 | 冻结契约与校验通过 |
| `exp3_engine.py` / `test_exp3_engine.py` | 双源缓存/依赖图/动态重放引擎、短流联合运行器与 5 项引擎单测 | 5/5 单测通过 |
| `run_exp3_multiscene.py` | 统一入口：支持 `controlled`、`smoke`、`live`、`short_streams` 与 `--resume`、`--model` | 已使用 |
| `project_prod_latency.py` | 只读后处理：代入 [deployment_profiles.json](../../costs/deployment_profiles.json) `P3` 实测组件生成端到端生产折算表 | 已运行 |
| `runs/controlled_01/` | 18 事件受控执行核对 + `BC01`–`BC06` 边界测试（总调用 `137 / 67 / 54 / 42`） | **正式主结果** |
| `runs/live_162_gemma26b_fp8/` | 162 轮自主真机评测（`Gemma-4-26B-A4B-it` 单卡 FP8）及 `table1_2_prod_projection.csv` | **正式主结果** |
| `runs/short_24_gemma26b_fp8/` | 24 轮短流联合验证（`Gemma-4-26B-A4B-it` 单卡 FP8）及 `table1_3_prod_projection.csv` | **正式主结果** |
| `runs/live_162_gemma12b/` / `runs/short_24_gemma12b/` | 早先 `Gemma-4-12B-it`（思考模式）162 轮 + 24 轮全量运行记录 | **历史归档对照** |
| `runs/_smoke_archive/` | `E06`/`E15`/`E18` 调试阶段烟测输出归档（7 个目录） | **开发期烟测归档** |

## 复现与校验命令

在 `MasterGraduationProject` 根目录执行：

```powershell
# 1. 构建与契约/单测校验
python dataset/darp_eval/exp3_multiscene/build_exp3_multiscene.py
python dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py
python -m unittest dataset/darp_eval/exp3_multiscene/test_exp3_engine.py -v

# 2. 受控执行器核对与 P3 生产耗时折算（无需 GPU）
python dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py --mode controlled --out dataset/darp_eval/exp3_multiscene/runs/controlled_01
python dataset/darp_eval/exp3_multiscene/project_prod_latency.py --live-dir dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8 --short-dir dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8

# 3. 自主真机与短流（需先按 docs/gpu02推理服务使用说明.md 启动端点与跳板机转发）
python dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py --mode live --events all --rounds 3 --resume --env-file dataset/.env.gpu02 --model gemma-4-26b-a4b --out dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8
python dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py --mode short_streams --rounds 3 --resume --env-file dataset/.env.gpu02 --model gemma-4-26b-a4b --out dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8
```
