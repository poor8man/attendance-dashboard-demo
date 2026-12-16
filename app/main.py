# -*- coding: utf-8 -*-
import os, sys, json, socket, threading, time, webbrowser, tempfile, subprocess, urllib.request, datetime as dt
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote, unquote

HERE = os.path.dirname(os.path.abspath(__file__))          # فولدر app
ROOT = os.path.dirname(HERE)                                 # فولدر البرنامج اللي انت فكيته
START_PORT = int(os.environ.get("ATT_PORT", "8765"))
PORT = START_PORT
BIND_HOST = "127.0.0.1"
LOG_PATH = os.path.join(HERE, "data", "start-log.txt")
APP_ID = "attendance-dashboard"
# النسخ التانية اللي لقيناها شغالة على نفس الجهاز (مجلد تاني / نسخة قديمة) - بتظهر تحذير في الشاشة
OTHER_INSTANCES = []

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass


class _Tee(object):
    """يكتب على الشاشة وفي ملف السجل مع بعض، ومبيوقفش البرنامج لو أي واحد منهم فشل."""
    def __init__(self, stream, path):
        self.stream = stream
        self.f = None
        try:
            d = os.path.dirname(path)
            if d: os.makedirs(d, exist_ok=True)
            if os.path.exists(path) and os.path.getsize(path) > 524288:
                try: os.replace(path, path + ".old")
                except Exception: pass
            self.f = open(path, "a", encoding="utf-8", errors="replace")
        except Exception:
            self.f = None

    def write(self, s):
        try:
            if self.stream: self.stream.write(s)
        except Exception:
            pass
        try:
            if self.f: self.f.write(s); self.f.flush()
        except Exception:
            pass
        return len(s) if s else 0

    def flush(self):
        for t in (self.stream, self.f):
            try:
                if t: t.flush()
            except Exception:
                pass

    def isatty(self):
        return False


def _log_start():
    try:
        sys.stdout = _Tee(sys.stdout, LOG_PATH)
        sys.stderr = _Tee(sys.stderr, LOG_PATH)
        print("---- start %s ----" % dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    except Exception:
        pass


_log_start()
sys.path.insert(0, os.path.join(HERE, "libs"))
import core
import authlib


SRV = None


def start_server(host, port):
    s_ = ThreadingHTTPServer((host, port), H)
    threading.Thread(target=s_.serve_forever, daemon=True).start()
    return s_


def apply_lan(on):
    """يفتح البرنامج على الشبكة أو يرجعه للجهاز بس."""
    global SRV, BIND_HOST
    want = "0.0.0.0" if on else "127.0.0.1"
    if BIND_HOST == want and SRV is not None:
        return True, ""
    old = SRV
    try:
        if old is not None:
            old.shutdown(); old.server_close()
    except Exception:
        pass
    try:
        SRV = start_server(want, PORT); BIND_HOST = want
        core._log("[NET] الوصول من أجهزة الشبكة: " + ("مفتوح على " + want if on else "مقفول (الجهاز ده بس)"))
        return True, ""
    except OSError as e:
        core._log("[NET] فشل فتح المنفذ على الشبكة: %s" % e)
        SRV = start_server("127.0.0.1", PORT); BIND_HOST = "127.0.0.1"
        return False, str(e)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)): body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str): body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items(): self.send_header(k, v)
        ck = getattr(self, "_cookie_hdr", None)
        if ck:
            self.send_header("Set-Cookie", ck); self._cookie_hdr = None
        self.end_headers(); self.wfile.write(body)

    # ---------- الدخول والصلاحيات ----------
    def _sid(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sid":
                return v
        return ""

    def _user(self):
        try:
            return authlib.user_for(self._sid())
        except Exception:
            return None

    def _set_sid(self, tok):
        # كوكي جلسة بس (من غير Max-Age): أول ما البرنامج يتقفل ويتفتح تاني بيطلب كلمة المرور من الأول
        self._cookie_hdr = ("sid=%s; Path=/; HttpOnly; SameSite=Lax" % tok) if tok else "sid=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"

    def _audit(self, me, action, detail=""):
        try:
            authlib.audit((me or {}).get("u") or "-", action, detail)
        except Exception:
            pass

    def _q(self):
        u = urlparse(self.path); return u.path, {k: v[0] for k, v in parse_qs(u.query).items()}

    def _file(self, data, ctype, name):
        self._send(200, data, ctype, {"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name)})

    def do_GET(self):
        path, q = self._q()
        try:
            me = self._user()
            if path == "/api/auth/state":
                return self._send(200, {"ready": authlib.ready(), "authed": bool(me), "user": me, "roles": authlib.ROLES,
                                        "version": core.APP_VERSION, "root": ROOT})
            if path == "/api/hello":
                return self._send(200, {"app": APP_ID, "version": core.APP_VERSION, "root": ROOT, "pid": os.getpid(), "port": PORT})
            if path in ("/logo.png", "/logo.ico", "/favicon.ico"):
                pass
            elif path == "/":
                return self._send(200, open(os.path.join(HERE, "ui.html"), "rb").read(), "text/html; charset=utf-8")
            elif not me:
                return self._send(401, {"error": "لازم تسجيل الدخول", "auth": False})
            if path == "/api/users":
                if me.get("role") != "admin":
                    return self._send(403, {"error": "المستخدمين للمدير بس"})
                return self._send(200, {"users": authlib.list_users(), "roles": authlib.ROLES})
            if path == "/api/audit":
                if me.get("role") != "admin":
                    return self._send(403, {"error": "سجل التعديلات للمدير بس"})
                return self._send(200, {"rows": authlib.list_audit(300)})
            if path == "/api/lan/fw":
                if me.get("role") != "admin":
                    return self._send(403, {"error": "إعدادات الشبكة للمدير بس"})
                return self._send(200, core.fw_commands(PORT))
            if path in ("/logo.ico", "/favicon.ico"):
                return self._send(200, open(os.path.join(HERE, "logo.ico"), "rb").read(), "image/x-icon", {"Cache-Control": "max-age=3600"})
            if path == "/logo.png":
                return self._send(200, open(os.path.join(HERE, "logo.png"), "rb").read(), "image/png", {"Cache-Control": "max-age=3600"})
            if path == "/api/state":
                return self._send(200, {"demo": core.is_demo(), "settings": core.get_settings(), "today": dt.date.today().isoformat(), "owner": core.OWNER, "app_name": core.APP_NAME,
                         "version": core.APP_VERSION, "root": ROOT, "other_instances": OTHER_INSTANCES,
                         "port": PORT, "bind": BIND_HOST, "lan_ip": core.lan_ip(), "lan_on": core.lan_on(), "bk2_dir": core.bk2_dir(),
                         "lan_url": ("http://%s:%d" % (core.lan_ip(), PORT)) if BIND_HOST == "0.0.0.0" else "",
                         "rules": core.rules(), "verifies": core.VERIFY_KINDS, "marks": core.MARK_METHODS})
            if path == "/api/autopull": return self._send(200, core.auto_pull_cfg())
            if path == "/api/devices/clock":
                try: return self._send(200, core.device_clock(int(q.get("id") or 0)))
                except Exception as e: return self._send(200, {"ok": False, "message": str(e)})
            if path == "/api/templates": return self._send(200, {"rows": core.list_templates()})
            if path == "/api/templates/run":
                per = {}
                if q.get("date"): per["date"] = q.get("date")
                if q.get("year"): per["year"] = q.get("year")
                if q.get("month"): per["month"] = q.get("month")
                if q.get("half"): per["half"] = q.get("half")
                try: return self._send(200, core.run_template(int(q.get("id") or 0), **per))
                except Exception as e: return self._send(200, {"error": str(e)})
            if path == "/api/missions":
                return self._send(200, {"rows": core.list_missions(q.get("year") or None, q.get("month") or None,
                                                                   q.get("date") or None, q.get("user_id") or None)})
            if path == "/api/perms":
                return self._send(200, {"rows": core.list_perms(q.get("year") or None, q.get("month") or None,
                                                                q.get("date") or None, q.get("user_id") or None)})
            if path == "/api/rosters":
                return self._send(200, {"rows": core.list_rosters(), "assign": core.list_roster_assign()})
            if path == "/api/leave_balance":
                return self._send(200, core.leave_balance(q.get("year") or None))
            if path == "/api/leave_detail":
                return self._send(200, core.leave_detail(q.get("user_id") or "", q.get("year") or None))
            if path == "/api/leave_cfg":
                return self._send(200, core.leave_cfg())
            if path == "/api/syslog":
                return self._send(200, {"rows": core.list_syslog(int(q.get("n") or 300), q.get("q") or "")})
            if path == "/api/deliveries":
                return self._send(200, {"rows": core.list_deliveries(), "log": core.delivery_log_rows(30), "templates": core.list_templates()})
            simple = {"/api/devices": core.list_devices, "/api/departments": core.list_departments, "/api/timedefs": core.list_timedefs,
                      "/api/shifts": core.list_shifts, "/api/employees": core.list_employees, "/api/backups": core.list_backups,
                      "/api/devices/status": core.devices_status, "/api/mdb/config": core.mdb_cfg,
                      "/api/sources": core.list_sources}
            if path in simple: return self._send(200, simple[path]())
            if path == "/api/dashboard": return self._send(200, core.dashboard(q.get("date"), q.get("dept"), q.get("source") or None))
            if path == "/api/devices/users": return self._send(200, core.push_preview(int(q.get("id") or 0)))
            if path == "/api/enroll": return self._send(200, core.enroll_rows(q.get("user_id")))
            if path == "/api/punches": return self._send(200, core.day_punches(q.get("user_id"), q.get("date")))
            if path == "/api/punchlog": return self._send(200, {"rows": core.punch_log_rows(80)})
            if path == "/api/mdb/status": return self._send(200, core.mdb_status())
            if path == "/api/holidays": return self._send(200, {"rows": core.list_holidays(), "kinds": core.LEAVE_KINDS})
            if path == "/api/leaves": return self._send(200, {"rows": core.list_leaves(q.get("year")), "kinds": core.LEAVE_KINDS})
            if path == "/api/backup/status": return self._send(200, core.backup_status())
            if path == "/api/backups/secondary": return self._send(200, {"dir": core.bk2_dir(), "rows": core.bk2_list()})
            if path == "/api/lan":
                return self._send(200, {"on": core.lan_on(), "bind": BIND_HOST, "ip": core.lan_ip(), "port": PORT,
                                        "url": ("http://%s:%d" % (core.lan_ip(), PORT)) if BIND_HOST == "0.0.0.0" else ""})
            if path in ("/api/report", "/export.xlsx"):
                kind = q.pop("type"); rep = core.build_report(kind, **q)
                if path == "/api/report": return self._send(200, rep)
                f = os.path.join(tempfile.gettempdir(), "att_report.xlsx"); core.export_xlsx(rep, f)
                return self._file(open(f, "rb").read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                  "تقرير-%s-%s.xlsx" % (kind, rep["from"]))
            if path == "/export_template.xlsx":
                per = {}
                if q.get("date"): per["date"] = q.get("date")
                if q.get("year"): per["year"] = q.get("year")
                if q.get("month"): per["month"] = q.get("month")
                if q.get("half"): per["half"] = q.get("half")
                rep = core.run_template(int(q.get("id") or 0), **per)
                f = os.path.join(tempfile.gettempdir(), "att_tpl.xlsx"); core.export_xlsx(rep, f)
                return self._file(open(f, "rb").read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                  "تقرير-%s-%s.xlsx" % (rep.get("template") or "قالب", rep["from"]))
            if path == "/export_punches.xlsx":
                f = os.path.join(tempfile.gettempdir(), "att_punches.xlsx")
                core.export_punches(f, dt.date.fromisoformat(q["from"]), dt.date.fromisoformat(q["to"]), q.get("dept"), q.get("source") or None)
                return self._file(open(f, "rb").read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                  "حركات-الموظفين-%s-%s.xlsx" % (q["from"], q["to"]))
            if path == "/export_by_source.xlsx":
                f = os.path.join(tempfile.gettempdir(), "att_by_source.xlsx")
                core.export_by_source(f, dt.date.fromisoformat(q["from"]), dt.date.fromisoformat(q["to"]), q.get("dept"))
                return self._file(open(f, "rb").read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                  "حركات-حسب-المصدر-%s-%s.xlsx" % (q["from"], q["to"]))
            if path.startswith("/backup/"):
                name = os.path.basename(unquote(path[8:]))
                p = os.path.join(core.BACKUPS, name)
                if not os.path.exists(p): return self._send(404, {"error": "غير موجود"})
                return self._file(open(p, "rb").read(), "application/octet-stream", name)
            self._send(404, {"error": "غير موجود"})
        except Exception as e:
            self._send(500, {"error": str(e)})

    def do_POST(self):
        path, _ = self._q()
        try:
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if path == "/api/login":
                d0 = json.loads(raw or b"{}")
                tok, u = authlib.login(d0.get("u"), d0.get("p"))
                self._set_sid(tok)
                return self._send(200, {"ok": True, "user": u})
            if path == "/api/setup":
                d0 = json.loads(raw or b"{}")
                authlib.setup(d0.get("p1"), d0.get("p2"))
                tok, u = authlib.login("admin", d0.get("p1"))
                self._set_sid(tok)
                return self._send(200, {"ok": True, "user": u})
            if path == "/api/logout":
                authlib.logout(self._sid()); self._set_sid("")
                return self._send(200, {"ok": True})
            me = self._user()
            if not me:
                return self._send(401, {"error": "لازم تسجيل الدخول", "auth": False})
            if me.get("role") != "admin":
                return self._send(403, {"error": "الحساب ده مستخدم عادي: العرض والتقارير والتصدير بس، مفيش تعديل. ادخل بحساب مدير لو عايز تعدل."})
            if path == "/api/users":
                d0 = json.loads(raw or b"{}")
                msg = authlib.users_action(d0)
                self._audit(me, "users/" + str(d0.get("action")), str(d0.get("u") or ""))
                return self._send(200, {"ok": True, "message": msg, "users": authlib.list_users()})
            if path in ("/api/import/preview", "/api/import/commit"):
                fn = unquote(self.headers.get("X-Filename", "file.csv"))
                meta = json.loads(unquote(self.headers.get("X-Meta", "{}")) or "{}")
                if path.endswith("preview"): return self._send(200, core.import_preview(fn, raw, meta)[0])
                with core.LOCK:
                    r = core.import_commit(fn, raw, meta)
                self._audit(me, "import", "%s: %s" % (fn, r.get("message", "")[:160]))
                return self._send(200, r)
            d = json.loads(raw or b"{}")
            if path == "/api/mdb/inspect": return self._send(200, core.mdb_inspect(d.get("path"), d.get("copy", True), d)[0])
            if path == "/api/mdb/now":
                r = core.mdb_auto_once(force=True)
                self._audit(me, "mdb/now", str(r.get("message") or r.get("error") or r.get("skipped") or "")[:160])
                return self._send(200, r)
            if path == "/api/mdb/sync":
                with core.LOCK:
                    r = core.mdb_sync(d.get("path"), d.get("copy", True), d)
                self._audit(me, "mdb/sync", str(d.get("path") or "")[:120])
                return self._send(200, r)
            if path == "/api/mdb/config":
                with core.LOCK: return self._send(200, core.mdb_cfg_save(d))
            if path == "/api/autopull":
                r = core.auto_pull_save(d)
                self._audit(me, "autopull", "on=%s every=%s mode=%s" % (d.get("on"), d.get("every"), d.get("mode")))
                return self._send(200, r)
            if path == "/api/autopull/now":
                r = core.auto_pull_run(me.get("u") or "admin")
                self._audit(me, "autopull/now", r.get("message", "")[:160])
                return self._send(200, r)
            if path == "/api/devices/clock/set":
                try:
                    r = core.device_set_clock(d.get("id"), me.get("u") or "admin")
                    self._audit(me, "clock/set", "%s: %s -> %s" % (d.get("id"), r.get("before"), r.get("after")))
                    return self._send(200, r)
                except Exception as e:
                    return self._send(200, {"ok": False, "message": str(e)})
            if path == "/api/templates":
                r = core.save_template(d)
                self._audit(me, "template", str(d.get("name") or "")[:120])
                return self._send(200, r)
            if path == "/api/templates/delete":
                return self._send(200, core.delete_template(d.get("id")))
            if path == "/api/deliveries":
                r = core.save_delivery(d)
                self._audit(me, "delivery", "%s day=%s %s" % (d.get("name"), d.get("day"), d.get("time")))
                return self._send(200, r)
            if path == "/api/deliveries/delete":
                return self._send(200, core.delete_delivery(d.get("id")))
            if path == "/api/missions":
                r = core.save_mission(d)
                self._audit(me, "mission", "%s %s" % (d.get("user_id"), d.get("d")))
                return self._send(200, r)
            if path == "/api/missions/delete":
                return self._send(200, core.delete_mission(d.get("id")) or {"ok": True})
            if path == "/api/perms":
                r = core.save_perm(d)
                self._audit(me, "perm", "%s %s" % (d.get("user_id"), d.get("d")))
                return self._send(200, r)
            if path == "/api/perms/delete":
                return self._send(200, core.delete_perm(d.get("id")) or {"ok": True})
            if path == "/api/rosters":
                r = core.save_roster(d)
                self._audit(me, "roster", str(d.get("name") or "")[:120])
                return self._send(200, r)
            if path == "/api/rosters/delete":
                return self._send(200, core.delete_roster(d.get("id")) or {"ok": True})
            if path == "/api/roster_assign":
                r = core.save_roster_assign(d)
                self._audit(me, "roster_assign", "%s %s..%s" % (d.get("user_id"), d.get("d1"), d.get("d2")))
                return self._send(200, r)
            if path == "/api/roster_assign/delete":
                return self._send(200, core.delete_roster_assign(d.get("id")) or {"ok": True})
            if path == "/api/leave_cfg":
                r = core.save_leave_cfg(d)
                self._audit(me, "leave_cfg", str(r.get("config")))
                return self._send(200, r)
            if path == "/api/leave_days":
                r = core.set_emp_leave_days(d.get("user_id"), d.get("days"))
                self._audit(me, "leave_days", "%s=%s" % (d.get("user_id"), d.get("days")))
                return self._send(200, r)
            if path == "/api/deliveries/run":
                try:
                    r = core.run_delivery(d.get("id"), me.get("u") or "admin")
                    self._audit(me, "delivery/run", str(r.get("file") or "")[:160])
                    return self._send(200, r)
                except Exception as e:
                    return self._send(200, {"ok": False, "message": str(e)})
            with core.LOCK:
                R = {"/api/devices": core.save_device, "/api/devices/delete": lambda d: core.delete_device(d["id"]),
                     "/api/settings": core.save_settings, "/api/departments": core.save_department,
                     "/api/departments/delete": lambda d: core.delete_department(d["id"]), "/api/timedefs": core.save_timedef,
                     "/api/timedefs/delete": lambda d: core.delete_timedef(d["id"]), "/api/shifts": core.save_shift,
                     "/api/shifts/delete": lambda d: core.delete_shift(d["id"]), "/api/employees": core.save_employee,
                     "/api/employees/delete": lambda d: core.delete_employee(d["user_id"])}
                if path in R:
                    R[path](d)
                    self._audit(me, path, str(d.get("name") or d.get("user_id") or d.get("id") or "")[:120])
                    return self._send(200, {"ok": True})
                if path == "/api/employees/assign-shift":
                    n = core.assign_shift(d)
                    self._audit(me, "assign-shift", "%d موظف" % n)
                    return self._send(200, {"ok": True, "message": "تم تعيين الوردية لـ %d موظف." % n})
                if path == "/api/devices/test": return self._send(200, core.test_device(d))
                if path == "/api/devices/push":
                    r = core.push_users(d.get("id"), d.get("mode") or "add", d.get("remove") or [])
                    c_ = (r.get("counts") or {})
                    self._audit(me, "push-users", "%s: +%s ~%s -%s !%s%s" % (
                        d.get("id"), c_.get("added", 0), c_.get("updated", 0), c_.get("removed", 0), c_.get("failed", 0),
                        " (متوقف في النص)" if r.get("partial") else ""))
                    return self._send(200, r)
                if path == "/api/enroll/mark":
                    r = core.set_mark(d.get("user_id"), d.get("method"), bool(d.get("ok")), me.get("u"))
                    self._audit(me, "enroll/mark", "%s %s=%s" % (d.get("user_id"), d.get("method"), "1" if d.get("ok") else "0"))
                    return self._send(200, r)
                if path == "/api/rules":
                    r = core.save_rules(d)
                    R_ = r.get("rules") or {}
                    self._audit(me, "rules", "خصم: %s%s%s%s | إضافي: x%g%s%s" % (
                        R_.get("late_mode"), R_.get("early_mode"), R_.get("absent_days"), R_.get("day_minutes"),
                        R_.get("ot_mult", 1), (" +راحة" if R_.get("ot_weekend") else ""), (" +عطلة" if R_.get("ot_holiday") else "")))
                    return self._send(200, r)
                if path == "/api/devices/pull":
                    if d.get("id") == "all":
                        res = []
                        for dev in core.list_devices():
                            if dev.get("kind") == "virdi":
                                res.append("%s: ماكينة Virdi، تتسحب عن طريق استيراد ملف (قاعدة البيانات > استيراد حركات)." % dev["name"]); continue
                            r = core.pull_device(dev["id"], bool(d.get("users_only"))); res.append("%s: %s" % (dev["name"], r["message"]))
                        return self._send(200, {"ok": True, "message": "\n".join(res)})
                    r = core.pull_device(d["id"], bool(d.get("users_only")))
                    self._audit(me, "pull", str(r.get("message", ""))[:160])
                    return self._send(200, r)
                if path == "/api/mode":
                    return self._send(400, {"error": "الوضع التجريبي اتشال من البرنامج. اللي بتشوفه ده بياناتك الحقيقية."})
                if path == "/api/demo/reset":
                    if not core.is_demo(): return self._send(400, {"error": "متاح في الوضع التجريبي فقط"})
                    core.reset_demo()
                    self._audit(me, "demo/reset", "")
                    return self._send(200, {"ok": True})
                if path in ("/api/punches/save", "/api/punches/add", "/api/punches/delete"):
                    d["who"] = me.get("u") or "-"
                    with core.LOCK:
                        if path.endswith("/save"): r = core.punch_save(d)
                        elif path.endswith("/add"): r = core.punch_add(d)
                        else: r = core.punch_delete(d)
                    if r.get("changed", True):
                        self._audit(me, "punch/" + path.rsplit("/", 1)[1], str(r.get("detail") or "")[:300])
                    return self._send(200, r)
                if path in ("/api/holidays/save", "/api/holidays/delete"):
                    if path.endswith("save"):
                        msg = core.save_holiday(d); self._audit(me, "holiday/save", str(d.get("date") or "") + " " + str(d.get("name") or ""))
                    else:
                        core.delete_holiday(d["id"]); msg = "تم حذف العطلة"; self._audit(me, "holiday/delete", str(d.get("id")))
                    return self._send(200, {"ok": True, "message": msg, "rows": core.list_holidays()})
                if path in ("/api/leaves/save", "/api/leaves/delete"):
                    if path.endswith("save"):
                        msg = core.save_leave(d)
                        self._audit(me, "leave/save", "%s %s %s->%s" % (d.get("user_id"), d.get("kind"), d.get("d1"), d.get("d2")))
                    else:
                        core.delete_leave(d["id"]); msg = "تم حذف الإجازة"; self._audit(me, "leave/delete", str(d.get("id")))
                    return self._send(200, {"ok": True, "message": msg, "rows": core.list_leaves()})
                if path == "/api/lan/fw/make":
                    r = core.make_fw_files(PORT)
                    self._audit(me, "lan/fw", str(r.get("folder") or "")[:160])
                    return self._send(200, r)
                if path == "/api/lan/toggle":
                    on = bool(d.get("on"))
                    core.set_lan_on(on)
                    threading.Timer(0.4, lambda: apply_lan(on)).start()
                    self._audit(me, "lan/toggle", "on" if on else "off")
                    return self._send(200, {"ok": True, "on": on,
                                            "message": "تم. البرنامج بقى متاح على الشبكة كمان." if on else "تم. البرنامج رجع على الجهاز ده بس."})
                if path == "/api/sources/retag":
                    n = core.retag_unknown(d.get("source"))
                    self._audit(me, "retag", "%s: %d حركة" % (d.get("source"), n))
                    return self._send(200, {"ok": True, "updated": n, "message": "اتعين مصدر %d حركة." % n})
                if path == "/api/backup":
                    nm = core.backup_now()
                    second = core.bk2_copy(nm)
                    self._audit(me, "backup", nm)
                    return self._send(200, {"ok": True, "name": nm, "secondary": second})
                if path == "/api/backup/secondary":
                    p = core.set_bk2_dir(d.get("path") or "")
                    self._audit(me, "backup/secondary", p or "(مسح)")
                    return self._send(200, {"ok": True, "path": p, "message": ("تم حفظ المجلد: " + p) if p else "تم إلغاء المجلد الإضافي"})
                if path == "/api/restore":
                    safety = core.restore_backup(d["name"], d.get("src") or "local")
                    self._audit(me, "restore", "%s%s (أمان: %s)" % (("من الإضافي: " if d.get("src") == "bk2" else ""), d.get("name"), safety))
                    return self._send(200, {"ok": True, "message": "تمت الاستعادة. اتحفظت نسخة أمان من الحالة السابقة: " + safety})
            self._send(404, {"error": "غير موجود"})
        except Exception as e:
            self._send(500, {"error": str(e)})


def _tcp_open(port, timeout=0.35):
    """في حد سامع على المنفذ ده أصلا؟ (سريع جدا - عشان مانستناش تايم أوت على كل منفذ فاضي)"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", port)); return True
    except Exception:
        return False
    finally:
        try: s.close()
        except Exception: pass


def _probe(port, timeout=1.2):
    """بنسأل المنفذ: مين اللي شغال عليه؟ لو دي نسخة من برنامجنا بنرجع وصفها (النسخة والمجلد)."""
    if not _tcp_open(port):
        return None
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/hello" % port, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        if isinstance(d, dict) and d.get("app") == APP_ID:
            return {"port": port, "version": str(d.get("version") or ""), "root": str(d.get("root") or ""), "pid": d.get("pid")}
    except Exception:
        pass
    # نسخة أقدم من البرنامج: مفيش عندها /api/hello، بس /api/state بيرد بنفس شكلنا
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/state" % port, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        if isinstance(d, dict) and "settings" in d and "today" in d:
            return {"port": port, "version": str(d.get("version") or "أقدم من %s" % core.APP_VERSION),
                    "root": str(d.get("root") or ""), "old_build": True}
    except Exception:
        pass
    return None


def _same_install(info):
    """نفس البرنامج، بنفس النسخة، من نفس المجلد؟"""
    try:
        return bool(info) and not info.get("old_build") and str(info.get("version")) == str(core.APP_VERSION) \
            and os.path.normcase(os.path.realpath(info.get("root") or "")) == os.path.normcase(os.path.realpath(ROOT))
    except Exception:
        return False


def _port_is_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port)); return True
    except OSError:
        return False
    finally:
        try: s.close()
        except Exception: pass


def pick_port(start, tries=20):
    """بنختار منفذ. لو المنفذ عليه نفس النسخة من نفس المجلد بنستخدمه (دبل كليك بيفتح نفس النافذة)،
    ولو عليه نسخة تانية أو نسخة قديمة أو برنامج تاني بنسيب المنفذ ونروح للي بعده."""
    others = []
    for p in range(start, start + tries):
        info = _probe(p)
        if info:
            if _same_install(info):
                return p, "ours", others
            others.append(info)
            continue
        if _port_is_free(p):
            return p, "free", others
    return None, "none", others


def scan_instances(start, tries=20, skip=None):
    """بندور على نسخ تانية من البرنامج شغالة على نفس الجهاز عشان نحذره منها."""
    out = []
    for p in range(start, start + tries):
        if p == skip:
            continue
        info = _probe(p, 0.7)
        if info and not _same_install(info):
            out.append(info)
    return out


def _warn_other_copies():
    """رسالة ويندوز واضحة لو فيه نسخة تانية شغالة، عشان مايتلخبطش بينهم."""
    if not OTHER_INSTANCES or os.name != "nt":
        return
    try:
        import ctypes
        lines = []
        for o in OTHER_INSTANCES:
            lines.append("• إصدار %s على المنفذ %s%s" % (o.get("version") or "؟", o.get("port"),
                                                      (" من المجلد: " + o["root"]) if o.get("root") else ""))
        msg = ("فيه نسخة تانية من البرنامج شغالة بالفعل على الجهاز ده:\n\n" + "\n".join(lines) +
               "\n\nدي النسخة %s اللي انت فتحتها دلوقتي (من المجلد: %s).\n\n"
               "لو شفت شاشة قديمة مفيهاش كلمة مرور، دي النسخة التانية. اقفل النافذة السودا بتاعتها الأول "
               "وبعدين شغّل دي تاني." % (core.APP_VERSION, ROOT))
        ctypes.windll.user32.MessageBoxW(None, msg, core.APP_NAME + " - إصدار " + core.APP_VERSION, 0x40 | 0x1000)
    except Exception:
        pass


def browser_args(url):
    """أوامر فتح نافذة البرنامج: نافذة مستقلة (app) على الشاشة كلها.
    البروفايل منفصل عشان لو إيدج/كروم فاتحين أصلاً مايتجاهلوش أمر التكبير (بيحصل كتير)."""
    args = ["--app=" + url, "--start-maximized", "--window-position=0,0", "--no-first-run", "--no-default-browser-check"]
    try:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        prof = os.path.join(base, "AttendanceDashboard", "browser")
        os.makedirs(prof, exist_ok=True)
        args.append("--user-data-dir=" + prof)
    except Exception:
        pass
    return args


def open_window(url):
    if os.name == "nt":
        for p in (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
                  r"%ProgramFiles%\Google\Chrome\Application\chrome.exe", r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                  r"%LocalAppData%\Google\Chrome\Application\chrome.exe"):
            p = os.path.expandvars(p)
            if os.path.exists(p):
                try:
                    subprocess.Popen([p] + browser_args(url)); return
                except Exception: pass
    try: webbrowser.open(url)
    except Exception: pass


if __name__ == "__main__":
    if core.is_demo():
        if not os.path.exists(core.db_path()): core.reset_demo()
    else:
        core.drop_demo_files()
        core.demo_cleanup()
    core.conn().close()
    try:
        core.seed_machines()
    except Exception:
        pass
    try:
        authlib.clear_sessions()
        core._log("[AUTH] تشغيل جديد: أي جلسة قديمة اتقفلت، البرنامج هيطلب اسم المستخدم وكلمة المرور")
    except Exception:
        pass
    port, state, seen = pick_port(START_PORT)
    if state == "ours":
        try: open_window("http://127.0.0.1:%d" % port)
        except Exception: pass
        print(core.APP_NAME)
        print("Already running on port %d - opened the existing window." % port)
        sys.exit(0)
    if port is None:
        print("ERROR: no free port between %d and %d. Close the other program and try again." % (START_PORT, START_PORT + 19))
        sys.exit(1)
    PORT = port
    if port != START_PORT:
        print("Port %d is taken (another program, or another copy of this program) - starting on %d instead." % (START_PORT, port))
    for o in seen:
        print("Another copy of this program is already running on port %s (version %s) from: %s"
              % (o.get("port"), o.get("version") or "?", o.get("root") or "?"))

    host = "0.0.0.0" if core.lan_on() else "127.0.0.1"
    try:
        SRV = start_server(host, PORT)
        BIND_HOST = host
    except OSError as e:
        print("ERROR: cannot listen on %s:%d - %s" % (host, PORT, e))
        core._log("[NET] فشل فتح المنفذ %s: %s" % (host, e))
        if host == "0.0.0.0":
            try:
                SRV = start_server("127.0.0.1", PORT); BIND_HOST = "127.0.0.1"
                print("Started on this PC only (127.0.0.1).")
            except OSError as e2:
                sys.exit(1)
        else:
            sys.exit(1)
    print(core.APP_NAME)
    print("Version %s - running from: %s" % (core.APP_VERSION, ROOT))
    print("Running at http://127.0.0.1:%d  (close this window to stop)" % PORT)
    if BIND_HOST == "0.0.0.0":
        ip = core.lan_ip()
        if ip: print("LAN: http://%s:%d" % (ip, PORT))
        core._log("[NET] الوصول من الشبكة مفتوح (إعدادك) - الاتصال غير مشفّر، شبكة المكتب بس")
    if "--no-window" not in sys.argv:
        threading.Timer(1.0, open_window, ["http://127.0.0.1:%d" % PORT]).start()
    # تحذير واضح لو فيه نسخة تانية (أو نسخة قديمة) شغالة على نفس الجهاز
    try:
        for o in list(seen) + list(scan_instances(START_PORT, skip=PORT)):
            if not any(x.get("port") == o.get("port") for x in OTHER_INSTANCES):
                OTHER_INSTANCES.append(o)
        for o in OTHER_INSTANCES:
            core._log("[COPY] نسخة تانية من البرنامج شغالة على المنفذ %s (إصدار %s) من المجلد: %s" %
                      (o.get("port"), o.get("version") or "؟", o.get("root") or "؟"))
        if OTHER_INSTANCES:
            threading.Timer(2.0, _warn_other_copies).start()
    except Exception:
        pass
    threading.Thread(target=core.mdb_auto_loop, daemon=True).start()
    threading.Thread(target=core.auto_backup_loop, daemon=True).start()
    threading.Thread(target=core.auto_pull_loop, daemon=True).start()
    threading.Thread(target=core.delivery_loop, daemon=True).start()
    try:
        while True: time.sleep(3600)
    except KeyboardInterrupt: pass
