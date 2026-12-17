# 流程维护

- workflow.wdl 是 Choppy 模板，先渲染 project_name 再按 WDL draft-2 解析。inputs 和 defaults 共同决定批量输入。
- normal 路径在工作流入口使用可选字符串，避免空路径被当作 File 本地化。配对分支将路径交给 fastp 的 File 输入。
- 在 Linux 或 WSL 安装 miniwdl 和 Jinja2 后运行 `python3 tests/check_modes.py`。测试用本地占位值适配 OSS 目录，并模拟 GATK 命令，不验证云端文件挂载或分析结果。
