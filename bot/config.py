"""Налаштування пошуковика. Усе, що можна міняти без програмування, — тут."""
import os

# Куди публікувати (публічні юзернейми каналу/групи; можна перевизначити змінними GitHub).
ROBOTA_CHAT = os.getenv("ROBOTA_CHAT", "@pragarobotacz")   # «Прага робота від 250kč»
FUSHKY_CHAT = os.getenv("FUSHKY_CHAT", "@fushkapraga")     # «Прага фушки на вже»

# Підпис під кожним постом.
FOOTER = {
    "robota": "📲 Більше роботи — підпишись і перешли друзям! 👉 t.me/pragarobotacz",
    "fushky": "📲 Більше фушок — підпишись і перешли друзям! 👉 t.me/fushkapraga",
}

# Фільтри оплати.
MIN_HOURLY_ROBOTA = 250   # Kč/год для «Прага робота»
MIN_HOURLY_FUSHKY = 150   # Kč/год для фушок (якщо оплата вказана; без оплати — теж беремо)
HOURS_PER_MONTH = 168     # перерахунок місячної зарплати в погодинну

# Автопереклад чеських оголошень українською (вимкнено — публікуємо мовою оригіналу).
TRANSLATE = False

# Скільки постів за один запуск максимум (щоб не спамити).
MAX_POSTS_PER_RUN = {"robota": 6, "fushky": 6}

# Нічна тиша за празьким часом: бот шукає, але не публікує — знахідки виходять зранку першими.
QUIET_FROM, QUIET_TO = 23, 5

# Свіжість: робота — не старша за 5 днів, фушки — не старші за добу.
MAX_AGE_DAYS = 5
FUSHKA_MAX_AGE_HOURS = 24

# Публічні Telegram-канали з вакансіями (читаються без входу через t.me/s/...).
TG_CHANNELS = [
    "prace_praha",
    "czech_rabota",
    "praga_rabota",
    "rabota_chehia",
    "rabotavprage",
    "rabota_praha",
]

# Telegram-групи (читаються тільки якщо задано TG_API_ID, TG_API_HASH, TG_SESSION — див. README).
TG_GROUPS = [
    "brigada_praha",      # «Приробіток Прага | Brigáda Praha» — живі фушки від людей
    "praha_rabota",
    "prace_v_praze",
    "prahaukraine",
    "robota_chehia",
]

# Автопошук публічних груп і каналів через акаунт Telegram (раз на добу).
TG_SEARCH_QUERIES = [
    "фушки прага", "фушка прага", "робота прага", "работа прага", "подработка прага",
    "підробіток прага", "вакансії прага", "робота чехія", "работа чехия", "фушки чехія",
    "brigáda praha", "brigády praha", "práce praha", "prace praha ukrajinci", "praha job",
]
# Назва знайденого чату має містити місто/країну І тему роботи.
TG_TITLE_PLACE = r"(праг|praha|prague|praze|prag|чех|czech|česk|cesk|\bcz\b)"
TG_TITLE_TOPIC = r"(робот|работ|фушк|brig|pr[áa]c|job|вакан|підробіт|подработ|заробіт|заработ|приробіт)"
TG_MAX_CHATS = 40           # скільки чатів читати максимум
TG_MESSAGES_PER_CHAT = 40   # скільки останніх повідомлень з кожного

# Власні чати — їх ніколи не читаємо як джерело.
OWN_CHATS = {"pragarobotacz", "fushkapraga"}

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "cs,uk;q=0.9,en;q=0.8",
}
