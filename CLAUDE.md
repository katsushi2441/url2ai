# CLAUDE.md — URL2AI Project Rules

## Common Application Rules

Before adding or changing URL2AI web apps, read:

- `docs/COMMON_RULES.md`

It defines the shared rules for login/session handling, copy-button behavior, embed code, HTML sanitization, URL source extraction, and FTP deployment expectations.

## PHP Version Constraint

**The production server (aiknowledgecms.exbridge.jp) runs PHP 5.x.**

When editing any PHP file under `src/`, do NOT use PHP 7+ syntax:

| Forbidden | PHP 5.x alternative |
|---|---|
| `$a ?? 'default'` | `(isset($a) ? $a : 'default')` |
| `$a ?? $b ?? ''` | `(isset($a) ? $a : (isset($b) ? $b : ''))` |
| `function f(?string $x)` | `function f($x = null)` |
| `int $x` typed properties | Untyped only |
| `declare(strict_types=1)` | Omit |
| `match()` expression | `switch` / `if-elseif` |
| Named arguments `f(key: val)` | Positional only |
| Arrow functions `fn($x) => $x` | `function($x) { return $x; }` |

This applies to all files in `src/*.php`. Other directories (`apps/`, `x402/`) run Node.js and are not affected.

## Node.js / TypeScript (apps/, x402/)

- Node.js 22 (ESM, `"type": "module"`)
- TypeScript for Bankr x402 handlers (`x402/*/index.ts`)

## FTP Deploy

Upload PHP changes with:
```bash
cd src && python3 ftpphp.py
```

## Architecture Notes

- `src/` — PHP 5.x pages served on shared hosting via FTP
- `apps/llm-gateway/` — Node.js 22, LLM2API gateway (ports 8019/8020)
- `apps/oss2api/` — Node.js 22, OSS2API gateway (ports 8015/8017)
- `apps/ernie-image-turbo/` — Python, image generation server
- `x402/` — Bankr x402 TypeScript handlers, deployed via `bankr x402 deploy`

## Port Map (8010–8022)

| Port | Service | Stack | Notes |
|------|---------|-------|-------|
| 8010 | **api_gateway** | Python (ernie venv) | Public gateway on `192.168.0.11`: `/image/*` → RQDB4AI → local `:18300`, `/pdf/*` → `192.168.0.3:8010/pdf`. user systemd: `url2ai-api-gateway.service` |
| 8011 | **retired public ERNIE port** | — | Do not forward publicly. Clients use `:8010/image/generate`. The old 3090 worker may remain localhost-only until its root unit is disabled. |
| 8012 | **Smithery / nginx SSL proxy** | nginx | Smithery MCP用。`/mcp` → 127.0.0.1:8013 など |
| 8013 | **url2ai-mcp** | Python (FastMCP) | MCP server, localhost only。`apps/url2ai-mcp/`。systemd: `url2ai-mcp.service` |
| 8014 | **finreport** | Python (FastAPI) | 投資レポート生成。`apps/finreport/`。systemd: なし |
| 8015 | **oss2api** | Node.js | OSS2API Bankr x402 endpoint。`apps/oss2api/`。systemd: `oss2api.service` |
| 8016 | **polymarket** | Python (FastAPI) | Polymarket連携。`apps/polymarket/` |
| 8017 | **oss2api-jpyc** | Node.js | OSS2API JPYC x402 gateway (proxies to 8015)。systemd: `oss2api-jpyc.service` |
| 8018 | **(使用中・詳細不明)** | ? | root所有の既存サービスがLISTEN(HTTP/JSONで403応答)。2026-07-17にfxbrain-jpycを置こうとして衝突。**空きではないので使うな** |
| 8019 | **llm-gateway** | Node.js | LLM2API Bankr x402 endpoint (Gemma 4 E4B via Ollama)。systemd: `llm-gateway.service` |
| 8020 | **llm-gateway-jpyc** | Node.js | LLM2API JPYC x402 gateway (proxies to 8019)。systemd: `llm-gateway-jpyc.service` |
| 8021 | **cdp-gateway** | Node.js | OSS2API + LLM2API 統合 CDP x402 gateway。Coinbase Bazaar discovery対応（discoverable:true）。systemd: `cdp-gateway.service` |
| 8022 | **uslideblog** | Node.js | USlideBlog renderer。Marp / PptxGenJS によるMarkdown・HTML・PPTX変換。systemd: `uslideblog.service` |

※ 8000番台は満杯。以降の新規サービスはワークスペース規約どおり**18300番台の空き最若番号**を使う（例: fxbrain-jpyc=18327、`apps/llm-gateway/server-jpyc-fxbrain.js`、systemd: `fxbrain-jpyc.service`）。

### ERNIE / api_gateway の再起動方法

ERNIE本体と公開ゲートウェイはRTX 3080ホスト`192.168.0.11`、RQDB4AIは`192.168.0.3`で起動する。画像生成は必ずRQDB4AIの`.11`専用キューを通し、単一workerで直列化する。外部8011は使用しない。

```bash
ssh -p 2222 192.168.0.11
systemctl --user restart ernie-image-turbo.service url2ai-api-gateway.service
curl -fsS http://192.168.0.11:18300/healthz
curl -fsS http://192.168.0.11:8010/image/healthz
curl -fsS http://192.168.0.11:8010/pdf/healthz
```

0.11のゲートウェイはPDF処理を0.3へ転送するため、ERNIE venvへPDF/OCR依存を重複導入しない。

## JPYC x402 ゲートウェイ（6本）の決済（2026-12-15 作り直し）

- LLM2API(8020)・OSS2API(8017)・FX Brain(18327)・Crypto Brain(18331)・Stock Brain(18349)・URL2AI Brain(18333) は、
  確かめる・送るを **facilitator（127.0.0.1:18375・user unit `kmind-x402`・非公開 repo `/home/kojima/work/kjpycpay`＝Kurage JPYC Pay の `facilitator.mjs`）** に任せる。共通部品は `apps/llm-gateway/jpyc-facilitator.js`。
- JPYC は **新しい住所 `0xE7C3D8C9a439feDe00D2600032D5dB0Be71C3c29`**（電子決済手段）。旧 `0x431D…` に戻さない。
- 受け取る財布は `0xd5d3…1FC4`（`.env.jpyc` の JPYC_PAY_TO）。`JPYC_RELAY_PRIVATE_KEY` はこの財布の鍵で、送金には使わないが JPYC を引き出すのに要るので消さない。
- ガス代は facilitator の中継の財布（`0xb757…aC9A`）。POL が切れると全部の JPYC 決済が止まる。
- 直す前は「署名された額と送り先を確かめていない」穴があった（1 wei で通る・別の住所へ送らせられる）。額・送り先の確認を facilitator から外さない。
- 試験: `/usr/bin/python3 apps/llm-gateway/test_jpyc_gateways.py`（Polygon の写しで6本とも払う・58項目）。
