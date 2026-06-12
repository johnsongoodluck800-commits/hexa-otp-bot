# ============================================================
#  Hexaotpbot — FULL VERSION
# ============================================================

import asyncio
import logging
import re
import sqlite3
import os
import requests
import io
from datetime import datetime, timedelta

from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

# ============================================================
#  CONFIG
# ============================================================

BOT_TOKEN     = "8820818095:AAGfoRwUpvH1BnJBR42milBELXmoJVGde9I"
ADMIN_ID      = 8017839068
ADMIN_ID2     = 7493299240
GROUP_CHAT_ID = -1003793881191
GROUP_LINK    = "https://t.me/otpgroup56"
SUPPORT_LINK  = "https://t.me/Goodyboy3"
BOT_USERNAME  = "@Emperor7otpbot"

# ── Membership verification ───────────────────────────────────
REQUIRED_CHANNEL = "@METHOD CHANNEL "
REQUIRED_GROUP   = "@OTP GROUP"
CHANNEL_LINK     = "https://t.me/Muskytech1"
GROUP_JOIN_LINK  = "https://t.me/httpsMuskytech1"

# ── API ───────────────────────────────────────────────────────
API_URL   = "http://93.127.134.108:20190/crapi/mbc/viewstats?"
API_TOKEN = "46NZvdjC7BoeHNCdwfNBgwYiFyyj75-VW07gun8deNE"

# ── Payment ───────────────────────────────────────────────────
OTP_REWARD     = 0.002    # $ per OTP
MIN_WITHDRAWAL = 0.20     # minimum withdrawal in $

NUMBER_EXPIRY  = 3600
POLL_INTERVAL  = 10

# ============================================================
#  LOGGING
# ============================================================

class ColorLog(logging.Formatter):
    G = "\033[32m"; Y = "\033[33m"; R = "\033[31m"; M = "\033[35m"; RESET = "\033[0m"
    FORMATS = {
        logging.DEBUG:    G + "%(asctime)s [DEBUG] %(message)s" + RESET,
        logging.INFO:     G + "%(asctime)s [INFO]  %(message)s" + RESET,
        logging.WARNING:  Y + "%(asctime)s [WARN]  %(message)s" + RESET,
        logging.ERROR:    R + "%(asctime)s [ERROR] %(message)s" + RESET,
        logging.CRITICAL: M + "%(asctime)s [CRIT]  %(message)s" + RESET,
    }
    def format(self, record):
        return logging.Formatter(self.FORMATS.get(record.levelno), datefmt="%Y-%m-%d %H:%M:%S").format(record)

handler = logging.StreamHandler()
handler.setFormatter(ColorLog())
logging.basicConfig(handlers=[handler], level=logging.INFO)
logger = logging.getLogger(__name__)

# ============================================================
#  DATABASE
# ============================================================

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sifra7.db")

def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id        INTEGER PRIMARY KEY,
            username       TEXT,
            full_name      TEXT,
            is_banned      INTEGER DEFAULT 0,
            balance        REAL    DEFAULT 0.0,
            total_earned   REAL    DEFAULT 0.0,
            total_withdrawn REAL   DEFAULT 0.0,
            wallet_address TEXT    DEFAULT NULL,
            joined_at      TEXT    DEFAULT (datetime('now'))
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS numbers (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            number      TEXT UNIQUE NOT NULL,
            country     TEXT NOT NULL,
            service     TEXT NOT NULL,
            status      TEXT DEFAULT 'available',
            assigned_to INTEGER DEFAULT NULL,
            assigned_at TEXT DEFAULT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS otps (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            number      TEXT,
            country     TEXT,
            service     TEXT,
            otp_code    TEXT,
            raw_sms     TEXT,
            user_id     INTEGER,
            received_at TEXT DEFAULT (datetime('now'))
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER,
            amount       REAL,
            wallet       TEXT,
            status       TEXT DEFAULT 'pending',
            requested_at TEXT DEFAULT (datetime('now'))
        )
    """)
    conn.commit()
    conn.close()

# ── User helpers ──────────────────────────────────────────────

def get_or_create_user(user_id, username, full_name):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
    u = c.fetchone()
    if not u:
        c.execute("INSERT INTO users (user_id, username, full_name) VALUES (?,?,?)", (user_id, username, full_name))
        conn.commit()
        c.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
        u = c.fetchone()
    conn.close()
    return dict(u)

def get_all_users():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM users").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def ban_user(uid):
    conn = get_conn(); conn.execute("UPDATE users SET is_banned=1 WHERE user_id=?", (uid,)); conn.commit(); conn.close()

def unban_user(uid):
    conn = get_conn(); conn.execute("UPDATE users SET is_banned=0 WHERE user_id=?", (uid,)); conn.commit(); conn.close()

def get_user_full(user_id):
    conn = get_conn()
    r = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return dict(r) if r else None

def add_balance(user_id, amount):
    conn = get_conn()
    conn.execute("UPDATE users SET balance=balance+?, total_earned=total_earned+? WHERE user_id=?", (amount, amount, user_id))
    conn.commit(); conn.close()

def deduct_balance(user_id, amount):
    conn = get_conn()
    conn.execute("UPDATE users SET balance=balance-?, total_withdrawn=total_withdrawn+? WHERE user_id=?", (amount, amount, user_id))
    conn.commit(); conn.close()

def set_wallet(user_id, wallet):
    conn = get_conn(); conn.execute("UPDATE users SET wallet_address=? WHERE user_id=?", (wallet, user_id)); conn.commit(); conn.close()

def save_withdrawal(user_id, amount, wallet):
    conn = get_conn()
    conn.execute("INSERT INTO withdrawals (user_id, amount, wallet) VALUES (?,?,?)", (user_id, amount, wallet))
    conn.commit(); conn.close()

def get_pending_withdrawals():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM withdrawals WHERE status='pending' ORDER BY requested_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_pending_amount(user_id):
    conn = get_conn()
    r = conn.execute("SELECT SUM(amount) as t FROM withdrawals WHERE user_id=? AND status='pending'", (user_id,)).fetchone()
    conn.close()
    return r["t"] or 0.0

def approve_withdrawal(wid):
    conn = get_conn(); conn.execute("UPDATE withdrawals SET status='approved' WHERE id=?", (wid,)); conn.commit(); conn.close()

def reject_withdrawal(wid):
    conn = get_conn(); conn.execute("UPDATE withdrawals SET status='rejected' WHERE id=?", (wid,)); conn.commit(); conn.close()

# ── Number helpers ────────────────────────────────────────────

def add_number(number, country, service):
    conn = get_conn()
    try:
        conn.execute("INSERT OR IGNORE INTO numbers (number, country, service) VALUES (?,?,?)", (number, country, service))
        conn.commit(); return True
    except Exception: return False
    finally: conn.close()

def get_all_services():
    conn = get_conn()
    rows = conn.execute("SELECT DISTINCT service FROM numbers WHERE status='available' ORDER BY service").fetchall()
    conn.close()
    return [r["service"] for r in rows]

def get_countries_by_service(service):
    conn = get_conn()
    rows = conn.execute(
        "SELECT country, COUNT(*) as cnt FROM numbers WHERE status='available' AND service=? GROUP BY country ORDER BY country",
        (service,)
    ).fetchall()
    conn.close()
    return [(r["country"], r["cnt"]) for r in rows]

def get_countries_with_count():
    conn = get_conn()
    rows = conn.execute("SELECT country, COUNT(*) as cnt FROM numbers WHERE status='available' GROUP BY country ORDER BY country").fetchall()
    conn.close()
    return [(r["country"], r["cnt"]) for r in rows]

def get_services_by_country(country):
    conn = get_conn()
    rows = conn.execute("SELECT DISTINCT service FROM numbers WHERE status='available' AND country=?", (country,)).fetchall()
    conn.close()
    return [r["service"] for r in rows]

user_seen_numbers = {}

def assign_number(user_id, country, service):
    import random as _r
    conn = get_conn()
    conn.execute("UPDATE numbers SET status='available', assigned_to=NULL, assigned_at=NULL WHERE assigned_to=? AND status='assigned'", (user_id,))
    conn.commit()
    seen  = user_seen_numbers.get(user_id, set())
    rows  = conn.execute("SELECT id, number FROM numbers WHERE status='available' AND country=? AND service=?", (country, service)).fetchall()
    unseen = [r for r in rows if r["number"] not in seen]
    if not unseen:
        user_seen_numbers[user_id] = set()
        unseen = rows
    if not unseen: conn.close(); return None
    row = _r.choice(unseen)
    conn.execute("UPDATE numbers SET status='assigned', assigned_to=?, assigned_at=datetime('now') WHERE id=?", (user_id, row["id"]))
    conn.commit(); conn.close()
    user_seen_numbers.setdefault(user_id, set()).add(row["number"])
    return row["number"]

def get_assigned_number(user_id):
    conn = get_conn()
    r = conn.execute("SELECT * FROM numbers WHERE assigned_to=? AND status='assigned'", (user_id,)).fetchone()
    conn.close()
    return dict(r) if r else None

def mark_number_used(number):
    conn = get_conn(); conn.execute("UPDATE numbers SET status='used', assigned_to=NULL WHERE number=?", (number,)); conn.commit(); conn.close()

def release_expired_numbers():
    conn = get_conn()
    conn.execute("UPDATE numbers SET status='available', assigned_to=NULL, assigned_at=NULL WHERE status='assigned' AND assigned_at IS NOT NULL AND (strftime('%s','now') - strftime('%s', assigned_at)) > ?", (NUMBER_EXPIRY,))
    conn.commit(); conn.close()

def get_stock_count():
    conn = get_conn()
    r = conn.execute("SELECT COUNT(*) as cnt FROM numbers WHERE status='available'").fetchone()
    conn.close(); return r["cnt"]

def get_number_by_value(number):
    conn = get_conn()
    r = conn.execute("SELECT * FROM numbers WHERE number=?", (number,)).fetchone()
    conn.close(); return dict(r) if r else None

def delete_numbers_by_country(country):
    conn = get_conn()
    count = conn.execute("SELECT COUNT(*) as cnt FROM numbers WHERE country=?", (country,)).fetchone()["cnt"]
    conn.execute("DELETE FROM numbers WHERE country=?", (country,)); conn.commit(); conn.close(); return count

def save_otp(number, country, service, otp_code, user_id, raw_sms):
    conn = get_conn()
    conn.execute("INSERT INTO otps (number, country, service, otp_code, user_id, raw_sms) VALUES (?,?,?,?,?,?)", (number, country, service, otp_code, user_id, raw_sms))
    conn.commit(); conn.close()

def get_otp_stats():
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) as cnt FROM otps").fetchone()["cnt"]
    today = conn.execute("SELECT COUNT(*) as cnt FROM otps WHERE date(received_at)=date('now')").fetchone()["cnt"]
    conn.close(); return total, today

# ============================================================
#  HELPERS
# ============================================================

def is_admin(user_id): return user_id in (ADMIN_ID, ADMIN_ID2)

COUNTRY_CODES_BY_PREFIX = {
    "1": ("USA", "🇺🇸"), "52": ("Mexico", "🇲🇽"), "55": ("Brazil", "🇧🇷"),
    "57": ("Colombia", "🇨🇴"), "51": ("Peru", "🇵🇪"), "54": ("Argentina", "🇦🇷"),
    "56": ("Chile", "🇨🇱"), "58": ("Venezuela", "🇻🇪"), "593": ("Ecuador", "🇪🇨"),
    "591": ("Bolivia", "🇧🇴"), "595": ("Paraguay", "🇵🇾"), "598": ("Uruguay", "🇺🇾"),
    "592": ("Guyana", "🇬🇾"), "597": ("Suriname", "🇸🇷"), "53": ("Cuba", "🇨🇺"),
    "509": ("Haiti", "🇭🇹"), "502": ("Guatemala", "🇬🇹"), "504": ("Honduras", "🇭🇳"),
    "503": ("El Salvador", "🇸🇻"), "505": ("Nicaragua", "🇳🇮"), "506": ("Costa Rica", "🇨🇷"),
    "507": ("Panama", "🇵🇦"), "7": ("Russia", "🇷🇺"), "33": ("France", "🇫🇷"),
    "34": ("Spain", "🇪🇸"), "39": ("Italy", "🇮🇹"), "44": ("UK", "🇬🇧"),
    "49": ("Germany", "🇩🇪"), "31": ("Netherlands", "🇳🇱"), "32": ("Belgium", "🇧🇪"),
    "41": ("Switzerland", "🇨🇭"), "43": ("Austria", "🇦🇹"), "46": ("Sweden", "🇸🇪"),
    "47": ("Norway", "🇳🇴"), "45": ("Denmark", "🇩🇰"), "358": ("Finland", "🇫🇮"),
    "48": ("Poland", "🇵🇱"), "420": ("Czech Republic", "🇨🇿"), "36": ("Hungary", "🇭🇺"),
    "40": ("Romania", "🇷🇴"), "359": ("Bulgaria", "🇧🇬"), "30": ("Greece", "🇬🇷"),
    "351": ("Portugal", "🇵🇹"), "380": ("Ukraine", "🇺🇦"), "375": ("Belarus", "🇧🇾"),
    "90": ("Turkey", "🇹🇷"), "353": ("Ireland", "🇮🇪"), "370": ("Lithuania", "🇱🇹"),
    "371": ("Latvia", "🇱🇻"), "372": ("Estonia", "🇪🇪"), "381": ("Serbia", "🇷🇸"),
    "385": ("Croatia", "🇭🇷"), "386": ("Slovenia", "🇸🇮"), "387": ("Bosnia", "🇧🇦"),
    "382": ("Montenegro", "🇲🇪"), "355": ("Albania", "🇦🇱"), "373": ("Moldova", "🇲🇩"),
    "374": ("Armenia", "🇦🇲"), "994": ("Azerbaijan", "🇦🇿"), "995": ("Georgia", "🇬🇪"),
    "91": ("India", "🇮🇳"), "92": ("Pakistan", "🇵🇰"), "880": ("Bangladesh", "🇧🇩"),
    "94": ("Sri Lanka", "🇱🇰"), "977": ("Nepal", "🇳🇵"), "93": ("Afghanistan", "🇦🇫"),
    "86": ("China", "🇨🇳"), "81": ("Japan", "🇯🇵"), "82": ("South Korea", "🇰🇷"),
    "84": ("Vietnam", "🇻🇳"), "66": ("Thailand", "🇹🇭"), "60": ("Malaysia", "🇲🇾"),
    "62": ("Indonesia", "🇮🇩"), "63": ("Philippines", "🇵🇭"), "65": ("Singapore", "🇸🇬"),
    "95": ("Myanmar", "🇲🇲"), "855": ("Cambodia", "🇰🇭"), "856": ("Laos", "🇱🇦"),
    "98": ("Iran", "🇮🇷"), "61": ("Australia", "🇦🇺"), "64": ("New Zealand", "🇳🇿"),
    "996": ("Kyrgyzstan", "🇰🇬"), "998": ("Uzbekistan", "🇺🇿"), "992": ("Tajikistan", "🇹🇯"),
    "993": ("Turkmenistan", "🇹🇲"), "963": ("Syria", "🇸🇾"), "964": ("Iraq", "🇮🇶"),
    "966": ("Saudi Arabia", "🇸🇦"), "971": ("UAE", "🇦🇪"), "972": ("Israel", "🇮🇱"),
    "974": ("Qatar", "🇶🇦"), "965": ("Kuwait", "🇰🇼"), "968": ("Oman", "🇴🇲"),
    "967": ("Yemen", "🇾🇪"), "962": ("Jordan", "🇯🇴"), "961": ("Lebanon", "🇱🇧"),
    "973": ("Bahrain", "🇧🇭"), "970": ("Palestine", "🇵🇸"),
    "20": ("Egypt", "🇪🇬"), "27": ("South Africa", "🇿🇦"), "212": ("Morocco", "🇲🇦"),
    "213": ("Algeria", "🇩🇿"), "216": ("Tunisia", "🇹🇳"), "218": ("Libya", "🇱🇾"),
    "221": ("Senegal", "🇸🇳"), "222": ("Mauritania", "🇲🇷"), "223": ("Mali", "🇲🇱"),
    "224": ("Guinea", "🇬🇳"), "225": ("Ivory Coast", "🇨🇮"), "226": ("Burkina Faso", "🇧🇫"),
    "227": ("Niger", "🇳🇪"), "228": ("Togo", "🇹🇬"), "229": ("Benin", "🇧🇯"),
    "230": ("Mauritius", "🇲🇺"), "231": ("Liberia", "🇱🇷"), "232": ("Sierra Leone", "🇸🇱"),
    "233": ("Ghana", "🇬🇭"), "234": ("Nigeria", "🇳🇬"), "235": ("Chad", "🇹🇩"),
    "237": ("Cameroon", "🇨🇲"), "238": ("Cape Verde", "🇨🇻"), "241": ("Gabon", "🇬🇦"),
    "242": ("Congo", "🇨🇬"), "243": ("DR Congo", "🇨🇩"), "244": ("Angola", "🇦🇴"),
    "249": ("Sudan", "🇸🇩"), "250": ("Rwanda", "🇷🇼"), "251": ("Ethiopia", "🇪🇹"),
    "252": ("Somalia", "🇸🇴"), "253": ("Djibouti", "🇩🇯"), "254": ("Kenya", "🇰🇪"),
    "255": ("Tanzania", "🇹🇿"), "256": ("Uganda", "🇺🇬"), "257": ("Burundi", "🇧🇮"),
    "258": ("Mozambique", "🇲🇿"), "260": ("Zambia", "🇿🇲"), "261": ("Madagascar", "🇲🇬"),
    "263": ("Zimbabwe", "🇿🇼"), "264": ("Namibia", "🇳🇦"), "265": ("Malawi", "🇲🇼"),
    "266": ("Lesotho", "🇱🇸"), "267": ("Botswana", "🇧🇼"), "211": ("South Sudan", "🇸🇸"),
    "220": ("Gambia", "🇬🇲"),
}

COUNTRY_INFO = {
    "nigeria": ("🇳🇬", "NG"), "ghana": ("🇬🇭", "GH"), "kenya": ("🇰🇪", "KE"),
    "south africa": ("🇿🇦", "ZA"), "ethiopia": ("🇪🇹", "ET"), "tanzania": ("🇹🇿", "TZ"),
    "uganda": ("🇺🇬", "UG"), "senegal": ("🇸🇳", "SN"), "cameroon": ("🇨🇲", "CM"),
    "ivory coast": ("🇨🇮", "CI"), "mali": ("🇲🇱", "ML"), "burkina faso": ("🇧🇫", "BF"),
    "guinea": ("🇬🇳", "GN"), "togo": ("🇹🇬", "TG"), "benin": ("🇧🇯", "BJ"),
    "niger": ("🇳🇪", "NE"), "rwanda": ("🇷🇼", "RW"), "zambia": ("🇿🇲", "ZM"),
    "zimbabwe": ("🇿🇼", "ZW"), "angola": ("🇦🇴", "AO"), "congo": ("🇨🇬", "CG"),
    "dr congo": ("🇨🇩", "CD"), "mozambique": ("🇲🇿", "MZ"), "madagascar": ("🇲🇬", "MG"),
    "malawi": ("🇲🇼", "MW"), "namibia": ("🇳🇦", "NA"), "botswana": ("🇧🇼", "BW"),
    "liberia": ("🇱🇷", "LR"), "sierra leone": ("🇸🇱", "SL"), "gambia": ("🇬🇲", "GM"),
    "gabon": ("🇬🇦", "GA"), "chad": ("🇹🇩", "TD"), "sudan": ("🇸🇩", "SD"),
    "south sudan": ("🇸🇸", "SS"), "somalia": ("🇸🇴", "SO"), "djibouti": ("🇩🇯", "DJ"),
    "burundi": ("🇧🇮", "BI"), "lesotho": ("🇱🇸", "LS"), "mauritius": ("🇲🇺", "MU"),
    "cape verde": ("🇨🇻", "CV"), "egypt": ("🇪🇬", "EG"), "morocco": ("🇲🇦", "MA"),
    "tunisia": ("🇹🇳", "TN"), "algeria": ("🇩🇿", "DZ"), "libya": ("🇱🇾", "LY"),
    "syria": ("🇸🇾", "SY"), "iraq": ("🇮🇶", "IQ"), "saudi arabia": ("🇸🇦", "SA"),
    "uae": ("🇦🇪", "AE"), "qatar": ("🇶🇦", "QA"), "kuwait": ("🇰🇼", "KW"),
    "bahrain": ("🇧🇭", "BH"), "oman": ("🇴🇲", "OM"), "yemen": ("🇾🇪", "YE"),
    "jordan": ("🇯🇴", "JO"), "lebanon": ("🇱🇧", "LB"), "israel": ("🇮🇱", "IL"),
    "palestine": ("🇵🇸", "PS"), "iran": ("🇮🇷", "IR"), "usa": ("🇺🇸", "US"),
    "canada": ("🇨🇦", "CA"), "uk": ("🇬🇧", "GB"), "germany": ("🇩🇪", "DE"),
    "france": ("🇫🇷", "FR"), "italy": ("🇮🇹", "IT"), "spain": ("🇪🇸", "ES"),
    "portugal": ("🇵🇹", "PT"), "netherlands": ("🇳🇱", "NL"), "belgium": ("🇧🇪", "BE"),
    "switzerland": ("🇨🇭", "CH"), "austria": ("🇦🇹", "AT"), "sweden": ("🇸🇪", "SE"),
    "norway": ("🇳🇴", "NO"), "denmark": ("🇩🇰", "DK"), "finland": ("🇫🇮", "FI"),
    "poland": ("🇵🇱", "PL"), "czech republic": ("🇨🇿", "CZ"), "hungary": ("🇭🇺", "HU"),
    "romania": ("🇷🇴", "RO"), "bulgaria": ("🇧🇬", "BG"), "greece": ("🇬🇷", "GR"),
    "croatia": ("🇭🇷", "HR"), "serbia": ("🇷🇸", "RS"), "ukraine": ("🇺🇦", "UA"),
    "russia": ("🇷🇺", "RU"), "turkey": ("🇹🇷", "TR"), "belarus": ("🇧🇾", "BY"),
    "moldova": ("🇲🇩", "MD"), "lithuania": ("🇱🇹", "LT"), "latvia": ("🇱🇻", "LV"),
    "estonia": ("🇪🇪", "EE"), "albania": ("🇦🇱", "AL"), "bosnia": ("🇧🇦", "BA"),
    "slovenia": ("🇸🇮", "SI"), "montenegro": ("🇲🇪", "ME"), "ireland": ("🇮🇪", "IE"),
    "georgia": ("🇬🇪", "GE"), "armenia": ("🇦🇲", "AM"), "azerbaijan": ("🇦🇿", "AZ"),
    "india": ("🇮🇳", "IN"), "pakistan": ("🇵🇰", "PK"), "bangladesh": ("🇧🇩", "BD"),
    "sri lanka": ("🇱🇰", "LK"), "nepal": ("🇳🇵", "NP"), "afghanistan": ("🇦🇫", "AF"),
    "china": ("🇨🇳", "CN"), "japan": ("🇯🇵", "JP"), "south korea": ("🇰🇷", "KR"),
    "vietnam": ("🇻🇳", "VN"), "thailand": ("🇹🇭", "TH"), "malaysia": ("🇲🇾", "MY"),
    "indonesia": ("🇮🇩", "ID"), "philippines": ("🇵🇭", "PH"), "singapore": ("🇸🇬", "SG"),
    "myanmar": ("🇲🇲", "MM"), "cambodia": ("🇰🇭", "KH"), "uzbekistan": ("🇺🇿", "UZ"),
    "kazakhstan": ("🇰🇿", "KZ"), "kyrgyzstan": ("🇰🇬", "KG"), "tajikistan": ("🇹🇯", "TJ"),
    "brazil": ("🇧🇷", "BR"), "colombia": ("🇨🇴", "CO"), "mexico": ("🇲🇽", "MX"),
    "argentina": ("🇦🇷", "AR"), "chile": ("🇨🇱", "CL"), "peru": ("🇵🇪", "PE"),
    "venezuela": ("🇻🇪", "VE"), "ecuador": ("🇪🇨", "EC"), "bolivia": ("🇧🇴", "BO"),
    "cuba": ("🇨🇺", "CU"), "haiti": ("🇭🇹", "HT"), "guatemala": ("🇬🇹", "GT"),
    "australia": ("🇦🇺", "AU"), "new zealand": ("🇳🇿", "NZ"),
}

SERVICE_ICONS = {
    "WHATSAPP": "📱", "FACEBOOK": "📘", "INSTAGRAM": "📸", "TELEGRAM": "✈️",
    "GOOGLE": "🔍", "TWITTER": "🐦", "TIKT