# BotC 无限额度 token 与 MCP

## 目标

在 `runs/botc/scripts/` 增加一个通过 BotC admin HTTP API 创建无限额度用户
token、并把该 token 的 BotC 能力暴露为 MCP tools 的程序。程序不直接修改
SQLite，支持本地 stdio 和 loopback Streamable HTTP 两种 MCP transport。

## 无限额度模型

`tokens` 表新增 `unlimited INTEGER NOT NULL DEFAULT 0`。服务启动时读取
`PRAGMA table_info(tokens)`，为旧数据库原地增加字段，因此现有 token 和余额
不丢失。

Admin 创建/更新 token 时可以传：

```json5
{
  owner: 'player',
  username: 'childBot',
  password: 'password',
  unlimited: true,
}
```

无限 token 仍然是普通 user token：

- 绑定唯一 owner、子 Bot 用户名和密码。
- 不能使用 admin-only token/充值/ledger 接口。
- 可以调用 user/child/structure 接口。
- 付费操作实际扣费为 0，不会因余额不足失败。
- ledger 仍写入 amount 0 的记录，并在 meta 中保存 `unlimited: true` 和
  `listed_cost`，保留操作成本审计信息。

状态和计费响应会返回 `unlimited: true`。省略该字段创建普通 token；更新
同一 token 时也可撤销无限权限。

## MCP 程序

`scripts/botc_mcp.py` 提供两个子命令：

- `create-token`：使用 admin Bearer token 调用 `/api/admin/tokens`，强制
  `unlimited: true`，输出生成的 user token。
- `serve`：使用 user token 连接 BotC HTTP API，并启动 MCPServer。

可用 MCP tools：

- `bot_status`
- `start_child` / `stop_child`
- `child_command` / `child_replies`
- `child_entities` / `child_map_chunk`
- `root_chat` / `root_tell`
- `list_structures`

stdio 模式不向 stdout 输出额外文本，避免破坏 MCP framing。Streamable HTTP
使用官方 MCP Python SDK v2，默认 `127.0.0.1:8766/mcp`，并拒绝非 loopback
绑定。脚本本身不实现 MCP 网络认证，因此不能直接暴露到公网。

脚本支持参数和环境变量：

- `BOTC_HTTP_URL`
- `BOTC_ADMIN_TOKEN`
- `BOTC_TOKEN`
- `BOTC_OWNER`
- `BOTC_USERNAME`
- `BOTC_PASSWORD`

## 验证

2026-08-06 执行：

- BotC 全量测试：`250 passed`。
- MCP/HTTP 定向测试：`26 passed`（包含参数化 transport 用例）。
- `python scripts/botc_mcp.py --help`：成功。
- IDE linter：修改文件无错误。

测试覆盖旧 SQLite schema 迁移、admin 创建无限 token、零余额执行付费命令、
ledger/status 语义、MCP tool 注册、CLI token 创建、stdio 和 Streamable
HTTP transport 参数。
