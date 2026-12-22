// Бот заявок «Віконця та Події Чехія | Заявки» (@vikna_podii_cz_bot) — Supabase Edge Function.
// Telegram надсилає кожне повідомлення сюди (webhook), бот відповідає одразу, 24/7.
// Секрет функції: BOT_TOKEN (вставляє власник). Дані — у таблицях vikna_users і vikna_masters.
// Налаштування webhook: відкрити <URL функції>?setup=1 один раз.

const TOKEN = Deno.env.get("BOT_TOKEN") ?? "";
const SB_URL = Deno.env.get("SUPABASE_URL") ?? "";
const SB_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
const API = `https://api.telegram.org/bot${TOKEN}/`;

const ADMIN_ID = "7837875121";
const CHANNELS: Record<string, Record<string, string>> = {
  vikna: { "Прага": "-1006020081980", "Брно": "-1005904249421" },
  dity: { "Прага": "-1005606790620", "Брно": "-1005984583575" },
};
// Чати батьків (групи обговорень каналів «Дитячий клуб») — модерує бот
const GROUPS: Record<string, string> = { "-1005963927692": "Прага", "-1005620452085": "Брно" };
const OUR_USERNAMES = new Set(["vikna_podii_cz_bot", "post_advertisement_admin", "dity_club_praha", "dity_club_brno",
  "vikontsya_praha", "vikontsya_brno", "dity_club_praha_chat", "dity_club_brno_chat"]);
const OUR_CHAT_IDS = new Set([...Object.keys(GROUPS), ...Object.values(CHANNELS).flatMap((c) => Object.values(c))]);
const STRIKES_FOR_MUTE = 3;
const STRIKE_WINDOW = 7 * 24 * 3600 * 1000;
const MUTE_FOR = 24 * 3600; // секунд
const SPAM_RE = /заробіт|заработ|дох[іо]д від|пасивн\S* дох|крипт|bitcoin|біткоїн|usdt|казино|casino|ставк[иі] на спорт|букмек|інвест|инвест|форекс|forex|трейдинг|арбітраж|арбитраж|кредит без|позик|займ|пиш(іть|ите) (мені |мне )?в (лс|особист|личк)|в (лс|личку)|onlyfans|18\+|інтим|интим|знайомств|знакомств|наркот|закладк|вейп|vape|робота з дому|работа на дому|вакансі[яї] .*(дистанц|віддален)|lucky ?jet|aviator/i;
const LINK_RE = /(https?:\/\/|www\.|t\.me\/|telegram\.me\/|telegram\.dog\/|wa\.me\/|bit\.ly\/|joinchat)/i;
const INVITE_RE = /(t\.me\/|telegram\.me\/|telegram\.dog\/|joinchat)/i;
const CLUB_AD_RE = /(запрошу[єю]мо|запрошуємо|набір|набираємо|записуйтесь|записатися|запис на|пробне заняття|перше заняття|абонемент|наш[аі]? (гурток|студі|школ|секці|центр|садоч)|відкрива[єю]мо|акці[яї]|знижк)/i;
// VIP: ID або @username через кому (секрет VIP_USERS, необов'язково)
const VIP = new Set((Deno.env.get("VIP_USERS") ?? "").split(/[,\s]+/).map((x) => x.replace(/^@/, "").toLowerCase()).filter(Boolean));

const CONTACT = "@post_advertisement_admin";
const FREE_LIMIT = 100;
const FREE_EVERY = 5 * 24 * 3600 * 1000;
const SEARCH_EVERY = 24 * 3600 * 1000;
const MAX_MASTERS_SHOWN = 10;
const BOT_LINK = "https://t.me/vikna_podii_cz_bot?start=";
// кнопки під постами в каналах (відкривають бота одразу з потрібним шаблоном)
const KB_VIKNA = { inline_keyboard: [[{ text: "🔥 Подати віконце", url: BOT_LINK + "vikno" }],
  [{ text: "🔎 Шукаю майстра", url: BOT_LINK + "search" }, { text: "💅 Я майстер", url: BOT_LINK + "master" }]] };
const KB_SEARCH = { inline_keyboard: [[{ text: "💅 Я майстер — отримувати такі запити", url: BOT_LINK + "master" }],
  [{ text: "🔎 Теж шукаю майстра", url: BOT_LINK + "search" }]] };
const KB_DITY = { inline_keyboard: [[{ text: "📢 Розмістити захід / гурток", url: BOT_LINK + "paid" }]] };
const MENU_VIKNA = (city: string) => "📩 <b>Як подати оголошення</b>\n\n" +
  "🔥 <b>Майстрам:</b> звільнилося місце? Подайте віконце — воно з'явиться тут за хвилину.\n\n" +
  "🔎 <b>Клієнтам:</b> не знайшли потрібне? Напишіть, кого шукаєте, і майстри вашого району самі вам напишуть.\n\n" +
  `💅 <b>Майстрам:</b> зареєструйтесь у базі, щоб отримувати запити клієнтів свого району (${city}).\n\n` +
  "👇 Оберіть кнопку:";
const MENU_DITY = "📩 <b>Хочете розповісти про свій гурток, садочок чи подію?</b>\n\nНатисніть кнопку нижче — бот прийме заявку.";

// ---------- тексти ----------
const WELCOME = "👋 Вітаємо! Через цього бота ви можете подати оголошення про «віконце» на послуги краси, " +
  "знайти майстра у своєму районі, додатися в базу майстрів або розмістити захід чи гурток " +
  "у каналах Праги та Брно.\n\nОберіть, що хочете зробити 👇";
const BTN_VIKNO = "🔥 Гаряче віконце";
const BTN_SEARCH = "🔎 Шукаю майстра";
const BTN_MASTER = "💅 Я майстер — у базу";
const BTN_PAID = "📢 Реклама / захід / гурток";
const TEMPLATE = "🔥 Скопіюйте шаблон, заповніть і надішліть одним повідомленням:\n\n" +
  "<code>Місто: Прага\nРайон: Прага 2\nПослуга: Манікюр з покриттям\nДата/час: Завтра о 14:30\n" +
  "Ціна зі знижкою: 680 Kč замість 850 Kč\nКонтакт: @ваш_нік або телефон</code>\n\n" +
  "Місто — Прага або Брно. Скасувати: /cancel";
const SEARCH_TEMPLATE = "🔎 Скопіюйте шаблон, заповніть і надішліть одним повідомленням:\n\n" +
  "<code>Місто: Прага\nРайон: Прага 10\nПослуга: Манікюр\nКоли: Завтра після обіду\nКонтакт: @ваш_нік або телефон</code>\n\n" +
  "Я покажу майстрів вашого району, надішлю їм ваш запит і опублікую його в каналі «Віконця» — " +
  "майстри напишуть вам самі. Скасувати: /cancel";
const MASTER_TEMPLATE = "💅 Реєстрація майстра — безкоштовно. Скопіюйте шаблон, заповніть і надішліть:\n\n" +
  "<code>Ім'я/назва: Олена Nails\nМісто: Прага\nРайони: Прага 2, Прага 10\nПослуги: Манікюр, педикюр\n" +
  "Контакт: @ваш_нік, Instagram або телефон</code>\n\n" +
  "Райони — через кому, або «вся Прага» / «все Брно». Клієнти вашого району бачитимуть вас у списку, " +
  "а їхні запити приходитимуть вам сюди в особисті. Скасувати: /cancel";
const PAID_INFO = "💼 Реклама послуг, платних гуртків, садочків і заходів у каналах «Віконця» та «Дитячий клуб» " +
  "(Прага і Брно) — через адміністратора.\n\nНапишіть одним повідомленням, що хочете розмістити: що це, місто, дати, контакт " +
  "(можна з фото). Адміністратор отримає заявку і напише вам з умовами та ціною.\n\n" +
  `Або пишіть одразу: ${CONTACT}\n\nСкасувати: /cancel`;
const PAID_SENT = `✅ Дякуємо! Заявку передано адміністратору, він скоро з вами зв'яжеться. Контакт: ${CONTACT}`;
const OVER_100 = "🎉 У каналі вже понад 100 живих підписників! Безкоштовний тестовий період завершено. " +
  "Вартість розміщення віконця — 150 Kč (або безліміт на місяць — 1 200 Kč). " + `Для оплати напишіть ${CONTACT}`;
const BAD_FORM = "🤔 Не вдалося прочитати оголошення. Потрібні щонайменше поля «Місто» (Прага або Брно), «Послуга», " +
  "«Дата/час» і «Контакт». Скопіюйте шаблон ще раз і заповніть його 👇";
const SEARCH_BAD = "🤔 Не вдалося прочитати запит. Потрібні поля «Місто» (Прага або Брно), «Послуга», «Коли» і «Контакт». " +
  "Скопіюйте шаблон ще раз 👇";
const MASTER_BAD = "🤔 Не вдалося прочитати реєстрацію. Потрібні поля «Ім'я/назва», «Місто» (Прага або Брно), «Райони», " +
  "«Послуги» і «Контакт». Скопіюйте шаблон ще раз 👇";
const NO_MASTERS = "Поки що в базі немає майстрів вашого району з цією послугою — але запит побачать усі майстри каналу.";
const CHOOSE_KIND = "📢 Що хочете розмістити?\n\n" +
  "🆓 <b>Безкоштовний гурток чи навчання для дітей</b> — бот одразу опублікує його в каналі «Дитячий клуб».\n" +
  "💼 <b>Реклама послуг, платний гурток чи захід</b> — заявка піде адміністратору.";
const KB_CHOOSE = { inline_keyboard: [
  [{ text: "🆓 Безкоштовно — Прага", callback_data: "club:Прага" }, { text: "🆓 Безкоштовно — Брно", callback_data: "club:Брно" }],
  [{ text: "💼 Платна реклама / послуга", callback_data: "ad" }]] };
const CLUB_TEMPLATE = (city: string) => `🆓 Безкоштовний гурток чи навчання — одразу з'явиться в каналі «Дитячий клуб ${city}».\n\n` +
  "Надішліть одним повідомленням (можна з фото), наприклад:\n\n" +
  "<code>Назва: Українська школа вихідного дня\nДля кого: діти 6–10 років\nКоли й де: щосуботи о 10:00, Praha 3\n" +
  "Опис: читання, письмо, ігри українською\nКонтакт: @ваш_нік або телефон</code>\n\n" +
  `⚠️ Лише <b>безкоштовні</b> заняття. Платні гуртки й реклама — через ${CONTACT}, інакше пост буде видалено.\n` +
  "Скасувати: /cancel";
const CLUB_BAD = "🤔 Замало інформації. Напишіть, що це, для кого, коли й де і контакт — як у прикладі 👇";
const CANCELLED = "Скасовано. Щоб почати знову — /start";
const UNKNOWN = "Натисніть /start, щоб подати віконце, знайти майстра або подати заявку на рекламу.";
const ERROR = `😔 Не вдалося опублікувати зараз. Заявку передано адміну, він з вами зв'яжеться (${CONTACT}).`;

const FIELDS: Record<string, string> = {
  "місто": "city", "город": "city", "mesto": "city", "město": "city",
  "район": "district", "райони": "district", "районы": "district",
  "послуга": "service", "услуга": "service", "послуги": "service", "услуги": "service",
  "дата/час": "when", "дата": "when", "час": "when", "коли": "when", "дата/время": "when",
  "ціна зі знижкою": "price", "ціна": "price", "цена": "price",
  "контакт": "contact", "запис": "contact", "контакты": "contact",
  "імя/назва": "name", "імя": "name", "назва": "name", "имя": "name", "імя / назва": "name",
};
const SERVICE_TAGS: [RegExp, string][] = [
  [/манік|маник|нігт|ногт|педик|гель/, "манікюр"],
  [/ві[ійї]|ресниц|lash/, "вії"],
  [/бров|брів|брови/, "брови"],
  [/волос|стриж|фарбув|окраш|укладк|перукар|парикмах|кератин/, "волосся"],
  [/масаж|массаж/, "масаж"],
  [/космет|чистк|пілінг|пилинг|обличч|лица/, "косметолог"],
  [/депіл|депил|епіл|эпил|шугар|воск/, "депіляція"],
];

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
async function notifyAdmin(text: string) {
  try { await send(ADMIN_ID, text); } catch (e) { console.log("admin:", e); }
}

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
type M = { user_id: number; name: string; city: string; districts: string[]; district_text: string;
  services: string[]; service: string; contact: string };
const getMasters = (city: string): Promise<M[]> => db(`vikna_masters?city=eq.${encodeURIComponent(city)}&select=*`);
const getMaster = async (id: number): Promise<M | null> => (await db(`vikna_masters?user_id=eq.${id}&select=*`))?.[0] ?? null;
const saveMaster = (m: M) => db("vikna_masters", { method: "POST", body: JSON.stringify(m) });
const deleteMaster = (id: number) => db(`vikna_masters?user_id=eq.${id}`, { method: "DELETE" });
type S = { chat_id: number; user_id: number; count: number; updated: number };
async function addStrike(chat: number, user: number): Promise<number> {
  const rows: S[] = await db(`vikna_strikes?chat_id=eq.${chat}&user_id=eq.${user}&select=*`);
  const now = Date.now();
  const prev = rows?.[0];
  const count = prev && now - prev.updated < STRIKE_WINDOW ? prev.count + 1 : 1;
  await db("vikna_strikes", { method: "POST", body: JSON.stringify({ chat_id: chat, user_id: user, count, updated: now }) });
  return count;
}
const resetStrikes = (chat: number, user: number) =>
  db("vikna_strikes", { method: "POST", body: JSON.stringify({ chat_id: chat, user_id: user, count: 0, updated: Date.now() }) });

// ---------- розбір ----------
const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
function parseFields(text: string): Record<string, string> {
  const f: Record<string, string> = {};
  for (const line of (text ?? "").split("\n")) {
    const i = line.indexOf(":");
    if (i < 0) continue;
    const key = line.slice(0, i).replace(/[^\p{L}\p{N}_/ ]/gu, "").trim().toLowerCase();
    const field = FIELDS[key];
    const val = line.slice(i + 1).trim();
    if (field && val && !(field in f)) f[field] = val.slice(0, 200);
  }
  return f;
}
function normalizeCity(raw: string): string {
  const s = (raw ?? "").toLowerCase();
  if (/праг|prah|prag/.test(s)) return "Прага";
  if (/брн|brn/.test(s)) return "Брно";
  return "";
}
function parseForm(text: string) {
  const f = parseFields(text);
  const city = normalizeCity(f.city);
  if (!city || !f.service || !f.when || !f.contact) return null;
  f.city = city;
  return f;
}
function tag(text: string): string {
  const parts = text.match(/[\p{L}\p{N}_]+/gu) ?? [];
  return parts.length ? "#" + parts.map((p) => p[0].toUpperCase() + p.slice(1)).join("") : "";
}
const serviceTags = (t: string) => SERVICE_TAGS.filter(([re]) => re.test(t.toLowerCase())).map(([, x]) => x);
function districtTag(city: string, d: string) {
  d = (d ?? "").trim();
  if (!d) return "";
  return tag(normalizeCity(d) ? d : `${city} ${d}`).toLowerCase();
}
function hashtags(f: Record<string, string>) {
  const tags = [tag(f.city)];
  if (f.district) {
    const dt = tag(normalizeCity(f.district) ? f.district : `${f.city} ${f.district}`);
    if (dt && !tags.includes(dt)) tags.push(dt);
  }
  for (const t of serviceTags(f.service)) if (!tags.includes(`#${t}`)) tags.push(`#${t}`);
  return tags.join(" ");
}
const ALL_CITY = /(^|[^\p{L}])(вся|все|всі|усі|уся|будь|celá|cela|any|all)([^\p{L}]|$)/iu;
function parseMaster(text: string): Omit<M, "user_id"> | null {
  const f = parseFields(text);
  const city = normalizeCity(f.city);
  if (!city || !f.name || !f.district || !f.service || !f.contact) return null;
  const districts = ALL_CITY.test(f.district)
    ? ["*"]
    : [...new Set(f.district.split(/[,;]/).filter((d) => d.trim()).map((d) => districtTag(city, d)))].sort();
  if (!districts.length) return null;
  return { name: f.name, city, districts, district_text: f.district, services: serviceTags(f.service),
    service: f.service, contact: f.contact };
}
function postText(f: Record<string, string>) {
  const place = f.city + (f.district ? `, ${f.district}` : "");
  const lines = ["🔥 <b>ВІЛЬНЕ ВІКОНЦЕ</b>", `🗓 Коли: ${esc(f.when)}`, `💅 Послуга: ${esc(f.service)}`];
  if (f.price) lines.push(`💰 Ціна: ${esc(f.price)}`);
  lines.push(`📍 Район: ${esc(place)}`, `📲 Запис: ${esc(f.contact)}`, "", hashtags(f), "",
    "📩 Своє віконце — кнопка нижче 👇");
  return lines.join("\n");
}
function searchText(f: Record<string, string>) {
  const place = f.city + (f.district ? `, ${f.district}` : "");
  return ["🔎 <b>ШУКАЮ МАЙСТРА</b>", `💅 Послуга: ${esc(f.service)}`, `🗓 Коли: ${esc(f.when)}`,
    `📍 Район: ${esc(place)}`, `📲 Контакт: ${esc(f.contact)}`, "", hashtags(f) + " #шукаюмайстра", "",
    "💅 Майстри, пишіть напряму! Щоб отримувати такі запити в особисті — кнопка нижче 👇"].join("\n");
}
// deno-lint-ignore no-explicit-any
function who(u: any) {
  const name = esc([u.first_name, u.last_name].filter(Boolean).join(" ") || "без імені");
  return `${name}${u.username ? " @" + u.username : ""} (id <a href="tg://user?id=${u.id}">${u.id}</a>)`;
}
// deno-lint-ignore no-explicit-any
const isVip = (u: any) => VIP.has(String(u.id)) || VIP.has((u.username ?? "").toLowerCase());
const fmt = (ms: number) => new Date(ms).toLocaleString("uk-UA", { timeZone: "Europe/Prague", dateStyle: "short", timeStyle: "short" });

// ---------- сценарії ----------
const menu = (chat: number) => send(chat, WELCOME, { reply_markup: { inline_keyboard: [
  [{ text: BTN_VIKNO, callback_data: "vikno" }], [{ text: BTN_SEARCH, callback_data: "search" }],
  [{ text: BTN_MASTER, callback_data: "master" }], [{ text: BTN_PAID, callback_data: "paid" }],
] } });

// deno-lint-ignore no-explicit-any
async function handleVikno(u: U, user: any, chat: number, text: string) {
  const f = parseForm(text);
  if (!f) { await send(chat, BAD_FORM); await send(chat, TEMPLATE); return; }
  u.mode = "";
  const city = f.city, channel = CHANNELS.vikna[city], body = postText(f);
  let count = 0;
  try { count = Number(await tg("getChatMemberCount", { chat_id: channel })); } catch (e) {
    await notifyAdmin(`⚠️ Не вдалося дізнатися підписників «Віконця ${city}»: ${esc(String(e))}\nЗаявка від ${who(user)}:\n\n${body}`);
    await send(chat, ERROR); return;
  }
  const vip = isVip(user);
  if (count >= FREE_LIMIT && !vip) {
    await send(chat, OVER_100);
    await notifyAdmin(`💰 Заявка на платне віконце (${city}, у каналі ${count} підписників) від ${who(user)}:\n\n${body}`);
    return;
  }
  const now = Date.now();
  if (!vip && now - (u.last_free || 0) < FREE_EVERY) {
    await send(chat, `⏳ Безкоштовно можна публікувати одне віконце раз на 5 днів. Наступне — після ${fmt(u.last_free + FREE_EVERY)}.\n` +
      `Потрібно частіше? Напишіть ${CONTACT}`);
    return;
  }
  try { await tg("sendMessage", { chat_id: channel, text: body, parse_mode: "HTML", disable_web_page_preview: true, reply_markup: KB_VIKNA }); } catch (e) {
    await notifyAdmin(`⚠️ Не вдалося опублікувати у «Віконця ${city}»: ${esc(String(e))}\nЗаявка від ${who(user)}:\n\n${body}`);
    await send(chat, ERROR); return;
  }
  if (!vip) u.last_free = now;
  await send(chat, `✅ Ваше віконце опубліковано в каналі «Віконця ${city}». Дякуємо!`);
  await notifyAdmin(`✅ Опубліковано у «Віконця ${city}» (${vip ? "VIP" : `безкоштовно, у каналі ${count} підписників`}) від ${who(user)}:\n\n${body}`);
}

// Безкоштовний гурток / навчання: публікується одразу в каналі «Дитячий клуб», копія — власнику.
// deno-lint-ignore no-explicit-any
async function handleClub(u: U, user: any, chat: number, msg: any, city: string) {
  const raw = (msg.text ?? msg.caption ?? "").trim();
  if (raw.length < 40) { await send(chat, CLUB_BAD); await send(chat, CLUB_TEMPLATE(city)); return; }
  if (SPAM_RE.test(raw)) { u.mode = ""; await send(chat, `🚫 Таке оголошення не можна опублікувати. Питання — ${CONTACT}`); return; }
  const vip = isVip(user), now = Date.now();
  if (!vip && now - (u.last_free || 0) < FREE_EVERY) {
    u.mode = "";
    await send(chat, `⏳ Безкоштовно можна публікувати раз на 5 днів. Наступне — після ${fmt(u.last_free + FREE_EVERY)}.\n` +
      `Потрібно частіше? Напишіть ${CONTACT}`);
    return;
  }
  u.mode = "";
  const channel = CHANNELS.dity[city];
  const head = `🆓 <b>Безкоштовно</b> · ${city}\n\n`;
  const photo = msg.photo?.length ? msg.photo[msg.photo.length - 1].file_id : null;
  let posted;
  try {
    posted = photo
      ? await tg("sendPhoto", { chat_id: channel, photo, caption: head + esc(raw.slice(0, 950)), parse_mode: "HTML", reply_markup: KB_DITY })
      : await tg("sendMessage", { chat_id: channel, text: head + esc(raw), parse_mode: "HTML", disable_web_page_preview: true, reply_markup: KB_DITY });
  } catch (e) {
    await notifyAdmin(`⚠️ Не вдалося опублікувати гурток у «Дитячий клуб ${city}»: ${esc(String(e))}\nВід ${who(user)}:\n\n${esc(raw)}`);
    await send(chat, ERROR); return;
  }
  if (!vip) u.last_free = now;
  await send(chat, `✅ Опубліковано в каналі «Дитячий клуб ${city}». Дякуємо!`);
  await notifyAdmin(`🆓 Безкоштовний гурток опубліковано в «Дитячий клуб ${city}» (пост ${posted.message_id}) від ${who(user)}:\n\n${esc(raw)}\n\n` +
    "Якщо це насправді платна реклама — видаліть пост у каналі.");
}

// deno-lint-ignore no-explicit-any
async function handleSearch(u: U, user: any, chat: number, text: string) {
  const f = parseForm(text);
  if (!f) { await send(chat, SEARCH_BAD); await send(chat, SEARCH_TEMPLATE); return; }
  u.mode = "";
  const now = Date.now();
  if (!isVip(user) && now - (u.last_search || 0) < SEARCH_EVERY) {
    await send(chat, `⏳ Безкоштовно можна подати один запит на добу. Наступний — після ${fmt(u.last_search + SEARCH_EVERY)}.`);
    return;
  }
  const body = searchText(f);
  const wantD = districtTag(f.city, f.district ?? ""), wantS = serviceTags(f.service);
  const found = (await getMasters(f.city)).filter((m) =>
    m.user_id !== user.id &&
    (!wantD || m.districts.includes("*") || m.districts.includes(wantD)) &&
    (!wantS.length || !m.services.length || m.services.some((s) => wantS.includes(s)))
  ).sort((a, b) => Number(a.districts.includes("*")) - Number(b.districts.includes("*")));
  if (found.length) {
    const lines = ["👩‍🎨 <b>Майстри вашого району:</b>", ...found.slice(0, MAX_MASTERS_SHOWN).map((m) =>
      `• <b>${esc(m.name)}</b> — ${esc(m.service)} (${esc(m.district_text)})\n  📲 ${esc(m.contact)}`)];
    if (found.length > MAX_MASTERS_SHOWN) lines.push(`…і ще ${found.length - MAX_MASTERS_SHOWN}. Вони також отримали ваш запит.`);
    await send(chat, lines.join("\n"));
  } else await send(chat, NO_MASTERS);
  let sent = 0;
  for (const m of found) {
    try { await send(m.user_id, "🔔 <b>Новий запит клієнта у вашому районі</b>\n\n" + body); sent++; } catch (e) { console.log("master:", e); }
  }
  let posted = false;
  try { await tg("sendMessage", { chat_id: CHANNELS.vikna[f.city], text: body, parse_mode: "HTML", disable_web_page_preview: true, reply_markup: KB_SEARCH }); posted = true; }
  catch (e) { await notifyAdmin(`⚠️ Не вдалося опублікувати запит у «Віконця ${f.city}»: ${esc(String(e))}`); }
  u.last_search = now;
  if (posted) await send(chat, `📣 Ваш запит опубліковано в каналі «Віконця ${f.city}»${sent ? `, майстрам надіслано: ${sent}` : ""}. Майстри напишуть вам на вказаний контакт.`);
  else if (sent) await send(chat, `✅ Запит надіслано майстрам вашого району: ${sent}.`);
  await notifyAdmin(`🔎 Запит «шукаю майстра» від ${who(user)} (майстрам: ${sent}, у канал: ${posted ? "так" : "ні"}):\n\n${body}`);
}

// deno-lint-ignore no-explicit-any
async function handleMaster(u: U, user: any, chat: number, text: string) {
  const m = parseMaster(text);
  if (!m) { await send(chat, MASTER_BAD); await send(chat, MASTER_TEMPLATE); return; }
  const isNew = !(await getMaster(user.id));
  await saveMaster({ user_id: user.id, ...m });
  u.mode = "";
  await send(chat, `✅ Вас додано в базу майстрів (${m.city}: ${esc(m.district_text)}). Запити клієнтів вашого району ` +
    `приходитимуть сюди.\nОновити дані — знову натисніть «${BTN_MASTER}» у /start. Видалитися з бази — /delete_master`);
  await notifyAdmin(`💅 ${isNew ? "Новий майстер" : "Майстер оновив дані"}: ${who(user)}\n` +
    `${esc(m.name)} — ${esc(m.service)}, ${m.city}: ${esc(m.district_text)}, ${esc(m.contact)}`);
}

// deno-lint-ignore no-explicit-any
function violation(msg: any, members: number): { reason: string; club?: boolean } | null {
  const text = `${msg.text ?? ""}\n${msg.caption ?? ""}`;
  const ents = [...(msg.entities ?? []), ...(msg.caption_entities ?? [])];
  const origin = msg.forward_origin;
  if (origin && (origin.type === "channel" || origin.type === "chat")) {
    const id = String(origin.chat?.id ?? origin.sender_chat?.id ?? "");
    if (!OUR_CHAT_IDS.has(id)) return { reason: "пересилання з чужих каналів і груп" };
  }
  if (SPAM_RE.test(text)) return { reason: "спам / реклама заробітку, крипти, казино тощо" };
  const foreignMention = ents.some((e) => e.type === "mention" &&
    !OUR_USERNAMES.has(text.slice(e.offset + 1, e.offset + e.length).toLowerCase()));
  const club = CLUB_AD_RE.test(text);
  if (club) return { reason: `реклама в чаті заборонена (безкоштовні гуртки — через бота, платна реклама — через ${CONTACT})`, club: true };
  if (INVITE_RE.test(text) && !/t\.me\/(vikna_podii_cz_bot|dity_club_|vikontsya_)/i.test(text)) return { reason: "посилання на чужі канали й чати" };
  const hasLink = LINK_RE.test(text) || ents.some((e) => e.type === "url" || e.type === "text_link");
  if (hasLink) return { reason: "посилання в чаті заборонені" };
  if (foreignMention) return { reason: "згадки чужих каналів/акаунтів" };
  return null;
}

// deno-lint-ignore no-explicit-any
async function moderate(msg: any) {
  const chat = msg.chat.id, city = GROUPS[String(chat)];
  if (msg.new_chat_members || msg.left_chat_member) {   // «Х приєднався / вийшов»
    try { await tg("deleteMessage", { chat_id: chat, message_id: msg.message_id }); } catch { /* ignore */ }
    return;
  }
  if (msg.is_automatic_forward) return;                     // пост каналу, що прийшов в обговорення
  if (msg.sender_chat && OUR_CHAT_IDS.has(String(msg.sender_chat.id))) return;   // від імені каналу / анонімний адмін
  const user = msg.from;
  if (!user || user.is_bot) return;
  const text = (msg.text ?? "").trim();
  if (text.startsWith("/")) {
    const cmd = text.split(/\s/)[0].split("@")[0].toLowerCase();
    if (cmd === "/rules" && String(user.id) === ADMIN_ID) {
      try { await tg("deleteMessage", { chat_id: chat, message_id: msg.message_id }); } catch { /* ignore */ }
      try { await postRules(chat, city); } catch (e) { console.log("rules:", e); }
    }
    return;
  }
  let members = 0;
  try { members = Number(await tg("getChatMemberCount", { chat_id: chat })); } catch { /* ignore */ }
  const v = violation(msg, members);
  if (!v) return;
  try {
    const st = (await tg("getChatMember", { chat_id: chat, user_id: user.id })).status;
    if (st === "creator" || st === "administrator") return;
  } catch { /* ignore */ }
  try { await tg("deleteMessage", { chat_id: chat, message_id: msg.message_id }); } catch (e) { console.log("delete:", e); return; }
  const n = await addStrike(chat, user.id);
  const name = user.username ? "@" + user.username : esc(user.first_name ?? "учасник");
  if (n >= STRIKES_FOR_MUTE) {
    try {
      await tg("restrictChatMember", { chat_id: chat, user_id: user.id, until_date: Math.floor(Date.now() / 1000) + MUTE_FOR,
        permissions: { can_send_messages: false } });
      await send(chat, `🔇 ${name} не може писати в чаті 1 добу: ${STRIKES_FOR_MUTE} порушення правил.`, { disable_notification: true });
      await notifyAdmin(`🔇 Чат батьків ${city}: ${who(user)} — мовчання на добу (${STRIKES_FOR_MUTE} порушення). Останнє: ${v.reason}`);
    } catch (e) { console.log("restrict:", e); }
    await resetStrikes(chat, user.id);
    return;
  }
  const extra = v.club ? "\n📢 Безкоштовний гурток — через кнопку нижче." : "";
  await send(chat, `🧹 ${name}, повідомлення видалено: ${v.reason}. Порушення ${n}/${STRIKES_FOR_MUTE} — після ${STRIKES_FOR_MUTE}-го буде доба мовчання.${extra}`,
    { disable_notification: true, ...(v.club ? { reply_markup: KB_DITY } : {}) });
}

// Видаляє старі закріплені правила (пост бота, що починається з «📌 Правила») і публікує й закріплює нові.
async function postRules(gid: string | number, city: string) {
  try {
    const info = await tg("getChat", { chat_id: gid });
    const old = info?.pinned_message;
    if (old && (old.text ?? "").startsWith("📌 Правила")) {
      try { await tg("deleteMessage", { chat_id: gid, message_id: old.message_id }); } catch (e) { console.log("del old rules:", e); }
    }
  } catch (e) { console.log("getChat:", e); }
  const m = await send(gid, RULES(city), { reply_markup: KB_DITY, disable_notification: true });
  await tg("pinChatMessage", { chat_id: gid, message_id: m.message_id, disable_notification: true });
}

const RULES = (city: string) => `📌 <b>Правила чату батьків ${city}</b>\n\n` +
  "✅ Питайте й радьте: гуртки, садочки, лікарі, куди піти з дітьми.\n" +
  "🚫 Без спаму, посилань на чужі канали, пересилань з інших чатів, «заробітку», крипти, казино.\n" +
  "🎨 Безкоштовні гуртки й навчання — публікуйте через бота (кнопка нижче).\n" +
  `💼 Реклама послуг і платних гуртків — через адміна ${CONTACT}.\n` +
  `🤖 Бот-модератор видаляє порушення; після ${STRIKES_FOR_MUTE} порушень — доба мовчання.\n\n` +
  `📅 Афіша: @dity_club_${city === "Прага" ? "praha" : "brno"}`;

// deno-lint-ignore no-explicit-any
async function handleUpdate(upd: any) {
  const cq = upd.callback_query;
  if (cq) {
    const user = cq.from, chat = cq.message.chat.id;
    try { await tg("answerCallbackQuery", { callback_query_id: cq.id }); } catch { /* ignore */ }
    const u = await getUser(user.id);
    if (cq.data === "vikno") { u.mode = "vikno"; await send(chat, TEMPLATE); }
    else if (cq.data === "paid") { u.mode = ""; await send(chat, CHOOSE_KIND, { reply_markup: KB_CHOOSE }); }
    else if (cq.data === "ad") { u.mode = "paid"; await send(chat, PAID_INFO); }
    else if (cq.data === "club:Прага" || cq.data === "club:Брно") { u.mode = cq.data; await send(chat, CLUB_TEMPLATE(cq.data.slice(5))); }
    else if (cq.data === "search") { u.mode = "search"; await send(chat, SEARCH_TEMPLATE); }
    else if (cq.data === "master") {
      u.mode = "master";
      const m = await getMaster(user.id);
      if (m) await send(chat, `Ви вже в базі: <b>${esc(m.name)}</b> — ${esc(m.service)}, ${m.city}: ${esc(m.district_text)}. ` +
        "Надішліть шаблон ще раз, щоб оновити, або /delete_master, щоб видалитися.");
      await send(chat, MASTER_TEMPLATE);
    }
    await saveUser(u);
    return;
  }
  const msg = upd.message;
  if (msg && GROUPS[String(msg.chat?.id)]) { await moderate(msg); return; }
  if (!msg || msg.chat?.type !== "private" || !msg.from) return;
  const user = msg.from, chat = msg.chat.id;
  const text = (msg.text ?? "").trim();
  const u = await getUser(user.id);
  const cmd = text.startsWith("/") ? text.split(/\s/)[0].split("@")[0].toLowerCase() : "";
  const arg = cmd === "/start" ? (text.split(/\s+/)[1] ?? "") : "";
  if (cmd === "/start" && arg === "vikno") { u.mode = "vikno"; await send(chat, TEMPLATE); }
  else if (cmd === "/start" && arg === "search") { u.mode = "search"; await send(chat, SEARCH_TEMPLATE); }
  else if (cmd === "/start" && arg === "master") { u.mode = "master"; await send(chat, MASTER_TEMPLATE); }
  else if (cmd === "/start" && arg === "paid") { u.mode = ""; await send(chat, CHOOSE_KIND, { reply_markup: KB_CHOOSE }); }
  else if (cmd === "/start") { u.mode = ""; await menu(chat); }
  else if (cmd === "/post_rules" && String(user.id) === ADMIN_ID) {
    // лише власник: опублікувати й закріпити правила в чатах батьків
    const done: string[] = [];
    for (const [gid, city] of Object.entries(GROUPS)) {
      try {
        await postRules(gid, city);
        done.push(`✅ Чат батьків ${city}: старі правила видалено, нові опубліковано й закріплено`);
      } catch (e) { done.push(`⚠️ Чат батьків ${city}: ${esc(String(e))}`); }
    }
    await send(chat, done.join("\n"));
  }
  else if (cmd === "/post_menu" && String(user.id) === ADMIN_ID) {
    // лише власник: опублікувати пости з кнопками в 4 канали (закріплює власник вручну)
    const done: string[] = [];
    for (const city of ["Прага", "Брно"]) {
      for (const [kind, text, kb] of [["vikna", MENU_VIKNA(city), KB_VIKNA], ["dity", MENU_DITY, KB_DITY]] as const) {
        try {
          const m = await tg("sendMessage", { chat_id: CHANNELS[kind][city], text, parse_mode: "HTML", reply_markup: kb });
          done.push(`✅ ${kind}/${city}: пост ${m.message_id}`);
        } catch (e) { done.push(`⚠️ ${kind}/${city}: ${esc(String(e))}`); }
      }
    }
    await send(chat, done.join("\n") + "\n\nЗакріпіть ці пости в каналах (бот не має права закріплювати).");
  }
  else if (cmd === "/cancel") { u.mode = ""; await send(chat, CANCELLED); }
  else if (cmd === "/delete_master") { u.mode = ""; await deleteMaster(user.id); await send(chat, "Вас видалено з бази майстрів."); }
  else if (u.mode === "vikno") await handleVikno(u, user, chat, text || msg.caption || "");
  else if (u.mode === "search") await handleSearch(u, user, chat, text);
  else if (u.mode === "master") await handleMaster(u, user, chat, text);
  else if ((u.mode ?? "").startsWith("club:")) await handleClub(u, user, chat, msg, u.mode.slice(5));
  else if (u.mode === "paid") {
    await notifyAdmin(`📢 Нова заявка на рекламу / захід / гурток від ${who(user)} 👇`);
    try { await tg("forwardMessage", { chat_id: ADMIN_ID, from_chat_id: chat, message_id: msg.message_id }); } catch (e) {
      await notifyAdmin(`Не вдалося переслати: ${esc(String(e))}\nТекст: ${esc(msg.text ?? msg.caption ?? "(без тексту)")}`);
    }
    u.mode = "";
    await send(chat, PAID_SENT);
  } else if (text && parseForm(text)) await handleVikno(u, user, chat, text);
  else await send(chat, UNKNOWN);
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
      const chans: string[] = [];
      for (const [k, v] of Object.entries(CHANNELS)) for (const [city, id] of Object.entries(v)) {
        try { chans.push(`${k}/${city}: ${await tg("getChatMemberCount", { chat_id: id })}`); } catch (e) { chans.push(`${k}/${city}: ${e}`); }
      }
      return new Response(`setWebhook: ${r}\nurl: ${info.url}\npending: ${info.pending_update_count}\n${chans.join("\n")}`,
        { headers: { "content-type": "text/plain; charset=utf-8" } });
    }
    return new Response("ok");
  }
  if (req.headers.get("x-telegram-bot-api-secret-token") !== await secret()) return new Response("forbidden", { status: 403 });
  try { await handleUpdate(await req.json()); } catch (e) { console.log("update error:", e); }
  return new Response("ok");
});
