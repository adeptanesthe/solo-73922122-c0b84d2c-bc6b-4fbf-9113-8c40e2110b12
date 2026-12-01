# -*- coding: utf-8 -*-
"""相邻大编号演示账本的真实 HTTP 实测（urllib，无第三方依赖）。

目标服务：docker compose 中的 nft-exchange-bigid（宿主机 8001 -> 容器 8000，
NFT_SEED_BIG_IDS=1），也可用 SMOKE_BIG_BASE 覆盖。

全程同时核对“响应原始文本”里的数字字面量与 json 解析后的 Python 整数，
确保页面所用的安全解析方案拿到的编号与 SQLite 账本逐位一致。

流程：
  持仓大编号精确 -> 试算清单 [..992,..993,..994,..995]
  -> 清单内 ..993 转出再转回 -> 确认 STALE（作废提示精确）
  -> 重算 -> 清单外相邻 ..996 转出 -> 确认成功（铸造回执 ..997）
  -> 重放已办单返回同一原铸造编号 -> 两个页面 200。
"""

import json
import os
import re
import urllib.request

BASE = os.environ.get("SMOKE_BIG_BASE", "http://127.0.0.1:8001")
ADDR = "SYNTH-ADDR-BIG"

B1, B2, B3, B4, B5 = (
    9007199254740992, 9007199254740993, 9007199254740994,
    9007199254740995, 9007199254740996,
)
NEW_ID = B5 + 1


def http_raw(method, path, body_text=None, content_type="application/json"):
    data = body_text.encode() if body_text is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": content_type})
    try:
        with urllib.request.urlopen(req) as resp:
            text = resp.read().decode()
            return resp.status, text
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def http(method, path, body=None):
    return http_raw(method, path, None if body is None else json.dumps(body))


def show(title, code, text):
    print("\n=== %s -> HTTP %s ===" % (title, code))
    try:
        print(json.dumps(json.loads(text), ensure_ascii=False, indent=2))
    except json.JSONDecodeError:
        print(text)


def has_literal(text, value):
    return re.search(r"(?<![0-9])%d(?![0-9])" % value, text) is not None


# 0. 配置里有 BIG 地址
code, text = http("GET", "/api/config")
cfg = json.loads(text)
assert code == 200 and ADDR in cfg["synth_addresses"], cfg
print("配置地址:", cfg["synth_addresses"])

# 1. 持仓：5 枚相邻大编号，原始线格式精确
code, text = http("GET", "/api/tokens?address=" + ADDR)
show("① BIG 地址持仓（相邻大编号）", code, text)
assert code == 200
holdings = json.loads(text)["tokens"]
ids = [t["token_id"] for t in holdings]
assert ids == [B1, B2, B3, B4, B5], ids
for bid in (B1, B2, B3, B4, B5):
    assert has_literal(text, bid), "响应原文缺少精确编号 %d" % bid
assert B1 != B2  # Python 侧当然不同；关键是线上 JSON 文本也逐位不同

# 2. 试算
code, text = http("POST", "/api/trial", {"address": ADDR})
show("② 大编号试算清单", code, text)
trial = json.loads(text)
assert code == 200 and trial["status"] == "PENDING"
oid1 = trial["order_id"]
listed = [c["token_id"] for c in trial["burn_candidates"]]
assert listed == [B1, B2, B3, B4], listed
assert trial["total_retain_score"] == 50
assert has_literal(text, B2)

# 3. 清单内 ..993 按原文数字体转出，再转回
code, text = http_raw("POST", "/api/transfer",
                      '{"token_id":%d,"to_address":"EXTERNAL-1"}' % B2)
show("③ 清单内 ..993 转出（原始数字字面量）", code, text)
assert code == 200 and json.loads(text)["token"]["token_id"] == B2
assert has_literal(text, B2)
code, text = http("POST", "/api/transfer",
                  {"token_id": B2, "to_address": ADDR})
show("④ ..993 再转回 BIG", code, text)
tr = json.loads(text)
assert code == 200 and tr["token"]["version"] == 2 and tr["token"]["owner"] == ADDR

# 4. 原单 STALE
code, text = http("POST", "/api/confirm", {"order_id": oid1})
show("⑤ 确认原单 -> STALE", code, text)
stale = json.loads(text)
assert code == 409 and stale["error"] == "STALE"
assert stale["stale_token_ids"] == [B2], stale
assert re.search(r'"stale_token_ids"\s*:\s*\[\s*9007199254740993\s*\]', text), text

# 5. 重算
code, text = http("POST", "/api/trial", {"address": ADDR})
show("⑥ 作废后重新试算", code, text)
trial2 = json.loads(text)
assert code == 200 and trial2["status"] == "PENDING" and trial2["order_id"] != oid1
oid2 = trial2["order_id"]
assert [c["token_id"] for c in trial2["burn_candidates"]] == [B1, B2, B3, B4]

# 6. 清单外相邻 ..996 转出
code, text = http_raw("POST", "/api/transfer",
                      '{"token_id":%d,"to_address":"EXTERNAL-1"}' % B5)
show("⑦ 清单外相邻 ..996 转出", code, text)
assert code == 200 and json.loads(text)["token"]["token_id"] == B5

# 7. 确认 -> 销毁 + 大编号铸造回执
code, text = http("POST", "/api/confirm", {"order_id": oid2})
show("⑧ 确认新单：销毁 + 铸造回执", code, text)
done = json.loads(text)
assert code == 200 and done["status"] == "DONE" and done["replayed"] is False
assert done["burned_token_ids"] == [B1, B2, B3, B4]
assert done["new_token_id"] == NEW_ID, done
assert re.search(r'"new_token_id"\s*:\s*9007199254740997(?![0-9])', text), text

# 8. 重放
code, text = http("POST", "/api/confirm", {"order_id": oid2})
show("⑨ 重送已办单 -> 原铸造编号", code, text)
replay = json.loads(text)
assert code == 200 and replay["replayed"] is True
assert replay["new_token_id"] == NEW_ID
assert replay["burned_token_ids"] == [B1, B2, B3, B4]
assert has_literal(text, NEW_ID)

# 9. 页面与静态脚本可访问
for page in ("/", "/transfer", "/static/json-bigint.js"):
    with urllib.request.urlopen(BASE + page) as r:
        body = r.read()
        assert r.status == 200 and len(body) > 0
print("\n⑩ /、/transfer、/static/json-bigint.js 均 200")

print("\n大编号 HTTP 实测全部通过：作废提示精确到 %d，铸造回执原编号 #%d" % (B2, NEW_ID))
