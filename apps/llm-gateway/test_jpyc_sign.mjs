// 試験用: 任意の送り先・額で JPYC の支払いの署名を作り、ヘッダーの値（base64）を出す。
//   node test_jpyc_sign.mjs <秘密鍵> <送り先> <額(最小単位)> [old] [条件の欄の受け取り先]   … old なら旧形式（v・r・s を分けた形）
import { privateKeyToAccount } from "viem/accounts";
import { toHex, getAddress } from "viem";
const [key, to, value, fmt, reqPayTo] = process.argv.slice(2);   // reqPayTo: 旧形式の条件の欄に書く受け取り先（既定は送り先と同じ）
const me = privateKeyToAccount(key);
const now = Math.floor(Date.now() / 1000);
const a = { from: me.address, to: getAddress(to), value, validAfter: String(now - 600), validBefore: String(now + 300), nonce: toHex(crypto.getRandomValues(new Uint8Array(32))) };
const sig = await me.signTypedData({
  domain: { name: "JPY Coin", version: "1", chainId: 137, verifyingContract: "0xE7C3D8C9a439feDe00D2600032D5dB0Be71C3c29" },
  types: { TransferWithAuthorization: [{ name: "from", type: "address" }, { name: "to", type: "address" }, { name: "value", type: "uint256" },
    { name: "validAfter", type: "uint256" }, { name: "validBefore", type: "uint256" }, { name: "nonce", type: "bytes32" }] },
  primaryType: "TransferWithAuthorization",
  message: { ...a, value: BigInt(value), validAfter: BigInt(a.validAfter), validBefore: BigInt(a.validBefore) },
});
const p = fmt === "old"
  ? { paymentPayload: { authorization: { ...a, r: sig.slice(0, 66), s: "0x" + sig.slice(66, 130), v: parseInt(sig.slice(130, 132), 16) } },
      paymentRequirements: { scheme: "exact", network: "eip155:137", asset: "0xE7C3D8C9a439feDe00D2600032D5dB0Be71C3c29", amount: "999999999999999999999999", payTo: reqPayTo || to } }
  : { x402Version: 2, payload: { signature: sig, authorization: a } };
console.log(Buffer.from(JSON.stringify(p)).toString("base64"));
