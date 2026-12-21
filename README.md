# praha-jobs-bot — «бот заявок» і «гейм бот»

Два незалежні Telegram-боти, що безкоштовно працюють на GitHub Actions (публічний репозиторій).

## 📩 Бот заявок — «Віконця та Події Чехія | Заявки»

Приймає заявки для каналів Праги та Брно:
- **гаряче віконце** до майстра краси — публікує в «Віконця Прага» / «Віконця Брно» з хештегами
  (поки в каналі менше 100 підписників — безкоштовно, раз на 5 днів; далі — лише VIP, решта платно через адміна);
- **реклама, захід, гурток** — пояснює умови і пересилає заявку адміну (@post_advertisement_admin).

Код `vikna/`, розклад `.github/workflows/bot.yml` (кожні 5 хв), стан `state/vikna_state.json`.
Секрети: `BOT_TOKEN`, `ADMIN_ID`, `PRAHA_VIKNA_ID`, `PRAHA_DITY_ID`, `BRNO_VIKNA_ID`, `BRNO_DITY_ID`,
за бажанням `VIP_USERS`. Докладно: [`docs/VIKNA_BOT.md`](docs/VIKNA_BOT.md).

## 🎮 Гейм бот — Free Games Hunter (@freegameshunter)

Код `games/`, розклад `.github/workflows/games.yml` (щогодини о :37), стан `state/games_seen.json`,
токен `TELEGRAM_BOT_TOKEN`, пости англійською.

- **Роздачі** (GamerPower): ігри назавжди безкоштовно — Epic, Steam, GOG, Prime, itch.io, IndieGala…
- **Знижки** (CheapShark, Steam): від −75%, рейтинг ≥80% і ≥2000 відгуків; до 3 на день.
- **Дайджест** «Free this week»: щонеділі ~16:00 UTC.

Тест без публікації: Actions → «Гейм бот» → Run workflow → dry_run. Докладно: [`docs/GAME_BOT.md`](docs/GAME_BOT.md).

## Тести
`pip install requests pytest && python -m pytest -q`
