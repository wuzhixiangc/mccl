# BotC JSON5 配置与 HTTP 启动简化

## 目标

BotC 原先完全依赖命令行参数。启用本地 HTTP 服务至少需要同时传入
`--http` 和 `--http-admin-token`，Minecraft、DeepSeek、运行时和 HTTP
选项分散在一条较长的命令中。

现在推荐复制 `runs/botc/botc.example.json5` 为被 Git 忽略的
`botc.json5`，编辑后运行：

```sh
PYTHONPATH=../../pymcclient/src:src python -m botc --config botc.json5
```

## 配置格式

配置分为五个顶层对象：

- `minecraft`：服务器、账号、版本、进入流程、菜单/快捷栏、操作员和 SRV。
- `deepseek`：API key 文件和模型。
- `runtime`：超时、延迟、重连、单次运行和调试。
- `http`：启用状态、loopback 地址、端口、admin token 和 SQLite 数据库。
- `logging`：日志级别。

加载器接受 JSON5 注释、尾随逗号、单引号和无引号键。它拒绝未知 section、
未知字段、错误类型、非法枚举、无效端口和越界快捷栏槽位，错误消息包含完整的
配置路径，例如 `http.port`。相对的 `deepseek.api_key` 和 `http.db` 从
配置文件所在目录解析，`~` 会展开到用户主目录。

配置只替换明确填写的默认值。显式 CLI 参数在 JSON5 之后解析，因此仍可临时
覆盖配置：

```sh
python -m botc --config botc.json5 --username temporaryBot --log-level DEBUG
```

不使用 `--config` 时，旧命令和默认值保持兼容。`pve` 入口在配置没有显式
指定 `minecraft.entry_flow` 时仍使用 PVE 默认菜单策略。

## HTTP 设置

HTTP 的 `enabled`、`host`、`port`、`admin_token` 和 `db_path` 集中到
`BotCHttpSettings`，`BotConfig` 只持有一个 HTTP 设置对象。根 Bot 将该
对象直接传给服务；创建子 Bot 时通过不可变 dataclass replacement 关闭
HTTP，避免子进程重复绑定端口。

安全规则不变：

- 只允许 loopback 地址。
- 启用 HTTP 时必须提供非空 admin token。
- `botc.json5` 被项目 `.gitignore` 忽略，示例只包含占位密钥。
- SQLite、HTTP ledger meta、HTTP 响应和结构清单仍使用标准 JSON。

HTTP POST 请求体也接受 JSON5，便于手写带注释、尾随逗号、单引号和无引号
键的请求。`application/json` 与 `application/json5` 均可使用；标准 JSON
本身是有效 JSON5，所以现有客户端不需修改。响应继续使用严格
`application/json`，兼容浏览器 `JSON.parse`、Java Gson 和现有
mcclientmod 结构上传客户端。非法输入保留 `bad_json` 错误码，并明确区分
解析错误与“根节点必须是对象”。

## 验证

2026-08-06 执行：

- BotC 完整测试：`244 passed`。
- JSON5/CLI/HTTP 定向测试：`205 passed`。
- HTTP JSON5 定向测试：`20 passed`。
- IDE linter：修改文件无错误。

新增测试覆盖 JSON5 注释、尾随逗号、无引号键、相对路径、未知字段、错误
类型、CLI 覆盖、PVE 默认入口、集中式 HTTP 设置、loopback/token 校验以及
标准 JSON 响应兼容。HTTP 测试另覆盖两种 Content-Type 下的手写 JSON5、
非法 JSON5 和非对象根节点。
