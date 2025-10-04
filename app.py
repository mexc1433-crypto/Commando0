from flask import Flask, request, jsonify, render_template_string
import logging
import sqlite3
from datetime import datetime, timedelta
import requests
import threading
import time
import os
from dotenv import load_dotenv
import json
from flask_cors import CORS
import tempfile
import hmac
import hashlib
from urllib.parse import parse_qsl
from functools import wraps
import shutil
import jwt
import secrets
import zipfile

# تكوين اللوغارتميات
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# تحميل متغيرات البيئة
load_dotenv()

# بيانات التطبيق
KEY = os.getenv("KEY", "73hks9dKUe2028jd")
BOT_TOKEN = os.getenv("BOT_TOKEN", "8097344560:AAE5QaLTg3ZLnEDpk7PF4ATohvvjARA1-is")
ADMIN_ID = int(os.getenv("ADMIN_ID", "6434711549"))

# مفاتيح التشفير
JWT_SECRET = "commando_jwt_secret_2024_v2"
XTOKEN_SECRET = "commando_xtoken_secret_2024_v2"
HMAC_SECRET = "commando_hmac_secret_2024_v2"

# تخزين التوكنات والنونس
active_tokens = {}
used_nonces = set()
otp_storage = {}

# مسارات الملفات
LEADERBOARD_FILE = "leaderboard.json"
WITHDRAW_LOG = "withdrawals.log"
PARTNERSHIP_LOG = "partnerships.log"
TASKS_FILE = "tasks.json"
GAME_LOGS_FILE = "game_logs.json"
REFERRALS_FILE = "referrals.json"
TEMP_USERS_FILE = "temp_users.json"

_file_lock = threading.Lock()

# تهيئة Flask
app = Flask(__name__)
CORS(app, origins=['*'], methods=['GET', 'POST', 'OPTIONS'], allow_headers=['*'])

class SecuritySystem:
    def __init__(self):
        self.admin_roles = {
            'owner': ['all'],
            'super_admin': ['users', 'withdrawals', 'tasks', 'stats', 'settings', 'security'],
            'admin': ['users', 'tasks', 'stats'],
            'moderator': ['users', 'tasks']
        }
    
    def debug_otp_storage(self):
        """عرض حالة تخزين OTP للأغراض التشخيصية"""
        logger.info("📱 Current OTP Storage:")
        for key, data in otp_storage.items():
            logger.info(f"  🔑 {key}: {data}")
        return len(otp_storage)
    
    def generate_jwt(self, user_id, role='user', expires_minutes=5):
        """إنشاء JWT token"""
        payload = {
            'user_id': user_id,
            'role': role,
            'exp': datetime.utcnow() + timedelta(minutes=expires_minutes),
            'iat': datetime.utcnow()
        }
        return jwt.encode(payload, JWT_SECRET, algorithm='HS256')
    
    def verify_jwt(self, token):
        """التحقق من JWT token"""
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=['HS256'])
            return payload
        except jwt.ExpiredSignatureError:
            logger.error("JWT token expired")
            return None
        except jwt.InvalidTokenError:
            logger.error("Invalid JWT token")
            return None
    
    def generate_xtoken(self, user_id):
        """إنشاء X-Token (صلاحية 2 دقيقة)"""
        timestamp = int(time.time())
        payload = f"{user_id}:{timestamp}:{XTOKEN_SECRET}"
        token = hashlib.sha256(payload.encode()).hexdigest()
        
        # تخزين التوكن
        active_tokens[token] = {
            'user_id': user_id,
            'created_at': timestamp,
            'expires_at': timestamp + 120  # 2 دقيقة
        }
        
        logger.info(f"✅ X-Token generated for user {user_id}")
        return token
    
    def verify_xtoken(self, token):
        """التحقق من X-Token"""
        if token not in active_tokens:
            logger.error(f"❌ X-Token not found: {token}")
            return None
        
        token_data = active_tokens[token]
        if time.time() > token_data['expires_at']:
            del active_tokens[token]
            logger.error(f"❌ X-Token expired: {token}")
            return None
        
        logger.info(f"✅ X-Token verified for user {token_data['user_id']}")
        return token_data
    
    def generate_nonce(self):
        """إنشاء Nonce فريد"""
        nonce = secrets.token_hex(16)
        used_nonces.add(nonce)
        logger.info(f"✅ Nonce generated: {nonce[:8]}...")
        return nonce
    
    def verify_nonce(self, nonce):
        """التحقق من Nonce"""
        if nonce in used_nonces:
            logger.error(f"❌ Duplicate nonce: {nonce[:8]}...")
            return False
        
        used_nonces.add(nonce)
        logger.info(f"✅ Nonce verified: {nonce[:8]}...")
        return True
    
    def generate_hmac_signature(self, data):
        """إنشاء توقيع HMAC"""
        message = ''.join(str(v) for v in data.values())
        signature = hmac.new(
            HMAC_SECRET.encode(), 
            message.encode(), 
            hashlib.sha256
        ).hexdigest()
        
        logger.info(f"✅ HMAC signature generated: {signature[:16]}...")
        return signature
    
    def verify_hmac_signature(self, data, signature):
        """التحقق من توقيع HMAC"""
        expected_signature = self.generate_hmac_signature(data)
        
        if not hmac.compare_digest(expected_signature, signature):
            logger.error(f"❌ HMAC signature mismatch. Expected: {expected_signature[:16]}..., Got: {signature[:16]}...")
            return False
        
        logger.info("✅ HMAC signature verified")
        return True
    
    def generate_otp(self, user_id, action):
        """إنشاء وإرسال رمز OTP مكون من 6 أرقام - الإصدار المصحح"""
        otp = ''.join([str(secrets.randbelow(10)) for _ in range(6)])
        expires_at = time.time() + 300  # 5 دقائق
        
        # تنظيف أي OTP قديم لنفس المستخدم والإجراء
        key = f"{user_id}_{action}"
        if key in otp_storage:
            del otp_storage[key]
        
        otp_storage[key] = {
            'otp': otp,
            'expires_at': expires_at,
            'used': False,
            'created_at': time.time()
        }
        
        logger.info(f"✅ OTP generated for user {user_id}, action {action}: {otp}")
        
        # ✅ إرسال OTP إلى المستخدم عبر Telegram
        message = f"🔐 رمز التحقق الخاص بك: {otp}\n⏰ صلاحية الرمز: 5 دقائق\n📋 الإجراء: {action}"
        send_success = send_message_to_user(user_id, message)
        
        if send_success:
            logger.info(f"✅ OTP sent successfully to user {user_id}")
        else:
            logger.error(f"❌ Failed to send OTP to user {user_id}")
        
        self.debug_otp_storage()
        return otp
    
    def verify_otp(self, user_id, action, otp):
        """التحقق من رمز OTP مع تسجيل تفصيلي - الإصدار المصحح"""
        key = f"{user_id}_{action}"
        
        logger.info(f"🔍 Verifying OTP - Key: {key}, OTP: {otp}")
        self.debug_otp_storage()
        
        # تنظيف OTPات المنتهية أولاً
        current_time = time.time()
        expired_keys = []
        for k, data in otp_storage.items():
            if current_time > data['expires_at']:
                expired_keys.append(k)
        
        for k in expired_keys:
            del otp_storage[k]
            logger.info(f"🧹 Cleared expired OTP: {k}")
        
        if key not in otp_storage:
            logger.error(f"❌ OTP key not found: {key}")
            return False
        
        otp_data = otp_storage[key]
        
        logger.info(f"📊 OTP Data: {otp_data}, Current Time: {current_time}")
        
        if current_time > otp_data['expires_at']:
            logger.error(f"❌ OTP expired - Key: {key}, Expires: {otp_data['expires_at']}, Current: {current_time}")
            del otp_storage[key]
            return False
        
        if otp_data['used']:
            logger.error(f"❌ OTP already used - Key: {key}")
            return False
        
        # ✅ إصلاح المقارنة - تأكد من أن كلا القيمتين نصية
        if str(otp_data['otp']) != str(otp):
            logger.error(f"❌ OTP mismatch - Key: {key}, Expected: {otp_data['otp']}, Got: {otp}")
            return False
        
        # ✅ إذا كل شيء صحيح
        otp_storage[key]['used'] = True
        logger.info(f"✅ OTP verified successfully - Key: {key}")
        return True
    
    def check_admin_permission(self, admin_id, required_permission):
        """التحقق من صلاحيات المشرف"""
        try:
            conn = sqlite3.connect('bot.db')
            cursor = conn.cursor()
            cursor.execute('SELECT role FROM admins WHERE user_id = ?', (admin_id,))
            result = cursor.fetchone()
            conn.close()
            
            if not result:
                logger.error(f"❌ Admin not found: {admin_id}")
                return False
            
            role = result[0]
            if role == 'owner':
                logger.info(f"✅ Owner access granted for {admin_id}")
                return True
            
            allowed_permissions = self.admin_roles.get(role, [])
            has_permission = required_permission in allowed_permissions
            
            if has_permission:
                logger.info(f"✅ Permission granted for {admin_id}: {required_permission}")
            else:
                logger.error(f"❌ Permission denied for {admin_id}: {required_permission}")
            
            return has_permission
            
        except Exception as e:
            logger.error(f"❌ Error checking admin permission: {e}")
            return False
    
    def log_security_event(self, event_type, user_id, details):
        """تسجيل أحداث الأمان"""
        try:
            conn = sqlite3.connect('bot.db')
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO security_logs (event_type, user_id, details, ip_address, user_agent, created_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'))
            ''', (event_type, user_id, str(details), request.remote_addr, request.headers.get('User-Agent', '')))
            conn.commit()
            conn.close()
            
            logger.warning(f"🚨 Security Event: {event_type} - User: {user_id} - Details: {details}")
            
        except Exception as e:
            logger.error(f"❌ Error logging security event: {e}")

# إنشاء كائن الأمان العالمي
security_system = SecuritySystem()

# ديكورات الحماية
def telegram_only(f):
    """التحقق من أن الطلب قادم من Telegram فقط"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # في التطوير، نتخطى هذا التحقق
        if os.environ.get('ENVIRONMENT') == 'development':
            return f(*args, **kwargs)
            
        user_agent = request.headers.get('User-Agent', '')
        referer = request.headers.get('Referer', '')
        
        is_telegram = ('Telegram' in user_agent or 
                      't.me' in referer or 
                      'telegram.org' in referer)
        
        if not is_telegram:
            security_system.log_security_event(
                'NON_TELEGRAM_ACCESS', 
                request.remote_addr, 
                {'user_agent': user_agent, 'referer': referer}
            )
            return jsonify({'success': False, 'error': 'Telegram access only'}), 403
        
        return f(*args, **kwargs)
    return decorated_function

def jwt_required(f):
    """التحقق من JWT token"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # في التطوير، نتخطى هذا التحقق
        if os.environ.get('ENVIRONMENT') == 'development':
            return f(*args, **kwargs)
            
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        if not token:
            return jsonify({'success': False, 'error': 'JWT token required'}), 401
        
        payload = security_system.verify_jwt(token)
        if not payload:
            return jsonify({'success': False, 'error': 'Invalid or expired JWT'}), 401
        
        request.user_id = payload['user_id']
        request.user_role = payload['role']
        
        return f(*args, **kwargs)
    return decorated_function

def xtoken_required(f):
    """التحقق من X-Token"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # في التطوير، نتخطى هذا التحقق
        if os.environ.get('ENVIRONMENT') == 'development':
            return f(*args, **kwargs)
            
        xtoken = request.headers.get('X-Token', '')
        
        if not xtoken:
            return jsonify({'success': False, 'error': 'X-Token required'}), 401
        
        token_data = security_system.verify_xtoken(xtoken)
        if not token_data:
            return jsonify({'success': False, 'error': 'Invalid or expired X-Token'}), 401
        
        request.user_id = token_data['user_id']
        
        return f(*args, **kwargs)
    return decorated_function

def hmac_required(f):
    """التحقق من توقيع HMAC"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # في التطوير، نتخطى هذا التحقق
        if os.environ.get('ENVIRONMENT') == 'development':
            return f(*args, **kwargs)
            
        data = request.get_json() or {}
        signature = request.headers.get('X-Signature', '')
        nonce = request.headers.get('X-Nonce', '')
        timestamp = request.headers.get('X-Timestamp', '')
        
        # التحقق من الطابع الزمني (لا يزيد عن 30 ثانية)
        if not timestamp or abs(time.time() - float(timestamp)) > 30:
            return jsonify({'success': False, 'error': 'Invalid timestamp'}), 401
        
        # التحقق من Nonce
        if not security_system.verify_nonce(nonce):
            return jsonify({'success': False, 'error': 'Duplicate request'}), 401
        
        # التحقق من التوقيع
        verification_data = {
            'data': data,
            'nonce': nonce,
            'timestamp': timestamp
        }
        
        if not security_system.verify_hmac_signature(verification_data, signature):
            security_system.log_security_event(
                'INVALID_HMAC', 
                request.remote_addr, 
                {'data': data}
            )
            return jsonify({'success': False, 'error': 'Invalid signature'}), 401
        
        return f(*args, **kwargs)
    return decorated_function

def development_only(f):
    """ديكور للسماح في وضع التطوير فقط"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        logger.info("🔧 Development mode - Skipping security checks")
        return f(*args, **kwargs)
    return decorated_function

def otp_required(action):
    """التحقق من رمز OTP - الإصدار المصحح"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # في التطوير، نتخطى هذا التحقق للاختبار
            if os.environ.get('ENVIRONMENT') == 'development':
                logger.info(f"🔧 Development mode - Skipping OTP for {action}")
                return f(*args, **kwargs)
                
            data = request.get_json() or {}
            user_id = data.get('user_id')
            otp = data.get('otp')
            
            if not user_id or not otp:
                return jsonify({'success': False, 'error': 'User ID and OTP required'}), 401
            
            # ✅ تسجيل تفصيلي للتصحيح
            logger.info(f"🔍 OTP Verification - User: {user_id}, Action: {action}, OTP: {otp}")
            security_system.debug_otp_storage()
            
            if not security_system.verify_otp(user_id, action, otp):
                return jsonify({'success': False, 'error': 'Invalid OTP'}), 401
            
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def admin_required(permission=None):
    """التحقق من صلاحيات المشرف"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            data = request.get_json() or {}
            admin_id = data.get('admin_id')
            
            if not admin_id:
                return jsonify({'success': False, 'error': 'Admin ID required'}), 401
            
            if permission and not security_system.check_admin_permission(admin_id, permission):
                return jsonify({'success': False, 'error': 'Insufficient permissions'}), 403
            
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# تحميل الإعدادات
def load_settings():
    try:
        with open('settings.json', 'r', encoding='utf-8') as f:
            settings = json.load(f)
            
        logger.info("✅ Settings loaded successfully")
        return settings
        
    except Exception as e:
        logger.error(f"❌ Error loading settings: {e}")
        return get_default_settings()

def get_default_settings():
    """الإعدادات الافتراضية"""
    return {
        "MIN_WITHDRAWAL": 15,
        "DAILY_AD_LIMIT": 50,
        "REFERRAL_BONUS": 3,
        "COMBO_GAME_REWARD": 5,
        "COMBO_GAME_COOLDOWN": 24,
        "XP_PER_AD": 10,
        "XP_PER_REFERRAL": 50,
        "XP_PER_TASK": 20,
        "XP_PER_GAME_WIN": 30,
        "LEVELS_XP_REQUIREMENT": [0, 100, 250, 500, 1000, 2000, 4000, 8000, 16000, 32000],
        "REQUIRED_CHANNELS": [
            {
                "url": "https://t.me/Commando_chat",
                "title": "جروب المناقشة",
                "description": "تواصل مع بقية المستخدمين وتفاعل معهم"
            },
            {
                "url": "https://t.me/COMMANDO_CRYPTO",
                "title": "القناة الرسمية",
                "description": "أحدث الأخبار والتحديثات"
            }
        ],
        "PAYMENT_METHODS": [
            {
                "id": "ton",
                "name": "محفظة TON",
                "icon": "fas fa-wallet",
                "category": "digital"
            },
            {
                "id": "binance",
                "name": "Binance",
                "icon": "fas fa-exchange-alt",
                "category": "exchange"
            },
            {
                "id": "bybit",
                "name": "Bybit",
                "icon": "fas fa-exchange-alt",
                "category": "exchange"
            },
            {
                "id": "usdt",
                "name": "USDT",
                "icon": "fas fa-coins",
                "category": "digital"
            },
            {
                "id": "vodafone",
                "name": "فودافون كاش",
                "icon": "fas fa-mobile-alt",
                "category": "local"
            },
            {
                "id": "orange",
                "name": "أورانج كاش",
                "icon": "fas fa-mobile-alt",
                "category": "local"
            }
        ],
        "SECURITY": {
            "JWT_EXPIRY_MINUTES": 5,
            "XTOKEN_EXPIRY_MINUTES": 2,
            "OTP_EXPIRY_MINUTES": 5
        }
    }

def save_settings():
    try:
        with open('settings.json', 'w', encoding='utf-8') as f:
            json.dump(SETTINGS, f, ensure_ascii=False, indent=2)
        logger.info("✅ Settings saved successfully")
        return True
    except Exception as e:
        logger.error(f"❌ Error saving settings: {e}")
        return False

# تحميل الإعدادات
SETTINGS = load_settings()

def write_json_atomic(path, data):
    """كتابة JSON بطريقة آمنة"""
    tmp_fd, tmp_path = tempfile.mkstemp(dir='.', prefix='tmp_', text=True)
    try:
        with os.fdopen(tmp_fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
        return True
    except Exception as e:
        logger.error(f"❌ Error writing JSON: {e}")
        try:
            os.remove(tmp_path)
        except Exception:
            pass
        return False

def notify_admin(text):
    """إرسال رسالة للأدمن"""
    if not BOT_TOKEN:
        logger.info(f"📢 Admin notification: {text}")
        return
        
    payload = {
        "chat_id": ADMIN_ID,
        "text": text
    }
    try:
        response = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json=payload, timeout=10)
        if response.ok:
            logger.info("✅ Admin notified successfully")
        else:
            logger.error(f"❌ Failed to notify admin: {response.text}")
    except Exception as e:
        logger.error(f"❌ Failed to notify admin: {e}")

def send_message_to_user(user_id, text, parse_mode=None):
    """إرسال رسالة لمستخدم"""
    if not BOT_TOKEN:
        logger.info(f"📱 Message to {user_id}: {text}")
        return True
        
    try:
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
        payload = {"chat_id": user_id, "text": text}

        if parse_mode:
            payload["parse_mode"] = parse_mode

        response = requests.post(url, json=payload, timeout=8)
        if response.ok:
            logger.info(f"✅ Message sent to user {user_id}")
            return True
        else:
            logger.error(f"❌ Failed to send message to {user_id}: {response.text}")
            return False
    except Exception as e:
        logger.error(f"❌ Failed to send message to {user_id}: {e}")
        return False

# نظام التحقق الآمن
def validate_telegram_data(init_data_str):
    try:
        parsed_data = dict(parse_qsl(init_data_str))
        data_to_check = '\n'.join(sorted([f"{k}={v}" for k, v in parsed_data.items() if k != 'hash']))
        secret_key = hmac.new("WebAppData".encode(), BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_to_check.encode(), hashlib.sha256).hexdigest()

        if calculated_hash == parsed_data.get('hash'):
            user_data = json.loads(parsed_data.get('user', '{}'))
            logger.info(f"✅ Telegram data validated for user: {user_data.get('id')}")
            return user_data
        
        logger.error("❌ Invalid Telegram data hash")
        return None
    except Exception as e:
        logger.error(f"❌ Failed to validate initData: {e}")
        return None

# قاعدة البيانات
def get_db_connection():
    """الحصول على اتصال بقاعدة البيانات"""
    try:
        conn = sqlite3.connect('bot.db', check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception as e:
        logger.error(f"❌ Error getting database connection: {e}")
        raise

def fix_database_schema():
    """إصلاح هيكل قاعدة البيانات وإضافة الأعمدة المفقودة"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # التحقق من وجود الأعمدة وإضافتها إذا كانت مفقودة
        columns_to_add = [
            'xp INTEGER DEFAULT 0',
            'last_combo_play DATETIME',
            'ip_address TEXT',
            'created_at DATETIME DEFAULT CURRENT_TIMESTAMP',
            'last_ad_watch DATETIME'
        ]
        
        for column_def in columns_to_add:
            try:
                column_name = column_def.split(' ')[0]
                cursor.execute(f"SELECT {column_name} FROM users LIMIT 1")
                logger.info(f"✅ Column exists: {column_name}")
            except sqlite3.OperationalError:
                # العمود غير موجود، قم بإضافته
                cursor.execute(f"ALTER TABLE users ADD COLUMN {column_def}")
                logger.info(f"✅ Added column: {column_def}")
        
        conn.commit()
        conn.close()
        logger.info("✅ Database schema fixed successfully")
    except Exception as e:
        logger.error(f"❌ Error fixing database schema: {e}")

def init_db():
    """تهيئة قاعدة البيانات"""
    try:
        conn = sqlite3.connect('bot.db', check_same_thread=False)
        cursor = conn.cursor()

        # جدول المستخدمين
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            balance REAL DEFAULT 0,
            invites INTEGER DEFAULT 0,
            ads_watched_today INTEGER DEFAULT 0,
            level INTEGER DEFAULT 1,
            points INTEGER DEFAULT 0,
            xp INTEGER DEFAULT 0,
            is_admin BOOLEAN DEFAULT FALSE,
            banned BOOLEAN DEFAULT FALSE,
            is_subscribed BOOLEAN DEFAULT TRUE,
            last_ad_watch DATETIME,
            last_combo_play DATETIME,
            ip_address TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        ''')

        # جدول الإحالات
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER,
            referred_id INTEGER,
            reward_claimed BOOLEAN DEFAULT FALSE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (referrer_id) REFERENCES users (id),
            FOREIGN KEY (referred_id) REFERENCES users (id)
        )
        ''')

        # جدول عمليات السحب
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL,
            method TEXT,
            address TEXT,
            status TEXT DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        ''')

        # جدول طلبات الشراكة
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS partnership_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            channel_name TEXT,
            channel_link TEXT,
            channel_description TEXT,
            status TEXT DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        ''')

        # إضافة مستخدم مسؤول إذا لم يكن موجودًا
        cursor.execute("SELECT * FROM users WHERE id = ?", (ADMIN_ID,))
        admin = cursor.fetchone()
        if not admin:
            cursor.execute(
                "INSERT INTO users (id, username, first_name, balance, is_admin, is_subscribed) VALUES (?, ?, ?, ?, ?, ?)",
                (ADMIN_ID, "admin", "Admin", 1000, True, True)
            )
            logger.info("✅ Admin user created")

        conn.commit()
        conn.close()
        logger.info("✅ Database initialized successfully")
        
    except Exception as e:
        logger.error(f"❌ Error initializing database: {e}")

def init_security_tables():
    """تهيئة جداول نظام الأمان"""
    try:
        conn = sqlite3.connect('bot.db')
        cursor = conn.cursor()

        # جدول المشرفين
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            username TEXT,
            role TEXT DEFAULT 'admin',
            permissions TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        ''')

        # جدول سجلات الأمان
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS security_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT,
            user_id INTEGER,
            details TEXT,
            ip_address TEXT,
            user_agent TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        ''')

        # جدول الحظر التلقائي
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS auto_bans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            reason TEXT,
            duration_hours INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            expires_at DATETIME,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        ''')

        # إضافة المالك كمسؤول
        cursor.execute("SELECT * FROM admins WHERE user_id = ?", (ADMIN_ID,))
        owner = cursor.fetchone()
        if not owner:
            cursor.execute(
                "INSERT INTO admins (user_id, username, role, permissions) VALUES (?, ?, ?, ?)",
                (ADMIN_ID, "owner", "owner", "all")
            )
            logger.info("✅ Owner admin added")

        conn.commit()
        conn.close()
        logger.info("✅ Security tables initialized successfully")
        
    except Exception as e:
        logger.error(f"❌ Error initializing security tables: {e}")

# استدعاء الدوال قبل تهيئة قاعدة البيانات
fix_database_schema()
init_db()
init_security_tables()

def get_user(user_id):
    """جلب بيانات مستخدم"""
    try:
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
        conn.close()
        
        if user:
            logger.info(f"✅ User found: {user_id}")
        else:
            logger.warning(f"⚠️ User not found: {user_id}")
            
        return user
    except Exception as e:
        logger.error(f"❌ Error getting user {user_id}: {e}")
        return None

def update_user(user_id, **kwargs):
    """تحديث بيانات مستخدم مع التحقق من الصلاحية"""
    try:
        # التحقق من وجود المستخدم أولاً
        user = get_user(user_id)
        if not user:
            logger.error(f"❌ User {user_id} not found for update")
            return False
            
        conn = get_db_connection()
        cursor = conn.cursor()

        set_clause = ', '.join([f"{key} = ?" for key in kwargs.keys()])
        values = list(kwargs.values())
        values.append(user_id)

        cursor.execute(f"UPDATE users SET {set_clause} WHERE id = ?", values)
        conn.commit()
        conn.close()
        
        logger.info(f"✅ User {user_id} updated successfully: {kwargs}")
        return True
    except Exception as e:
        logger.error(f"❌ Error updating user {user_id}: {e}")
        return False

def add_user(user_id, username, first_name, last_name=None, invitor=None, ip_address=None):
    """إضافة مستخدم جديد"""
    try:
        existing_user = get_user(user_id)
        if existing_user:
            logger.info(f"✅ User already exists: {user_id}")
            return True

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "INSERT INTO users (id, username, first_name, last_name, is_subscribed, balance, invites, ads_watched_today, level, points, xp, is_admin, banned, ip_address) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                username or f'user_{user_id}',
                first_name or 'User',
                last_name or '',
                True,
                0.0,
                0,
                0,
                1,
                0,
                0,
                False,
                False,
                ip_address
            )
        )
        conn.commit()
        conn.close()
        
        logger.info(f"✅ New user added successfully: {user_id}")

        if invitor:
            try:
                invitor = int(invitor)
                referrer = get_user(invitor)
                if referrer and referrer['id'] != user_id:
                    referral_bonus = SETTINGS.get('REFERRAL_BONUS', 3)
                    new_balance = referrer['balance'] + referral_bonus
                    new_invites = referrer['invites'] + 1
                    xp_reward = SETTINGS.get('XP_PER_REFERRAL', 50)
                    new_xp = referrer['xp'] + xp_reward
                    update_user(invitor, balance=new_balance, invites=new_invites, xp=new_xp)

                    referrals_data = {}
                    if os.path.exists(REFERRALS_FILE):
                        try:
                            with open(REFERRALS_FILE, 'r', encoding='utf-8') as f:
                                referrals_data = json.load(f)
                        except:
                            pass

                    if str(invitor) not in referrals_data:
                        referrals_data[str(invitor)] = []
                    
                    if user_id not in referrals_data[str(invitor)]:
                        referrals_data[str(invitor)].append(user_id)

                    with open(REFERRALS_FILE, 'w', encoding='utf-8') as f:
                        json.dump(referrals_data, f, ensure_ascii=False, indent=2)

                    notify_admin(f"✅ Referral applied: referrer={invitor} got +{referral_bonus} CMD and +{xp_reward} XP")
                    logger.info(f"✅ Referral processed: {invitor} -> {user_id}")
            except Exception as e:
                logger.error(f"❌ Error processing referral: {e}")

        return True

    except Exception as e:
        logger.error(f"❌ Error adding user {user_id}: {e}")
        return False

def add_user_temp(user_id, username, first_name, last_name=None, invitor=None):
    """إضافة مستخدم مؤقت"""
    try:
        temp_users = {}
        if os.path.exists(TEMP_USERS_FILE):
            try:
                with open(TEMP_USERS_FILE, 'r', encoding='utf-8') as f:
                    temp_users = json.load(f)
            except:
                pass

        temp_users[str(user_id)] = [username, first_name, last_name, invitor]
        
        with open(TEMP_USERS_FILE, 'w', encoding='utf-8') as f:
            json.dump(temp_users, f, ensure_ascii=False)
        
        logger.info(f"✅ Temp user added: {user_id}")
        return True
    except Exception as e:
        logger.error(f"❌ Error adding temp user {user_id}: {e}")
        return False

# نظام المستويات والخبرة
def calculate_level(xp):
    """حساب المستوى بناءً على نقاط الخبرة"""
    levels_xp = SETTINGS.get('LEVELS_XP_REQUIREMENT', [0, 100, 250, 500, 1000, 2000, 4000, 8000, 16000, 32000])
    for level, required_xp in enumerate(levels_xp):
        if xp < required_xp:
            return max(1, level)
    return len(levels_xp)

def add_xp(user_id, xp_amount):
    """إضافة نقاط خبرة للمستخدم مع تحديث المستوى"""
    try:
        user = get_user(user_id)
        if not user:
            logger.error(f"❌ User {user_id} not found for XP update")
            return
        
        new_xp = user['xp'] + xp_amount
        new_level = calculate_level(new_xp)
        
        update_data = {'xp': new_xp}
        level_up = False
        
        if new_level > user['level']:
            update_data['level'] = new_level
            level_bonus = new_level * 2
            update_data['balance'] = user['balance'] + level_bonus
            level_up = True
        
        success = update_user(user_id, **update_data)
        
        if success and level_up:
            send_message_to_user(user_id, f"🎉 مبروك! لقد وصلت إلى المستوى {new_level} وحصلت على {level_bonus} CMD مكافأة!")
            logger.info(f"✅ User {user_id} leveled up to {new_level}")
            
    except Exception as e:
        logger.error(f"❌ Error adding XP to user {user_id}: {e}")

# وظائف الصيانة التلقائية
def reset_daily_ads():
    """إعادة تعيين الإعلانات اليومية"""
    while True:
        try:
            now = datetime.now()
            next_midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            time_to_wait = (next_midnight - now).total_seconds()
            
            time.sleep(time_to_wait)
            
            conn = get_db_connection()
            conn.execute('UPDATE users SET ads_watched_today = 0')
            conn.commit()
            conn.close()
            
            logger.info("✅ Daily ads reset for all users")
        except Exception as e:
            logger.error(f"❌ Error in reset_daily_ads: {e}")
            time.sleep(3600)

def update_leaderboard():
    """تحديث قائمة المتصدرين"""
    while True:
        try:
            time.sleep(3600)  # كل ساعة
            
            conn = get_db_connection()
            users = conn.execute(
                'SELECT id, username, first_name, balance, level, xp FROM users WHERE banned = 0 ORDER BY balance DESC LIMIT 20'
            ).fetchall()
            conn.close()

            leaderboard = []
            for user in users:
                leaderboard.append({
                    'id': user['id'],
                    'username': user['username'],
                    'first_name': user['first_name'],
                    'balance': user['balance'],
                    'level': user['level'],
                    'xp': user['xp']
                })

            with open(LEADERBOARD_FILE, 'w', encoding='utf-8') as f:
                json.dump(leaderboard, f, ensure_ascii=False, indent=2)
            
            logger.info("✅ Leaderboard updated")
        except Exception as e:
            logger.error(f"❌ Error in update_leaderboard: {e}")
            time.sleep(3600)

def backup_database():
    """إنشاء نسخة احتياطية من قاعدة البيانات"""
    try:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = f"backup_bot_{timestamp}.db"
        shutil.copy2('bot.db', backup_file)
        logger.info(f"✅ Database backup created: {backup_file}")
        
        # حذف النسخ الاحتياطية القديمة (احتفظ بأخر 5 نسخ فقط)
        backup_files = [f for f in os.listdir('.') if f.startswith('backup_bot_') and f.endswith('.db')]
        backup_files.sort(reverse=True)
        for old_backup in backup_files[5:]:
            os.remove(old_backup)
            logger.info(f"✅ Deleted old backup: {old_backup}")
            
    except Exception as e:
        logger.error(f"❌ Error creating database backup: {e}")

def auto_backup():
    """نسخ احتياطي تلقائي كل ساعتين"""
    while True:
        try:
            time.sleep(7200)  # ساعتين
            
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_dir = f"backups/backup_{timestamp}"
            os.makedirs(backup_dir, exist_ok=True)
            
            # نسخ الملفات المهمة
            files_to_backup = [
                'bot.db',
                'settings.json',
                'tasks.json',
                'leaderboard.json',
                'referrals.json'
            ]
            
            for file in files_to_backup:
                if os.path.exists(file):
                    shutil.copy2(file, backup_dir)
            
            # إنشاء ملف مضغوط
            with zipfile.ZipFile(f"{backup_dir}.zip", 'w') as zipf:
                for root, dirs, files in os.walk(backup_dir):
                    for file in files:
                        zipf.write(os.path.join(root, file))
            
            # تنظيف المجلد المؤقت
            shutil.rmtree(backup_dir)
            
            # حذف النسخ القديمة (الاحتفاظ بآخر 10 نسخ)
            backup_files = [f for f in os.listdir('.') if f.startswith('backups/backup_') and f.endswith('.zip')]
            backup_files.sort(reverse=True)
            for old_backup in backup_files[10:]:
                os.remove(old_backup)
            
            logger.info(f"✅ Auto backup created: {backup_dir}.zip")
            
        except Exception as e:
            logger.error(f"❌ Error in auto backup: {e}")

def auto_maintenance():
    """صيانة تلقائية لقاعدة البيانات"""
    while True:
        try:
            time.sleep(3600)  # كل ساعة
            
            # إنشاء نسخة احتياطية
            backup_database()
            
            # تنظيف السجلات القديمة
            clean_old_logs()
            
            logger.info("✅ Auto-maintenance completed successfully")
            
        except Exception as e:
            logger.error(f"❌ Error in auto-maintenance: {e}")
            time.sleep(3600)

def clean_old_logs():
    """تنظيف السجلات القديمة"""
    try:
        # حفظ فقط آخر 1000 سطر في ملفات السجل
        log_files = [WITHDRAW_LOG, PARTNERSHIP_LOG]
        
        for log_file in log_files:
            if os.path.exists(log_file):
                with open(log_file, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                
                if len(lines) > 1000:
                    with open(log_file, 'w', encoding='utf-8') as f:
                        f.writelines(lines[-1000:])
                        
                logger.info(f"✅ Cleaned old logs: {log_file}")
    except Exception as e:
        logger.error(f"❌ Error cleaning old logs: {e}")

def reset_daily_data():
    """إعادة تعيين البيانات اليومية لجميع المستخدمين"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # إعادة تعيين الإعلانات اليومية
        cursor.execute('UPDATE users SET ads_watched_today = 0')
        
        conn.commit()
        conn.close()
        logger.info("✅ Daily data reset successfully")
    except Exception as e:
        logger.error(f"❌ Error resetting daily data: {e}")

# نظام الحظر التلقائي
def check_auto_ban(user_id):
    """التحقق من الحظر التلقائي"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT * FROM auto_bans 
            WHERE user_id = ? AND expires_at > datetime('now')
        ''', (user_id,))
        
        active_ban = cursor.fetchone()
        conn.close()
        
        return bool(active_ban)
        
    except Exception as e:
        logger.error(f"❌ Error checking auto ban: {e}")
        return False

def add_auto_ban(user_id, reason, duration_hours=24):
    """إضافة حظر تلقائي"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        expires_at = datetime.now() + timedelta(hours=duration_hours)
        
        cursor.execute('''
            INSERT INTO auto_bans (user_id, reason, duration_hours, expires_at)
            VALUES (?, ?, ?, ?)
        ''', (user_id, reason, duration_hours, expires_at))
        
        conn.commit()
        conn.close()
        
        security_system.log_security_event(
            'AUTO_BAN_ADDED', 
            user_id, 
            {'reason': reason, 'duration': duration_hours}
        )
        
        logger.info(f"✅ Auto ban added for user {user_id}: {reason}")
        
    except Exception as e:
        logger.error(f"❌ Error adding auto ban: {e}")

# تحميل ملفات HTML و CSS
try:
    with open('index.html', 'r', encoding='utf-8') as f:
        index_html = f.read()
    with open('admin.html', 'r', encoding='utf-8') as f:
        admin_html = f.read()
    with open('style.css', 'r', encoding='utf-8') as f:
        style_file = f.read()
    with open('script.js', 'r', encoding='utf-8') as f:
        script_file = f.read()
        
    logger.info("✅ Template files loaded successfully")
except Exception as e:
    logger.error(f"❌ Error loading template files: {e}")
    index_html = "<h1>COMMANDO Bot - تطبيق الربح</h1><p>Application is running</p>"
    admin_html = "<h1>Admin Panel</h1>"
    style_file = "body { font-family: Arial, sans-serif; }"
    script_file = "console.log('Script loaded');"

# Routes الأساسية
@app.route('/', methods=['GET'])
def index():
    logger.info("📄 Home page accessed")
    return index_html

@app.route('/style.css')
def style():
    return style_file, 200, {'Content-Type': 'text/css; charset=utf-8'}

@app.route('/script.js')
def script():
    return script_file, 200, {'Content-Type': 'application/javascript; charset=utf-8'}

@app.route('/settings')
def get_settings():
    logger.info("⚙️ Settings requested")
    return jsonify(SETTINGS), 200, {'Content-Type': 'application/json; charset=utf-8'}

@app.route('/admin/panel', methods=['GET'])
def admin_panel():
    try:
        key = request.args.get('key')
        admin_id = request.args.get('admin_id')
        
        if key != KEY or not admin_id:
            logger.error("❌ Unauthorized admin panel access")
            return '''
            <div style="display: flex; justify-content: center; align-items: center; height: 100vh; background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%); color: white; flex-direction: column;">
                <h1 style="color: #ff6b6b;">⛔ غير مصرح بالوصول</h1>
                <p>أنت لا تملك الصلاحيات اللازمة للوصول إلى لوحة التحكم.</p>
                <button onclick="window.location.href='/'" style="margin-top: 20px; padding: 10px 20px; background: #0f3460; color: white; border: none; border-radius: 5px; cursor: pointer;">
                    العودة إلى التطبيق
                </button>
            </div>
            ''', 403
        
        admin_user = get_user(int(admin_id))
        if not admin_user or not admin_user['is_admin']:
            logger.error(f"❌ Admin not found or not authorized: {admin_id}")
            return '''
            <div style="display: flex; justify-content: center; align-items: center; height: 100vh; background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%); color: white; flex-direction: column;">
                <h1 style="color: #ff6b6b;">⛔ فشل التحقق من الهوية</h1>
                <p>لا تملك صلاحيات المسؤول</p>
                <button onclick="window.location.href='/'" style="margin-top: 20px; padding: 10px 20px; background: #0f3460; color: white; border: none; border-radius: 5px; cursor: pointer;">
                    العودة إلى التطبيق
                </button>
            </div>
            ''', 403
        
        logger.info(f"✅ Admin panel accessed by: {admin_id}")
        return admin_html
    except Exception as e:
        logger.error(f"❌ Error in admin panel: {e}")
        return "Internal Server Error", 500

def query_db(query, args=(), one=False):
    """استعلام قاعدة البيانات"""
    try:
        con = sqlite3.connect("bot.db")
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        cur.execute(query, args)
        rv = cur.fetchall()
        con.commit()
        con.close()
        return (rv[0] if rv else None) if one else rv
    except Exception as e:
        logger.error(f"❌ Error querying database: {e}")
        return []

@app.route("/admin/users")
def show_table():
    try:
        if request.args.get('key') != KEY:
            logger.error("❌ Unauthorized table access")
            return '', 404

        name = 'users'
        rows = query_db(f"SELECT * FROM {name}")
        logger.info(f"✅ Table accessed: {name}")
        return render_template_string("""
        <h2>جدول: {{name}}</h2>
        <table border="1" cellpadding="5">
          <tr>
            {% for col in rows[0].keys() %}
              <th>{{col}}</th>
            {% endfor %}
          </tr>
          {% for row in rows %}
            <tr>
              {% for col in row.keys() %}
                <td>{{row[col]}}</td>
              {% endfor %}
            </tr>
          {% endfor %}
        </table>
        """, name=name, rows=rows)
    except Exception as e:
        logger.error(f"❌ Error showing table: {e}")
        return "Internal Server Error", 500

@app.route('/telegram_webhook', methods=['POST'])
def telegram_webhook():
    """Webhook للتليجرام"""
    try:
        update = request.get_json()
        if not update:
            return '', 200

        message = update.get('message') or update.get('edited_message')
        if not message:
            return '', 200

        user = message.get('from')
        if not user:
            return '', 200

        user_id = user['id']
        username = user.get('username', '')
        first_name = user.get('first_name', '')
        last_name = user.get('last_name', '')
        text = message.get('text', '')

        existing_user = get_user(user_id)
        
        if not existing_user:
            invitor = None
            if text.startswith('/start'):
                parts = text.split()
                if len(parts) > 1 and parts[1].startswith('ref'):
                    try:
                        invitor = int(parts[1][3:])
                        logger.info(f"✅ Referral detected: {invitor} -> {user_id}")
                    except:
                        pass
            
            add_user_temp(user_id, username, first_name, last_name, invitor)

        web_app_url = "https://commandomaney.pythonanywhere.com"
        welcome_text = (
            "مرحباً بك في COMMANDO! ✨\n\n"
            "الرجاء الاشتراك في القنوات أدناه لتفعيل حسابك والبدء في الربح:\n\n"
            "📢 قنوات الاشتراك الإجباري:\n"
            "• @Commando_chat - جروب المناقشة\n"
            "• @COMMANDO_CRYPTO - القناة الرسمية\n"
            "• @Commandotr - تدريب التداول\n"
            "• @Commandoforex - تحليلات فوركس\n\n"
            "بعد الاشتراك في جميع القنوات، اضغط على الزر أدناه لفتح التطبيق والبدء في الربح:"
        )
        
        keyboard = {
            "inline_keyboard": [[
                {
                    "text": "🚀 فتح التطبيق والبدء في الربح",
                    "web_app": {"url": web_app_url}
                }
            ]]
        }
        
        payload = {
            "chat_id": user_id,
            "text": welcome_text,
            "reply_markup": keyboard,
            "parse_mode": "HTML"
        }
        
        try:
            response = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", 
                        json=payload, timeout=10)
            if response.ok:
                logger.info(f"✅ Welcome message sent to user {user_id}")
            else:
                logger.error(f"❌ Failed to send welcome message: {response.text}")
        except Exception as e:
            logger.error(f"❌ Failed to send welcome message: {e}")
            send_message_to_user(user_id, welcome_text + f"\n\n{web_app_url}")

        return '', 200

    except Exception as e:
        logger.error(f"❌ Error in webhook: {e}")
        return '', 200

# APIs الأمنية الجديدة
@app.route('/api/security/generate-tokens', methods=['POST'])
@telegram_only
def api_generate_tokens():
    """إنشاء التوكنات الأمنية"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        
        if not user_id:
            return jsonify({'success': False, 'error': 'User ID required'})
        
        # إنشاء جميع التوكنات
        jwt_token = security_system.generate_jwt(user_id)
        xtoken = security_system.generate_xtoken(user_id)
        nonce = security_system.generate_nonce()
        
        logger.info(f"✅ Tokens generated for user {user_id}")
        
        return jsonify({
            'success': True,
            'jwt_token': jwt_token,
            'xtoken': xtoken,
            'nonce': nonce,
            'expires_in': {
                'jwt': 300,  # 5 دقائق
                'xtoken': 120  # 2 دقيقة
            }
        })
        
    except Exception as e:
        logger.error(f"❌ Error generating tokens: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/security/send-otp', methods=['POST'])
@jwt_required
@xtoken_required
def api_send_otp():
    """إرسال رمز OTP"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        action = data.get('action')  # 'withdraw', 'login', etc.

        if not all([user_id, action]):
            return jsonify({'success': False, 'error': 'User ID and action required'})

        # إنشاء وإرسال OTP (يتم الإرسال داخل generate_otp الآن)
        otp = security_system.generate_otp(user_id, action)

        security_system.log_security_event(
            'OTP_SENT', 
            user_id, 
            {'action': action}
        )

        logger.info(f"✅ OTP sent to user {user_id} for action {action}")

        return jsonify({
            'success': True,
            'message': 'OTP sent successfully'
        })

    except Exception as e:
        logger.error(f"❌ Error sending OTP: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API للسحب مع OTP - النسخة المصححة
@app.route('/api/secure-withdraw', methods=['POST'])
@jwt_required
@xtoken_required
@hmac_required
@otp_required('withdraw')
def api_secure_withdraw():
    """سحب آمن مع تحقق مزدوج - النسخة المصححة"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        amount = float(data.get('amount', 0))
        method = data.get('method')
        address = data.get('address')

        logger.info(f"🔐 Secure withdraw attempt - User: {user_id}, Amount: {amount}, Method: {method}")

        if not all([user_id, amount, method, address]):
            logger.error("❌ Missing required fields in secure withdrawal")
            return jsonify({'success': False, 'error': 'جميع الحقول مطلوبة'})

        user = get_user(user_id)
        if not user:
            logger.error(f"❌ User not found: {user_id}")
            return jsonify({'success': False, 'error': 'المستخدم غير موجود'})

        min_withdrawal = SETTINGS.get('MIN_WITHDRAWAL', 15)
        if amount < min_withdrawal:
            return jsonify({'success': False, 'error': f'الحد الأدنى للسحب هو {min_withdrawal} CMD'})

        if user['balance'] < amount:
            return jsonify({'success': False, 'error': 'رصيدك غير كافي للسحب'})

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO withdrawals (user_id, amount, method, address) VALUES (?, ?, ?, ?)",
            (user_id, amount, method, address)
        )
        conn.commit()
        conn.close()

        new_balance = user['balance'] - amount
        update_user(user_id, balance=new_balance)

        line = f"{datetime.now().isoformat()} | user_id {user_id} withdraw {amount} CMD ({method}) to {address}\n"
        with open(WITHDRAW_LOG, 'a', encoding='utf-8') as f:
            f.write(line)

        notify_admin(f"🔐 Secure withdrawal request:\nUser: {user_id}\nAmount: {amount} CMD\nMethod: {method}\nAddress: {address}")

        security_system.log_security_event(
            'SECURE_WITHDRAWAL', 
            user_id, 
            {'amount': amount, 'method': method}
        )
        
        logger.info(f"✅ Secure withdrawal processed for user {user_id}")
        
        return jsonify({
            'success': True,
            'message': 'تم إرسال طلب السحب بنجاح! سيتم معالجته خلال 24 ساعة',
            'new_balance': new_balance
        })

    except Exception as e:
        logger.error(f"❌ Error in secure withdrawal: {e}")
        return jsonify({'success': False, 'error': f'حدث خطأ: {str(e)}'})

# API للسحب الطارئ بدون OTP
@app.route('/api/emergency-withdraw', methods=['POST'])
@jwt_required
@xtoken_required
@hmac_required
def api_emergency_withdraw():
    """سحب طارئ بدون OTP للطوارئ فقط"""
    try:
        data = request.get_json()
        user_id = data.get('user_id')
        amount = float(data.get('amount', 0))
        method = data.get('method')
        address = data.get('address')

        logger.info(f"🚨 EMERGENCY WITHDRAW - User: {user_id}, Amount: {amount}")

        if not all([user_id, amount, method, address]):
            return jsonify({'success': False, 'error': 'جميع الحقول مطلوبة'})

        user = get_user(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'المستخدم غير موجود'})

        min_withdrawal = SETTINGS.get('MIN_WITHDRAWAL', 15)
        if amount < min_withdrawal:
            return jsonify({'success': False, 'error': f'الحد الأدنى للسحب هو {min_withdrawal} CMD'})

        if user['balance'] < amount:
            return jsonify({'success': False, 'error': 'رصيدك غير كافي للسحب'})

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO withdrawals (user_id, amount, method, address) VALUES (?, ?, ?, ?)",
            (user_id, amount, method, address)
        )
        conn.commit()
        conn.close()

        new_balance = user['balance'] - amount
        update_user(user_id, balance=new_balance)

        line = f"🚨 EMERGENCY - {datetime.now().isoformat()} | user_id {user_id} withdraw {amount} CMD ({method}) to {address}\n"
        with open(WITHDRAW_LOG, 'a', encoding='utf-8') as f:
            f.write(line)

        notify_admin(f"🚨 EMERGENCY WITHDRAWAL:\nUser: {user_id}\nAmount: {amount} CMD\nMethod: {method}\nAddress: {address}")

        logger.info(f"✅ Emergency withdrawal processed for user {user_id}")
        
        return jsonify({
            'success': True,
            'message': 'تم إرسال طلب السحب بنجاح (وضع الطوارئ)!',
            'new_balance': new_balance
        })

    except Exception as e:
        logger.error(f"❌ Error in emergency withdrawal: {e}")
        return jsonify({'success': False, 'error': f'حدث خطأ: {str(e)}'})

# APIs إدارة المشرفين
@app.route('/api/admin/add-admin', methods=['POST'])
@admin_required('owner')
def api_add_admin():
    """إضافة مشرف جديد"""
    try:
        data = request.get_json()
        admin_id = data.get('admin_id')
        target_user_id = data.get('target_user_id')
        role = data.get('role', 'admin')
        permissions = data.get('permissions', '')
        
        conn = sqlite3.connect('bot.db')
        cursor = conn.cursor()
        
        cursor.execute(
            "INSERT OR REPLACE INTO admins (user_id, role, permissions) VALUES (?, ?, ?)",
            (target_user_id, role, permissions)
        )
        
        conn.commit()
        conn.close()
        
        security_system.log_security_event(
            'ADMIN_ADDED', 
            admin_id, 
            {'target_user': target_user_id, 'role': role}
        )
        
        logger.info(f"✅ Admin added: {target_user_id} by {admin_id}")
        
        return jsonify({'success': True, 'message': 'Admin added successfully'})
        
    except Exception as e:
        logger.error(f"❌ Error adding admin: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/security-logs', methods=['POST'])
@admin_required('stats')
def api_security_logs():
    """الحصول على سجلات الأمان"""
    try:
        data = request.get_json()
        admin_id = data.get('admin_id')
        days = data.get('days', 7)
        
        conn = sqlite3.connect('bot.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT * FROM security_logs 
            WHERE created_at >= datetime('now', ?) 
            ORDER BY created_at DESC
        ''', (f'-{days} days',))
        
        logs = cursor.fetchall()
        conn.close()
        
        logs_data = []
        for log in logs:
            logs_data.append({
                'id': log[0],
                'event_type': log[1],
                'user_id': log[2],
                'details': log[3],
                'ip_address': log[4],
                'user_agent': log[5],
                'created_at': log[6]
            })
        
        logger.info(f"✅ Security logs retrieved by admin {admin_id}")
        
        return jsonify({'success': True, 'logs': logs_data})
        
    except Exception as e:
        logger.error(f"❌ Error getting security logs: {e}")
        return jsonify({'success': False, 'error': str(e)})

# APIs للمستخدمين
@app.route('/api/user-data', methods=['POST', 'OPTIONS'])
@telegram_only
def api_user_data():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})

        try:
            user_id = int(user_id)
        except (ValueError, TypeError):
            return jsonify({'success': False, 'error': 'Invalid user ID format'})

        # التحقق من الحظر التلقائي
        if check_auto_ban(user_id):
            return jsonify({'success': False, 'error': 'Your account is temporarily banned for security reasons'}), 403

        user = get_user(user_id)
        
        if not user:
            logger.info(f"👤 User {user_id} not found, creating new user...")
            
            username = data.get('username', f'user_{user_id}')
            first_name = data.get('firstName', 'User')
            last_name = data.get('lastName', '')
            
            success = add_user(user_id, username, first_name, last_name)
            if success:
                user = get_user(user_id)
                logger.info(f"✅ New user created successfully: {user_id}")
                notify_admin(f"📱 New user registered:\nID: {user_id}\nUsername: {username}\nName: {first_name} {last_name}")
            else:
                logger.error(f"❌ Failed to create user: {user_id}")
                return jsonify({'success': False, 'error': 'Failed to create user account'})

        if not user:
            return jsonify({'success': False, 'error': 'User not found'})

        user_data = {
            'id': user['id'],
            'username': user['username'] or '',
            'first_name': user['first_name'] or '',
            'last_name': user['last_name'] or '',
            'balance': float(user['balance'] or 0),
            'invites': int(user['invites'] or 0),
            'adsWatchedToday': int(user['ads_watched_today'] or 0),
            'level': int(user['level'] or 1),
            'points': int(user['points'] or 0),
            'xp': int(user['xp'] or 0),
            'isAdmin': bool(user['is_admin']),
            'isSubscribed': bool(user['is_subscribed']),
            'last_combo_play': user['last_combo_play'],
            'last_ad_watch': user['last_ad_watch']
        }

        logger.info(f"✅ User data retrieved for: {user_id}")

        return jsonify({
            'success': True,
            'user': user_data,
            'settings': SETTINGS
        })

    except Exception as e:
        logger.error(f"❌ Error in user-data API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/create-user', methods=['POST', 'OPTIONS'])
@telegram_only
def api_create_user():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        username = data.get('username', '')
        first_name = data.get('firstName', '')
        last_name = data.get('lastName', '')

        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})

        try:
            user_id = int(user_id)
        except (ValueError, TypeError):
            return jsonify({'success': False, 'error': 'Invalid user ID format'})

        existing_user = get_user(user_id)
        if existing_user:
            return jsonify({'success': True, 'message': 'User already exists', 'user_id': user_id})

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "INSERT INTO users (id, username, first_name, last_name, is_subscribed, balance, invites, ads_watched_today, level, points, xp, is_admin, banned) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                username or f'user_{user_id}',
                first_name or 'User',
                last_name or '',
                False,
                0.0,
                0,
                0,
                1,
                0,
                0,
                False,
                False
            )
        )
        conn.commit()
        conn.close()

        logger.info(f"✅ User created via API: {user_id}")
        return jsonify({'success': True, 'message': 'User created successfully', 'user_id': user_id})

    except Exception as e:
        logger.error(f"❌ Error in create-user API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/update-user', methods=['POST', 'OPTIONS'])
@telegram_only
def api_update_user():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('id')
        
        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})

        update_data = {}
        for key in ['balance', 'invites', 'ads_watched_today', 'level', 'points', 'xp']:
            if key in data:
                update_data[key] = data[key]
        
        if update_data:
            success = update_user(user_id, **update_data)
            if not success:
                return jsonify({'success': False, 'error': 'Failed to update user'})

        logger.info(f"✅ User updated: {user_id}")
        return jsonify({'success': True})

    except Exception as e:
        logger.error(f"❌ Error in update-user API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API للإحالات
@app.route('/api/get_referrals', methods=['GET'])
@telegram_only
def api_get_referrals():
    try:
        user_id = request.args.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})

        referrals_data = {}
        if os.path.exists(REFERRALS_FILE):
            try:
                with open(REFERRALS_FILE, 'r', encoding='utf-8') as f:
                    referrals_data = json.load(f)
            except Exception as e:
                logger.error(f"❌ Error loading referrals file: {e}")

        referred_ids = referrals_data.get(str(user_id), [])
        referrals_list = []

        for ref_id in referred_ids:
            user = get_user(ref_id)
            if user:
                referrals_list.append({
                    'id': ref_id,
                    'username': user['username'] or '---'
                })

        logger.info(f"✅ Referrals retrieved for user: {user_id}")
        return jsonify({
            'success': True,
            'referrals': referrals_list
        })

    except Exception as e:
        logger.error(f"❌ Error in get_referrals API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/process-referral', methods=['POST', 'OPTIONS'])
@telegram_only
def api_process_referral():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        referral_id = data.get('referralId')

        if not user_id or not referral_id:
            return jsonify({'success': False, 'error': 'User ID and Referral ID are required'})

        referrer = get_user(referral_id)
        if referrer:
            referral_bonus = SETTINGS.get('REFERRAL_BONUS', 3)
            new_balance = referrer['balance'] + referral_bonus
            new_invites = referrer['invites'] + 1
            xp_reward = SETTINGS.get('XP_PER_REFERRAL', 50)
            new_xp = referrer['xp'] + xp_reward
            update_user(referral_id, balance=new_balance, invites=new_invites, xp=new_xp)
            notify_admin(f"✅ Referral processed: referrer={referral_id} got +{referral_bonus} CMD and +{xp_reward} XP")
            logger.info(f"✅ Referral processed: {referral_id} -> {user_id}")
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': 'Referrer not found'})
    except Exception as e:
        logger.error(f"❌ Error in process-referral API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API للمهام
def load_tasks():
    """تحميل المهام من الملف"""
    if not os.path.exists(TASKS_FILE):
        return []
    try:
        with open(TASKS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"❌ Error loading tasks: {e}")
        return []

def save_tasks(tasks):
    """حفظ المهام في الملف"""
    try:
        with _file_lock:
            with open(TASKS_FILE, 'w', encoding='utf-8') as f:
                json.dump(tasks, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logger.error(f"❌ Error saving tasks: {e}")
        return False

@app.route("/api/tasks", methods=["GET"])
@telegram_only
def get_tasks():
    try:
        user_id = request.args.get("user_id")
        if not user_id:
            return jsonify({"success": False, "error": "user_id is required"}), 400

        tasks = load_tasks()
        not_done = [t for t in tasks if int(user_id) not in t.get("completed_by", [])]

        for task in not_done:
            if "completed_by" in task:
                del task["completed_by"]

        logger.info(f"✅ Tasks retrieved for user: {user_id}")
        return jsonify({"success": True, "tasks": not_done})

    except Exception as e:
        logger.error(f"❌ Error in get_tasks API: {e}")
        return jsonify({"success": False, "error": str(e)})

@app.route("/api/tasks/complete", methods=["POST"])
@telegram_only
def complete_task():
    try:
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "No data provided"}), 400

        user_id = data.get("user_id")
        task_id = data.get("task_id")

        if not all([user_id, task_id]):
            return jsonify({"success": False, "error": "user_id and task_id are required"}), 400

        tasks = load_tasks()
        task = next((t for t in tasks if str(t["id"]) == str(task_id)), None)
        
        if not task:
            return jsonify({"success": False, "error": "Task not found"}), 404

        if int(user_id) in task.get("completed_by", []):
            return jsonify({"success": False, "error": "Task already completed"}), 400

        task.setdefault("completed_by", []).append(int(user_id))
        if not save_tasks(tasks):
            return jsonify({"success": False, "error": "Failed to save task"})

        user = get_user(user_id)
        if user:
            new_balance = user['balance'] + task["reward"]
            xp_reward = SETTINGS.get('XP_PER_TASK', 20)
            new_xp = user['xp'] + xp_reward
            update_user(user_id, balance=new_balance, xp=new_xp)

        logger.info(f"✅ Task completed: user {user_id}, task {task_id}")
        return jsonify({
            "success": True,
            "message": "Task completed successfully",
            "reward": task["reward"]
        })

    except Exception as e:
        logger.error(f"❌ Error in complete_task API: {e}")
        return jsonify({"success": False, "error": str(e)})

@app.route("/api/tasks/create", methods=["POST"])
@admin_required('tasks')
def create_task():
    try:
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "No data provided"}), 400

        title = data.get("title")
        description = data.get("description")
        reward = data.get("reward")
        channel = data.get("channel")

        if not all([title, description, reward, channel]):
            return jsonify({"success": False, "error": "Missing fields"}), 400

        tasks = load_tasks()
        new_id = max([t["id"] for t in tasks], default=0) + 1
        new_task = {
            "id": new_id,
            "title": title,
            "description": description,
            "reward": reward,
            "channel": channel,
            "completed_by": []
        }
        tasks.append(new_task)
        if not save_tasks(tasks):
            return jsonify({"success": False, "error": "Failed to save task"})

        logger.info(f"✅ Task created: {title}")
        return jsonify({"success": True, "task": new_task})

    except Exception as e:
        logger.error(f"❌ Error in create_task API: {e}")
        return jsonify({"success": False, "error": str(e)})

# API للاعبين
@app.route('/api/leaderboard', methods=['GET'])
@telegram_only
def api_leaderboard():
    try:
        if not os.path.exists(LEADERBOARD_FILE):
            conn = get_db_connection()
            users = conn.execute(
                'SELECT id, username, first_name, balance, level, xp FROM users WHERE banned = 0 ORDER BY balance DESC LIMIT 20'
            ).fetchall()
            conn.close()

            leaderboard = []
            for user in users:
                leaderboard.append({
                    'id': user['id'],
                    'username': user['username'],
                    'first_name': user['first_name'],
                    'balance': user['balance'],
                    'level': user['level'],
                    'xp': user['xp']
                })

            with open(LEADERBOARD_FILE, 'w', encoding='utf-8') as f:
                json.dump(leaderboard, f, ensure_ascii=False, indent=2)
        else:
            with open(LEADERBOARD_FILE, 'r', encoding='utf-8') as f:
                leaderboard = json.load(f)

        logger.info("✅ Leaderboard retrieved")
        return jsonify({'success': True, 'leaderboard': leaderboard})

    except Exception as e:
        logger.error(f"❌ Error in leaderboard API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API للسحب العادي (للتوافق)
@app.route('/api/withdraw', methods=['POST', 'OPTIONS'])
@telegram_only
def api_withdraw():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        amount = float(data.get('amount', 0))
        method = data.get('method')
        address = data.get('address')

        if not all([user_id, amount, method, address]):
            return jsonify({'success': False, 'error': 'Missing required fields'})

        user = get_user(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'})

        min_withdrawal = SETTINGS.get('MIN_WITHDRAWAL', 15)
        if amount < min_withdrawal:
            return jsonify({'success': False, 'error': f'Minimum withdrawal is {min_withdrawal} CMD'})

        if user['balance'] < amount:
            return jsonify({'success': False, 'error': 'Insufficient balance'})

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO withdrawals (user_id, amount, method, address) VALUES (?, ?, ?, ?)",
            (user_id, amount, method, address)
        )
        conn.commit()
        conn.close()

        new_balance = user['balance'] - amount
        update_user(user_id, balance=new_balance)

        line = f"{datetime.now().isoformat()} | user_id {user_id} withdraw {amount} CMD ({method}) to {address}\n"
        with open(WITHDRAW_LOG, 'a', encoding='utf-8') as f:
            f.write(line)

        notify_admin(f"💰 Withdrawal request:\nUser: {user_id}\nAmount: {amount} CMD\nMethod: {method}\nAddress: {address}")

        logger.info(f"✅ Withdrawal processed: user {user_id}, amount {amount}")
        return jsonify({
            'success': True,
            'message': 'تم إرسال طلب السحب بنجاح! سيتم معالجته خلال 24 ساعة',
            'new_balance': new_balance
        })

    except Exception as e:
        logger.error(f"❌ Error in withdraw API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API للألعاب
def load_game_logs():
    """تحميل سجل الألعاب"""
    if not os.path.exists(GAME_LOGS_FILE):
        return {}
    try:
        with open(GAME_LOGS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"❌ Error loading game logs: {e}")
        return {}

def save_game_logs(game_logs):
    """حفظ سجل الألعاب"""
    try:
        with _file_lock:
            with open(GAME_LOGS_FILE, 'w', encoding='utf-8') as f:
                json.dump(game_logs, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logger.error(f"❌ Error saving game logs: {e}")
        return False

@app.route('/api/game/update-score', methods=['POST', 'OPTIONS'])
@telegram_only
def api_game_update_score():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        game_type = data.get('gameType')
        score = data.get('score')
        reward = data.get('reward', 0)

        if not all([user_id, game_type, score is not None]):
            return jsonify({'success': False, 'error': 'Missing required fields'})

        user = get_user(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'})

        if reward > 0:
            new_balance = user['balance'] + reward
            update_user(user_id, balance=new_balance)

        game_logs = load_game_logs()
        user_key = str(user_id)
        
        if user_key not in game_logs:
            game_logs[user_key] = {}

        game_logs[user_key][game_type] = {
            'last_play': datetime.now().isoformat(),
            'score': score,
            'reward': reward
        }

        if not save_game_logs(game_logs):
            return jsonify({'success': False, 'error': 'Failed to save game logs'})

        logger.info(f"✅ Game score updated: user {user_id}, game {game_type}")
        return jsonify({
            'success': True,
            'message': 'Game score updated successfully'
        })

    except Exception as e:
        logger.error(f"❌ Error in game update-score API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API للعبة الكومبو
@app.route('/api/game/submit-combo', methods=['POST', 'OPTIONS'])
@telegram_only
def api_submit_combo():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        is_correct = data.get('isCorrect', False)

        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})

        user = get_user(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'})

        now = datetime.now()

        if user['last_combo_play']:
            last_play_time = datetime.fromisoformat(user['last_combo_play'])
            cooldown_hours = SETTINGS.get('COMBO_GAME_COOLDOWN', 24)
            if now < last_play_time + timedelta(hours=cooldown_hours):
                return jsonify({'success': False, 'error': 'You can play only once every 24 hours.'}), 429

        new_balance = user['balance']
        reward = 0
        
        if is_correct:
            reward = SETTINGS.get('COMBO_GAME_REWARD', 5)
            new_balance += reward
            xp_reward = SETTINGS.get('XP_PER_GAME_WIN', 30)
            add_xp(user_id, xp_reward)
        
        update_user(user_id, balance=new_balance, last_combo_play=now.isoformat())
        
        logger.info(f"✅ Combo game submitted: user {user_id}, correct: {is_correct}, reward: {reward}")
        
        return jsonify({
            'success': True,
            'message': f'Game result processed. You earned {reward} CMD.',
            'new_balance': new_balance,
            'reward': reward
        })

    except Exception as e:
        logger.error(f"❌ Error in submit-combo API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API لمشاهدة الإعلانات مع نظام 30 ثانية
@app.route('/api/watch-ad', methods=['POST', 'OPTIONS'])
@telegram_only
def api_watch_ad():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})

        user = get_user(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'})

        # التحقق من الوقت منذ آخر إعلان
        now = datetime.now()
        if user['last_ad_watch']:
            try:
                last_watch = datetime.fromisoformat(user['last_ad_watch'])
                seconds_since_last_ad = (now - last_watch).total_seconds()
                if seconds_since_last_ad < 30:  # 30 ثانية
                    remaining = 30 - seconds_since_last_ad
                    return jsonify({
                        'success': False, 
                        'error': f'يجب الانتظار {int(remaining)} ثانية قبل مشاهدة الإعلان التالي',
                        'cooldown': int(remaining)
                    })
            except Exception as e:
                logger.error(f"❌ Error parsing last_ad_watch: {e}")

        daily_limit = SETTINGS.get('DAILY_AD_LIMIT', 50)
        if user['ads_watched_today'] >= daily_limit:
            return jsonify({'success': False, 'error': f'لقد وصلت للحد الأقصى من الإعلانات اليوم ({daily_limit} إعلان)'})

        # حساب المكافآت
        ad_reward = 0.10
        xp_per_ad = SETTINGS.get('XP_PER_AD', 10)
        
        new_balance = user['balance'] + ad_reward
        new_ads_today = user['ads_watched_today'] + 1
        
        # إضافة نقاط الخبرة
        add_xp(user_id, xp_per_ad)
        
        # تحديث المستخدم
        success = update_user(user_id, 
                       balance=new_balance, 
                       ads_watched_today=new_ads_today,
                       last_ad_watch=now.isoformat())

        if not success:
            return jsonify({'success': False, 'error': 'Failed to update user data'})

        remaining_ads = daily_limit - new_ads_today

        logger.info(f"✅ Ad watched: user {user_id}, reward: {ad_reward}")
        
        return jsonify({
            'success': True,
            'reward': ad_reward,
            'new_balance': new_balance,
            'ads_watched_today': new_ads_today,
            'remaining_ads': remaining_ads,
            'xp': xp_per_ad
        })

    except Exception as e:
        logger.error(f"❌ Error in watch-ad API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# APIs للإدارة
@app.route('/api/admin/users', methods=['GET'])
@admin_required('users')
def api_admin_users():
    try:
        admin_id = request.args.get('admin_id')
        if not admin_id:
            return jsonify({'success': False, 'error': 'Admin ID is required'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        conn = get_db_connection()
        users = conn.execute('SELECT * FROM users').fetchall()
        conn.close()

        users_data = []
        for user in users:
            users_data.append({
                'id': user['id'],
                'username': user['username'],
                'first_name': user['first_name'],
                'balance': user['balance'],
                'invites': user['invites'],
                'level': user['level'],
                'points': user['points'],
                'xp': user['xp'],
                'is_admin': bool(user['is_admin']),
                'banned': bool(user['banned'])
            })

        logger.info(f"✅ Admin users list retrieved by: {admin_id}")
        return jsonify({'success': True, 'users': users_data})

    except Exception as e:
        logger.error(f"❌ Error in admin users API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/user-info', methods=['POST', 'OPTIONS'])
@admin_required('users')
def api_admin_user_info():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        user_id = data.get('user_id')

        if not all([admin_id, user_id]):
            return jsonify({'success': False, 'error': 'Admin ID and User ID are required'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        user = get_user(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'})

        user_info = {
            'id': user['id'],
            'username': user['username'],
            'first_name': user['first_name'],
            'last_name': user['last_name'],
            'balance': user['balance'],
            'invites': user['invites'],
            'ads_watched_today': user['ads_watched_today'],
            'level': user['level'],
            'points': user['points'],
            'xp': user['xp'],
            'is_admin': bool(user['is_admin']),
            'banned': bool(user['banned']),
            'is_subscribed': bool(user['is_subscribed']),
            'last_ad_watch': user['last_ad_watch'],
            'last_combo_play': user['last_combo_play'],
            'ip_address': user['ip_address'],
            'created_at': user['created_at']
        }

        logger.info(f"✅ Admin user info retrieved: {user_id} by {admin_id}")
        return jsonify({'success': True, 'user': user_info})

    except Exception as e:
        logger.error(f"❌ Error in admin user-info API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/update-user', methods=['POST', 'OPTIONS'])
@admin_required('users')
def api_admin_update_user():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        user_id = data.get('user_id')
        field = data.get('field')
        value = data.get('value')

        if admin_id is None or user_id is None or field is None or value is None:
            return jsonify({'success': False, 'error': 'Missing required fields'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        if field in ['balance', 'invites', 'ads_watched_today', 'level', 'points', 'xp']:
            value = float(value)
        elif field in ['is_admin', 'banned', 'is_subscribed']:
            value = value.lower() in ['true', '1', 'yes']

        success = update_user(user_id, **{field: value})
        if not success:
            return jsonify({'success': False, 'error': 'Failed to update user'})

        logger.info(f"✅ Admin updated user: {user_id}, field: {field}, value: {value}")
        return jsonify({'success': True})

    except Exception as e:
        logger.error(f"❌ Error in admin update-user API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/send-broadcast', methods=['POST', 'OPTIONS'])
@admin_required('stats')
def api_admin_send_broadcast():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        message = data.get('message')

        if not all([admin_id, message]):
            return jsonify({'success': False, 'error': 'Missing required fields'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        conn = get_db_connection()
        users = conn.execute('SELECT id FROM users').fetchall()
        conn.close()

        user_ids = [u['id'] for u in users]

        def send_broadcast(ids, text):
            success_count = 0
            failed_count = 0
            for uid in ids:
                try:
                    ok = send_message_to_user(uid, text)
                    if ok:
                        success_count += 1
                    else:
                        failed_count += 1
                except Exception:
                    failed_count += 1
            notify_admin(f"📢 Broadcast finished: success={success_count}, failed={failed_count}, total={len(ids)}")
            logger.info(f"✅ Broadcast completed: {success_count} success, {failed_count} failed")

        threading.Thread(target=send_broadcast, args=(user_ids, message), daemon=True).start()

        logger.info(f"✅ Broadcast started by admin: {admin_id}")
        return jsonify({'success': True, 'message': 'Broadcast started'})

    except Exception as e:
        logger.error(f"❌ Error in admin send-broadcast API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/stats', methods=['GET', 'POST'])
@admin_required('stats')
def api_admin_stats():
    try:
        if request.method == 'POST':
            data = request.get_json() or {}
            admin_id = data.get('admin_id')
        else:
            admin_id = request.args.get('admin_id')
            
        if not admin_id:
            return jsonify({'success': False, 'error': 'Admin ID is required'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        conn = get_db_connection()

        total_users = conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        total_balance = conn.execute('SELECT SUM(balance) FROM users').fetchone()[0] or 0
        total_invites = conn.execute('SELECT SUM(invites) FROM users').fetchone()[0] or 0
        total_xp = conn.execute('SELECT SUM(xp) FROM users').fetchone()[0] or 0
        
        pending_withdrawals_count = conn.execute('SELECT COUNT(*) FROM withdrawals WHERE status = "pending"').fetchone()[0]
        total_withdrawals = conn.execute('SELECT SUM(amount) FROM withdrawals WHERE status = "completed"').fetchone()[0] or 0

        active_today = conn.execute('SELECT COUNT(*) FROM users WHERE last_ad_watch >= datetime("now", "-1 day")').fetchone()[0]
        today_ads = conn.execute('SELECT SUM(ads_watched_today) FROM users').fetchone()[0] or 0
        today_signups = conn.execute('SELECT COUNT(*) FROM users WHERE created_at >= datetime("now", "-1 day")').fetchone()[0]

        conn.close()

        stats = {
            'total_users': total_users,
            'total_balance': total_balance,
            'total_invites': total_invites,
            'total_xp': total_xp,
            'total_withdrawals': total_withdrawals,
            'pending_withdrawals_count': pending_withdrawals_count,
            'active_today': active_today,
            'today_ads': today_ads,
            'today_signups': today_signups
        }

        logger.info(f"✅ Admin stats retrieved by: {admin_id}")
        return jsonify({'success': True, 'stats': stats})

    except Exception as e:
        logger.error(f"❌ Error in admin stats API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/partnership-request', methods=['POST', 'OPTIONS'])
@telegram_only
def api_partnership_request():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('user_id')
        channel_name = data.get('channel_name')
        channel_link = data.get('channel_link')
        channel_description = data.get('channel_description')

        if not all([user_id, channel_name, channel_link]):
            return jsonify({'success': False, 'error': 'Missing required fields'})

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO partnership_requests (user_id, channel_name, channel_link, channel_description) VALUES (?, ?, ?, ?)",
            (user_id, channel_name, channel_link, channel_description)
        )
        conn.commit()
        conn.close()

        line = f"{datetime.now().isoformat()} | partnership_request by {user_id} | {channel_name} | {channel_link} | {channel_description}\n"
        with open(PARTNERSHIP_LOG, "a", encoding='utf-8') as f:
            f.write(line)

        notify_admin(f"🤝 New partnership request:\nUser: {user_id}\nChannel: {channel_name}\nLink: {channel_link}\nDesc: {channel_description}")

        logger.info(f"✅ Partnership request submitted by user: {user_id}")
        return jsonify({'success': True, 'message': 'Partnership request sent successfully'})

    except Exception as e:
        logger.error(f"❌ Error in partnership-request API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/partnership-requests', methods=['GET', 'POST'])
@admin_required('users')
def api_admin_partnership_requests():
    try:
        if request.method == 'POST':
            data = request.get_json() or {}
            admin_id = data.get('admin_id')
        else:
            admin_id = request.args.get('admin_id')
            
        if not admin_id:
            return jsonify({'success': False, 'error': 'Admin ID is required'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        conn = get_db_connection()
        requests = conn.execute(
            'SELECT pr.*, u.username, u.first_name FROM partnership_requests pr JOIN users u ON pr.user_id = u.id ORDER BY pr.created_at DESC'
        ).fetchall()

        requests_data = []
        for req in requests:
            requests_data.append({
                'id': req['id'],
                'user_id': req['user_id'],
                'username': req['username'],
                'first_name': req['first_name'],
                'channel_name': req['channel_name'],
                'channel_link': req['channel_link'],
                'channel_description': req['channel_description'],
                'status': req['status'],
                'created_at': req['created_at']
            })

        conn.close()
        
        logger.info(f"✅ Partnership requests retrieved by admin: {admin_id}")
        return jsonify({'success': True, 'requests': requests_data})

    except Exception as e:
        logger.error(f"❌ Error in admin partnership-requests API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/update-partnership', methods=['POST', 'OPTIONS'])
@admin_required('users')
def api_admin_update_partnership():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        request_id = data.get('request_id')
        status = data.get('status')

        if not all([admin_id, request_id, status]):
            return jsonify({'success': False, 'error': 'Missing required fields'})

        if status not in ['approved', 'rejected']:
            return jsonify({'success': False, 'error': 'Invalid status'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        conn = get_db_connection()

        conn.execute(
            'UPDATE partnership_requests SET status = ? WHERE id = ?',
            (status, request_id)
        )

        conn.commit()
        conn.close()

        logger.info(f"✅ Partnership request {status} by admin: {admin_id}")
        return jsonify({'success': True, 'message': f'Partnership request {status}'})

    except Exception as e:
        logger.error(f"❌ Error in admin update-partnership API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/update-settings', methods=['POST', 'OPTIONS'])
@admin_required('settings')
def api_admin_update_settings():
    if request.method == 'OPTIONS':
        return '', 200
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        settings = data.get('settings')
        
        if not admin_id or not settings:
            return jsonify({'success': False, 'error': 'Admin ID and settings are required'})
            
        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        global SETTINGS
        SETTINGS.update(settings)
        
        save_settings()

        logger.info(f"✅ Settings updated by admin: {admin_id}")
        return jsonify({'success': True, 'message': 'Settings updated successfully'})
    except Exception as e:
        logger.error(f"❌ Error in admin update-settings API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/delete-task', methods=['POST', 'OPTIONS'])
@admin_required('tasks')
def api_admin_delete_task():
    if request.method == 'OPTIONS':
        return '', 200
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        task_id = data.get('task_id')
        if not admin_id or not task_id:
            return jsonify({'success': False, 'error': 'Admin ID and Task ID are required'})
        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})
        
        tasks = load_tasks()
        task_to_delete = None
        for task in tasks:
            if task.get('id') == task_id:
                task_to_delete = task
                break
        if not task_to_delete:
            return jsonify({'success': False, 'error': 'Task not found'})
        
        tasks = [task for task in tasks if task.get('id') != task_id]
        
        if not save_tasks(tasks):
            return jsonify({'success': False, 'error': 'Failed to delete task'})
        
        notify_admin(f"🗑️ Admin {admin_id} deleted task ID {task_id}.")
        logger.info(f"✅ Task deleted by admin {admin_id}: {task_id}")
        return jsonify({'success': True, 'message': f'Task {task_id} deleted successfully'})
    except Exception as e:
        logger.error(f"❌ Error in admin delete-task API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/generate-leaderboard', methods=['POST', 'OPTIONS'])
@admin_required('stats')
def api_admin_generate_leaderboard():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json() or {}
        admin_id = data.get('admin_id')
        if not admin_id:
            return jsonify({'success': False, 'error': 'Admin ID is required'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        conn = get_db_connection()
        users = conn.execute(
            'SELECT id, username, first_name, balance, level, xp FROM users WHERE banned = 0 ORDER BY balance DESC LIMIT 20'
        ).fetchall()
        conn.close()

        leaderboard = []
        for user in users:
            leaderboard.append({
                'id': user['id'],
                'username': user['username'],
                'first_name': user['first_name'],
                'balance': user['balance'],
                'level': user['level'],
                'xp': user['xp']
            })

        with open(LEADERBOARD_FILE, 'w', encoding='utf-8') as f:
            json.dump(leaderboard, f, ensure_ascii=False, indent=2)

        logger.info(f"✅ Leaderboard generated by admin: {admin_id}")
        return jsonify({'success': True, 'message': 'Leaderboard generated successfully'})

    except Exception as e:
        logger.error(f"❌ Error in admin generate-leaderboard API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/withdrawals', methods=['POST', 'OPTIONS'])
@admin_required('withdrawals')
def api_admin_withdrawals():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        status = data.get('status', 'all')

        if not admin_id:
            return jsonify({'success': False, 'error': 'Admin ID is required'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        conn = get_db_connection()
        
        if status == 'all':
            withdrawals = conn.execute('''
                SELECT w.*, u.username, u.first_name 
                FROM withdrawals w 
                JOIN users u ON w.user_id = u.id 
                ORDER BY w.created_at DESC
            ''').fetchall()
        else:
            withdrawals = conn.execute('''
                SELECT w.*, u.username, u.first_name 
                FROM withdrawals w 
                JOIN users u ON w.user_id = u.id 
                WHERE w.status = ? 
                ORDER BY w.created_at DESC
            ''', (status,)).fetchall()

        withdrawals_data = []
        for wd in withdrawals:
            withdrawals_data.append({
                'id': wd['id'],
                'user_id': wd['user_id'],
                'username': wd['username'],
                'first_name': wd['first_name'],
                'amount': wd['amount'],
                'method': wd['method'],
                'address': wd['address'],
                'status': wd['status'],
                'created_at': wd['created_at']
            })

        conn.close()
        
        logger.info(f"✅ Withdrawals retrieved by admin: {admin_id}, status: {status}")
        return jsonify({'success': True, 'withdrawals': withdrawals_data})

    except Exception as e:
        logger.error(f"❌ Error in admin withdrawals API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/process-withdrawal', methods=['POST', 'OPTIONS'])
@admin_required('withdrawals')
def api_admin_process_withdrawal():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        withdrawal_id = data.get('withdrawal_id')
        action = data.get('action')  # 'approve' or 'reject'

        if not all([admin_id, withdrawal_id, action]):
            return jsonify({'success': False, 'error': 'Missing required fields'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        conn = get_db_connection()
        
        # تحديث حالة السحب
        new_status = 'completed' if action == 'approve' else 'rejected'
        conn.execute(
            'UPDATE withdrawals SET status = ? WHERE id = ?',
            (new_status, withdrawal_id)
        )
        
        conn.commit()
        conn.close()

        logger.info(f"✅ Withdrawal {action}ed by admin {admin_id}: {withdrawal_id}")
        return jsonify({'success': True, 'message': f'Withdrawal {action}ed successfully'})

    except Exception as e:
        logger.error(f"❌ Error in process-withdrawal API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/admin/trigger-audit', methods=['POST', 'OPTIONS'])
@admin_required('security')
def api_admin_trigger_audit():
    if request.method == 'OPTIONS':
        return '', 200

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        if not admin_id:
            return jsonify({'success': False, 'error': 'Admin ID is required'})

        admin = get_user(admin_id)
        if not admin or not admin['is_admin']:
            return jsonify({'success': False, 'error': 'Unauthorized'})

        # هنا يمكن إضافة منطق التدقيق
        notify_admin(f"🔍 Audit triggered by admin {admin_id}")
        logger.info(f"✅ Audit triggered by admin: {admin_id}")
        
        return jsonify({'success': True, 'message': 'Audit process started'})

    except Exception as e:
        logger.error(f"❌ Error in trigger-audit API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API للتحقق من الاشتراك
@app.route('/api/check-subscription', methods=['POST', 'OPTIONS'])
@telegram_only
def api_check_subscription():
    if request.method == 'OPTIONS':
        return '', 200
        
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        
        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})
        
        user = get_user(user_id)
        if user:
            update_user(user_id, is_subscribed=True)
            logger.info(f"✅ Subscription checked for user: {user_id}")
            return jsonify({'success': True, 'isSubscribed': True})
        else:
            return jsonify({'success': False, 'error': 'User not found'})
            
    except Exception as e:
        logger.error(f"❌ Error in check-subscription API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API للتحقق من قناة محددة
@app.route('/api/verify-channel', methods=['POST', 'OPTIONS'])
@telegram_only
def api_verify_channel():
    if request.method == 'OPTIONS':
        return '', 200
        
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        user_id = data.get('userId')
        channel_url = data.get('channelUrl')
        
        # في الإصدار الحقيقي، هنا سيتم التحقق من اشتراك المستخدم في القناة
        # حالياً نعيد نجاح مباشر للاختبار
        logger.info(f"✅ Channel verification for user {user_id}: {channel_url}")
        return jsonify({'success': True, 'verified': True})
        
    except Exception as e:
        logger.error(f"❌ Error in verify-channel API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API جديدة لتصحيح البيانات
@app.route('/api/debug/user-data', methods=['POST'])
@telegram_only
def api_debug_user_data():
    """API لتصحيح مشاكل البيانات"""
    try:
        data = request.get_json()
        user_id = data.get('userId')
        
        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})

        user = get_user(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'})

        # إرجاع جميع بيانات المستخدم للت Debug
        user_data = dict(user)
        
        logger.info(f"🔧 Debug data retrieved for user: {user_id}")
        return jsonify({
            'success': True,
            'user': user_data,
            'database_info': {
                'user_exists': True,
                'last_update': user['created_at'],
                'balance': user['balance'],
                'xp': user['xp'],
                'level': user['level']
            }
        })

    except Exception as e:
        logger.error(f"❌ Error in debug user-data API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API لمزامنة البيانات
@app.route('/api/sync-data', methods=['POST'])
@telegram_only
def api_sync_data():
    """مزامنة بيانات المستخدم مع الخادم"""
    try:
        data = request.get_json()
        user_id = data.get('userId')
        
        if not user_id:
            return jsonify({'success': False, 'error': 'User ID is required'})

        user = get_user(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'})

        # إرجاع أحدث بيانات المستخدم
        user_data = {
            'id': user['id'],
            'username': user['username'] or '',
            'first_name': user['first_name'] or '',
            'last_name': user['last_name'] or '',
            'balance': float(user['balance'] or 0),
            'invites': int(user['invites'] or 0),
            'adsWatchedToday': int(user['ads_watched_today'] or 0),
            'level': int(user['level'] or 1),
            'points': int(user['points'] or 0),
            'xp': int(user['xp'] or 0),
            'isAdmin': bool(user['is_admin']),
            'isSubscribed': bool(user['is_subscribed']),
            'last_combo_play': user['last_combo_play'],
            'last_ad_watch': user['last_ad_watch']
        }

        logger.info(f"✅ Data synced for user: {user_id}")

        return jsonify({
            'success': True,
            'user': user_data,
            'synced_at': datetime.now().isoformat()
        })

    except Exception as e:
        logger.error(f"❌ Error in sync-data API: {e}")
        return jsonify({'success': False, 'error': str(e)})

# API لاختبار OTP
@app.route('/api/test-otp-system', methods=['POST'])
def api_test_otp_system():
    """اختبار نظام OTP بشكل كامل"""
    try:
        data = request.get_json()
        user_id = data.get('user_id', 123456)
        action = data.get('action', 'test')
        
        # 1. إنشاء OTP
        otp = security_system.generate_otp(user_id, action)
        
        # 2. التحقق من OTP
        key = f"{user_id}_{action}"
        otp_data = otp_storage.get(key, {})
        
        # 3. محاكاة التحقق
        test_result = security_system.verify_otp(user_id, action, otp)
        
        return jsonify({
            'success': True,
            'message': 'تم اختبار نظام OTP',
            'otp_generated': otp,
            'otp_stored': otp_data.get('otp'),
            'verification_result': test_result,
            'all_otp_keys': list(otp_storage.keys()),
            'otp_data': otp_data
        })
        
    except Exception as e:
        logger.error(f"❌ Error testing OTP system: {e}")
        return jsonify({'success': False, 'error': str(e)})

def setup_bot_webhook():
    """إعداد webhook للبوت على PythonAnywhere"""
    try:
        webhook_url = f"https://commandomaney.pythonanywhere.com/telegram_webhook"
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/setWebhook",
            json={"url": webhook_url}
        )
        if response.ok:
            logger.info(f"✅ Webhook set successfully: {webhook_url}")
        else:
            logger.error(f"❌ Failed to set webhook: {response.text}")
    except Exception as e:
        logger.error(f"❌ Error setting webhook: {e}")

setup_bot_webhook()

# API للتحقق من صلاحيات الأدمن
@app.route('/api/admin/verify', methods=['POST', 'OPTIONS'])
def api_admin_verify():
    if request.method == 'OPTIONS':
        return '', 200
        
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})

        admin_id = data.get('admin_id')
        key = data.get('key')
        
        if key != KEY:
            return jsonify({'success': False, 'error': 'Invalid key'})
            
        admin_user = get_user(admin_id)
        if not admin_user or not admin_user['is_admin']:
            return jsonify({'success': False, 'error': 'Admin not found'})
            
        logger.info(f"✅ Admin verified: {admin_id}")
        return jsonify({'success': True, 'admin': {
            'id': admin_user['id'],
            'username': admin_user['username'],
            'first_name': admin_user['first_name']
        }})
        
    except Exception as e:
        logger.error(f"❌ Error in admin verify API: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/health', methods=['GET'])
def health_check():
    logger.info("❤️ Health check passed")
    return jsonify({'status': 'healthy', 'message': 'COMMANDO Bot is running'})

# تشغيل الخدمات في الخلفية
try:
    threading.Thread(target=reset_daily_ads, daemon=True).start()
    threading.Thread(target=update_leaderboard, daemon=True).start()
    threading.Thread(target=auto_maintenance, daemon=True).start()
    threading.Thread(target=auto_backup, daemon=True).start()
    logger.info("✅ Background services started")
except Exception as e:
    logger.error(f"❌ Error starting background threads: {e}")

# تشغيل التطبيق
if __name__ == '__main__':
    try:
        # إنشاء نسخة احتياطية أولية
        backup_database()
        
        logger.info("🚀 COMMANDO Bot started successfully!")
        app.run(debug=True, host='0.0.0.0', port=5000, threaded=True)
    except Exception as e:
        logger.error(f"❌ Error starting Flask app: {e}")
else:
    application = app
    logger.info("🚀 COMMANDO Bot deployed on PythonAnywhere!")