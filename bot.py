import asyncio
import json
import os
import random
import time

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice, PreCheckoutQuery
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters,
    PreCheckoutQueryHandler,
)

TOKEN          = "8305188157:AAFjCZGT6-I3fpysNrdZBvRy6p-1kuHQp3c"
OWNER_ID       = 8547898258
DB_FILE        = "data.json"
ADMINS_FILE    = "admins.json"
DAILY_BONUS    = 2500
BONUS_COOLDOWN = 86400

MINES_MULT  = [1.00,1.33,1.65,2.10,2.70,3.50,4.50,6.00,8.00,10.00,
               13.00,17.00,22.00,30.00,40.00,55.00,75.00,100.00]
MINES_COUNT = 7
GRID_SIZE   = 25

JOKER_MULTS = [1.0, 1.3, 1.8, 2.45, 3.6, 5.2, 7.5, 11.0, 16.0, 24.0, 35.0]

DONATE_PACKAGES = [
    {"inter": 10_000,    "stars": 5,   "label": "🌱 Стартовый"},
    {"inter": 50_000,    "stars": 25,  "label": "⚡ Популярный"},
    {"inter": 100_000,   "stars": 50,  "label": "🔥 Горящий"},
    {"inter": 200_000,   "stars": 100, "label": "💎 Премиум"},
    {"inter": 500_000,   "stars": 250, "label": "👑 VIP"},
    {"inter": 1_000_000, "stars": 500, "label": "🚀 Легенда"},
]

# ── DB ───────────────────────────────────────
def load_db():
    if not os.path.exists(DB_FILE): return {}
    with open(DB_FILE, "r", encoding="utf-8") as f: return json.load(f)

def save_db(db):
    with open(DB_FILE, "w", encoding="utf-8") as f: json.dump(db, f, ensure_ascii=False, indent=2)

def get_user(db, uid, name):
    k = str(uid)
    if k not in db:
        db[k] = {"username": name, "balance": 0, "last_bonus": 0,
                  "mines": None, "joker": None, "uid": uid}
    else:
        db[k]["username"] = name or db[k].get("username", "")
        db[k]["uid"] = uid
        if "mines" not in db[k]: db[k]["mines"] = None
        if "joker" not in db[k]: db[k]["joker"] = None
    return db[k]

def find_by_username(db, username):
    username = username.lstrip("@").lower()
    for k, v in db.items():
        if v.get("username", "").lower() == username:
            return k, v
    return None, None

# ── UTILS ────────────────────────────────────
def fmt(n): return f"{int(n):,}".replace(",", " ")

def link(usr):
    """Упоминание: имя со ссылкой на профиль Telegram."""
    name    = usr.get("username", "")
    uid     = usr.get("uid", 0)
    display = name if name else "игрок"
    return f"[{display}](tg://user?id={uid})"

def can_bonus(u): return time.time() - u["last_bonus"] >= BONUS_COOLDOWN

def time_left(u):
    r = BONUS_COOLDOWN - (time.time() - u["last_bonus"])
    if r <= 0: return "0ч 0м"
    return f"{int(r//3600)}ч {int((r%3600)//60)}м"

def load_admins():
    if not os.path.exists(ADMINS_FILE): return [OWNER_ID]
    with open(ADMINS_FILE, "r", encoding="utf-8") as f: return json.load(f)

def save_admins(admins):
    with open(ADMINS_FILE, "w", encoding="utf-8") as f: json.dump(admins, f)

def is_admin(uid):
    return uid == OWNER_ID or uid in load_admins()

def is_owner(uid):
    return uid == OWNER_ID

# ── ADMIN PANEL ──────────────────────────────
def admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💸 Выдать",  callback_data="adm_give_user_prompt"),
            InlineKeyboardButton("💼 Забрать", callback_data="adm_take_user_prompt"),
        ],
        [
            InlineKeyboardButton("🗑 Обнулить", callback_data="adm_zero_prompt"),
            InlineKeyboardButton("🎁 Себе",     callback_data="adm_give_prompt"),
        ],
        [InlineKeyboardButton("📊 Статистика",  callback_data="adm_stats")],
        [InlineKeyboardButton("👑 Выдать админку", callback_data="adm_grant_prompt")],
    ])

def admin_main_text(users_count, total_inter):
    return (
        "```\n"
        "╔══════════════════════╗\n"
        "║   👑  INTER  ADMIN   ║\n"
        "╚══════════════════════╝\n"
        "```\n"
        f"👥  Игроков:   `{users_count}`\n"
        f"💰  В обороте: `{fmt(total_inter)} Inter`\n\n"
        "Выбери действие 👇"
    )

async def cmd_admin(update: Update, ctx):
    u = update.effective_user
    if not is_owner(u.id):
        await update.message.reply_text("⛔️ Нет доступа."); return
    db = load_db()
    users_count = len(db)
    total_inter = sum(v.get("balance", 0) for v in db.values())
    await update.message.reply_text(
        admin_main_text(users_count, total_inter),
        parse_mode="Markdown", reply_markup=admin_keyboard()
    )

async def cb_admin(update: Update, ctx):
    q = update.callback_query
    u = q.from_user
    if not is_owner(u.id):
        await q.answer("Нет доступа", show_alert=True); return
    await q.answer()
    data = q.data
    back_btn = InlineKeyboardMarkup([[InlineKeyboardButton("‹ Назад", callback_data="adm_back")]])

    if data == "adm_give_user_prompt":
        await q.edit_message_text(
            "```\n╔══════════════════════╗\n║   💸  ВЫДАТЬ INTER   ║\n╚══════════════════════╝\n```\n"
            "Напиши в чат:\n"
            "`дать @username <сумма>`\n\n"
            "📌 Пример: `дать @mrz 5000`",
            parse_mode="Markdown", reply_markup=back_btn
        )
    elif data == "adm_take_user_prompt":
        await q.edit_message_text(
            "```\n╔══════════════════════╗\n║   💼  ЗАБРАТЬ INTER  ║\n╚══════════════════════╝\n```\n"
            "Напиши в чат:\n"
            "`забрать @username <сумма>`\n\n"
            "📌 Пример: `забрать @mrz 5000`",
            parse_mode="Markdown", reply_markup=back_btn
        )
    elif data == "adm_zero_prompt":
        await q.edit_message_text(
            "```\n╔══════════════════════╗\n║   🗑  ОБНУЛИТЬ БАЛ   ║\n╚══════════════════════╝\n```\n"
            "Напиши в чат:\n"
            "`обнулить @username`\n\n"
            "📌 Пример: `обнулить @mrz`",
            parse_mode="Markdown", reply_markup=back_btn
        )
    elif data == "adm_give_prompt":
        await q.edit_message_text(
            "```\n╔══════════════════════╗\n║   🎁  НАЧИСЛИТЬ СЕБЕ ║\n╚══════════════════════╝\n```\n"
            "Напиши в чат:\n"
            "`выдать <сумма>`\n\n"
            "📌 Пример: `выдать 100000`",
            parse_mode="Markdown", reply_markup=back_btn
        )
    elif data == "adm_stats":
        db = load_db()
        users_count = len(db)
        total_inter = sum(v.get("balance", 0) for v in db.values())
        top = sorted(db.values(), key=lambda x: x.get("balance", 0), reverse=True)[:5]
        medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
        top_text = ""
        for i, v in enumerate(top, 0):
            n = v.get("username", "???")
            b = v.get("balance", 0)
            top_text += f"{medals[i]} @{n} — `{fmt(b)}`\n"
        await q.edit_message_text(
            "```\n"
            "╔══════════════════════╗\n"
            "║   📊  СТАТИСТИКА     ║\n"
            "╚══════════════════════╝\n"
            "```\n"
            f"👥  Игроков:   `{users_count}`\n"
            f"💰  В обороте: `{fmt(total_inter)} Inter`\n\n"
            "🏆 *Топ игроков:*\n"
            f"{top_text}",
            parse_mode="Markdown", reply_markup=back_btn
        )
    elif data == "adm_grant_prompt":
        admins = load_admins()
        admins_list = "\n".join([f"• `{aid}`" for aid in admins if aid != OWNER_ID]) or "_нет дополнительных админов_"
        await q.edit_message_text(
            "```\n╔══════════════════════╗\n║   👑  ВЫДАТЬ АДМИНКУ ║\n╚══════════════════════╝\n```\n"
            "Напиши в чат:\n"
            "`админ_выдать <user_id>`\n\n"
            "📌 Пример: `админ_выдать 123456789`\n\n"
            f"*Текущие админы:*\n{admins_list}",
            parse_mode="Markdown", reply_markup=back_btn
        )
    elif data == "adm_back":
        db = load_db()
        users_count = len(db)
        total_inter = sum(v.get("balance", 0) for v in db.values())
        await q.edit_message_text(
            admin_main_text(users_count, total_inter),
            parse_mode="Markdown", reply_markup=admin_keyboard()
        )

async def cmd_obnu(update: Update, ctx):
    u = update.effective_user
    if not is_admin(u.id): return
    args = ctx.args
    if not args:
        await update.message.reply_text("Укажи: `обнулить @username`", parse_mode="Markdown"); return
    db = load_db()
    uid_k, usr = find_by_username(db, args[0])
    if not usr:
        await update.message.reply_text(f"❌ Пользователь `{args[0]}` не найден.", parse_mode="Markdown"); return
    old_bal = usr["balance"]
    usr["balance"] = 0
    save_db(db)
    await update.message.reply_text(
        f"✅ Баланс `@{usr['username']}` обнулён.\nБыло: `{fmt(old_bal)} Inter`",
        parse_mode="Markdown"
    )

async def cmd_vydat(update: Update, ctx):
    u = update.effective_user
    if not is_admin(u.id): return
    args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("Укажи: `выдать <сумма>`", parse_mode="Markdown"); return
    amount = int(args[0])
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    usr["balance"] += amount
    save_db(db)
    await update.message.reply_text(
        f"➕ Начислено: `+{fmt(amount)} Inter`\n"
        f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
        parse_mode="Markdown"
    )

async def cmd_give_user(update: Update, ctx):
    """Выдать Inter игроку по @username (только админ)."""
    u = update.effective_user
    if not is_admin(u.id): return
    args = ctx.args
    if len(args) < 2 or not args[1].isdigit():
        await update.message.reply_text("Укажи: `дать @username <сумма>`", parse_mode="Markdown"); return
    amount = int(args[1])
    db = load_db()
    uid_k, target = find_by_username(db, args[0])
    if not target:
        await update.message.reply_text(f"❌ `{args[0]}` не найден.", parse_mode="Markdown"); return
    target["balance"] = target.get("balance", 0) + amount
    save_db(db)
    await update.message.reply_text(
        f"✅ Выдано `{fmt(amount)} Inter` → @{target['username']}\n"
        f"💰 Баланс: `{fmt(target['balance'])} Inter`",
        parse_mode="Markdown"
    )

async def cmd_take_user(update: Update, ctx):
    """Забрать Inter у игрока по @username (только админ)."""
    u = update.effective_user
    if not is_admin(u.id): return
    args = ctx.args
    if len(args) < 2 or not args[1].isdigit():
        await update.message.reply_text("Укажи: `забрать @username <сумма>`", parse_mode="Markdown"); return
    amount = int(args[1])
    db = load_db()
    uid_k, target = find_by_username(db, args[0])
    if not target:
        await update.message.reply_text(f"❌ `{args[0]}` не найден.", parse_mode="Markdown"); return
    current = target.get("balance", 0)
    taken = min(amount, current)
    target["balance"] = current - taken
    save_db(db)
    await update.message.reply_text(
        f"➖ Забрано `{fmt(taken)} Inter` у @{target['username']}\n"
        f"💰 Баланс: `{fmt(target['balance'])} Inter`",
        parse_mode="Markdown"
    )

async def cmd_grant_admin(update: Update, ctx):
    """Выдать права админа по user_id (только владелец)."""
    u = update.effective_user
    if not is_owner(u.id): return
    args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("Укажи: `админ_выдать <user_id>`", parse_mode="Markdown"); return
    new_id = int(args[0])
    if new_id == OWNER_ID:
        await update.message.reply_text("Это уже владелец."); return
    admins = load_admins()
    if new_id in admins:
        await update.message.reply_text(f"✅ `{new_id}` уже является админом.", parse_mode="Markdown"); return
    admins.append(new_id)
    save_admins(admins)
    await update.message.reply_text(
        f"```\n╔══════════════════════╗\n║   👑  АДМИН ВЫДАН    ║\n╚══════════════════════╝\n```\n"
        f"🆔 ID: `{new_id}`\n✅ Теперь является администратором.",
        parse_mode="Markdown"
    )

async def cmd_transfer(update: Update, ctx):
    """Перевод Inter другому игроку. Формат: п @username сумма"""
    u = update.effective_user
    args = ctx.args
    if len(args) < 2:
        await update.message.reply_text("💸 Формат: `п @username сумма`", parse_mode="Markdown"); return
    target_username = args[0]
    if not args[1].isdigit():
        await update.message.reply_text("❌ Сумма должна быть числом."); return
    amount = int(args[1])
    if amount < 1:
        await update.message.reply_text("❌ Минимальная сумма: 1 Inter"); return
    db = load_db()
    sender = get_user(db, u.id, u.username or u.first_name)
    if sender["balance"] < amount:
        await update.message.reply_text(
            f"❌ Недостаточно Inter!\n💰 Баланс: `{fmt(sender['balance'])} Inter`",
            parse_mode="Markdown"
        ); save_db(db); return
    uid_k, target = find_by_username(db, target_username)
    if not target:
        await update.message.reply_text(f"❌ Игрок `{target_username}` не найден.", parse_mode="Markdown"); return
    if uid_k == str(u.id):
        await update.message.reply_text("❌ Нельзя переводить самому себе."); return
    sender["balance"] -= amount
    target["balance"] = target.get("balance", 0) + amount
    save_db(db)
    sender_name = u.username or u.first_name or "игрок"
    target_name = target.get("username", "игрок")
    await update.message.reply_text(
        f"💸 @{sender_name} → @{target_name} • `{fmt(amount)} Inter`\n"
        f"💰 Твой баланс: `{fmt(sender['balance'])} Inter`",
        parse_mode="Markdown"
    )

# ── /start ───────────────────────────────────
async def cmd_start(update: Update, ctx):
    u = update.effective_user
    db = load_db(); get_user(db, u.id, u.username or u.first_name); save_db(db)
    kbd = InlineKeyboardMarkup([[InlineKeyboardButton("💎 Купить Inter", callback_data="donate_menu")]])
    await update.message.reply_text(
        "💎 *INTER Casino*\n\n"
        "Валюта чата — *Inter* 🪙\n\n"
        "🎮 *Игры:*\n"
        "🎰 Слоты  •  📈 Краш  •  💣 Мины  •  🃏 Джокер\n\n"
        "📋 *Команды:*\n"
        "`б` — баланс\n"
        "`бонус` — ежедневный бонус\n"
        "`слоты <сумма>`\n"
        "`краш <сумма> <коэф>`\n"
        "`мины <сумма>`\n"
        "`джокер <сумма>` — игра на выживание\n\n"
        "Удачи! 🍀",
        parse_mode="Markdown", reply_markup=kbd
    )

# ── БАЛАНС ───────────────────────────────────
async def cmd_balance(update: Update, ctx):
    u = update.effective_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    save_db(db)

    kbd = None; extra = ""
    if can_bonus(usr):
        extra = "\n🎁 *Доступен ежедневный бонус!*"
        kbd = InlineKeyboardMarkup([[
            InlineKeyboardButton("🎁 Забрать 2 500 Inter", callback_data="claim_bonus")
        ]])

    text = (
        f"{link(usr)}\n"
        f"💰 Баланс: `{fmt(usr['balance'])} Inter`"
        f"{extra}"
    )
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=kbd)

# ── БОНУС ────────────────────────────────────
async def cmd_bonus(update: Update, ctx):
    u = update.effective_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if not can_bonus(usr):
        await update.message.reply_text(
            f"⏳ *Бонус уже получен!*\n"
            f"💰 Баланс: `{fmt(usr['balance'])} Inter`\n"
            f"🕐 Следующий через: `{time_left(usr)}`",
            parse_mode="Markdown"
        ); save_db(db); return
    usr["balance"] += DAILY_BONUS
    usr["last_bonus"] = time.time()
    save_db(db)
    await update.message.reply_text(
        f"{link(usr)}, вы забрали бонус!\n"
        f"💰 Сумма: `{fmt(DAILY_BONUS)} Inter`\n"
        f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
        parse_mode="Markdown"
    )

async def cb_bonus(update: Update, ctx):
    q = update.callback_query; await q.answer()
    u = q.from_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if not can_bonus(usr):
        await q.edit_message_text(
            f"⏳ *Бонус уже получен!*\n"
            f"💰 Баланс: `{fmt(usr['balance'])} Inter`\n"
            f"🕐 Следующий через: `{time_left(usr)}`",
            parse_mode="Markdown"
        ); save_db(db); return
    usr["balance"] += DAILY_BONUS
    usr["last_bonus"] = time.time()
    save_db(db)
    await q.edit_message_text(
        f"{link(usr)}, вы забрали бонус!\n"
        f"💰 Сумма: `{fmt(DAILY_BONUS)} Inter`\n"
        f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
        parse_mode="Markdown"
    )

# ── ДОНАТ ────────────────────────────────────
def donate_keyboard():
    rows = []
    for i, pkg in enumerate(DONATE_PACKAGES):
        rows.append([InlineKeyboardButton(
            f"{pkg['label']}  {fmt(pkg['inter'])} Inter — {pkg['stars']} ⭐",
            callback_data=f"buy_{i}"
        )])
    return InlineKeyboardMarkup(rows)

async def cmd_donate(update: Update, ctx):
    u = update.effective_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    save_db(db)
    await update.message.reply_text(
        "💎 *Купить Inter*\n"
        "━━━━━━━━━━━━━━━━━━━\n\n"
        f"Твой баланс: `{fmt(usr['balance'])} Inter`\n\n"
        "Выбери пакет — оплата звёздами Telegram ⭐:\n",
        parse_mode="Markdown", reply_markup=donate_keyboard()
    )

async def cb_donate(update: Update, ctx):
    q = update.callback_query
    data = q.data

    if data == "donate_menu":
        await q.answer()
        u = q.from_user
        db = load_db()
        usr = get_user(db, u.id, u.username or u.first_name)
        save_db(db)
        await q.edit_message_text(
            "💎 *Купить Inter*\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            f"Твой баланс: `{fmt(usr['balance'])} Inter`\n\n"
            "Выбери пакет — оплата звёздами Telegram ⭐:\n",
            parse_mode="Markdown", reply_markup=donate_keyboard()
        ); return

    if data.startswith("buy_"):
        await q.answer()
        idx = int(data[4:])
        pkg = DONATE_PACKAGES[idx]
        await ctx.bot.send_invoice(
            chat_id=q.from_user.id,
            title=f"{pkg['label']} — {fmt(pkg['inter'])} Inter",
            description=(
                f"Вы получите {fmt(pkg['inter'])} Inter на баланс в INTER Casino.\n"
                f"Оплата: {pkg['stars']} звёзд Telegram ⭐"
            ),
            payload=f"inter_{idx}_{q.from_user.id}",
            currency="XTR",
            prices=[LabeledPrice(label=f"{fmt(pkg['inter'])} Inter", amount=pkg["stars"])],
            provider_token="",
        )

async def precheckout(update: Update, ctx):
    await update.pre_checkout_query.answer(ok=True)

async def successful_payment(update: Update, ctx):
    u = update.effective_user
    payment = update.message.successful_payment
    parts = payment.invoice_payload.split("_")
    idx = int(parts[1])
    pkg = DONATE_PACKAGES[idx]
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    usr["balance"] += pkg["inter"]
    save_db(db)
    await update.message.reply_text(
        f"✅ *Оплата прошла!*\n\n"
        f"💎 Пакет: {pkg['label']}\n"
        f"⭐ Звёзд потрачено: `{pkg['stars']}`\n"
        f"➕ Начислено: `{fmt(pkg['inter'])} Inter`\n"
        f"💼 Баланс: `{fmt(usr['balance'])} Inter`\n\n"
        f"Спасибо за поддержку! 🙏",
        parse_mode="Markdown"
    )
    try:
        name = u.username or u.first_name or str(u.id)
        await ctx.bot.send_message(
            chat_id=OWNER_ID,
            text=(
                f"💸 *НОВЫЙ ДОНАТ!*\n"
                f"━━━━━━━━━━━━━━━━━━━\n\n"
                f"👤 Пользователь: [{name}](tg://user?id={u.id})\n"
                f"🆔 ID: `{u.id}`\n"
                f"📦 Пакет: {pkg['label']}\n"
                f"⭐ Сумма: `{pkg['stars']} звёзд`\n"
                f"💰 Inter выдано: `{fmt(pkg['inter'])}`\n"
                f"💼 Баланс игрока: `{fmt(usr['balance'])} Inter`\n\n"
                f"━━━━━━━━━━━━━━━━━━━"
            ),
            parse_mode="Markdown",
        )
    except Exception:
        pass

# ── СЛОТЫ ────────────────────────────────────
SLOT_SYMS = ["💎","🍒","🍋","🔔","⭐","💀"]
SLOT_W    = [5,20,20,20,20,15]
SLOT_PAY  = {"💎":20,"🍒":5,"🍋":4,"🔔":4,"⭐":6}

async def cmd_slots(update: Update, ctx):
    u = update.effective_user; args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("🎰 Укажи ставку: `слоты 500`", parse_mode="Markdown"); return
    bet = int(args[0])
    if bet < 1:
        await update.message.reply_text("❌ Минимальная ставка: 1 Inter"); return
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if usr["balance"] < bet:
        await update.message.reply_text(
            f"❌ Недостаточно Inter!\n💰 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        ); save_db(db); return
    r1, r2, r3 = random.choices(SLOT_SYMS, weights=SLOT_W, k=3)
    if r1 == r2 == r3:
        if r1 == "💀":
            usr["balance"] -= bet
            result = f"@{usr.get('username','')} слил `{fmt(bet)}`"
        else:
            mult = SLOT_PAY[r1]; profit = bet*mult-bet; usr["balance"] += profit
            result = f"@{usr.get('username','')} выиграл `{fmt(profit)}`"
    elif r1 == r2 or r2 == r3 or r1 == r3:
        profit = int(bet*0.5); usr["balance"] += profit
        result = f"@{usr.get('username','')} выиграл `{fmt(profit)}`"
    else:
        usr["balance"] -= bet
        result = f"@{usr.get('username','')} слил `{fmt(bet)}`"
    save_db(db)
    await update.message.reply_text(
        f"🎰 {r1} {r2} {r3}\n{result}\n💰 `{fmt(usr['balance'])}`",
        parse_mode="Markdown"
    )

# ── КРАШ ─────────────────────────────────────
def crash_point():
    r = random.random()
    if r < 0.12: return round(random.uniform(1.00,1.30),2)
    if r < 0.30: return round(random.uniform(1.30,2.00),2)
    if r < 0.65: return round(random.uniform(2.00,6.00),2)
    return round(random.uniform(6.00,30.0),2)

def bar(val):
    filled = min(int(val/1.8),12)
    return "█"*filled+"░"*(12-filled)

async def cmd_crash(update: Update, ctx):
    u = update.effective_user; args = ctx.args
    if len(args) < 2:
        await update.message.reply_text("📈 Укажи ставку и коэффициент:\n`краш 500 2.5`", parse_mode="Markdown"); return
    if not args[0].isdigit():
        await update.message.reply_text("❌ Ставка — целое число"); return
    bet = int(args[0])
    try: target = float(args[1].replace(",","."))
    except:
        await update.message.reply_text("❌ Коэффициент — число, например `2.5`", parse_mode="Markdown"); return
    if bet < 1:
        await update.message.reply_text("❌ Минимальная ставка: 1 Inter"); return
    if target < 1.01:
        await update.message.reply_text("❌ Минимальный коэффициент: 1.01"); return
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if usr["balance"] < bet:
        await update.message.reply_text(
            f"❌ Недостаточно Inter!\n💰 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        ); save_db(db); return
    cap = crash_point()

    def frame(val):
        return (
            f"📈 @{usr.get('username','')} • ставка `{fmt(bet)}` • цель `{target:.2f}×`\n"
            f"🚀 `{val:.2f}×`  {bar(val)}"
        )

    msg = await update.message.reply_text(frame(1.00), parse_mode="Markdown")
    stop_at = min(cap, target)
    anim = [round(1.0+(stop_at-1.0)*i/8, 2) for i in range(1, 9)]
    for val in anim:
        await asyncio.sleep(0.5)
        try: await msg.edit_text(frame(val), parse_mode="Markdown")
        except: pass
    await asyncio.sleep(0.35)

    if cap >= target:
        profit = int(bet*target)-bet
        usr["balance"] += profit; save_db(db)
        await msg.edit_text(
            f"📈 @{usr.get('username','')} выиграл `{fmt(profit)}` (×{target:.2f})\n"
            f"💰 `{fmt(usr['balance'])}`",
            parse_mode="Markdown"
        )
    else:
        usr["balance"] -= bet; save_db(db)
        await msg.edit_text(
            f"📈 @{usr.get('username','')} слил `{fmt(bet)}` — краш на `{cap:.2f}×`\n"
            f"💰 `{fmt(usr['balance'])}`",
            parse_mode="Markdown"
        )

# ── МИНЫ ─────────────────────────────────────
# Визуал:
#   закрытая клетка      = "·"  (нейтральная точка, кликабельна)
#   открытая безопасная  = " "  (пустая, не кликабельна)
#   при раскрытии мина   = "💣"
#   при раскрытии чисто  = " "

def mines_kbd(session, reveal=False):
    mines_set  = set(session["mines"])
    opened_set = set(session["opened"])
    rows = []
    for row in range(5):
        btns = []
        for col in range(5):
            idx = row*5+col
            if idx in opened_set:
                # Уже открыто — пустая клетка
                btns.append(InlineKeyboardButton(" ", callback_data="mn_no"))
            elif reveal:
                # Финальное раскрытие: мина — 💣, безопасно — пусто
                if idx in mines_set:
                    btns.append(InlineKeyboardButton("💣", callback_data="mn_no"))
                else:
                    btns.append(InlineKeyboardButton(" ", callback_data="mn_no"))
            else:
                # Закрытая — вопрос, кликабельная
                btns.append(InlineKeyboardButton("❓", callback_data=f"mn_{idx}"))
        rows.append(btns)

    if not reveal and session.get("active") and session["opened"]:
        step = len(session["opened"])
        mult = MINES_MULT[min(step, len(MINES_MULT)-1)]
        win  = int(session["bet"]*mult)
        rows.append([InlineKeyboardButton(
            f"💰 Забрать {fmt(win)} Inter (×{mult})", callback_data="mn_cash"
        )])
    return InlineKeyboardMarkup(rows)

def mines_text(session, usr):
    step = len(session["opened"])
    mult = MINES_MULT[min(step, len(MINES_MULT)-1)]
    nxt  = MINES_MULT[min(step+1, len(MINES_MULT)-1)]
    win  = int(session["bet"]*mult)
    return (
        f"💣 @{usr.get('username','')} • ставка `{fmt(session['bet'])}` • открыто {step}\n"
        f"×{mult} → ×{nxt} • потенциал `{fmt(win)}`"
    )

async def cmd_mines(update: Update, ctx):
    u = update.effective_user; args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("💣 Укажи ставку: `мины 500`", parse_mode="Markdown"); return
    bet = int(args[0])
    if bet < 1:
        await update.message.reply_text("❌ Минимальная ставка: 1 Inter"); return
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if usr["balance"] < bet:
        await update.message.reply_text(
            f"❌ Недостаточно Inter!\n💰 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        ); save_db(db); return
    usr["balance"] -= bet
    usr["mines"] = {
        "bet": bet,
        "mines": random.sample(range(GRID_SIZE), MINES_COUNT),
        "opened": [],
        "active": True
    }
    save_db(db)
    await update.message.reply_text(
        mines_text(usr["mines"], usr),
        parse_mode="Markdown",
        reply_markup=mines_kbd(usr["mines"])
    )

async def cb_mines(update: Update, ctx):
    q = update.callback_query
    u = q.from_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    session = usr.get("mines")

    if not session or not session.get("active"):
        await q.answer("Нет активной игры. Начни: мины <сумма>", show_alert=True); return

    data = q.data
    if data == "mn_no":
        await q.answer(); return

    await q.answer()

    if data == "mn_cash":
        step   = len(session["opened"])
        mult   = MINES_MULT[min(step, len(MINES_MULT)-1)]
        win    = int(session["bet"]*mult)
        profit = win - session["bet"]
        usr["balance"] += win
        session["active"] = False
        save_db(db)
        await q.edit_message_text(
            f"💣 @{usr.get('username','')} забрал `{fmt(profit)}` (×{mult})\n"
            f"💰 `{fmt(usr['balance'])}`",
            parse_mode="Markdown", reply_markup=mines_kbd(session, reveal=True)
        ); return

    if data.startswith("mn_"):
        idx = int(data[3:])
        if idx in session["opened"]: return

        if idx in session["mines"]:
            # МИНА — проигрыш
            session["active"] = False
            save_db(db)
            await q.edit_message_text(
                f"💣 @{usr.get('username','')} слил `{fmt(session['bet'])}` — мина 💥\n"
                f"💰 `{fmt(usr['balance'])}`",
                parse_mode="Markdown", reply_markup=mines_kbd(session, reveal=True)
            )
            await q.answer("💥 БУМ! Мина!", show_alert=True)
        else:
            # Безопасно
            session["opened"].append(idx)
            step = len(session["opened"])
            safe_left = GRID_SIZE - MINES_COUNT - step
            if safe_left == 0:
                mult   = MINES_MULT[min(step, len(MINES_MULT)-1)]
                win    = int(session["bet"]*mult)
                profit = win - session["bet"]
                usr["balance"] += win
                session["active"] = False
                save_db(db)
                await q.edit_message_text(
                    f"💣 @{usr.get('username','')} выиграл `{fmt(profit)}` (×{mult}) — все клетки!\n"
                    f"💰 `{fmt(usr['balance'])}`",
                    parse_mode="Markdown", reply_markup=mines_kbd(session, reveal=True)
                )
            else:
                save_db(db)
                await q.edit_message_text(
                    mines_text(session, usr),
                    parse_mode="Markdown", reply_markup=mines_kbd(session)
                )

# ── ДЖОКЕР ───────────────────────────────────
# Механика: каждый уровень = строка из 3 ячеек.
# 1 череп + 2 карты. Выбрал карту — строка открывается, переходишь выше.
# Выбрал череп — проигрыш.

def joker_kbd(session, reveal_skull=None):
    """
    Строим клавиатуру снизу вверх (строки в списке — от первого уровня к последнему).
    history[i] = позиция черепа на уровне i (уже пройденном).
    reveal_skull = позиция черепа на ТЕКУЩЕМ уровне при проигрыше.
    """
    rows = []
    # Пройденные уровни
    for skull_pos in session["history"]:
        btns = []
        for c in range(3):
            sym = "☠️" if c == skull_pos else "🃏"
            btns.append(InlineKeyboardButton(sym, callback_data="jk_no"))
        rows.append(btns)

    # Текущий уровень
    if reveal_skull is not None:
        # Раскрываем (проигрыш)
        btns = []
        for c in range(3):
            sym = "☠️" if c == reveal_skull else "🃏"
            btns.append(InlineKeyboardButton(sym, callback_data="jk_no"))
        rows.append(btns)
    elif session.get("active"):
        # Закрытые клетки — вопросительные знаки
        btns = []
        for c in range(3):
            btns.append(InlineKeyboardButton("❓", callback_data=f"jk_{c}"))
        rows.append(btns)

    # Кнопка забрать (только если хотя бы 1 уровень пройден и игра активна)
    if session.get("active") and session["level"] > 0 and reveal_skull is None:
        mult = JOKER_MULTS[min(session["level"], len(JOKER_MULTS)-1)]
        win  = int(session["bet"] * mult)
        rows.append([InlineKeyboardButton(
            f"💸 Забрать выигрыш {fmt(win)} Inter (×{mult})", callback_data="jk_cash"
        )])
    return InlineKeyboardMarkup(rows)

def joker_active_text(session, usr):
    lvl  = session["level"]
    nxt  = JOKER_MULTS[min(lvl+1, len(JOKER_MULTS)-1)]
    win  = int(session["bet"] * nxt)
    cur_mult = JOKER_MULTS[min(lvl, len(JOKER_MULTS)-1)]
    cur_win  = int(session["bet"] * cur_mult)
    text = (
        f"🃏 @{usr.get('username','')} • ставка `{fmt(session['bet'])}` • уровень {lvl}\n"
        f"следующий ×{nxt} = `{fmt(win)}`"
    )
    if lvl > 0:
        text += f" • сейчас `{fmt(cur_win)}`"
    return text

async def cmd_joker(update: Update, ctx):
    u = update.effective_user; args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("🃏 Укажи ставку: `джокер 500`", parse_mode="Markdown"); return
    bet = int(args[0])
    if bet < 1:
        await update.message.reply_text("❌ Минимальная ставка: 1 Inter"); return
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if usr["balance"] < bet:
        await update.message.reply_text(
            f"❌ Недостаточно Inter!\n💰 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        ); save_db(db); return
    usr["balance"] -= bet
    session = {
        "bet": bet,
        "level": 0,
        "active": True,
        "history": [],
        "skull": random.randint(0, 2)   # позиция черепа на текущем уровне
    }
    usr["joker"] = session
    save_db(db)
    await update.message.reply_text(
        joker_active_text(session, usr),
        parse_mode="Markdown",
        reply_markup=joker_kbd(session)
    )

async def cb_joker(update: Update, ctx):
    q = update.callback_query
    u = q.from_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    session = usr.get("joker")

    if not session or not session.get("active"):
        await q.answer("Нет активной игры. Начни: джокер <сумма>", show_alert=True); return

    data = q.data
    if data == "jk_no":
        await q.answer(); return

    await q.answer()

    if data == "jk_cash":
        lvl  = session["level"]
        mult = JOKER_MULTS[min(lvl, len(JOKER_MULTS)-1)]
        win  = int(session["bet"] * mult)
        usr["balance"] = usr.get("balance", 0) + win
        session["active"] = False
        save_db(db)
        await q.edit_message_text(
            f"🃏 @{usr.get('username','')} забрал `{fmt(win)}` (×{mult}) — уровней {lvl}\n"
            f"💰 `{fmt(usr['balance'])}`",
            parse_mode="Markdown",
            reply_markup=joker_kbd(session)
        ); return

    if data.startswith("jk_"):
        chosen    = int(data[3:])
        skull_pos = session["skull"]

        if chosen == skull_pos:
            # ПРОИГРЫШ — раскрываем текущий уровень
            session["active"] = False
            save_db(db)
            await q.edit_message_text(
                f"🃏 @{usr.get('username','')} слил `{fmt(session['bet'])}` — череп ☠️\n"
                f"💰 `{fmt(usr.get('balance',0))}`",
                parse_mode="Markdown",
                reply_markup=joker_kbd(session, reveal_skull=skull_pos)
            )
            await q.answer("☠️ Череп! Вы проиграли!", show_alert=True)
        else:
            # УСПЕХ — добавляем в историю, переходим на следующий уровень
            session["history"].append(skull_pos)
            session["level"] += 1
            session["skull"] = random.randint(0, 2)   # новый череп для нового уровня
            save_db(db)
            await q.edit_message_text(
                joker_active_text(session, usr),
                parse_mode="Markdown",
                reply_markup=joker_kbd(session)
            )

# ── ROUTER ───────────────────────────────────
async def router(update: Update, ctx):
    if not update.message or not update.message.text: return
    txt = update.message.text.strip()
    tl  = txt.lower()

    if tl == "б":
        await cmd_balance(update, ctx)
    elif tl == "бонус":
        await cmd_bonus(update, ctx)
    elif tl == "админ":
        await cmd_admin(update, ctx)
    elif tl.startswith("слоты "):
        ctx.args = tl.split()[1:]; await cmd_slots(update, ctx)
    elif tl.startswith("краш "):
        ctx.args = tl.split()[1:]; await cmd_crash(update, ctx)
    elif tl.startswith("мины "):
        ctx.args = tl.split()[1:]; await cmd_mines(update, ctx)
    elif tl.startswith("джокер "):
        ctx.args = tl.split()[1:]; await cmd_joker(update, ctx)
    elif tl.startswith("дать "):
        ctx.args = txt.split()[1:]; await cmd_give_user(update, ctx)
    elif tl.startswith("обнулить "):
        ctx.args = txt.split()[1:]; await cmd_obnu(update, ctx)
    elif tl.startswith("выдать "):
        ctx.args = tl.split()[1:]; await cmd_vydat(update, ctx)
    elif tl.startswith("п "):
        ctx.args = txt.split()[1:]; await cmd_transfer(update, ctx)
    elif tl.startswith("админ_выдать "):
        ctx.args = tl.split()[1:]; await cmd_grant_admin(update, ctx)
    elif tl.startswith("забрать "):
        ctx.args = txt.split()[1:]; await cmd_take_user(update, ctx)
    elif tl == "слоты":
        await update.message.reply_text("💡 Пример: `слоты 500`", parse_mode="Markdown")
    elif tl == "краш":
        await update.message.reply_text("💡 Пример: `краш 500 2.5`", parse_mode="Markdown")
    elif tl == "мины":
        await update.message.reply_text("💡 Пример: `мины 500`", parse_mode="Markdown")
    elif tl == "джокер":
        await update.message.reply_text("💡 Пример: `джокер 500`", parse_mode="Markdown")

# ── MAIN ─────────────────────────────────────
def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",  cmd_start))
    app.add_handler(CommandHandler("donate", cmd_donate))
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.add_handler(CallbackQueryHandler(cb_bonus,     pattern="^claim_bonus$"))
    app.add_handler(CallbackQueryHandler(cb_admin,     pattern="^adm_(give_user_prompt|take_user_prompt|zero|give|stats|back|grant_prompt)"))
    app.add_handler(CallbackQueryHandler(cb_donate,    pattern="^(donate_menu|buy_)"))
    app.add_handler(CallbackQueryHandler(cb_mines,     pattern="^mn_"))
    app.add_handler(CallbackQueryHandler(cb_joker,     pattern="^jk_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, router))
    print("✅ InterBot запущен!")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)

if __name__ == "__main__":
    main()
