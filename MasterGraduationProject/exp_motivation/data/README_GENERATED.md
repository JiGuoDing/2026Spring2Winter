# 由 dataset/tools/stage_motivation.py 生成

本目录的 29 个文件来自 `dataset/`（`dataset-v0.9.0` 全实测同源投影）。
包含慢模型 (`real_calibration_300.csv`)、四部署三家族对比 (`qwen3_gpu02_suite_summary.json`、`gpt_oss_20b_suite_summary.json`、`real_calibration_300_gemma-4-26b-a4b.csv`、`gemma4_suite_summary.json`)、现代六阶段重排 RAG (`rag_rerank_costs.csv` / `rag_rerank_scale_costs.csv` 及 RTX 3090 GPU 对照 `rag_rerank_gpu_costs.csv` / `rag_rerank_scale_gpu_costs.csv`)、生产级 444.5 万行 ACT 网关 (`act_prod_costs.csv` 及 64 核 Linux 服务器对照 `act_prod_linux_costs.csv`)、真实生产追踪嫁接诊断 (`trace_grafting_diagnostics.json`)、多部署画像 (`deployment_profiles.json`) 与更新影响面 (`update_impact_summary.jsonl`)。
重新生成：`python dataset/tools/stage_motivation.py`。
