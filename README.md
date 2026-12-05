# Tartib AI

An Uzbek-language Telegram bot for reminders and daily expenses. Send a text or voice message about lunch and a taxi ride, and the bot can turn it into two expense records. Open the wallet to see the total and the share spent on each category.

| Voice messages and menu | Wallet report |
| --- | --- |
| ![The bot turns an Uzbek voice message into text](docs/screenshots/ovoz-va-menyu.png) | ![The wallet groups food and transport costs](docs/screenshots/hamyon.png) |

## Try it in Telegram

| Send | What happens |
| --- | --- |
| `Ertaga onamga qo‘ng‘iroq qilish` (call my mother tomorrow) | The bot asks for a time. Reply with `10:30` to set the reminder. |
| `Kecha 13:00 da tushlikka 35 ming sarfladim` (I spent 35,000 on lunch yesterday) | The bot records the amount under food. |
| `/hamyon` | See today's total and the ten latest entries. |
| `/reja` | See up to twenty upcoming reminders. |

The bot uses Tashkent time (UTC+5) and amounts in Uzbek som. It accepts up to twenty entries in one message. Voice messages can be up to 90 seconds long and 5 MB in size.

## Run the bot

Use 64-bit Python 3.11 or later. Get a Telegram bot token from [BotFather](https://t.me/BotFather). For text only, run `python bot.py` and enter the token when asked.

For voice support on Windows, run these commands in the project folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.venv\Scripts\python.exe bot.py --prepare-voice
```

Open `Start Tartib AI.cmd`, enter the token and send `/start` to your bot. The setup downloads an Uzbek speech model of about 49 MB.

On Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-voice.txt
.venv/bin/python bot.py --prepare-voice
.venv/bin/python bot.py
```

[Vosk](https://alphacephei.com/vosk/models.html) turns speech into text on the computer running the bot. Reminders and expenses are saved in a local SQLite database. Keep one copy of the bot running and connected to the internet so it can send reminders on time. On a server, you can supply the token through the `BOT_TOKEN` environment variable.
