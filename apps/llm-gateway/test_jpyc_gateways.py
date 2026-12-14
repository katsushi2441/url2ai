#!/usr/bin/env python3
"""JPYC x402 ゲートウェイ6本の通しの試験（2026-12-15 作り直しの確認）。本物のお金は動かさない。

  /usr/bin/python3 /home/kojima/work/url2ai/apps/llm-gateway/test_jpyc_gateways.py

- Polygon の写し（kmind/x402 の hardhat フォーク）に、本物の JPYC（0xE7C3…）のコントラクトがそのまま載る
- 確かめる・送るは kmind/x402/facilitator.mjs（写しに向けて試験用に起こす）
- 各ゲートウェイの転送先は、何でも 200 を返す偽物（本物の LLM・分析は呼ばない）
- 払う側は kmind/x402/pay.mjs（AI が使う道具）と、test_jpyc_sign.mjs（旧形式・悪い署名を作る）
"""
import http.client, http.server, json, os, secrets, shutil, signal, subprocess, sys, threading, time
from pathlib import Path

GW = Path(__file__).resolve().parent
APPS = GW.parent
KX = Path("/home/kojima/work/kmind/x402")
OUT = GW / "outputs" / "test-jpyc-gateways"
NODE = "/home/kojima/.local/node-v22.15.0/bin/node"
JPYC = "0xE7C3D8C9a439feDe00D2600032D5dB0Be71C3c29"
RELAY_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d"   # hardhat の公開の試験用の口座 #1（写しの上だけ）
TOKEN = secrets.token_hex(24)
fails, procs = [], []


def check(name, ok, extra=""):
    print(("OK  " if ok else "NG  ") + name + (f"  {extra}" if extra else ""), flush=True)
    if not ok:
        fails.append(name)


used = subprocess.run(["ss", "-ltn"], capture_output=True, text=True).stdout
FREE = [p for p in range(18300, 18500) if f":{p} " not in used]
FP, XP, UP = FREE[:3]
GPORTS = FREE[3:9]
RPC = f"http://127.0.0.1:{FP}"


def req(method, port, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    b = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", **(headers or {})}
    c.request(method, path, body=b, headers=h)
    r = c.getresponse()
    d = r.read()
    hd = {k.lower(): v for k, v in r.getheaders()}
    c.close()
    return r.status, hd, d


def node(cwd, *a, env=None):
    r = subprocess.run([NODE, *a], capture_output=True, text=True, cwd=cwd, env=dict(os.environ, **(env or {})), timeout=600)
    return r.returncode, r.stdout, r.stderr


def bal(*addrs):
    return {k: float(v) for k, v in json.loads(node(KX, "test/balance.mjs", RPC, *addrs)[1]).items()}


def up(port, path="/", tries=120):
    for _ in range(tries):
        try:
            req("GET", port, path)
            return True
        except OSError:
            time.sleep(0.3)
    return False


def stop(p):
    try:
        os.killpg(p.pid, signal.SIGTERM)
        p.wait(5)
    except Exception:
        pass


class Echo(http.server.BaseHTTPRequestHandler):   # 偽の転送先: 何でも 200（本文に fail422 があれば 422）
    def _ok(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        bad = b"fail422" in raw
        b = json.dumps({"ok": not bad, "upstream_path": self.path, **({"error": "at least one evidence field is required"} if bad else {})}).encode()
        self.send_response(422 if bad else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    do_GET = do_POST = _ok

    def log_message(self, *a):
        pass


# 6本: 名前・ファイル・作業フォルダ・ポートの変数・転送先の変数・払う道・価格（JPYC）
GATEWAYS = [
    ("LLM2API", "server-jpyc.js", GW, "PORT_JPYC", {"PORT_UPSTREAM": str(UP), "UPSTREAM_HOST": "127.0.0.1", "JPYC_AMOUNT": "7500000000000000000"}, "/v1/chat/completions", 7.5),
    ("OSS2API", "server-jpyc.js", APPS / "oss2api", "PORT_JPYC", {"PORT_UPSTREAM": str(UP), "UPSTREAM_HOST": "127.0.0.1", "JPYC_AMOUNT": "1500000000000000000"}, "/run", 1.5),
    ("FX Brain", "server-jpyc-fxbrain.js", GW, "PORT_JPYC_FXBRAIN", {"FXBRAIN_URL": f"http://127.0.0.1:{UP}", "KFXBRAIN_API_TOKEN": "test", "JPYC_AMOUNT": "7500000000000000000"}, "/fxbrain/analyze/technical", 7.5),
    ("Crypto Brain", "server-jpyc-kcbrain.js", GW, "PORT_JPYC_KCBRAIN", {"KCBRAIN_URL": f"http://127.0.0.1:{UP}", "KCBRAIN_API_TOKEN": "test"}, "/kcbrain/analyze/technical", 7.5),
    ("Stock Brain", "server-jpyc-ksbrain.js", GW, "PORT_JPYC_KSBRAIN", {"KSBRAIN_URL": f"http://127.0.0.1:{UP}", "KSBRAIN_API_TOKEN": "test"}, "/ksbrain/analyze/technical", 7.5),
    ("URL2AI Brain", "server-jpyc-url2brain.js", GW, "PORT_JPYC_URL2BRAIN", {"URL2BRAIN_URL": f"http://127.0.0.1:{UP}", "URL2BRAIN_API_TOKEN": "test"}, "/url2brain/analyze/url", 150),
]
BODY = {"messages": [{"role": "user", "content": "hi"}], "url": "https://example.com/", "symbol": "USDJPY", "pair": "USD/JPY", "ticker": "7203"}

try:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    procs.append(subprocess.Popen([NODE, "node_modules/.bin/hardhat", "--config", "hardhat.config.cjs", "node", "--hostname", "127.0.0.1", "--port", str(FP)],
                                  cwd=KX, stdout=open(OUT / "fork.log", "w"), stderr=subprocess.STDOUT, start_new_session=True))
    ok = False
    for _ in range(120):
        try:
            ok = req("POST", FP, "/", {"jsonrpc": "2.0", "id": 1, "method": "eth_chainId"})[0] == 200
            break
        except OSError:
            time.sleep(0.5)
    check("Polygon の写しが立つ", ok)
    req("POST", FP, "/", {"jsonrpc": "2.0", "id": 1, "method": "evm_setNextBlockTimestamp", "params": [int(time.time())]})
    req("POST", FP, "/", {"jsonrpc": "2.0", "id": 1, "method": "evm_mine", "params": []})
    buyer = json.loads(node(KX, "test/newkey.mjs")[1])
    thief = json.loads(node(KX, "test/newkey.mjs")[1])["address"]
    payto = json.loads(node(KX, "test/newkey.mjs")[1])["address"]
    rc, o, e = node(KX, "test/fork_fund.mjs", RPC, buyer["address"], "1000")
    check("買う人に 1,000 JPYC", rc == 0, (o + e).strip()[-100:])

    procs.append(subprocess.Popen([NODE, "facilitator.mjs"], cwd=KX, env=dict(os.environ, KMIND_X402_ENV="/nonexistent", KMIND_X402_TOKEN=TOKEN, RELAY_PRIVATE_KEY=RELAY_KEY,
                                  ALLOW_PAY_TO=payto, RPC_URL=RPC, PORT=str(XP), DATA_DIR=str(OUT / "fac")),
                                  stdout=open(OUT / "fac.log", "w"), stderr=subprocess.STDOUT, start_new_session=True))
    check("facilitator が起きる", up(XP, "/health"))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", UP), Echo)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    total = 0.0
    for i, (name, js, cwd, pvar, extra, path, price) in enumerate(GATEWAYS):
        port = GPORTS[i]
        env = dict(os.environ, **extra, **{pvar: str(port), "HOST": "127.0.0.1", "TLS_CERT": "/nonexistent", "TLS_KEY": "/nonexistent",
                                           "JPYC_PAY_TO": payto, "JPYC_TOKEN": JPYC, "JPYC_FACILITATOR_URL": f"http://127.0.0.1:{XP}", "JPYC_FACILITATOR_TOKEN": TOKEN})
        env.pop("JPYC_RELAY_PRIVATE_KEY", None)
        p = subprocess.Popen([NODE, js], cwd=cwd, env=env, stdout=open(OUT / f"gw{i}.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
        procs.append(p)
        started = False
        for _ in range(60):
            try:
                req("POST", port, path, BODY)
                started = True
                break
            except OSError:
                time.sleep(0.3)
        check(f"[{name}] 起きる（受け取る財布の秘密鍵なしで）", started, (OUT / f"gw{i}.log").read_text()[-200:] if not started else "")
        if not started:
            continue
        s, h, d = req("POST", port, path, BODY)
        a = json.loads(d)["accepts"][0]
        check(f"[{name}] 402 は新しい JPYC・{price} JPYC・受け取り先", s == 402 and a["asset"] == JPYC and int(a["amount"]) == int(price * 10**18) and a["payTo"] == payto, json.dumps(a)[:150])
        url = f"http://127.0.0.1:{port}{path}"
        b0 = bal(buyer["address"], payto)
        rc, o, e = node(KX, "pay.mjs", url, "--body", json.dumps(BODY), "--max-jpyc", "200", "--yes", env={"BUYER_PRIVATE_KEY": buyer["key"]})
        res = json.loads(o) if o.strip().startswith("{") else {}
        b1 = bal(buyer["address"], payto)
        check(f"[{name}] 標準の形の署名で払うと 200（転送先の答え）", res.get("status") == 200 and (res.get("body") or {}).get("ok") is True, (o + e)[-200:])
        check(f"[{name}] チェーンの上で {price} JPYC が動いた", abs(b0[buyer["address"]] - b1[buyer["address"]] - price) < 1e-9 and abs(b1[payto] - b0[payto] - price) < 1e-9, str(b1))
        total += price
        # 旧形式（v・r・s を分けた形・払う側の条件の欄に大きな額）でも払える
        rc, o, e = node(GW, "test_jpyc_sign.mjs", buyer["key"], payto, str(int(price * 10**18)), "old")
        s, h, d = req("POST", port, path, BODY, {"X-PAYMENT": o.strip()})
        xr = json.loads(__import__("base64").b64decode(h.get("x-payment-response", "") or "e30="))
        check(f"[{name}] 旧形式の署名でも払える・X-PAYMENT-RESPONSE に取引ハッシュ", s == 200 and xr.get("success") is True and str(xr.get("txHash", "")).startswith("0x"), d.decode()[:150])
        total += price
        # 穴: 小さい額（1 wei）の署名は受けない
        rc, o, e = node(GW, "test_jpyc_sign.mjs", buyer["key"], payto, "1", "old")
        s, h, d = req("POST", port, path, BODY, {"X-PAYMENT": o.strip()})
        check(f"[{name}] 1 wei の署名は 402（前は通っていた）", s == 402, d.decode()[:120])
        # 穴: 別の送り先あての署名は受けない
        rc, o, e = node(GW, "test_jpyc_sign.mjs", buyer["key"], thief, str(int(price * 10**18)), "old", payto)   # 条件の欄は本当の受け取り先・署名の送り先だけ別
        s, h, d = req("POST", port, path, BODY, {"X-PAYMENT": o.strip()})
        check(f"[{name}] 別の送り先あての署名は 402（前は通っていた）", s == 402, d.decode()[:120])
        b2 = bal(buyer["address"], payto, thief)
        check(f"[{name}] 断ったときは JPYC は動かない", abs(b2[payto] - b0[payto] - 2 * price) < 1e-9 and b2[thief] == 0.0, str(b2))
        # 中身が失敗（422）なら代金を取らない（2026-12-15 本番で FX/Crypto Brain が 422 でも取っていた）
        rc, o, e = node(KX, "pay.mjs", url, "--body", json.dumps({**BODY, "note": "fail422"}), "--max-jpyc", "200", "--yes", env={"BUYER_PRIVATE_KEY": buyer["key"]})
        res = json.loads(o) if o.strip().startswith("{") else {}
        b3 = bal(buyer["address"], payto)
        check(f"[{name}] 中身が 422 なら 422 を返し、JPYC は動かない", res.get("status") == 422 and abs(b3[payto] - b2[payto]) < 1e-9 and abs(b3[buyer["address"]] - b2[buyer["address"]]) < 1e-9, (o + e)[-200:] + str(b3))
        stop(p)

    fb = bal(payto)[payto]
    check(f"6本の合計 {total} JPYC が受け取り先に届いた", abs(fb - total) < 1e-9, str(fb))
finally:
    for p in procs:
        stop(p)
    for f in (KX / "outputs").glob("last-payment-*.b64"):
        f.unlink()

print()
print("すべて OK" if not fails else f"NG {len(fails)} 件: " + " / ".join(fails))
sys.exit(1 if fails else 0)
