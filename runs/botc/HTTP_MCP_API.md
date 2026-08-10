# BotC HTTP 与 MCP API 参考

本文档描述 BotC 当前实现的全部 HTTP 路径、MCP 工具、参数格式、返回格式、
权限范围和默认 aircoin 费用。

## 1. 服务地址

- HTTP API 默认地址：`http://127.0.0.1:38473`
- HTTP 管理页面：`http://127.0.0.1:38473/`
- MCP Streamable HTTP 默认地址：`http://127.0.0.1:8766/mcp`
- MCP stdio：不监听端口，由 MCP host 启动进程并通过 stdin/stdout 通信

HTTP 和 MCP Streamable HTTP 都只允许绑定 loopback 地址。MCP Streamable
HTTP 默认要求每个客户端请求携带 BotC bearer token；也可显式切换到旧的
`fixed` 单 token 模式。

## 2. HTTP 通用格式

### 2.1 认证

除管理页面 `/` 外，所有 `/api/...` 请求都必须带：

```http
Authorization: Bearer <token>
```

token 分为：

- Admin token：配置文件 `http.admin_token` 中的值。
- Owner-bound user token：绑定 `owner`、child `username` 和 `password`。
- Ownerless service token：`owner` 为空，绑定一个 API-only child。
- 普通 user token：操作消耗 aircoin。
- Unlimited user token：操作实际消耗为 0，但账本仍记录 listed cost。
- Temporary user token：永久 user token 的限时别名，共享源账号的 child、
  balance、structures 和计费，拥有独立过期时间和撤销状态。

Admin token 可以管理 token、充值、查看账本、使用 root chat/tell，但不能控制
token-bound child。Ownerless token 只能通过 HTTP/MCP 操作其绑定 child、状态和
结构，不能调用 root chat/tell，也不能通过游戏内命令控制。

### 2.2 请求体

POST 请求体必须是 object。支持标准 JSON 和 JSON5：

```http
Content-Type: application/json
```

或：

```http
Content-Type: application/json5
```

JSON5 可以使用注释、单引号、未加引号的 key 和尾逗号。响应始终是严格 JSON。

通用 curl 示例：

```sh
BASE='http://127.0.0.1:38473'
TOKEN='user-token'

curl -sS "$BASE/api/status" \
  -H "Authorization: Bearer $TOKEN"

curl -sS "$BASE/api/child/command" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  --data '{"kind":"slot","message":"3"}'
```

### 2.3 成功响应

普通成功响应：

```json
{
  "ok": true,
  "data": {}
}
```

需要计费的 user 操作：

```json
{
  "ok": true,
  "data": {
    "aircoins": {
      "spent": 1,
      "balance": 99,
      "unlimited": false
    },
    "result": {}
  }
}
```

Unlimited token 的 `spent` 为 `0`，`unlimited` 为 `true`。若操作在执行前扣费
后同步失败，系统会写入 refund 账本记录。

### 2.4 错误响应

```json
{
  "ok": false,
  "error": {
    "code": "missing_token",
    "message": "Authorization: Bearer token is required"
  }
}
```

常见错误：

- HTTP 400：`bad_json`、`bad_field`、`missing_field`、`bad_amount`、
  `bad_ttl`、`invalid_action`、`invalid_structure`、`invalid_structure_name`
- HTTP 401：`missing_token`、`invalid_token`、`token_expired`
- HTTP 402：`insufficient_aircoins`
- HTTP 403：`admin_required`、`user_token_required`、
  `ownerless_token_scope`、`temporary_token_delegation`
- HTTP 404：`not_found`、`unknown_token`、`structure_not_found`
- HTTP 405：`method_not_allowed`
- HTTP 413：`body_too_large`、`structure_too_large`
- HTTP 500：`internal_error`

### 2.5 默认费用

- Child start：1
- Child stop：1
- 普通 child command：1
- `goto`、`follow`、`follow_entity`、`pve`、`dashca`、`cpvp`：5
- Entities：2
- Snapshot：5
- Map chunk：20
- Root chat：1
- Root tell：1
- Child structure load/status/stop：1
- Status、admin 路径、structure upload/list/delete：不走 user 计费

费用保存在 SQLite `prices` 表中；以上是新数据库的默认值。

## 3. HTTP Admin API

### 3.1 创建或更新 token

```http
POST /api/admin/tokens
Authorization: Bearer <admin-token>
Content-Type: application/json
```

请求：

```json
{
  "token": "optional-stable-token",
  "owner": "OptionalPlayerName",
  "username": "childBotName",
  "password": "server-login-password",
  "unlimited": false
}
```

字段：

- `token: string | null`：可选；省略或空值时生成随机 token。
- `owner: string | null`：可选；省略或空字符串时创建 ownerless service token。
- `username: string`：必填，token 绑定的 child Minecraft 用户名。
- `password: string`：可选，默认空字符串。非 `direct` entry flow 中用于
  `/login <password>`；检测到注册提示时用于
  `/reg <password> <password>`。
- `unlimited: boolean`：可选，默认 `false`。

返回：

```json
{
  "ok": true,
  "data": {
    "token": "generated-or-requested-token",
    "token_hash": "sha256-hex",
    "owner": "",
    "username": "childBotName",
    "balance": 0,
    "active": true,
    "unlimited": false
  }
}
```

相同 token 再次提交会更新绑定信息、重新激活 token，并保留原 balance。

### 3.2 列出 tokens

```http
GET /api/admin/tokens?limit=100
```

- `limit` 默认 100，范围 1 到 500。
- 不返回原始 token 或 Minecraft login password。
- 按 `updated_at` 从新到旧排序。
- 每项都包含 `temporary`、`parent_token_hash`、`expires_at`、`expired`；
  临时项的 `balance` 来自共享源账号。

返回：

```json
{
  "ok": true,
  "data": {
    "tokens": [
      {
        "token_hash": "sha256-hex",
        "owner": "",
        "username": "serviceBot",
        "balance": 0,
        "active": true,
        "unlimited": true,
        "created_at": 1786284000.0,
        "updated_at": 1786284000.0
      }
    ]
  }
}
```

### 3.3 读取单个 token

```http
GET /api/admin/tokens/<token_hash>
```

`token_hash` 必须是 64 字符 SHA-256 hex。返回对象格式与 list 中的单项相同。

### 3.4 给普通 token 充值

```http
POST /api/admin/grant
```

请求：

```json
{
  "token": "raw-user-token",
  "amount": 100,
  "note": "optional audit note"
}
```

- `token: string`：必填，原始 user token，不是 token hash。
- `amount: integer`：必填，必须大于 0。
- `note: string`：可选。

返回：

```json
{
  "ok": true,
  "data": {
    "token_hash": "sha256-hex",
    "balance": 100,
    "amount": 100
  }
}
```

### 3.5 查看账本

```http
GET /api/admin/ledger?limit=100
```

- `limit` 默认 100，实际限制为 1 到 500。

返回：

```json
{
  "ok": true,
  "data": {
    "ledger": [
      {
        "id": 1,
        "ts": 1786284000.0,
        "token_hash": "sha256-hex",
        "actor": "owner-or-child-username",
        "operation": "child_command",
        "amount": -1,
        "balance_after": 99,
        "meta": {
          "kind": "slot"
        }
      }
    ]
  }
}
```

### 3.6 撤销 token

```http
DELETE /api/admin/tokens/<token_hash>
```

这是软删除：将 `active` 设为 `false`，立即阻止该 token 的后续 HTTP/MCP
认证，但保留 balance、账本和 structure 审计数据。

返回：

```json
{
  "ok": true,
  "data": {
    "revoked": "sha256-hex",
    "token": {
      "token_hash": "sha256-hex",
      "owner": "",
      "username": "serviceBot",
      "balance": 0,
      "active": false,
      "unlimited": true,
      "created_at": 1786284000.0,
      "updated_at": 1786285000.0
    }
  }
}
```

撤销不会自动停止已经运行的 child，应先调用 child stop。使用相同原始 token
再次调用 create/update 会重新设置 `active=true`。

### 3.7 Token CRUD 快捷程序

程序：`scripts/botc_tokens.py`

公共连接参数：

- `--base-url`：默认 `BOTC_HTTP_URL` 或 `http://127.0.0.1:38473`
- `--admin-token`：默认 `BOTC_ADMIN_TOKEN`
- `--timeout`：默认 30 秒

Create：

```sh
python scripts/botc_tokens.py create \
  --admin-token 'admin-token' \
  --owner 'OptionalOwner' \
  --username 'childBot' \
  --password 'login-password' \
  --unlimited
```

省略 `--owner` 创建 ownerless token；省略 `--token` 生成随机 token。使用
`--no-unlimited` 或不传该选项创建普通 token。

Read：

```sh
python scripts/botc_tokens.py list --admin-token 'admin-token' --limit 100
python scripts/botc_tokens.py get \
  --admin-token 'admin-token' \
  --token-hash '<sha256-hex>'
```

`get` 也可使用 `--token '<raw-token>'`，程序只在本地计算 hash。

Update：

```sh
python scripts/botc_tokens.py update \
  --admin-token 'admin-token' \
  --token '<existing-raw-token>' \
  --owner 'NewOwner' \
  --username 'newChildBot' \
  --password 'new-login-password' \
  --no-unlimited
```

Update 需要原始 token 和完整的新绑定值。它也会重新激活已 revoke 的 token。

Delete/revoke：

```sh
python scripts/botc_tokens.py delete \
  --admin-token 'admin-token' \
  --token-hash '<sha256-hex>' \
  --yes
```

可用 `--token '<raw-token>'` 代替 `--token-hash`。省略 `--yes` 时程序要求交互
确认。

### 3.8 创建临时 user token

```http
POST /api/tokens/temp
Authorization: Bearer <permanent-user-token>
Content-Type: application/json
```

请求：

```json
{"ttl_seconds": 600}
```

`ttl_seconds` 默认 600，允许 60–86400。调用者必须是永久 user token；
admin token 和临时 token 均不能签发。返回只在这一次包含原始 `token`，
同时包含 `token_hash`、`parent_token_hash`、`expires_at`、
`temporary: true` 和共享账号当前 balance。

临时 token 的后续请求使用普通 bearer 格式。它与源 token 共享 child
绑定、balance、unlimited 属性和 structures。撤销源 token 会立即使所有
临时别名失效；仅撤销别名不影响源 token。过期和撤销只阻止新请求，不会
停止已经运行的 child 或任务。

快捷程序：

```sh
BOTC_TOKEN='permanent-user-token' \
python scripts/botc_tmp_token.py --ttl 10m
```

也可用 `--source-token`，或省略 token 后通过隐藏输入提示提供。stdout
只输出新 token JSON，便于脚本读取。

## 4. HTTP Status API

### 4.1 获取状态

```http
GET /api/status
```

Admin token 返回：

```json
{
  "ok": true,
  "data": {
    "admin": true,
    "root": {
      "root_username": "rootBot",
      "stopping": false,
      "root_connected": true,
      "root_position": [0.0, 64.0, 0.0],
      "root_loaded_chunks": 49,
      "root_entity_count": 12,
      "incoming_ai_queue_size": 0,
      "root_action_queue_size": 0,
      "children": []
    }
  }
}
```

User token 额外返回其绑定和 child 状态：

```json
{
  "ok": true,
  "data": {
    "admin": false,
    "owner": "",
    "username": "serviceBot",
    "ownerless": true,
    "token_hash": "credential-sha256",
    "account_token_hash": "source-account-sha256",
    "temporary": true,
    "expires_at": 1786284600.0,
    "balance": 0,
    "unlimited": true,
    "child": {
      "name": "serviceBot",
      "owner": "",
      "api_only": true,
      "running": true,
      "ready": true,
      "last_error": "",
      "position": [0.0, 64.0, 0.0],
      "loaded_chunks": 49,
      "entity_count": 12,
      "queue_size": 0,
      "reply_queue_size": 0
    },
    "root": {}
  }
}
```

永久 token 的 `temporary=false`、`expires_at=null`，且两个 hash 相同。
临时 token 的 `token_hash` 是当前 credential，`account_token_hash` 是共享
资源和计费所用的源 token hash。

## 5. HTTP Child API

以下路径只接受 user token。用户名、密码和 owner 不放在每次请求中，而是从
token 绑定中取得。

### 5.1 启动 child

```http
POST /api/child/start
```

请求：

```json
{}
```

返回 `data.aircoins` 和 `data.result`。`result` 是 child 状态对象。Ownerless
token 启动的 child 会带 `"api_only": true`。

### 5.2 停止 child

```http
POST /api/child/stop
```

请求：

```json
{}
```

返回 `data.aircoins` 和停止后的 child 状态。

### 5.3 发送 child command

```http
POST /api/child/command
```

请求：

```json
{
  "kind": "slot",
  "message": "3"
}
```

- `kind: string`：必填；可写 `slot`、`!slot` 或 `&slot`，前导符会被移除。
- `message: string`：可选，默认空字符串。它是该 command 的参数字符串。

立即返回表示“已入队”，不代表游戏服务器已执行：

```json
{
  "aircoins": {
    "spent": 1,
    "balance": 99,
    "unlimited": false
  },
  "result": {
    "queued": true,
    "bot": "childBotName",
    "kind": "slot",
    "queue_size": 1
  }
}
```

执行结果通过 `/api/child/replies` 获取。

常用 `kind` / `message` 格式：

- `slot`：`"<0-8>"`
- `move`：`"<x> <y> <z>"`，单次直移最多 10 blocks
- `goto`：`"<x> <y> <z>|aim [stopDistance]"`
- `fly`：`"<x> <y> <z>|aim"`
- `follow`：`"<player> [distance]"`
- `follow_entity`：`"<entityId> [distance]"`
- `lookat` / `look_at`：`"<x> <y> <z>|aim"`
- `attack`：`"[range]"`
- `attackid` / `attack_entity`：`"<entityId>"`
- `interact` / `interact_entity`：`"<entityId>"`
- `dig`：`"<start|stop|abort> <x> <y> <z>|aim [face]"`
- `useblock` / `use_block`：`"<x> <y> <z>|aim [face]"`
- `clickcontainer`：`"<slot> [button] [mode]"`
- `quick_move`：`"<slot>"`
- `move_slot`：`"<source> <target>"`
- `swap_with_hotbar`：`"<slot> <hotbarSlot>"`
- `move_to_hotbar`：`"<sourceSlot> <hotbarSlot>"`
- `item_to_hotbar`：`"<itemId> <hotbarSlot>"`
- `equip_armor`：`"<sourceSlot|itemId|minecraft:item> [helmet|chestplate|leggings|boots]"`
- `drop_window_slot`：`"<slot> [all]"`
- `set_speed`：`"<value>"`
- `allowfly` / `physics` / `debug` / `show_logs`：`"<on|off>"`
- `antiafk`：`"<on|off>"`
- `collect`：`"[radius]"`
- `pve`、`cpvp`、`dashca`：各模式的 option 字符串
- `auto`：`"save <name> <step>; ..."`、`"run <name> [times]"`、
  `"stop"`、`"list"`、`"show <name>"`、`"delete <name>"`
- `command`：`"<server command>"`，由 child 发送 Minecraft command
- `botchat` / `say`：`"<message>"`

常用无参数 kind：

- `help`、`use`、`use_once`、`throw_item`、`start_use`、`releaseuse`
- `drop`、`dropone`、`offhand`、`swing`、`respawn`
- `request_inventory`、`inventory`、`inventory_items`、`window`
- `players`、`info`、`status`
- `unfollow`、`stop`、`pve_stop`、`cpvp_stop`、`dashca_stop`
- `closecontainer`

HTTP child command 不允许 `logout`、`switch` 和 function 系列。结构建造必须使用
专用 structure 路径。

### 5.4 获取并清空 replies

```http
GET /api/child/replies?limit=50
```

- `limit` 默认 50，实际最多 200。
- 此接口会从队列中取走 reply；重复读取不会再次返回同一条。

返回：

```json
{
  "ok": true,
  "data": {
    "replies": [
      {
        "kind": "slot",
        "message": "3",
        "text": "childBotName: Selected hotbar slot 3."
      }
    ]
  }
}
```

### 5.5 实体快照

```http
POST /api/child/entities
```

请求：

```json
{
  "include_dead": false,
  "max_distance": 64.0,
  "limit": 100
}
```

- `include_dead: boolean`：默认 `false`。
- `max_distance: number | null`：默认不限制。
- `limit: integer`：默认 100，限制为 1 到 500。

`data.result`：

```json
{
  "position": [0.0, 64.0, 0.0],
  "count": 2,
  "truncated": false,
  "entities": [
    {
      "entity_id": 42,
      "uuid": "uuid-or-null",
      "entity_type": 148,
      "type_name": "minecraft:player",
      "type_kind": "player",
      "category": "player",
      "name": "Steve",
      "position": [4.0, 64.0, 3.0],
      "distance": 5.0,
      "dead": false,
      "is_player": true,
      "is_crystal": false,
      "last_update": 1786284000.0
    }
  ]
}
```

### 5.6 完整结构化状态快照

```http
POST /api/child/snapshot
```

请求：

```json
{
  "entity_limit": 100,
  "chunk_limit": 256,
  "inventory_limit": 256
}
```

- `entity_limit`：1 到 500。
- `chunk_limit`：1 到 1024。
- `inventory_limit`：1 到 1024。

`data.result` 的顶层结构：

```json
{
  "protocol": {
    "minecraft_version": "1.21.11",
    "state": "play"
  },
  "player": {
    "username": "childBotName",
    "uuid": "uuid-or-null",
    "entity_id": 42,
    "position": [0.0, 64.0, 0.0],
    "server_position": [0.0, 64.0, 0.0],
    "rotation": {
      "yaw": 90.0,
      "pitch": 0.0
    },
    "on_ground": true,
    "horizontal_collision": false,
    "health": 20.0,
    "food": 20,
    "food_saturation": 5.0,
    "selected_hotbar_slot": 0
  },
  "inventory": {
    "current_window_id": null,
    "current_window_state_id": 0,
    "selected_hotbar_slot": 0,
    "known_slot_count": 46,
    "returned_slot_count": 46,
    "truncated": false,
    "parse_notes": {},
    "slots": [
      {
        "window_id": 0,
        "slot": 36,
        "empty": false,
        "item_id": 1,
        "item_name": "minecraft:stone",
        "display_name": "Stone",
        "count": 64,
        "added_components": 0,
        "removed_components": 0,
        "component_types": [],
        "parse_note": null
      }
    ]
  },
  "players": {
    "online_count": 1,
    "online": [
      {
        "uuid": "uuid",
        "name": "Steve"
      }
    ]
  },
  "entities": {
    "position": [0.0, 64.0, 0.0],
    "count": 0,
    "truncated": false,
    "entities": []
  },
  "world": {
    "loaded_chunk_count": 49,
    "returned_chunk_count": 49,
    "truncated": false,
    "loaded_chunks": [
      {
        "chunk_x": 0,
        "chunk_z": 0
      }
    ],
    "blocks_endpoint": "/api/child/map_chunk"
  }
}
```

快照不包含 raw packet history、raw item bytes 或所有区块的完整 block list。
`position` 可能包含 client 预测移动；`server_position` 是最近一次服务端同步位置。
需要具体区块方块时调用 map chunk。

### 5.7 区块与方块快照

```http
POST /api/child/map_chunk
```

请求可以直接使用 chunk 坐标：

```json
{
  "chunk_x": 0,
  "chunk_z": 0,
  "include_blocks": true,
  "include_air": false,
  "max_blocks": 4096
}
```

也可以传 block 坐标，服务端会除以 16 计算 chunk：

```json
{
  "x": 10,
  "z": -20
}
```

- `include_blocks` 默认 `false`。
- `include_air` 默认 `false`。
- `max_blocks` 默认 4096，限制为 0 到 16384。

未加载的 chunk：

```json
{
  "chunk": {
    "x": 0,
    "z": 0
  },
  "loaded": false,
  "loaded_chunks": 49,
  "sections": [],
  "block_entities": []
}
```

已加载的 `data.result` 还包含：

- `section_count`
- `sections[].section_y`、`y_min`、`non_air_block_count`
- `sections[].palette[].state_id`、`name`、`count`
- `block_entities[].x/y/z`、`block_entity_type`、`snbt`
- `blocks[].x/y/z`、`state_id`、`name`
- `blocks_truncated`
- `raw_remainder_bytes`、`raw_tail_bytes`、`raw_light_data_bytes`

### 5.8 结构化领域 action

以下路径均使用严格格式；未知顶层字段、未知 action、未知参数、错误类型和
越界值返回 `400 invalid_action`：

```json
{
  "action": "goto",
  "params": {"x": 10, "y": 64, "z": -2, "stop_distance": 0.45}
}
```

- `POST /api/child/movement`
  - `goto`: `x/y/z`，可选 `stop_distance` 0–64
  - `fly`、`move`、`look_at`: `x/y/z`
  - `follow`: `player`，可选 `stop_distance`
  - `follow_entity`: `entity_id`，可选 `stop_distance`
  - `stop`、`unfollow`: 无参数
  - `speed`: `value` 0.03–0.34
  - `physics`、`allow_fly`: 可选 `enabled` boolean
- `POST /api/child/combat`
  - `attack`: 可选 `max_range` 0.1–64
  - `attack_entity`、`interact`: `entity_id`
  - `dig`: `operation` (`start|stop|abort`)、整数 `x/y/z`、可选 `face` 0–5
  - `use_block`: 整数 `x/y/z`、可选 `face`
  - `pve`、`cpvp`: 可选 `ignore` string array、`aggressive`
  - `dashca`: 可选 `ignore`、`target`、`speed`、`target_range`、
    `place_range`、`max_self_damage`、`min_damage`、`scramble`
  - `stop`、`stop_pve`、`stop_cpvp`、`stop_dashca`: 无参数
- `POST /api/child/inventory`
  - `slot`: `slot` 0–8
  - `use`: 可选 `mode`
    (`default|once|start|release|for|hold|charge`)；`for|hold` 可带
    `seconds` 0–30，`charge` 可带 `ticks` 0–600
  - `drop`: 可选 `entire_stack`
  - `equip`: `source`（slot 或 item id），可选 `armor`
    (`helmet|chestplate|leggings|boots`)
  - `offhand`、`items`、`status`、`players`、`inventory`、`window`、
    `respawn`、`swing`: 无参数
- `POST /api/child/container`
  - `click`: `slot`，可选 `button` 0–2、`mode` 0–6
  - `quick_move`: `slot`
  - `move`: `source_slot`、`target_slot`
  - `swap`: `slot`、`hotbar_slot` 0–8
  - `drop`: `slot`，可选 `entire_stack`
  - `close`: 无参数
- `POST /api/child/automation`
  - `save`: `name`、`source`
  - `run`: `name`，可选 `repeat` 1–25
  - `show`、`delete`: `name`
  - `stop`、`list`: 无参数

这些路径只负责校验并格式化为现有安全 child command 队列；allowlist、
计费、异步 replies 和游戏执行逻辑与 `/api/child/command` 相同。

## 6. HTTP Root API

Owner-bound user token 和 admin token 可用。Ownerless token 返回
`ownerless_token_scope`。

### 6.1 Root chat

```http
POST /api/root/chat
```

请求：

```json
{
  "message": "hello"
}
```

将消息加入 root bot chat/AI 队列。User token 默认消耗 1 aircoin；admin 不计费。

### 6.2 Root tell

```http
POST /api/root/tell
```

请求：

```json
{
  "target": "Steve",
  "message": "hello"
}
```

将私聊加入 root bot 队列。User token 默认消耗 1 aircoin；admin 不计费。

## 7. HTTP Structure API

Structure CRUD 和 build 都按 token hash 隔离。Ownerless token 可以使用。

### 7.1 上传 structure

```http
POST /api/structures/upload
```

请求：

```json
{
  "name": "minecraft:test_house",
  "encoding": "gzip+base64",
  "sha256": "optional-compressed-payload-sha256",
  "data": "base64-of-gzip-structure-json"
}
```

- `name`：必填，规范化 structure resource name。
- `encoding`：可选，当前只支持 `gzip+base64`。
- `sha256`：可选，若提供则校验压缩 payload。
- `data`：必填。

`data` 解码后必须是 gzip 压缩的 UTF-8 `botc.structure.v1` JSON manifest，
其中包含 `name`、`size`、`palette`、`blocks`、`entities` 等字段。完整结构转换和
生存建造约束见主 README 的 “Survival structure loading” 章节。

返回：

```json
{
  "ok": true,
  "data": {
    "name": "minecraft:test_house",
    "sha256": "hex",
    "compressed_bytes": 123,
    "uncompressed_bytes": 456,
    "block_count": 20,
    "entity_count": 0,
    "updated_at": 1786284000.0
  }
}
```

### 7.2 列出当前 token 的 structures

```http
GET /api/structures
```

返回：

```json
{
  "ok": true,
  "data": {
    "structures": [
      {
        "name": "minecraft:test_house",
        "sha256": "hex",
        "compressed_bytes": 123,
        "uncompressed_bytes": 456,
        "block_count": 20,
        "entity_count": 0,
        "updated_at": 1786284000.0
      }
    ]
  }
}
```

### 7.3 删除 structure

```http
DELETE /api/structures/minecraft%3Atest_house
```

路径中的 structure name 应 URL encode。

返回：

```json
{
  "ok": true,
  "data": {
    "deleted": "minecraft:test_house"
  }
}
```

### 7.4 开始或恢复建造

```http
POST /api/child/structure/load
```

请求：

```json
{
  "name": "minecraft:test_house",
  "fresh": false,
  "helpers": [
    "minecraft:dirt",
    "minecraft:cobblestone"
  ],
  "speed": 0.2
}
```

- `name: string`：必填，必须属于当前 token。
- `fresh: boolean`：默认 `false`；为 `true` 时忽略旧 checkpoint。
- `helpers: string[] | string | null`：可传 item name 数组或逗号分隔字符串。
- `speed: number | null`：允许范围 0.03 到 0.34。

允许的 helper items：

- `minecraft:dirt`
- `minecraft:cobblestone`
- `minecraft:netherrack`
- `minecraft:stone`
- `minecraft:cobbled_deepslate`

返回仅表示已入队。实际开始、恢复或失败结果通过 child replies 获取。

### 7.5 查询建造状态

```http
POST /api/child/structure/status
```

请求：

```json
{}
```

该请求会把 status action 加入 child 队列；结果通过 child replies 获取。

### 7.6 停止建造

```http
POST /api/child/structure/stop
```

请求：

```json
{}
```

停止请求会保留 checkpoint。执行结果通过 child replies 获取。

## 8. MCP 启动格式

### 8.1 创建 unlimited token

`create-token` 是命令行辅助命令，不是 MCP tool：

```sh
python scripts/botc_mcp.py create-token \
  --base-url http://127.0.0.1:38473 \
  --admin-token 'admin-token' \
  --owner 'OptionalOwner' \
  --username 'childBotName' \
  --password 'server-login-password' \
  --token 'optional-stable-token'
```

省略 `--owner` 创建 ownerless unlimited token。省略 `--token` 自动生成 token。
该辅助命令始终创建 unlimited token；普通 token 请调用 HTTP admin API。

支持的环境变量：

- `BOTC_HTTP_URL`
- `BOTC_ADMIN_TOKEN`
- `BOTC_OWNER`
- `BOTC_USERNAME`
- `BOTC_PASSWORD`
- `BOTC_TOKEN`

### 8.2 从 botc.json5 启动

```json5
{
  mcp: {
    base_url: "http://127.0.0.1:38473",
    token: "", // 仅 stdio 或 fixed 模式使用
    timeout: 30,
    transport: "streamable-http",
    authorization_mode: "client-token",
    host: "127.0.0.1",
    port: 8766,
    resource_server_url: "http://127.0.0.1:8766/mcp",
    issuer_url: "https://your-oauth-issuer.example/",
    expose_admin_tools: false,
    allowed_hosts: [
      "127.0.0.1:*",
      "localhost:*",
      "[::1]:*",
      "mcp.example.com",
      "mcp.example.com:*",
    ],
    allowed_origins: [
      "http://127.0.0.1:*",
      "https://mcp.example.com",
    ],
  },
}
```

启动：

```sh
python scripts/botc_mcp.py serve --config botc.json5
```

`allowed_hosts` 是 HTTP `Host` header，不带 scheme 或 `/mcp`。反向代理域名通常
同时加入裸域名和 `domain:*`。`allowed_origins` 主要用于会发送 `Origin` header
的浏览器客户端。显式命令行参数和 `BOTC_HTTP_URL`/`BOTC_TOKEN` 环境变量可覆盖
配置中的对应值。

### 8.3 stdio

```sh
BOTC_HTTP_URL='http://127.0.0.1:38473' \
BOTC_TOKEN='user-token' \
python scripts/botc_mcp.py serve --transport stdio
```

stdout 专用于 MCP protocol，不要把普通日志写到 stdout。
stdio 没有 HTTP Authorization context，因此固定使用 `mcp.token`、`--token`
或 `BOTC_TOKEN`；不能选择 `client-token`。

### 8.4 Streamable HTTP

```sh
python scripts/botc_mcp.py serve \
  --transport streamable-http \
  --authorization-mode client-token \
  --resource-server-url http://127.0.0.1:8766/mcp \
  --issuer-url https://your-oauth-issuer.example/ \
  --host 127.0.0.1 \
  --port 8766
```

MCP endpoint：

```text
http://127.0.0.1:8766/mcp
```

客户端每个 MCP HTTP 请求都必须带
`Authorization: Bearer <BotC-user-or-admin-token>`。verifier 对每个请求调用
BotC `/api/status`，不缓存结果；撤销和过期立即生效。每个 tool call 使用当前
request 的 raw token 创建独立 HTTP client，多个并发 MCP 客户端不会串用身份。
缺失、无效或过期 bearer 返回 MCP 401；BotC 上游网络和 5xx 错误不会伪装为
无效 token。

`issuer_url` 是 MCP SDK 生成 protected-resource metadata 所需的部署配置。
BotC 只 introspect 自己的 bearer token，不提供 OAuth discovery、
authorization-code flow 或 token issuance；必须填部署者实际使用的 issuer。

旧的单 token 兼容模式：

```sh
BOTC_TOKEN='user-token' python scripts/botc_mcp.py serve \
  --transport streamable-http --authorization-mode fixed
```

Cursor 的 Streamable HTTP 配置需要将临时或永久 BotC token 放入请求 header：

```json
{
  "mcpServers": {
    "botc": {
      "url": "http://127.0.0.1:8766/mcp",
      "headers": {"Authorization": "Bearer ${env:BOTC_TOKEN}"}
    }
  }
}
```

## 9. MCP 通用返回格式

MCP bridge 会移除 HTTP 最外层的 `{"ok": true, "data": ...}`，因此 MCP tool
直接返回 HTTP 的 `data` 对象。

例如 `start_child` 返回：

```json
{
  "aircoins": {
    "spent": 1,
    "balance": 99,
    "unlimited": false
  },
  "result": {
    "name": "childBotName",
    "running": true
  }
}
```

HTTP 4xx/5xx 或 `ok != true` 会变成 MCP tool error，错误文字包括 HTTP method、
path、status、BotC error code 和 message。

## 10. MCP 工具格式

以下参数 object 是 MCP `tools/call` 的 `arguments`。

### 10.1 `bot_status`

参数：

```json
{}
```

映射：`GET /api/status`

返回 root、token、balance、ownerless/unlimited 和绑定 child 状态。Admin token
不能用于 MCP child tools。

### 10.2 `start_child`

参数：

```json
{}
```

映射：`POST /api/child/start`

返回 billed response。启动使用 token 绑定的 username/password/owner。

### 10.3 `stop_child`

参数：

```json
{}
```

映射：`POST /api/child/stop`

返回 billed response 和停止后的状态。

### 10.4 `child_command`

参数：

```json
{
  "kind": "goto",
  "message": "10 64 -5 1.5"
}
```

参数定义：

- `kind: string`：必填。
- `message: string`：可选，默认 `""`。

映射：`POST /api/child/command`

返回“已入队”；执行结果用 `child_replies` 获取。支持的 kind 和 message 格式见
HTTP child command 章节。

### 10.5 `child_replies`

参数：

```json
{
  "limit": 50
}
```

- `limit: integer`：可选，默认 50；MCP 侧限制为 1 到 200。

映射：`GET /api/child/replies?limit=...`

该工具会 drain reply 队列。

### 10.6 `child_entities`

参数：

```json
{
  "include_dead": false,
  "max_distance": 64.0,
  "limit": 100
}
```

- `include_dead: boolean`：默认 `false`。
- `max_distance: number | null`：默认 `null`。
- `limit: integer`：默认 100。

映射：`POST /api/child/entities`

返回 billed response，实体字段见 HTTP entities 章节。

### 10.7 `child_snapshot`

参数：

```json
{
  "entity_limit": 100,
  "chunk_limit": 256,
  "inventory_limit": 256
}
```

三个参数都可选。映射：`POST /api/child/snapshot`

返回 billed response，结构见 HTTP snapshot 章节。

### 10.8 `child_map_chunk`

参数：

```json
{
  "chunk_x": 0,
  "chunk_z": 0,
  "include_blocks": false,
  "include_air": false,
  "max_blocks": 4096
}
```

- `chunk_x: integer`：必填。
- `chunk_z: integer`：必填。
- 其余参数可选。

映射：`POST /api/child/map_chunk`

MCP 工具只接受 chunk 坐标；HTTP API 额外接受 block `x/z`。

### 10.9 `root_chat`

参数：

```json
{
  "message": "hello"
}
```

映射：`POST /api/root/chat`

Ownerless token 调用时返回 tool error：`ownerless_token_scope`。

### 10.10 `root_tell`

参数：

```json
{
  "target": "Steve",
  "message": "hello"
}
```

映射：`POST /api/root/tell`

Ownerless token 调用时返回 tool error。

### 10.11 `list_structures`

参数：

```json
{}
```

映射：`GET /api/structures`

只返回当前 token 上传的 structures。

### 10.12 `load_structure`

参数：

```json
{
  "name": "minecraft:test_house",
  "fresh": false,
  "helpers": [
    "minecraft:dirt"
  ],
  "speed": 0.2
}
```

- `name: string`：必填。
- `fresh: boolean`：可选，默认 `false`。
- `helpers: string[] | null`：可选。
- `speed: number | null`：可选，0.03 到 0.34。

映射：`POST /api/child/structure/load`

返回已入队结果；实际结果通过 `child_replies` 获取。

### 10.13 `structure_status`

参数：

```json
{}
```

映射：`POST /api/child/structure/status`

返回已入队结果；status 文本通过 `child_replies` 获取。

### 10.14 `stop_structure`

参数：

```json
{}
```

映射：`POST /api/child/structure/stop`

返回已入队结果；停止结果通过 `child_replies` 获取。

### 10.15 领域工具

以下五个工具的参数结构相同：

```json
{
  "action": "goto",
  "params": {"x": 10, "y": 64, "z": -5}
}
```

- `child_movement` → `POST /api/child/movement`
- `child_combat` → `POST /api/child/combat`
- `child_inventory` → `POST /api/child/inventory`
- `child_container` → `POST /api/child/container`
- `child_automation` → `POST /api/child/automation`

`action` 必填，`params` 可选并默认 `{}`。可用 action 和字段完整列表见
HTTP 5.8。返回原有 billed queued response。

### 10.16 `upload_structure`

```json
{
  "name": "minecraft:test_house",
  "data": "<gzip+base64>",
  "sha256": "<optional-compressed-sha256>"
}
```

映射：`POST /api/structures/upload`，encoding 固定为 `gzip+base64`。

### 10.17 `delete_structure`

```json
{"name": "minecraft:test_house"}
```

映射：`DELETE /api/structures/<url-encoded-name>`。

### 10.18 `create_temp_token`

```json
{"ttl_seconds": 600}
```

`ttl_seconds` 可选，默认 600，范围 60–86400。映射：
`POST /api/tokens/temp`，原始临时 token 仅本次返回。

### 10.19 opt-in admin 工具

仅当 `mcp.expose_admin_tools: true` 或使用 `--expose-admin-tools` 时注册。
每个 handler 都再次要求当前 MCP bearer 具有 `botc:admin` scope；fixed/stdio
模式则通过 `/api/status` 再次确认固定 token 是 admin。

- `admin_token_create(username, owner="", password="", unlimited=false, token=null)`
- `admin_token_list(limit=100)`
- `admin_token_get(token_hash)`
- `admin_token_update(token, username, owner="", password="", unlimited=false)`
- `admin_token_revoke(token_hash)`
- `admin_grant(token, amount, note="")`
- `admin_ledger(limit=100)`

它们依次映射到 HTTP admin token CRUD、grant 和 ledger 路径。默认不暴露，
避免普通 MCP 客户端看到管理面。

## 11. 推荐调用顺序

控制 child：

1. `GET /api/status` 或 MCP `bot_status`
2. `POST /api/child/start` 或 MCP `start_child`
3. 等待 `child.ready == true`
4. 发送 child command
5. 轮询并 drain child replies
6. 使用 snapshot/entities/map chunk 读取结构化状态
7. 不再使用时停止 child

建造 structure：

1. 通过 HTTP 上传 structure
2. 启动 child 并等待 ready
3. 调用 structure load
4. 从 child replies 读取启动结果
5. 使用 structure status + child replies 查询进度
6. 完成或调用 structure stop

MCP 同时提供 structure upload/list/delete/load/status/stop；大文件 upload
需要客户端能够发送完整 gzip+base64 参数。
