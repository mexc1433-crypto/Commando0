// Initialize Telegram Web App
let tg = window.Telegram.WebApp;

// التحقق من أن التطبيق يعمل داخل تليجرام
if (!window.Telegram?.WebApp) {
    document.getElementById('telegram-check').style.display = 'block';
    document.getElementById('app-content').style.display = 'none';
    throw new Error('Telegram Web App is required.');
}

tg.expand();
tg.enableClosingConfirmation();

// User data
let userData = {
    id: tg.initDataUnsafe?.user?.id || 123456,
    username: tg.initDataUnsafe?.user?.username || 'TestUser',
    balance: 0,
    invites: 0,
    adsWatchedToday: 0,
    level: 1,
    points: 0,
    xp: 0,
    isAdmin: false,
    isSubscribed: false,
    last_combo_play: null
};

// APIs base URL - تحديث العنوان
const API_BASE = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1' 
    ? 'http://localhost:5000/api' 
    : '/api';

// نظام الأمان - تخزين التوكنات
let securityTokens = {
    jwt: null,
    xtoken: null,
    nonce: null,
    lastTokenUpdate: null
};

// تحميل الإعدادات
async function loadSettings() {
    try {
        const resp = await fetch('/settings');
        const settings = await resp.json();
        window.appSettings = settings || {};
        window.appSettings.MIN_WITHDRAWAL = parseFloat(window.appSettings.MIN_WITHDRAWAL) || 15;
        window.appSettings.DAILY_AD_LIMIT = parseInt(window.appSettings.DAILY_AD_LIMIT) || 50;
        window.appSettings.REFERRAL_BONUS = parseFloat(window.appSettings.REFERRAL_BONUS) || 3;
        window.appSettings.COMBO_GAME_REWARD = parseFloat(window.appSettings.COMBO_GAME_REWARD) || 5;
        window.appSettings.COMBO_GAME_COOLDOWN = parseInt(window.appSettings.COMBO_GAME_COOLDOWN) || 24;
        
        console.log('✅ App settings loaded:', window.appSettings);
    } catch (err) {
        console.error('❌ Error loading settings.json:', err);
        window.appSettings = { 
            MIN_WITHDRAWAL: 15,
            DAILY_AD_LIMIT: 50,
            REFERRAL_BONUS: 3,
            COMBO_GAME_REWARD: 5,
            COMBO_GAME_COOLDOWN: 24
        };
    }
}

// المتغيرات العامة
let currentWithdrawMethod = '';
let isLoadingUserData = false;

// بيانات اللعبة
const imageSets = { 
    1: [
        "https://i.ibb.co/BH7c6Rhn/cyber-knight.png",
        "https://i.ibb.co/GQXN4jK9/copilot-image-1758640119888.png", 
        "https://i.ibb.co/93yQx0rC/copilot-image-1759163390948.png"
    ], 
    2: [
        "https://i.ibb.co/hxmHNWMt/copilot-image-1758638698976.png", 
        "https://i.ibb.co/kVjS5kMV/image-1759163544895.jpg"
    ],
    3: [
        "https://i.ibb.co/S4ZG2pPj/copilot-image-1758637989408.png", 
        "https://i.ibb.co/Gvy2P3vR/copilot-image-1759164220146.png"
    ],
    4: [
        "https://i.ibb.co/TD4Mzgrh/image-1758953439203.jpg"
    ],
    5: [
        "https://i.ibb.co/V0m2wQ6y/image-1758974208483.jpg", 
        "https://i.ibb.co/Z7ML3Qx/image-1759163756054.jpg"
    ]
};

const correctImages = [
    "https://i.ibb.co/Gvy2P3vR/copilot-image-1759164220146.png",
    "https://i.ibb.co/93yQx0rC/copilot-image-1759163390948.png",
    "https://i.ibb.co/Z7ML3Qx/image-1759163756054.jpg"
];

let selectedImages = [];
let gameScore = 0;
let gameLocked = false;

// Initialize app
document.addEventListener('DOMContentLoaded', async function() {
    console.log("🚀 App initialized");
    
    // ✅ فحص البيانات المحفوظة مسبقاً
    const savedData = localStorage.getItem('userData_backup');
    if (savedData) {
        console.log("✅ Found saved user data:", JSON.parse(savedData));
    }
    
    await loadSettings();
    await initializeSecurityTokens();
    await loadUserData();
    updateDisplay();
    generateInviteLink();
    initComboGame();
    updateAdButtonState();

    // Handle referral from URL
    const urlParams = new URLSearchParams(window.location.search);
    const referralId = urlParams.get('ref');
    if (referralId && referralId !== userData.id.toString()) {
        processReferral(referralId);
    }

    // مزامنة البيانات كل 30 ثانية
    setInterval(syncWithServer, 30000);
    
    // إضافة أزرار التنقل
    const navItems = document.querySelectorAll('.nav-item');
    navItems.forEach((item, index) => {
        item.addEventListener('click', function() {
            const pages = ['home', 'tasks', 'invite', 'withdraw', 'leaderboard', 'games'];
            if (pages[index]) {
                showPage(pages[index]);
            }
        });
    });

    // إضافة event listener لحقل مبلغ السحب
    const withdrawAmountInput = document.getElementById('withdrawAmount');
    if (withdrawAmountInput) {
        withdrawAmountInput.addEventListener('input', function() {
            const amount = parseFloat(this.value) || 0;
            const usdtAmount = amount * 0.005;
            const usdtElement = document.getElementById('usdtEquivalent');
            if (usdtElement) {
                usdtElement.textContent = usdtAmount.toFixed(2) + ' USDT';
            }
        });
    }
    
    // ✅ إضافة زر تصحيح البيانات (للاستخدام في حالات الطوارئ)
    if (userData.isAdmin) {
        const debugButton = document.createElement('button');
        debugButton.innerHTML = '🐛 تصحيح البيانات';
        debugButton.style.position = 'fixed';
        debugButton.style.top = '10px';
        debugButton.style.left = '10px';
        debugButton.style.zIndex = '1000';
        debugButton.style.padding = '5px 10px';
        debugButton.style.background = '#ff6b6b';
        debugButton.style.color = 'white';
        debugButton.style.border = 'none';
        debugButton.style.borderRadius = '5px';
        debugButton.style.cursor = 'pointer';
        debugButton.onclick = debugUserData;
        document.body.appendChild(debugButton);
    }
});

// ✅ نظام الأمان - دوال التوكنات
async function initializeSecurityTokens() {
    try {
        const response = await fetch(`${API_BASE}/security/generate-tokens`, {
            method: 'POST',
            headers: { 
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({ 
                user_id: userData.id
            })
        });

        const data = await response.json();
        
        if (data.success) {
            securityTokens = {
                jwt: data.jwt_token,
                xtoken: data.xtoken,
                nonce: data.nonce,
                lastTokenUpdate: Date.now()
            };
            
            console.log('✅ Security tokens initialized successfully');
            
            // جدولة تجديد التوكنات كل دقيقة
            setInterval(updateSecurityTokens, 60000);
        } else {
            console.error('❌ Failed to initialize security tokens:', data.error);
        }
    } catch (err) {
        console.error('❌ Error initializing security tokens:', err);
    }
}

async function updateSecurityTokens() {
    try {
        const response = await fetch(`${API_BASE}/security/generate-tokens`, {
            method: 'POST',
            headers: { 
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({ 
                user_id: userData.id
            })
        });

        const data = await response.json();
        
        if (data.success) {
            securityTokens = {
                jwt: data.jwt_token,
                xtoken: data.xtoken,
                nonce: data.nonce,
                lastTokenUpdate: Date.now()
            };
            
            console.log('✅ Security tokens updated successfully');
        }
    } catch (err) {
        console.error('❌ Error updating security tokens:', err);
    }
}

// ✅ دالة لإرسال طلب آمن
async function secureFetch(endpoint, data = {}) {
    // تحديث التوكنات إذا انتهت صلاحيتها
    if (!securityTokens.jwt || !securityTokens.xtoken || 
        Date.now() - securityTokens.lastTokenUpdate > 60000) {
        await updateSecurityTokens();
    }
    
    const timestamp = Date.now().toString();
    const nonce = securityTokens.nonce;
    
    // إنشاء توقيع HMAC (في التطبيق الحقيقي، سيتم حسابه من الخادم)
    const signatureData = {
        data: data,
        nonce: nonce,
        timestamp: timestamp
    };
    
    // في التطبيق الحقيقي، سيتم حساب التوقيع من الخادم
    // هذا مثال مبسط
    const signature = await generateHMACSignature(signatureData);
    
    const headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'Authorization': `Bearer ${securityTokens.jwt}`,
        'X-Token': securityTokens.xtoken,
        'X-Nonce': nonce,
        'X-Timestamp': timestamp,
        'X-Signature': signature
    };
    
    try {
        console.log(`🔐 Secure fetch to: ${endpoint}`, data);
        const response = await fetch(API_BASE + endpoint, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify(data)
        });
        
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        
        const result = await response.json();
        console.log(`✅ Secure fetch response:`, result);
        return result;
    } catch (error) {
        console.error('❌ Secure Fetch Error:', error);
        throw error;
    }
}

// ✅ دالة مبسطة لتوليد توقيع HMAC
async function generateHMACSignature(data) {
    // في التطبيق الحقيقي، سيتم حساب هذا من الخادم
    // هذا مثال مبسط للتوضيح
    const message = JSON.stringify(data);
    const encoder = new TextEncoder();
    const dataBuffer = encoder.encode(message);
    
    // استخدام crypto.subtle إذا كان متاحاً
    if (window.crypto && window.crypto.subtle) {
        try {
            const key = await window.crypto.subtle.importKey(
                'raw',
                encoder.encode('commando_hmac_secret_2024_v2'),
                { name: 'HMAC', hash: 'SHA-256' },
                false,
                ['sign']
            );
            
            const signature = await window.crypto.subtle.sign(
                'HMAC',
                key,
                dataBuffer
            );
            
            return Array.from(new Uint8Array(signature))
                .map(b => b.toString(16).padStart(2, '0'))
                .join('');
        } catch (err) {
            console.error('❌ Error generating HMAC with crypto.subtle:', err);
        }
    }
    
    // fallback بسيط
    return btoa(message).substring(0, 64);
}

// ✅ حل طارئ: إنشاء مستخدم افتراضي إذا فشل التحميل
function initializeDefaultUser() {
    if (!userData.id || userData.id === 123456) {
        // استخدام معرف افتراضي للاختبار
        userData.id = Math.floor(Math.random() * 1000000) + 100000;
        userData.username = 'test_user';
        userData.first_name = 'Test';
        userData.last_name = 'User';
        
        console.log("✅ Using default test user:", userData.id);
        showMessage('وضع الاختبار: استخدام مستخدم تجريبي', 'info');
    }
}

// Load user data from API
async function loadUserData() {
    if (isLoadingUserData) {
        return;
    }
    isLoadingUserData = true;

    try {
        console.log("👤 Loading user data for ID:", userData.id);
        
        // ✅ التحقق من وجود userData.id
        if (!userData.id || userData.id === 123456) {
            console.error("❌ Invalid user ID:", userData.id);
            showMessage('خطأ في معرف المستخدم. يرجى إعادة فتح التطبيق.', 'error');
            return;
        }

        const data = await secureFetch('/user-data', { 
            userId: userData.id,
            username: userData.username,
            firstName: userData.first_name,
            lastName: userData.last_name
        });

        console.log("✅ User data response:", data);

        if (data.success) {
            // حفظ بيانات المستخدم في localStorage كنسخة احتياطية
            localStorage.setItem('userData_backup', JSON.stringify(data.user));
            localStorage.setItem('last_sync', Date.now().toString());
            
            userData = { 
                ...userData, 
                ...data.user,
                balance: parseFloat(data.user.balance) || 0,
                xp: parseInt(data.user.xp) || 0,
                level: parseInt(data.user.level) || 1
            };
            
            updateDisplay();
            updateAdminButton();

            // التحقق من الاشتراك في القنوات
            if (data.user.isSubscribed === false) {
                showPage('channels');
                showMessage('يجب الاشتراك في القنوات لاستخدام التطبيق', 'error');
                const bottomNav = document.getElementById('BottomNavigation');
                if (bottomNav) bottomNav.style.display = 'none';
            } else {
                const bottomNav = document.getElementById('BottomNavigation');
                if (bottomNav) bottomNav.style.display = 'flex';
                showMessage('تم تحميل بياناتك بنجاح!', 'success');
            }
        } else {
            console.error('❌ Server error:', data.error);
            // محاولة استخدام النسخة الاحتياطية
            await tryLoadBackupData();
        }
    } catch (err) {
        console.error('❌ Error loading user data:', err);
        // محاولة استخدام النسخة الاحتياطية
        await tryLoadBackupData();
    } finally {
        isLoadingUserData = false;
    }
}

// ✅ دالة جديدة: محاولة تحميل البيانات من النسخة الاحتياطية
async function tryLoadBackupData() {
    try {
        const backup = localStorage.getItem('userData_backup');
        const lastSync = localStorage.getItem('last_sync');
        
        if (backup && lastSync) {
            const backupData = JSON.parse(backup);
            const syncTime = parseInt(lastSync);
            const now = Date.now();
            const hoursSinceSync = (now - syncTime) / (1000 * 60 * 60);
            
            // استخدام النسخة الاحتياطية فقط إذا كانت أقل من 24 ساعة
            if (hoursSinceSync < 24) {
                userData = { 
                    ...userData, 
                    ...backupData,
                    balance: parseFloat(backupData.balance) || 0,
                    xp: parseInt(backupData.xp) || 0,
                    level: parseInt(backupData.level) || 1
                };
                
                updateDisplay();
                showMessage('تم تحميل البيانات من النسخة الاحتياطية', 'info');
                console.log('✅ Loaded from backup:', userData);
                
                // محاولة مزامنة مع الخادم
                setTimeout(syncWithServer, 2000);
                return;
            }
        }
        
        showMessage('❌ تعذر الاتصال بالخادم. يرجى التحقق من اتصال الإنترنت وإعادة المحاولة.', 'error');
    } catch (backupErr) {
        console.error('❌ Error loading backup data:', backupErr);
        showMessage('❌ خطأ في تحميل البيانات. يرجى إعادة تحميل الصفحة.', 'error');
    }
}

// ✅ دالة جديدة: مزامنة البيانات مع الخادم
async function syncWithServer() {
    try {
        const data = await secureFetch('/sync-data', { 
            userId: userData.id
        });

        if (data.success) {
            // تحديث البيانات المحلية بأحدث بيانات من الخادم
            userData = { 
                ...userData, 
                ...data.user,
                balance: parseFloat(data.user.balance) || 0,
                xp: parseInt(data.user.xp) || 0,
                level: parseInt(data.user.level) || 1
            };
            
            // تحديث النسخة الاحتياطية
            localStorage.setItem('userData_backup', JSON.stringify(data.user));
            localStorage.setItem('last_sync', Date.now().toString());
            
            updateDisplay();
            console.log('✅ Data synced successfully:', userData);
        }
    } catch (syncErr) {
        console.error('❌ Error syncing data:', syncErr);
    }
}

// ✅ دالة جديدة: تصحيح بيانات المستخدم
async function debugUserData() {
    try {
        const data = await secureFetch('/debug/user-data', { 
            userId: userData.id
        });

        console.log('🔧 Debug user data:', data);
        showMessage('✅ تم تصحيح البيانات. راجع وحدة التحكم للمزيد من المعلومات.', 'success');
        return data;
    } catch (err) {
        console.error('❌ Error debugging user data:', err);
        showMessage('❌ فشل في تصحيح البيانات', 'error');
    }
    return null;
}

// ✅ دالة جديدة: إنشاء مستخدم جديد
async function createNewUser() {
    try {
        const createData = await secureFetch('/create-user', { 
            userId: userData.id,
            username: userData.username,
            firstName: userData.first_name,
            lastName: userData.last_name
        });

        if (createData.success) {
            showMessage('تم إنشاء حسابك بنجاح!', 'success');
            // إعادة تحميل البيانات
            await loadUserData();
        } else {
            showMessage('فشل في إنشاء الحساب: ' + createData.error, 'error');
        }
    } catch (createErr) {
        console.error('❌ Error creating user:', createErr);
        showMessage('❌ خطأ في إنشاء الحساب. يرجى إعادة تحميل الصفحة.', 'error');
    }
}

// Save user data
async function saveUserData() {
    try {
        const data = await secureFetch('/update-user', {
            id: userData.id,
            balance: userData.balance,
            invites: userData.invites,
            ads_watched_today: userData.adsWatchedToday,
            level: userData.level,
            points: userData.points,
            xp: userData.xp
        });

        if (data.success) {
            // حفظ نسخة احتياطية محلية
            localStorage.setItem('userData_backup', JSON.stringify(userData));
            localStorage.setItem('last_sync', Date.now().toString());
            console.log('✅ User data saved successfully');
        } else {
            console.error('❌ Failed to save user data:', data.error);
        }
    } catch (err) {
        console.error('❌ Error updating user data:', err);
        // حفظ نسخة احتياطية محلية في حالة فشل الاتصال
        localStorage.setItem('userData_backup', JSON.stringify(userData));
        localStorage.setItem('last_sync', Date.now().toString());
    }
}

// Process referral
async function processReferral(referralId) {
    if (localStorage.getItem('ref_processed_' + referralId) === 'true') {
        return;
    }

    try {
        const data = await secureFetch('/process-referral', {
            userId: userData.id,
            referralId: referralId
        });

        if (data.success) {
            const referralBonus = window.appSettings?.REFERRAL_BONUS || 3;
            userData.balance += referralBonus;
            userData.invites += 1;
            await saveUserData();
            updateDisplay();
            localStorage.setItem('ref_processed_' + referralId, 'true');
            showMessage(`تمت إضافة ${referralBonus} CMD لدعوة صديق!`, 'success');
        }
    } catch (err) {
        console.error('❌ Error processing referral:', err);
    }
}

// Update UI elements
function updateDisplay() {
    document.getElementById('userBalance').textContent = userData.balance.toFixed(2) + ' CMD';
    document.getElementById('inviteCount').textContent = userData.invites;
    
    const dailyLimit = window.appSettings?.DAILY_AD_LIMIT || 50;
    document.getElementById('adsToday').textContent = userData.adsWatchedToday + '/' + dailyLimit;
    
    document.getElementById('userLevel').textContent = userData.level;
    document.getElementById('userPoints').textContent = userData.points;
    document.getElementById('withdrawBalance').textContent = userData.balance.toFixed(2) + ' CMD';
    document.getElementById('totalInvites').textContent = userData.invites;
    
    // تحديث شريط تقدم XP
    updateXPProgress();
    
    const adsProgress = (userData.adsWatchedToday / dailyLimit) * 100;
    document.getElementById('adsProgress').style.width = adsProgress + '%';
    document.getElementById('adsProgressText').textContent = userData.adsWatchedToday + '/' + dailyLimit + ' إعلان';

    const minWithdrawal = parseFloat(window.appSettings?.MIN_WITHDRAWAL ?? 15);

    const homeMinEl = document.getElementById('homeMinWithdrawText');
    if (homeMinEl) {
        homeMinEl.textContent = `1 CMD = 0.005 USDT | يمكنك السحب عند الوصول إلى ${minWithdrawal} CMD`;
    }

    const withdrawMinEl = document.getElementById('withdrawMinWithdrawText');
    if (withdrawMinEl) {
        withdrawMinEl.textContent = `الحد الأدنى للسحب هو ${minWithdrawal} CMD (${(minWithdrawal * 0.005).toFixed(2)} USDT)`;
    }

    const infoMinEl = document.getElementById('infoMinWithdrawText');
    if (infoMinEl) {
        infoMinEl.textContent = `سحب الأرباح: عند الوصول إلى ${minWithdrawal} CMD`;
    }

    const withdrawAmountInput = document.getElementById('withdrawAmount');
    if (withdrawAmountInput) {
        withdrawAmountInput.min = minWithdrawal;
        withdrawAmountInput.placeholder = `أدخل المبلغ (الحد الأدنى ${minWithdrawal} CMD)`;
        const amount = parseFloat(withdrawAmountInput.value) || 0;
        const usdtAmount = amount * 0.005;
        document.getElementById('usdtEquivalent').textContent = usdtAmount.toFixed(2) + ' USDT';
    }
}

// ✅ دالة جديدة لتحديث شريط تقدم XP
function updateXPProgress() {
    const xpElement = document.getElementById('userXP');
    const xpProgressElement = document.getElementById('xpProgress');
    const xpTextElement = document.getElementById('xpProgressText');
    
    if (xpElement) {
        xpElement.textContent = userData.xp + ' XP';
    }
    
    if (xpProgressElement && xpTextElement) {
        const levelsXP = window.appSettings?.LEVELS_XP_REQUIREMENT || [0, 100, 250, 500, 1000, 2000, 4000, 8000, 16000, 32000];
        const currentLevel = userData.level;
        const currentLevelXP = levelsXP[currentLevel - 1] || 0;
        const nextLevelXP = levelsXP[currentLevel] || levelsXP[levelsXP.length - 1] * 2;
        const xpForNextLevel = nextLevelXP - currentLevelXP;
        const currentXPProgress = userData.xp - currentLevelXP;
        
        const progressPercent = (currentXPProgress / xpForNextLevel) * 100;
        xpProgressElement.style.width = Math.min(progressPercent, 100) + '%';
        xpTextElement.textContent = `${currentXPProgress}/${xpForNextLevel} XP للمستوى ${currentLevel + 1}`;
    }
}

// Generate invite link
function generateInviteLink() {
    const link = `https://t.me/cryptoworldxbot?start=ref${userData.id}`;
    document.getElementById('inviteLink').textContent = link;
}

// Copy invite link
function copyInviteLink() {
    const link = document.getElementById('inviteLink').textContent;
    navigator.clipboard.writeText(link).then(() => {
        showMessage('تم نسخ الرابط بنجاح!', 'success');
    }).catch(err => {
        showMessage('فشل في نسخ الرابط', 'error');
        console.error('❌ Failed to copy:', err);
    });
}

// Select withdraw method
function selectWithdrawMethod(method) {
    currentWithdrawMethod = method;
    document.querySelectorAll('.withdraw-method').forEach(item => {
        item.classList.remove('selected');
    });
    document.querySelector(`.withdraw-method[data-method="${method}"]`).classList.add('selected');

    const label = document.getElementById('withdrawDetailsLabel');
    const input = document.getElementById('withdrawAddress');

    switch(method) {
        case 'vodafone':
            label.textContent = 'رقم فودافون كاش';
            input.placeholder = 'أدخل رقم فودافون كاش';
            break;
        case 'orange':
            label.textContent = 'رقم أورانج كاش';
            input.placeholder = 'أدخل رقم أورانج كاش';
            break;
        case 'egmoney':
            label.textContent = 'رقم EG Money';
            input.placeholder = 'أدخل رقم EG Money';
            break;
        case 'binance':
            label.textContent = 'Binance ID';
            input.placeholder = 'أدخل Binance ID';
            break;
        case 'bybit':
            label.textContent = 'Bybit ID';
            input.placeholder = 'أدخل Bybit ID';
            break;
        case 'okx':
            label.textContent = 'OKX ID';
            input.placeholder = 'أدخل OKX ID';
            break;
        case 'ton':
            label.textContent = 'عنوان محفظة TON';
            input.placeholder = 'أدخل عنوان محفظة TON';
            break;
        case 'usdt':
            label.textContent = 'عنوان محفظة USDT';
            input.placeholder = 'أدخل عنوان محفظة USDT';
            break;
        case 'userrrr':
            label.textContent = 'رابط القناة 👇';
            input.placeholder = 'رابط القناة';
            break;
        default:
            label.textContent = 'رقم المحفظة';
            input.placeholder = 'أدخل رقم المحفظة';
    }
}

// ✅ دالة للسحب الآمن مع OTP - النسخة المصححة
async function secureWithdraw(amount, method, address) {
    try {
        console.log("💰 Starting secure withdrawal process...");
        
        // طلب إرسال OTP
        console.log("📱 Requesting OTP...");
        const otpResponse = await secureFetch('/security/send-otp', {
            user_id: userData.id,
            action: 'withdraw'
        });

        if (!otpResponse.success) {
            console.error("❌ OTP request failed:", otpResponse.error);
            showMessage('فشل في إرسال رمز التحقق: ' + otpResponse.error, 'error');
            return { success: false };
        }

        console.log("✅ OTP requested successfully, waiting for user input...");
        
        // انتظار إدخال OTP من المستخدم
        const otp = await promptForOTP();
        
        if (!otp) {
            showMessage('تم إلغاء عملية السحب', 'error');
            return { success: false };
        }

        console.log("🔢 OTP entered:", otp);
        
        // تنفيذ السحب مع OTP
        console.log("🚀 Sending withdrawal request with OTP...");
        const result = await secureFetch('/secure-withdraw', {
            user_id: userData.id,
            amount: amount,
            method: method,
            address: address,
            otp: otp
        });

        console.log("✅ Withdrawal response:", result);
        
        return result;
        
    } catch (error) {
        console.error('❌ Secure withdraw error:', error);
        showMessage('حدث خطأ أثناء معالجة طلب السحب: ' + error.message, 'error');
        throw error;
    }
}

// ✅ دالة لطلب إدخال OTP
function promptForOTP() {
    return new Promise((resolve) => {
        const otpModal = document.createElement('div');
        otpModal.className = 'modal active';
        otpModal.innerHTML = `
            <div class="modal-content" style="max-width: 350px; text-align: center;">
                <div class="modal-header">
                    <div class="modal-title">🔐 التحقق بخطوتين</div>
                </div>
                <div class="modal-body">
                    <p style="margin-bottom: 15px; color: #666;">تم إرسال رمز تحقق إلى رسائلك في Telegram</p>
                    <div class="form-group">
                        <input type="text" id="otpInput" class="form-input otp-input" 
                               placeholder="أدخل الرمز المكون من 6 أرقام" 
                               maxlength="6" 
                               pattern="[0-9]{6}"
                               style="text-align: center; font-size: 18px; letter-spacing: 5px; font-weight: bold;">
                        <div style="margin-top: 10px; font-size: 12px; color: #888;">الرمز صالح لمدة 5 دقائق</div>
                    </div>
                </div>
                <div class="modal-footer" style="justify-content: center; gap: 10px;">
                    <button class="btn btn-primary" onclick="submitOTP()" style="min-width: 100px;">
                        <i class="fas fa-check"></i> تأكيد
                    </button>
                    <button class="btn btn-secondary" onclick="cancelOTP()" style="min-width: 100px;">
                        <i class="fas fa-times"></i> إلغاء
                    </button>
                </div>
            </div>
        `;
        
        document.body.appendChild(otpModal);
        
        // إضافة event listener لإدخال OTP
        const otpInput = document.getElementById('otpInput');
        otpInput.focus();
        
        otpInput.addEventListener('input', function() {
            this.value = this.value.replace(/[^0-9]/g, '');
            if (this.value.length === 6) {
                submitOTP();
            }
        });
        
        // إضافة event listener لزر Enter
        otpInput.addEventListener('keypress', function(e) {
            if (e.key === 'Enter' && this.value.length === 6) {
                submitOTP();
            }
        });
        
        window.submitOTP = function() {
            const otp = document.getElementById('otpInput').value;
            if (otp.length === 6 && /^\d{6}$/.test(otp)) {
                document.body.removeChild(otpModal);
                resolve(otp);
            } else {
                showMessage('يرجى إدخال رمز مكون من 6 أرقام', 'error');
                otpInput.focus();
                otpInput.select();
            }
        };
        
        window.cancelOTP = function() {
            document.body.removeChild(otpModal);
            resolve(null);
        };
    });
}

// ✅ دالة للسحب الطارئ بدون OTP
async function emergencyWithdraw(amount, method, address) {
    try {
        console.log("🚨 Starting emergency withdrawal process...");
        
        const result = await secureFetch('/emergency-withdraw', {
            user_id: userData.id,
            amount: amount,
            method: method,
            address: address
        });

        console.log("✅ Emergency withdrawal response:", result);
        return result;
        
    } catch (error) {
        console.error('❌ Emergency withdraw error:', error);
        showMessage('حدث خطأ أثناء معالجة طلب السحب الطارئ: ' + error.message, 'error');
        throw error;
    }
}

// Process withdrawal
async function processWithdrawal() {
    if (!currentWithdrawMethod) {
        showMessage('يرجى اختيار طريقة السحب', 'error');
        return;
    }

    const address = document.getElementById('withdrawAddress').value;
    const amount = parseFloat(document.getElementById('withdrawAmount').value);

    if (!address) {
        showMessage('يرجى إدخال عنوان المحفظة', 'error');
        return;
    }

    const min = parseFloat(window.appSettings?.MIN_WITHDRAWAL ?? 15);

    if (!amount || amount < min) {
        showMessage(`الحد الأدنى للسحب هو ${min} CMD`, 'error');
        return;
    }

    if (amount > userData.balance) {
        showMessage('رصيدك غير كافي للسحب', 'error');
        return;
    }

    showMessage('جاري معالجة طلب السحب...', 'info');

    try {
        // استخدام السحب الآمن بدلاً من العادي
        const result = await secureWithdraw(amount, currentWithdrawMethod, address);

        if (result.success) {
            userData.balance -= amount;
            await saveUserData();
            updateDisplay();
            showMessage('✅ تم إرسال طلب السحب بنجاح! سيتم معالجته خلال 24 ساعة', 'success');

            document.getElementById('withdrawAddress').value = '';
            document.getElementById('withdrawAmount').value = '';
            currentWithdrawMethod = '';

            document.querySelectorAll('.withdraw-method').forEach(item => {
                item.classList.remove('selected');
            });
        } else {
            showMessage(result.error, 'error');
        }
    } catch (err) {
        console.error('❌ Error processing withdrawal:', err);
        showMessage('حدث خطأ أثناء معالجة طلب السحب', 'error');
    }
}

// Submit partnership request
async function submitPartnershipRequest() {
    const channelName = document.getElementById('channelName').value;
    const channelLink = document.getElementById('channelLink').value;
    const channelDescription = document.getElementById('channelDescription').value;

    if (!channelName || !channelLink) {
        showMessage('يرجى ملء جميع الحقول المطلوبة', 'error');
        return;
    }

    showMessage('جاري إرسال طلب الشراكة...', 'info');

    try {
        const data = await secureFetch('/partnership-request', {
            user_id: userData.id,
            channel_name: channelName,
            channel_link: channelLink,
            channel_description: channelDescription
        });

        if (data.success) {
            showMessage('✅ تم إرسال طلب الشراكة بنجاح! سيتم الرد عليك قريباً', 'success');
            document.getElementById('channelName').value = '';
            document.getElementById('channelLink').value = '';
            document.getElementById('channelDescription').value = '';
            closeModal('partnershipModal');
        } else {
            showMessage(data.error, 'error');
        }
    } catch (err) {
        console.error('❌ Error submitting partnership request:', err);
        showMessage('حدث خطأ أثناء إرسال طلب الشراكة', 'error');
    }
}

// Load leaderboard with top 3 and full list - النسخة المصححة
async function loadLeaderboard() {
    const topThreeContainer = document.getElementById('topThree');
    const container = document.getElementById('leaderboardList');

    topThreeContainer.innerHTML = '<div style="text-align: center; color: var(--light-text); padding: 20px;">جاري تحميل المتصدرين...</div>';
    container.innerHTML = '';

    try {
        // استخدام fetch مباشر لأن الـ endpoint هو GET
        const response = await fetch(`${API_BASE}/leaderboard`);
        
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        
        const data = await response.json();

        topThreeContainer.innerHTML = '';
        container.innerHTML = '';

        if (data.leaderboard && data.leaderboard.length > 0) {
            const topThree = data.leaderboard.slice(0, 3);
            topThree.forEach((user, index) => {
                const topUserDiv = document.createElement('div');
                topUserDiv.className = `top-user top-user-${index + 1}`;
                const avatarText = user.first_name ? user.first_name.charAt(0) : user.username ? user.username.charAt(0) : 'U';

                topUserDiv.innerHTML = `
                    <div class="top-user-avatar">
                        <img src="https://t.me/i/userpic/320/${user.username || 'default'}.jpg"
                             onerror="this.src='https://t.me/i/userpic/320/default.jpg'; this.style.backgroundColor='var(--accent)'; this.style.display='flex'; this.style.alignItems='center'; this.style.justifyContent='center'; this.textContent='${avatarText}'; this.style.fontWeight='bold'; this.style.color='white';"
                             style="width: 100%; height: 100%; object-fit: cover; border-radius: 50%;">
                    </div>
                    <div class="top-user-name">${user.first_name || user.username || 'مستخدم'}</div>
                    <div class="top-user-points">
                        ${index === 0 ? '<i class="fas fa-crown crown-icon"></i>' : ''}
                        ${user.balance.toFixed(2)}
                        <span style="color: var(--gold);">CMD</span>
                    </div>
                    <div class="top-user-level">المستوى ${user.level || 1}</div>
                `;
                topThreeContainer.appendChild(topUserDiv);
            });

            data.leaderboard.slice(3).forEach((user, index) => {
                const item = document.createElement('div');
                item.className = 'leaderboard-item';
                const avatarText = user.first_name ? user.first_name.charAt(0) : user.username ? user.username.charAt(0) : 'U';

                item.innerHTML = `
                    <div class="rank">#${index + 4}</div>
                    <div class="user-avatar">
                        <img src="https://t.me/i/userpic/320/${user.username || 'default'}.jpg"
                             onerror="this.src='https://t.me/i/userpic/320/default.jpg'; this.style.backgroundColor='var(--accent)'; this.style.display='flex'; this.style.alignItems='center'; this.style.justifyContent='center'; this.textContent='${avatarText}'; this.style.fontWeight='bold'; this.style.color='white';"
                             style="width: 100%; height: 100%; object-fit: cover; border-radius: 50%;">
                    </div>
                    <div class="user-info">
                        <div class="username">${user.first_name || user.username || 'مستخدم'}</div>
                        <div class="user-level">المستوى ${user.level || 1} | ${user.xp || 0} XP</div>
                        <div class="user-points">
                            ${user.balance.toFixed(2)}
                            <span style="color: var(--gold);">CMD</span>
                        </div>
                    </div>
                `;
                container.appendChild(item);
            });
        } else {
            topThreeContainer.innerHTML = '';
            container.innerHTML = '<div style="text-align: center; color: var(--light-text); padding: 20px;">لا توجد مستخدمين في المتصدرين حالياً<br>كن أول من يجمع النقاط!</div>';
        }
    } catch (err) {
        console.error('❌ Error loading leaderboard:', err);
        topThreeContainer.innerHTML = '';
        container.innerHTML = `
            <div style="text-align: center; color: var(--light-text); padding: 20px;">
                <div>خطأ في الاتصال بالخادم</div>
                <button onclick="loadLeaderboard()" style="margin-top: 10px; padding: 8px 16px; background: var(--info); color: white; border: none; border-radius: 8px; cursor: pointer;">
                    إعادة المحاولة
                </button>
            </div>
        `;
    }
}

// Show message
function showMessage(text, type) {
    const notification = document.createElement('div');
    notification.className = `notification notification-${type}`;
    notification.innerHTML = `
        <div class="notification-icon">
            <i class="fas fa-${type === 'success' ? 'check-circle' : type === 'error' ? 'exclamation-circle' : 'info-circle'}"></i>
        </div>
        <div class="notification-content">${text}</div>
        <button class="notification-close" onclick="this.parentElement.remove()">
            <i class="fas fa-times"></i>
        </button>
    `;
    document.body.appendChild(notification);
    setTimeout(() => {
        if (notification.parentElement) {
            notification.remove();
        }
    }, 5000);
}

// ✅ دالة جديدة: تحميل وعرض قائمة الإحالات
async function loadReferrals() {
    const container = document.getElementById('referralsList');
    container.innerHTML = '<div style="text-align: center; color: var(--light-text); padding: 20px;">جارٍ تحميل قائمة الإحالات...</div>';
    try {
        const response = await fetch(`${API_BASE}/get_referrals?user_id=${userData.id}`);
        const data = await response.json();
        if (data.success) {
            if (data.referrals.length === 0) {
                container.innerHTML = '<div style="text-align: center; color: var(--light-text); padding: 20px;">لا توجد إحالات حتى الآن. شارك رابطك لبدء كسب المكافآت!</div>';
                return;
            }
            let html = '<ul style="list-style: none; padding: 0; margin: 0;">';
            const referralBonus = window.appSettings?.REFERRAL_BONUS || 3;
            data.referrals.forEach(referral => {
                html += `
                    <li style="padding: 12px 0; border-bottom: 1px solid var(--card-border-light); display: flex; justify-content: space-between; align-items: center;">
                        <span><strong>ID:</strong> ${referral.id} | <strong>Username:</strong> ${referral.username || '---'}</span>
                        <span style="color: var(--gold); font-weight: bold;">+${referralBonus} CMD</span>
                    </li>
                `;
            });
            html += '</ul>';
            container.innerHTML = html;
        } else {
            container.innerHTML = '<div style="text-align: center; color: var(--error); padding: 20px;">❌ ' + (data.error || 'حدث خطأ أثناء تحميل الإحالات') + '</div>';
        }
    } catch (err) {
        container.innerHTML = '<div style="text-align: center; color: var(--error); padding: 20px;">❌ حدث خطأ في الاتصال بالخادم.</div>';
        console.error('❌ Error loading referrals:', err);
    }
}

// Page navigation - الإصدار المصحح
function showPage(pageId) {
    // إخفاء جميع الصفحات
    document.querySelectorAll('.page').forEach(page => {
        page.classList.remove('active');
    });
    
    // إظهار الصفحة المطلوبة
    const targetPage = document.getElementById(pageId);
    if (targetPage) {
        targetPage.classList.add('active');
    }
    
    // تحديث شريط التنقل السفلي
    document.querySelectorAll('.nav-item').forEach(item => {
        item.classList.remove('active');
    });
    
    const pageIndexMap = {
        'home': 0,
        'tasks': 1, 
        'invite': 2,
        'withdraw': 3,
        'leaderboard': 4,
        'games': 5
    };
    
    const pageIndex = pageIndexMap[pageId];
    const navItems = document.querySelectorAll('.nav-item');
    if (pageIndex !== undefined && navItems[pageIndex]) {
        navItems[pageIndex].classList.add('active');
    }

    // تحميل المحتوى الديناميكي لكل صفحة
    switch(pageId) {
        case 'leaderboard':
            loadLeaderboard();
            break;
        case 'tasks':
            loadTasks();
            break;
        case 'withdraw':
            loadPaymentMethods();
            break;
        case 'channels':
            loadChannels();
            break;
        case 'invite':
            loadReferrals();
            break;
        case 'games':
            updateComboGameButton();
            break;
    }
}

// ✅ دالة جديدة: تحميل وعرض المهام
async function loadTasks() {
    const container = document.getElementById('tasksContainer');
    container.innerHTML = '<div class="loading-message">جاري تحميل المهام...</div>';

    try {
        const response = await fetch(`${API_BASE}/tasks?user_id=${userData.id}`);
        const data = await response.json();

        if (data.success) {
            if (data.tasks.length === 0) {
                container.innerHTML = '<div class="no-tasks">🎉 مبروك! لقد أكملت جميع المهام المتاحة حاليًا. عد لاحقًا لمزيد من المهام.</div>';
                return;
            }

            let tasksHTML = '';
            data.tasks.forEach(task => {
                tasksHTML += `
                    <div class="task-card">
                        <div class="task-header">
                            <div class="task-title">
                                <i class="fas fa-tasks"></i>
                                ${task.title}
                            </div>
                            <div class="task-reward">
                                <i class="fas fa-coins"></i>
                                ${task.reward} CMD
                            </div>
                        </div>
                        <div class="task-description">
                            ${task.description || 'لا يوجد وصف لهذه المهمة.'}
                        </div>
                        <div class="task-actions">
                            <button class="btn-task btn-join" onclick="window.open('${task.channel}', '_blank')">
                                <i class="fas fa-external-link-alt"></i>
                                الانتقال إلى القناة
                            </button>
                            <button class="btn-task btn-complete" onclick="completeTask(${task.id})">
                                <i class="fas fa-check-circle"></i>
                                تأكيد الإكمال
                            </button>
                        </div>
                    </div>
                `;
            });

            container.innerHTML = tasksHTML;
        } else {
            container.innerHTML = '<div class="no-tasks">❌ حدث خطأ أثناء تحميل المهام. يرجى المحاولة لاحقًا.</div>';
            console.error('❌ Error loading tasks:', data.error);
        }
    } catch (err) {
        container.innerHTML = '<div class="no-tasks">❌ حدث خطأ في الاتصال بالخادم.</div>';
        console.error('❌ Network error loading tasks:', err);
    }
}

// ✅ دالة جديدة: تحميل وعرض وسائل الدفع من settings.json
async function loadPaymentMethods() {
    try {
        let settings = window.appSettings;
        if (!settings) {
            const response = await fetch('/settings');
            settings = await response.json();
            window.appSettings = settings;
        }
        const container = document.getElementById('withdrawMethods');
        let html = '';
        const methodsByCategory = { digital: [], exchange: [], local: [] };
        (settings.PAYMENT_METHODS || []).forEach(method => {
            methodsByCategory[method.category].push(method);
        });
        const categoryTitles = { digital: 'المحافظ الرقمية', exchange: 'منصات التداول', local: 'المحافظ المحلية' };
        Object.keys(methodsByCategory).forEach(category => {
            if (methodsByCategory[category].length > 0) {
                html += `<div style="grid-column: 1 / -1; text-align: right; font-weight: bold; color: var(--gold); margin: 15px 0 5px;">${categoryTitles[category]}</div>`;
                methodsByCategory[category].forEach(method => {
                    const isImageUrl = /\.(png|jpg|jpeg|webp|gif|svg)$/i.test(method.icon);
                    const iconHtml = isImageUrl
                        ? `<img src="${method.icon}" style="height: 42px; object-fit: contain; border-radius: 4px;" onerror="this.style.display='none';">`
                        : `<i class="${method.icon}"></i>`;
                    html += `
                        <div class="withdraw-method" data-method="${method.id}" onclick="selectWithdrawMethod('${method.id}')">
                            <div class="withdraw-method-icon">${iconHtml}</div>
                            <div class="withdraw-method-name">${method.name}</div>
                        </div>
                    `;
                });
            }
        });
        container.innerHTML = html;
    } catch (err) {
        console.error('❌ Error loading payment methods:', err);
        document.getElementById('withdrawMethods').innerHTML = '<div style="text-align: center; color: var(--error); padding: 20px;">❌ حدث خطأ في تحميل وسائل الدفع</div>';
    }
}

// ✅ دالة جديدة: تأكيد إكمال مهمة
async function completeTask(taskId) {
    showMessage('جارٍ التحقق من إكمال المهمة...', 'info');

    try {
        const data = await secureFetch('/tasks/complete', {
            user_id: userData.id,
            task_id: taskId
        });

        if (data.success) {
            userData.balance += data.reward;
            await saveUserData();
            updateDisplay();
            showMessage(`✅ تم إكمل المهمة بنجاح! حصلت على ${data.reward} CMD`, 'success');
            loadTasks();
        } else {
            showMessage(`❌ ${data.error}`, 'error');
        }
    } catch (err) {
        showMessage('❌ حدث خطأ أثناء معالجة طلبك. يرجى المحاولة لاحقًا.', 'error');
        console.error('❌ Error completing task:', err);
    }
}

// Watch ad function with libtl ads
async function watchAd() {
    const today = new Date().toDateString();
    let adsWatchedToday = parseInt(localStorage.getItem('adsWatchedToday') || '0');
    const lastAdDate = localStorage.getItem('lastAdDate');

    if (lastAdDate !== today) {
        adsWatchedToday = 0;
        localStorage.setItem('lastAdDate', today);
        localStorage.setItem('adsWatchedToday', '0');
    }

    const dailyLimit = 50;
    if (adsWatchedToday >= dailyLimit) {
        showMessage(`لقد وصلت للحد الأقصى من الإعلانات اليوم (${dailyLimit} إعلان)`, 'error');
        return;
    }

    // التحقق من الوقت منذ آخر إعلان
    const lastAdWatch = localStorage.getItem('lastAdWatchTime');
    if (lastAdWatch) {
        const now = Date.now();
        const timeSinceLastAd = now - parseInt(lastAdWatch);
        if (timeSinceLastAd < 30000) { // 30 ثانية
            const remaining = 30000 - timeSinceLastAd;
            showMessage(`يجب الانتظار ${Math.ceil(remaining / 1000)} ثانية قبل مشاهدة الإعلان التالي`, 'error');
            return;
        }
    }

    showMessage('جاري تحميل الإعلان...', 'info');

    try {
        // استدعاء دالة الإعلان من libtl
        if (typeof show_9800891 === 'function') {
            await show_9800891();
        } else {
            throw new Error('لم يتم تحميل الإعلان بشكل صحيح');
        }

        adsWatchedToday += 1;
        localStorage.setItem('adsWatchedToday', String(adsWatchedToday));
        localStorage.setItem('lastAdWatchTime', Date.now().toString()); // حفظ وقت آخر إعلان

        userData.balance = (parseFloat(userData.balance) || 0) + 0.10;
        userData.adsWatchedToday = adsWatchedToday;
        
        // إضافة نقاط الخبرة
        const xpPerAd = window.appSettings?.XP_PER_AD || 10;
        userData.xp += xpPerAd;
        
        await saveUserData();
        updateDisplay();

        const remaining = dailyLimit - adsWatchedToday;
        showMessage(`✅ تم مشاهدة الإعلان بنجاح! حصلت على 0.10 CMD و ${xpPerAd} XP\nالإعلانات المتبقية اليوم: ${remaining}`, 'success');

        // تعطيل الزر وبدء العد التنازلي
        startAdButtonCooldown();

    } catch (err) {
        console.error('❌ Error watching ad:', err);
        showMessage('حدث خطأ أثناء عرض الإعلان', 'error');
    }
}

// دالة العد التنازلي لزر الإعلان
function startAdButtonCooldown() {
    const button = document.getElementById('watchAdButton');
    if (!button) return;

    let timeLeft = 30;
    button.disabled = true;
    button.innerHTML = `<i class="fas fa-clock"></i> انتظر ${timeLeft} ثانية`;

    const countdown = setInterval(() => {
        timeLeft--;
        button.innerHTML = `<i class="fas fa-clock"></i> انتظر ${timeLeft} ثانية`;

        if (timeLeft <= 0) {
            clearInterval(countdown);
            button.disabled = false;
            button.innerHTML = `<i class="fas fa-play"></i> مشاهدة إعلان`;
        }
    }, 1000);
}

// تحديث التهيئة لفحص الوقت المتبقي
function updateAdButtonState() {
    const button = document.getElementById('watchAdButton');
    if (!button) return;

    const lastAdWatch = localStorage.getItem('lastAdWatchTime');
    if (lastAdWatch) {
        const now = Date.now();
        const timeSinceLastAd = now - parseInt(lastAdWatch);
        if (timeSinceLastAd < 30000) {
            const timeLeft = Math.ceil((30000 - timeSinceLastAd) / 1000);
            button.disabled = true;
            button.innerHTML = `<i class="fas fa-clock"></i> انتظر ${timeLeft} ثانية`;
            
            // استمرار العد التنازلي
            const countdown = setInterval(() => {
                const updatedTime = 30000 - (Date.now() - parseInt(lastAdWatch));
                if (updatedTime <= 0) {
                    clearInterval(countdown);
                    button.disabled = false;
                    button.innerHTML = `<i class="fas fa-play"></i> مشاهدة إعلان`;
                } else {
                    button.innerHTML = `<i class="fas fa-clock"></i> انتظر ${Math.ceil(updatedTime / 1000)} ثانية`;
                }
            }, 1000);
        }
    }
}

// تهيئة اللعبة
function initComboGame() {
    loadGameScore();
    updateComboGameButton();
    preloadGameImages();
}

// تحميل الصور مسبقاً لتحسين الأداء
function preloadGameImages() {
    const allImages = [...new Set([].concat(...Object.values(imageSets)))];
    allImages.forEach(src => {
        const img = new Image();
        img.src = src;
    });
}

// وظائف التنقل في اللعبة
function startComboGame() {
    if (!canPlayGame()) {
        showMessage('يجب الانتظار 24 ساعة بين كل محاولة لعب', 'error');
        return;
    }
    
    document.getElementById("game-main-page").style.display = "none";
    document.getElementById("game-page").style.display = "block";
}

function goBackFromGame() {
    document.getElementById("game-page").style.display = "none";
    document.getElementById("game-main-page").style.display = "block";
    resetGameState();
    updateComboGameButton();
}

// نظام النقاط والوقت في اللعبة
function loadGameScore() {
    const savedScore = localStorage.getItem('comboGameScore');
    if (savedScore) {
        gameScore = parseInt(savedScore);
        document.getElementById("game-score").textContent = gameScore;
    }
}

function saveGameScore() {
    localStorage.setItem('comboGameScore', gameScore);
}

function canPlayGame() {
    if (!userData.last_combo_play) return true;
    
    const lastPlayTime = new Date(userData.last_combo_play).getTime();
    const now = new Date().getTime();
    const cooldownHours = window.appSettings?.COMBO_GAME_COOLDOWN || 24;
    const cooldownMs = cooldownHours * 60 * 60 * 1000;
    
    return (now - lastPlayTime) >= cooldownMs;
}

function updateComboGameButton() {
    const playButton = document.getElementById('game-play-button');
    const timeMessage = document.getElementById('game-time-message');
    
    if (canPlayGame()) {
        playButton.disabled = false;
        playButton.textContent = 'ابدأ اللعب';
        playButton.style.background = 'linear-gradient(45deg, #ff6b6b, #4ecdc4)';
        timeMessage.style.display = 'none';
    } else {
        playButton.disabled = true;
        playButton.textContent = '⏳ انتظر';
        playButton.style.background = 'linear-gradient(45deg, #888, #666)';
        
        const lastPlayTime = new Date(userData.last_combo_play).getTime();
        const cooldownHours = window.appSettings?.COMBO_GAME_COOLDOWN || 24;
        const nextPlayTime = lastPlayTime + (cooldownHours * 60 * 60 * 1000);
        const timeLeft = nextPlayTime - Date.now();
        
        if (timeLeft > 0) {
            const hours = Math.floor(timeLeft / (1000 * 60 * 60));
            const minutes = Math.floor((timeLeft % (1000 * 60 * 60)) / (1000 * 60));
            const seconds = Math.floor((timeLeft % (1000 * 60)) / 1000);
            
            timeMessage.textContent = `يمكنك اللعب مرة أخرى بعد ${hours} ساعة و ${minutes} دقيقة و ${seconds} ثانية`;
            timeMessage.style.display = 'block';
            
            // تحديث العد التنازلي كل ثانية
            setTimeout(updateComboGameButton, 1000);
        } else {
            // إذا انتهى الوقت، تفعيل الزر
            playButton.disabled = false;
            playButton.textContent = 'ابدأ اللعب';
            playButton.style.background = 'linear-gradient(45deg, #ff6b6b, #4ecdc4)';
            timeMessage.style.display = 'none';
        }
    }
}

// منطق اللعبة
function showGameContent(num) {
    if (gameLocked) return;

    // إخفاء جميع الصناديق
    for (let i = 1; i <= 5; i++) {
        const box = document.getElementById("game-content" + i);
        box.style.display = "none";
        box.innerHTML = "";
    }

    // إظهار الصندوق المحدد
    const content = document.getElementById("game-content" + num);
    content.style.display = "block";

    // إنشاء شبكة الصور
    const grid = document.createElement("div");
    grid.className = "game-image-grid";

    imageSets[num].forEach((src, i) => {
        const cell = document.createElement("div");
        cell.className = "game-cell";
        cell.style.animationDelay = `${i * 0.1}s`;

        const img = document.createElement("img");
        img.src = src;
        img.loading = "lazy";
        img.onclick = () => selectGameImage(src, cell);
        cell.appendChild(img);

        grid.appendChild(cell);
    });

    content.appendChild(grid);
}

function selectGameImage(src, cellElement) {
    if (gameLocked || selectedImages.length >= 3 || selectedImages.includes(src)) return;
    
    selectedImages.push(src);
    
    const box = document.getElementById("game-chosen" + selectedImages.length);
    const img = document.createElement("img");
    img.src = src;
    img.alt = "صورة مختارة";
    box.innerHTML = "";
    box.appendChild(img);
    
    cellElement.classList.add("clicked");
    setTimeout(() => cellElement.classList.remove("clicked"), 300);
    
    if (selectedImages.length === 3) {
        gameLocked = true;
        setTimeout(checkGameScore, 500);
    }
}

async function checkGameScore() {
    const isCorrect = selectedImages.every(img => correctImages.includes(img));
    const resultMessage = document.getElementById("game-result-message");
    
    try {
        const data = await secureFetch('/game/submit-combo', {
            userId: userData.id,
            isCorrect: isCorrect
        });
        
        if (data.success) {
            userData.balance = data.new_balance;
            userData.last_combo_play = new Date().toISOString();
            
            if (data.reward > 0) {
                resultMessage.textContent = `🎉 مبروك! لقد ربحت ${data.reward} CMD!`;
                resultMessage.className = "game-result-message game-win";
                showMessage(`مبروك! فزت بـ ${data.reward} CMD مكافأة!`, 'success');
            } else {
                resultMessage.textContent = "للأسف، لم تربح هذه المرة 😔";
                resultMessage.className = "game-result-message game-lose";
            }
            
            // حفظ البيانات
            await saveUserData();
            
            // إعادة تحميل بيانات المستخدم للحصول على أحدث البيانات
            await loadUserData();
            
        } else {
            resultMessage.textContent = `❌ خطأ: ${data.error}`;
            resultMessage.className = "game-result-message game-lose";
        }

    } catch (error) {
        resultMessage.textContent = `❌ خطأ في الاتصال: ${error.message}`;
        resultMessage.className = "game-result-message game-lose";
    } finally {
        resultMessage.style.display = "block";
        
        // إعادة تعيين اللعبة بعد 3 ثواني
        setTimeout(() => {
            resetGameState();
            setTimeout(() => {
                goBackFromGame();
            }, 500);
        }, 3000);
    }
}

function resetGameState() {
    selectedImages = [];
    gameLocked = false;
    
    document.getElementById("game-chosen1").innerHTML = "1";
    document.getElementById("game-chosen2").innerHTML = "2";
    document.getElementById("game-chosen3").innerHTML = "3";
    
    for (let i = 1; i <= 5; i++) {
        document.getElementById("game-content" + i).style.display = "none";
        document.getElementById("game-content" + i).innerHTML = "";
    }
    
    document.getElementById("game-result-message").style.display = "none";
}

// ✅ دالة جديدة: تحميل وعرض القنوات الإجبارية من settings.json
async function loadChannels() {
    try {
        const response = await fetch('/settings');
        const settings = await response.json();
        const channels = settings.REQUIRED_CHANNELS || [];
        const container = document.getElementById('channelsList');
        container.innerHTML = '';

        channels.forEach((channel, index) => {
            const channelId = `channel-${index + 1}`;
            const statusId = `status-${index + 1}`;

            const channelHTML = `
                <div class="task-item" id="${channelId}">
                    <div class="task-header">
                        <div class="task-title"><i class="fas fa-hashtag"></i> ${channel.title}</div>
                        <div class="task-reward"><span id="${statusId}">غير مشترك</span></div>
                    </div>
                    <div class="task-description">
                        ${channel.description}
                    </div>
                    <button class="btn btn-primary" onclick="joinChannel('${channel.url}', '${channelId}', '${statusId}')">
                        <i class="fas fa-external-link-alt"></i> الذهاب إلى القناة
                    </button>
                    <button class="btn btn-secondary" onclick="verifySubscription('${channelId}', '${statusId}', '${channel.url}')" style="margin-top: 10px;">
                        <i class="fas fa-check"></i> تم الاشتراك
                    </button>
                </div>
            `;
            container.innerHTML += channelHTML;
        });
    } catch (err) {
        console.error('❌ Error loading channels:', err);
        document.getElementById('channelsList').innerHTML = '<div class="error-message">❌ حدث خطأ في تحميل القنوات</div>';
    }
}

// ✅ دالة للانتقال إلى القناة في تبويب جديد
function joinChannel(url, channelId, statusId) {
    window.open(url, '_blank');
}

// ✅ وظيفة للتحقق من الاشتراك
async function verifySubscription(channelId, statusId, channelUrl) {
    try {
        const data = await secureFetch('/verify-channel', {
            userId: userData.id,
            channelUrl: channelUrl
        });
        if (data.success) {
            document.getElementById(statusId).textContent = 'تم التحقق';
            document.getElementById(statusId).style.color = '#48bb78';
            document.getElementById(channelId).style.borderLeft = '5px solid #48bb78';
            checkAllSubscribed();
        } else {
            showMessage(data.error || 'حدث خطأ أثناء التحقق', 'error');
            document.getElementById(statusId).textContent = 'غير مشترك';
            document.getElementById(statusId).style.color = '';
            document.getElementById(channelId).style.borderLeft = '';
        }
    } catch (err) {
        console.error('❌ Error verifying subscription:', err);
        showMessage('حدث خطأ أثناء الاتصال بالخادم', 'error');
        document.getElementById(statusId).textContent = 'غير مشترك';
        document.getElementById(statusId).style.color = '';
        document.getElementById(channelId).style.borderLeft = '';
    }
}

// ✅ دالة للتحقق من جميع الاشتراكات
async function verifyAllSubscriptions() {
    try {
        const data = await secureFetch('/check-subscription', { 
            userId: userData.id 
        });
        
        if (data.success && data.isSubscribed) {
            userData.isSubscribed = true;
            await saveUserData();
            showPage('home');
            const bottomNav = document.getElementById('BottomNavigation');
            if (bottomNav) bottomNav.style.display = 'flex';
            showMessage('✅ تم تفعيل حسابك بنجاح! يمكنك الآن استخدام التطبيق.', 'success');
            return true;
        } else {
            showMessage('لم يتم التحقق من جميع الاشتراكات. تأكد من الاشتراك في جميع القنوات.', 'error');
            return false;
        }
    } catch (err) {
        console.error('❌ Error verifying subscription:', err);
        showMessage('حدث خطأ أثناء التحقق من الاشتراكات', 'error');
        return false;
    }
}

// ✅ دالة للتحقق من جميع الاشتراكات
function checkAllSubscribed() {
    // هذه دالة مساعدة يمكن تطويرها للتحقق من جميع القنوات
    console.log("🔍 Checking all subscriptions...");
}

// ✅ إظهار زر لوحة التحكم فقط للمسؤولين
function updateAdminButton() {
    const adminButton = document.getElementById('adminPanelButton');
    if (adminButton) {
        if (userData.isAdmin) {
            adminButton.style.display = 'block';
        } else {
            adminButton.style.display = 'none';
        }
    }
}

// ✅ دالة فتح لوحة التحكم
function openAdminPanel() {
    if (!userData.isAdmin) {
        showMessage('غير مصرح بالوصول إلى لوحة التحكم', 'error');
        return;
    }
    const adminId = userData.id;
    const key = '73hks9dKUe2028jd';
    window.open(`/admin/panel?key=${key}&admin_id=${adminId}`, '_blank');
}

// Modal functions
function showModal(modalId) {
    document.getElementById(modalId).style.display = 'block';
}

function closeModal(modalId) {
    document.getElementById(modalId).style.display = 'none';
}

// Close modals when clicking outside
window.onclick = function(event) {
    if (event.target.classList.contains('modal')) {
        event.target.style.display = 'none';
    }
}

// Add touch event for mobile devices
document.addEventListener('touchstart', function() {}, { passive: true });

// ✅ دالة لاختبار نظام OTP
async function testOTPSystem() {
    try {
        console.log("🧪 Testing OTP system...");
        const response = await fetch('/api/test-otp-system', {
            method: 'POST',
            headers: { 
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({
                user_id: userData.id,
                action: 'test'
            })
        });
        
        const data = await response.json();
        console.log("🧪 OTP Test Result:", data);
        
        if (data.success) {
            showMessage(`✅ تم اختبار نظام OTP بنجاح!`, 'success');
        } else {
            showMessage('❌ فشل اختبار نظام OTP', 'error');
        }
        
        return data;
    } catch (error) {
        console.error('❌ Error testing OTP:', error);
        showMessage('❌ خطأ في اختبار نظام OTP', 'error');
    }
}

// ✅ إضافة زر اختبار OTP للمسؤولين
if (userData.isAdmin) {
    const testButton = document.createElement('button');
    testButton.innerHTML = '🧪 اختبار OTP';
    testButton.style.position = 'fixed';
    testButton.style.top = '50px';
    testButton.style.left = '10px';
    testButton.style.zIndex = '1000';
    testButton.style.padding = '5px 10px';
    testButton.style.background = '#4ecdc4';
    testButton.style.color = 'white';
    testButton.style.border = 'none';
    testButton.style.borderRadius = '5px';
    testButton.style.cursor = 'pointer';
    testButton.onclick = testOTPSystem;
    document.body.appendChild(testButton);
}

console.log("✅ script.js loaded successfully with all security features and OTP fixes!");