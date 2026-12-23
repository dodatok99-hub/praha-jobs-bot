// @vikna_podii_cz_bot — помічник погодження відповідей у Threads для VinPass (@vinpass.eu).
// Supabase Edge Function (webhook Telegram). Попередня версія (бот заявок «Віконця») — в історії git.
//
// Як працює (усе лише від власника, ADMIN_ID, в особистому чаті з ботом):
//   /draft            — заплановане завдання Claude (через Telegram Web власника) надсилає чернетку:
//                         /draft
//                         URL: https://www.threads.com/@автор/post/...
//                         Автор: @автор
//                         Пост: текст чужого поста (коротко)
//                         Відповідь:
//                         текст відповіді (можна кілька рядків)
//                       бот зберігає її і показує власнику картку з кнопками ✅ / ✏️ / ❌.
//   ✅ Опублікувати   — статус approved; ✏️ — власник надсилає свій варіант (теж approved); ❌ — rejected.
//   /approved         — список погоджених, ще не опублікованих (для запланованого завдання).
//   /posted <id> [url]— позначити опублікованою.
//   /drafts           — короткий підсумок за статусами.
// Секрет функції: BOT_TOKEN (вставляє власник). Таблиці: vikna_users (режим), vikna_drafts (чернетки).
// Налаштування webhook: відкрити <URL функції>?setup=1 один раз.

const TOKEN = Deno.env.get("BOT_TOKEN") ?? "";
const SB_URL = Deno.env.get("SUPABASE_URL") ?? "";
const SB_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
const API = `https://api.telegram.org/bot${TOKEN}/`;
const ADMIN_ID = "7837875121";

const CLOSED = "Цей бот більше не приймає оголошень. Дякуємо! 🙏";

// ---------- Telegram ----------
async function tg(method: string, params: Record<string, unknown>) {
  const r = await fetch(API + method, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(params),
  });
  const d = await r.json();
  if (!d.ok) throw new Error(`${method}: ${d.description}`);
  return d.result;
}
const send = (chat_id: string | number, text: string, extra: Record<string, unknown> = {}) =>
  tg("sendMessage", { chat_id, text, parse_mode: "HTML", disable_web_page_preview: true, ...extra });
const esc = (s: string) => (s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

// ---------- база (PostgREST) ----------
async function db(path: string, init: RequestInit = {}) {
  const r = await fetch(`${SB_URL}/rest/v1/${path}`, {
    ...init,
    headers: {
      apikey: SB_KEY, authorization: `Bearer ${SB_KEY}`, "content-type": "application/json",
      prefer: "resolution=merge-duplicates,return=representation", ...(init.headers ?? {}),
    },
  });
  if (!r.ok) throw new Error(`db ${path}: ${r.status} ${await r.text()}`);
  const t = await r.text();
  return t ? JSON.parse(t) : null;
}
type U = { id: number; mode: string; last_free: number; last_search: number };
async function getUser(id: number): Promise<U> {
  const rows = await db(`vikna_users?id=eq.${id}&select=*`);
  return rows?.[0] ?? { id, mode: "", last_free: 0, last_search: 0 };
}
const saveUser = (u: U) => db("vikna_users", { method: "POST", body: JSON.stringify(u) });

type D = { id: number; created: number; thread_url: string; author: string; thread_text: string;
  reply: string; final: string; status: string; posted_url: string };
const getDraft = async (id: number): Promise<D | null> => (await db(`vikna_drafts?id=eq.${id}&select=*`))?.[0] ?? null;
const patchDraft = (id: number, p: Partial<D>) =>
  db(`vikna_drafts?id=eq.${id}`, { method: "PATCH", body: JSON.stringify(p) });

// ---------- розбір чернетки ----------
function parseDraft(text: string) {
  const body = text.replace(/^\/draft(@\w+)?\s*/i, "");
  const lines = body.split("\n");
  const f: Record<string, string> = {};
  let i = 0;
  for (; i < lines.length; i++) {
    const m = lines[i].match(/^\s*(URL|Автор|Пост|Відповідь)\s*:\s*(.*)$/i);
    if (!m) continue;
    const key = m[1].toLowerCase();
    if (key === "відповідь") { f.reply = [m[2], ...lines.slice(i + 1)].join("\n").trim(); break; }
    f[key] = m[2].trim();
  }
  if (!f.url || !/^https?:\/\//.test(f.url) || !f.reply) return null;
  return { thread_url: f.url, author: f["автор"] ?? "", thread_text: (f["пост"] ?? "").slice(0, 600), reply: f.reply.slice(0, 500) };
}

const card = (d: D) =>
  `🧵 <b>Тред #${d.id}</b>${d.author ? ` · ${esc(d.author)}` : ""}\n` +
  (d.thread_text ? `<i>${esc(d.thread_text)}</i>\n` : "") +
  `🔗 ${esc(d.thread_url)}\n\n💬 <b>Відповідь (${d.reply.length}/500):</b>\n${esc(d.reply)}`;
const kb = (id: number) => ({ inline_keyboard: [[
  { text: "✅ Опублікувати", callback_data: `dok:${id}` },
  { text: "✏️ Виправити", callback_data: `ded:${id}` },
  { text: "❌", callback_data: `dno:${id}` },
]] });

// deno-lint-ignore no-explicit-any
async function handleUpdate(upd: any) {
  const cq = upd.callback_query;
  if (cq) {
    try { await tg("answerCallbackQuery", { callback_query_id: cq.id }); } catch { /* ignore */ }
    if (String(cq.from.id) !== ADMIN_ID) return;
    const m = String(cq.data ?? "").match(/^d(ok|ed|no):(\d+)$/);
    if (!m) return;
    const id = Number(m[2]), chat = cq.message.chat.id, mid = cq.message.message_id;
    const d = await getDraft(id);
    if (!d) { await send(chat, `Чернетку #${id} не знайдено.`); return; }
    const mark = async (label: string) => {
      try { await tg("editMessageReplyMarkup", { chat_id: chat, message_id: mid, reply_markup: { inline_keyboard: [] } }); } catch { /* ignore */ }
      await send(chat, label, { reply_to_message_id: mid });
    };
    if (m[1] === "ok") { await patchDraft(id, { status: "approved", final: d.reply }); await mark(`✅ #${id} погоджено — опублікую при наступному запуску.`); }
    else if (m[1] === "no") { await patchDraft(id, { status: "rejected" }); await mark(`❌ #${id} відхилено.`); }
    else {
      const u = await getUser(cq.from.id); u.mode = `edit:${id}`; await saveUser(u);
      await send(chat, `✏️ Надішліть свій варіант відповіді на тред #${id} одним повідомленням (до 500 знаків). Скасувати: /cancel`,
        { reply_to_message_id: mid });
    }
    return;
  }

  const msg = upd.message;
  if (!msg || msg.chat?.type !== "private" || !msg.from) return;
  const user = msg.from, chat = msg.chat.id;
  const text = (msg.text ?? "").trim();
  if (String(user.id) !== ADMIN_ID) { await send(chat, CLOSED); return; }

  const u = await getUser(user.id);
  const cmd = text.startsWith("/") ? text.split(/\s/)[0].split("@")[0].toLowerCase() : "";

  if (cmd === "/draft") {
    const p = parseDraft(text);
    try { await tg("deleteMessage", { chat_id: chat, message_id: msg.message_id }); } catch { /* ignore */ }
    if (!p) { await send(chat, "⚠️ Чернетку не прочитано: потрібні рядки «URL:» і «Відповідь:»."); return; }
    const dup = await db(`vikna_drafts?thread_url=eq.${encodeURIComponent(p.thread_url)}&select=id`);
    if (dup?.length) { await send(chat, `ℹ️ На цей тред уже є чернетка #${dup[0].id}.`); return; }
    const [d] = await db("vikna_drafts", { method: "POST", body: JSON.stringify({ ...p, created: Date.now(), status: "new", final: "", posted_url: "" }) });
    await send(chat, card(d), { reply_markup: kb(d.id) });
  } else if (cmd === "/approved") {
    const rows: D[] = await db("vikna_drafts?status=eq.approved&select=*&order=id.asc");
    if (!rows?.length) { await send(chat, "APPROVED: 0"); return; }
    // простий текст без HTML — його читає заплановане завдання
    const parts = rows.map((d) => `#${d.id}\nURL: ${d.thread_url}\nТЕКСТ:\n${d.final || d.reply}`);
    await tg("sendMessage", { chat_id: chat, text: `APPROVED: ${rows.length}\n\n` + parts.join("\n———\n"), disable_web_page_preview: true });
  } else if (cmd === "/posted") {
    const [, idS, url] = text.split(/\s+/);
    const id = Number(idS);
    if (!id) { await send(chat, "Формат: /posted <номер> [посилання]"); return; }
    await patchDraft(id, { status: "posted", posted_url: url ?? "" });
    try { await tg("deleteMessage", { chat_id: chat, message_id: msg.message_id }); } catch { /* ignore */ }
    await send(chat, `📤 #${id} опубліковано в Threads.${url ? `\n${esc(url)}` : ""}`);
  } else if (cmd === "/drafts") {
    const rows: D[] = await db("vikna_drafts?select=status");
    const c: Record<string, number> = {};
    for (const r of rows ?? []) c[r.status] = (c[r.status] ?? 0) + 1;
    await send(chat, `🧵 Чернетки: нові ${c.new ?? 0} · погоджені ${c.approved ?? 0} · опубліковані ${c.posted ?? 0} · відхилені ${c.rejected ?? 0}`);
  } else if (cmd === "/cancel") {
    u.mode = ""; await send(chat, "Скасовано.");
  } else if (cmd === "/start") {
    u.mode = "";
    await send(chat, "🧵 Помічник Threads для VinPass.\nСюди приходять чернетки відповідей — натискайте ✅ / ✏️ / ❌.\n/drafts — підсумок.");
  } else if ((u.mode ?? "").startsWith("edit:") && text) {
    const id = Number(u.mode.slice(5));
    if (text.length > 500) { await send(chat, `⚠️ ${text.length} знаків, а в Threads максимум 500. Скоротіть і надішліть ще раз.`); return; }
    await patchDraft(id, { status: "approved", final: text });
    u.mode = "";
    await send(chat, `✅ #${id}: збережено ваш варіант — опублікую при наступному запуску.`);
  } else {
    await send(chat, "Команди: /drafts — підсумок. Чернетки приходять самі.");
  }
  await saveUser(u);
}

async function secret(): Promise<string> {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("vikna-webhook:" + TOKEN));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 48);
}

Deno.serve(async (req) => {
  const url = new URL(req.url);
  if (!TOKEN) return new Response("BOT_TOKEN не задано (Edge Functions → Secrets)", { status: 500 });
  if (req.method === "GET") {
    if (url.searchParams.get("setup") === "1") {
      const hook = `${SB_URL}/functions/v1/vikna-bot`;
      const r = await tg("setWebhook", { url: hook, secret_token: await secret(),
        allowed_updates: ["message", "callback_query"], drop_pending_updates: false });
      const info = await tg("getWebhookInfo", {});
      return new Response(`setWebhook: ${r}\nurl: ${info.url}\npending: ${info.pending_update_count}`,
        { headers: { "content-type": "text/plain; charset=utf-8" } });
    }
    return new Response("ok");
  }
  if (req.headers.get("x-telegram-bot-api-secret-token") !== await secret()) return new Response("forbidden", { status: 403 });
  try { await handleUpdate(await req.json()); } catch (e) { console.log("update error:", e); }
  return new Response("ok");
});
