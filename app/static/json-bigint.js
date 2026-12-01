/* -*- coding: utf-8 -*-
 * 大编号安全 JSON 解析（离线、零依赖）。
 *
 * 背景：SQLite 账本的 token_id 是 64 位整数，合成演示账本里有
 * 9007199254740992 / 9007199254740993 这种超过 Number.MAX_SAFE_INTEGER
 * （2^53-1 = 9007199254740991）的相邻编号。直接 JSON.parse / Number()
 * 会被 IEEE-754 双精度吞掉精度：9007199254740993 变成 9007199254740992，
 * 相邻两枚旧件在页面上显示成同一个编号，转让单照填还会转错件。
 *
 * 约定（与后端 API 契约保持一致）：
 *   - 服务端 JSON 里 token_id 仍然是数字字段，请求体里也仍然发 JSON 数字；
 *   - 只有“解析响应”这一步把超出安全范围的整数字面量原样保留为字符串，
 *     页面展示与编号提交都使用这个精确文本，绝不经过 JS Number；
 *   - 安全范围内的整数仍解析为 Number，其余字段行为不变。
 */
(function (global) {
  "use strict";

  var MAX_SAFE_INTEGER_TEXT = "9007199254740991"; // Number.MAX_SAFE_INTEGER

  // 一次扫描同时识别：JSON 字符串（含转义）、数字字面量、true/false/null、
  // 以及任意单个结构字符/空白。字符串整体匹配，所以字符串内容里的大数字
  // 不会被误改。
  var TOKEN_RE =
    /"(?:[^"\\]|\\.)*"|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null|[\s\S]/g;

  function isUnsafeIntegerLiteral(lit) {
    // 只处理 JSON 纯整数字面量；字符串、结构字符、小数/指数一律不动
    if (!/^-?(?:0|[1-9]\d*)$/.test(lit)) {
      return false;
    }
    var digits = lit.charAt(0) === "-" ? lit.slice(1) : lit;
    if (digits.length > 16) return true;
    if (digits.length === 16) return digits > MAX_SAFE_INTEGER_TEXT;
    return false;
  }

  /**
   * 解析 JSON 文本；超出 JS 安全整数范围的整数返回为字符串（字面量原样）。
   * 用法与 JSON.parse 相同，抛出 SyntaxError 时由调用方兜底。
   */
  function parseJSONSafe(text) {
    TOKEN_RE.lastIndex = 0;
    var rewritten = String(text).replace(TOKEN_RE, function (tok) {
      if (isUnsafeIntegerLiteral(tok)) {
        return '"' + tok + '"';
      }
      return tok;
    });
    return JSON.parse(rewritten);
  }

  /** 编号渲染为精确文本：大编号是字符串，小编号是 Number，都能正确 toString。 */
  function idText(value) {
    if (value === null || value === undefined) return "";
    return String(value);
  }

  /** 把编号数组拼成页面展示文本，如 [9007199254740992, ...] -> "9007...992, 9007...993"。 */
  function joinIds(ids) {
    return (ids || []).map(idText).join(", ");
  }

  /**
   * 把用户在输入框里填写的编号原文校验并序列化为 JSON 数字片段。
   * 返回 { ok: true, literal } 或 { ok: false, message }。
   * 编号按原文发出，不经过 Number，保证大编号逐位一致。
   */
  function encodeTokenId(raw) {
    var text = String(raw == null ? "" : raw).trim();
    if (!/^\d{1,19}$/.test(text)) {
      return { ok: false, message: "编号必须是纯数字（最多 19 位）。" };
    }
    var literal = text.replace(/^0+(?=\d)/, "");
    // SQLite INTEGER 为有符号 64 位，上限 9223372036854775807
    if (literal.length === 19 && literal > "9223372036854775807") {
      return { ok: false, message: "编号超出 SQLite 账本的 64 位整数范围。" };
    }
    return { ok: true, literal: literal };
  }

  global.NFTJson = {
    parse: parseJSONSafe,
    idText: idText,
    joinIds: joinIds,
    encodeTokenId: encodeTokenId,
  };
})(typeof window !== "undefined" ? window : globalThis);
