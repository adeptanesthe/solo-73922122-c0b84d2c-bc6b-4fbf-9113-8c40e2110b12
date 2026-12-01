// -*- coding: utf-8 -*-
// 大编号安全 JSON 解析器的 Node 测试（零依赖，直接 node tests/test_json_safe.js）。
// 浏览器端 json-bigint.js 挂在 window 上；Node 下挂到 globalThis。
"use strict";

const assert = require("assert");
const path = require("path");

require(path.join(__dirname, "..", "app", "static", "json-bigint.js"));
const { parse, joinIds, idText, encodeTokenId } = globalThis.NFTJson;

// 精确的十进制编号文本（真值来源；绝不用 JS Number 承载这些数）
const S = [
  "9007199254740992", // 2^53，安全整数边界
  "9007199254740993", // 相邻：原生 Number/JSON.parse 会吞成 S[0]
  "9007199254740994", // 可精确表示
  "9007199254740995", // 原生解析会舍入成 S[4]
  "9007199254740996",
];

let passed = 0;
function check(name, fn) {
  fn();
  passed += 1;
  console.log("PASS", name);
}

check("前提：原生 JSON.parse 确实把相邻大编号合并/舍入", () => {
  assert.strictEqual(JSON.parse(`[${S[1]}]`)[0], 9007199254740992);
  assert.strictEqual(JSON.parse(`[${S[3]}]`)[0], 9007199254740996);
  assert.strictEqual(Number(S[1]) === Number(S[0]), true);
});

check("相邻大编号不再撞号：解析结果为各自精确字符串", () => {
  const obj = parse(`{"ids":[${S.join(",")}],"single":${S[1]}}`);
  assert.deepStrictEqual(obj.ids, S);
  assert.notStrictEqual(obj.ids[0], obj.ids[1], "...992 与 ...993 必须不同");
  assert.strictEqual(obj.single, S[1]);
});

check("安全范围内整数仍是 Number", () => {
  const obj = parse('{"token_id":3,"version":2,"score":70,"zero":0,"neg":-5}');
  assert.strictEqual(obj.token_id, 3);
  assert.strictEqual(typeof obj.token_id, "number");
  assert.strictEqual(obj.version, 2);
  assert.strictEqual(obj.score, 70);
  assert.strictEqual(obj.zero, 0);
  assert.strictEqual(obj.neg, -5);
});

check("MAX_SAFE_INTEGER 边界：9007199254740991 保持数字，9007199254740992 保留字符串", () => {
  const obj = parse('{"safe":9007199254740991,"edge":9007199254740992}');
  assert.strictEqual(obj.safe, 9007199254740991);
  assert.strictEqual(typeof obj.safe, "number");
  assert.strictEqual(obj.edge, S[0]);
});

check("负的超大整数保留为字符串", () => {
  const obj = parse('{"x":-9007199254740993}');
  assert.strictEqual(obj.x, "-" + S[1]);
});

check("字符串内容里的大数字不被改写", () => {
  const text = '{"note":"编号 9007199254740993 与 \\"9007199254740995\\"","ok":true}';
  const obj = parse(text);
  assert.strictEqual(obj.note, '编号 9007199254740993 与 "9007199254740995"');
  assert.strictEqual(obj.ok, true);
});

check("转义、unicode、嵌套结构、小数与指数正常", () => {
  const obj = parse(
    '{"a":{"b":[1,2,{"id":9007199254740993}],"u":"\\u4e2d\\u6587"},"f":1.5,"e":1e3}'
  );
  assert.strictEqual(obj.a.b[2].id, S[1]);
  assert.strictEqual(obj.a.u, "中文");
  assert.strictEqual(obj.f, 1.5);
  assert.strictEqual(obj.e, 1000);
});

check("真实接口形态：持仓/作废/确认载荷中的编号全部精确", () => {
  const holdings = parse(
    '{"address":"SYNTH-ADDR-BIG","tokens":[' +
      `{"token_id":${S[0]},"kind":"OLD","series":"EARTH","retain_score":11,"owner":"SYNTH-ADDR-BIG","burned":false,"version":0},` +
      `{"token_id":${S[1]},"kind":"OLD","series":"FIRE","retain_score":12,"owner":"SYNTH-ADDR-BIG","burned":false,"version":2}` +
      "]}"
  );
  assert.strictEqual(holdings.tokens[0].token_id, S[0]);
  assert.strictEqual(holdings.tokens[1].token_id, S[1]);
  assert.strictEqual(holdings.tokens[1].version, 2);

  const stale = parse(`{"error":"STALE","stale_token_ids":[${S[1]}]}`);
  assert.deepStrictEqual(stale.stale_token_ids, [S[1]]);
  assert.strictEqual(joinIds(stale.stale_token_ids), S[1]);

  const done = parse(
    `{"status":"DONE","replayed":true,"burned_token_ids":[${S.slice(0, 4).join(",")}],` +
      `"new_token_id":9007199254740997}`
  );
  assert.strictEqual(joinIds(done.burned_token_ids), S.slice(0, 4).join(", "));
  assert.strictEqual(idText(done.new_token_id), "9007199254740997");
  assert.strictEqual(done.replayed, true);
});

check("encodeTokenId：原文通过、前导零归一、范围校验", () => {
  assert.deepStrictEqual(encodeTokenId(S[1]), { ok: true, literal: S[1] });
  assert.deepStrictEqual(encodeTokenId("  000" + S[1] + " "),
    { ok: true, literal: S[1] });
  assert.strictEqual(encodeTokenId("3").literal, "3");
  assert.strictEqual(encodeTokenId("abc").ok, false);
  assert.strictEqual(encodeTokenId("12.5").ok, false);
  assert.strictEqual(encodeTokenId("").ok, false);
  assert.strictEqual(encodeTokenId("99999999999999999999").ok, false); // 20 位
  assert.strictEqual(encodeTokenId("9223372036854775808").ok, false); // int64 上限 +1
  assert.strictEqual(encodeTokenId("9223372036854775807").ok, true);
});

check("提交体保持 JSON 数字字段且编号逐位精确", () => {
  const enc = encodeTokenId(S[1]);
  const body = '{"token_id":' + enc.literal + ',"to_address":"EXTERNAL-1"}';
  assert.ok(body.includes(`"token_id":${S[1]},`), body);
  assert.ok(!body.includes(S[0] + ","), "不能出现被舍入后的相邻号 ...992");
  const reparsed = parse(body); // 我们自己的安全解析
  assert.strictEqual(reparsed.token_id, S[1]);
  // 标准 JSON.parse 视角下该数字会丢精度——这正是必须在服务端/Python 侧
  // 承载、而客户端只按原文拼接的原因；这里锁定拼接文本本身。
  assert.strictEqual(body.split('"token_id":')[1].split(",")[0], S[1]);
});

console.log(`\nALL JS PARSER TESTS PASSED (${passed} groups)`);
