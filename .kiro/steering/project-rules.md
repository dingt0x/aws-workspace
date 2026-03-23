# 项目规则

## Python 环境

- 运行 Python 脚本时，始终使用项目根目录下的 `.venv` 虚拟环境
- 执行命令示例：`.venv/bin/python script.py`
- 安装依赖时，使用 `uv` 而不是 `pip`，例如：`uv add <package>` 或 `uv pip install <package>`

## AWS 配置

- 默认 region 使用 `cn-northwest-1`

## 临时脚本存放规则

- 临时生成的脚本文件，保存在当前目录下以日期命名的子目录中
- 目录格式：`YYYY-MM-DD/`，例如：`2026-03-23/`
- 每次生成脚本前，确认当天日期目录是否存在，不存在则创建

## 文档存放规则
- 和脚本存放规则一致

