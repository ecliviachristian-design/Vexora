# Vexora Shop Bot

Discord game-item shop bot.

## Deploy on Railway
1. Upload all files in this folder directly to the ROOT of your GitHub repository.
2. Connect that repository to Railway.
3. In Railway > Variables, add `DISCORD_BOT_TOKEN` with your bot token.
4. Optionally add `GUILD_ID` with your Discord server ID for faster test-server command sync.
5. Deploy. `requirements.txt` installs dependencies and `Procfile` starts `python bot.py`.

## Commands
Customers: `/shop`, `/buy`, `/myorders`
Admins (Manage Server permission): `/additem`, `/restock`, `/orders`, `/complete`, `/cancel`

## Persistent database
For persistent orders and inventory, attach a Railway Volume mounted at `/data` and set
`DATABASE_PATH=/data/shop.db` in Railway Variables.

## Security
Never commit `.env` or share your bot token. Payments and delivery are manual.
Never ask customers for passwords, one-time codes, or session tokens.
