import os
import sqlite3
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_BOT_TOKEN")
GUILD_ID = os.getenv("GUILD_ID", "").strip()
DB_PATH = os.getenv("DATABASE_PATH", "shop.db")


def connect_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_db():
    with connect_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            description TEXT NOT NULL,
            price REAL NOT NULL CHECK(price >= 0),
            stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
            active INTEGER NOT NULL DEFAULT 1
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            item_id INTEGER NOT NULL,
            item_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            created_at TEXT NOT NULL,
            FOREIGN KEY(item_id) REFERENCES items(id)
        )""")


def php(value):
    return f"₱{value:,.2f}"


async def admin_check(interaction):
    perms = interaction.user.guild_permissions
    if not (perms.manage_guild or perms.administrator):
        await interaction.response.send_message(
            "You need **Manage Server** permission to use this command.",
            ephemeral=True
        )
        return False
    return True


class VexoraBot(commands.Bot):
    async def setup_hook(self):
        initialize_db()
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
        else:
            synced = await self.tree.sync()
        print(f"Synced {len(synced)} slash commands.")


bot = VexoraBot(command_prefix="!", intents=discord.Intents.default())


@bot.event
async def on_ready():
    print(f"Vexora Shop Bot online: {bot.user}")


@bot.tree.command(name="shop", description="Browse available game items.")
async def shop(interaction: discord.Interaction):
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT name, description, price, stock FROM items WHERE active=1 ORDER BY name LIMIT 25"
        ).fetchall()
    if not rows:
        await interaction.response.send_message("The shop is currently empty.", ephemeral=True)
        return
    embed = discord.Embed(title="🎮 Vexora Game Shop",
                          description="Use `/buy` to place an order.",
                          color=discord.Color.blurple())
    for row in rows:
        stock_text = f"{row['stock']} in stock" if row["stock"] else "Out of stock"
        embed.add_field(name=f"{row['name']} · {php(row['price'])}",
                        value=f"{row['description']}\n**Availability:** {stock_text}",
                        inline=False)
    embed.set_footer(text="Payment and delivery are arranged manually with shop staff.")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="buy", description="Place an order for a game item.")
@app_commands.describe(item="Exact item name from /shop", quantity="Quantity to order")
@app_commands.checks.cooldown(2, 15.0)
async def buy(interaction: discord.Interaction, item: str,
              quantity: app_commands.Range[int, 1, 50]):
    if not 1 <= len(item.strip()) <= 80:
        await interaction.response.send_message("Enter an item name up to 80 characters.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    with connect_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        product = conn.execute(
            "SELECT * FROM items WHERE name=? COLLATE NOCASE AND active=1",
            (item.strip(),)
        ).fetchone()
        if product is None:
            await interaction.followup.send("Item not found. Check `/shop`.")
            return
        if product["stock"] < quantity:
            await interaction.followup.send(
                f"Not enough stock. **{product['name']}** has {product['stock']} available."
            )
            return
        total = product["price"] * quantity
        conn.execute("UPDATE items SET stock=stock-? WHERE id=?", (quantity, product["id"]))
        cur = conn.execute(
            """INSERT INTO orders
            (user_id,item_id,item_name,quantity,unit_price,total,status,created_at)
            VALUES (?,?,?,?,?,?,'PENDING',?)""",
            (interaction.user.id, product["id"], product["name"], quantity,
             product["price"], total, datetime.now(timezone.utc).isoformat())
        )
        order_id = cur.lastrowid
    await interaction.followup.send(
        f"✅ **Order #{order_id} created!**\n"
        f"Item: **{product['name']}**\nQuantity: **{quantity}**\n"
        f"Total: **{php(total)}**\nStatus: **PENDING**\n\n"
        "A staff member will contact you about payment and delivery. Never share passwords or login codes."
    )


@bot.tree.command(name="myorders", description="View your recent orders.")
async def myorders(interaction: discord.Interaction):
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT id,item_name,quantity,total,status FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
            (interaction.user.id,)
        ).fetchall()
    if not rows:
        await interaction.response.send_message("You have no orders yet.", ephemeral=True)
        return
    embed = discord.Embed(title="📦 Your Orders", color=discord.Color.blurple())
    for row in rows:
        embed.add_field(name=f"Order #{row['id']} · {row['status']}",
                        value=f"{row['quantity']} × {row['item_name']} · **{php(row['total'])}**",
                        inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="additem", description="Add a product (admin only).")
@app_commands.describe(name="Item name, 2–80 characters",
                       description="Description, 2–250 characters",
                       price="Price in PHP", stock="Starting stock")
async def additem(interaction: discord.Interaction, name: str, description: str,
                  price: app_commands.Range[float, 0.01, 1000000],
                  stock: app_commands.Range[int, 0, 100000]):
    if not await admin_check(interaction):
        return
    name, description = name.strip(), description.strip()
    if not 2 <= len(name) <= 80 or not 2 <= len(description) <= 250:
        await interaction.response.send_message(
            "Name must be 2–80 characters and description 2–250 characters.", ephemeral=True)
        return
    try:
        with connect_db() as conn:
            conn.execute("INSERT INTO items(name,description,price,stock) VALUES(?,?,?,?)",
                         (name, description, float(price), int(stock)))
        await interaction.response.send_message(
            f"✅ Added **{name}** for **{php(float(price))}**, stock: **{stock}**.", ephemeral=True)
    except sqlite3.IntegrityError:
        await interaction.response.send_message("That item already exists. Use `/restock`.", ephemeral=True)


@bot.tree.command(name="restock", description="Add stock to an item (admin only).")
async def restock(interaction: discord.Interaction, item: str,
                  quantity: app_commands.Range[int, 1, 100000]):
    if not await admin_check(interaction):
        return
    with connect_db() as conn:
        cur = conn.execute("UPDATE items SET stock=stock+? WHERE name=? COLLATE NOCASE AND active=1",
                           (quantity, item.strip()))
        if cur.rowcount == 0:
            await interaction.response.send_message("Item not found.", ephemeral=True)
            return
        row = conn.execute("SELECT stock FROM items WHERE name=? COLLATE NOCASE",
                           (item.strip(),)).fetchone()
    await interaction.response.send_message(f"✅ {item} restocked. New stock: **{row['stock']}**.", ephemeral=True)


@bot.tree.command(name="orders", description="View pending orders (admin only).")
async def orders(interaction: discord.Interaction):
    if not await admin_check(interaction):
        return
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT id,user_id,item_name,quantity,total FROM orders WHERE status='PENDING' ORDER BY id LIMIT 20"
        ).fetchall()
    if not rows:
        await interaction.response.send_message("No pending orders.", ephemeral=True)
        return
    embed = discord.Embed(title="🧾 Pending Orders", color=discord.Color.orange())
    for row in rows:
        embed.add_field(name=f"Order #{row['id']} · {php(row['total'])}",
                        value=f"Customer: <@{row['user_id']}>\n{row['quantity']} × {row['item_name']}",
                        inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="complete", description="Mark an order completed (admin only).")
async def complete(interaction: discord.Interaction,
                   order_id: app_commands.Range[int, 1, 2147483647]):
    if not await admin_check(interaction):
        return
    with connect_db() as conn:
        cur = conn.execute("UPDATE orders SET status='COMPLETED' WHERE id=? AND status='PENDING'",
                           (order_id,))
    if cur.rowcount == 0:
        await interaction.response.send_message("Pending order not found.", ephemeral=True)
        return
    await interaction.response.send_message(f"✅ Order #{order_id} completed.", ephemeral=True)


@bot.tree.command(name="cancel", description="Cancel an order and return stock (admin only).")
async def cancel(interaction: discord.Interaction,
                 order_id: app_commands.Range[int, 1, 2147483647]):
    if not await admin_check(interaction):
        return
    with connect_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        order = conn.execute("SELECT * FROM orders WHERE id=? AND status='PENDING'",
                             (order_id,)).fetchone()
        if order is None:
            await interaction.response.send_message("Pending order not found.", ephemeral=True)
            return
        conn.execute("UPDATE orders SET status='CANCELLED' WHERE id=?", (order_id,))
        conn.execute("UPDATE items SET stock=stock+? WHERE id=?",
                     (order["quantity"], order["item_id"]))
    await interaction.response.send_message(
        f"↩️ Order #{order_id} cancelled. Stock returned: **{order['quantity']}**.", ephemeral=True)


@bot.tree.error
async def command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CommandOnCooldown):
        message = f"Wait {error.retry_after:.1f} seconds before trying again."
    else:
        print(f"Command error: {error!r}")
        message = "Something went wrong. Please contact a shop admin."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("Missing DISCORD_BOT_TOKEN. Add it in Railway Variables.")
    bot.run(TOKEN)
