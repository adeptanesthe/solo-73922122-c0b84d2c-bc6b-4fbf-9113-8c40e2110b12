# -*- coding: utf-8 -*-
"""相邻大编号（超过 JS 安全整数范围）端到端测试。

使用独立临时账本并开启 NFT_SEED_BIG_IDS=1，播种 SYNTH-ADDR-BIG：
  9007199254740992 .. 9007199254740996 连续相邻。
覆盖任务要求的完整链路：
  - 接口原始 JSON 文本里大编号逐位精确（不经过任何浮点）；
  - 持仓/试算清单/转让结果/作废提示/铸造回执的编号都与 SQLite 一致；
  - 清单内大编号（...993）转出再转回 -> 原单 STALE 作废，账面不销毁不铸造；
  - 清单外相邻大编号（...996）转出 -> 原单仍可确认，铸造回执为原编号；
  - 已办单重放返回同一铸造编号；
  - 超 int64 编号返回 400 而非 500；
  - 不开开关创建的经典账本，开开关后重新打开仍原样可用、不会补播大编号。
"""

import os
import re
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="nft-bigids-")
DB_PATH = os.path.join(_tmp, "bigids.db")
os.environ["NFT_DB_PATH"] = DB_PATH
os.environ["NFT_SEED_BIG_IDS"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.recipe import (  # noqa: E402
    BIG_ID_ADDRESS,
    BIG_ID_BASE,
    BIG_ID_BURN_IDS,
    BIG_ID_TOTAL_SCORE,
)

B1 = BIG_ID_BASE          # 9007199254740992（2^53）
B2 = BIG_ID_BASE + 1      # 9007199254740993（旧 JS 会吞成 B1）
B3 = BIG_ID_BASE + 2      # 9007199254740994
B4 = BIG_ID_BASE + 3      # 9007199254740995（旧 JS 会舍入成 B5）
B5 = BIG_ID_BASE + 4      # 9007199254740996（清单外 WIND）
NEW_ID = B5 + 1           # 确认后 AUTOINCREMENT 铸造的升级版编号 9007199254740997

app = create_app(DB_PATH)
client = app.test_client()


def call(method, path, body=None):
    resp = client.open(path, method=method, json=body)
    return resp.status_code, resp.get_json(), resp.get_data(as_text=True)


def raw_post(path, raw_text):
    """以原始 JSON 文本发请求，模拟修复后页面“编号按原文拼接为数字字面量”。"""
    resp = client.post(path, data=raw_text.encode("utf-8"),
                       content_type="application/json")
    return resp.status_code, resp.get_json(), resp.get_data(as_text=True)


def assert_true(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  OK:", msg)


def number_literal(text, value):
    """响应原文中是否存在独立的 JSON 数字字面量 value（前后不是数字）。"""
    return re.search(r"(?<![0-9])%d(?![0-9])" % value, text) is not None


# ---------- 1. 配置与播种 ----------
print("[1] 配置包含大编号演示地址，种子编号与 SQLite 一致")
code, cfg, _ = call("GET", "/api/config")
assert_true(code == 200 and BIG_ID_ADDRESS in cfg["synth_addresses"],
            "NFT_SEED_BIG_IDS=1 时配置追加 %s" % BIG_ID_ADDRESS)
assert_true([s["series"] for s in cfg["recipe"]] == ["EARTH", "FIRE", "FIRE", "WATER"],
            "配方仍是固定 4 槽")

db = get_conn(DB_PATH)
seed_ids = [r["token_id"] for r in db.execute(
    "SELECT token_id FROM tokens WHERE owner=? AND kind='OLD' ORDER BY token_id",
    (BIG_ID_ADDRESS,)).fetchall()]
assert_true(seed_ids == [B1, B2, B3, B4, B5],
            "SQLite 账本中大编号种子为连续相邻 5 枚: %s" % seed_ids)
db.close()

# ---------- 2. 持仓接口：原始线格式逐位精确 ----------
print("[2] 持仓接口的大编号 JSON 数字字段精确")
code, holdings, raw = call("GET", "/api/tokens?address=" + BIG_ID_ADDRESS)
assert_true(code == 200 and len(holdings["tokens"]) == 5, "BIG 地址持有 5 枚旧件")
ids = [t["token_id"] for t in holdings["tokens"]]
assert_true(ids == [B1, B2, B3, B4, B5], "解析后的编号与账本完全一致")
assert_true(all(isinstance(i, int) for i in ids), "API 中编号仍是 JSON 数字（Python int）")
assert_true(ids[0] != ids[1] and ids[1] == 9007199254740993,
            "相邻的 ...992 与 ...993 是两个不同编号")
for bid in (B1, B2, B3, B4, B5):
    assert_true(number_literal(raw, bid), "响应原文含精确数字字面量 %d" % bid)

# ---------- 3. 试算：销毁清单就是前 4 个大编号 ----------
print("[3] 大编号地址试算得到最低保留分清单")
code, trial, raw = call("POST", "/api/trial", {"address": BIG_ID_ADDRESS})
assert_true(code == 200 and trial["status"] == "PENDING", "试算成功生成订单")
burn_ids = [c["token_id"] for c in trial["burn_candidates"]]
assert_true(burn_ids == BIG_ID_BURN_IDS == [B1, B2, B3, B4],
            "销毁清单（按槽位）= %s" % burn_ids)
assert_true(trial["total_retain_score"] == BIG_ID_TOTAL_SCORE == 50,
            "总保留分 11+12+13+14 = 50")
assert_true(number_literal(raw, B2), "试算响应原文精确包含 ...993")
oid1 = trial["order_id"]

# ---------- 4. 清单内大编号转出（原文数字体）再转回 ----------
print("[4] 清单内相邻大编号 ...993 转出再转回")
code, tr_out, raw_out = raw_post(
    "/api/transfer", '{"token_id":%d,"to_address":"EXTERNAL-1"}' % B2)
assert_true(code == 200 and tr_out["status"] == "TRANSFERRED",
            "按原文数字体转让 ...993 成功（服务端无损解析）")
assert_true(tr_out["token"]["token_id"] == B2
            and tr_out["token"]["owner"] == "EXTERNAL-1"
            and tr_out["token"]["version"] == 1,
            "转让结果回执编号/持有人/版本正确")
assert_true(number_literal(raw_out, B2), "转让结果原文含精确 ...993")

code, tr_back, _ = call("POST", "/api/transfer",
                        {"token_id": B2, "to_address": BIG_ID_ADDRESS})
assert_true(code == 200 and tr_back["token"]["owner"] == BIG_ID_ADDRESS
            and tr_back["token"]["version"] == 2,
            "...993 转回 BIG 地址，版本号增至 2（不回落）")

# ---------- 5. 原单确认 -> STALE，作废提示编号精确，账面零改动 ----------
print("[5] 原单确认被拒 STALE，作废提示与账本一致且不销毁不铸造")
code, stale, raw_stale = call("POST", "/api/confirm", {"order_id": oid1})
assert_true(code == 409 and stale["error"] == "STALE", "原单返回 409 STALE")
assert_true(stale["stale_token_ids"] == [B2],
            "作废清单精确指出 ...993（而不是被 JS 吞成的 ...992）: %s"
            % stale["stale_token_ids"])
assert_true(re.search(r'"stale_token_ids"\s*:\s*\[\s*9007199254740993\s*\]',
                      raw_stale) is not None,
            "作废提示原始 JSON 中为 [9007199254740993]")

db = get_conn(DB_PATH)
assert_true(db.execute("SELECT COUNT(*) c FROM tokens WHERE burned=1").fetchone()["c"] == 0,
            "作废后没有任何旧件被销毁")
assert_true(db.execute("SELECT COUNT(*) c FROM tokens WHERE kind='UPGRADED'").fetchone()["c"] == 0,
            "作废后没有铸造任何升级版")
assert_true(db.execute("SELECT status FROM orders WHERE order_id=?", (oid1,)).fetchone()["status"]
            == "FAILED", "原订单落账 FAILED")
row = db.execute("SELECT burned, owner, version FROM tokens WHERE token_id=?", (B2,)).fetchone()
assert_true(tuple(row) == (0, BIG_ID_ADDRESS, 2),
            "...993 仍在 BIG 名下、未销毁、版本为 2")
db.close()

# ---------- 6. 重新试算；清单外相邻 ...996 转出 ----------
print("[6] 重算新单；清单外相邻大编号 ...996 转出不影响原单")
code, trial2, _ = call("POST", "/api/trial", {"address": BIG_ID_ADDRESS})
assert_true(code == 200 and trial2["status"] == "PENDING", "作废后重新试算成功")
oid2 = trial2["order_id"]
assert_true(oid2 != oid1
            and [c["token_id"] for c in trial2["burn_candidates"]] == [B1, B2, B3, B4],
            "新单清单仍为 4 个大编号")

code, tr_other, raw_other = raw_post(
    "/api/transfer", '{"token_id":%d,"to_address":"EXTERNAL-1"}' % B5)
assert_true(code == 200 and tr_other["token"]["token_id"] == B5
            and tr_other["token"]["owner"] == "EXTERNAL-1",
            "清单外相邻旧件 ...996 精确转出（旧页面填 ...995 会错转成它）")
assert_true(number_literal(raw_other, B5), "转让 ...996 回执原文精确")

# 持仓刷新：BIG 名下不再有 ...996，但清单 4 件都在
code, holdings2, _ = call("GET", "/api/tokens?address=" + BIG_ID_ADDRESS)
now_ids = [t["token_id"] for t in holdings2["tokens"]]
assert_true(B5 not in now_ids and all(b in now_ids for b in (B1, B2, B3, B4)),
            "BIG 当前持仓 = 清单 4 件（...996 已转出）")

# ---------- 7. 确认新单：销毁 4 枚 + 铸造大编号回执 ----------
print("[7] 确认新单：同事务销毁清单并铸造升级版，回执编号精确")
code, done, raw_done = call("POST", "/api/confirm", {"order_id": oid2})
assert_true(code == 200 and done["status"] == "DONE" and done["replayed"] is False,
            "清单外转手不影响原单，确认入账成功: %s" % done)
assert_true(done["burned_token_ids"] == [B1, B2, B3, B4],
            "销毁回执清单与账本一致")
assert_true([d["token_id"] for d in done["burned_details"]] == [B1, B2, B3, B4],
            "销毁明细（含槽位）编号精确")
assert_true(done["new_token_id"] == NEW_ID == 9007199254740997,
            "铸造回执新编号为相邻大编号之后的 %d" % NEW_ID)
assert_true(re.search(r'"new_token_id"\s*:\s*9007199254740997(?![0-9])', raw_done) is not None,
            "铸造回执原始 JSON 中 new_token_id 逐位精确")

db = get_conn(DB_PATH)
burned = [r["token_id"] for r in db.execute(
    "SELECT token_id FROM tokens WHERE burned=1 ORDER BY token_id").fetchall()]
assert_true(burned == [B1, B2, B3, B4], "账本：仅 4 个清单大编号标记销毁")
upg = db.execute("SELECT token_id, owner, kind FROM tokens WHERE kind='UPGRADED'").fetchone()
assert_true(upg["token_id"] == NEW_ID and upg["owner"] == BIG_ID_ADDRESS,
            "账本：升级版 %d 归 BIG 所有" % NEW_ID)
b5_row = db.execute("SELECT burned, owner FROM tokens WHERE token_id=?", (B5,)).fetchone()
assert_true(tuple(b5_row) == (0, "EXTERNAL-1"),
            "清单外 ...996 未被销毁，仍在 EXTERNAL-1 名下: " + str(tuple(b5_row)))
assert_true(db.execute("SELECT COUNT(*) c FROM events WHERE event_type='BURN'").fetchone()["c"] == 4
            and db.execute("SELECT COUNT(*) c FROM events WHERE event_type='MINT_UPGRADED'").fetchone()["c"] == 1,
            "流水：4 条 BURN + 1 条 MINT_UPGRADED")
db.close()

# ---------- 8. 重送已办单：原铸造编号 ----------
print("[8] 重送已办单返回原结果")
code, replay, raw_replay = call("POST", "/api/confirm", {"order_id": oid2})
assert_true(code == 200 and replay["replayed"] is True, "重放标记 replayed=true")
assert_true(replay["new_token_id"] == NEW_ID
            and replay["burned_token_ids"] == [B1, B2, B3, B4],
            "重放结果与首次入账完全一致（原铸造编号 %d）" % NEW_ID)
assert_true(number_literal(raw_replay, NEW_ID), "重放回执原文仍是原铸造大编号")
db = get_conn(DB_PATH)
assert_true(db.execute("SELECT COUNT(*) c FROM tokens WHERE kind='UPGRADED'").fetchone()["c"] == 1,
            "没有重复铸造")
assert_true(db.execute("SELECT COUNT(*) c FROM events WHERE event_type='MINT_UPGRADED'").fetchone()["c"] == 1,
            "没有新增铸造流水")
db.close()

# ---------- 9. 编号输入校验 ----------
print("[9] 转让编号边界与类型校验")
code, d, _ = call("POST", "/api/transfer",
                  {"token_id": 99999999999999999999999, "to_address": "EXTERNAL-1"})
assert_true(code == 400 and d["error"] == "TOKEN_ID_OUT_OF_RANGE",
            "超 int64 编号返回 400 TOKEN_ID_OUT_OF_RANGE（不是 500）")
code, d, _ = call("POST", "/api/transfer",
                  {"token_id": "9007199254740993", "to_address": "EXTERNAL-1"})
assert_true(code == 400 and d["error"] == "BAD_TOKEN", "字符串编号仍被拒绝（API 数字字段照旧）")
code, d, _ = call("POST", "/api/transfer",
                  {"token_id": True, "to_address": "EXTERNAL-1"})
assert_true(code == 400 and d["error"] == "BAD_TOKEN", "布尔不被当作编号")
code, d, _ = call("POST", "/api/transfer",
                  {"token_id": 9007199254740999, "to_address": "EXTERNAL-1"})
assert_true(code == 404 and d["error"] == "TOKEN_NOT_FOUND", "范围内但不存在的大编号 404")

# ---------- 10. 已有 SQLite 账本继续用：不开开关创建 -> 开开关重开 ----------
print("[10] 经典旧账本在开关切换后原样可用，不补播大编号")
DB2 = os.path.join(_tmp, "classic_ledger.db")
os.environ["NFT_SEED_BIG_IDS"] = "0"
app_classic = create_app(DB2)
c_classic = app_classic.test_client()
r = c_classic.get("/api/config")
cfg0 = r.get_json()
assert_true(BIG_ID_ADDRESS not in cfg0["synth_addresses"], "开关关闭时配置只有两个经典地址")
r = c_classic.get("/api/tokens?address=SYNTH-ADDR-A")
assert_true(len(r.get_json()["tokens"]) == 10, "经典账本 A 址 10 枚种子完好")

# 同一账本、开启大编号开关后重新打开（模拟部署时加环境变量重启）
os.environ["NFT_SEED_BIG_IDS"] = "1"
app_reopened = create_app(DB2)
c_reopened = app_reopened.test_client()
cfg1 = c_reopened.get("/api/config").get_json()
assert_true(BIG_ID_ADDRESS in cfg1["synth_addresses"], "重开后配置可见 BIG 地址（开关动态生效）")
big_tokens = c_reopened.get("/api/tokens?address=" + BIG_ID_ADDRESS).get_json()["tokens"]
assert_true(big_tokens == [], "已有账本非空，不会补播大编号种子（账面零意外写入）")
a_tokens = c_reopened.get("/api/tokens?address=SYNTH-ADDR-A").get_json()["tokens"]
assert_true([t["token_id"] for t in a_tokens] == list(range(1, 11)),
            "旧账本编号 1..10 原样可读")
r = c_reopened.post("/api/trial", json={"address": "SYNTH-ADDR-A"})
trial_old = r.get_json()
assert_true([c["token_id"] for c in trial_old["burn_candidates"]] == [1, 3, 4, 6],
            "旧账本经典试算流程结果不变 [1,3,4,6]")

print("\nALL BIG-ID E2E TESTS PASSED")
