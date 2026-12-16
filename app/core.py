# -*- coding: utf-8 -*-
"""منطق البرنامج: قاعدة البيانات، سحب البصمات من أجهزة ZK، الإدارات والورديات، حساب الحضور، التقارير، الإكسل."""
import os, sys, io, csv, json, shutil, sqlite3, random, socket, struct, subprocess, threading, datetime as dt, calendar

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
BACKUPS = os.path.join(DATA, "backups")
os.makedirs(BACKUPS, exist_ok=True)
MODE_FILE = os.path.join(DATA, "mode.txt")
MACHINE_SEED = os.path.join(DATA, "machines-seed.json")
LOCK = threading.RLock()
ORG = "المؤسسة"
OWNER = ""
# اسم البرنامج - بيتغير من هنا بس (بيظهر في العنوان والشاشة والاختصار والسجل)
APP_NAME = "برنامج الحضور والانصراف"
# رقم النسخة - بيظهر في العنوان وفي شاشة الدخول عشان تعرف بالظبط انت شغال على أنهي نسخة ومن أنهي مجلد
APP_VERSION = "7.0.5"
SRC_UNKNOWN = "غير معروف (استيراد ملف)"
SRC_VIRDI = "Virdi"
SRC_FILE = "ملف مستورد"
SRC_MANUAL = "إدخال يدوي"

# عطلات مصر 2026 - قابلة للتعديل من الشاشة. اللي مكتوب عليه (تقديري) بيتبع الإعلان الرسمي، أكّده أو غيّره.
HOLIDAY_SEED = [
    ("2026-01-07", "عيد الميلاد المجيد", 1),
    ("2026-01-25", "عيد الشرطة وثورة 25 يناير", 1),
    ("2026-03-20", "عيد الفطر (تقديري - بيتأكد بالإعلان الرسمي)", 0),
    ("2026-04-13", "شم النسيم (بيتبع عيد القيامة)", 0),
    ("2026-04-25", "عيد تحرير سيناء", 1),
    ("2026-05-01", "عيد العمال", 1),
    ("2026-05-27", "عيد الأضحى (تقديري - بيتأكد بالإعلان الرسمي)", 0),
    ("2026-06-16", "رأس السنة الهجرية (تقديري - بيتأكد بالإعلان الرسمي)", 0),
    ("2026-06-30", "ثورة 30 يونيو", 1),
    ("2026-07-23", "عيد ثورة 23 يوليو", 1),
    ("2026-08-25", "المولد النبوي (تقديري - بيتأكد بالإعلان الرسمي)", 0),
    ("2026-10-06", "عيد القوات المسلحة", 1),
    ("2026-12-25", "عيد الميلاد المجيد", 1),
]
LEAVE_KINDS = ["سنوي", "مرضي", "عارضة", "بدون أجر"]

# نوع التحقق: اللي بنعرضه في الشاشة والتقارير
VERIFY_KINDS = ["إصبع", "وجه", "كارت", "باسورد", "غير معروف"]
VERIFY_UNKNOWN = "غير معروف"
# أكواد ماكينات ZK (بروتوكول ZK / ATTLOG). الكود اللي مش في الجدول بيتسجل "غير معروف" والكود الخام بيتحفظ في vcode.
# 0 = باسورد، 1 = إصبع، 2 = كارت، 15 = وجه. الأكواد المركبة (3-6 و8-14 و25) مش معروضة هنا لحد ما نتأكد منها على ماكينته.
VERIFY_CODES = {0: "باسورد", 1: "إصبع", 2: "كارت", 15: "وجه"}
MARK_METHODS = ["إصبع", "وجه", "كارت"]

DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]  # weekday(): Mon=0
MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

DEFAULT_SETTINGS = {"shift_start": "08:00", "shift_end": "16:00", "grace": "15", "early_grace": "0", "weekend": "4,5",
                    "min_gap": "5", "ot_enabled": "0", "ot_after": "30", "single_absent": "0", "min_work": "0",
                    # قواعد الخصم والإضافي - كلها صفر/مقفولة لحد ما المستخدم يكتب أرقامه بنفسه
                    "ded_late_mode": "none", "ded_late_grace": "0", "ded_late_per_min": "0", "ded_late_per_occ": "0",
                    "ded_early_mode": "none", "ded_early_per_min": "0", "ded_early_per_occ": "0",
                    "ded_absent_days": "0", "ded_day_minutes": "480",
                    "ot_mult": "1", "ot_weekend": "0", "ot_weekend_mult": "2", "ot_holiday": "0", "ot_holiday_mult": "2",
                    # أرصدة الإجازات (7.0): الافتراضي 21 يوم في السنة، استحقاق شهري، ومفيش ترحيل لحد ما يحدد سقف
                    "leave_default_days": "21", "leave_accrual": "monthly", "leave_carry_cap": "0"}

# أسماء ماكينات تجريبية للوضع التجريبي بس
PHOTO_DEVICES = [("ماكينة المدخل", "10.0.0.11"), ("ماكينة الدور الأول", "10.0.0.12"), ("ماكينة المخزن", "10.0.0.13"),
                 ("ماكينة الاستقبال", "10.0.0.14"), ("ماكينة الورشة", "10.0.0.15")]


def verify_label(code):
    """كود نوع التحقق من الماكينة -> الاسم اللي بنعرضه. أي كود مش معروف = غير معروف (من غير تخمين)."""
    try:
        return VERIFY_CODES.get(int(code))
    except Exception:
        return None


def verify_of(v):
    v = str(v or "").strip()
    return v if v in VERIFY_KINDS else VERIFY_UNKNOWN


def is_demo():
    """الوضع التجريبي للمطور بس (متغير ATT_DEMO=1). المستخدم العادي مبيشوفهوش أبدًا."""
    return os.environ.get("ATT_DEMO") == "1"


def set_demo(flag):
    """متغير بيئة للمطور بس - مفيش ملف وضع للبرنامج."""
    if flag:
        os.environ["ATT_DEMO"] = "1"
    else:
        os.environ.pop("ATT_DEMO", None)


def db_path():
    return os.path.join(DATA, "demo.db" if is_demo() else "attendance.db")


def _cols(c, t):
    return [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)]


def _addcol(c, t, col, decl):
    if col not in _cols(c, t):
        c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (t, col, decl))


def conn():
    first = not os.path.exists(db_path())
    c = sqlite3.connect(db_path(), timeout=30)
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS devices(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, ip TEXT, port INTEGER DEFAULT 4370,
        password INTEGER DEFAULT 0, last_pull TEXT, last_status TEXT);
    CREATE TABLE IF NOT EXISTS employees(user_id TEXT PRIMARY KEY, name TEXT, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS punches(user_id TEXT, ts TEXT, device_id INTEGER, UNIQUE(user_id, ts, device_id));
    CREATE INDEX IF NOT EXISTS ix_p ON punches(ts);
    CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS departments(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS time_defs(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, start TEXT, end TEXT, break_min INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS shifts(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, timedef_id INTEGER, days TEXT);
    CREATE TABLE IF NOT EXISTS punch_log(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, who TEXT, action TEXT, pid INTEGER,
        user_id TEXT, emp TEXT, day TEXT, old_ts TEXT, new_ts TEXT, old_src TEXT, new_src TEXT);
    CREATE TABLE IF NOT EXISTS holidays(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, name TEXT, recurring INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS leaves(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, kind TEXT, d1 TEXT, d2 TEXT, note TEXT, created TEXT);
    """)
    for col, decl in (("dept_id", "INTEGER"), ("shift_id", "INTEGER"), ("card", "TEXT"), ("leave_days", "REAL")):
        _addcol(c, "employees", col, decl)
    _addcol(c, "punches", "io", "TEXT")
    _addcol(c, "punches", "verify", "TEXT")      # نوع التحقق: إصبع / وجه / كارت / باسورد (فاضي = غير معروف)
    _addcol(c, "punches", "vcode", "INTEGER")    # كود الماكينة الخام زي ما جه منها
    _addcol(c, "punches", "source", "TEXT")
    if "pid" not in _cols(c, "punches"):
        # رقم ثابت لكل بصمة عشان تعديل البصمة يفضل متتبَّع حتى لو الوقت اتغيّر
        c.execute("ALTER TABLE punches ADD COLUMN pid INTEGER")
        c.execute("UPDATE punches SET pid=rowid")
    c.execute("CREATE INDEX IF NOT EXISTS ix_pid ON punches(pid)")
    _addcol(c, "punch_log", "old_v", "TEXT")
    _addcol(c, "punch_log", "new_v", "TEXT")
    c.execute("CREATE TABLE IF NOT EXISTS missions(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, d TEXT, whole INTEGER DEFAULT 1, from_hm TEXT, to_hm TEXT, note TEXT, created TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_mis ON missions(d)")
    c.execute("CREATE TABLE IF NOT EXISTS perms(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, d TEXT, from_hm TEXT, to_hm TEXT, note TEXT, created TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_perm ON perms(d)")
    c.execute("CREATE TABLE IF NOT EXISTS rosters(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, start_date TEXT, cycle TEXT, note TEXT, created TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS roster_assign(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, d1 TEXT, d2 TEXT, shift_id INTEGER, roster_id INTEGER, note TEXT, created TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS sys_log(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, msg TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_syslog ON sys_log(id)")
    c.execute("CREATE TABLE IF NOT EXISTS emp_marks(user_id TEXT, method TEXT, ok INTEGER DEFAULT 0, updated TEXT, who TEXT, PRIMARY KEY(user_id, method))")
    c.execute("CREATE TABLE IF NOT EXISTS device_users(device_id INTEGER, user_id TEXT, name TEXT, card TEXT, seen_at TEXT, PRIMARY KEY(device_id, user_id))")
    for col, decl in (("kind", "TEXT DEFAULT 'zk'"), ("note", "TEXT"), ("model", "TEXT"), ("serial", "TEXT"), ("firmware", "TEXT"),
                      ("users_count", "TEXT"), ("records_count", "TEXT"), ("info_at", "TEXT")):
        _addcol(c, "devices", col, decl)
    if not c.execute("SELECT 1 FROM settings WHERE k='hol_v42'").fetchone():
        if not c.execute("SELECT 1 FROM holidays").fetchone():
            for dd, nn, rc in HOLIDAY_SEED:
                c.execute("INSERT INTO holidays(date,name,recurring) VALUES(?,?,?)", (dd, nn, rc))
        c.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('hol_v42','1')")
    if not c.execute("SELECT 1 FROM settings WHERE k='src_v36'").fetchone():
        c.execute("UPDATE punches SET source=(SELECT d.name FROM devices d WHERE d.id=punches.device_id) "
                  "WHERE source IS NULL AND device_id IS NOT NULL AND device_id>0")
        c.execute("UPDATE punches SET source=? WHERE source IS NULL", (SRC_UNKNOWN,))
        c.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('src_v36','1')")
    # مفيش ماكينات بتتضاف لوحدها: البرنامج بيبدأ بقاعدة فاضية تمامًا (ولا موظف ولا بصمة ولا ماكينة).
    # أسماء ماكينات تجريبية محفوظة في PHOTO_DEVICES للمطور بس.
    c.commit()
    return c


def seed_machines():
    """بيدخل ماكينات جاهزة من ملف app\\data\\machines-seed.json - مرة واحدة بس، ولو مفيش أي ماكينة في البرنامج.
    مابيمسحش ومابيغيّرش أي ماكينة أو أي بيانات تانية موجودة. الملف بيتغيّر اسمه بعد أول تشغيل فمابيتكررش."""
    try:
        if not os.path.exists(MACHINE_SEED):
            return 0
        with open(MACHINE_SEED, encoding="utf-8") as f:
            spec = json.load(f)
        mach = spec.get("machines") if isinstance(spec, dict) else None
        if not isinstance(mach, list):
            mach = []
    except Exception:
        return 0
    added = 0
    c = None
    try:
        c = conn()
        have = c.execute("SELECT count(*) FROM devices").fetchone()[0]
        if not have:
            for m in mach:
                ip = str((m or {}).get("ip") or "").strip()
                if not ip:
                    continue
                try:
                    port = int(m.get("port") or 4370)
                    pw = int(m.get("password") or 0)
                except Exception:
                    port, pw = 4370, 0
                name = str(m.get("name") or "").strip() or ("ماكينة " + ip)
                kind = "virdi" if str(m.get("kind") or "") == "virdi" else "zk"
                c.execute("INSERT INTO devices(name,ip,port,password,note,kind) VALUES(?,?,?,?,?,?)",
                          (name, ip, port, pw, "", kind))
                added += 1
            c.commit()
    except Exception:
        added = 0
    finally:
        try:
            if c: c.close()
        except Exception:
            pass
    try:
        os.replace(MACHINE_SEED, MACHINE_SEED + ".done")
    except Exception:
        pass
    if added:
        _log("[SEED] اتضافت %d ماكينة جاهزة من ملف الماكينات (مرة واحدة)" % added)
    else:
        _log("[SEED] ملف الماكينات موجود بس فيه ماكينات مسجلة بالفعل - مالمسناش حاجة")
    return added


def rows(sql, args=()):
    c = conn()
    r = [dict(x) for x in c.execute(sql, args)]
    c.close()
    return r


def run(sql, args=()):
    c = conn()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("الاسم ده موجود قبل كده")
    finally:
        c.close()


def _next_pid(c):
    return c.execute("SELECT IFNULL(MAX(pid),0)+1 FROM punches").fetchone()[0]


def _ins_punch(c, user_id, ts, device_id, io=None, source=None, verify=None, vcode=None):
    """إضافة بصمة برقم ثابت (pid). بترجع (عدد الصفوف المضافة، الرقم)."""
    pid = _next_pid(c)
    n = c.execute("INSERT OR IGNORE INTO punches(user_id,ts,device_id,io,source,verify,vcode,pid) VALUES(?,?,?,?,?,?,?,?)",
                  (user_id, ts, device_id, io, source, verify or None, vcode, pid)).rowcount
    return n, pid


def lan_on():
    return _get_kv("lan_on", "0") == "1"


def set_lan_on(on):
    _set_kv("lan_on", "1" if on else "0")


def get_settings():
    s = dict(DEFAULT_SETTINGS)
    for r in rows("SELECT k,v FROM settings"):
        s[r["k"]] = r["v"]
    return s


def _check_time(t, what):
    try:
        h, m = t.split(":"); assert 0 <= int(h) < 24 and 0 <= int(m) < 60
    except Exception:
        raise ValueError("%s لازم يكون بصيغة 08:00" % what)


def save_settings(d):
    for k in ("shift_start", "shift_end"):
        if k in d: _check_time(d[k], "الوقت")
    for k in ("grace", "early_grace", "min_gap", "ot_after", "min_work"):
        if k in d:
            try: assert int(d[k]) >= 0
            except Exception: raise ValueError("القيمة لازم تكون رقم صحيح (0 أو أكتر)")
    c = conn()
    for k in DEFAULT_SETTINGS:
        if k in d:
            c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, str(d[k])))
    c.commit(); c.close()


DED_MODES = ("none", "minute", "occurrence")


def rules(s=None):
    """قواعد الخصم والإضافي زي ما المستخدم كتبها. أي قاعدة مش مظبوطة = صفر (مفيش خصم ولا إضافي)."""
    s = s or get_settings()

    def n(k, d=0.0):
        try:
            v = float(str(s.get(k, "") or 0).replace(",", "."))
            return v if v >= 0 else d
        except Exception:
            return d

    r = {"late_mode": s.get("ded_late_mode") if s.get("ded_late_mode") in DED_MODES else "none",
         "late_grace": n("ded_late_grace"), "late_min": n("ded_late_per_min"), "late_occ": n("ded_late_per_occ"),
         "early_mode": s.get("ded_early_mode") if s.get("ded_early_mode") in DED_MODES else "none",
         "early_min": n("ded_early_per_min"), "early_occ": n("ded_early_per_occ"),
         "absent_days": n("ded_absent_days"), "day_minutes": n("ded_day_minutes") or 480.0,
         "ot_mult": n("ot_mult", 1.0) or 1.0, "ot_weekend": str(s.get("ot_weekend")) == "1", "ot_weekend_mult": n("ot_weekend_mult", 2.0),
         "ot_holiday": str(s.get("ot_holiday")) == "1", "ot_holiday_mult": n("ot_holiday_mult", 2.0)}
    r["ded_active"] = bool((r["late_mode"] == "minute" and r["late_min"]) or (r["late_mode"] == "occurrence" and r["late_occ"])
                           or (r["early_mode"] == "minute" and r["early_min"]) or (r["early_mode"] == "occurrence" and r["early_occ"])
                           or r["absent_days"])
    r["ot_active"] = bool(r["ot_mult"] != 1.0 or r["ot_weekend"] or r["ot_holiday"])
    r["active"] = r["ded_active"] or r["ot_active"]
    return r


def save_rules(d):
    """حفظ قواعد الخصم والإضافي (أرقام بس، مفيش سالب)."""
    for k in ("ded_late_grace", "ded_late_per_min", "ded_late_per_occ", "ded_early_per_min", "ded_early_per_occ",
              "ded_absent_days", "ded_day_minutes", "ot_mult", "ot_weekend_mult", "ot_holiday_mult", "ot_after"):
        if k in d:
            try:
                assert float(str(d[k] if d[k] not in (None, "") else 0).replace(",", ".")) >= 0
            except Exception:
                raise ValueError("القيمة في (%s) لازم تكون رقم 0 أو أكتر" % k)
    for k in ("ded_late_mode", "ded_early_mode"):
        if k in d and d[k] not in DED_MODES:
            raise ValueError("اختيار غير معروف في طريقة الخصم")
    if "ded_day_minutes" in d and float(str(d["ded_day_minutes"] or 0)) < 1:
        raise ValueError("دقايق يوم العمل لازم تكون 1 أو أكتر (الافتراضي 480 = 8 ساعات)")
    save_settings(d)
    r = rules()
    if not r["active"]:
        msg = "تم الحفظ. كل القواعد صفر، يعني مفيش خصم ولا إضافي بيتحسب."
    else:
        msg = "تم الحفظ. القواعد بقت شغالة على التقارير والتصدير فورًا."
    return {"ok": True, "message": msg, "rules": r}


# ---------------- الإدارات / المواعيد / الورديات / الموظفين ----------------
def list_holidays():
    return rows("SELECT id, date, name, recurring FROM holidays ORDER BY date")


def save_holiday(d):
    dd = str(d.get("date") or "").strip()
    try: dt.date.fromisoformat(dd)
    except Exception: raise ValueError("اختار تاريخ العطلة")
    nm = str(d.get("name") or "").strip()
    if not nm: raise ValueError("اكتب اسم العطلة")
    rc = 1 if d.get("recurring") in (1, True, "1", "on") else 0
    c = conn()
    if d.get("id"):
        c.execute("UPDATE holidays SET date=?,name=?,recurring=? WHERE id=?", (dd, nm, rc, int(d["id"])))
    else:
        c.execute("INSERT INTO holidays(date,name,recurring) VALUES(?,?,?)", (dd, nm, rc))
    c.commit(); c.close()
    return "تم حفظ العطلة: %s - %s" % (dd, nm)


def delete_holiday(i):
    run("DELETE FROM holidays WHERE id=?", (int(i),))


def holiday_map(d1, d2):
    """{تاريخ: اسم العطلة} للفترة، والمتكرر سنويًا بيتكرر بنفس اليوم والشهر."""
    out = {}
    for h in rows("SELECT date, name, recurring FROM holidays"):
        try: hd = dt.date.fromisoformat(str(h["date"])[:10])
        except Exception: continue
        if h["recurring"]:
            for y in range(d1.year, d2.year + 1):
                try: x = dt.date(y, hd.month, hd.day)
                except ValueError: continue
                if d1 <= x <= d2: out[x] = h["name"]
        elif d1 <= hd <= d2:
            out[hd] = h["name"]
    return out


def list_leaves(year=None):
    q = ("SELECT l.id, l.user_id, COALESCE(e.name,'') AS name, COALESCE(dp.name,'-') AS dept, l.kind, l.d1, l.d2, l.note "
         "FROM leaves l LEFT JOIN employees e ON e.user_id=l.user_id LEFT JOIN departments dp ON dp.id=e.dept_id ")
    a = []
    if year:
        q += "WHERE substr(l.d1,1,4)=? OR substr(l.d2,1,4)=? "
        a = [str(year), str(year)]
    return rows(q + "ORDER BY l.d1 DESC, l.id DESC", a)


def save_leave(d):
    uid = str(d.get("user_id") or "").strip()
    if not uid: raise ValueError("اختار الموظف")
    kind = str(d.get("kind") or "").strip()
    if kind not in LEAVE_KINDS: raise ValueError("اختار نوع الإجازة")
    try:
        a = dt.date.fromisoformat(str(d.get("d1") or "").strip()); b = dt.date.fromisoformat(str(d.get("d2") or "").strip())
    except Exception:
        raise ValueError("اكتب تاريخ البداية والنهاية")
    if b < a: raise ValueError("تاريخ النهاية قبل البداية")
    if (b - a).days > 400: raise ValueError("مدة الإجازة طويلة جدا، راجع التواريخ")
    c = conn()
    if not c.execute("SELECT 1 FROM employees WHERE user_id=?", (uid,)).fetchone():
        c.close(); raise ValueError("الموظف رقم %s مش موجود. ضيفه الأول من (الموظفين)." % uid)
    vals = (uid, kind, a.isoformat(), b.isoformat(), str(d.get("note") or "").strip())
    if d.get("id"):
        c.execute("UPDATE leaves SET user_id=?,kind=?,d1=?,d2=?,note=? WHERE id=?", vals + (int(d["id"]),))
    else:
        c.execute("INSERT INTO leaves(user_id,kind,d1,d2,note,created) VALUES(?,?,?,?,?,?)",
                  vals + (dt.datetime.now().strftime("%Y-%m-%d %H:%M"),))
    c.commit(); c.close()
    return "تم حفظ إجازة %s من %s إلى %s" % (kind, a.isoformat(), b.isoformat())


def delete_leave(i):
    run("DELETE FROM leaves WHERE id=?", (int(i),))


def leave_map(d1, d2):
    """{(رقم الموظف, التاريخ): نوع الإجازة} للفترة."""
    out = {}
    for r in rows("SELECT user_id, kind, d1, d2 FROM leaves"):
        try:
            a = dt.date.fromisoformat(str(r["d1"])[:10]); b = dt.date.fromisoformat(str(r["d2"])[:10])
        except Exception: continue
        x = max(a, d1); y = min(b, d2)
        while x <= y:
            out[(r["user_id"], x)] = r["kind"]
            x += dt.timedelta(days=1)
    return out


def list_departments():
    return rows("SELECT d.id, d.name, (SELECT count(*) FROM employees e WHERE e.dept_id=d.id) AS employees FROM departments d ORDER BY d.name")


def save_department(d):
    name = (d.get("name") or "").strip()
    if not name: raise ValueError("اكتب اسم الإدارة")
    if d.get("id"): run("UPDATE departments SET name=? WHERE id=?", (name, int(d["id"])))
    else: run("INSERT INTO departments(name) VALUES(?)", (name,))


def delete_department(i):
    run("UPDATE employees SET dept_id=NULL WHERE dept_id=?", (int(i),)); run("DELETE FROM departments WHERE id=?", (int(i),))


def list_timedefs():
    return rows("SELECT * FROM time_defs ORDER BY start, name")


def save_timedef(d):
    name = (d.get("name") or "").strip()
    if not name: raise ValueError("اكتب اسم الموعد")
    _check_time(d.get("start", ""), "وقت البداية"); _check_time(d.get("end", ""), "وقت النهاية")
    if d["end"] == d["start"]: raise ValueError("وقت النهاية لازم يختلف عن وقت البداية (لو النهاية أصغر من البداية يبقى الدوام بيعدي نص الليل)")
    try: br = int(d.get("break_min") or 0); assert br >= 0
    except Exception: raise ValueError("مدة الراحة لازم تكون رقم بالدقائق")
    _ss, _se = _hm(d["start"]), _hm(d["end"])
    _len = (_se - _ss) if _se > _ss else (_se + 1440 - _ss)
    if not d.get("confirm"):
        if _len > 16 * 60:
            raise ValueError("WARN::الموعد ده طوله %d ساعة و%d دقيقة، وده أطول من 16 ساعة. متأكد إن ده صح؟" % (_len // 60, _len % 60))
        if _len < 2 * 60:
            raise ValueError("WARN::الموعد ده طوله %d دقيقة بس، وده أقل من ساعتين. متأكد إن ده صح؟" % _len)
    if d.get("id"): run("UPDATE time_defs SET name=?,start=?,end=?,break_min=? WHERE id=?", (name, d["start"], d["end"], br, int(d["id"])))
    else: run("INSERT INTO time_defs(name,start,end,break_min) VALUES(?,?,?,?)", (name, d["start"], d["end"], br))


def delete_timedef(i):
    n = rows("SELECT count(*) n FROM shifts WHERE timedef_id=?", (int(i),))[0]["n"]
    if n: raise ValueError("الموعد ده مستخدم في %d وردية. غيّر الورديات الأول." % n)
    run("DELETE FROM time_defs WHERE id=?", (int(i),))


def list_shifts():
    return rows("SELECT s.*, t.name AS td_name, t.start, t.end, t.break_min, (SELECT count(*) FROM employees e WHERE e.shift_id=s.id) AS employees "
                "FROM shifts s LEFT JOIN time_defs t ON t.id=s.timedef_id ORDER BY s.name")


def save_shift(d):
    name = (d.get("name") or "").strip()
    if not name: raise ValueError("اكتب اسم الوردية")
    if not d.get("timedef_id"): raise ValueError("اختار الموعد (تعريف المواعيد)")
    days = ",".join(str(int(x)) for x in sorted(set(d.get("days") or [])))
    if not days: raise ValueError("اختار يوم عمل واحد على الأقل")
    if d.get("id"): run("UPDATE shifts SET name=?,timedef_id=?,days=? WHERE id=?", (name, int(d["timedef_id"]), days, int(d["id"])))
    else: run("INSERT INTO shifts(name,timedef_id,days) VALUES(?,?,?)", (name, int(d["timedef_id"]), days))


def delete_shift(i):
    run("UPDATE employees SET shift_id=NULL WHERE shift_id=?", (int(i),)); run("DELETE FROM shifts WHERE id=?", (int(i),))


def list_employees():
    return rows("SELECT e.user_id, e.name, e.active, e.card, e.dept_id, e.shift_id, d.name AS dept, s.name AS shift, "
                "(SELECT count(*) FROM punches p WHERE p.user_id=e.user_id) AS punches "
                "FROM employees e LEFT JOIN departments d ON d.id=e.dept_id LEFT JOIN shifts s ON s.id=e.shift_id "
                "ORDER BY CAST(e.user_id AS INTEGER), e.user_id")


def _nz(v):
    return int(v) if v not in (None, "", "0", 0) else None


def save_employee(d):
    uid = str(d.get("user_id") or "").strip()
    name = (d.get("name") or "").strip()
    if not uid: raise ValueError("اكتب رقم الموظف (نفس الرقم المسجل على الماكينة)")
    if not name: raise ValueError("اكتب اسم الموظف")
    c = conn()
    exists = c.execute("SELECT 1 FROM employees WHERE user_id=?", (uid,)).fetchone()
    if d.get("new") and exists:
        c.close(); raise ValueError("رقم الموظف ده موجود بالفعل")
    vals = (name, _nz(d.get("dept_id")), _nz(d.get("shift_id")), (d.get("card") or "").strip(), 1 if d.get("active", 1) in (1, True, "1") else 0)
    if exists: c.execute("UPDATE employees SET name=?,dept_id=?,shift_id=?,card=?,active=? WHERE user_id=?", vals + (uid,))
    else: c.execute("INSERT INTO employees(name,dept_id,shift_id,card,active,user_id) VALUES(?,?,?,?,?,?)", vals + (uid,))
    c.commit(); c.close()


def delete_employee(uid):
    n = rows("SELECT count(*) n FROM punches WHERE user_id=?", (str(uid),))[0]["n"]
    if n: raise ValueError("للموظف ده %d حركة مسجلة. بدل الحذف خليه غير نشط عشان يختفي من التقارير." % n)
    run("DELETE FROM employees WHERE user_id=?", (str(uid),))


def assign_shift(d):
    sid = _nz(d.get("shift_id"))
    if d.get("dept_id") not in (None, ""):
        did = d["dept_id"]
        if did == "none": n = run("UPDATE employees SET shift_id=? WHERE dept_id IS NULL", (sid,))
        else: run("UPDATE employees SET shift_id=? WHERE dept_id=?", (sid, int(did)))
        return rows("SELECT count(*) n FROM employees WHERE " + ("dept_id IS NULL" if did == "none" else "dept_id=%d" % int(did)))[0]["n"]
    ids = [str(x) for x in d.get("user_ids") or []]
    c = conn()
    for u in ids: c.execute("UPDATE employees SET shift_id=? WHERE user_id=?", (sid, u))
    c.commit(); c.close()
    return len(ids)


# ---------------- الماكينات ----------------
def list_devices():
    return rows("SELECT d.*, (SELECT count(*) FROM punches p WHERE p.device_id=d.id) AS punches FROM devices d ORDER BY d.id")


def list_sources():
    """كل مصدر اتسحبت منه حركات: كل ماكينة باسمها، Virdi، ملفات مستوردة، وغير معروف."""
    c = conn()
    cnt = {}
    for r in c.execute("SELECT COALESCE(source,?) s, count(*) n, min(ts) f, max(ts) l FROM punches GROUP BY COALESCE(source,?)", (SRC_UNKNOWN, SRC_UNKNOWN)):
        cnt[r["s"]] = {"n": r["n"], "from": (r["f"] or "")[:10], "to": (r["l"] or "")[:10]}
    out, seen = [], set()
    for d in c.execute("SELECT id, name, kind FROM devices ORDER BY id"):
        k = d["name"]; seen.add(k)
        x = cnt.get(k, {"n": 0, "from": "", "to": ""})
        out.append({"source": k, "device_id": d["id"], "kind": d["kind"] or "zk", "n": x["n"], "from": x["from"], "to": x["to"]})
    for k, x in sorted(cnt.items(), key=lambda y: -y[1]["n"]):
        if k in seen: continue
        kind = "virdi" if k == SRC_VIRDI else ("file" if k == SRC_FILE else "unknown")
        out.append({"source": k, "device_id": 0, "kind": kind, "n": x["n"], "from": x["from"], "to": x["to"]})
    c.close()
    return out


def save_device(d):
    ip = (d.get("ip") or "").strip()
    try:
        socket.inet_aton(ip)
        assert ip.count(".") == 3
    except Exception:
        raise ValueError("عنوان IP غير صحيح، مثال: 10.0.0.11")
    try:
        port = int(d.get("port") or 4370)
        pw = int(d.get("password") or 0)
    except ValueError:
        raise ValueError("المنفذ وكلمة السر لازم يكونوا أرقام")
    name = (d.get("name") or "").strip() or ("ماكينة " + ip)
    note = (d.get("note") or "").strip()
    kind = "virdi" if d.get("kind") == "virdi" else "zk"
    c = conn()
    if d.get("id"):
        c.execute("UPDATE devices SET name=?,ip=?,port=?,password=?,note=?,kind=? WHERE id=?", (name, ip, port, pw, note, kind, int(d["id"])))
    else:
        c.execute("INSERT INTO devices(name,ip,port,password,note,kind) VALUES(?,?,?,?,?,?)", (name, ip, port, pw, note, kind))
    c.commit(); c.close()


def delete_device(i):
    run("DELETE FROM devices WHERE id=?", (int(i),))


def _tcp_check(ip, port, timeout=4):
    try:
        s = socket.create_connection((ip, port), timeout=timeout)
        s.close()
        return True, ""
    except socket.timeout:
        return False, ("مفيش رد من %s خلال %d ثواني. الجهاز مطفي أو مش على نفس الشبكة أو الـ IP غلط "
                       "أو جدار حماية بيمنع الاتصال." % (ip, timeout))
    except ConnectionRefusedError:
        return False, ("الجهاز موجود على الشبكة لكنه رفض الاتصال على المنفذ %d. غالبا ده جهاز مش بيستخدم "
                       "بروتوكول ZK (مثلا جهاز UNIS / Smart Access) أو المنفذ متغير." % port)
    except OSError as e:
        return False, "تعذر الوصول للعنوان %s (%s). راجع كابل الشبكة والـ IP وإن الكمبيوتر على نفس الشبكة." % (ip, e.strerror or e)


VIRDI_MSG = ("السحب المباشر من ماكينات Virdi (مثل AC-7000) غير مدعوم في البرنامج ده. السبب: ماكينة Virdi هي اللي بتتصل بسيرفر "
             "(برنامج UNIS أو UCS SDK) على المنفذ 9870 بنظام خاص من الشركة، ومفيش بروتوكول معلن نقدر نعمله. "
             "الحل المتاح: صدّر ملف الحركات من برنامج UNIS (Log management ثم Save to File) أو من كارت الذاكرة SD في الماكينة، "
             "وبعدين استورده من صفحة (قاعدة البيانات > استيراد حركات الموظفين).")


def _ping(ip, timeout=2):
    import subprocess
    try:
        if os.name == "nt":
            cmd = ["ping", "-n", "1", "-w", str(timeout * 1000), ip]
            r = subprocess.run(cmd, capture_output=True, timeout=timeout + 3, creationflags=0x08000000)
        else:
            r = subprocess.run(["ping", "-c", "1", "-W", str(timeout), ip], capture_output=True, timeout=timeout + 3)
        return r.returncode == 0
    except Exception:
        return False


def virdi_test(d):
    ip = d["ip"].strip()
    up = _ping(ip)
    local = False
    try:
        socket.create_connection(("127.0.0.1", 9870), 1).close(); local = True
    except OSError:
        pass
    lines = ["البروتوكول اللي اتجرب: فحص الشبكة (ping) فقط. بروتوكول Virdi/UNIS (UCS على المنفذ 9870) غير متاح للسحب المباشر."]
    lines.append("الجهاز %s %s." % (ip, "رد على ping، يعني الشبكة والكابل سليمين" if up else
                                      "مردش على ping (ممكن الـ ping مقفول على الجهاز، ومش دليل إنه مفصول)"))
    lines.append("بورت 9870 على الكمبيوتر ده %s." % ("شغال، غالبا سيرفر UNIS شغال هنا وهو اللي بيستقبل بصمات الماكينة" if local else
                                                       "مش شغال، يعني مفيش سيرفر UNIS على الكمبيوتر ده"))
    lines.append(VIRDI_MSG)
    return {"ok": False, "warn": up, "step": "virdi_unsupported", "message": "\n".join(lines)}


def devices_status():
    """فحص سريع (اتصال TCP فقط) لكل ماكينة بالتوازي."""
    devs = list_devices()
    if is_demo():
        return [{"id": d["id"], "ok": True, "message": "متصل (تجريبي)", "last_pull": d.get("last_pull") or "",
                 "last_pull_at": d.get("last_pull_at") or ""} for d in devs]
    out = {}
    def w(d):
        if d.get("kind") == "virdi":
            up = _ping(d["ip"])
            out[d["id"]] = {"id": d["id"], "ok": up, "message": "رد على ping (Virdi: السحب عن طريق ملف)" if up else "مردش على ping",
                            "last_pull": d.get("last_pull") or "", "last_pull_at": d.get("last_pull_at") or ""}
            return
        ok, why = _tcp_check(d["ip"], d["port"], 2)
        out[d["id"]] = {"id": d["id"], "ok": ok, "message": "متصل" if ok else why,
                        "last_pull": d.get("last_pull") or "", "last_pull_at": d.get("last_pull_at") or ""}
    ts = [threading.Thread(target=w, args=(d,), daemon=True) for d in devs]
    [t.start() for t in ts]; [t.join(4) for t in ts]
    return [out.get(d["id"], {"id": d["id"], "ok": False, "message": "لم يتم الفحص"}) for d in devs]


def _run_with_timeout(fn, seconds):
    out = {}
    def w():
        try: out["v"] = fn()
        except BaseException as e: out["e"] = e
    t = threading.Thread(target=w, daemon=True); t.start(); t.join(seconds)
    if t.is_alive(): raise TimeoutError("الجهاز اتصل لكنه مردش في الوقت المناسب")
    if "e" in out: raise out["e"]
    return out["v"]


def _zk(ip, port, pw):
    from zk import ZK
    return ZK(ip, port=port, timeout=8, password=pw, force_udp=False, ommit_ping=True)


def _explain(e):
    m = str(e)
    if "nauthenticated" in m or "auth" in m.lower():
        return "الجهاز رفض كلمة السر (Comm Key). اكتب كلمة سر الاتصال الصح في خصائص الماكينة (الافتراضي 0)."
    if isinstance(e, TimeoutError) or "timed out" in m:
        return "الجهاز فتح الاتصال لكن مردش على أوامر ZK. غالبا موديل مش بيدعم بروتوكول ZK أو مشغول."
    return "الجهاز رد لكن مش بروتوكول ZK متوافق (%s). لو الجهاز مش ZKTeco، البرنامج مش هيقدر يسحب منه." % (m or type(e).__name__)


def test_device(d):
    if d.get("kind") == "virdi":
        return virdi_test(d)
    ip, port, pw = d["ip"].strip(), int(d.get("port") or 4370), int(d.get("password") or 0)
    ok, why = _tcp_check(ip, port)
    if not ok:
        return {"ok": False, "step": "network", "message": why}
    zk = _zk(ip, port, pw)
    try:
        c = _run_with_timeout(zk.connect, 20)
    except Exception as e:
        return {"ok": False, "step": "protocol", "message": _explain(e)}
    info = {}
    try:
        for k, f in (("serial", "get_serialnumber"), ("firmware", "get_firmware_version"), ("name", "get_device_name")):
            try: info[k] = str(getattr(c, f)())
            except Exception: info[k] = "-"
        try:
            c.read_sizes(); info["users"] = c.users; info["records"] = c.records
        except Exception:
            info["users"] = info["records"] = "?"
        try: info["time"] = str(c.get_time())
        except Exception: info["time"] = "-"
    finally:
        try: c.disconnect()
        except Exception: pass
    if d.get("id"):
        run("UPDATE devices SET model=?,serial=?,firmware=?,users_count=?,records_count=?,info_at=? WHERE id=?",
            (info["name"], info["serial"], info["firmware"], str(info["users"]), str(info["records"]),
             dt.datetime.now().strftime("%Y-%m-%d %H:%M"), int(d["id"])))
    msg = "اتصال ناجح. الموديل: %(name)s، السيريال: %(serial)s، الإصدار: %(firmware)s، عدد المستخدمين: %(users)s، عدد الحركات المسجلة: %(records)s، وقت الجهاز: %(time)s" % info
    return {"ok": True, "step": "ok", "message": msg, "info": info}


def pull_device(dev_id, users_only=False):
    c = conn()
    d = c.execute("SELECT * FROM devices WHERE id=?", (int(dev_id),)).fetchone()
    if not d:
        c.close(); return {"ok": False, "message": "الجهاز غير موجود"}
    if d["kind"] == "virdi":
        c.close(); return {"ok": False, "message": VIRDI_MSG}
    def finish(res):
        c.execute("UPDATE devices SET last_pull=?, last_status=? WHERE id=?",
                  (dt.datetime.now().strftime("%Y-%m-%d %H:%M"), res["message"][:300], d["id"]))
        c.commit(); c.close(); return res
    ok, why = _tcp_check(d["ip"], d["port"])
    if not ok:
        return finish({"ok": False, "message": why})
    zk = _zk(d["ip"], d["port"], d["password"])
    try:
        z = _run_with_timeout(zk.connect, 20)
    except Exception as e:
        return finish({"ok": False, "message": _explain(e)})
    att = []
    try:
        try: z.disable_device()
        except Exception: pass
        users = _run_with_timeout(z.get_users, 120)
        if not users_only:
            att = _run_with_timeout(z.get_attendance, 600)
        try: z.enable_device()
        except Exception: pass
    except Exception as e:
        try: z.disconnect()
        except Exception: pass
        return finish({"ok": False, "message": "فشل السحب في النص: " + _explain(e)})
    try: z.disconnect()
    except Exception: pass
    nu = 0
    for u in users:
        uid = str(u.user_id).strip()
        if not uid: continue
        card = str(getattr(u, "card", "") or "").strip()
        cur = c.execute("INSERT OR IGNORE INTO employees(user_id,name,card) VALUES(?,?,?)", (uid, u.name or uid, card if card != "0" else ""))
        if cur.rowcount: nu += 1
        else:
            if u.name: c.execute("UPDATE employees SET name=? WHERE user_id=? AND (name IS NULL OR name=user_id OR name='')", (u.name, uid))
            if card and card != "0": c.execute("UPDATE employees SET card=? WHERE user_id=? AND (card IS NULL OR card='')", (card, uid))
    if users_only:
        return finish({"ok": True, "message": "تم استيراد الموظفين: %d في الجهاز، %d جديد اتضاف." % (len(users), nu)})
    n0 = c.execute("SELECT count(*) FROM punches").fetchone()[0]
    codes = {}
    for a in att:
        code = getattr(a, "punch", None)
        v = verify_label(code)
        try: vc = int(code) if code is not None else None
        except Exception: vc = None
        if vc is not None: codes[vc] = codes.get(vc, 0) + 1
        _ins_punch(c, str(a.user_id).strip(), a.timestamp.strftime("%Y-%m-%d %H:%M:%S"), d["id"], None, d["name"], v, vc)
        c.execute("INSERT OR IGNORE INTO employees(user_id,name) VALUES(?,?)", (str(a.user_id).strip(), str(a.user_id).strip()))
    try: device_users_sync(d["id"], users, c)
    except Exception: pass
    n1 = c.execute("SELECT count(*) FROM punches").fetchone()[0]
    msg = "تم السحب: %d حركة في الجهاز، %d جديدة اتضافت، %d موظف جديد." % (len(att), n1 - n0, nu)
    if codes:
        known = {k: v for k, v in codes.items() if k in VERIFY_CODES}
        unk = {k: v for k, v in codes.items() if k not in VERIFY_CODES}
        if known:
            msg += " نوع التحقق: " + "، ".join("%s %d" % (VERIFY_CODES[k], v) for k, v in sorted(known.items())) + "."
        if unk:
            msg += " أكواد مش معروفة: " + "، ".join("%d (%d حركة)" % (k, v) for k, v in sorted(unk.items())) + " - اتسجلت (غير معروف)."
        if set(codes) <= {0, 1} and len(codes) > 1:
            msg += " تنبيه: الماكينة بعتت أكواد 0 و1 بس، لو الأرقام دي بتتكرر كأنها دخول/خروج يبقى الماكينة مش بتدعم إرسال نوع التحقق - راجع عمود نوع التحقق قبل ما تعتمد عليه."
    return finish({"ok": True, "message": msg, "verify_codes": codes})


# ---------------- تحميل الموظفين على ماكينة ZK ----------------
ZK_PUSH_MSG = "تحميل الموظفين على الماكينة بيشتغل مع ماكينات ZKTeco (بروتوكول ZK على المنفذ 4370). ماكينات Virdi بتتحمل من برنامج UNIS نفسه."
ZK_PUSH_NOTE = ("اللي بيتكتب على الماكينة: رقم الموظف والاسم ورقم الكارت بس. البصمة مستحيل تتحمل من أي برنامج - "
                "البصمة بتتسجل على الماكينة نفسها (زرار تسجيل البصمة على الجهاز).")


def _card_num(card):
    """كارت الموظف -> رقم الماكينة. بيرجع (الرقم, ملاحظة لو فيه مشكلة)."""
    t = str(card or "").strip()
    if not t or t in ("0", "0.0"):
        return 0, ""
    try:
        return int(t), ""
    except Exception:
        pass
    try:
        return int(t, 16), ""
    except Exception:
        return 0, "رقم الكارت مش رقم صالح، اتحمّل من غير كارت"


def _push_emps():
    return [dict(r) for r in rows("SELECT user_id, name, card FROM employees WHERE active=1 AND user_id IS NOT NULL AND user_id<>'' "
                                  "ORDER BY CAST(user_id AS INTEGER), user_id")]


def _dev_open(d):
    ok, why = _tcp_check(d["ip"], d["port"])
    if not ok:
        raise RuntimeError(why)
    zk = _zk(d["ip"], d["port"], d["password"])
    return _run_with_timeout(zk.connect, 20)


def _dev_users(z):
    out = {}
    for u in z.get_users():
        k = str(getattr(u, "user_id", "") or "").strip()
        if k:
            out[k] = u
    return out


def push_preview(dev_id):
    """قراءة بس: بتقول هنضيف كام ونحدّث كام. مبتكتبش أي حاجة على الماكينة."""
    c = conn()
    d = c.execute("SELECT * FROM devices WHERE id=?", (int(dev_id),)).fetchone()
    c.close()
    if not d:
        return {"ok": False, "message": "الماكينة غير موجودة"}
    if (d["kind"] or "zk") == "virdi":
        return {"ok": False, "message": ZK_PUSH_MSG}
    try:
        z = _dev_open(d)
    except Exception as e:
        return {"ok": False, "message": _explain(e)}
    try:
        du = _dev_users(z)
    except Exception as e:
        try: z.disconnect()
        except Exception: pass
        return {"ok": False, "message": "اتصلنا بالماكينة بس مقدرناش نقرأ الموظفين منها: " + _explain(e)}
    try: z.disconnect()
    except Exception: pass
    try: device_users_sync(d["id"], du.values())
    except Exception: pass
    plan = []
    for e in _push_emps():
        u = du.get(e["user_id"])
        mine, cnote = _card_num(e["card"])
        dev_card = int(getattr(u, "card", 0) or 0) if u else 0
        nm = (e["name"] or "").strip() or e["user_id"]
        skip = ""
        if not str(e["user_id"]).isdigit():
            skip = "رقم الموظف لازم يكون أرقام (الماكينة مبتقبلش حروف في رقم المستخدم)"
        if not u:
            act = "add"
        elif (getattr(u, "name", "") or "").strip() != nm or (mine and dev_card != mine):
            act = "update"
        else:
            act = "same"
        plan.append({"user_id": e["user_id"], "name": nm, "card": mine or dev_card, "uid": getattr(u, "uid", None),
                     "action": act, "dev_name": (getattr(u, "name", "") or ""), "card_note": cnote, "skip_reason": skip})
    cnt = {a: sum(1 for p in plan if p["action"] == a and not p["skip_reason"]) for a in ("add", "update", "same")}
    bad = sum(1 for p in plan if p["skip_reason"])
    next_uid = max([int(getattr(u, "uid", 0) or 0) for u in du.values()] + [0]) + 1
    return {"ok": True, "device": d["name"], "device_users": len(du), "ours": len(plan), "plan": plan, "counts": cnt,
            "invalid": bad, "next_uid": next_uid, "note": ZK_PUSH_NOTE,
            "message": "الماكينة %s فيها %d مستخدم. عندنا %d موظف نشط: هيتضاف %d، هيتحدّث %d، نفس البيانات %d%s." % (
                d["name"], len(du), len(plan), cnt["add"], cnt["update"], cnt["same"], ("، و%d رقمهم مش أرقام ومش هيتحمّل" % bad) if bad else "")}


def push_users(dev_id, mode="add", remove=None):
    """تحميل الموظفين على الماكينة. mode=add (الناقص بس) أو update (إضافة وتحديث الموجود). الحذف بس بأرقام محددة."""
    mode = "update" if str(mode) in ("update", "overwrite", "all", "1") else "add"
    pv = push_preview(dev_id)
    if not pv.get("ok"):
        return pv
    c = conn()
    d = c.execute("SELECT * FROM devices WHERE id=?", (int(dev_id),)).fetchone()
    c.close()
    plan = [p for p in pv["plan"] if not p["skip_reason"]]
    todo = [p for p in plan if p["action"] == "add" or (p["action"] == "update" and mode == "update")]
    skipped = [p for p in plan if p["action"] == "update" and mode == "add"]
    rem = [str(x).strip() for x in (remove or []) if str(x).strip()]
    if not todo and not rem:
        return {"ok": True, "counts": {"added": 0, "updated": 0, "skipped": len(skipped), "failed": 0, "removed": 0}, "results": [],
                "message": "مفيش حاجة محتاجة تتحمّل: كل الموظفين اللي عندنا موجودين على الماكينة بنفس البيانات."}
    try:
        z = _dev_open(d)
    except Exception as e:
        return {"ok": False, "message": _explain(e)}
    res, cnt = [], {"added": 0, "updated": 0, "skipped": len(skipped), "failed": 0, "removed": 0}
    for p in skipped:
        res.append({"user_id": p["user_id"], "name": p["name"], "action": "متخطي", "status": "skip",
                    "reply": "موجود على الماكينة ببيانات مختلفة، وانت اخترت إضافة الناقص بس"})
    uid = max(int(pv.get("next_uid") or 1), 1)
    stopped = ""
    try:
        try: z.disable_device()
        except Exception: pass
        # تسريع: pyzk بينده refresh_data (قراءة كل المستخدمين) بعد كل كتابة - بنوقفه خلال الدفعة
        real_refresh = getattr(z, "refresh_data", None)
        try: z.refresh_data = lambda *a, **k: None
        except Exception: pass
        try:
            for p in todo:
                use_uid = p["uid"] if p["action"] == "update" and p.get("uid") is not None else uid
                try:
                    z.set_user(uid=int(use_uid), name=p["name"][:24], privilege=0, password="", group_id="",
                               user_id=str(p["user_id"]), card=int(p.get("card") or 0))
                    if p["action"] == "update":
                        cnt["updated"] += 1; act = "متحدّث"
                    else:
                        cnt["added"] += 1; act = "اتضاف"
                        if use_uid == uid:
                            uid += 1
                    res.append({"user_id": p["user_id"], "name": p["name"], "action": act, "status": "ok",
                                "reply": ("تم" + (" - " + p["card_note"] if p["card_note"] else ""))})
                    try: _du_set(dev_id, p["user_id"], p["name"], p.get("card") or "")
                    except Exception: pass
                except Exception as e:
                    cnt["failed"] += 1
                    msg = str(e) or type(e).__name__
                    if "timeout" in msg.lower() or "timed out" in msg.lower() or "connection" in msg.lower():
                        stopped = "الاتصال بالماكينة اتقطع في النص"
                        res.append({"user_id": p["user_id"], "name": p["name"], "action": "فشل", "status": "fail", "reply": msg[:200]})
                        break
                    res.append({"user_id": p["user_id"], "name": p["name"], "action": "فشل", "status": "fail", "reply": msg[:200]})
            for uid_str in rem:
                if stopped:
                    break
                try:
                    du = _dev_users(z) if not stopped else {}
                except Exception:
                    du = {}
                u = du.get(uid_str)
                try:
                    if u is None:
                        z.delete_user(user_id=uid_str)
                    else:
                        z.delete_user(uid=int(u.uid), user_id=uid_str)
                    cnt["removed"] += 1
                    res.append({"user_id": uid_str, "name": getattr(u, "name", "") or "", "action": "اتحذف من الماكينة", "status": "ok",
                                "reply": "اتحذف (البصمة المسجلة عليه على الماكينة بتتمسح معاه)"})
                    try: _du_del(dev_id, uid_str)
                    except Exception: pass
                except Exception as e:
                    cnt["failed"] += 1
                    res.append({"user_id": uid_str, "name": getattr(u, "name", "") or "", "action": "فشل الحذف", "status": "fail", "reply": (str(e) or type(e).__name__)[:200]})
        finally:
            try:
                if real_refresh is not None: z.refresh_data = real_refresh
            except Exception: pass
    except Exception as e:
        stopped = stopped or ("حصل خطأ في النص: " + (str(e) or type(e).__name__))
    finally:
        try: z.enable_device()
        except Exception: pass
        try: z.disconnect()
        except Exception: pass
    done = cnt["added"] + cnt["updated"] + cnt["removed"]
    total = len(todo) + len(rem)
    partial = bool(stopped) or (done < total)
    if stopped:
        msg = ("التحميل وقف في النص: %s. اتكتب %d من %d، والباقي زي ما كان على الماكينة. "
               "شوف الجدول تحت وشغّل التحميل تاني لما المشكلة تتحل." % (stopped, done, total))
    elif cnt["failed"]:
        msg = ("خلص التحميل بس فيه %d فشلوا (شوف السبب في الجدول). اللي اتكتب: %d إضافة، %d تحديث، %d حذف." %
               (cnt["failed"], cnt["added"], cnt["updated"], cnt["removed"]))
    else:
        msg = "خلص التحميل: %d اتضاف، %d اتحدّث، %d حذف%s." % (cnt["added"], cnt["updated"], cnt["removed"],
                                                            ("، %d اتخطى" % cnt["skipped"]) if cnt["skipped"] else "")
    try:
        c2 = conn()
        c2.execute("UPDATE devices SET last_status=? WHERE id=?", (msg[:300], int(dev_id)))
        c2.commit(); c2.close()
    except Exception:
        pass
    return {"ok": not partial, "partial": partial, "stopped": stopped, "counts": cnt, "results": res, "message": msg}


# ---------------- بصمات الموظفين: مين على أي ماكينة + التيكات اليدوية ----------------
def device_users_sync(dev_id, users, c=None):
    """بتتسجل بعد كل قراءة للماكينة: مين موجود عليها دلوقتي (عشان نعرف الموظف على أي ماكينات).
    لو اتبعتت c (اتصال مفتوح) بتشتغل عليه عشان متعملش قفل على قاعدة البيانات في نص السحب."""
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    own = c is None
    if own: c = conn()
    keep = []
    for u in users:
        uid = str(getattr(u, "user_id", "") or "").strip()
        if not uid: continue
        keep.append(uid)
        c.execute("INSERT INTO device_users(device_id,user_id,name,card,seen_at) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(device_id,user_id) DO UPDATE SET name=excluded.name, card=excluded.card, seen_at=excluded.seen_at",
                  (int(dev_id), uid, getattr(u, "name", "") or "", str(getattr(u, "card", "") or ""), now))
    if keep:
        c.execute("DELETE FROM device_users WHERE device_id=? AND user_id NOT IN (%s)" % ",".join("?" * len(keep)),
                  [int(dev_id)] + keep)
    else:
        c.execute("DELETE FROM device_users WHERE device_id=?", (int(dev_id),))
    if own:
        c.commit(); c.close()


def _du_set(dev_id, user_id, name="", card=""):
    c = conn()
    c.execute("INSERT INTO device_users(device_id,user_id,name,card,seen_at) VALUES(?,?,?,?,?) "
              "ON CONFLICT(device_id,user_id) DO UPDATE SET name=excluded.name, card=excluded.card, seen_at=excluded.seen_at",
              (int(dev_id), str(user_id), name or "", str(card or ""), dt.datetime.now().strftime("%Y-%m-%d %H:%M")))
    c.commit(); c.close()


def _du_del(dev_id, user_id):
    c = conn()
    c.execute("DELETE FROM device_users WHERE device_id=? AND user_id=?", (int(dev_id), str(user_id)))
    c.commit(); c.close()


def enroll_rows(user_id=None):
    """لكل موظف: التيكات اليدوية، الماكينات اللي هو عليها (من آخر قراءة)، ونوع التحقق اللي استخدمه فعلاً في بصماته."""
    c = conn()
    marks = {}
    for r in c.execute("SELECT user_id, method, ok, updated, who FROM emp_marks"):
        marks.setdefault(r["user_id"], {})[r["method"]] = {"ok": int(r["ok"] or 0), "at": r["updated"] or "", "who": r["who"] or ""}
    mach = {}
    for r in c.execute("SELECT du.user_id, dv.name AS dev, du.seen_at FROM device_users du JOIN devices dv ON dv.id=du.device_id ORDER BY dv.name"):
        mach.setdefault(r["user_id"], []).append({"device": r["dev"], "at": r["seen_at"]})
    used = {}
    for r in c.execute("SELECT user_id, COALESCE(verify,'') AS v, max(ts) AS t, count(*) AS n FROM punches GROUP BY user_id, v"):
        used.setdefault(r["user_id"], {})[verify_of(r["v"])] = {"last": r["t"], "n": r["n"]}
    q = ("SELECT e.user_id, e.name, e.active, COALESCE(d.name,'-') AS dept FROM employees e LEFT JOIN departments d ON d.id=e.dept_id")
    args = []
    if user_id:
        q += " WHERE e.user_id=?"; args.append(str(user_id))
    emps = [dict(r) for r in c.execute(q + " ORDER BY CAST(e.user_id AS INTEGER), e.user_id", args)]
    c.close()
    out = []
    miss = {m: 0 for m in MARK_METHODS}
    for e in emps:
        mk = marks.get(e["user_id"], {})
        u = used.get(e["user_id"], {})
        row = {"user_id": e["user_id"], "name": e["name"] or e["user_id"], "dept": e["dept"], "active": int(e["active"] or 0),
               "marks": {m: {"ok": int(mk.get(m, {}).get("ok", 0)), "at": mk.get(m, {}).get("at", "")} for m in MARK_METHODS},
               "machines": mach.get(e["user_id"], []),
               "used": {k: u[k] for k in u if k in MARK_METHODS},
               "unknown_used": u.get(VERIFY_UNKNOWN),
               "missing": [m for m in MARK_METHODS if not int(mk.get(m, {}).get("ok", 0))]}
        for m in row["missing"]: miss[m] += 1
        out.append(row)
    return {"rows": out, "methods": MARK_METHODS, "counts": {"total": len(out), "missing": miss},
            "note": "الماكينة مش بتقرا البصمات من بعيد: مفيش أي برنامج يقدر يشوف البصمة أو الوجه مسجل ولا لأ. "
                    "التيكات دي انت اللي بتسجلها بإيدك بعد ما تسجل الموظف على الماكينة نفسها. "
                    "عمود (استخدم) من الحركات الحقيقية: بيقول الموظف استخدم إيه فعلاً، مش إنه مسجل إيه."}


def set_mark(user_id, method, ok, who=""):
    uid = str(user_id or "").strip()
    if method not in MARK_METHODS:
        raise ValueError("نوع البصمة غير معروف")
    c = conn()
    e = c.execute("SELECT name FROM employees WHERE user_id=?", (uid,)).fetchone()
    if not e:
        c.close(); raise ValueError("الموظف مش موجود")
    c.execute("INSERT INTO emp_marks(user_id,method,ok,updated,who) VALUES(?,?,?,?,?) "
              "ON CONFLICT(user_id,method) DO UPDATE SET ok=excluded.ok, updated=excluded.updated, who=excluded.who",
              (uid, method, 1 if ok else 0, dt.datetime.now().strftime("%Y-%m-%d %H:%M"), who or "-"))
    c.commit(); c.close()
    return {"ok": True, "user_id": uid, "method": method, "marked": bool(ok),
            "message": "%s: %s %s" % (e["name"] or uid, method, "اتسجل ✓" if ok else "اتشال")}


# ---------------- بيانات تجريبية ----------------
DEMO_NAMES = ["أحمد محمود", "محمد السيد", "محمود إبراهيم", "علي حسن", "عمر خالد", "يوسف عبد الله", "مصطفى كمال", "إسلام جمال",
              "هيثم رمضان", "كريم صلاح", "سارة عادل", "منى فتحي", "هبة أشرف", "نادية سعيد", "دعاء مصطفى", "رانيا حسين",
              "أسماء طارق", "إيمان محسن", "وليد فؤاد", "طارق عبد الرحمن", "حاتم نبيل", "ياسر شعبان", "سمير عوض", "ريم ناصر", "فاطمة يحيى"]


DEMO_IDS = [str(100 + i) for i in range(len(DEMO_NAMES))]


def demo_only_db():
    """empty / demo / real - هل القاعدة فيها بيانات النسخة التجريبية بس؟"""
    c = conn()
    try:
        npu = c.execute("SELECT count(*) FROM punches").fetchone()[0]
        nemp = c.execute("SELECT count(*) FROM employees").fetchone()[0]
        ndev = c.execute("SELECT count(*) FROM devices").fetchone()[0]
        if npu == 0 and nemp == 0 and ndev == 0:
            return "empty"
        badp = c.execute("SELECT count(*) FROM punches WHERE COALESCE(source,'') NOT LIKE '(تجريبي)%'").fetchone()[0]
        badd = c.execute("SELECT count(*) FROM devices WHERE COALESCE(name,'') NOT LIKE '(تجريبي)%'").fetchone()[0]
        bade = sum(1 for r in c.execute("SELECT user_id FROM employees") if str(r[0]) not in DEMO_IDS)
        return "demo" if (badp == 0 and badd == 0 and bade == 0) else "real"
    finally:
        c.close()


def demo_cleanup():
    """بيشيل بيانات النسخة التجريبية القديمة لو القاعدة فيها بيانات تجريبية بس. مبيلمسش أي بيانات حقيقية."""
    state = demo_only_db()
    if state == "real":
        _log("[DEMO] القاعدة فيها بيانات حقيقية - مفيش أي حذف، وبيانات النسخة التجريبية لو موجودة اتسابت زي ما هي.")
        return state
    if state != "demo":
        return state
    c = conn()
    c.execute("DELETE FROM punches"); c.execute("DELETE FROM employees"); c.execute("DELETE FROM devices")
    c.execute("DELETE FROM departments"); c.execute("DELETE FROM shifts"); c.execute("DELETE FROM time_defs")
    c.execute("DELETE FROM leaves")
    c.commit(); c.close()
    _log("[DEMO] اتمسحت بيانات النسخة التجريبية القديمة (موظفين وبصمات وهمية). البرنامج بقى على البيانات الحقيقية.")
    return "cleared"


def drop_demo_files():
    """بيشيل ملف demo.db القديم ونسخه الاحتياطية التجريبية (لو موجودة)."""
    n = 0
    files = [os.path.join(DATA, "demo.db"), MODE_FILE]
    try:
        if os.path.isdir(BACKUPS):
            files += [os.path.join(BACKUPS, x) for x in os.listdir(BACKUPS) if x.startswith("demo-")]
    except Exception:
        pass
    for f in files:
        try:
            if os.path.exists(f):
                os.remove(f); n += 1
        except Exception:
            pass
    if n:
        _log("[DEMO] اتمسح %d ملف تجريبي قديم (demo.db ونسخه)." % n)
    return n


def reset_demo():
    assert is_demo()
    if os.path.exists(db_path()): os.remove(db_path())
    c = conn()
    for i, (n, ip) in enumerate(PHOTO_DEVICES):
        c.execute("INSERT INTO devices(name,ip,port,password,last_pull,last_status,model,serial,firmware,users_count,records_count,info_at,note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("(تجريبي) " + n, ip, 4370, 0, None, "بيانات تجريبية", "uFace 402 (تجريبي)", "DEMO%06d" % (1000 + i), "Ver 6.60 (تجريبي)",
                   "25", "2800", dt.date.today().isoformat() + " 08:00", "ماكينة تجريبية" if i == 0 else ""))
    depts = ["الإدارة الهندسية", "الشؤون المالية", "الخدمات العامة", "الحدائق"]
    for d in depts: c.execute("INSERT INTO departments(name) VALUES(?)", (d,))
    tds = [("صباحي 08:00 - 16:00", "08:00", "16:00", 30), ("مبكر 07:00 - 15:00", "07:00", "15:00", 30), ("حدائق 07:00 - 14:00", "07:00", "14:00", 0)]
    for t in tds: c.execute("INSERT INTO time_defs(name,start,end,break_min) VALUES(?,?,?,?)", t)
    sh = [("الوردية الصباحية", 1, "0,1,2,3,6"), ("الوردية المبكرة", 2, "0,1,2,3,6"), ("وردية الحدائق", 3, "0,1,2,3,5,6")]
    for s in sh: c.execute("INSERT INTO shifts(name,timedef_id,days) VALUES(?,?,?)", s)
    dept_shift = {1: 1, 2: 1, 3: 2, 4: 3}
    info = {1: ("08:00", "16:00", {0, 1, 2, 3, 6}), 2: ("07:00", "15:00", {0, 1, 2, 3, 6}), 3: ("07:00", "14:00", {0, 1, 2, 3, 5, 6})}
    emp = {}
    for i, n in enumerate(DEMO_NAMES):
        dep = i % 4 + 1
        uid = str(100 + i)
        emp[uid] = dept_shift[dep]
        c.execute("INSERT INTO employees(user_id,name,active,dept_id,shift_id,card) VALUES(?,?,1,?,?,?)", (uid, n, dep, dept_shift[dep], str(7000000 + i * 37)))
    rnd = random.Random(42)
    today = dt.date.today()
    habits = {u: rnd.random() * 0.6 for u in emp}
    rws = []
    day = today - dt.timedelta(days=430)
    while day <= today:
        for uid, sid in emp.items():
            st, en, days = info[sid]
            if day.weekday() not in days: continue
            if rnd.random() < 0.05: continue
            sm = int(st[:2]) * 60 + int(st[3:]); em = int(en[:2]) * 60 + int(en[3:])
            late = rnd.random() < 0.12 + habits[uid] * 0.3
            a = sm + (rnd.randint(16, 70) if late else rnd.randint(-40, 12))
            early = rnd.random() < 0.06
            b = em + (-rnd.randint(20, 120) if early else rnd.randint(0, 50))
            dev = rnd.randint(1, 3)
            rws.append((uid, "%s %02d:%02d:%02d" % (day, a // 60, a % 60, rnd.randint(0, 59)), dev))
            if day == today and dt.datetime.now().hour < 17: continue
            if rnd.random() < 0.03: continue
            rws.append((uid, "%s %02d:%02d:%02d" % (day, b // 60, b % 60, rnd.randint(0, 59)), dev))
        day += dt.timedelta(days=1)
    rws = [(u, t, dv, "(تجريبي) " + PHOTO_DEVICES[dv - 1][0]) for (u, t, dv) in rws]
    c.executemany("INSERT OR IGNORE INTO punches(user_id,ts,device_id,source) VALUES(?,?,?,?)", rws)
    c.execute("UPDATE punches SET pid=rowid WHERE pid IS NULL")
    c.commit(); c.close()


# ---------------- حساب الحضور ----------------
def _hm(s):
    h, m = s.split(":"); return int(h) * 60 + int(m)


def fmt_dur(mins):
    mins = int(mins or 0)
    return "%d:%02d" % (mins // 60, mins % 60)


def _verify_sql(verify, alias="p"):
    """شرط SQL لفلتر نوع التحقق. 'غير معروف' = اللي ملهوش نوع (كل الحركات القديمة والمستوردة)."""
    if not verify:
        return "", []
    if verify == VERIFY_UNKNOWN:
        return " AND (COALESCE(%s.verify,'')='' OR %s.verify=?)" % (alias, alias), [VERIFY_UNKNOWN]
    return " AND %s.verify=?" % alias, [verify]


NIGHT_TAIL = 240  # دقايق بعد نهاية الوردية الليلية بتتحسب انصراف متأخر ليها (حد أقصى)
PRE_DAY = 240     # البصمة قبل بداية الوردية النهارية بأكتر من كده مش بتتحسب حضور ليها
TAIL_DAY = 360    # البصمة بعد نهاية الوردية النهارية بأكتر من كده مش بتتحسب انصراف ليها


def shift_of(user_id, c=None):
    """وردية الموظف، أو None لو مالوش وردية (بيبقى على السياسة العامة)."""
    q = ("SELECT s.id, s.days, t.start, t.end, t.break_min FROM employees e JOIN shifts s ON s.id=e.shift_id "
         "JOIN time_defs t ON t.id=s.timedef_id WHERE e.user_id=?")
    if c is not None:
        r = c.execute(q, (str(user_id),)).fetchone()
        return dict(r) if r else None
    rr = rows(q, (str(user_id),))
    return rr[0] if rr else None


def is_night(start, end):
    """الوردية بتعدي نص الليل لو وقت نهايتها أصغر من بدايتها."""
    return _hm(end) < _hm(start)


def attendance_day(user_id, ts, sh=None):
    """يوم الوردية اللي البصمة دي بتتحسب عليه.
    للوردية الليلية: بصمة الصبح (لحد نهاية الوردية + هامش) بتتبع ليلة اليوم اللي قبله.
    لو الموظف على دورية متغيرة، الوردية بتتحدد من الدورية بتاعة اليوم نفسه (واللي قبله للوردية الليلية)."""
    p_ = ts if isinstance(ts, dt.datetime) else dt.datetime.fromisoformat(str(ts))
    d_ = p_.date()
    if sh is None:
        sh = shift_for_day(user_id, d_)
    if not sh or not is_night(sh["start"], sh["end"]):
        return d_
    se_ = _hm(sh["end"])
    if p_.hour * 60 + p_.minute <= se_ + NIGHT_TAIL:
        sh_prev = shift_for_day(user_id, d_ - dt.timedelta(days=1))
        if sh_prev and is_night(sh_prev["start"], sh_prev["end"]) and _hm(sh_prev["end"]) + NIGHT_TAIL >= p_.hour * 60 + p_.minute:
            return d_ - dt.timedelta(days=1)
        return d_ - dt.timedelta(days=1)
    return d_


def _apply_rules(r, R, hname, wk):
    """بتحسب دقايق الخصم والإضافي المعتمد لصف واحد. مفيش أي قاعدة مظبوطة = كلهم صفر."""
    dmin = 0.0
    # أيام الراحة الأسبوعية والعطلات الرسمية: مفيش خصم تأخير ولا انصراف مبكر عليها (الشغل فيها بيتحسب إضافي)
    if not wk and not hname:
        dl = max(0, r["late"] - int(R["late_grace"])) if r["late"] else 0
        if R["late_mode"] == "minute":
            dmin += dl * R["late_min"]
        elif R["late_mode"] == "occurrence":
            dmin += R["late_occ"] if dl > 0 else 0
        if R["early_mode"] == "minute":
            dmin += r["early"] * R["early_min"]
        elif R["early_mode"] == "occurrence":
            dmin += R["early_occ"] if r["early"] else 0
    if r["kind"] == "absent":
        dmin += R["absent_days"] * R["day_minutes"]
    ot_raw, omult = r["ot"], R["ot_mult"]
    if r["kind"] in ("present", "single") and r["worked"]:
        if hname and R["ot_holiday"]:
            ot_raw, omult = r["worked"], R["ot_holiday_mult"]
        elif wk and R["ot_weekend"]:
            ot_raw, omult = r["worked"], R["ot_weekend_mult"]
    dm = R["day_minutes"] or 480.0
    r["ded_min"] = round(dmin, 1)
    r["ot_raw"], r["ot_mult"] = ot_raw, omult
    r["ot_cred"] = round(ot_raw * omult, 1)
    r["ded_days"] = round(dmin / dm, 3)
    r["ot_days"] = round(ot_raw * omult / dm, 3)


def compute(d1, d2, dept=None, source=None, verify=None):
    """صفوف يومية لكل موظف نشط (مع تطبيق ورديته وسياسة الحضور). dept: رقم إدارة أو 'none' أو None للكل.
    verify: فلتر نوع التحقق (إصبع/وجه/كارت/باسورد/غير معروف) - لو محدد، البصمات اللي من النوع ده بس هي اللي بتتحسب."""
    s = get_settings()
    dss, dse, grace, egrace = _hm(s["shift_start"]), _hm(s["shift_end"]), int(s["grace"]), int(s["early_grace"])
    weekend = {int(x) for x in s["weekend"].split(",") if x != ""}
    gap, ot_on, ot_after = int(s["min_gap"]), s["ot_enabled"] == "1", int(s["ot_after"])
    single_abs, min_work = s["single_absent"] == "1", int(s["min_work"])
    c = conn()
    shifts = {r["id"]: r for r in c.execute("SELECT s.id, s.name, s.days, t.start, t.end, t.break_min FROM shifts s JOIN time_defs t ON t.id=s.timedef_id")}
    q = ("SELECT e.*, d.name AS dept FROM employees e LEFT JOIN departments d ON d.id=e.dept_id WHERE e.active=1")
    args = []
    if dept == "none": q += " AND e.dept_id IS NULL"
    elif dept not in (None, "", "all"): q += " AND e.dept_id=?"; args.append(int(dept))
    emps = [dict(r) for r in c.execute(q + " ORDER BY CAST(e.user_id AS INTEGER), e.user_id", args)]
    if source:
        seen_src = {r[0] for r in c.execute("SELECT DISTINCT user_id FROM punches WHERE COALESCE(source,?)=? AND ts>=? AND ts<?",
                                            (SRC_UNKNOWN, source, d1.isoformat(), (d2 + dt.timedelta(days=2)).isoformat()))}
        emps = [e for e in emps if e["user_id"] in seen_src]
    vq, va = _verify_sql(verify, "p")
    if verify:
        seen_v = {r[0] for r in c.execute("SELECT DISTINCT user_id FROM punches p WHERE ts>=? AND ts<?" + vq,
                                          [d1.isoformat(), (d2 + dt.timedelta(days=2)).isoformat()] + va)}
        emps = [e for e in emps if e["user_id"] in seen_v]
    first = c.execute("SELECT min(ts) FROM punches").fetchone()[0]
    first_day = dt.date.fromisoformat(first[:10]) if first else None
    pun = {}
    pun_user = {}
    qp = "SELECT user_id, ts, verify FROM punches p WHERE ts>=? AND ts<?"
    ap = [(d1 - dt.timedelta(days=1)).isoformat(), (d2 + dt.timedelta(days=2)).isoformat()]
    if source:
        qp += " AND COALESCE(source,?) = ?"; ap += [SRC_UNKNOWN, source]
    qp += vq; ap += va
    for r in c.execute(qp, ap):
        pdt = dt.datetime.fromisoformat(r["ts"])
        pun.setdefault((r["user_id"], r["ts"][:10]), []).append((pdt, verify_of(r["verify"])))
        pun_user.setdefault(r["user_id"], []).append((pdt, verify_of(r["verify"])))
    c.close()
    R = rules(s)
    hol = holiday_map(d1, d2)
    lv = leave_map(d1, d2)
    rmap = roster_map(d1, d2)
    mis = mission_map(d1, d2)
    prm = perm_map(d1, d2)
    today = dt.date.today()
    out = []
    d = d1
    while d <= d2:
        for e in emps:
            _rs = rmap.get((e["user_id"], d))
            _rest = (_rs == "rest")
            _sid = (e["shift_id"] if (_rs is None or _rest) else _rs)
            sh = shifts.get(_sid) if _sid else None
            try: _shn = sh["name"] if sh else ""
            except Exception: _shn = ""
            shname = "راحة (دورية)" if _rest else (_shn or "السياسة العامة")
            if sh:
                ss, se0, brk = _hm(sh["start"]), _hm(sh["end"]), sh["break_min"] or 0
                night = se0 < ss
                se = se0 + 1440 if night else se0
                wk = d.weekday() not in {int(x) for x in sh["days"].split(",") if x != ""}
            else:
                ss, se0, brk, wk = dss, dse, 0, d.weekday() in weekend
                night = False; se = se0
            if _rest:
                wk = True
            stray = []
            if not night:
                base = dt.datetime.combine(d, dt.time())
                lo_cur, hi_cur = ss - PRE_DAY, se + TAIL_DAY
                p = []
                for (pdt, pv) in pun.get((e["user_id"], d.isoformat()), []):
                    off = (pdt - base).total_seconds() / 60.0
                    if lo_cur <= off <= hi_cur:
                        p.append((pdt, pv))
                    else:
                        stray.append(pdt)
                p.sort(key=lambda x: x[0])
            elif night:
                # الوردية الليلية: البصمات من بداية الوردية (ناقص السماحية) لحد نهايتها تاني يوم + هامش
                base = dt.datetime.combine(d, dt.time())
                p = []
                lo_cur, hi_cur = ss - grace, se + NIGHT_TAIL
                lo_prev, hi_prev = lo_cur - 1440, hi_cur - 1440
                for (pdt, pv) in pun_user.get(e["user_id"], []):
                    off = (pdt - base).total_seconds() / 60.0
                    if lo_cur <= off <= hi_cur:
                        p.append((pdt, pv))
                    elif pdt.date() == d and not (lo_prev <= off <= hi_prev):
                        stray.append(pdt)
                p.sort(key=lambda x: x[0])
            else:
                p = []
            hname = hol.get(d)
            lkind = lv.get((e["user_id"], d))
            r = {"date": d, "user_id": e["user_id"], "name": e["name"], "dept": e["dept"] or "-", "dept_id": e["dept_id"], "in": None, "out": None,
                 "late": 0, "early": 0, "ot": 0, "worked": 0, "status": "", "kind": "", "weekend": wk,
                 "vin": "", "vout": "", "verify": "", "night": night, "out_next": False, "shift": shname,
                 "mis_min": 0, "perm_min": 0, "mission": "", "perm": "",
                 "stray": [x.strftime("%H:%M") for x in stray]}
            if p:
                a, b = p[0][0], p[-1][0]
                r["vin"], r["vout"] = p[0][1], p[-1][1]
                r["verify"] = r["vin"] if r["vin"] == r["vout"] else (r["vin"] + "/" + r["vout"])
                am = a.hour * 60 + a.minute
                bm = b.hour * 60 + b.minute
                if night:
                    if a.date() > d: am += 1440
                    if b.date() > d: bm += 1440; r["out_next"] = True
                r["in"] = a.strftime("%H:%M")
                slen = se - ss
                if am > ss + grace: r["late"] = min(am - ss, slen)
                if (b - a).total_seconds() >= gap * 60:
                    r["out"] = b.strftime("%H:%M") + (" (اليوم التالي)" if r["out_next"] else "")
                    if bm < se - egrace: r["early"] = min(se - bm, slen)
                    if ot_on and bm >= se + ot_after: r["ot"] = bm - se
                    span = int((b - a).total_seconds() // 60)
                    r["worked"] = max(0, span - brk) if span > 240 else span
                    r["status"], r["kind"] = "حاضر", "present"
                    if min_work and r["worked"] < min_work and not wk:
                        r["status"], r["kind"] = "غائب (ساعات العمل أقل من الحد)", "absent"
                        r["late"] = r["early"] = r["ot"] = 0
                else:
                    r["status"], r["kind"] = "بصمة واحدة", "single"
                    if single_abs and not wk:
                        r["status"], r["kind"] = "غائب (بصمة واحدة)", "absent"
                        r["late"] = 0
                if r["kind"] in ("present", "single"):
                    if hname: r["status"] += " (عطلة رسمية)"
                    elif lkind: r["status"] += " (إجازة %s)" % lkind
                    elif wk: r["status"] += " (يوم إجازة)"
                    if r["late"]: r["status"] += " - متأخر"
                    if r["early"]: r["status"] += " - انصراف مبكر"
                    if r["ot"]: r["status"] += " - إضافي"
                    if night: r["status"] += " (وردية ليلية)"
                    if r["stray"]: r["status"] += " - بصمة خارج نطاق الوردية (%s)" % "، ".join(r["stray"])
            else:
                if source: r["status"], r["kind"] = "-", "none"
                elif hname: r["status"], r["kind"] = "عطلة رسمية - " + hname, "holiday"
                elif lkind: r["status"], r["kind"] = "إجازة " + lkind, "leave"
                elif wk: r["status"], r["kind"] = "إجازة", "off"
                elif night and dt.datetime.combine(d, dt.time()) + dt.timedelta(minutes=se + NIGHT_TAIL) > dt.datetime.now():
                    r["status"], r["kind"] = "-", "none"
                elif d > today or first_day is None or d < first_day: r["status"], r["kind"] = "-", "none"
                else: r["status"], r["kind"] = "غائب", "absent"
            if r["stray"] and r["kind"] not in ("present", "single"):
                r["status"] += " - بصمة خارج نطاق الوردية (%s)" % "، ".join(r["stray"])
            # مأمورية: يوم مش حضور ومش غياب ومش إجازة
            m = mis.get((e["user_id"], d))
            if m:
                slen_d = max(0, se - ss)
                if m.get("whole"):
                    r["mis_min"] = slen_d
                    r["mission"] = "يوم كامل"
                    r["status"] = "مأمورية (يوم كامل)" + (" - " + m["note"] if m.get("note") else "")
                else:
                    a1, a2 = _hm(m["from_hm"]), _hm(m["to_hm"])
                    if a2 <= a1: a2 += 1440
                    lo, hi = max(ss, a1), min(se, a2)
                    r["mis_min"] = max(0, hi - lo)
                    r["mission"] = "%s - %s" % (m["from_hm"], m["to_hm"])
                    r["status"] = "مأمورية (%s)" % r["mission"] + (" - " + m["note"] if m.get("note") else "")
                r["kind"] = "mission"
                r["late"] = r["early"] = r["ot"] = 0
                if r["in"]: r["status"] += " - بصم في %s" % r["in"]
            # إذن: ساعات بره الوردية بتتخصم من ساعات العمل بس، الحضور بيفضل حضور
            pn = prm.get((e["user_id"], d))
            if pn:
                a1, a2 = _hm(pn["from_hm"]), _hm(pn["to_hm"])
                if a2 <= a1: a2 += 1440
                lo, hi = max(ss, a1), min(se, a2)
                pmin = max(0, hi - lo)
                r["perm_min"] = pmin
                r["perm"] = "%s - %s" % (pn["from_hm"], pn["to_hm"])
                if r["kind"] in ("present", "single") and pmin:
                    r["worked"] = max(0, r["worked"] - pmin)
                if r["kind"] in ("present", "single", "mission"):
                    r["status"] += " - إذن %d دقيقة (%s)" % (pmin, r["perm"])
                elif r["kind"] != "none":
                    r["status"] += " - إذن مسجل (%s)" % r["perm"]
            _apply_rules(r, R, hname, wk)
            out.append(r)
        d += dt.timedelta(days=1)
    return out


def period_range(kind, date=None, year=None, month=None, half=None):
    if kind == "daily":
        d = dt.date.fromisoformat(date); return d, d, "تقرير حضور يومي - %s %s" % (DAYS_AR[d.weekday()], d.isoformat())
    year = int(year)
    if kind == "monthly":
        month = int(month)
        return dt.date(year, month, 1), dt.date(year, month, calendar.monthrange(year, month)[1]), "التقرير الشهري - %s %d" % (MONTHS_AR[month - 1], year)
    if kind == "half":
        if int(half) == 1: return dt.date(year, 1, 1), dt.date(year, 6, 30), "التقرير النصف سنوي - النصف الأول %d (يناير إلى يونيو)" % year
        return dt.date(year, 7, 1), dt.date(year, 12, 31), "التقرير النصف سنوي - النصف الثاني %d (يوليو إلى ديسمبر)" % year
    if kind in ("yearly", "year"):
        return dt.date(year, 1, 1), dt.date(year, 12, 31), "التقرير السنوي - %d" % year
    raise ValueError("نوع تقرير غير معروف")


DAILY_COLS = ["م", "رقم الموظف", "الاسم", "الإدارة", "الحالة", "الحضور", "الانصراف", "التحقق", "التأخير (دقيقة)", "انصراف مبكر (دقيقة)", "إضافي (دقيقة)", "ساعات العمل", "خصم (دقيقة)",
              "الوردية", "مأمورية (دقيقة)", "إذن (دقيقة)"]
VBREAK_COLS = ["م", "رقم الموظف", "الاسم", "الإدارة", "إصبع", "وجه", "كارت", "باسورد", "غير معروف", "إجمالي البصمات"]
SUM_COLS = ["م", "رقم الموظف", "الاسم", "الإدارة", "أيام الحضور", "أيام الغياب", "مرات التأخير", "دقائق التأخير", "مرات الانصراف المبكر",
            "دقائق الانصراف المبكر", "دقائق الإضافي", "بصمة واحدة", "ساعات العمل", "نسبة الحضور %",
            "خصم (دقيقة)", "خصم (يوم)", "إضافي معتمد (دقيقة)", "إضافي (يوم)",
            "أيام المأمورية", "دقائق المأمورية", "مرات الإذن", "دقائق الإذن"]
DETAIL_COLS = ["التاريخ", "اليوم", "رقم الموظف", "الاسم", "الإدارة", "الحالة", "الحضور", "الانصراف", "التحقق", "التأخير (دقيقة)", "انصراف مبكر (دقيقة)", "إضافي (دقيقة)", "ساعات العمل", "خصم (دقيقة)",
               "الوردية", "مأمورية (دقيقة)", "إذن (دقيقة)"]
DEPT_COLS = ["م", "الإدارة", "عدد الموظفين", "أيام الحضور", "أيام الغياب", "مرات التأخير", "دقائق التأخير", "مرات الانصراف المبكر", "نسبة الحضور %", "أيام المأمورية"]


def dept_summary(rws):
    by = {}
    for r in rws:
        a = by.setdefault(r["dept"], {"emps": set(), "p": 0, "a": 0, "nl": 0, "ml": 0, "ne": 0, "hol": 0, "lv": 0, "ms": 0})
        a["emps"].add(r["user_id"])
        if r["kind"] in ("present", "single"): a["p"] += 1
        if r["kind"] == "absent": a["a"] += 1
        if r["kind"] == "holiday": a["hol"] += 1
        if r["kind"] == "leave": a["lv"] += 1
        if r["kind"] == "mission": a["ms"] += 1
        if r["late"]: a["nl"] += 1; a["ml"] += r["late"]
        if r["early"]: a["ne"] += 1
    res = []
    for i, (k, a) in enumerate(sorted(by.items(), key=lambda x: x[0])):
        tot = a["p"] + a["a"]
        res.append([i + 1, k if k != "-" else "بدون إدارة", len(a["emps"]), a["p"], a["a"], a["nl"], a["ml"], a["ne"], round(100.0 * a["p"] / tot, 1) if tot else "", a["ms"]])
    return res


def dept_name(dept):
    if dept in (None, "", "all"): return None
    if dept == "none": return "بدون إدارة"
    r = rows("SELECT name FROM departments WHERE id=?", (int(dept),))
    return r[0]["name"] if r else None


def build_report(kind, dept=None, source=None, verify=None, **p):
    d1, d2, title = period_range(kind, **p)
    dn = dept_name(dept)
    if dn: title += " - " + dn
    if source: title += " - المصدر: " + source
    if verify: title += " - التحقق: " + verify
    rws = compute(d1, d2, dept, source, verify)
    detail = [[r["date"].isoformat(), DAYS_AR[r["date"].weekday()], r["user_id"], r["name"], r["dept"], r["status"], r["in"] or "", r["out"] or "",
               r["verify"] or "", r["late"] or "", r["early"] or "", r["ot"] or "", fmt_dur(r["worked"]) if r["worked"] else "", r["ded_min"] or "",
               r.get("shift") or "", r.get("mis_min") or "", r.get("perm_min") or ""] for r in rws if r["kind"] != "none"]
    if kind == "daily":
        table = [[i + 1, r["user_id"], r["name"], r["dept"], r["status"], r["in"] or "", r["out"] or "", r["verify"] or "", r["late"] or "", r["early"] or "", r["ot"] or "",
                  fmt_dur(r["worked"]) if r["worked"] else "", r["ded_min"] or "", r.get("shift") or "",
                  r.get("mis_min") or "", r.get("perm_min") or ""] for i, r in enumerate(rws)]
        cols, kinds = DAILY_COLS, [r["kind"] for r in rws]
    else:
        by = {}
        for r in rws:
            a = by.setdefault(r["user_id"], {"id": r["user_id"], "name": r["name"], "dept": r["dept"], "pres": 0, "abs": 0, "nl": 0, "ml": 0, "ne": 0, "me": 0, "ot": 0, "single": 0, "w": 0, "hol": 0, "lv": 0,
                                              "ded": 0.0, "dedd": 0.0, "otc": 0.0, "otd": 0.0,
                                              "misd": 0, "mism": 0, "pemn": 0, "pemm": 0})
            if r["kind"] == "mission": a["misd"] += 1
            a["mism"] += r.get("mis_min") or 0
            if r.get("perm_min"): a["pemn"] += 1; a["pemm"] += r["perm_min"]
            if r["kind"] in ("present", "single"): a["pres"] += 1
            if r["kind"] == "absent": a["abs"] += 1
            if r["kind"] == "holiday": a["hol"] += 1
            if r["kind"] == "leave": a["lv"] += 1
            if r["kind"] == "single": a["single"] += 1
            if r["late"]: a["nl"] += 1; a["ml"] += r["late"]
            if r["early"]: a["ne"] += 1; a["me"] += r["early"]
            a["ot"] += r["ot"]; a["w"] += r["worked"]
            a["ded"] += r["ded_min"]; a["dedd"] += r["ded_days"]; a["otc"] += r["ot_cred"]; a["otd"] += r["ot_days"]
        table = []
        for i, a in enumerate(by.values()):
            tot = a["pres"] + a["abs"]
            table.append([i + 1, a["id"], a["name"], a["dept"], a["pres"], a["abs"], a["nl"], a["ml"], a["ne"], a["me"], a["ot"], a["single"], fmt_dur(a["w"]),
                          round(100.0 * a["pres"] / tot, 1) if tot else "",
                          round(a["ded"], 1), round(a["dedd"], 3), round(a["otc"], 1), round(a["otd"], 3),
                          a["misd"], a["mism"], a["pemn"], a["pemm"]])
        cols, kinds = SUM_COLS, []
    k = {x: sum(1 for r in rws if r["kind"] == x) for x in ("present", "single", "absent", "holiday", "leave", "off", "mission")}
    _hol = holiday_map(d1, d2)
    hol_days = []
    _dcur = d1
    while _dcur <= d2:
        _nm = _hol.get(_dcur)
        if _nm: hol_days.append((_dcur.isoformat(), _nm))
        _dcur += dt.timedelta(days=1)
    _lv = leave_map(d1, d2)
    lv_days = set()
    _dcur = d1
    while _dcur <= d2:
        if any(k[1] == _dcur for k in _lv): lv_days.add(_dcur.isoformat())
        _dcur += dt.timedelta(days=1)
    totals = {"employees": len({r["user_id"] for r in rws}), "present": k["present"] + k["single"], "absent": k["absent"],
              "late": sum(1 for r in rws if r["late"]), "early": sum(1 for r in rws if r["early"]),
              "holiday": k["holiday"], "leave": k["leave"], "off": k["off"], "mission": k["mission"],
              "holiday_days": len(hol_days), "holiday_names": [x[1] for x in hol_days],
              "holiday_name": (hol_days[0][1] if len(hol_days) == 1 else ""),
              "leave_days": len(lv_days),
              "workdays": k["present"] + k["single"] + k["absent"],
              "late_min": sum(r["late"] for r in rws), "early_min": sum(r["early"] for r in rws),
              "ot_raw": sum(r["ot"] for r in rws), "single": k["single"], "worked_min": sum(r["worked"] for r in rws),
              "ded_min": round(sum(r["ded_min"] for r in rws), 1), "ded_days": round(sum(r["ded_days"] for r in rws), 3),
              "ot_cred": round(sum(r["ot_cred"] for r in rws), 1), "ot_days": round(sum(r["ot_days"] for r in rws), 3),
              "mission_days": sum(1 for r in rws if r["kind"] == "mission"), "mission_min": sum(r.get("mis_min") or 0 for r in rws),
              "perm_times": sum(1 for r in rws if r.get("perm_min")), "perm_min": sum(r.get("perm_min") or 0 for r in rws)}

    # صف الإجمالي في آخر الجدول
    _pm = totals["present"] + totals["absent"]
    tot_map = {"أيام الحضور": totals["present"], "أيام الغياب": totals["absent"], "مرات التأخير": totals["late"],
               "دقائق التأخير": totals["late_min"], "مرات الانصراف المبكر": totals["early"], "دقائق الانصراف المبكر": totals["early_min"],
               "دقائق الإضافي": totals["ot_raw"], "بصمة واحدة": totals["single"],
               "ساعات العمل": fmt_dur(totals["worked_min"]) if totals["worked_min"] else "",
               "نسبة الحضور %": round(100.0 * totals["present"] / _pm, 1) if _pm else "",
               "خصم (دقيقة)": totals["ded_min"], "خصم (يوم)": totals["ded_days"],
               "إضافي معتمد (دقيقة)": totals["ot_cred"], "إضافي (يوم)": totals["ot_days"],
               "أيام المأمورية": totals["mission_days"], "دقائق المأمورية": totals["mission_min"],
               "مرات الإذن": totals["perm_times"], "دقائق الإذن": totals["perm_min"],
               "مأمورية (دقيقة)": totals["mission_min"], "إذن (دقيقة)": totals["perm_min"], "الوردية": "",
               "التأخير (دقيقة)": totals["late_min"], "انصراف مبكر (دقيقة)": totals["early_min"], "إضافي (دقيقة)": totals["ot_raw"],
               "الحالة": "حضور %d / غياب %d" % (totals["present"], totals["absent"])}
    total_row = []
    for c in cols:
        if c == "الاسم":
            total_row.append("الإجمالي")
        else:
            total_row.append(tot_map.get(c, ""))
    # تفصيل نوع التحقق لكل موظف (عدد البصمات من كل نوع) - بيتحسب من الحركات نفسها مش من الأيام
    vb = {}
    for r in rws:
        if r["kind"] == "none": continue
        a = vb.setdefault(r["user_id"], {"id": r["user_id"], "name": r["name"], "dept": r["dept"], "n": {k: 0 for k in VERIFY_KINDS}, "tot": 0})
    _c = conn()
    _vq, _va = _verify_sql(verify, "p")
    _sh_cache = {}
    for x in _c.execute("SELECT p.user_id, p.ts, COALESCE(p.verify,'') AS v FROM punches p WHERE p.ts>=? AND p.ts<?" + _vq,
                        [(d1 - dt.timedelta(days=1)).isoformat(), (d2 + dt.timedelta(days=2)).isoformat()] + _va):
        a = vb.get(x["user_id"])
        if not a: continue
        if x["user_id"] not in _sh_cache: _sh_cache[x["user_id"]] = shift_of(x["user_id"], _c)
        ad = attendance_day(x["user_id"], x["ts"], _sh_cache[x["user_id"]])
        if ad < d1 or ad > d2: continue
        k = verify_of(x["v"])
        a["n"][k] += 1; a["tot"] += 1
    _c.close()
    vbreak = []
    for i, a in enumerate(sorted(vb.values(), key=lambda z: (int(z["id"]) if str(z["id"]).isdigit() else 10 ** 9, z["id"]))):
        vbreak.append([i + 1, a["id"], a["name"], a["dept"]] + [a["n"][k] for k in VERIFY_KINDS] + [a["tot"]])
    vbreak_total = ["", "", "الإجمالي", ""] + [sum(a["n"][k] for a in vb.values()) for k in VERIFY_KINDS] + [sum(a["tot"] for a in vb.values())]
    R = rules()
    return {"title": title, "from": d1.isoformat(), "to": d2.isoformat(), "columns": cols, "rows": table, "kinds": kinds,
            "vbreak_columns": VBREAK_COLS, "vbreak_rows": vbreak, "vbreak_total": vbreak_total, "verify": verify or "",
            "total_row": total_row, "rules": R, "rules_active": R["active"], "rules_ded": R["ded_active"], "rules_ot": R["ot_active"],
            "detail_columns": DETAIL_COLS, "detail": detail, "totals": totals, "kind": kind, "dept": dn or "",
            "dept_columns": DEPT_COLS, "dept_rows": dept_summary(rws), "source": source or ""}


def dashboard(date=None, dept=None, source=None):
    last = (rows("SELECT max(ts) m FROM punches WHERE COALESCE(source,?)=?", (SRC_UNKNOWN, source))[0]["m"] if source
            else rows("SELECT max(ts) m FROM punches")[0]["m"])
    ndev = rows("SELECT count(*) n FROM devices")[0]["n"]
    nemp = rows("SELECT count(*) n FROM employees WHERE active=1")[0]["n"]
    npun = (rows("SELECT count(*) n FROM punches WHERE COALESCE(source,?)=?", (SRC_UNKNOWN, source))[0]["n"] if source
           else rows("SELECT count(*) n FROM punches")[0]["n"])
    base = {"devices": ndev, "employees": nemp, "punches": npun}
    if not last:
        base["empty"] = True
        base["dept_stats"] = [{"name": x["name"], "employees": x["employees"], "present": 0, "absent": 0, "late": 0} for x in list_departments()]
        return base
    rq = ("SELECT p.ts, p.user_id, e.name, COALESCE(p.verify,'') AS v, COALESCE(p.source, d.name) AS src FROM punches p LEFT JOIN employees e ON e.user_id=p.user_id "
          "LEFT JOIN devices d ON d.id=p.device_id")
    recent = rows(rq + (" WHERE COALESCE(p.source,?)=?" if source else "") + " ORDER BY p.ts DESC LIMIT 12",
                  ((SRC_UNKNOWN, source) if source else ()))
    day = dt.date.fromisoformat(date) if date else dt.date.fromisoformat(last[:10])
    start = day - dt.timedelta(days=13)
    allr = compute(start, day, dept, source)
    rws = [r for r in allr if r["date"] == day]
    byd = {}
    for r in allr:
        if r["weekend"]: continue
        x = byd.setdefault(r["date"].isoformat(), [0, 0])
        if r["kind"] in ("present", "single"): x[0] += 1
        elif r["kind"] == "absent": x[1] += 1
    series = [{"date": k, "present": v[0], "absent": v[1]} for k, v in sorted(byd.items())]
    ds = {}
    for r in compute(day, day, None, source):
        a = ds.setdefault(r["dept"], {"name": r["dept"] if r["dept"] != "-" else "بدون إدارة", "employees": 0, "present": 0, "absent": 0, "late": 0})
        a["employees"] += 1
        if r["kind"] in ("present", "single"): a["present"] += 1
        if r["kind"] == "absent": a["absent"] += 1
        if r["late"]: a["late"] += 1
    base.update({"empty": False, "date": day.isoformat(), "last": last,
                 "present": sum(1 for r in rws if r["kind"] in ("present", "single")), "absent": sum(1 for r in rws if r["kind"] == "absent"),
                 "late": sum(1 for r in rws if r["late"]), "early": sum(1 for r in rws if r["early"]), "shown": len(rws),
                 "holiday": sum(1 for r in rws if r["kind"] == "holiday"), "leave": sum(1 for r in rws if r["kind"] == "leave"),
                 "holiday_name": next((r["status"] for r in rws if r["kind"] == "holiday"), ""),
                 "series": series, "recent": recent, "dept_stats": sorted(ds.values(), key=lambda x: x["name"]),
                 "rows": [{"id": r["user_id"], "name": r["name"], "dept": r["dept"], "status": r["status"], "in": r["in"] or "", "out": r["out"] or "",
                           "late": r["late"] or "", "early": r["early"] or "", "kind": r["kind"], "verify": r["verify"] or "",
                           "night": r.get("night", False), "out_next": r.get("out_next", False), "stray": r.get("stray", [])} for r in rws],
                 "recent": [dict(x) for x in recent]})
    return base


# ---------------- قاعدة البيانات: استيراد / تصدير / نسخ احتياطي ----------------
AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
IO_IN = {"in", "i", "c/in", "check-in", "checkin", "check in", "دخول", "حضور", "دخل", "ادخال", "d", "0"}
IO_OUT = {"out", "o", "c/out", "check-out", "checkout", "check out", "خروج", "انصراف", "إنصراف", "خرج", "1"}
_T = r"(?:[ T]+(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(AM|PM|am|pm|ص|م)?)?"
RX_YMD = __import__("re").compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})" + _T + "$")
RX_DMY = __import__("re").compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})" + _T + "$")
RX_TIME = __import__("re").compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(AM|PM|am|pm|ص|م)?$")


def _norm(v):
    if v is None: return ""
    if isinstance(v, (dt.datetime, dt.date, dt.time)): return v
    if isinstance(v, float) and v == int(v) and abs(v) < 1e12: v = int(v)
    return str(v).translate(AR_DIGITS).strip()


def _hour(h, ap):
    h = int(h)
    if ap:
        ap = ap.lower()
        if ap in ("pm", "م") and h < 12: h += 12
        if ap in ("am", "ص") and h == 12: h = 0
    return h


RX_DMON = __import__("re").compile(r"^(\d{1,2})[-/ .]([A-Za-z]{3,9})[-/ .,]+(\d{2,4})" + _T + "$")
_MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def parse_cell(v, dayfirst=True):
    """يرجع (date|None, time|None). v نص أو كائن تاريخ من Excel."""
    if isinstance(v, dt.datetime): return v.date(), v.time().replace(microsecond=0)
    if isinstance(v, dt.date): return v, None
    if isinstance(v, dt.time): return None, v.replace(microsecond=0)
    s = str(v).strip()
    if not s: return None, None
    if "T" in s: s = __import__("re").sub(r"(Z|[+-]\d\d:?\d\d)$", "", s)
    mm = RX_DMON.match(s)
    if mm and mm[2][:3].lower() in _MON:
        y = int(mm[3]); y += 2000 if y < 100 else 0
        try:
            return dt.date(y, _MON[mm[2][:3].lower()], int(mm[1])), (dt.time(_hour(mm[4], mm[7]), int(mm[5]), int(mm[6] or 0)) if mm[4] else None)
        except ValueError:
            return None, None
    m = RX_YMD.match(s)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        t = dt.time(_hour(m[4], m[7]), int(m[5]), int(m[6] or 0)) if m[4] else None
    else:
        m = RX_DMY.match(s)
        if m:
            a, b, y = int(m[1]), int(m[2]), int(m[3])
            if y < 100: y += 2000
            d, mo = (a, b) if dayfirst else (b, a)
            t = dt.time(_hour(m[4], m[7]), int(m[5]), int(m[6] or 0)) if m[4] else None
        else:
            m = RX_TIME.match(s)
            if m: return None, dt.time(_hour(m[1], m[4]), int(m[2]), int(m[3] or 0))
            return None, None
    try:
        return dt.date(y, mo, d), t
    except ValueError:
        return None, None


def _hnorm(s):
    import re
    s = str(s).strip().lower().translate(AR_DIGITS)
    s = s.replace("ـ", "")
    s = re.sub(r"[أإآ]", "ا", s).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"[\s_\-./\\():#]+", "", s)


_H_ID_EXACT = {"luid", "cunique", "id", "userid", "empid", "empno", "empnumber", "empcode", "employeeid", "employeeno", "employeenumber", "employeecode", "code", "no", "number",
               "enrollno", "enrollnumber", "enrollid", "acno", "badge", "badgenumber", "badgeno", "pin", "personid", "staffid", "staffno", "userno", "usernumber",
               "كود", "رقم", "الرقم", "الكود", "رقمالموظف", "كودالموظف", "رقمالبصمه", "كودالبصمه", "رقمالحضور", "رقمالعامل", "رقمالمستخدم", "رقمالعضويه", "رقمالقيد", "مسلسل"}
_H_BAD_ID = ("terminal", "device", "machine", "ماكينه", "جهاز", "ترمينال", "الماكينه")
_H_NAME = {"cname", "name", "empname", "employeename", "fullname", "staffname", "username", "الاسم", "اسم", "اسمالموظف", "الموظف", "اسمالعامل", "اسمالمستخدم", "الاسمالكامل"}
_H_DEPT = {"dept", "department", "deptname", "departmentname", "dep", "الاداره", "اداره", "القسم", "قسم", "اسمالاداره", "اسمالقسم", "الادارة"}
_H_DATE = {"cdate", "date", "day", "التاريخ", "تاريخ", "تاريخالحركه", "تاريخالبصمه", "checkdate", "logdate", "punchdate"}
_H_TIME = {"ctime", "time", "الوقت", "وقت", "الساعه", "الزمن", "checktime", "logtime", "punchtime", "وقتالبصمه", "وقتالحركه", "timein"}
_H_DT = {"datetime", "timestamp", "datetimeofpunch", "checkdatetime", "التاريخوالوقت", "تاريخووقت", "الوقتوالتاريخ", "logdatetime", "punchdatetime", "dateandtime"}
_H_IO = {"inout", "io", "state", "status", "direction", "punchtype", "checktype", "type", "نوعالحركه", "نوع", "الحاله", "حاله", "دخولخروج", "دخولوخروج", "حركه", "الحركه", "attstate", "inoutmode", "mode"}
_H_CARD = {"card", "cardno", "cardnumber", "cardid", "كارت", "الكارت", "رقمالكارت"}


def _hcats(h):
    n = _hnorm(h)
    c = set()
    if not n: return c
    if n in _H_DT: c.add("dt")
    if n in _H_DATE: c.add("date")
    if n in _H_TIME: c.add("time")
    if n in _H_NAME or (n.endswith("name") and "dept" not in n and "department" not in n) or (n.startswith("اسم") and n not in _H_DEPT and "اداره" not in n and "قسم" not in n): c.add("name")
    if n in _H_DEPT or "department" in n or "الاداره" in n or "القسم" in n: c.add("dept")
    if n in _H_IO: c.add("io")
    if n in _H_CARD: c.add("card")
    if n in _H_ID_EXACT or n.endswith(("employeeid", "empno", "userid", "empid", "employeeno")) or "رقمالموظف" in n or "كودالموظف" in n:
        if not any(b in n for b in _H_BAD_ID): c.add("id")
    return c


def _delim_name(d):
    return {",": "فاصلة (,)", ";": "فاصلة منقوطة (;)", "\t": "Tab", "|": "خط رأسي (|)", " ": "مسافات"}.get(d, "عمود واحد")


def _decode_bytes(data, force=None):
    if force:
        return data.decode(force, errors="replace"), force
    if data[:3] == b"\xef\xbb\xbf": return data[3:].decode("utf-8", errors="replace"), "UTF-8 (BOM)"
    if data[:2] == b"\xff\xfe": return data[2:].decode("utf-16-le", errors="replace"), "UTF-16 LE"
    if data[:2] == b"\xfe\xff": return data[2:].decode("utf-16-be", errors="replace"), "UTF-16 BE"
    head = data[:2000]
    if len(head) >= 8 and b"\x00" in head:
        ev = head[0::2].count(0); od = head[1::2].count(0)
        if od > len(head) * 0.3 and ev < od: return data.decode("utf-16-le", errors="replace"), "UTF-16 LE"
        if ev > len(head) * 0.3 and od < ev: return data.decode("utf-16-be", errors="replace"), "UTF-16 BE"
    try:
        return data.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1256"), "Windows-1256 (عربي)"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "Latin-1"


def _split_lines(txt, delim):
    import re
    if delim == " ":
        return [re.split(r"\s+", l.strip()) if l.strip() else [] for l in txt.split("\n")]
    return [r for r in csv.reader(io.StringIO(txt), delimiter=delim)]


def _pick_delim(txt, force=None):
    import re
    if force: return force
    lines = [l for l in txt.split("\n") if l.strip()][:80]
    best, bs = None, 1
    for dl in ("\t", ",", ";", "|"):
        try:
            cnts = [len(r) for r in csv.reader(lines, delimiter=dl)]
        except Exception:
            continue
        multi = [c for c in cnts if c >= 2]
        if not multi: continue
        mode = max(set(multi), key=multi.count)
        score = multi.count(mode) * (1 + min(mode, 6) * 0.01)
        if score > bs: best, bs = dl, score
    if best: return best
    toks = [len(re.split(r"\s+", l.strip())) for l in lines]
    multi = [c for c in toks if c >= 3]
    if len(multi) >= max(2, len(lines) // 2): return " "
    return ","


def read_table_ex(filename, data, enc=None, delim=None):
    n = filename.lower()
    info = {"encoding": "Excel", "delimiter": "", "eol": ""}
    if n.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for ws in wb.worksheets:
            t = [[_norm(x) for x in r] for r in ws.iter_rows(values_only=True)]
            t = [r if any(str(x) != "" for x in r) else [] for r in t]
            if any(t):
                info["lines"] = [" | ".join(str(x) for x in r) for r in t[:15]]
                return t, info
        raise ValueError("ملف Excel فاضي")
    if n.endswith(".xls"):
        raise ValueError("صيغة Excel القديمة (xls) مش مدعومة. افتح الملف في Excel واحفظه كـ xlsx أو CSV وجرب تاني.")
    if not data.strip(): raise ValueError("الملف فاضي")
    txt, info["encoding"] = _decode_bytes(data, enc)
    txt = txt.replace("\x00", "")
    info["eol"] = "Windows (CRLF)" if "\r\n" in txt else ("Mac (CR)" if "\r" in txt else "Unix (LF)")
    txt = txt.replace("\r\n", "\n").replace("\r", "\n")
    if not txt.strip(): raise ValueError("الملف فاضي")
    d = _pick_delim(txt, delim)
    info["delimiter"] = d
    info["delimiter_name"] = _delim_name(d)
    info["lines"] = [l for l in txt.split("\n")][:15]
    table = _split_lines(txt, d)
    table = [[_norm(x) for x in r] if any(str(x).strip() for x in r) else [] for r in table]
    return table, info


def read_table(filename, data):
    return read_table_ex(filename, data)[0]


def _is_date_header(t): return any(isinstance(x, (dt.datetime, dt.date)) for x in t)


def detect_layout(table, header_row=None):
    import re
    nz = [i for i, r in enumerate(table) if any(str(x) != "" for x in r)]
    if not nz: raise ValueError("الملف فاضي")
    def cnt(r): return sum(1 for x in r if str(x) != "")
    def parsable(r): return cnt(r) >= 2 and any(parse_cell(x)[0] for x in r)
    head_idx, data_start = None, nz[0]
    if header_row is not None:
        if header_row == 0:
            head_idx, data_start = None, nz[0]
        else:
            head_idx = min(max(header_row - 1, 0), len(table) - 1)
            data_start = head_idx + 1
    else:
        first = None
        for k, i in enumerate(nz[:80]):
            if parsable(table[i]):
                nxt = nz[k + 1] if k + 1 < len(nz) else None
                if nxt is None or parsable(table[nxt]) or k > 60:
                    first = k; break
        if first is not None:
            data_start = nz[first]
            width = max(2, cnt(table[data_start]) // 2)
            for k in range(first - 1, max(first - 9, -1), -1):
                r = table[nz[k]]
                if cnt(r) >= width and not any(parse_cell(x)[0] for x in r):
                    head_idx = nz[k]; break
        else:
            cand = None
            for i in nz[:40]:
                if len({c for h in table[i] for c in _hcats(h)}) >= 2: cand = i; break
            if cand is None:
                for i in nz[:40]:
                    r = table[i]
                    if cnt(r) >= 2 and not any(re.fullmatch(r"[\d.,:/\- ]+", str(x)) for x in r if str(x) != ""): cand = i; break
            if cand is not None: head_idx, data_start = cand, cand + 1
    start = data_start
    body_idx = [i for i in nz if i >= start][:300]
    ncol = max([len(table[i]) for i in body_idx] + ([len(table[head_idx])] if head_idx is not None else []) + [1])
    ncol = min(ncol, 200)
    pad = lambda r: (list(r) + [""] * ncol)[:ncol]
    rows_ = [pad(r) for r in table]
    head = [str(x) for x in rows_[head_idx]] if head_idx is not None else ["" for _ in range(ncol)]
    cats = [_hcats(h) for h in head]
    smp = [rows_[i] for i in body_idx]
    first_gt12 = second_gt12 = False
    for r in smp:
        for x in r:
            m = RX_DMY.match(str(x))
            if m:
                if int(m[1]) > 12: first_gt12 = True
                if int(m[2]) > 12: second_gt12 = True
    dayfirst = not (second_gt12 and not first_gt12)
    ambiguous = not first_gt12 and not second_gt12 and any(RX_DMY.match(str(x)) for r in smp[:50] for x in r)
    stat = []
    for j in range(ncol):
        vals = [r[j] for r in smp if str(r[j]) != ""]
        n = max(1, len(vals))
        pd = [parse_cell(v, dayfirst) for v in vals]
        stat.append({"dt": sum(1 for a, b in pd if a and b) / n, "date": sum(1 for a, b in pd if a and not b) / n,
                     "time": sum(1 for a, b in pd if b and not a) / n,
                     "int": sum(1 for v in vals if re.fullmatch(r"\d{1,12}", str(v))) / n,
                     "io": sum(1 for v in vals if str(v).strip().lower() in (IO_IN | IO_OUT) - {"0", "1"}) / n,
                     "ar": sum(1 for v in vals if re.search(r"[\u0600-\u06FF]", str(v)) and not str(v).strip().lower() in (IO_IN | IO_OUT)) / n,
                     "uniq": len(set(map(str, vals))), "n": len(vals)})
    m = {"id": None, "dt": None, "date": None, "time": None, "io": None, "name": None, "dept": None}
    for j in range(ncol):
        if stat[j]["dt"] > 0.6 and m["dt"] is None: m["dt"] = j
    if m["dt"] is None:
        for j in range(ncol):
            if stat[j]["date"] > 0.6 and m["date"] is None: m["date"] = j
        for j in range(ncol):
            if stat[j]["time"] > 0.6 and m["time"] is None and j != m["date"]: m["time"] = j
        if m["date"] is not None and m["time"] is None and "time" not in "".join("".join(c) for c in cats):
            pass
    used = {v for v in (m["dt"], m["date"], m["time"]) if v is not None}
    has_time_cols = bool(used)
    idc = [j for j in range(ncol) if j not in used and "id" in cats[j] and stat[j]["n"] and (stat[j]["int"] > 0.5 or stat[j]["uniq"] >= 0.8 * stat[j]["n"])]
    full = [j for j in idc if stat[j]["n"] >= 0.9 * max(1, len(smp)) and _hnorm(head[j]) in ("employeeid", "employeeno", "employeenumber", "employeecode", "empno", "empid", "رقمالموظف", "كودالموظف")]
    if full: m["id"] = full[0]
    elif idc: m["id"] = sorted(idc, key=lambda j: _hnorm(head[j]) != "luid")[0]
    if m["id"] is None and has_time_cols:
        cands = [j for j in range(ncol) if j not in used and stat[j]["int"] > 0.8 and stat[j]["io"] < 0.8 and not any(b in head[j].lower() for b in _H_BAD_ID)]
        if cands: m["id"] = cands[0]
        else:
            cands = [j for j in range(ncol) if j not in used and stat[j]["ar"] < 0.5 and stat[j]["n"] and stat[j]["uniq"] > 1]
            if cands: m["id"] = cands[0]
    if m["id"] is not None: used.add(m["id"])
    for j in range(ncol):
        if j in used: continue
        if m["io"] is None and (stat[j]["io"] > 0.8 or ("io" in cats[j] and 0 < stat[j]["uniq"] <= 8 and has_time_cols)):
            m["io"] = j
    used2 = used | ({m["io"]} if m["io"] is not None else set())
    for j in range(ncol):
        if j in used2: continue
        if "name" in cats[j] and m["name"] is None: m["name"] = j
    if m["name"] is None:
        for j in range(ncol):
            if j not in used2 and stat[j]["ar"] > 0.8 and m["name"] is None: m["name"] = j
    for j in range(ncol):
        if j not in used2 and j != m["name"] and "dept" in cats[j] and m["dept"] is None: m["dept"] = j
    if m["id"] is None and not has_time_cols and head_idx is not None:
        for j in range(ncol):
            if "card" in cats[j] and stat[j]["n"]: m["id"] = j; break
    names = [head[j] if head[j] else "عمود %d" % (j + 1) for j in range(ncol)]
    if m["dt"] is None and m["time"] is None and m["date"] is not None and head_idx is not None and sum(1 for c in cats if c) >= 2 and (m["id"] is not None or m["name"] is not None):
        kind = "master"
    elif m["dt"] is not None or m["date"] is not None:
        kind = "log" if m["id"] is not None else "unknown"
    elif head_idx is not None and (m["id"] is not None or m["name"] is not None) and sum(1 for c in cats if c) >= 2:
        kind = "master"
    else:
        kind = "unknown"
    return {"has_head": head_idx is not None, "head_idx": head_idx, "data_start": data_start, "names": names, "mapping": m,
            "dayfirst": dayfirst, "ambiguous": ambiguous, "ncol": ncol, "kind": kind}, rows_


def _uid(v):
    u = str(v).strip()
    if u.endswith(".0"): u = u[:-2]
    if u.isdigit(): u = u.lstrip("0") or "0"
    return u


def _clean_dept(v):
    v = str(v).strip()
    if not v or v.startswith("****") or "not assigned" in v.lower() or v in ("-", "--"): return ""
    return v


def _io_val(v):
    x = str(v).strip().lower()
    if x in IO_IN and x != "0": return "دخول"
    if x in IO_OUT and x != "1": return "خروج"
    return str(v).strip()


def parse_punches(table, layout, mapping, dayfirst):
    m = mapping
    out, bad = [], []
    if m.get("id") is None or (m.get("dt") is None and m.get("date") is None): return out, bad
    for n in range(layout["data_start"], len(table)):
        r = table[n]
        if not any(str(x) != "" for x in r): continue
        try:
            uid = _uid(r[m["id"]])
            if not uid: raise ValueError("رقم الموظف فاضي")
            if m.get("dt") is not None:
                d, t = parse_cell(r[m["dt"]], dayfirst)
                if d and t is None and m.get("time") is not None: t = parse_cell(r[m["time"]], dayfirst)[1]
            else:
                d = parse_cell(r[m["date"]], dayfirst)[0]
                t = parse_cell(r[m["time"]], dayfirst)[1] if m.get("time") is not None else None
            if not d: raise ValueError("تاريخ غير مفهوم: %s" % r[m["dt"] if m.get("dt") is not None else m["date"]])
            if t is None: raise ValueError("وقت غير موجود أو غير مفهوم")
            ts = dt.datetime.combine(d, t)
            if ts.year < 2000 or ts > dt.datetime.now() + dt.timedelta(days=2): raise ValueError("تاريخ غير منطقي: %s" % ts)
            io_ = _io_val(r[m["io"]]) if m.get("io") is not None else ""
            name = str(r[m["name"]]).strip() if m.get("name") is not None else ""
            out.append((uid, ts.strftime("%Y-%m-%d %H:%M:%S"), io_, name))
        except Exception as e:
            bad.append("سطر %d: %s" % (n + 1, e))
    return out, bad


def _mapping_from(meta, layout):
    m = dict(layout["mapping"])
    for k in m:
        if meta and k in (meta.get("mapping") or {}):
            v = meta["mapping"][k]
            m[k] = None if v in (None, "", -1, "-1") else int(v)
    return m


def import_preview(filename, data, meta=None):
    meta = meta or {}
    table, info = read_table_ex(filename, data, meta.get("encoding") or None, meta.get("delim") or None)
    return _preview_table(filename, table, info, meta)


def _preview_table(filename, table, info, meta):
    hr = meta.get("header_row")
    hr = None if hr in (None, "") else int(hr)
    layout, table = detect_layout(table, hr)
    m = _mapping_from(meta, layout)
    user_map = bool(meta.get("mapping"))
    dayfirst = layout["dayfirst"] if meta.get("dayfirst") in (None, "") else bool(meta["dayfirst"])
    kind = layout["kind"]
    if user_map:
        if m.get("id") is not None and (m.get("dt") is not None or m.get("date") is not None): kind = "log"
        elif m.get("id") is not None and not (m.get("dt") or m.get("date")) and meta.get("as_master"): kind = "master"
    out, bad = (parse_punches(table, layout, m, dayfirst) if kind == "log" else ([], []))
    base_rows = sum(1 for r in table[layout["data_start"]:] if any(str(x) != "" for x in r))
    res = {"filename": filename, "names": layout["names"], "mapping": m, "dayfirst": dayfirst, "ambiguous": layout["ambiguous"],
           "has_head": layout["has_head"], "header_row": (layout["head_idx"] + 1) if layout["head_idx"] is not None else 0,
           "data_start_row": layout["data_start"] + 1, "kind": kind, "encoding": info.get("encoding"), "delimiter": info.get("delimiter_name", ""),
           "delim_char": info.get("delimiter", ""), "eol": info.get("eol"), "lines": info.get("lines", []),
           "raw": [[("" if x is None else str(x)) for x in r] for r in [table[i] for i in range(len(table)) if any(str(x) != "" for x in table[i])][:8]],
           "total": base_rows, "valid": len(out), "new": 0, "duplicates": 0, "invalid": len(bad), "errors": bad[:6],
           "new_employees": 0, "range": None, "sample": [], "message": "", "master": None}
    if kind == "master":
        c = conn()
        known = {r[0] for r in c.execute("SELECT user_id FROM employees")}
        c.close()
        emps, seen = [], set()
        for n in range(layout["data_start"], len(table)):
            r = table[n]
            if not any(str(x) != "" for x in r): continue
            uid = _uid(r[m["id"]]) if m.get("id") is not None else ""
            if not uid or uid in seen: continue
            seen.add(uid)
            emps.append((uid, str(r[m["name"]]).strip() if m.get("name") is not None else "", _clean_dept(r[m["dept"]]) if m.get("dept") is not None else ""))
        new = [e for e in emps if e[0] not in known]
        res["master"] = {"count": len(emps), "new": len(new), "existing": len(emps) - len(new),
                         "sample": [{"id": e[0], "name": e[1], "dept": e[2]} for e in new[:12]]}
        res["valid"] = 0
        res["message"] = ("الملف ده شكله بيانات موظفين (أرقام وأسماء%s) مش سجل حضور وانصراف، لأن مفيش فيه عمود تاريخ أو وقت للبصمة. "
                          "ينفع تستورد منه الموظفين (%d موظف، %d جديد) بالزرار تحت، لكن ده مش هيضيف أي بصمات. "
                          "عشان تجيب البصمات لازم تصدّر ملف سجل الحركات (Log / Attendance) من UNIS أو من الماكينة. رقم الموظف المستخدم من عمود: %s (الأصفار على الشمال بتتشال، يعني 00000012 يبقى 12)." % (" والإدارات" if any(e[2] for e in emps) else "", len(emps), len(new), layout["names"][m["id"]] if m.get("id") is not None else "-"))
        return res, new if False else emps
    if kind == "unknown":
        miss = []
        if m.get("id") is None: miss.append("رقم الموظف")
        if m.get("dt") is None and m.get("date") is None: miss.append("التاريخ والوقت")
        res["message"] = ("ما قدرتش أعرف أعمدة الملف تلقائيا (ناقص: %s). شوف أول أسطر الملف تحت: لو العناوين في صف تاني اكتب رقمه في (صف العناوين) وأعد التحليل، "
                          "أو اختار الأعمدة بإيدك. لو الملف مفيهوش تاريخ ووقت لكل بصمة يبقى مش سجل حضور." % "، ".join(miss))
        return res, []
    existing = set()
    if out:
        lo, hi = min(o[1] for o in out), max(o[1] for o in out)
        c = conn()
        existing = {(r[0], r[1]) for r in c.execute("SELECT user_id, ts FROM punches WHERE ts>=? AND ts<=?", (lo, hi))}
        known = {r[0] for r in c.execute("SELECT user_id FROM employees")}
        c.close()
    else:
        known = set()
    seen, new, dup = set(), [], 0
    for o in out:
        k = (o[0], o[1])
        if k in existing or k in seen: dup += 1
        else: new.append(o)
        seen.add(k)
    res.update({"new": len(new), "duplicates": dup, "new_employees": len({o[0] for o in new} - known),
                "range": [min(o[1] for o in out), max(o[1] for o in out)] if out else None,
                "sample": [{"id": o[0], "name": o[3], "ts": o[1], "io": o[2]} for o in new[:15]]})
    if not out and bad:
        res["message"] = ("كل الأسطر فيها مشكلة، غالبا صف العناوين أو أعمدة التاريخ/الرقم محددة غلط. راجع (صف العناوين) والأعمدة تحت. "
                          "ملحوظة: عرضت أول %d أمثلة بس." % len(res["errors"]))
    elif bad:
        res["message"] = "في %d سطر مش مفهوم وهيتجاهلوا، والباقي سليم." % len(bad)
    return res, new


def import_commit(filename, data, meta=None):
    pv, new = import_preview(filename, data, meta)
    return _commit_preview(pv, new, meta)


def _commit_preview(pv, new, meta):
    if pv["kind"] == "master":
        if not (meta or {}).get("master"): raise ValueError("الملف ده بيانات موظفين مش حركات. اضغط (استيراد الموظفين) لو عايز تضيفهم.")
        c = conn(); added = upd = 0
        dmap = {r[1]: r[0] for r in c.execute("SELECT id, name FROM departments")}
        for uid, name, dept in new:
            did = None
            if dept:
                if dept not in dmap:
                    dmap[dept] = c.execute("INSERT INTO departments(name) VALUES(?)", (dept,)).lastrowid
                did = dmap[dept]
            ex = c.execute("SELECT name, dept_id FROM employees WHERE user_id=?", (uid,)).fetchone()
            if ex is None:
                c.execute("INSERT INTO employees(user_id,name,dept_id) VALUES(?,?,?)", (uid, name or uid, did)); added += 1
            else:
                if name and ex[0] != name: c.execute("UPDATE employees SET name=? WHERE user_id=?", (name, uid)); upd += 1
                if did and not ex[1]: c.execute("UPDATE employees SET dept_id=? WHERE user_id=?", (did, uid))
        c.commit(); c.close()
        return {"ok": True, "added": 0, "message": "تم استيراد الموظفين: %d جديد و%d اتحدّث اسمهم (الموجودين اتحدّثوا ومااتكرروش). (مفيش بصمات اتضافت)." % (added, upd)}
    if pv["kind"] != "log": raise ValueError("مقدرتش أعرف أعمدة الملف. حدد صف العناوين والأعمدة وأعد التحليل.")
    dev = int((meta or {}).get("device_id") or 0)
    c = conn()
    src = str((meta or {}).get("source") or "").strip()
    if not src:
        if dev > 0:
            r0 = c.execute("SELECT name FROM devices WHERE id=?", (dev,)).fetchone()
            src = r0[0] if r0 else SRC_UNKNOWN
        else:
            src = SRC_FILE
    added = 0
    for uid, ts, io_, name in new:
        added += _ins_punch(c, uid, ts, dev, io_, src)[0]
        c.execute("INSERT OR IGNORE INTO employees(user_id,name) VALUES(?,?)", (uid, name or uid))
        if name: c.execute("UPDATE employees SET name=? WHERE user_id=? AND (name IS NULL OR name='' OR name=user_id)", (name, uid))
    c.commit(); c.close()
    msg = "تم استيراد %d حركة جديدة. تم تجاهل %d مكررة موجودة بالفعل و%d سطر فيه مشكلة. موظفين جدد: %d." % (added, pv["duplicates"], pv["invalid"], pv["new_employees"])
    return {"ok": True, "message": msg, "added": added}


def backup_now():
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    pre = "demo" if is_demo() else "real"
    name = "%s-%s.db" % (pre, stamp)
    n = 1
    while os.path.exists(os.path.join(BACKUPS, name)):
        name = "%s-%s-%d.db" % (pre, stamp, n); n += 1
    dst = os.path.join(BACKUPS, name)
    src = sqlite3.connect(db_path()); out = sqlite3.connect(dst)
    src.backup(out); out.close(); src.close()
    return name


def list_backups():
    pre = "demo-" if is_demo() else "real-"
    res = []
    for f in sorted(os.listdir(BACKUPS), reverse=True):
        if f.startswith(pre) and f.endswith(".db"):
            st = os.stat(os.path.join(BACKUPS, f))
            res.append({"name": f, "size": st.st_size, "time": dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")})
    return res


def restore_backup(name, src="local"):
    if os.path.basename(name) != name or not name.endswith(".db"): raise ValueError("اسم نسخة غير صحيح")
    pre = "demo-" if is_demo() else "real-"
    if not name.startswith(pre): raise ValueError("النسخة دي من الوضع التاني (تجريبي/حقيقي)")
    if src == "bk2":
        d = bk2_dir()
        if not d: raise ValueError("مفيش مجلد نسخة إضافية متسجل")
        src_path = os.path.join(d, name)
    else:
        src_path = os.path.join(BACKUPS, name)
    if not os.path.exists(src_path): raise ValueError("النسخة مش موجودة في المكان ده")
    chk = sqlite3.connect(src_path)
    try: chk.execute("SELECT count(*) FROM punches").fetchone()
    except Exception: chk.close(); raise ValueError("ملف النسخة تالف")
    safety = backup_now()  # نسخة أمان من الحالة الحالية قبل الاستعادة
    dst = sqlite3.connect(db_path())
    chk.backup(dst); dst.close(); chk.close()
    conn().close()
    return safety


# ---------------- نسخة احتياطية تلقائية كل يوم ----------------
BACKUP_KEEP = 30


_LOG_DB = [True]


def _log(msg):
    """كل حركة بتتكتب في سجل النظام جوه البرنامج (وكمان على الشاشة السودة)."""
    try:
        print(msg)
        sys.stdout.flush()
    except Exception:
        pass
    try:
        if _LOG_DB[0]:
            c = conn()
            c.execute("INSERT INTO sys_log(at,msg) VALUES(?,?)",
                      (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), str(msg)[:500]))
            n = c.execute("SELECT count(*) FROM sys_log").fetchone()[0]
            if n > 20000:
                c.execute("DELETE FROM sys_log WHERE id <= ?", (n - 15000,))
            c.commit()
            c.close()
    except Exception:
        pass


def list_syslog(n=300, q=""):
    c = conn()
    if q:
        rr = c.execute("SELECT * FROM sys_log WHERE msg LIKE ? ORDER BY id DESC LIMIT ?", ("%" + q + "%", int(n))).fetchall()
    else:
        rr = c.execute("SELECT * FROM sys_log ORDER BY id DESC LIMIT ?", (int(n),)).fetchall()
    c.close()
    return [dict(x) for x in rr]


def _set_kv(k, v):
    c = conn()
    c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, str(v)))
    c.commit(); c.close()


def _get_kv(k, d=""):
    r = rows("SELECT v FROM settings WHERE k=?", (k,))
    return r[0]["v"] if r else d


def _bk_pref():
    return "demo-" if is_demo() else "real-"


def prune_backups(keep=BACKUP_KEEP):
    """بيسيب آخر keep نسخة بس ويمسح الأقدم."""
    pre = _bk_pref()
    try:
        names = sorted([f for f in os.listdir(BACKUPS) if f.startswith(pre) and f.endswith(".db")], reverse=True)
    except Exception:
        return 0
    n = 0
    for f in names[keep:]:
        try:
            os.remove(os.path.join(BACKUPS, f)); n += 1
        except Exception:
            pass
    return n


def bk2_dir():
    return _get_kv("bk2_dir", "")


def _bk2_check(path):
    """يتأكد إن المسار موجود وقابل للكتابة (وبيعمله لو مش موجود)."""
    p = (path or "").strip().strip('"').strip()
    if not p:
        return ""
    ok_form = (p.startswith("\\\\") and len(p) > 2) or p.startswith("/") or (len(p) > 2 and p[1] == ":" and p[2] in "\\/")
    if not ok_form:
        raise ValueError("اكتب مسار كامل، مثال: E:\\AttendanceBackups أو \\\\PC-NAME\\Backups أو Z:\\Backups")
    try:
        os.makedirs(p, exist_ok=True)
    except OSError as e:
        raise ValueError("مقدرتش أفتح المجلد ده: %s (%s). اتأكد إن الهارد أو الشبكة متوصلة." % (p, e))
    if not os.path.isdir(p):
        raise ValueError("المسار ده مش مجلد: %s" % p)
    try:
        test = os.path.join(p, ".write-test.tmp")
        with open(test, "w") as f:
            f.write("ok")
        os.remove(test)
    except OSError as e:
        raise ValueError("المجلد موجود بس مش قادر أكتب فيه: %s (%s)" % (p, e))
    return p


def set_bk2_dir(path):
    """يحفظ مجلد النسخة الإضافية بعد التحقق منه."""
    p = _bk2_check(path)
    _set_kv("bk2_dir", p)
    _set_kv("bk2_err", ""); _set_kv("bk2_err_at", "")
    return p


def bk2_list():
    """النسخ الموجودة في المجلد الإضافي (لو متاح)."""
    d = bk2_dir()
    if not d:
        return []
    pre = _bk_pref()
    try:
        names = [f for f in os.listdir(d) if f.startswith(pre) and f.endswith(".db")]
    except Exception:
        return []
    res = []
    for f in sorted(names, reverse=True):
        try:
            st = os.stat(os.path.join(d, f))
            res.append({"name": f, "size": st.st_size, "time": dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")})
        except Exception:
            pass
    return res


def prune_bk2(keep=BACKUP_KEEP):
    d = bk2_dir()
    if not d:
        return 0
    pre = _bk_pref()
    try:
        names = sorted([f for f in os.listdir(d) if f.startswith(pre) and f.endswith(".db")], reverse=True)
    except Exception:
        return 0
    n = 0
    for f in names[keep:]:
        try:
            os.remove(os.path.join(d, f)); n += 1
        except Exception:
            pass
    return n


def bk2_copy(name):
    """ينسخ نسخة محلية (اتاخدت بـ SQLite backup API) للمجلد الإضافي."""
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    d = bk2_dir()
    if not d:
        return {"ok": True, "skipped": "nopath"}
    src = os.path.join(BACKUPS, name)
    try:
        if not os.path.exists(src):
            raise ValueError("النسخة المحلية مش موجودة")
        os.makedirs(d, exist_ok=True)
        shutil.copy2(src, os.path.join(d, name))
        rm = prune_bk2()
        _set_kv("bk2_last", now); _set_kv("bk2_name", name)
        _set_kv("bk2_err", ""); _set_kv("bk2_err_at", "")
        _log("[BACKUP2 %s] نسخة في المجلد الإضافي: %s (اتمسح %d قديمة)" % (now, name, rm))
        return {"ok": True, "name": name, "removed": rm, "time": now}
    except Exception as e:
        msg = str(e) or e.__class__.__name__
        _set_kv("bk2_err", msg); _set_kv("bk2_err_at", now)
        _log("[BACKUP2 %s] فشل النسخ للمجلد الإضافي: %s" % (now, msg))
        return {"ok": False, "error": msg, "time": now}


def auto_backup_once(force=False):
    """نسخة واحدة كل يوم. لو نسخة النهاردة موجودة مبيعملش حاجة."""
    today = dt.date.today().isoformat().replace("-", "")
    pre = _bk_pref()
    try:
        names = os.listdir(BACKUPS)
    except Exception:
        names = []
    if not force and any(f.startswith(pre) and f[len(pre):len(pre) + 8] == today for f in names):
        return {"ok": True, "skipped": "done"}
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        if not os.path.exists(db_path()):
            raise ValueError("ملف قاعدة البيانات مش موجود لسه")
        os.makedirs(BACKUPS, exist_ok=True)
        name = backup_now()
        rm = prune_backups()
        _set_kv("bk_last", now); _set_kv("bk_name", name)
        _set_kv("bk_err", ""); _set_kv("bk_err_at", "")
        _log("[BACKUP %s] نسخة تلقائية: %s (اتمسح %d نسخة قديمة)" % (now, name, rm))
        second = bk2_copy(name)
        return {"ok": True, "name": name, "removed": rm, "time": now, "secondary": second}
    except Exception as e:
        msg = str(e) or e.__class__.__name__
        _set_kv("bk_err", msg); _set_kv("bk_err_at", now)
        _log("[BACKUP %s] فشل النسخ التلقائي: %s" % (now, msg))
        return {"ok": False, "error": msg, "time": now}


def backup_status():
    pre = _bk_pref()
    today = dt.date.today().isoformat().replace("-", "")
    try:
        names = [f for f in os.listdir(BACKUPS) if f.startswith(pre) and f.endswith(".db")]
    except Exception:
        names = []
    newest = ""
    try:
        if names:
            nf = max(names, key=lambda f: os.path.getmtime(os.path.join(BACKUPS, f)))
            newest = dt.datetime.fromtimestamp(os.path.getmtime(os.path.join(BACKUPS, nf))).strftime("%Y-%m-%d %H:%M")
    except Exception:
        newest = ""
    b2 = bk2_dir()
    b2names = []
    b2newest = ""
    if b2:
        try:
            b2names = [f for f in os.listdir(b2) if f.startswith(pre) and f.endswith(".db")]
            if b2names:
                nf = max(b2names, key=lambda f: os.path.getmtime(os.path.join(b2, f)))
                b2newest = dt.datetime.fromtimestamp(os.path.getmtime(os.path.join(b2, nf))).strftime("%Y-%m-%d %H:%M")
        except Exception:
            b2names = []
    return {"last": _get_kv("bk_last") or newest, "auto_last": _get_kv("bk_last"), "newest": newest,
            "name": _get_kv("bk_name"), "count": len(names),
            "today_done": any(f[len(pre):len(pre) + 8] == today for f in names),
            "error": _get_kv("bk_err"), "error_at": _get_kv("bk_err_at"),
            "keep": BACKUP_KEEP, "dir": BACKUPS,
            "bk2_dir": b2, "bk2_last": _get_kv("bk2_last") or b2newest, "bk2_newest": b2newest,
            "bk2_count": len(b2names), "bk2_error": _get_kv("bk2_err"), "bk2_error_at": _get_kv("bk2_err_at")}


def auto_backup_loop():
    """خيط شغال مع البرنامج: بيضمن نسخة واحدة كل يوم من غير أي تدخل."""
    try: time.sleep(6)
    except Exception: pass
    while True:
        try: auto_backup_once()
        except Exception as e: _log("[BACKUP] خطأ غير متوقع: %s" % e)
        try: time.sleep(1800)
        except Exception: return


def lan_ip():
    """عنوان الجهاز على شبكة المكتب (عشان المستخدم التاني يفتح من جهازه)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.4)
        try:
            s.connect(("8.8.8.8", 80))
        except Exception:
            s.connect(("10.0.0.1", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."): return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        return "" if ip.startswith("127.") else ip
    except Exception:
        return ""


PUNCH_COLS = ["رقم الموظف", "الاسم", "الإدارة", "التاريخ", "الوقت", "التحقق", "المصدر"]


def _punch_rows(d1, d2, dept=None, source=None):
    q = ("SELECT p.user_id, e.name, d.name AS dept, p.ts, COALESCE(p.verify,'') AS v, COALESCE(p.source,?) AS src FROM punches p LEFT JOIN employees e ON e.user_id=p.user_id "
         "LEFT JOIN departments d ON d.id=e.dept_id WHERE p.ts>=? AND p.ts<?")
    args = [SRC_UNKNOWN, d1.isoformat(), (d2 + dt.timedelta(days=1)).isoformat()]
    if dept == "none": q += " AND e.dept_id IS NULL"
    elif dept not in (None, "", "all"): q += " AND e.dept_id=?"; args.append(int(dept))
    if source: q += " AND COALESCE(p.source,?) = ?"; args += [SRC_UNKNOWN, source]
    r = rows(q + " ORDER BY p.ts", args)
    return [[x["user_id"], x["name"] or "", x["dept"] or "", x["ts"][:10], x["ts"][11:], verify_of(x["v"]), x["src"]] for x in r]


def retag_unknown(source):
    """يعيّن مصدر للحركات اللي مصدرها مش معروف (استيراد ملف من نسخة قديمة)."""
    src = str(source or "").strip()
    if not src: raise ValueError("اختار المصدر الأول")
    c = conn()
    n = c.execute("UPDATE punches SET source=? WHERE source IS NULL OR source=?", (src, SRC_UNKNOWN)).rowcount
    c.commit(); c.close()
    return n


# ---------------- تعديل البصمات (المدير فقط) ----------------
def _ts(day, time):
    """يجمّع التاريخ والوقت في نفس صيغة البصمات 2026-12-05 08:12:00."""
    day = str(day or "").strip()
    try: d = dt.date.fromisoformat(day)
    except Exception: raise ValueError("التاريخ مش صحيح")
    t = str(time or "").strip()
    if t.count(":") == 1: t += ":00"
    try: tt = dt.datetime.strptime(t, "%H:%M:%S")
    except Exception: raise ValueError("الوقت لازم يكون بصيغة 08:00")
    return "%s %s" % (d.isoformat(), tt.strftime("%H:%M:%S"))


def _minute_window(ts):
    """بداية ونهاية الدقيقة اللي فيها البصمة، عشان المقارنة تبقى بالدقيقة زي الشاشة."""
    m0 = dt.datetime.strptime(ts[:16], "%Y-%m-%d %H:%M")
    return m0.strftime("%Y-%m-%d %H:%M:%S"), (m0 + dt.timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")


def _punch_one(c, pid):
    r = c.execute("SELECT p.pid, p.user_id, p.ts, p.device_id, COALESCE(p.source,?) AS src, p.io, COALESCE(p.verify,'') AS verify, e.name AS emp "
                  "FROM punches p LEFT JOIN employees e ON e.user_id=p.user_id WHERE p.pid=?", (SRC_UNKNOWN, int(pid))).fetchone()
    if not r: raise ValueError("البصمة مش موجودة، اعمل تحديث للصفحة وجرب تاني")
    return dict(r)


def _log_punch(c, who, action, pid, user_id, emp, day, old_ts="", new_ts="", old_src="", new_src="", old_v="", new_v=""):
    c.execute("INSERT INTO punch_log(at,who,action,pid,user_id,emp,day,old_ts,new_ts,old_src,new_src,old_v,new_v) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), who or "-", action, int(pid), user_id,
               emp or user_id, day or "", old_ts or "", new_ts or "", old_src or "", new_src or "", old_v or "", new_v or ""))


def day_punches(user_id, day):
    """بصمات موظف في يوم واحد + ملخص اليوم من نفس حساب التقارير."""
    uid = str(user_id or "").strip()
    try: d = dt.date.fromisoformat(str(day or "").strip())
    except Exception: raise ValueError("اختار التاريخ الأول")
    c = conn()
    e = c.execute("SELECT e.user_id, e.name, COALESCE(d.name,'-') AS dept FROM employees e "
                  "LEFT JOIN departments d ON d.id=e.dept_id WHERE e.user_id=?", (uid,)).fetchone()
    sh = shift_of(uid, c)
    night = bool(sh and is_night(sh["start"], sh["end"]))
    lo = (d - dt.timedelta(days=1)).isoformat() if night else d.isoformat()
    hi = (d + dt.timedelta(days=2)).isoformat() if night else (d + dt.timedelta(days=1)).isoformat()
    pr = [dict(x) for x in c.execute(
        "SELECT p.pid, p.ts, p.device_id, COALESCE(p.source,?) AS src, p.io, COALESCE(p.verify,'') AS verify, p.vcode, COALESCE(dv.name,'') AS dev "
        "FROM punches p LEFT JOIN devices dv ON dv.id=p.device_id WHERE p.user_id=? AND p.ts>=? AND p.ts<? ORDER BY p.ts",
        (SRC_UNKNOWN, uid, lo, hi))]
    touched = {}
    for x in c.execute("SELECT pid, action FROM punch_log ORDER BY id"):
        touched[x[0]] = x[1]
    c.close()
    out = []
    for p in pr:
        ad = attendance_day(uid, p["ts"], sh)
        if ad != d: continue
        out.append({"pid": p["pid"], "ts": p["ts"], "date": p["ts"][:10], "time": p["ts"][11:16],
                    "source": p["src"], "device": p["dev"] or "-", "io": p["io"] or "",
                    "verify": verify_of(p["verify"]), "vcode": p["vcode"],
                    "sday": ad.isoformat(), "next_day": ad.isoformat() != p["ts"][:10],
                    "edited": p["pid"] in touched, "act": touched.get(p["pid"], ""), "seq": len(out) + 1})
    sm = None
    try:
        for r in compute(d, d):
            if r["user_id"] == uid:
                sm = {"in": r["in"] or "-", "out": r["out"] or "-", "status": r["status"], "kind": r["kind"],
                      "late": r["late"], "early": r["early"], "worked": fmt_dur(r["worked"])}
                break
    except Exception:
        sm = None
    srcs = []
    for s0 in list_sources():
        if s0["source"] not in srcs: srcs.append(s0["source"])
    if SRC_MANUAL not in srcs: srcs.append(SRC_MANUAL)
    return {"user_id": uid, "name": (e["name"] if e else "") or uid, "dept": (e["dept"] if e else "-"),
            "date": d.isoformat(), "punches": out, "summary": sm, "sources": srcs, "exists": bool(e), "verifies": VERIFY_KINDS,
            "night": night, "shift": ((sh["start"] + " - " + sh["end"]) if sh else ""),
            "shift_name": (sh["start"] + " ← " + sh["end"] + " (اليوم التالي)") if night else ((sh["start"] + " - " + sh["end"]) if sh else "")}


def punch_save(d0):
    """تعديل بصمة موجودة: الوقت و/أو المصدر. المصدر لوحده بيتغير، الماكينة صاحبة البصمة بتفضل زي ما هي."""
    pid = int(d0.get("pid") or 0)
    new_ts = _ts(d0.get("date"), d0.get("time"))
    who = str(d0.get("who") or "-")
    c = conn()
    old = _punch_one(c, pid)
    src = old["src"] if d0.get("source") is None else (str(d0.get("source") or "").strip() or SRC_UNKNOWN)
    io_ = old["io"] if d0.get("io") is None else (str(d0.get("io") or "").strip() or None)
    old_v = verify_of(old.get("verify"))
    new_v = old_v if d0.get("verify") is None else verify_of(d0.get("verify"))
    if old["ts"][:16] == new_ts[:16] and (old["src"] or "") == src and (old["io"] or "") == (io_ or "") and old_v == new_v:
        c.close(); return {"ok": True, "changed": False, "message": "مفيش أي تغيير في البصمة دي."}
    lo, hi = _minute_window(new_ts)
    dup = c.execute("SELECT pid FROM punches WHERE user_id=? AND ts>=? AND ts<? AND pid<>?",
                    (old["user_id"], lo, hi, pid)).fetchone()
    if dup:
        c.close()
        raise ValueError("فيه بصمة تانية لنفس الموظف في نفس الوقت (%s). عدّل وقتها أو امسحها الأول." % new_ts[11:16])
    c.execute("UPDATE punches SET ts=?, source=?, io=?, verify=? WHERE pid=?",
              (new_ts, src, io_, (None if new_v == VERIFY_UNKNOWN else new_v), pid))
    _log_punch(c, who, "edit", pid, old["user_id"], old["emp"], new_ts[:10], old["ts"], new_ts, old["src"], src, old_v, new_v)
    c.commit(); c.close()
    det = "%s (%s): %s -> %s" % (old["emp"] or old["user_id"], old["user_id"], old["ts"], new_ts)
    if (old["src"] or "") != src: det += " | المصدر: %s -> %s" % (old["src"] or SRC_UNKNOWN, src)
    if old_v != new_v: det += " | التحقق: %s -> %s" % (old_v, new_v)
    return {"ok": True, "changed": True, "pid": pid, "old": old["ts"], "new": new_ts, "detail": det,
            "message": "تم تعديل البصمة: %s → %s" % (old["ts"][11:16], new_ts[11:16])}


def punch_add(d0):
    """إضافة بصمة ناقصة. الماكينة بتتسجل صفر والمصدر اللي يختاره (افتراضي: إدخال يدوي)."""
    uid = str(d0.get("user_id") or "").strip()
    if not uid: raise ValueError("اختار الموظف الأول")
    ts = _ts(d0.get("date"), d0.get("time"))
    dev = int(d0.get("device_id") or 0)
    src = str(d0.get("source") or "").strip()
    io_ = str(d0.get("io") or "").strip() or None
    who = str(d0.get("who") or "-")
    c = conn()
    e = c.execute("SELECT name FROM employees WHERE user_id=?", (uid,)).fetchone()
    if not e:
        c.close(); raise ValueError("الموظف رقم %s مش موجود في قائمة الموظفين. ضيفه الأول من (الموظفين)." % uid)
    if dev:
        dv = c.execute("SELECT name FROM devices WHERE id=?", (dev,)).fetchone()
        if not dv:
            c.close(); raise ValueError("الماكينة رقم %s مش موجودة، اختار ماكينة تانية." % dev)
        src = src or dv["name"]
    src = src or SRC_MANUAL
    lo, hi = _minute_window(ts)
    dup = c.execute("SELECT pid FROM punches WHERE user_id=? AND ts>=? AND ts<?", (uid, lo, hi)).fetchone()
    if dup:
        c.close(); raise ValueError("فيه بصمة للموظف ده في نفس الدقيقة (%s) بالفعل. لو عايز تعدلها، عدّلها من السطر بتاعها فوق." % ts[11:16])
    v = d0.get("verify")
    v = None if v in (None, "") else verify_of(v)
    n, pid = _ins_punch(c, uid, ts, dev, io_, src, v, None)
    if not n:
        c.close(); raise ValueError("مقدرتش أضيف الحركة، فيه حركة زيها بالفعل.")
    _log_punch(c, who, "add", pid, uid, e["name"], ts[:10], "", ts, "", src, "", (v or ""))
    c.commit(); c.close()
    kind = {"in": "حضور", "out": "انصراف", "cont": "استمرار"}.get(io_ or "", "")
    sd = attendance_day(uid, ts).isoformat()
    extra = "" if sd == ts[:10] else " (هتتحسب على يوم %s لأن ورديته ليلية)" % sd
    return {"ok": True, "pid": pid, "ts": ts, "source": src, "sday": sd,
            "detail": "%s (%s): إضافة حركة %s%s | الماكينة: %s" % (e["name"] or uid, uid, ts, (" - " + kind) if kind else "", src),
            "message": "تمت إضافة حركة %s %s%s (ماكينة: %s).%s" % (ts[:10], ts[11:16], (" - " + kind) if kind else "", src, extra)}


def punch_delete(d0):
    pid = int(d0.get("pid") or 0)
    who = str(d0.get("who") or "-")
    c = conn()
    old = _punch_one(c, pid)
    c.execute("DELETE FROM punches WHERE pid=?", (pid,))
    _log_punch(c, who, "delete", pid, old["user_id"], old["emp"], old["ts"][:10], old["ts"], "", old["src"], "")
    c.commit(); c.close()
    return {"ok": True,
            "detail": "%s (%s): مسح بصمة %s | المصدر: %s" % (old["emp"] or old["user_id"], old["user_id"], old["ts"], old["src"] or SRC_UNKNOWN),
            "message": "تم مسح بصمة %s %s." % (old["ts"][:10], old["ts"][11:16])}


def punch_log_rows(n=80):
    return rows("SELECT id, at, who, action, pid, user_id, emp, day, old_ts, new_ts, old_src, new_src "
                "FROM punch_log ORDER BY id DESC LIMIT ?", (int(n),))


def export_punches(path, d1, d2, dept=None, source=None):
    data = _punch_rows(d1, d2, dept, source)
    t = "حركات الموظفين من %s إلى %s" % (d1, d2) + (" - المصدر: " + source if source else "")
    write_xlsx(path, [("حركات الموظفين", t, PUNCH_COLS, data, None)])
    return len(data)


def _sheet_name(s, used=None):
    for ch in '[]:*?/\\':
        s = (s or "").replace(ch, "-")
    s = (s or "مصدر").strip()[:31] or "مصدر"
    if used is not None:
        base, n = s, 2
        while s in used:
            s = (base[:28] + " %d" % n); n += 1
        used.add(s)
    return s


def export_by_source(path, d1, d2, dept=None):
    """ملف إكسل واحد: ورقة الكل + ورقة لكل مصدر، كلها لنفس الفترة ونفس الإدارة."""
    allrows = _punch_rows(d1, d2, dept, None)
    sheets = [("الكل", "حركات كل المصادر من %s إلى %s" % (d1, d2), PUNCH_COLS, allrows, None)]
    used = {"الكل"}
    n = 0
    for s in list_sources():
        if not s["n"]: continue
        data = _punch_rows(d1, d2, dept, s["source"])
        if not data: continue
        sheets.append((_sheet_name(s["source"], used), "حركات %s من %s إلى %s" % (s["source"], d1, d2), PUNCH_COLS, data, None))
        n += len(data)
    write_xlsx(path, sheets)
    return n


# ---------------- Excel ----------------
def write_xlsx(path, sheets):
    import xlsxwriter
    wb = xlsxwriter.Workbook(path)
    logo = os.path.join(BASE, "logo.png")
    base = {"font_name": "Arial", "font_size": 11, "border": 1, "valign": "vcenter"}
    f_cell = wb.add_format(dict(base, align="center"))
    f_name = wb.add_format(dict(base, align="right"))
    f_head = wb.add_format(dict(base, bold=True, font_color="#FFFFFF", bg_color="#1F3A5F", align="center", text_wrap=True))
    f_org = wb.add_format({"font_name": "Arial", "bold": True, "font_size": 16, "align": "center", "valign": "vcenter", "font_color": "#1F3A5F"})
    f_title = wb.add_format({"font_name": "Arial", "bold": True, "font_size": 13, "align": "center", "valign": "vcenter"})
    f_sub = wb.add_format({"font_name": "Arial", "font_size": 10, "align": "center", "valign": "vcenter", "font_color": "#555555"})
    f_tot = wb.add_format(dict(base, bold=True, align="center", bg_color="#DCE6F1", top=2))
    f_tot_n = wb.add_format(dict(base, bold=True, align="right", bg_color="#DCE6F1", top=2))
    kf = {}
    for k, col in {"absent": "#FFD6D6", "off": "#EEEEEE", "single": "#FFF2CC"}.items():
        kf[k] = (wb.add_format(dict(base, align="center", bg_color=col)), wb.add_format(dict(base, align="right", bg_color=col)))
    for name, title, cols, rws, kinds in sheets:
        ws = wb.add_worksheet(name)
        ws.right_to_left()
        n = len(cols)
        ws.set_row(0, 30); ws.set_row(1, 24); ws.set_row(2, 20); ws.set_row(3, 12); ws.set_row(4, 34)
        if n > 1:
            ws.merge_range(0, 0, 0, n - 1, ORG, f_org); ws.merge_range(1, 0, 1, n - 1, title, f_title)
            ws.merge_range(2, 0, 2, n - 1, "تاريخ الإصدار: " + dt.datetime.now().strftime("%Y-%m-%d %H:%M"), f_sub)
        if os.path.exists(logo):
            ws.insert_image(0, 0, logo, {"x_scale": 0.145, "y_scale": 0.145, "x_offset": 4, "y_offset": 3, "object_position": 3})
        for j, h in enumerate(cols): ws.write(4, j, h, f_head)
        for i, r in enumerate(rws):
            for j, v in enumerate(r):
                isname = cols[j] in ("الاسم", "الإدارة")
                if kinds and kinds[i] == "total":
                    fmt = f_tot_n if isname else f_tot
                else:
                    fmt = kf[kinds[i]][1 if isname else 0] if kinds and kinds[i] in kf else (f_name if isname else f_cell)
                ws.write(5 + i, j, v, fmt)
        for j, h in enumerate(cols):
            mx = max([len(str(h))] + [len(str(r[j])) for r in rws[:500]]) if rws else len(str(h))
            ws.set_column(j, j, min(max(9, mx * 1.3 + 3), 45))
        ws.freeze_panes(5, 0)
        ws.set_landscape(); ws.set_paper(9); ws.fit_to_pages(1, 0); ws.repeat_rows(4, 4)
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.6); ws.set_footer("&L&8" + OWNER + "&C&8&P / &N"); ws.center_horizontally()
    wb.close()


def rules_rows(rep):
    """جدول القواعد اللي اتطبقت على التقرير (عشان يبقى واضح الخصم والإضافي جايين منين)."""
    R = rep.get("rules") or {}
    if not R.get("active"):
        return [["مفيش قواعد خصم أو إضافي مظبوطة", "الأعمدة كلها أصفار"]]
    def g(k):
        return "لا" if k == "none" else ("بالدقيقة" if k == "minute" else "لكل مرة")
    rows_ = [["سماحية قبل بدء خصم التأخير", "%g دقيقة" % R.get("late_grace", 0)],
             ["خصم التأخير", ("%s: %g دقيقة لكل دقيقة تأخير" % (g(R["late_mode"]), R["late_min"])) if R["late_mode"] == "minute"
              else (("%s: %g دقيقة لكل مرة تأخير" % (g(R["late_mode"]), R["late_occ"])) if R["late_mode"] == "occurrence" else "لا")],
             ["خصم الانصراف المبكر", ("%s: %g دقيقة لكل دقيقة" % (g(R["early_mode"]), R["early_min"])) if R["early_mode"] == "minute"
              else (("%s: %g دقيقة لكل مرة" % (g(R["early_mode"]), R["early_occ"])) if R["early_mode"] == "occurrence" else "لا")],
             ["خصم الغياب", "%g يوم لكل يوم غياب" % R.get("absent_days", 0)],
             ["دقايق يوم العمل (للتحويل من دقايق لأيام)", "%g دقيقة" % R.get("day_minutes", 480)],
             ["معامل الإضافي", "×%g" % R.get("ot_mult", 1)],
             ["إضافي أيام الراحة الأسبوعية", ("شغال ×%g" % R["ot_weekend_mult"]) if R.get("ot_weekend") else "لا"],
             ["إضافي العطلات الرسمية", ("شغال ×%g" % R["ot_holiday_mult"]) if R.get("ot_holiday") else "لا"]]
    return rows_


def export_xlsx(rep, path):
    rows = list(rep["rows"]); kinds = list(rep["kinds"] or [])
    if rep.get("total_row"):
        rows.append(rep["total_row"])
        kinds = (kinds or [""] * (len(rows) - 1)) + ["total"]
    sheets = [("ملخص" if rep["kind"] != "daily" else "اليومي", rep["title"], rep["columns"], rows, kinds or None)]
    if rep["kind"] != "daily" and rep.get("detail"):
        sheets.append(("التفاصيل اليومية", rep["title"] + " - تفاصيل كل يوم", rep["detail_columns"], rep["detail"], None))
    if len(rep["dept_rows"]) > 1 or (rep["dept_rows"] and not rep["dept"]):
        sheets.append(("ملخص الإدارات", rep["title"] + " - ملخص الإدارات", rep["dept_columns"], rep["dept_rows"], None))
    sheets.append(("القواعد المطبقة", rep["title"] + " - قواعد الخصم والإضافي", ["القاعدة", "القيمة"], rules_rows(rep), None))
    if rep.get("vbreak_rows"):
        vr = list(rep["vbreak_rows"]) + [rep["vbreak_total"]]
        sheets.append(("نوع التحقق", rep["title"] + " - عدد البصمات حسب نوع التحقق", rep["vbreak_columns"], vr, [""] * (len(vr) - 1) + ["total"]))
    write_xlsx(path, sheets)


# ---------------- مصدر Access (.mdb) : قراءة مباشرة من قاعدة بيانات UNIS ----------------
MDB_JSON = os.path.join(DATA, "mdb.json")
MDB_COPY = os.path.join(DATA, "mdb_copy.mdb")
# مسار UNIS الافتراضي: لو مفيش مسار متسجل بنجربه لوحده عشان المزامنة تشتغل من غير أي إعداد
MDB_DEFAULT_PATH = r"C:\UNIS\unis.mdb"
MDB_POLL = 300  # كل قد إيه نفحص تاريخ تعديل الملف (ثواني)
_MDB_HINTS = ("enter", "log", "record", "trans", "punch", "attend", "event", "check", "tna", "inout")


def mdb_cfg():
    c = {"path": "", "copy": True, "auto": True, "table": "", "last": None, "state": {}}
    try:
        c.update(json.load(open(MDB_JSON, encoding="utf-8")))
    except Exception:
        pass
    return c


def mdb_cfg_save(d):
    c = mdb_cfg()
    for k in ("path", "copy", "auto", "table"):
        if k in d: c[k] = d[k]
    c["path"] = str(c["path"]).strip().strip('"')
    os.makedirs(DATA, exist_ok=True)
    json.dump(c, open(MDB_JSON, "w", encoding="utf-8"), ensure_ascii=False)
    return c


def _mdb_last(msg, ok, added=None):
    c = mdb_cfg()
    c["last"] = {"time": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "ok": ok, "message": msg, "added": added}
    json.dump(c, open(MDB_JSON, "w", encoding="utf-8"), ensure_ascii=False)


def _mdb_state_get():
    st = mdb_cfg().get("state")
    return st if isinstance(st, dict) else {}


def _mdb_state(**kw):
    c = mdb_cfg()
    st = c.get("state") if isinstance(c.get("state"), dict) else {}
    st.update(kw)
    c["state"] = st
    try:
        os.makedirs(DATA, exist_ok=True)
        tmp = MDB_JSON + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(c, f, ensure_ascii=False)
        os.replace(tmp, MDB_JSON)
    except Exception:
        pass
    return st


def _mdb_log(msg):
    try:
        print("[UNIS %s] %s" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
        sys.stdout.flush()
    except Exception:
        pass


def _mdb_stamp(path):
    """بصمة الملف: تاريخ آخر تعديل + الحجم. لو اتغيرت يبقى الملف فيه جديد."""
    try:
        st = os.stat(path)
        return [int(st.st_mtime), int(st.st_size)]
    except Exception:
        return None


def mdb_effective_path():
    """المسار المسجل، ولو مفيش بنجرب المسار الافتراضي بتاع UNIS ونحفظه."""
    p = str(mdb_cfg().get("path") or "").strip().strip('"')
    if p: return p
    if os.path.isfile(MDB_DEFAULT_PATH):
        try: mdb_cfg_save({"path": MDB_DEFAULT_PATH})
        except Exception: pass
        return MDB_DEFAULT_PATH
    return ""


def _mdb_cell(v, col):
    import re
    if v is None: return ""
    if isinstance(v, (bytes, bytearray)): return ""
    if isinstance(v, float) and v == int(v) and abs(v) < 1e15: v = int(v)
    s = str(v).strip()
    if s in ("(Empty Date)", "(Invalid Date)"): return ""
    m = re.match(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\.(\d+)$", s)
    if m:
        t = dt.datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S")
        if float("0." + m[2]) >= 0.5: t += dt.timedelta(seconds=1)
        return t.strftime("%Y-%m-%d %H:%M:%S")
    hn = _hnorm(col)
    if hn.endswith("date") and re.fullmatch(r"(19|20)\d{6}", s):
        return "%s-%s-%s" % (s[:4], s[4:6], s[6:])
    if hn.endswith("time") and re.fullmatch(r"\d{5,6}", s):
        s = s.zfill(6)
        if int(s[:2]) < 24 and int(s[2:4]) < 60 and int(s[4:]) < 60: return "%s:%s:%s" % (s[:2], s[2:4], s[4:])
    if hn.endswith("time") and re.fullmatch(r"(19|20)\d{12}", s):
        return "%s-%s-%s %s:%s:%s" % (s[:4], s[4:6], s[6:8], s[8:10], s[10:12], s[12:])
    return s


def mdb_open(path, copy_first=True):
    path = str(path or "").strip().strip('"')
    if not path: raise ValueError("اكتب مسار ملف قاعدة بيانات UNIS (ملف .mdb)")
    if not os.path.isfile(path): raise ValueError("الملف مش موجود على المسار ده: %s. اتأكد من المسار (ممكن تعمل Shift + كليك يمين على الملف > Copy as path)." % path)
    if os.path.getsize(path) < 4096: raise ValueError("الملف ده صغير جدا ومش قاعدة بيانات Access.")
    src = path
    if copy_first:
        try:
            os.makedirs(DATA, exist_ok=True)
            shutil.copyfile(path, MDB_COPY); src = MDB_COPY
        except PermissionError:
            raise ValueError("مقدرتش أنسخ الملف لأنه مقفول من برنامج تاني (غالبا UNIS). اقفل UNIS شوية أو انسخ الملف بإيدك لمكان تاني واكتب مساره هنا.")
        except OSError as e:
            raise ValueError("مقدرتش أنسخ الملف: %s" % e)
    try:
        from access_parser import AccessParser
    except Exception as e:
        raise ValueError("مكتبة قراءة Access مش موجودة في البرنامج (%s). حمّل نسخة البرنامج كاملة تاني." % e)
    with open(src, "rb") as f:
        head = f.read(20)
    if b"Standard" not in head:
        raise ValueError("الملف ده مش شكله قاعدة بيانات Access (.mdb / .accdb). لو UNIS شغال على SQL Server بدل Access فمفيش ملف، والبيانات في السيرفر.")
    try:
        return AccessParser(src)
    except Exception as e:
        raise ValueError("مقدرتش أقرا الملف ده كقاعدة Access (%s). ممكن يكون متشفر أو بباسورد أو تالف." % e)


def _mdb_tables(db):
    out = {}
    for name in db.catalog:
        if name.startswith(("MSys", "~", "USys")): continue
        try:
            tb = db.parse_table(name)
        except Exception as e:
            out[name] = {"error": str(e), "cols": [], "rows": []}
            continue
        cols = list(tb.keys())
        n = len(tb[cols[0]]) if cols else 0
        rows = [[_mdb_cell(tb[c][i], c) for c in cols] for i in range(n)]
        out[name] = {"cols": cols, "rows": rows}
    return out


def mdb_inspect(path, copy_first=True, meta=None):
    meta = dict(meta or {})
    t0 = dt.datetime.now()
    db = mdb_open(path, copy_first)
    tabs = _mdb_tables(db)
    infos, best = [], None
    want = meta.get("table") or ""
    for name, t in tabs.items():
        if not t["rows"]:
            infos.append({"name": name, "rows": 0, "cols": t["cols"], "kind": "empty", "valid": 0, "error": t.get("error", "")}); continue
        table = [[str(c) for c in t["cols"]]] + t["rows"]
        try:
            pv, new = _preview_table(name, table, {"encoding": "Access (.mdb)", "delimiter_name": "-", "eol": "-", "lines": []},
                                     {"header_row": 1, "device_id": 0})
        except Exception:
            infos.append({"name": name, "rows": len(t["rows"]), "cols": t["cols"], "kind": "unknown", "valid": 0}); continue
        score = (pv["valid"] if pv["kind"] == "log" else -1, any(h in name.lower() for h in _MDB_HINTS))
        infos.append({"name": name, "rows": len(t["rows"]), "cols": t["cols"], "kind": pv["kind"], "valid": pv["valid"]})
        if pv["kind"] == "log" and (best is None or score > best[0]): best = (score, name)
    chosen = want if want in tabs and tabs[want]["rows"] else (best[1] if best else "")
    res = {"tables": infos, "chosen": chosen, "seconds": round((dt.datetime.now() - t0).total_seconds(), 1), "preview": None, "message": ""}
    if not chosen:
        listing = "، ".join("%s (%d صف)" % (i["name"], i["rows"]) for i in infos) or "مفيش جداول"
        res["message"] = ("قريت الملف (%d جدول) لكن مفيش فيه جدول بصمات (جدول فيه رقم موظف وتاريخ ووقت لكل حركة). الجداول اللي فيه: %s. "
                          "ده غالبا ملف إعدادات/موظفين أو مش الملف الصح، فمفيش حاجة هتتسحب. لو جدول الحركات موجود تحت اسم تاني اختاره بإيدك من القايمة، "
                          "ولو UNIS ماشي على SQL Server مفيش ملف Access والبيانات هناك." % (len(infos), listing))
        return res, None
    t = tabs[chosen]
    table = [[str(c) for c in t["cols"]]] + t["rows"]
    m2 = {"header_row": 1, "device_id": 0, "source": meta.get("source") or SRC_VIRDI}
    if meta.get("mapping"): m2["mapping"] = meta["mapping"]
    if meta.get("dayfirst") not in (None, ""): m2["dayfirst"] = meta["dayfirst"]
    pv, new = _preview_table(chosen, table, {"encoding": "Access (.mdb)", "delimiter_name": "-", "eol": "-",
                                             "lines": [" | ".join(r) for r in ([t["cols"]] + t["rows"][:6])]}, m2)
    pv["header_row"] = 1
    res["preview"] = pv
    if pv["kind"] != "log":
        res["message"] = "الجدول %s مش واضح فيه رقم الموظف والتاريخ والوقت. اختار الأعمدة بإيدك تحت." % chosen
    return res, (pv, new, m2)


def mdb_sync(path, copy_first=True, meta=None):
    res, ctx = mdb_inspect(path, copy_first, meta)
    if not ctx or res["preview"]["kind"] != "log":
        msg = res["message"] or "مفيش جدول بصمات اتعرف."
        _mdb_last(msg, False)
        raise ValueError(msg)
    pv, new, m2 = ctx
    r = _commit_preview(pv, new, m2)
    msg = "%s (جدول %s)" % (r["message"], res["chosen"])
    _mdb_last(msg, True, r["added"])
    return {"ok": True, "message": msg, "added": r["added"], "table": res["chosen"]}


def mdb_status():
    """حالة المزامنة التلقائية للعرض في الشريط فوق وفي صفحة UNIS."""
    c = mdb_cfg()
    st = _mdb_state_get()
    p = mdb_effective_path()
    return {"path": p, "configured": bool(p), "exists": bool(p and os.path.isfile(p)),
            "demo": is_demo(), "auto": True, "poll": MDB_POLL, "table": c.get("table") or "",
            "last": c.get("last"), "state": st}


def mdb_auto_once(force=False):
    """فحصة واحدة: لو الملف اتغير (أو force) نسحب. مبترميش استثناء، بترجع النتيجة."""
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    if is_demo():
        _mdb_state(check_at=now, skipped="demo")
        return {"ok": True, "skipped": "demo", "message": "الوضع التجريبي: المزامنة التلقائية متوقفة."}
    path = mdb_effective_path()
    if not path:
        _mdb_state(check_at=now, skipped="nopath")
        return {"ok": True, "skipped": "nopath", "message": "مفيش مسار ملف UNIS متسجل."}
    if not os.path.isfile(path):
        msg = "الملف مش موجود على المسار: %s" % path
        _mdb_state(check_at=now, error=msg, error_at=now, skipped="")
        _mdb_last(msg, False)
        _mdb_log("فشل: " + msg)
        return {"ok": False, "error": msg}
    stamp = _mdb_stamp(path)
    prev = _mdb_state_get().get("stamp")
    if not force and prev and stamp == prev:
        _mdb_state(check_at=now, skipped="unchanged")
        return {"ok": True, "skipped": "unchanged", "message": "الملف متغيرش من آخر سحب."}
    _mdb_state(check_at=now, running=True, skipped="")
    try:
        with LOCK:
            r = mdb_sync(path, True, {"table": mdb_cfg().get("table") or ""})
    except Exception as e:
        msg = str(e) or e.__class__.__name__
        _mdb_state(running=False, error=msg, error_at=now, skipped="", stamp=None)
        _mdb_last(msg, False)
        _mdb_log("فشل السحب التلقائي: " + msg)
        return {"ok": False, "error": msg}
    added = int(r.get("added") or 0)
    _mdb_state(running=False, error="", error_at="", ok_at=now, added=added, stamp=stamp, skipped="")
    _mdb_log("تم السحب: %d حركة جديدة (جدول %s)" % (added, r.get("table") or ""))
    return {"ok": True, "added": added, "message": r.get("message") or "", "table": r.get("table") or ""}


def mdb_auto_loop():
    """خيط شغال مع البرنامج: فحص عند التشغيل وبعد كده كل MDB_POLL ثانية، من غير ما يعطّل الشاشة."""
    try: time.sleep(3)
    except Exception: pass
    while True:
        try:
            mdb_auto_once()
        except Exception as e:
            _mdb_log("خطأ غير متوقع في المزامنة: %s" % e)
        try: time.sleep(MDB_POLL)
        except Exception: return


def mdb_auto_start():
    try: mdb_auto_once()
    except Exception as e:
        try: _mdb_last("المزامنة التلقائية عند التشغيل فشلت: %s" % e, False)
        except Exception: pass


# ================= النسخة 6.0: السحب التلقائي / وقت الماكينات / قوالب التقارير / تسليم التقارير =================
_V6 = [False]


def v6_init():
    """بينشئ جداول النسخة 6.0 مرة واحدة (بيفضل في نفس قاعدة البيانات فبينجو مع التحديثات)."""
    if _V6[0]:
        return
    c = conn()
    c.execute("CREATE TABLE IF NOT EXISTS report_templates(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, "
              "kind TEXT, columns TEXT, filters TEXT, group_by TEXT, created_at TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS deliveries(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, template_id INTEGER, "
              "day INTEGER, time TEXT, folder TEXT, enabled INTEGER, last_run TEXT, last_result TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS delivery_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, name TEXT, "
              "file TEXT, ok INTEGER, message TEXT)")
    for col, decl in (("last_pull_at", "TEXT"), ("last_pull_note", "TEXT")):
        _addcol(c, "devices", col, decl)
    c.commit(); c.close()
    _V6[0] = True


# ---------- 1) السحب التلقائي ----------
def auto_pull_cfg():
    v6_init()
    times = [t.strip() for t in (_get_kv("auto_pull_times", "") or "").split(",") if t.strip()]
    try:
        every = int(_get_kv("auto_pull_every", "15") or 15)
    except Exception:
        every = 15
    return {"on": _get_kv("auto_pull_on", "0") == "1",
            "mode": _get_kv("auto_pull_mode", "interval") or "interval",
            "every": every, "times": times,
            "last": _get_kv("auto_pull_last", ""),
            "machines": [{"id": d["id"], "name": d["name"], "last_pull": d.get("last_pull") or "",
                          "last_pull_at": d.get("last_pull_at") or "", "note": d.get("last_pull_note") or "",
                          "status": d.get("last_status") or ""} for d in list_devices() if (d.get("kind") or "zk") == "zk"]}


def auto_pull_save(d):
    v6_init()
    on = 1 if d.get("on") in (1, True, "1", "on", "true") else 0
    mode = "times" if str(d.get("mode")) == "times" else "interval"
    try:
        every = int(d.get("every") or 15)
    except Exception:
        raise ValueError("مدة السحب التلقائي لازم تكون رقم بالدقايق")
    if every < 5:
        raise ValueError("أقل مدة بين السحب التلقائي 5 دقايق")
    if every > 1440:
        raise ValueError("أطول مدة بين السحب التلقائي 1440 دقيقة (يوم كامل)")
    times = []
    for t in (d.get("times") or []):
        t = str(t).strip()
        if not t:
            continue
        _check_time(t, "وقت السحب التلقائي")
        if t not in times:
            times.append(t)
    if mode == "times" and not times:
        raise ValueError("اكتب وقت واحد على الأقل للسحب في أوقات محددة")
    _set_kv("auto_pull_on", "1" if on else "0")
    _set_kv("auto_pull_mode", mode)
    _set_kv("auto_pull_every", str(every))
    _set_kv("auto_pull_times", ",".join(sorted(times)))
    _log("[AUTO] السحب التلقائي: %s، الطريقة: %s، كل %d دقيقة، الأوقات: %s" % (
        "مفتوح" if on else "مقفول", "أوقات محددة" if mode == "times" else "كل مدة", every, "، ".join(times) or "-"))
    return {"ok": True, "config": auto_pull_cfg(),
            "message": "اتحفظ: السحب التلقائي %s." % ("مفتوح" if on else "مقفول")}


def auto_pull_due(last_run, now=None):
    """هل حان معاد السحب التلقائي؟ last_run: datetime أو None."""
    cfg = auto_pull_cfg()
    if not cfg["on"]:
        return False
    now = now or dt.datetime.now()
    if cfg["mode"] == "times":
        if now.strftime("%H:%M") not in cfg["times"]:
            return False
        return last_run is None or last_run.strftime("%Y-%m-%d %H:%M") != now.strftime("%Y-%m-%d %H:%M")
    if last_run is None:
        return True
    return (now - last_run).total_seconds() >= cfg["every"] * 60


def auto_pull_run(who="تلقائي"):
    """بيسحب من كل ماكينة ZKTeco واحدة ورا التانية. ماكينة مش متاحة بتتسجل والباقي بيكمل."""
    v6_init()
    out = []
    t0 = dt.datetime.now()
    for d in list_devices():
        if (d.get("kind") or "zk") != "zk":
            continue
        try:
            r = pull_device(d["id"])
        except Exception as e:
            r = {"ok": False, "message": "خطأ غير متوقع: %s" % e}
        msg = str(r.get("message") or "")
        run("UPDATE devices SET last_pull_at=?, last_pull_note=? WHERE id=?",
            (t0.strftime("%Y-%m-%d %H:%M"), msg[:300], d["id"]))
        out.append({"id": d["id"], "name": d["name"], "ok": bool(r.get("ok")), "message": msg,
                    "at": t0.strftime("%H:%M")})
        _log("[AUTO] %s: %s" % (d["name"], msg[:200]))
    _set_kv("auto_pull_last", dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    okn = sum(1 for x in out if x["ok"])
    msg = ("السحب التلقائي: %d ماكينة، نجح %d، فشل %d." % (len(out), okn, len(out) - okn)) if out else "مفيش ماكينات ZKTeco مضافة."
    return {"ok": True, "rows": out, "at": t0.strftime("%Y-%m-%d %H:%M"), "message": msg}


def auto_pull_loop():
    while True:
        try:
            last = _get_kv("auto_pull_last", "")
            lastd = dt.datetime.strptime(last, "%Y-%m-%d %H:%M:%S") if last else None
            if auto_pull_due(lastd):
                auto_pull_run("تلقائي")
        except Exception as e:
            try: _log("[AUTO] فشل السحب التلقائي: %s" % e)
            except Exception: pass
        threading.Event().wait(30)


# ---------- 2) وقت الماكينات ----------
def _dev_row(dev_id):
    rr = rows("SELECT * FROM devices WHERE id=?", (int(dev_id),))
    if not rr:
        raise ValueError("الماكينة مش موجودة")
    return rr[0]


def device_clock(dev_id):
    """بيقرا وقت الكمبيوتر ووقت الماكينة ويوريك الفرق. قراءة بس - مفيش أي كتابة."""
    d = _dev_row(dev_id)
    if (d.get("kind") or "zk") != "zk":
        raise ValueError(VIRDI_MSG)
    ok, why = _tcp_check(d["ip"], d["port"])
    if not ok:
        raise ValueError(why)
    zk = _zk(d["ip"], d["port"], d["password"])
    try:
        z = _run_with_timeout(zk.connect, 20)
    except Exception as e:
        raise ValueError(_explain(e))
    try:
        dtm = _run_with_timeout(z.get_time, 20)
    except Exception as e:
        try: z.disconnect()
        except Exception: pass
        raise ValueError("الماكينة اتصلت بس ماعرفتش أقرا وقتها: " + _explain(e))
    try: z.disconnect()
    except Exception: pass
    pc = dt.datetime.now()
    diff = int(round((dtm - pc).total_seconds()))
    if abs(diff) < 60:
        note = "الوقتين متقاربين (فرق أقل من دقيقة)."
    elif diff > 0:
        note = "الماكينة مقدمة عن الكمبيوتر بـ %s." % _fmt_gap(diff)
    else:
        note = "الماكينة متأخرة عن الكمبيوتر بـ %s." % _fmt_gap(-diff)
    gap = "مطابق" if diff == 0 else (("مقدمة " + _fmt_gap(diff)) if diff > 0 else ("متأخرة " + _fmt_gap(diff)))
    return {"ok": True, "device": d["name"], "pc": pc.strftime("%Y-%m-%d %H:%M:%S"),
            "device_time": dtm.strftime("%Y-%m-%d %H:%M:%S"), "diff": diff, "gap": gap, "message": note}


def _ar_units(n, one, two, few, many):
    """جمع عربي مظبوط: 1 ساعة، 2 ساعتين، 3 ساعات، 11 ساعة."""
    if n == 1: return one
    if n == 2: return two
    if 3 <= n <= 10: return "%d %s" % (n, few)
    return "%d %s" % (n, many)


def _fmt_gap(sec):
    sec = int(abs(sec))
    h, m, s2 = sec // 3600, (sec % 3600) // 60, sec % 60
    parts = []
    if h: parts.append(_ar_units(h, "ساعة", "ساعتين", "ساعات", "ساعة"))
    if m: parts.append(_ar_units(m, "دقيقة", "دقيقتين", "دقايق", "دقيقة"))
    if s2 and not h: parts.append(_ar_units(s2, "ثانية", "ثانيتين", "ثواني", "ثانية"))
    return " و".join(parts) or "أقل من ثانية"


def device_set_clock(dev_id, who="admin"):
    """بيضبط وقت الماكينة على وقت الكمبيوتر. بيتنادى بس لما المدير يضغط الزرار ويأكد."""
    d = _dev_row(dev_id)
    if (d.get("kind") or "zk") != "zk":
        raise ValueError(VIRDI_MSG)
    ok, why = _tcp_check(d["ip"], d["port"])
    if not ok:
        raise ValueError(why)
    zk = _zk(d["ip"], d["port"], d["password"])
    try:
        z = _run_with_timeout(zk.connect, 20)
    except Exception as e:
        raise ValueError(_explain(e))
    try:
        before = _run_with_timeout(z.get_time, 20)
    except Exception:
        before = None
    now = dt.datetime.now()
    try:
        _run_with_timeout(lambda: z.set_time(now), 20)
    except Exception as e:
        try: z.disconnect()
        except Exception: pass
        raise ValueError("مقدرتش أضبط وقت الماكينة: " + _explain(e))
    try:
        after = _run_with_timeout(z.get_time, 20)
    except Exception:
        after = None
    try: z.disconnect()
    except Exception: pass
    _log("[CLOCK] %s: وقت الماكينة قبل %s، بعد %s (ضبطه %s)" % (
        d["name"], before.strftime("%Y-%m-%d %H:%M:%S") if before else "-",
        after.strftime("%Y-%m-%d %H:%M:%S") if after else "-", who))
    return {"ok": True, "device": d["name"], "before": before.strftime("%Y-%m-%d %H:%M:%S") if before else "",
            "after": after.strftime("%Y-%m-%d %H:%M:%S") if after else now.strftime("%Y-%m-%d %H:%M:%S"),
            "pc": now.strftime("%Y-%m-%d %H:%M:%S"),
            "message": "اتضبط وقت %s على وقت الكمبيوتر (%s)." % (d["name"], now.strftime("%H:%M"))}


# ---------- 3) قوالب التقارير ----------
def list_templates():
    v6_init()
    out = []
    for r in rows("SELECT * FROM report_templates ORDER BY name"):
        x = dict(r)
        try: x["columns"] = json.loads(x["columns"] or "[]")
        except Exception: x["columns"] = []
        try: x["filters"] = json.loads(x["filters"] or "{}")
        except Exception: x["filters"] = {}
        out.append(x)
    return out


def save_template(d):
    v6_init()
    name = (d.get("name") or "").strip()
    if not name:
        raise ValueError("اكتب اسم للقالب")
    kind = str(d.get("kind") or "monthly")
    if kind not in ("daily", "monthly", "half", "year"):
        raise ValueError("نوع التقرير غير معروف")
    cols = [str(x) for x in (d.get("columns") or []) if str(x).strip()]
    if not cols:
        raise ValueError("اختار عمود واحد على الأقل للقالب")
    filt = {"dept": str(d.get("dept") or ""), "source": str(d.get("source") or ""), "verify": str(d.get("verify") or "")}
    grp = "dept" if str(d.get("group_by")) == "dept" else "employee"
    cur = rows("SELECT id FROM report_templates WHERE name=?", (name,))
    if cur:
        run("UPDATE report_templates SET kind=?, columns=?, filters=?, group_by=? WHERE id=?",
            (kind, json.dumps(cols, ensure_ascii=False), json.dumps(filt, ensure_ascii=False), grp, cur[0]["id"]))
        tid = cur[0]["id"]
    else:
        c = conn()
        c.execute("INSERT INTO report_templates(name,kind,columns,filters,group_by,created_at) VALUES(?,?,?,?,?,?)",
                  (name, kind, json.dumps(cols, ensure_ascii=False), json.dumps(filt, ensure_ascii=False), grp,
                   dt.datetime.now().strftime("%Y-%m-%d %H:%M")))
        c.commit(); tid = c.execute("SELECT last_insert_rowid() i").fetchone()[0]; c.close()
    _log("[TPL] حفظ قالب تقرير: %s (%s، %d عمود)" % (name, kind, len(cols)))
    return {"ok": True, "id": tid, "message": "اتحفظ القالب: %s" % name}


def delete_template(i):
    v6_init()
    run("DELETE FROM report_templates WHERE id=?", (int(i),))
    _log("[TPL] حذف قالب تقرير رقم %s" % i)
    return {"ok": True}


def _dept_total(dcols, drows, have):
    """صف إجمالي لجدول الإدارات."""
    out = []
    tot_p = tot_a = 0
    for c in have:
        if c in ("الإدارة",):
            out.append("الإجمالي")
        elif c == "م":
            out.append("")
        elif c == "عدد الموظفين":
            out.append(sum(int(r[dcols.index(c)] or 0) for r in drows))
        elif c == "نسبة الحضور %":
            out.append("")
        else:
            v = sum(float(r[dcols.index(c)] or 0) for r in drows)
            out.append(int(v) if float(v).is_integer() else round(v, 1))
    for r in drows:
        tot_p += int(r[dcols.index("أيام الحضور")] or 0)
        tot_a += int(r[dcols.index("أيام الغياب")] or 0)
    if "نسبة الحضور %" in have:
        out[have.index("نسبة الحضور %")] = round(100.0 * tot_p / (tot_p + tot_a), 1) if (tot_p + tot_a) else ""
    return out


def _tpl_grp_notice(tid, name):
    """سطر واحد في سجل النظام أول مرة قالب بالإدارة يتشغّل بعد 7.0.1."""
    k = "tpl_grp_%d" % int(tid)
    try:
        if _get_kv(k, "") == "1": return
        _set_kv(k, "1")
    except Exception:
        return
    _log("[TPL] القالب (%s) محفوظ بالتجميع بالإدارة: بقى بيطلع صف لكل إدارة بدل صف لكل موظف." % name)


def run_template(tid, **p):
    v6_init()
    rr = rows("SELECT * FROM report_templates WHERE id=?", (int(tid),))
    if not rr:
        raise ValueError("القالب مش موجود")
    t = rr[0]
    try: cols = json.loads(t["columns"] or "[]")
    except Exception: cols = []
    try: filt = json.loads(t["filters"] or "{}")
    except Exception: filt = {}
    _k = "yearly" if t["kind"] == "year" else t["kind"]
    rep = build_report(_k, dept=filt.get("dept") or None, source=filt.get("source") or None,
                       verify=filt.get("verify") or None, **p)
    if cols:
        have = [c for c in cols if c in rep["columns"]]
        if have:
            idx = [rep["columns"].index(c) for c in have]
            rep["rows"] = [[r[i] for i in idx] for r in rep["rows"]]
            rep["total_row"] = [rep["total_row"][i] for i in idx]
            rep["columns"] = have
    grp = "dept" if (t["group_by"] or "employee") == "dept" else "employee"
    if grp == "dept":
        dcols = list(rep["dept_columns"]); drows = list(rep["dept_rows"])
        have = [c for c in cols if c in dcols]
        if not have:
            have = list(dcols)
        elif "الإدارة" not in have:
            have = ["الإدارة"] + have
        idx = [dcols.index(c) for c in have]
        rep["rows"] = [[r[i] for i in idx] for r in drows]
        rep["columns"] = have
        rep["kinds"] = [""] * len(drows)
        rep["total_row"] = _dept_total(dcols, drows, have) if drows else []
        rep["detail"] = []
        rep["detail_columns"] = []
        rep["vbreak_rows"] = []
        rep["vbreak_total"] = []
        rep["title"] = rep["title"] + " - بالإدارة"
        _tpl_grp_notice(t["id"], t["name"])
    rep["template"] = t["name"]
    rep["template_id"] = t["id"]
    rep["group_by"] = grp
    rep["title"] = rep["title"] + " - " + t["name"]
    return rep


# ---------- 4) تسليم التقارير في ميعاد ----------
def list_deliveries():
    v6_init()
    out = []
    for r in rows("SELECT * FROM deliveries ORDER BY name"):
        x = dict(r)
        x["template"] = ""
        t = rows("SELECT name FROM report_templates WHERE id=?", (x.get("template_id") or 0,))
        if t: x["template"] = t[0]["name"]
        out.append(x)
    return out


def _folder_ok(path):
    path = (path or "").strip()
    if not path:
        raise ValueError("اكتب مسار المجلد اللي التقارير تتحفظ فيه")
    if not os.path.isdir(path):
        try:
            os.makedirs(path, exist_ok=True)
        except Exception:
            raise ValueError("المجلد مش موجود ومقدرتش أعمله: %s" % path)
    try:
        tst = os.path.join(path, ".att_test")
        with open(tst, "w", encoding="utf-8") as f: f.write("ok")
        os.remove(tst)
    except Exception:
        raise ValueError("المجلد موجود بس مش قادر أكتب فيه: %s" % path)
    return path


def save_delivery(d):
    v6_init()
    name = (d.get("name") or "").strip()
    if not name:
        raise ValueError("اكتب اسم للتسليم")
    tid = int(d.get("template_id") or 0)
    if not rows("SELECT id FROM report_templates WHERE id=?", (tid,)):
        raise ValueError("اختار قالب تقرير محفوظ")
    try: day = int(d.get("day") if d.get("day") not in (None, "") else 1)
    except Exception: raise ValueError("يوم التسليم لازم يكون رقم")
    if day < 0 or day > 28:
        raise ValueError("يوم التسليم من 0 (كل يوم) لحد 28")
    tm = str(d.get("time") or "").strip()
    _check_time(tm, "وقت التسليم")
    folder = _folder_ok(d.get("folder"))
    on = 1 if d.get("enabled") in (1, True, "1", "on", "true") else 0
    cur = rows("SELECT id FROM deliveries WHERE name=?", (name,))
    if cur:
        run("UPDATE deliveries SET template_id=?, day=?, time=?, folder=?, enabled=? WHERE id=?", (tid, day, tm, folder, on, cur[0]["id"]))
        did = cur[0]["id"]
    else:
        c = conn()
        c.execute("INSERT INTO deliveries(name,template_id,day,time,folder,enabled) VALUES(?,?,?,?,?,?)", (name, tid, day, tm, folder, on))
        c.commit(); did = c.execute("SELECT last_insert_rowid() i").fetchone()[0]; c.close()
    _log("[DELIVER] حفظ تسليم: %s (قالب %s، يوم %s، %s، %s)" % (name, tid, day, tm, "مفتوح" if on else "مقفول"))
    return {"ok": True, "id": did, "message": "اتحفظ التسليم: %s" % name}


def delete_delivery(i):
    v6_init()
    run("DELETE FROM deliveries WHERE id=?", (int(i),))
    _log("[DELIVER] حذف تسليم رقم %s" % i)
    return {"ok": True}


def delivery_log_rows(n=40):
    v6_init()
    return [dict(r) for r in rows("SELECT * FROM delivery_log ORDER BY id DESC LIMIT ?", (int(n),))]


def _delivery_period(kind, now=None):
    """الفترة اللي التقرير المجدول بيتولد عليها."""
    now = now or dt.datetime.now()
    if kind == "year": kind = "yearly"
    if kind == "daily":
        d = (now - dt.timedelta(days=1)).date()
        return {"date": d.isoformat()}
    if kind == "monthly":
        m, y = now.month, now.year
        if now.day <= DELIVER_GRACE_DAYS:
            m -= 1
            if m == 0: m, y = 12, y - 1
        return {"year": y, "month": m}
    if kind == "half":
        y, h = now.year, (1 if now.month <= 6 else 2)
        if now.month in (1, 7) and now.day <= DELIVER_GRACE_DAYS:
            h -= 1
            if h == 0: h, y = 2, y - 1
        return {"year": y, "half": h}
    y = now.year
    if now.month == 1 and now.day <= DELIVER_GRACE_DAYS:
        y -= 1
    return {"year": y}


def delivery_due(dl, now=None):
    if not int(dl.get("enabled") or 0):
        return False
    now = now or dt.datetime.now()
    day = int(dl.get("day") or 0)
    if day and now.day != day:
        return False
    if (dl.get("time") or "") != now.strftime("%H:%M"):
        return False
    last = dl.get("last_run") or ""
    return last != now.strftime("%Y-%m-%d %H:%M")


def run_delivery(did, who="تلقائي", now=None):
    v6_init()
    rr = rows("SELECT * FROM deliveries WHERE id=?", (int(did),))
    if not rr:
        raise ValueError("التسليم مش موجود")
    dl = rr[0]
    now = now or dt.datetime.now()
    tpl = rows("SELECT * FROM report_templates WHERE id=?", (dl.get("template_id") or 0,))
    if not tpl:
        raise ValueError("القالب بتاع التسليم ده اتمسح")
    t = tpl[0]
    per = _delivery_period(t["kind"], now)
    rep = run_template(t["id"], **per)
    fname = "تقرير-%s-%s.xlsx" % (t["name"], rep["from"])
    folder = dl.get("folder") or ""
    path = os.path.join(folder, fname)
    try:
        export_xlsx(rep, path)
        ok, msg = True, "اتعمل الملف: %s (الفترة من %s إلى %s)" % (fname, rep["from"], rep["to"])
    except Exception as e:
        ok, msg = False, "فشل تكوين الملف: %s" % e
    c = conn()
    c.execute("INSERT INTO delivery_log(ts,name,file,ok,message) VALUES(?,?,?,?,?)",
              (now.strftime("%Y-%m-%d %H:%M"), dl.get("name") or "", path if ok else "", 1 if ok else 0, msg[:300]))
    c.execute("UPDATE deliveries SET last_run=?, last_result=? WHERE id=?", (now.strftime("%Y-%m-%d %H:%M"), msg[:300], dl["id"]))
    c.commit(); c.close()
    _log("[DELIVER] %s: %s" % (dl.get("name"), msg[:200]))
    if not ok:
        raise ValueError(msg)
    return {"ok": True, "file": path, "message": msg}


def delivery_loop():
    while True:
        try:
            now = dt.datetime.now()
            for dl in list_deliveries():
                if delivery_due(dl, now):
                    try:
                        run_delivery(dl["id"], "تلقائي", now)
                    except Exception as e:
                        try: _log("[DELIVER] فشل: %s" % e)
                        except Exception: pass
        except Exception as e:
            try: _log("[DELIVER] خطأ: %s" % e)
            except Exception: pass
        threading.Event().wait(30)


DELIVER_GRACE_DAYS = 5


def v701_init():
    """إشعار مرة واحدة لكل قالب محفوظ بالإدارة إن شكله بقى صفوف إدارات."""
    for t in rows("SELECT id, name, group_by FROM report_templates WHERE group_by='dept'"):
        _tpl_grp_notice(t["id"], t["name"])


try:
    v6_init()
    v701_init()
except Exception:
    pass


# ================= النسخة 7.0: مأمورية / إذن / أرصدة إجازات / ورديات متغيرة =================
def _emp_ok(c, uid):
    if not c.execute("SELECT 1 FROM employees WHERE user_id=?", (str(uid),)).fetchone():
        raise ValueError("الموظف رقم %s مش موجود. ضيفه الأول من (الموظفين)." % uid)


def _day_or_raise(v, what):
    try:
        return dt.date.fromisoformat(str(v or "").strip()[:10])
    except Exception:
        raise ValueError("اكتب %s صح (سنة-شهر-يوم)" % what)


# ---------- مأمورية ----------
def list_missions(year=None, month=None, date=None, user_id=None):
    q = ("SELECT m.*, COALESCE(e.name,'') AS name, COALESCE(d.name,'-') AS dept FROM missions m "
         "LEFT JOIN employees e ON e.user_id=m.user_id LEFT JOIN departments d ON d.id=e.dept_id WHERE 1=1")
    a = []
    if date:
        q += " AND m.d=?"; a.append(str(date)[:10])
    elif year and month:
        q += " AND substr(m.d,1,7)=?"; a.append("%04d-%02d" % (int(year), int(month)))
    elif year:
        q += " AND substr(m.d,1,4)=?"; a.append(str(year))
    if user_id:
        q += " AND m.user_id=?"; a.append(str(user_id))
    return rows(q + " ORDER BY m.d DESC, m.id DESC", a)


def save_mission(d):
    uid = str(d.get("user_id") or "").strip()
    if not uid: raise ValueError("اختار الموظف")
    dd = _day_or_raise(d.get("d") or d.get("date"), "تاريخ المأمورية")
    whole = 0 if str(d.get("whole")) in ("0", "false", "False", "off") else 1
    frm = to = ""
    if not whole:
        frm = str(d.get("from_hm") or "").strip(); to = str(d.get("to_hm") or "").strip()
        _check_time(frm, "وقت بداية المأمورية"); _check_time(to, "وقت نهاية المأمورية")
        if frm == to: raise ValueError("وقت بداية المأمورية لازم يختلف عن نهايتها")
    note = str(d.get("note") or "").strip()
    c = conn()
    _emp_ok(c, uid)
    if d.get("id"):
        c.execute("UPDATE missions SET user_id=?,d=?,whole=?,from_hm=?,to_hm=?,note=? WHERE id=?",
                  (uid, dd.isoformat(), whole, frm, to, note, int(d["id"])))
    else:
        c.execute("INSERT INTO missions(user_id,d,whole,from_hm,to_hm,note,created) VALUES(?,?,?,?,?,?,?)",
                  (uid, dd.isoformat(), whole, frm, to, note, dt.datetime.now().strftime("%Y-%m-%d %H:%M")))
    c.commit(); c.close()
    _log("[MIS] مأمورية: %s يوم %s (%s)" % (uid, dd.isoformat(), "يوم كامل" if whole else (frm + "-" + to)))
    return {"ok": True, "message": "اتحفظت المأمورية: %s يوم %s" % (uid, dd.isoformat())}


def delete_mission(i):
    run("DELETE FROM missions WHERE id=?", (int(i),))
    _log("[MIS] حذف مأمورية رقم %s" % i)


def mission_map(d1, d2):
    """{(رقم الموظف, التاريخ): {"whole":0/1, "from_hm","to_hm","note"}}"""
    out = {}
    for r in rows("SELECT user_id, d, whole, from_hm, to_hm, note FROM missions WHERE d>=? AND d<=? ORDER BY id",
                  (d1.isoformat(), d2.isoformat())):
        out[(r["user_id"], dt.date.fromisoformat(r["d"][:10]))] = {
            "whole": int(r["whole"] or 0), "from_hm": r["from_hm"] or "", "to_hm": r["to_hm"] or "", "note": r["note"] or ""}
    return out


# ---------- إذن ----------
def list_perms(year=None, month=None, date=None, user_id=None):
    q = ("SELECT p.*, COALESCE(e.name,'') AS name, COALESCE(d.name,'-') AS dept FROM perms p "
         "LEFT JOIN employees e ON e.user_id=p.user_id LEFT JOIN departments d ON d.id=e.dept_id WHERE 1=1")
    a = []
    if date:
        q += " AND p.d=?"; a.append(str(date)[:10])
    elif year and month:
        q += " AND substr(p.d,1,7)=?"; a.append("%04d-%02d" % (int(year), int(month)))
    elif year:
        q += " AND substr(p.d,1,4)=?"; a.append(str(year))
    if user_id:
        q += " AND p.user_id=?"; a.append(str(user_id))
    return rows(q + " ORDER BY p.d DESC, p.id DESC", a)


def save_perm(d):
    uid = str(d.get("user_id") or "").strip()
    if not uid: raise ValueError("اختار الموظف")
    dd = _day_or_raise(d.get("d") or d.get("date"), "تاريخ الإذن")
    frm = str(d.get("from_hm") or "").strip(); to = str(d.get("to_hm") or "").strip()
    _check_time(frm, "وقت بداية الإذن"); _check_time(to, "وقت نهاية الإذن")
    if frm == to: raise ValueError("وقت بداية الإذن لازم يختلف عن نهايته")
    note = str(d.get("note") or "").strip()
    c = conn()
    _emp_ok(c, uid)
    if d.get("id"):
        c.execute("UPDATE perms SET user_id=?,d=?,from_hm=?,to_hm=?,note=? WHERE id=?", (uid, dd.isoformat(), frm, to, note, int(d["id"])))
    else:
        c.execute("INSERT INTO perms(user_id,d,from_hm,to_hm,note,created) VALUES(?,?,?,?,?,?)",
                  (uid, dd.isoformat(), frm, to, note, dt.datetime.now().strftime("%Y-%m-%d %H:%M")))
    c.commit(); c.close()
    _log("[PERM] إذن: %s يوم %s (%s-%s)" % (uid, dd.isoformat(), frm, to))
    return {"ok": True, "message": "اتحفظ الإذن: %s يوم %s" % (uid, dd.isoformat())}


def delete_perm(i):
    run("DELETE FROM perms WHERE id=?", (int(i),))
    _log("[PERM] حذف إذن رقم %s" % i)


def perm_map(d1, d2):
    out = {}
    for r in rows("SELECT user_id, d, from_hm, to_hm, note FROM perms WHERE d>=? AND d<=? ORDER BY id",
                  (d1.isoformat(), d2.isoformat())):
        out[(r["user_id"], dt.date.fromisoformat(r["d"][:10]))] = {
            "from_hm": r["from_hm"] or "", "to_hm": r["to_hm"] or "", "note": r["note"] or ""}
    return out


# ---------- ورديات متغيرة: دورات وتعيين ----------
def list_rosters():
    out = []
    for r in rows("SELECT * FROM rosters ORDER BY name"):
        x = dict(r)
        try: x["steps"] = json.loads(x.get("cycle") or "[]")
        except Exception: x["steps"] = []
        x["days"] = sum(int(st.get("days") or 1) for st in x["steps"])
        x["assigned"] = rows("SELECT count(*) n FROM roster_assign WHERE roster_id=?", (r["id"],))[0]["n"]
        out.append(x)
    return out


def save_roster(d):
    name = (d.get("name") or "").strip()
    if not name: raise ValueError("اكتب اسم الدورية")
    start = _day_or_raise(d.get("start_date"), "تاريخ بداية الدورية")
    steps = []
    for st in (d.get("steps") or []):
        try: days = int(st.get("days") or 1)
        except Exception: raise ValueError("عدد أيام كل خطوة لازم يكون رقم")
        if days < 1 or days > 60: raise ValueError("عدد أيام الخطوة من 1 لحد 60")
        if str(st.get("rest")) in ("1", "true", "True", "on"):
            steps.append({"rest": 1, "days": days})
        else:
            try: sid = int(st.get("shift_id") or 0)
            except Exception: sid = 0
            if not sid: raise ValueError("اختار الوردية في كل خطوة، أو (راحة)")
            steps.append({"shift_id": sid, "days": days})
    if not steps: raise ValueError("ضيف خطوة واحدة على الأقل للدورية")
    if sum(st["days"] for st in steps) > 120: raise ValueError("طول الدورة كبير جدا (أكتر من 120 يوم)")
    c = conn()
    cyc = json.dumps(steps, ensure_ascii=False)
    if d.get("id"):
        c.execute("UPDATE rosters SET name=?,start_date=?,cycle=? WHERE id=?", (name, start.isoformat(), cyc, int(d["id"])))
        rid = int(d["id"])
    else:
        c.execute("INSERT INTO rosters(name,start_date,cycle,note,created) VALUES(?,?,?,?,?)",
                  (name, start.isoformat(), cyc, str(d.get("note") or ""), dt.datetime.now().strftime("%Y-%m-%d %H:%M")))
        c.commit(); rid = c.execute("SELECT last_insert_rowid() i").fetchone()[0]
    c.commit(); c.close()
    _log("[ROST] حفظ دورية: %s (%d خطوة، بداية %s)" % (name, len(steps), start.isoformat()))
    return {"ok": True, "id": rid, "message": "اتحفظت الدورية: %s" % name}


def delete_roster(i):
    _ROST_N[0] = None
    n = rows("SELECT count(*) n FROM roster_assign WHERE roster_id=?", (int(i),))[0]["n"]
    if n: raise ValueError("الدورية دي معيّنة على %d موظف. شيل التعيين الأول." % n)
    run("DELETE FROM rosters WHERE id=?", (int(i),))
    _log("[ROST] حذف دورية رقم %s" % i)


def list_roster_assign():
    return rows("SELECT a.*, COALESCE(e.name,'') AS name, COALESCE(s.name,'') AS shift, COALESCE(r.name,'') AS roster, "
                "COALESCE(d.name,'-') AS dept FROM roster_assign a LEFT JOIN employees e ON e.user_id=a.user_id "
                "LEFT JOIN shifts s ON s.id=a.shift_id LEFT JOIN rosters r ON r.id=a.roster_id "
                "LEFT JOIN departments d ON d.id=e.dept_id ORDER BY a.d1 DESC, a.id DESC")


def save_roster_assign(d):
    _ROST_N[0] = None
    uid = str(d.get("user_id") or "").strip()
    if not uid: raise ValueError("اختار الموظف")
    a1 = _day_or_raise(d.get("d1"), "تاريخ البداية")
    a2 = _day_or_raise(d.get("d2"), "تاريخ النهاية")
    if a2 < a1: raise ValueError("تاريخ النهاية قبل البداية")
    if (a2 - a1).days > 730: raise ValueError("المدة طويلة جدا (أكتر من سنتين)")
    mode = "cycle" if str(d.get("mode")) == "cycle" else "shift"
    sid = rid = None
    c = conn()
    _emp_ok(c, uid)
    if mode == "cycle":
        rid = int(d.get("roster_id") or 0)
        if not c.execute("SELECT 1 FROM rosters WHERE id=?", (rid,)).fetchone():
            c.close(); raise ValueError("اختار الدورية")
    else:
        sid = int(d.get("shift_id") or 0)
        if not c.execute("SELECT 1 FROM shifts WHERE id=?", (sid,)).fetchone():
            c.close(); raise ValueError("اختار الوردية")
    if d.get("id"):
        c.execute("UPDATE roster_assign SET user_id=?,d1=?,d2=?,shift_id=?,roster_id=?,note=? WHERE id=?",
                  (uid, a1.isoformat(), a2.isoformat(), sid, rid, str(d.get("note") or ""), int(d["id"])))
    else:
        c.execute("INSERT INTO roster_assign(user_id,d1,d2,shift_id,roster_id,note,created) VALUES(?,?,?,?,?,?,?)",
                  (uid, a1.isoformat(), a2.isoformat(), sid, rid, str(d.get("note") or ""), dt.datetime.now().strftime("%Y-%m-%d %H:%M")))
    c.commit(); c.close()
    _log("[ROST] تعيين ورديات: %s من %s إلى %s (%s)" % (uid, a1.isoformat(), a2.isoformat(), "دورية" if rid else "وردية ثابتة"))
    return {"ok": True, "message": "اتحفظ التعيين: %s من %s إلى %s" % (uid, a1.isoformat(), a2.isoformat())}


def delete_roster_assign(i):
    _ROST_N[0] = None
    run("DELETE FROM roster_assign WHERE id=?", (int(i),))
    _log("[ROST] حذف تعيين رقم %s" % i)


def roster_map(d1, d2):
    """{(رقم الموظف, التاريخ): shift_id أو 'rest'} من التعيينات اللي بتغطي الفترة."""
    asg = rows("SELECT * FROM roster_assign WHERE d2>=? AND d1<=?", ((d1 - dt.timedelta(days=1)).isoformat(), (d2 + dt.timedelta(days=1)).isoformat()))
    if not asg: return {}
    rost = {r["id"]: r for r in list_rosters()}
    out = {}
    for a in asg:
        try:
            a1 = dt.date.fromisoformat(a["d1"][:10]); a2 = dt.date.fromisoformat(a["d2"][:10])
        except Exception:
            continue
        x = max(a1, d1 - dt.timedelta(days=1)); y = min(a2, d2 + dt.timedelta(days=1))
        if a.get("roster_id"):
            ro = rost.get(a["roster_id"])
            if not ro or not ro.get("steps"): continue
            slots = []
            for st in ro["steps"]:
                slots += [("rest" if st.get("rest") else int(st.get("shift_id")))] * int(st.get("days") or 1)
            if not slots: continue
            try: start = dt.date.fromisoformat((ro.get("start_date") or a["d1"])[:10])
            except Exception: start = a1
            while x <= y:
                idx = (x - start).days % len(slots)
                out[(a["user_id"], x)] = slots[idx]
                x += dt.timedelta(days=1)
        elif a.get("shift_id"):
            while x <= y:
                out[(a["user_id"], x)] = int(a["shift_id"])
                x += dt.timedelta(days=1)
    return out


_ROST_N = [None]


def _has_rosters():
    if _ROST_N[0] is None:
        try: _ROST_N[0] = rows("SELECT count(*) n FROM roster_assign")[0]["n"]
        except Exception: _ROST_N[0] = 0
    return _ROST_N[0] > 0


def shift_for_day(user_id, day, c=None):
    """وردية الموظف في يوم معين: من الدورية لو فيه تعيين، وإلا ورديته الأساسية، وإلا None (السياسة العامة)."""
    try:
        if isinstance(day, str): day = dt.date.fromisoformat(day[:10])
    except Exception:
        return shift_of(user_id, c)
    if not _has_rosters():
        return shift_of(user_id, c)
    asg = rows("SELECT * FROM roster_assign WHERE user_id=? AND d1<=? AND d2>=? ORDER BY id DESC LIMIT 1",
               (str(user_id), day.isoformat(), day.isoformat()))
    if not asg:
        return shift_of(user_id, c)
    a = asg[0]
    sid = None
    if a.get("roster_id"):
        ro = [r for r in list_rosters() if r["id"] == a["roster_id"]]
        if ro and ro[0]["steps"]:
            slots = []
            for st in ro[0]["steps"]:
                slots += [("rest" if st.get("rest") else int(st.get("shift_id")))] * int(st.get("days") or 1)
            if slots:
                try: start = dt.date.fromisoformat((ro[0].get("start_date") or a["d1"])[:10])
                except Exception: start = day
                v = slots[(day - start).days % len(slots)]
                if v == "rest":
                    return None
                sid = int(v)
    elif a.get("shift_id"):
        sid = int(a["shift_id"])
    if not sid:
        return shift_of(user_id, c)
    q = ("SELECT s.id, s.name, s.days, t.start, t.end, t.break_min FROM shifts s JOIN time_defs t ON t.id=s.timedef_id WHERE s.id=?")
    if c is not None:
        r = c.execute(q, (sid,)).fetchone()
        return dict(r) if r else None
    rr = rows(q, (sid,))
    return rr[0] if rr else None


# ---------- أرصدة الإجازات ----------
def leave_cfg():
    s = get_settings()

    def f(k, d):
        try: return float(str(s.get(k, d) or d).replace(",", "."))
        except Exception: return float(d)
    return {"default_days": f("leave_default_days", 21), "accrual": s.get("leave_accrual") if s.get("leave_accrual") in ("monthly", "yearly") else "monthly",
            "carry_cap": f("leave_carry_cap", 0)}


def save_leave_cfg(d):
    for k in ("leave_default_days", "leave_carry_cap"):
        if k in d:
            try:
                v = float(str(d[k] if d[k] not in (None, "") else 0).replace(",", "."))
                assert v >= 0
            except Exception:
                raise ValueError("الأيام لازم تكون رقم 0 أو أكتر")
    if "leave_accrual" in d and d["leave_accrual"] not in ("monthly", "yearly"):
        raise ValueError("اختيار الاستحقاق غير معروف")
    save_settings(d)
    c = leave_cfg()
    _log("[LVBAL] إعدادات الأرصدة: %s يوم، استحقاق %s، سقف ترحيل %s" % (
        c["default_days"], "شهري" if c["accrual"] == "monthly" else "سنوي", c["carry_cap"]))
    return {"ok": True, "config": c, "message": "اتحفظت إعدادات الأرصدة."}


def set_emp_leave_days(user_id, days):
    """تعديل استحقاق موظف واحد (فاضي = الافتراضي)."""
    v = str(days if days is not None else "").strip()
    val = None
    if v != "":
        try:
            val = float(v.replace(",", "."))
            assert val >= 0
        except Exception:
            raise ValueError("أيام استحقاق الموظف لازم تكون رقم 0 أو أكتر")
    run("UPDATE employees SET leave_days=? WHERE user_id=?", (val, str(user_id)))
    _log("[LVBAL] استحقاق الموظف %s: %s" % (user_id, val if val is not None else "الافتراضي"))
    return {"ok": True}


def _weekend_days(user_id):
    """أيام الراحة الأسبوعية للموظف = كل أيام الأسبوع ما عدا أيام عمله في ورديته."""
    sh = shift_of(user_id)
    if sh and sh.get("days") not in (None, ""):
        work = {int(x) for x in str(sh["days"]).split(",") if x != ""}
        return set(range(7)) - work
    s = get_settings()
    return {int(x) for x in s["weekend"].split(",") if x != ""}


def _leave_working_days(user_id, a, b, hol, wk):
    n = 0
    x = a
    while x <= b:
        if x.weekday() in wk: pass
        elif x in hol: pass
        else: n += 1
        x += dt.timedelta(days=1)
    return n


def _taken_days(user_id, year, hol_all, wk):
    tot = 0
    for lv in rows("SELECT kind, d1, d2 FROM leaves WHERE user_id=?", (str(user_id),)):
        if lv["kind"] != LEAVE_ANNUAL: continue
        try:
            a = dt.date.fromisoformat(lv["d1"][:10]); b = dt.date.fromisoformat(lv["d2"][:10])
        except Exception: continue
        x = max(a, dt.date(year, 1, 1)); y = min(b, dt.date(year, 12, 31))
        if x > y: continue
        tot += _leave_working_days(user_id, x, y, hol_all, wk)
    return tot


LEAVE_ANNUAL = "سنوي"


def leave_balance(year=None, as_of=None):
    """رصيد الإجازة السنوية لكل موظف: المستحق، المرحّل، المستخدم، المتبقي."""
    cfg = leave_cfg()
    year = int(year or dt.date.today().year)
    as_of = as_of or dt.date.today()
    hol_all = holiday_map(dt.date(year - 1, 1, 1), dt.date(year, 12, 31))
    emps = rows("SELECT e.user_id, e.name, e.leave_days, COALESCE(d.name,'-') AS dept FROM employees e "
                "LEFT JOIN departments d ON d.id=e.dept_id WHERE e.active=1 ORDER BY CAST(e.user_id AS INTEGER), e.user_id")
    first_leave = rows("SELECT min(d1) m FROM leaves")[0]["m"]
    try: base = min(year - 1, dt.date.fromisoformat(first_leave[:10]).year)
    except Exception: base = year - 1
    out = []
    for e in emps:
        wk = _weekend_days(e["user_id"])
        ent = float(e["leave_days"]) if e["leave_days"] not in (None, "") else cfg["default_days"]
        carry = 0.0
        for y in range(base, year):
            e_y = ent  # نفس الاستحقاق لكل سنة (لو اتغير بيتطبق على السنة اللي بعده)
            taken_y = _taken_days(e["user_id"], y, hol_all, wk)
            rem_y = e_y + carry - taken_y
            carry = min(cfg["carry_cap"], max(0.0, rem_y))
        taken = _taken_days(e["user_id"], year, hol_all, wk)
        if cfg["accrual"] == "yearly":
            accrued = ent
        else:
            months = (as_of.month - 1) + (as_of.day / float(calendar.monthrange(as_of.year, as_of.month)[1])) if as_of.year == year else 12
            if as_of.year < year: months = 0
            accrued = round(ent * min(12.0, months) / 12.0, 2)
        rem = round(accrued + carry - taken, 2)
        out.append({"user_id": e["user_id"], "name": e["name"], "dept": e["dept"], "entitlement": round(ent, 2),
                    "carried": round(carry, 2), "accrued": round(accrued, 2), "taken": taken, "remaining": rem,
                    "override": e["leave_days"] not in (None, "")})
    return {"year": year, "as_of": as_of.isoformat(), "config": cfg, "rows": out,
            "totals": {"entitlement": round(sum(x["entitlement"] for x in out), 2), "carried": round(sum(x["carried"] for x in out), 2),
                       "accrued": round(sum(x["accrued"] for x in out), 2), "taken": sum(x["taken"] for x in out),
                       "remaining": round(sum(x["remaining"] for x in out), 2)}}


def leave_detail(user_id, year=None):
    year = int(year or dt.date.today().year)
    hol = holiday_map(dt.date(year, 1, 1), dt.date(year, 12, 31))
    wk = _weekend_days(user_id)
    out = []
    for lv in rows("SELECT * FROM leaves WHERE user_id=? ORDER BY d1 DESC", (str(user_id),)):
        try:
            a = dt.date.fromisoformat(lv["d1"][:10]); b = dt.date.fromisoformat(lv["d2"][:10])
        except Exception: continue
        x = max(a, dt.date(year, 1, 1)); y = min(b, dt.date(year, 12, 31))
        days = _leave_working_days(user_id, x, y, hol, wk) if x <= y else 0
        out.append({"id": lv["id"], "kind": lv["kind"], "d1": lv["d1"], "d2": lv["d2"], "note": lv["note"] or "",
                    "days": days, "counts": lv["kind"] == LEAVE_ANNUAL})
    return {"user_id": str(user_id), "year": year, "rows": out,
            "taken": sum(x["days"] for x in out if x["counts"])}


try:
    pass
except Exception:
    pass


# ================= النسخة 7.0.3: جدار الحماية للشبكة + تحذير الاتصال =================
# البرنامج مابيشغّلش netsh بنفسه ومابيلمسش جدار الحماية. هو بس بيكتب ملفين .bat بالأوامر الصح،
# والقاعدة محصورة على بروفايل Private وعلى شبكة المكتب، والقاعدة القديمة بتتشال بالاسم لو كانت اتفتحت قبل كده.
FW_OLD_RULE = "Attendance Dashboard"
FW_RULE = "Attendance Dashboard (Office)"
FW_OPEN_FILE = "افتح-الشبكة-للمكتب.bat"
FW_CLOSE_FILE = "اقفل-الشبكة.bat"
_RX_IPV4 = __import__("re").compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _is_ipv4(s):
    s = (s or "").strip()
    if not _RX_IPV4.match(s): return False
    return all(0 <= int(x) <= 255 for x in s.split("."))


def _mask_prefix(mask):
    """255.255.255.0 -> 24. بيرجع 0 لو مش قناع متسلسل."""
    mask = (mask or "").strip()
    if not _is_ipv4(mask): return 0
    bits = "".join(format(int(x), "08b") for x in mask.split("."))
    if "01" in bits: return 0
    return bits.count("1")


def _net_addr(ip, prefix):
    try:
        n = struct.unpack("!I", socket.inet_aton(ip))[0]
    except Exception:
        return ""
    if not prefix or prefix > 32: return ""
    m = (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF
    return socket.inet_ntoa(struct.pack("!I", n & m))


def parse_ipconfig(text):
    """(ip, mask) لأول إدابتر عنده IPv4 وقناع. بيشتغل مع ويندوز عربي وإنجليزي."""
    ip = mask = ""
    for line in (text or "").splitlines():
        low = line.strip()
        if ":" not in low: continue
        val = low.rsplit(":", 1)[1].strip()
        if not ip and ("IPv4" in low or "آي بي" in low) and _is_ipv4(val):
            ip = val; continue
        if ip and ("Subnet" in low or "قناع" in low) and _is_ipv4(val):
            mask = val; break
    return ip, mask


def lan_net():
    """شبكة المكتب: (cidr، ip، mask، طريقة التحديد). آخر حل = localsubnet (برضه مش any)."""
    ip = mask = ""
    if os.name == "nt":
        try:
            out = subprocess.check_output(["ipconfig"], stderr=subprocess.DEVNULL, timeout=8)
            try: txt = out.decode("mbcs", "replace")
            except Exception: txt = out.decode("utf-8", "replace")
            ip, mask = parse_ipconfig(txt)
        except Exception:
            ip, mask = "", ""
    if not ip:
        try: ip = lan_ip()
        except Exception: ip = ""
    p = _mask_prefix(mask)
    if ip and p:
        net = _net_addr(ip, p)
        if net: return {"cidr": "%s/%d" % (net, p), "ip": ip, "mask": mask, "how": "ipconfig"}
    if ip:
        net = _net_addr(ip, 24)
        if net: return {"cidr": "%s/24" % net, "ip": ip, "mask": "", "how": "24"}
    return {"cidr": "localsubnet", "ip": ip or "", "mask": "", "how": "localsubnet"}


def fw_commands(port=None):
    """الأوامر الجاهزة للنسخ: فتح محصور على Private + شبكة المكتب، وحذف القاعدة القديمة بالاسم."""
    try: prt = int(port or 0)
    except Exception: prt = 0
    if prt <= 0: prt = 8765
    net = lan_net()
    return {"port": prt, "cidr": net["cidr"], "ip": net["ip"], "mask": net["mask"], "how": net["how"],
            "rule": FW_RULE, "old_rule": FW_OLD_RULE,
            "add": 'netsh advfirewall firewall add rule name="%s" dir=in action=allow protocol=TCP localport=%d profile=private remoteip=%s' % (FW_RULE, prt, net["cidr"]),
            "del_old": 'netsh advfirewall firewall delete rule name="%s"' % FW_OLD_RULE,
            "del_new": 'netsh advfirewall firewall delete rule name="%s"' % FW_RULE}


def _fw_root():
    """فولدر البرنامج اللي فيه START.bat (ولو مش موجود نستخدم فولدر app)."""
    up = os.path.dirname(BASE)
    try:
        if os.path.exists(os.path.join(up, "START.bat")): return up
    except Exception:
        pass
    return BASE


def _fw_open_bat(c):
    t = '''@echo off
chcp 65001 >nul
title فتح منفذ البرنامج على شبكة المكتب
net session >nul 2>&1
if not "%errorlevel%"=="0" (
  echo بيطلب صلاحية المدير...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
echo بنشيل قاعدة الفتح القديمة (اللي كانت مفتوحة على كل البروفايلات)...
netsh advfirewall firewall delete rule name="%%OLD%%" >nul 2>&1
echo بنضيف قاعدة المكتب: المنفذ %%PORT%% - بروفايل Private بس - من الشبكة %%CIDR%% بس
netsh advfirewall firewall add rule name="%%RULE%%" dir=in action=allow protocol=TCP localport=%%PORT%% profile=private remoteip=%%CIDR%%
echo.
echo النتيجة:
netsh advfirewall firewall show rule name="%%RULE%%"
echo.
echo لو مش لاقي القاعدة فوق، شغّل الملف تاني واختار (نعم) في نافذة صلاحية المدير.
echo ولو شبكة المكتب معلمة Public مش Private في ويندوز، القاعدة مش هتشتغل: غيرها لـ Private.
pause
'''
    return t.replace("%%OLD%%", FW_OLD_RULE).replace("%%RULE%%", FW_RULE).replace("%%PORT%%", str(c["port"])).replace("%%CIDR%%", c["cidr"]).replace("\n", "\r\n")


def _fw_close_bat(c):
    t = '''@echo off
chcp 65001 >nul
title قفل منفذ البرنامج
net session >nul 2>&1
if not "%errorlevel%"=="0" (
  echo بيطلب صلاحية المدير...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
echo بنشيل قاعدتين جدار الحماية (القديمة والجديدة)...
netsh advfirewall firewall delete rule name="%%OLD%%" >nul 2>&1
netsh advfirewall firewall delete rule name="%%RULE%%" >nul 2>&1
echo خلاص، المنفذ اتقفل. البرنامج نفسه بيفضل زي ما هو (شغّله من الخيار جوه البرنامج).
pause
'''
    return t.replace("%%OLD%%", FW_OLD_RULE).replace("%%RULE%%", FW_RULE).replace("\n", "\r\n")


def make_fw_files(port=None):
    """بيكتب ملفين .bat في فولدر البرنامج بالأوامر الصح. مش بينفذهم."""
    c = fw_commands(port)
    root = _fw_root()
    out = []
    for name, body in ((FW_OPEN_FILE, _fw_open_bat(c)), (FW_CLOSE_FILE, _fw_close_bat(c))):
        path = os.path.join(root, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(body)
        out.append(path)
    _log("[NET] اتكتبوا ملفات جدار الحماية في %s (منفذ %d، شبكة %s)" % (root, c["port"], c["cidr"]))
    return {"ok": True, "folder": root, "files": out, "port": c["port"], "cidr": c["cidr"],
            "message": "اتكتبوا في فولدر البرنامج: %s و %s. دوس على ملف الفتح مرة واحدة واختار (نعم) لصلاحية المدير." % (FW_OPEN_FILE, FW_CLOSE_FILE)}
