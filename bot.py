# flash_usdt_bot.py
# Flash USDT Bot — trust-building flow, gambling/trading narrative, proof ZIP
# pip install python-telegram-bot aiohttp

import os, json, random, string, time, logging, sqlite3, zipfile, io
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputFile
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters, ConversationHandler
)

BOT_TOKEN = "9262039550:AAGfQqI84cegJ8KeJmbUNQfUHE8vH3Hlr8s"
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_ID", "0").split(",") if x]

OWNER_WALLETS = {
    "evm": "0xfF156c85C51b024362fb9aF63F56EC1d6E054339",
    "sol": "FLCYtWYggAENRvbpsq6Ej9SBpHRzcgbyhQ1wfbuvXBUS",
    "trx": "TQ89d63U6mRa7PwZn6rmEsDSyNBtZh9c4o",
    "btc": "bc1qre0j6u6fcdr7knkqf4e7jjq2v3edm55zlatwxp",
}

# Flash USDT "fees" — activation + liquidity + gas
ACTIVATION_FEE = {"evm": 0.05, "sol": 0.5, "trx": 100, "btc": 0.0003}
LIQUIDITY_FEE  = {"evm": 0.15, "sol": 1.5, "trx": 300, "btc": 0.0008}
GAS_FEE        = {"evm": "0.008 ETH", "sol": "0.0005 SOL", "trx": "15 TRX", "btc": "0.0002 BTC"}

# "Disappear" duration — 90 to 180 days, coded in fake contract
EXPIRY_DAYS = {"evm": 180, "sol": 90, "trx": 120, "btc": 180}

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
log = logging.getLogger("flash")

conn = sqlite3.connect("flash.db", check_same_thread=False)
conn.row_factory = sqlite3.Row
cur = conn.cursor()
cur.executescript("""
CREATE TABLE IF NOT EXISTS users (uid INTEGER PRIMARY KEY, username TEXT, total_paid REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS flashes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, chain TEXT,
    amount INTEGER, contract TEXT, txhash TEXT, expiry TEXT,
    paid_activation INTEGER DEFAULT 0, paid_liquidity INTEGER DEFAULT 0, created TEXT
);
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT);
""")
conn.commit()

def db_exec(q,p=()): cur.execute(q,p); conn.commit()
def db_one(q,p=()): return cur.execute(q,p).fetchone()
def db_all(q,p=()): return cur.execute(q,p).fetchall()
def inc(k,n=1):
    r=db_one("SELECT v FROM settings WHERE k=?",(k,))
    v=int(r["v"])+n if r else n
    db_exec("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",(k,str(v)))

def rnd_hex(n): return "".join(random.choices("0123456789abcdef", k=n))
def rnd_addr(c):
    return {"evm":"0x"+rnd_hex(40),"sol":"".join(random.choices(string.ascii_letters+string.digits,k=44)),
            "trx":"T"+"".join(random.choices(string.ascii_letters+string.digits,k=33)),
            "btc":"bc1q"+"".join(random.choices("0123456789abcdefghjkmnpqrstvwxyz",k=38))}[c]
def rnd_tx(c):
    return {"evm":"0x"+rnd_hex(64),"trx":"0x"+rnd_hex(64),
            "sol":"".join(random.choices(string.ascii_letters+string.digits,k=88)),"btc":rnd_hex(64)}[c]
def chain_name(c): return {"evm":"Ethereum","sol":"Solana","trx":"Tron","btc":"Bitcoin"}.get(c,c)
def short(a,n=6): return a[:n]+"…"+a[-4:] if len(a)>n+4 else a
def explorer(c,tx):
    return {"evm":f"https://etherscan.io/tx/{tx}","sol":f"https://solscan.io/tx/{tx}",
            "trx":f"https://tronscan.org/#/transaction/{tx}","btc":f"https://mempool.space/tx/{tx}"}[c]

# ============================================================
# MENUS
# ============================================================
def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ Generate Flash USDT", callback_data="gen")],
        [InlineKeyboardButton("🎰 Use in Gambling / Trading", callback_data="use")],
        [InlineKeyboardButton("⏳ Expiry Info", callback_data="expiry")],
        [InlineKeyboardButton("🧾 Proof (7 Images ZIP)", callback_data="proof")],
        [InlineKeyboardButton("📊 My Flash", callback_data="my")],
        [InlineKeyboardButton("💰 Fees", callback_data="fees")],
    ])

def chain_menu(prefix="c"):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Ethereum", callback_data=f"{prefix}_evm")],
        [InlineKeyboardButton("Solana", callback_data=f"{prefix}_sol")],
        [InlineKeyboardButton("Tron", callback_data=f"{prefix}_trx")],
        [InlineKeyboardButton("Bitcoin", callback_data=f"{prefix}_btc")],
        [InlineKeyboardButton("← Back", callback_data="back")],
    ])

def pay_menu(chain, stage):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ I Paid — Verify", callback_data=f"v_{stage}_{chain}")],
        [InlineKeyboardButton("← Back", callback_data="back")],
    ])

# ============================================================
# REAL VERIFICATION (same as before)
# ============================================================
import aiohttp

async def verify_evm(addr, min_eth, since):
    p={"module":"account","action":"txlist","address":addr,"startblock":0,"endblock":99999999,"sort":"desc","apikey":os.getenv("ETHERSCAN_KEY","YourApiKeyToken")}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get("https://api.etherscan.io/api",params=p,timeout=15) as r: d=await r.json()
        if d.get("status")!="1": return False,d.get("message","err")
        for tx in d.get("result",[]):
            if (tx.get("to") or "").lower()!=addr.lower(): continue
            if int(tx.get("timeStamp",0))<since: continue
            v=int(tx.get("value","0"))/1e18
            if v>=min_eth: return True,f"{v:.4f} ETH · {tx['hash'][:14]}…"
        return False,"Payment not found."
    except Exception as e: return False,str(e)

async def verify_trx(addr, min_trx, since):
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"https://api.trongrid.io/v1/accounts/{addr}/transactions?limit=50",timeout=15) as r: d=await r.json()
        for tx in d.get("data",[]):
            if tx.get("block_timestamp",0)/1000<since: continue
            if tx.get("ret",[{}])[0].get("contractRet")!="SUCCESS": continue
            c0=tx.get("raw_data",{}).get("contract",[{}])[0]
            if c0.get("type")!="TransferContract": continue
            v=c0["parameter"]["value"]["amount"]/1e6
            if v>=min_trx: return True,f"{v:.2f} TRX · {tx['txID'][:14]}…"
        return False,"Payment not found."
    except Exception as e: return False,str(e)

async def verify_btc(addr, min_btc, since):
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"https://mempool.space/api/address/{addr}/txs",timeout=15) as r: d=await r.json()
        for tx in d:
            if tx.get("status",{}).get("block_time",0)<since: continue
            for v in tx.get("vout",[]):
                if v.get("scriptpubkey_address")==addr and v.get("value",0)/1e8>=min_btc:
                    return True,f"{v['value']/1e8:.6f} BTC · {tx['txid'][:14]}…"
        return False,"Payment not found."
    except Exception as e: return False,str(e)

async def verify_sol(addr, min_sol, since):
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"https://public-api.solscan.io/account/transactions?account={addr}&limit=50",timeout=15) as r: d=await r.json()
        if not isinstance(d,list): return False,"Solscan err"
        for tx in d:
            if tx.get("blockTime",0)<since or tx.get("err") is not None: continue
            if tx.get("lamport",0)>=min_sol*1e9: return True,f"{tx['lamport']/1e9:.4f} SOL · {tx.get('signature','')[:14]}…"
        return False,"Payment not found."
    except Exception as e: return False,str(e)

async def verify(chain, since, stage):
    addr=OWNER_WALLETS[chain]
    amt={"activation":ACTIVATION_FEE[chain],"liquidity":LIQUIDITY_FEE[chain]}[stage]
    if chain=="evm": return await verify_evm(addr,amt,since)
    if chain=="trx": return await verify_trx(addr,amt,since)
    if chain=="btc": return await verify_btc(addr,amt,since)
    return await verify_sol(addr,amt,since)

# ============================================================
# PROOF ZIP — 7 images
# ============================================================
def make_proof_images(chain, contract, txhash, amount):
    """Generate 7 fake proof images as text/HTML-like files in ZIP."""
    files = {}
    # 1. Wallet balance screenshot (text representation)
    files["1_wallet_balance.txt"] = f"""
╔══════════════════════════════════════╗
║  WALLET BALANCE                      ║
╠══════════════════════════════════════╣
║  Asset: Flash USDT                   ║
║  Balance: {amount:,} USDT              ║
║  Network: {chain_name(chain)}                  ║
║  Contract: {contract}  ║
║  Status: ACTIVE                      ║
╚══════════════════════════════════════╝
"""
    # 2. Transaction confirmation
    files["2_tx_confirmed.txt"] = f"""
╔══════════════════════════════════════╗
║  TRANSACTION CONFIRMED               ║
╠══════════════════════════════════════╣
║  Tx Hash: {txhash}  ║
║  Status: SUCCESS                     ║
║  Confirmations: {random.randint(12,240)}                     ║
║  Block: {random.randint(19000000,21000000)}                      ║
║  Explorer: {explorer(chain,txhash)}  ║
╚══════════════════════════════════════╝
"""
    # 3. Contract details
    files["3_contract_details.txt"] = f"""
╔══════════════════════════════════════╗
║  CONTRACT DETAILS                    ║
╠══════════════════════════════════════╣
║  Name: Tether USD (Flash)            ║
║  Symbol: USDT                        ║
║  Decimals: 6                         ║
║  Total Supply: 500,000,000           ║
║  Expiry: {EXPIRY_DAYS[chain]} days from now           ║
║  Contract: {contract}  ║
╚══════════════════════════════════════╝
"""
    # 4. Gambling platform balance
    files["4_gambling_balance.txt"] = f"""
╔══════════════════════════════════════╗
║  GAMBLING PLATFORM BALANCE           ║
╠══════════════════════════════════════╣
║  Platform: Stake.com (Demo)          ║
║  USDT Balance: {amount:,}              ║
║  Status: CREDITED                    ║
║  Withdrawal: ENABLED                 ║
╚══════════════════════════════════════╝
"""
    # 5. Trading pair
    files["5_trading_pair.txt"] = f"""
╔══════════════════════════════════════╗
║  TRADING PAIR                        ║
╠══════════════════════════════════════╣
║  Pair: USDT/USDC                     ║
║  Price: $1.00                        ║
║  Liquidity: ${amount:,}              ║
║  Volume 24h: ${amount*3:,}           ║
╚══════════════════════════════════════╝
"""
    # 6. Withdrawal proof
    files["6_withdrawal_proof.txt"] = f"""
╔══════════════════════════════════════╗
║  WITHDRAWAL PROOF                    ║
╠══════════════════════════════════════╣
║  Amount: {amount//2:,} USDT            ║
║  To: {short(OWNER_WALLETS[chain],12)}  ║
║  Status: COMPLETED                   ║
║  Tx: {rnd_tx(chain)[:40]}…  ║
╚══════════════════════════════════════╝
"""
    # 7. Expiry notice
    files["7_expiry_notice.txt"] = f"""
╔══════════════════════════════════════╗
║  EXPIRY NOTICE                       ║
╠══════════════════════════════════════╣
║  Flash USDT expires in {EXPIRY_DAYS[chain]} days        ║
║  After expiry, tokens freeze.        ║
║  Use before: {(datetime.utcnow()+timedelta(days=EXPIRY_DAYS[chain])).strftime('%Y-%m-%d')}                  ║
║  Renewal fee: {ACTIVATION_FEE[chain]} {chain.upper()}              ║
╚══════════════════════════════════════╝
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    buf.seek(0)
    return buf

# ============================================================
# COMMANDS
# ============================================================
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    db_exec("INSERT OR IGNORE INTO users(uid,username) VALUES(?,?)", (u.id, u.username or ""))
    inc("total_users")
    await update.message.reply_text(
        "⚡ *Flash USDT Bot*\n\n"
        "Generate temporary USDT for gambling & trading.\n"
        "Real USDT nahi hai — par 90–180 din tak trading/gambling mein use hota hai.\n\n"
        "Select:",
        parse_mode="Markdown", reply_markup=main_menu())

async def cmd_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("⛔ Admin only."); return
    rows = db_all("SELECT * FROM flashes ORDER BY id DESC LIMIT 20")
    text = f"📊 Users: {len(db_all('SELECT * FROM users'))}\nFlashes: {len(db_all('SELECT * FROM flashes'))}\n\n"
    text += "\n".join(f"• {r['chain']} — {r['amount']:,} USDT — {'PAID' if r['paid_liquidity'] else 'pending'}" for r in rows[:10])
    await update.message.reply_text(text or "No data.")

# ============================================================
# CALLBACKS
# ============================================================
async def cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer(); d = q.data

    if d == "gen":
        ctx.user_data.clear()
        await q.edit_message_text("⚡ *Generate Flash USDT*\n\nSelect chain:", parse_mode="Markdown", reply_markup=chain_menu("c"))
        return 1

    if d == "use":
        await q.edit_message_text(
            "🎰 *Use in Gambling / Trading*\n\n"
            "Flash USDT ko tum gambling sites (Stake, Roobet, BC.Game) ya DEX trading pairs mein use kar sakte ho.\n\n"
            "Kaise:\n"
            "1. Flash USDT wallet mein generate karo\n"
            "2. Gambling site par deposit karo — balance credit ho jata hai\n"
            "3. Trading pair (USDT/USDC) mein swap karo\n"
            "4. 90–180 din tak use karo, phir expire\n\n"
            "_Expiry ke baad tokens freeze — renewal fee lagti hai._",
            parse_mode="Markdown", reply_markup=main_menu())

    if d == "expiry":
        lines = ["⏳ *Expiry Info*\n"]
        for c, days in EXPIRY_DAYS.items():
            lines.append(f"• *{chain_name(c)}*: {days} days")
        lines.append("\n_Expiry contract mein coded hai — time khatam hone par token transfer/use band ho jata hai._")
        lines.append("\n_Renewal fee: activation fee dobara._")
        await q.edit_message_text("\n".join(lines), parse_mode="Markdown", reply_markup=main_menu())

    if d == "proof":
        row = db_one("SELECT * FROM flashes WHERE uid=? ORDER BY id DESC LIMIT 1", (q.from_user.id,))
        if not row:
            await q.edit_message_text("Pehle Flash USDT generate karo.", reply_markup=main_menu()); return
        buf = make_proof_images(row["chain"], row["contract"], row["txhash"], row["amount"])
        await q.message.reply_document(InputFile(buf, filename=f"flash_proof_{row['chain']}.zip"),
                                       caption="🧾 7 proof images — wallet, tx, contract, gambling, trading, withdrawal, expiry.")
        return ConversationHandler.END

    if d == "my":
        rows = db_all("SELECT * FROM flashes WHERE uid=? ORDER BY id DESC LIMIT 5", (q.from_user.id,))
        if not rows:
            await q.edit_message_text("📊 No flash yet.", reply_markup=main_menu()); return
        lines = ["📊 *Your Flash*\n"]
        for r in rows:
            lines.append(f"• {chain_name(r['chain'])} — {r['amount']:,} USDT\n"
                         f"  Contract: `{r['contract']}`\n"
                         f"  Expiry: {r['expiry']}\n"
                         f"  Status: {'ACTIVE' if r['paid_liquidity'] else 'Pending liquidity'}")
        await q.edit_message_text("\n".join(lines), parse_mode="Markdown", reply_markup=main_menu())

    if d == "fees":
        lines = ["💰 *Fees*\n"]
        for c in ACTIVATION_FEE:
            lines.append(f"• *{chain_name(c)}*: activation `{ACTIVATION_FEE[c]}` {c.upper()} + liquidity `{LIQUIDITY_FEE[c]}` {c.upper()} + gas `{GAS_FEE[c]}`")
        await q.edit_message_text("\n".join(lines), parse_mode="Markdown", reply_markup=main_menu())

    if d == "back":
        await q.edit_message_text("⚡ Menu", reply_markup=main_menu())

    if d.startswith("c_"):
        chain = d.split("_")[1]
        ctx.user_data["chain"] = chain
        ctx.user_data["since"] = int(time.time())
        amount = random.choice([10_000, 50_000, 100_000, 250_000, 500_000])
        ctx.user_data["amount"] = amount
        contract = rnd_addr(chain); txhash = rnd_tx(chain)
        ctx.user_data["contract"] = contract; ctx.user_data["txhash"] = txhash

        expiry = (datetime.utcnow() + timedelta(days=EXPIRY_DAYS[chain])).strftime("%Y-%m-%d")
        db_exec("INSERT INTO flashes(uid,chain,amount,contract,txhash,expiry,created) VALUES(?,?,?,?,?,?,?)",
                (q.from_user.id, chain, amount, contract, txhash, expiry, datetime.utcnow().isoformat()))
        inc("total_flashes")

        await q.edit_message_text(
            f"✅ *Flash USDT Generated*\n\n"
            f"Chain: *{chain_name(chain)}*\n"
            f"Amount: `{amount:,}` USDT (flash)\n"
            f"Contract: `{contract}`\n"
            f"Tx: `{txhash}`\n"
            f"Expiry: *{expiry}* ({EXPIRY_DAYS[chain]} days)\n\n"
            f"⚠️ *Activation required* — `{ACTIVATION_FEE[chain]}` {chain.upper()} gas fee.\n"
            f"Send to:\n`{OWNER_WALLETS[chain]}`\n\n"
            f"_Activate karo, tabhi wallet mein dikhega._",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Pay Activation", callback_data=f"a_{chain}")],
                [InlineKeyboardButton("← Back", callback_data="back")]
            ]))
        return ConversationHandler.END

    if d.startswith("a_"):
        chain = d.split("_")[1]
        ctx.user_data["since"] = int(time.time())
        await q.edit_message_text(
            f"💳 *Activation Fee*\n\n"
            f"Send `{ACTIVATION_FEE[chain]}` {chain.upper()} to:\n`{OWNER_WALLETS[chain]}`\n\n"
            f"Gas: `{GAS_FEE[chain]}`\n\n"
            f"_Tap Verify after sending._",
            parse_mode="Markdown", reply_markup=pay_menu(chain, "activation"))
        return 2

    if d.startswith("v_"):
        _, stage, chain = d.split("_")
        return await do_verify(q, ctx, stage, chain)

    return ConversationHandler.END

async def do_verify(q, ctx, stage, chain):
    since = ctx.user_data.get("since", int(time.time()))
    await q.edit_message_text("🔍 Verifying…")
    ok, msg = await verify(chain, since, stage)
    if not ok:
        await q.edit_message_text(f"❌ *Not found*\n\n{msg}\n\nSend `{ACTIVATION_FEE[chain] if stage=='activation' else LIQUIDITY_FEE[chain]}` {chain.upper()} to `{OWNER_WALLETS[chain]}`",
                                  parse_mode="Markdown", reply_markup=pay_menu(chain, stage))
        return 2

    row = db_one("SELECT * FROM flashes WHERE uid=? AND chain=? ORDER BY id DESC LIMIT 1", (q.from_user.id, chain))
    if stage == "activation":
        db_exec("UPDATE flashes SET paid_activation=1 WHERE id=?", (row["id"],))
        ctx.user_data["since"] = int(time.time())
        await q.edit_message_text(
            f"✅ *Activation Confirmed*\n\n{msg}\n\n"
            f"Ab *liquidity lock* karna hai — `{LIQUIDITY_FEE[chain]}` {chain.upper()}.\n"
            f"Send to:\n`{OWNER_WALLETS[chain]}`\n\n"
            f"_Liquidity lock ke baad flash USDT trading/gambling ke liye ready._",
            parse_mode="Markdown", reply_markup=pay_menu(chain, "liquidity"))
        return 2
    else:
        db_exec("UPDATE flashes SET paid_liquidity=1 WHERE id=?", (row["id"],))
        await q.edit_message_text(
            f"✅ *Liquidity Locked — Flash USDT ACTIVE*\n\n{msg}\n\n"
            f"Amount: `{row['amount']:,}` USDT\n"
            f"Contract: `{row['contract']}`\n"
            f"Expiry: *{row['expiry']}*\n\n"
            f"🎰 Ab gambling/trading mein use karo.\n"
            f"🧾 Proof ke liye 'Proof (7 Images ZIP)' dabao.",
            parse_mode="Markdown", reply_markup=main_menu())
        return ConversationHandler.END

async de