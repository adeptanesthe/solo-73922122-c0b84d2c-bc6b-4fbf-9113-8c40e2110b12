# 旧 NFT 离线兑换页（Flask + SQLite + Docker Compose）

旧 NFT 可兑换一枚升级版。持有人希望尽量留住自己看重的旧件，因此系统按
**总保留分最低**给出销毁清单。全部页面与接口均为本地资源，无任何外网依赖。

> **大编号修复（本次交付）**：SQLite 的 `token_id` 是 64 位整数，演示账本里有
> `9007199254740992 / 9007199254740993` 这类超过 JavaScript 安全整数范围
> （`Number.MAX_SAFE_INTEGER = 9007199254740991`）的相邻编号。旧页面用
> `res.json()` / `Number(input.value)` 处理编号，会把 `...993` 吞成 `...992`、
> 把 `...995` 舍入成 `...996`：相邻两件显示成同一个号，照填转让单还会转错件，
> 使本应作废的兑换继续销毁旧件。
>
> 修复方式（**API 的 JSON 数字字段与调用方式完全不变**，`token_id` 在线上仍是
> JSON 数字）：
> - 新增零依赖脚本 `app/static/json-bigint.js`：先取响应原文，用带数字字面量
>   识别的安全解析器把超出安全范围的整数**原样保留为字符串**，安全范围内的整数
>   仍是 `Number`；两个页面的 `api()` 都改走该解析。
> - 所有编号展示统一经 `NFTJson.idText/joinIds`，持仓表、销毁清单、转让结果、
>   作废清单、铸造回执中的编号都与 SQLite 账本逐位一致。
> - 转让页编号输入由 `type="number"` 改为纯文本（`inputmode="numeric"`），
>   提交时用 `NFTJson.encodeTokenId` 校验（纯数字、≤ int64 上限），并把**编号原文
>   直接拼进 JSON 数字字面量**，全程不经过 JS `Number`。
> - 服务端对 `/api/transfer` 的 `token_id` 增加 int64 范围校验，越界返回
>   `400 TOKEN_ID_OUT_OF_RANGE`（原先会变成 SQLite 溢出 500）。Python 与
>   SQLite 原生承载 64 位整数，服务端业务逻辑无需改动。

## 业务规则与实现对照

| 需求 | 实现 |
| --- | --- |
| 两个内置合成地址、一份固定配方 | `app/recipe.py` 常量：`SYNTH-ADDR-A/B`；配方 4 槽（≤6），其中 FIRE 同时符合槽 2、槽 3 |
| 每枚旧件有唯一编号、系列、整数保留分 | `tokens` 表：`token_id` 自增主键（旧件/升级版共用编号空间，天然不撞号；支持 64 位大编号） |
| 每槽一枚、编号各异，同一系列可符合多槽 | `app/solver.py` 位掩码 DP，按槽推进，掩码保证一枚旧件不进两个槽 |
| 至多取本地址 20 枚旧件 | 试算只对编号最小的 20 枚持仓取样（`MAX_CANDIDATES`），单测 `test_candidate_cap_20` 覆盖 |
| 总保留分最低，凑不齐提示无解 | DP 求最小总分，同分按小编号决胜；无解返回 `status=NO_SOLUTION`，不生成订单 |
| 试算期间另一页仍能转让 | `/transfer` 页面 + `POST /api/transfer`，不读取也不锁定订单 |
| 清单内旧件取样后转出过即作废，转回也算 | `tokens.version` 每次转让自增；试算快照版本，确认时版本/归属/销毁状态任一不符即 `STALE`，订单置 `FAILED` |
| 清单外转手不影响原单 | 确认只校验清单内编号；经典实测中 8 号（WIND）转出后原单照常确认；大编号演示中 `9007199254740996`（WIND，清单外相邻件）转出后原单照常确认 |
| 确认只销毁清单旧件，同时铸一枚升级版并显示新编号 | 单事务内逐条 `burned=1` + 插入一枚 `UPGRADED`，响应返回 `new_token_id`（大编号账本下为 `9007199254740997`） |
| 失败时账面照旧 | `BEGIN IMMEDIATE` 事务包裹全部写操作，异常即 `rollback`；触发器强制铸造失败的实测验证零痕迹 |
| 重送已办单返回原结果 | DONE 订单直接返回存档 `result`（`replayed=true`），不再次销毁/铸造；大编号重放仍返回原铸造编号 |
| 大编号显示/提交与账本一致 | 客户端安全解析 + 原文提交（见上方修复说明）；`tests/test_json_safe.js`、`tests/test_big_ids.py`、`tests/http_smoke_big_ids.py` 覆盖 |
| 账本存 SQLite、Docker Compose 启动 | `docker-compose.yml` + 命名卷持久化 `/data`；已有账本不迁移结构、可继续使用 |

## 用 Docker Compose 启动

```bash
docker compose up --build
```

启动后有两个服务（同一镜像、两份独立命名卷账本）：

| 地址 | 服务 | 账本 | 用途 |
| --- | --- | --- | --- |
| http://localhost:8000/ | `nft-exchange` | 卷 `nft-ledger` → `/data/nft_ledger.db` | 经典合成账本：A 址 10 枚（编号 1–10）、B 址 5 枚（11–15，缺 EARTH，可看“无解”） |
| http://localhost:8001/ | `nft-exchange-bigid` | 卷 `nft-ledger-bigid` → `/data/nft_ledger_bigid.db`，`NFT_SEED_BIG_IDS=1` | **相邻大编号演示账本**：额外地址 `SYNTH-ADDR-BIG` 持有 `9007199254740992..9007199254740996` 五枚连续相邻旧件 |

两个页面在各自端口下都可访问：`/` 兑换页、`/transfer` 转让页。

### 大编号演示脚本（在 8001 服务上）

1. 打开 http://localhost:8001/ ，地址下拉选择 **SYNTH-ADDR-BIG**：
   持仓表应显示五个**互不相同**的完整编号
   `9007199254740992 / ...993 / ...994 / ...995 / ...996`
   （修复前 `...992` 与 `...993` 会显示成同一个数）。
2. 点“试算”：销毁清单为前四枚 `[...992, ...993, ...994, ...995]`
   （EARTH/FIRE/FIRE/WATER，总保留分 50），`...996` 是清单外的 WIND。
3. 打开 http://localhost:8001/transfer ，选 SYNTH-ADDR-BIG，在编号框
   **原样输入 `9007199254740993`**、转入地址 `EXTERNAL-1`，点转让：
   回执编号必须是 `9007199254740993`（修复前会转成 `...992` 号件）。
   再把它转回 `SYNTH-ADDR-BIG`（版本号变为 2）。
4. 回到兑换页确认原单 → 收到 `409 STALE`，作废清单显示 `[9007199254740993]`；
   SQLite 中无销毁、无铸造，订单落 `FAILED`。
5. 重新试算得到新单；在转让页把**清单外相邻件 `9007199254740996`** 转给
   `EXTERNAL-1`，回到兑换页确认 → 成功销毁四枚大编号旧件，铸造回执新编号
   **`9007199254740997`**。
6. 再次点“确认兑换”重送已办单 → 显示“已办单·原结果”，铸造编号仍是
   `9007199254740997`，不重复销毁/铸造。

重置账本：`docker compose down -v` 会删除本项目两个命名卷（卷实际名为
`<项目目录>_nft-ledger` 与 `<项目目录>_nft-ledger-bigid`），重新启动即重新播种；
若只想重置其中一个，可先 `docker compose down`，再 `docker volume rm <卷名>`
（用 `docker volume ls` 查看确切名称）。

## 不用容器的本地运行方式

```bash
pip install -r requirements.txt
# 经典账本（端口 8000）
NFT_DB_PATH=data/local.db python -m gunicorn \
  --bind 127.0.0.1:8000 --workers 1 --threads 8 app:app
# 相邻大编号演示账本（端口 8001）
NFT_DB_PATH=data/bigid.db NFT_SEED_BIG_IDS=1 python -m gunicorn \
  --bind 127.0.0.1:8001 --workers 1 --threads 8 app:app
```

`NFT_SEED_BIG_IDS=1`（或 `true/yes/on`）只在**全新空账本首次播种**时追加
`SYNTH-ADDR-BIG` 五枚大编号；已有 SQLite 账本（无论是否开过该开关）原样打开、
继续使用，不会被补播或改写。

## HTTP 接口摘要

| 方法/路径 | 说明 |
| --- | --- |
| `GET /api/config` | 内置地址（开启大编号演示时含 `SYNTH-ADDR-BIG`）、固定配方、槽位/取样上限 |
| `GET /api/tokens?address=...` | 某地址当前未销毁旧件（含版本号）；`token_id` 为 JSON 数字，大编号逐位精确 |
| `POST /api/trial` `{address}` | 试算，返回销毁清单与 `order_id`；无解返回 `NO_SOLUTION` |
| `POST /api/confirm` `{order_id}` | 校验未变动后同事务销毁+铸造；变动返回 409 `STALE`（`stale_token_ids` 为精确编号数组）；重放已办单返回 `replayed=true` 与原结果 |
| `POST /api/transfer` `{token_id,to_address}` | 转让，版本号自增；`token_id` 必须是 JSON 整数且在 int64 范围内；已销毁 409、转给本人 400、越界 400 `TOKEN_ID_OUT_OF_RANGE` |

接口的 JSON 字段名、数字类型与调用方式均与修复前一致；大整数精度由客户端
安全解析保证，服务端始终以 Python int / SQLite INTEGER 无损处理。

## 测试

```bash
python tests/test_solver.py        # 求解器单测（最优解、无解、平手、20 上限、6 槽、大编号）
python tests/test_e2e.py           # 端到端（作废、原子回滚、幂等、边界、并发）
python tests/test_big_ids.py       # 大编号端到端（原始 JSON 线格式、STALE、清单外相邻件、重放、旧账本复用）
node tests/test_json_safe.js       # 前端大整数安全解析/提交逻辑测试（需 Node）
python tests/http_smoke.py         # 经典账本真实 HTTP 实测，SMOKE_BASE 可改地址（默认 8000）
python tests/http_smoke_big_ids.py # 大编号演示服务真实 HTTP 实测（默认 SMOKE_BIG_BASE=http://127.0.0.1:8001）
```

## 目录结构

```
app/
  __init__.py        Flask 路由与事务逻辑（试算/确认/转让/查询）
  recipe.py          内置地址、固定配方、经典种子 + 相邻大编号演示种子
  solver.py          最低保留分 DP 求解器
  db.py              SQLite 连接、建表、播种、兼容迁移
  templates/         exchange.html（兑换页）、transfer.html（转让页）
  static/
    style.css        本地样式
    json-bigint.js   大整数安全 JSON 解析与编号提交工具（零依赖）
tests/
  test_solver.py       求解器单测
  test_e2e.py          Flask 测试客户端端到端
  test_big_ids.py      相邻大编号端到端
  test_json_safe.js    前端安全解析器 Node 测试
  http_smoke.py        经典服务 HTTP 实测
  http_smoke_big_ids.py 大编号服务 HTTP 实测
Dockerfile / docker-compose.yml / requirements.txt
```
