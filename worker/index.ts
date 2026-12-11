// 瀏覽次數計數：/api/views 由這支 Worker 處理，其他網址照常由靜態檔回應。
// POST /api/views {"path": "/docs/life/170330/"} → 記一次瀏覽，回傳 {count, total}
// GET  /api/views?path=...                       → 只讀取，回傳 {count, total}
// 同一位訪客（IP＋瀏覽器）同一天重複看同一頁只算一次；爬蟲不計。

import { DOC_CATEGORY_SLUGS } from "../src/utils/doc-slugs";

interface Env {
  DB: D1Database;
  ASSETS: Fetcher;
}

const BOT_UA = /bot|crawl|spider|slurp|headless|preview|facebookexternalhit|lighthouse|monitor|curl|wget|python|httpclient/i;

let schemaReady: Promise<unknown> | null = null;
function ensureSchema(db: D1Database) {
  schemaReady ??= db.batch([
    db.prepare("CREATE TABLE IF NOT EXISTS views (path TEXT PRIMARY KEY, count INTEGER NOT NULL DEFAULT 0)"),
    db.prepare("CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, day TEXT NOT NULL)"),
    db.prepare("CREATE INDEX IF NOT EXISTS seen_day ON seen(day)"),
  ]).catch((err) => {
    schemaReady = null; // 下次再試
    throw err;
  });
  return schemaReady;
}

// 只接受站內頁面路徑，統一成結尾有斜線的形式
function normalizePath(raw: unknown): string | null {
  if (typeof raw !== "string" || raw.length > 200) return null;
  let p: string;
  try {
    p = decodeURI(raw.split(/[?#]/)[0]);
  } catch {
    return null;
  }
  if (!p.startsWith("/") || p.startsWith("/api/") || p.includes("..")) return null;
  if (!/^[\p{L}\p{N}\/_.-]+$/u.test(p)) return null;
  if (/\.[a-z0-9]+$/i.test(p)) return null; // 檔案（圖片、xml 等）不算
  return p.endsWith("/") ? p : `${p}/`;
}

async function sha256(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function readCounts(db: D1Database, path: string) {
  const [row, total] = await db.batch<{ n: number | null }>([
    db.prepare("SELECT count AS n FROM views WHERE path = ?").bind(path),
    db.prepare("SELECT SUM(count) AS n FROM views"),
  ]);
  return { count: row.results[0]?.n ?? 0, total: total.results[0]?.n ?? 0 };
}

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

async function handleViews(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
  await ensureSchema(env.DB);
  const url = new URL(request.url);

  if (request.method === "GET") {
    const path = normalizePath(url.searchParams.get("path") ?? "/");
    if (!path) return json({ error: "bad path" }, 400);
    return json(await readCounts(env.DB, path));
  }

  if (request.method !== "POST") return json({ error: "method not allowed" }, 405);

  // 只接受本站頁面送來的請求
  const origin = request.headers.get("Origin");
  if (origin && origin !== url.origin) return json({ error: "forbidden" }, 403);

  let body: { path?: unknown };
  try {
    body = await request.json();
  } catch {
    return json({ error: "bad request" }, 400);
  }
  const path = normalizePath(body.path);
  if (!path) return json({ error: "bad path" }, 400);

  const ua = request.headers.get("User-Agent") ?? "";
  if (!BOT_UA.test(ua)) {
    const day = new Date().toISOString().slice(0, 10);
    const ip = request.headers.get("CF-Connecting-IP") ?? "";
    const key = await sha256(`${day}|${ip}|${ua}|${path}`);
    const seen = await env.DB.prepare("INSERT OR IGNORE INTO seen (key, day) VALUES (?, ?)").bind(key, day).run();
    if (seen.meta.changes > 0) {
      // 第一次記這個路徑時，確認它真的是站上的頁面，免得被灌進假網址
      const exists = await env.DB.prepare("SELECT 1 FROM views WHERE path = ?").bind(path).first();
      let ok = !!exists;
      if (!ok) {
        const page = await env.ASSETS.fetch(new URL(encodeURI(path), url.origin), { method: "HEAD" });
        ok = page.status === 200;
      }
      if (ok) {
        await env.DB.prepare(
          "INSERT INTO views (path, count) VALUES (?, 1) ON CONFLICT(path) DO UPDATE SET count = count + 1"
        ).bind(path).run();
      }
      // 偶爾清掉前幾天的去重紀錄
      if (Math.random() < 0.02) {
        ctx.waitUntil(env.DB.prepare("DELETE FROM seen WHERE day < ?").bind(day).run());
      }
    }
  }
  return json(await readCounts(env.DB, path));
}

function legacyDocRedirect(url: URL): string | null {
  if (!url.pathname.startsWith("/docs/")) return null;
  let path: string;
  try {
    path = decodeURIComponent(url.pathname);
  } catch {
    return null;
  }
  const [, , category, ...rest] = path.split("/");
  const slug = DOC_CATEGORY_SLUGS[category];
  if (!slug) return null;
  const target = new URL(url);
  target.pathname = ["", "docs", slug, ...rest].join("/");
  return target.toString();
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);

    // 舊的中文分類網址（例如 /docs/生活/170330/）永久轉到英文網址（/docs/life/170330/）
    const old = legacyDocRedirect(url);
    if (old) return Response.redirect(old, 301);

    if (url.pathname === "/api/views") {
      try {
        return await handleViews(request, env, ctx);
      } catch (err) {
        return json({ error: "unavailable" }, 503);
      }
    }
    return env.ASSETS.fetch(request);
  },
} satisfies ExportedHandler<Env>;
