# model-audit · Claude Code 中转验模

用输入 Token 计数比较中转响应与本地分词器的相容程度，支持主动抽检和离线 JSONL。适用 macOS / Linux，推荐 Python 3.10–3.13，需要 Python 的 venv 和 pip。用户级安装还需要 Git。

## 安装与更新

### Claude Code 插件

在终端用仓库链接把插件装入 Claude Code（Claude Code 2.1.292 或更新版本）。

```sh
claude plugin install model-audit --marketplace https://github.com/mintmy9527/model-audit.git
```

安装后新开 Claude Code 会话，使用 `/model-audit:model-audit` 自测。首次运行会初始化依赖和分词器。插件更新可通过 Claude Code 的插件管理界面完成。

### 用户级 Skill

也可以选择用户级安装。在终端安装到用户级 Claude Code skills 目录 `~/.claude/skills/model-audit`。

```sh
curl -fsSL https://raw.githubusercontent.com/mintmy9527/model-audit/main/install.sh | bash
```

更新已安装版本。

```sh
curl -fsSL https://raw.githubusercontent.com/mintmy9527/model-audit/main/install.sh | bash -s -- update
```

如使用其他 Claude 配置目录，可在安装命令前设置 `CLAUDE_CONFIG_DIR`，例如：

```sh
curl -fsSL https://raw.githubusercontent.com/mintmy9527/model-audit/main/install.sh | CLAUDE_CONFIG_DIR=/absolute/path/to/claude-config bash
```

也可以将仓库检出到 skills 目录后，在该目录运行 `bash install.sh init`。旧版的 `sh setup.sh` 仍可使用。初始化会创建独立虚拟环境、从 PyPI 安装 tokenizers 0.22.2、下载 DeepSeek 官方 V4 分词器并运行自测。仅读取校验通过的 tokenizer.json，不执行压缩包内的 Python 代码。无需官方 Key 或模型权重。分词器来源见 [DeepSeek Token 用量文档](https://api-docs.deepseek.com/zh-cn/quick_start/token_usage/)和使用固定校验值的 [V4 压缩包](https://cdn.deepseek.com/api-docs/deepseek_v4_tokenizer.zip)。若官方更新文件导致校验失败，请先核实版本。

也可以把仓库地址交给 Claude Code 安装。示例提示词：

> 请查看 https://github.com/mintmy9527/model-audit 的 README，按其中的用户级安装步骤安装 model-audit，运行自测并汇报结果。不要发起付费 probe 请求。

安装后新开 Claude Code 会话。运行 `/model-audit` 自测，无需 API Key。

## 使用

用户级 Skill 在 Claude Code 中使用以下命令。插件安装时将命令前缀 `/model-audit` 替换为 `/model-audit:model-audit`。

```text
/model-audit
/model-audit probe
/model-audit probe 3
/model-audit probe 2 --tokenizer qwen=/absolute/path/tokenizer.json
/model-audit offline /absolute/path/usage.jsonl
```

无参数只做自测。显式运行 probe 才会请求模型，每轮向单一配置的目标发送相同的 12 条公开合成短文本，每次最多请求 8 个输出 Token。3 轮共 36 次，可能计费。仅处理非流式响应，不发送项目或聊天内容。Claude Code 本身仍可能产生模型费用。主动检测使用独立短请求，无法代表主会话的长上下文或工具流量。

也可直接在终端运行。以下以默认安装目录为例。

```sh
cd ~/.claude/skills/model-audit
.venv/bin/python scripts/audit.py demo
.venv/bin/python scripts/test_audit.py
.venv/bin/python scripts/audit.py probe --rounds 2
.venv/bin/python scripts/audit.py offline --file /absolute/path/usage.jsonl
```

`demo` 使用合成数据。`test_audit.py` 只访问本机模拟的 Anthropic 和 OpenAI 接口，覆盖用量解析、鉴权失败及自定义地址的密钥隔离。`probe` 会访问配置的接口。

## 接口配置与隐私

默认使用启动 Claude Code 的 shell 中已有的 `ANTHROPIC_BASE_URL`、`ANTHROPIC_MODEL` 和 `ANTHROPIC_AUTH_TOKEN`（Bearer 优先）或 `ANTHROPIC_API_KEY`（x-api-key）。可用 `AUDIT_MODEL` 指定中转实际模型名。不会读取 Claude 登录凭据或从配置文件猜测模型。运行前确认环境变量指向预期服务。不要把 Key 粘进对话。

如需独立配置，可在 Bash 中设置以下变量，替换示例地址和模型名。随后从同一终端启动 Claude，或直接运行脚本。

```bash
export AUDIT_API=openai
export AUDIT_BASE_URL=https://relay.example.com/v1
export AUDIT_MODEL=deepseek-flash
read -rs -p 'Relay API key: ' AUDIT_KEY
echo
export AUDIT_KEY
claude
```

独立 Anthropic 接口使用 `AUDIT_API=anthropic`，若走 Bearer 还需设置 `AUDIT_AUTH=bearer`。独立地址要求独立 `AUDIT_KEY`，避免串用密钥。地址填写到 /v1 或其上一级，可保留供应商路径前缀。仅允许 HTTPS 或本机回环 HTTP。模型支持关闭思考时可设置 `AUDIT_DISABLE_THINKING=1`。若不希望 Claude Code 接触该环境变量，可单独在终端运行脚本，结束后执行 `unset AUDIT_KEY`。切换服务时同时更换地址与 Key。

## 离线 JSONL

每行一条，至少 3 个不同输入。text 是完整的单条用户文本，input_tokens 为接口报告的总输入（Anthropic 需加缓存读取与创建）。使用相同模板、固定 system、无历史、无工具的样本。可选 output 和 output_tokens 仅用于无思考、无工具的完整纯文本。原始 Claude Code 会话日志不能直接套用。以下仅展示格式。

```jsonl
{"text":"苹果","input_tokens":10}
{"text":"std::vector<int>","input_tokens":14,"output":"OK","output_tokens":1}
{"text":"🐾 123","input_tokens":12}
```

## 如何判断

每个候选计算远端输入计数减本地计数，以中位数消除固定开销，再比较绝对残差。MAE 越小越相容。只有一个候选时只能看拟合程度。within_one 表示残差不超过 1 的样本数，max_error 为最大残差。output_exact / output_n 表示输出精确匹配数及有效输出样本数。repeated 为额外重复次数，有重复时才解读 unstable_inputs。

重复输入计数波动也可能来自网关模板变化。输出只有 OK 时区分度低，隐藏推理、结束符等会影响计数。脚本不保存提示、密钥或返回正文，控制台只打印汇总。未附豆包分词器。计数匹配无法排除中转重算或按任务分流，也不能据此断定真实模型或估算混用比例。候选接近时难以区分。异常时可在同格式、同版本官方接口重复同一轮比较。

## 网关提示词检测

    /model-audit diff before.json after.json
    /model-audit probe 1 --save official.jsonl
    /model-audit probe 1 --save relay.jsonl
    /model-audit compare official.jsonl relay.jsonl

两次 probe 分别在官方和中转配置下运行，合计 24 次请求。保持协议、模型版本及参数一致。compare 按 text 对齐，正数表示中转多计。固定差值不能证明注入。

diff 使用同一请求转发前后的 JSON 请求体，支持 Anthropic Messages、OpenAI Chat 和 Responses 常见文本格式。只比较指令文本，忽略用户消息、工具、请求头。instructions 归入 system。相同角色的相邻块可能合并，复杂改写只提供一种可能的差分。输出可能含敏感内容，先脱敏。希望数据只留本地时，在安装目录直接运行以下命令，避免把结果发送给 Agent。

    python3 scripts/prompts.py diff before.json after.json
    python3 scripts/prompts.py compare official.jsonl relay.jsonl
