# -*- coding: utf-8 -*-
"""固定配方与两个内置合成地址。

配方是“离线兑换页”的内置常量：最多 6 个材料槽，每个槽只接收指定系列的
旧件；同一系列可以符合多个槽（本配方里 FIRE 就出现了两次）。
"""

import os

# 两个内置合成地址（离线演示用的固定标识）
SYNTH_ADDRESSES = (
    "SYNTH-ADDR-A",
    "SYNTH-ADDR-B",
)

# 大编号演示地址：仅在 NFT_SEED_BIG_IDS=1 且账本首次播种时写入。
# 它与经典 A/B 账本互不干扰，用于演示超过 JS 安全整数范围的相邻编号。
BIG_ID_ADDRESS = "SYNTH-ADDR-BIG"

# 2^53 = 9007199254740992，是 JS Number.MAX_SAFE_INTEGER
# （9007199254740991 = 2^53-1）之后的第一个整数；从这里开始的连续编号
# 在未修复的网页里会被 IEEE-754 双精度合并成同一个数。
BIG_ID_BASE = 9007199254740992

# 升级版 NFT 的系列名
UPGRADED_KIND = "UPGRADED"

# 配方最多 6 个材料槽
MAX_SLOTS = 6

# 每次试算最多从本地址持有的旧件中取 20 枚参与
MAX_CANDIDATES = 20

# 固定配方：槽位 -> 该槽接受的旧件系列。
# 槽位有顺序意义；同一系列（FIRE）同时符合槽 2 和槽 3。
RECIPE_SLOTS = (
    "EARTH",
    "FIRE",
    "FIRE",
    "WATER",
)

# 初始账本：每个地址持有的旧件（编号唯一，保留分为整数，越低越愿意销毁）
# 地址 A 恰好能凑齐配方；地址 B 缺 EARTH，用于演示“无解”。
SEED_HOLDINGS = {
    "SYNTH-ADDR-A": [
        (1,  "EARTH", 10),
        (2,  "EARTH", 30),
        (3,  "FIRE",  15),
        (4,  "FIRE",  25),
        (5,  "FIRE",  40),
        (6,  "WATER", 20),
        (7,  "WATER", 35),
        # 与配方无关的其他旧件，保证“清单外旧件转手不影响原单”可演示
        (8,  "WIND",  5),
        (9,  "WIND",  50),
        (10, "EARTH", 60),
    ],
    "SYNTH-ADDR-B": [
        (11, "FIRE",  12),
        (12, "FIRE",  22),
        (13, "WATER", 18),
        (14, "WATER", 28),
        # 只有一枚 EARTH 且留作他用？——这里干脆不放 EARTH，凑不齐槽 1
        (15, "WIND",  7),
    ],
}

# 相邻大编号合成账本（NFT_SEED_BIG_IDS=1 时播种到 BIG_ID_ADDRESS）。
# 编号 9007199254740992..996 连续相邻，其中 ...993 在旧版 JS 里会被
# 显示/提交成 ...992，...995 会被舍入成 ...996——正好覆盖两类错号。
# 前 4 枚恰好凑齐固定配方且保留分最低，试算清单就是这 4 个大编号；
# 第 5 枚 WIND(...996) 在清单外，用来演示“清单外相邻旧件转手不影响原单”。
BIG_ID_HOLDINGS = [
    (BIG_ID_BASE + 0, "EARTH", 11),  # 9007199254740992（2^53，可精确表示但已非安全整数）
    (BIG_ID_BASE + 1, "FIRE",  12),  # 9007199254740993（JS 中会被吞成 ...992）
    (BIG_ID_BASE + 2, "FIRE",  13),  # 9007199254740994（可精确表示）
    (BIG_ID_BASE + 3, "WATER", 14),  # 9007199254740995（JS 中会被舍入成 ...996）
    (BIG_ID_BASE + 4, "WIND",   9),  # 9007199254740996（清单外的相邻旧件）
]

# 大编号演示地址的试算期望清单（前 4 枚）与总保留分
BIG_ID_BURN_IDS = [BIG_ID_BASE + i for i in range(4)]
BIG_ID_TOTAL_SCORE = sum(score for _, _, score in BIG_ID_HOLDINGS[:4])


def big_id_seed_enabled():
    """是否启用相邻大编号演示账本（环境变量 NFT_SEED_BIG_IDS）。"""
    return os.environ.get("NFT_SEED_BIG_IDS", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


def synth_addresses():
    """当前进程允许试算的内置地址；开启大编号演示时追加 BIG_ID_ADDRESS。"""
    addresses = list(SYNTH_ADDRESSES)
    if big_id_seed_enabled():
        addresses.append(BIG_ID_ADDRESS)
    return addresses


def recipe_view():
    """对外暴露的配方视图（槽位从 1 开始编号，便于页面展示）。"""
    return [
        {"slot": index + 1, "series": series}
        for index, series in enumerate(RECIPE_SLOTS)
    ]
