/**
 * jpyc-facilitator.js — JPYC x402 ゲートウェイ6本（LLM2API・OSS2API・FX/Crypto/Stock/URL2AI Brain）共通の決済部品。
 *
 * 2026-12-15 に作り直した。それまでの6本は、
 *   - 旧 JPYC（前払式 0x431D…）を指していた（いまの JPYC は電子決済手段 0xE7C3…）
 *   - 送金の代行を、受け取る財布そのもの（POL 0）でしていた → 一度も送金できていなかった
 *   - 署名された額（authorization.value）と送り先（authorization.to）を確かめていなかった
 * 確かめる・送るは、kmind の facilitator（kmind/x402/facilitator.mjs・127.0.0.1:18375・unit kmind-x402）に任せる。
 * facilitator は額が条件と完全に同じか・送り先が許した財布か・署名・期限・使用済み nonce・残高を確かめてから送る。
 *
 * 設定（環境変数）:
 *   JPYC_FACILITATOR_URL    既定 http://127.0.0.1:18375
 *   JPYC_FACILITATOR_TOKEN  facilitator の合言葉（kmind/x402/.env の KMIND_X402_TOKEN と同じ）
 *   JPYC_TOKEN              既定 0xE7C3D8C9a439feDe00D2600032D5dB0Be71C3c29
 */
import { Buffer } from "node:buffer";

export const JPYC_TOKEN_DEFAULT = "0xE7C3D8C9a439feDe00D2600032D5dB0Be71C3c29";
const FAC_URL = (process.env.JPYC_FACILITATOR_URL || "http://127.0.0.1:18375").replace(/\/$/, "");
const FAC_TOKEN = (process.env.JPYC_FACILITATOR_TOKEN || "").trim();

if (FAC_TOKEN.length < 24) {
  console.error("JPYC_FACILITATOR_TOKEN is required (kmind/x402/.env の KMIND_X402_TOKEN)");
  process.exit(1);
}

/** 402 で返す支払いの条件（x402 v2 の exact・Polygon）。額はゲートウェイ側の価格で決める */
export function jpycRequirement({ asset, amount, payTo, resource = "", description = "" }) {
  return {
    scheme: "exact",
    network: "eip155:137",
    asset,
    amount: String(amount),
    maxAmountRequired: String(amount),
    payTo,
    maxTimeoutSeconds: 300,
    resource,
    description,
    mimeType: "application/json",
    extra: { name: "JPY Coin", version: "1" },
  };
}

/**
 * X-PAYMENT / PAYMENT-SIGNATURE ヘッダー（base64 の JSON）を、facilitator が受ける形にする。
 *   標準（x402 v2）: { payload: { signature, authorization: {from,to,value,validAfter,validBefore,nonce} } }
 *   旧形式（これまでの6本）: { paymentPayload: { authorization: {…, v, r, s} }, paymentRequirements }
 */
export function jpycPaymentFrom(raw) {
  let p;
  try { p = JSON.parse(Buffer.from(String(raw), "base64").toString("utf8")); } catch { throw new Error("invalid payment header"); }
  let a, sig;
  if (p?.payload?.authorization && typeof p.payload.signature === "string") {
    a = p.payload.authorization; sig = p.payload.signature;
  } else if (p?.paymentPayload?.authorization) {
    a = p.paymentPayload.authorization;
    if (typeof p.paymentPayload.signature === "string") sig = p.paymentPayload.signature;
    else if (a.r && a.s && a.v !== undefined) sig = `${a.r}${String(a.s).slice(2)}${Number(a.v).toString(16).padStart(2, "0")}`;
  }
  if (!a || typeof sig !== "string") throw new Error("invalid payment header");
  return {
    x402Version: 2,
    payload: {
      signature: sig,
      authorization: { from: a.from, to: a.to, value: String(a.value), validAfter: String(a.validAfter), validBefore: String(a.validBefore), nonce: a.nonce },
    },
  };
}

/**
 * facilitator に確かめてもらうだけ（チェーンには送らない）。だめなら理由つきの Error。
 * ゲートウェイは「確かめる → 中身を作る → 中身が成功（4xx・5xx でない）なら送金して渡す」の順にする。
 * 2026-12-15 の本番試験で、FX/Crypto Brain が 422（入力不足）を返したのに 7.5 JPYC を取っていたため。
 */
export async function jpycVerify(payment, requirement) {
  let r;
  try {
    r = await fetch(`${FAC_URL}/verify`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${FAC_TOKEN}` },
      body: JSON.stringify({ paymentPayload: payment, paymentRequirements: requirement }),
      signal: AbortSignal.timeout(30_000),
    });
  } catch (e) {
    throw new Error(`facilitator unreachable: ${e.message}`);
  }
  const j = await r.json().catch(() => null);
  if (!r.ok || !j) throw new Error(`facilitator error: HTTP ${r.status}`);
  if (!j.isValid) throw new Error(j.invalidReason || "verify failed");
  return { payer: j.payer };
}

/** facilitator に確かめて送ってもらう。成功なら { hash }、だめなら理由つきの Error */
export async function jpycSettle(payment, requirement) {
  let r;
  try {
    r = await fetch(`${FAC_URL}/settle`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${FAC_TOKEN}` },
      body: JSON.stringify({ paymentPayload: payment, paymentRequirements: requirement }),
      signal: AbortSignal.timeout(150_000),
    });
  } catch (e) {
    throw new Error(`facilitator unreachable: ${e.message}`);
  }
  const j = await r.json().catch(() => null);
  if (!r.ok || !j) throw new Error(`facilitator error: HTTP ${r.status}`);
  if (!j.success) throw new Error(j.errorReason || "settle failed");
  return { hash: j.transaction, payer: j.payer };
}
