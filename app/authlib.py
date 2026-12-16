# -*- coding: utf-8 -*-
"""حسابات الدخول والصلاحيات: كلمات المرور متخزنة PBKDF2 (مملحة)، والجلسات في ملف واحد جنب قاعدة البيانات."""
import os, json, hmac, hashlib, secrets, time, threading

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
PATH = os.path.join(DATA, "auth.json")
LOCK = threading.RLock()

ROLES = {"admin": "مدير", "user": "مستخدم"}
ITERS = 200000
SESSION_DAYS = 30
AUDIT_MAX = 800


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _load():
    try:
        with open(PATH, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            d = {}
    except Exception:
        d = {}
    d.setdefault("users", [])
    d.setdefault("sessions", {})
    d.setdefault("audit", [])
    return d


def _save(d):
    os.makedirs(DATA, exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PATH)


def _hash(pw, salt, iters=ITERS):
    return hashlib.pbkdf2_hmac("sha256", (pw or "").encode("utf-8"), bytes.fromhex(salt), int(iters)).hex()


def _find(d, u):
    u = (u or "").strip().lower()
    for x in d["users"]:
        if x.get("u") == u:
            return x
    return None


def _pub(x):
    return {"u": x["u"], "name": x.get("name") or "", "role": x.get("role") or "user",
            "role_ar": ROLES.get(x.get("role") or "user", "مستخدم"), "disabled": bool(x.get("disabled")),
            "created": x.get("created") or ""}


def _audit(d, user, action, detail=""):
    d["audit"].insert(0, {"ts": _now(), "user": user or "-", "action": action, "detail": detail or ""})
    del d["audit"][AUDIT_MAX:]


def audit(user, action, detail=""):
    with LOCK:
        d = _load()
        _audit(d, user, action, detail)
        _save(d)


def ready():
    return bool(_load()["users"])


def setup(pw, pw2):
    """أول مرة: إنشاء حساب admin بكلمة مرور يختارها المستخدم (مفيش كلمة مرور افتراضية)."""
    with LOCK:
        d = _load()
        if d["users"]:
            raise ValueError("الإعداد اتتم قبل كده، ادخل بكلمة المرور بتاعتك")
        pw = (pw or "").strip()
        if len(pw) < 4:
            raise ValueError("كلمة المرور قصيرة: 4 حروف أو أرقام على الأقل")
        if pw != (pw2 or "").strip():
            raise ValueError("كلمتا المرور مش متطابقتين")
        salt = secrets.token_hex(16)
        d["users"].append({"u": "admin", "name": "مدير النظام", "role": "admin", "salt": salt,
                           "hash": _hash(pw, salt), "iter": ITERS, "disabled": False, "created": _now()})
        _audit(d, "admin", "setup", "إنشاء حساب المدير")
        _save(d)
    return True


def login(u, pw):
    with LOCK:
        d = _load()
        x = _find(d, u)
        if x is None or x.get("disabled"):
            raise ValueError("اسم المستخدم أو كلمة المرور غلط")
        if not hmac.compare_digest(_hash(pw, x["salt"], x.get("iter", ITERS)), x["hash"]):
            raise ValueError("اسم المستخدم أو كلمة المرور غلط")
        tok = secrets.token_urlsafe(32)
        now = time.time()
        for k in [k for k, v in d["sessions"].items() if v.get("exp", 0) < now]:
            d["sessions"].pop(k, None)
        d["sessions"][tok] = {"u": x["u"], "exp": now + SESSION_DAYS * 86400}
        _audit(d, x["u"], "login", "")
        _save(d)
        return tok, _pub(x)


def user_for(token):
    if not token:
        return None
    with LOCK:
        d = _load()
        s = d["sessions"].get(token)
        if not s or s.get("exp", 0) < time.time():
            return None
        x = _find(d, s.get("u"))
        if x is None or x.get("disabled"):
            return None
        return _pub(x)


def logout(token):
    if not token:
        return
    with LOCK:
        d = _load()
        s = d["sessions"].pop(token, None)
        if s:
            _audit(d, s.get("u"), "logout", "")
        _save(d)


def clear_sessions():
    """كل تشغيل جديد للبرنامج بيطلب اسم المستخدم وكلمة المرور من الأول (مفيش جلسة قديمة بتفضل مفتوحة)."""
    with LOCK:
        d = _load()
        if d["sessions"]:
            d["sessions"] = {}
            _save(d)


def list_users():
    d = _load()
    return [_pub(x) for x in d["users"]]


def _admins(d, skip=None):
    return [x for x in d["users"] if x.get("role") == "admin" and not x.get("disabled") and x.get("u") != skip]


def users_action(d0):
    """add / pw / role / disabled / delete — كلها بتحتاج مدير، والتحقق هنا كمان مش في الواجهة بس."""
    act = (d0.get("action") or "").strip()
    with LOCK:
        d = _load()
        u = (d0.get("u") or "").strip().lower()
        if act == "add":
            if not u or not all(c.isalnum() or c in "._-" for c in u):
                raise ValueError("اسم المستخدم لازم حروف إنجليزي أو أرقام (من غير مسافات)")
            if _find(d, u):
                raise ValueError("اسم المستخدم ده موجود")
            pw = (d0.get("pw") or "").strip()
            if len(pw) < 4:
                raise ValueError("كلمة المرور قصيرة: 4 حروف أو أرقام على الأقل")
            salt = secrets.token_hex(16)
            role = "admin" if d0.get("role") == "admin" else "user"
            d["users"].append({"u": u, "name": (d0.get("name") or "").strip() or u, "role": role, "salt": salt,
                               "hash": _hash(pw, salt), "iter": ITERS, "disabled": False, "created": _now()})
            _save(d)
            return "تم إضافة المستخدم %s (%s)" % (u, ROLES[role])
        x = _find(d, u)
        if x is None:
            raise ValueError("المستخدم غير موجود")
        if act == "pw":
            pw = (d0.get("pw") or "").strip()
            if len(pw) < 4:
                raise ValueError("كلمة المرور قصيرة: 4 حروف أو أرقام على الأقل")
            x["salt"] = secrets.token_hex(16)
            x["hash"] = _hash(pw, x["salt"], ITERS)
            x["iter"] = ITERS
            for k in [k for k, v in d["sessions"].items() if v.get("u") == x["u"]]:
                d["sessions"].pop(k, None)
            _save(d)
            return "تم تغيير كلمة مرور %s" % u
        if act == "role":
            role = "admin" if d0.get("role") == "admin" else "user"
            if role != "admin" and not _admins(d, skip=x["u"]):
                raise ValueError("مينفعش، ده آخر مدير شغال في البرنامج")
            x["role"] = role
            _save(d)
            return "صلاحية %s بقت %s" % (u, ROLES[role])
        if act == "disabled":
            dis = bool(d0.get("disabled"))
            if dis and not _admins(d, skip=x["u"]):
                raise ValueError("مينفعش توقف آخر مدير شغال في البرنامج")
            x["disabled"] = dis
            if dis:
                for k in [k for k, v in d["sessions"].items() if v.get("u") == x["u"]]:
                    d["sessions"].pop(k, None)
            _save(d)
            return "المستخدم %s %s" % (u, "اتوقف" if dis else "اتشغّل")
        if act == "delete":
            if x["u"] == "admin":
                raise ValueError("حساب admin الأساسي مينفعش يتمسح")
            if x.get("role") == "admin" and not _admins(d, skip=x["u"]):
                raise ValueError("مينفعش تمسح آخر مدير شغال في البرنامج")
            d["users"] = [y for y in d["users"] if y["u"] != x["u"]]
            for k in [k for k, v in d["sessions"].items() if v.get("u") == x["u"]]:
                d["sessions"].pop(k, None)
            _save(d)
            return "تم حذف المستخدم %s" % u
        raise ValueError("عملية غير معروفة")


def list_audit(n=300):
    return _load()["audit"][:n]
