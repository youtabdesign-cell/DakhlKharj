# -*- coding: utf-8 -*-
"""
DakhlKharj v1.0 - Portable project expense manager
Run with Python 3.10+; build on Windows with build_windows.bat.
"""
import os, sys, sqlite3, shutil, csv, subprocess, traceback, json, hashlib, hmac, secrets, re
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

APP_VERSION = "1.8.0"
APP_NAME = "دخل‌وخرج"

def app_root():
    # In a frozen EXE, keep Data beside the EXE. In source mode, beside this file.
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent

ROOT = app_root()
DATA_DIR = ROOT / "Data"
BACKUP_DIR = DATA_DIR / "Backups"
DB_PATH = DATA_DIR / "database.db"
AUTH_PATH = DATA_DIR / "auth.json"
DATA_DIR.mkdir(exist_ok=True)
BACKUP_DIR.mkdir(exist_ok=True)

def money(n):
    try: return f"{int(n):,}"
    except Exception: return str(n)


def jalali_today():
    g=datetime.now()
    gy,gm,gd=g.year,g.month,g.day
    gdm=[0,31,59,90,120,151,181,212,243,273,304,334]
    gy2=gy+1 if gm>2 else gy
    days=355666+365*gy+(gy2+3)//4-(gy2+99)//100+(gy2+399)//400+gd+gdm[gm-1]
    jy=-1595+33*(days//12053); days%=12053
    jy+=4*(days//1461); days%=1461
    if days>365:
        jy+=(days-1)//365; days=(days-1)%365
    if days<186:
        jm=1+days//31; jd=1+days%31
    else:
        jm=7+(days-186)//30; jd=1+(days-186)%30
    return f"{jy:04d}/{jm:02d}/{jd:02d}"


def gregorian_to_jalali(gy, gm, gd):
    """Convert a Gregorian date to YYYY/MM/DD Jalali format."""
    gdm=[0,31,59,90,120,151,181,212,243,273,304,334]
    gy2=gy+1 if gm>2 else gy
    days=355666+365*gy+(gy2+3)//4-(gy2+99)//100+(gy2+399)//400+gd+gdm[gm-1]
    jy=-1595+33*(days//12053); days%=12053
    jy+=4*(days//1461); days%=1461
    if days>365:
        jy+=(days-1)//365; days=(days-1)%365
    if days<186:
        jm=1+days//31; jd=1+days%31
    else:
        jm=7+(days-186)//30; jd=1+(days-186)%30
    return f"{jy:04d}/{jm:02d}/{jd:02d}"


def normalize_jalali_date(value):
    """Convert Gregorian-looking YYYY/MM/DD or YYYY-MM-DD values; preserve Jalali dates."""
    if value is None:
        return value
    original=str(value)
    raw=original.strip()
    trans=str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    raw=raw.translate(trans)
    match=re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", raw)
    if not match:
        return original
    year,month,day=map(int,match.groups())
    # Jalali dates (e.g. 1405/09/17) are deliberately left unchanged.
    if not 1700 <= year <= 2300:
        return original
    try:
        datetime(year,month,day)
    except ValueError:
        return original
    return gregorian_to_jalali(year,month,day)

class Store:
    def __init__(self):
        self.conn = sqlite3.connect(DB_PATH)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.migrate()

    def migrate(self):
        cur = self.conn.cursor()
        cur.execute("""CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE, description TEXT DEFAULT '',
            created_at TEXT NOT NULL)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NULL REFERENCES projects(id) ON DELETE SET NULL,
            category TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount > 0),
            date TEXT NOT NULL, description TEXT DEFAULT '',
            created_at TEXT NOT NULL)""")
        # Additive migrations preserve all existing projects and expenses.
        expense_columns = {r["name"] for r in cur.execute("PRAGMA table_info(expenses)").fetchall()}
        if "payer_id" not in expense_columns:
            cur.execute("ALTER TABLE expenses ADD COLUMN payer_id INTEGER REFERENCES payers(id) ON DELETE SET NULL")
        cur.execute("""CREATE TABLE IF NOT EXISTS payers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS income_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS incomes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NULL REFERENCES projects(id) ON DELETE SET NULL,
            category_id INTEGER NULL REFERENCES income_categories(id) ON DELETE SET NULL,
            amount INTEGER NOT NULL CHECK(amount > 0),
            date TEXT NOT NULL,
            description TEXT DEFAULT '',
            created_at TEXT NOT NULL)""")
        for name in ("پیش‌پرداخت مشتری", "دریافت مرحله‌ای", "تسویه حساب", "دریافت متفرقه"):
            cur.execute("INSERT OR IGNORE INTO income_categories(name,created_at) VALUES(?,?)",
                        (name, datetime.now().isoformat(timespec="seconds")))
        cur.execute("""CREATE TABLE IF NOT EXISTS payment_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            operation_type TEXT NOT NULL CHECK(operation_type IN ('پرداخت','دریافت')),
            payer_id INTEGER NULL REFERENCES payers(id) ON DELETE SET NULL,
            recipient TEXT NOT NULL,
            amount INTEGER NOT NULL CHECK(amount > 0),
            date TEXT NOT NULL,
            payment_method TEXT DEFAULT '',
            reference TEXT DEFAULT '',
            description TEXT DEFAULT '',
            created_at TEXT NOT NULL)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS counterparties (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL)""")
        payment_columns = {r["name"] for r in cur.execute("PRAGMA table_info(payment_receipts)").fetchall()}
        if "counterparty_id" not in payment_columns:
            cur.execute("ALTER TABLE payment_receipts ADD COLUMN counterparty_id INTEGER REFERENCES counterparties(id) ON DELETE SET NULL")
        # Import names already used as free-text recipients so old records remain selectable.
        old_recipients = cur.execute("SELECT DISTINCT TRIM(recipient) name FROM payment_receipts WHERE TRIM(recipient)<>''").fetchall()
        for old in old_recipients:
            cur.execute("INSERT OR IGNORE INTO counterparties(name,created_at) VALUES(?,?)",
                        (old["name"], datetime.now().isoformat(timespec="seconds")))
        cur.execute("""UPDATE payment_receipts SET counterparty_id=(
            SELECT id FROM counterparties WHERE counterparties.name=TRIM(payment_receipts.recipient)
            ) WHERE counterparty_id IS NULL AND TRIM(recipient)<>''""")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_payment_receipts_date ON payment_receipts(date)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_payment_receipts_payer ON payment_receipts(payer_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_payment_receipts_counterparty ON payment_receipts(counterparty_id)")

        # Convert legacy Gregorian transaction dates to Jalali, while preserving
        # dates already entered in Jalali. Back up the database before conversion.
        date_updates=[]
        for table in ("expenses", "incomes", "payment_receipts"):
            for row in cur.execute(f"SELECT id,date FROM {table}").fetchall():
                converted=normalize_jalali_date(row["date"])
                if converted != row["date"]:
                    date_updates.append((table,row["id"],converted))
        if date_updates:
            # Finalize schema migrations before invoking SQLite's backup API.
            self.conn.commit()
            stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path=BACKUP_DIR/f"before_jalali_date_conversion_{stamp}.db"
            backup_conn=sqlite3.connect(backup_path)
            self.conn.backup(backup_conn)
            backup_conn.close()
            for table,record_id,converted in date_updates:
                cur.execute(f"UPDATE {table} SET date=? WHERE id=?",(converted,record_id))

        cur.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version','5')")
        cur.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('app_version','1.8.0')")
        self.conn.commit()

    def backup(self, label="auto"):
        stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
        target=BACKUP_DIR/f"{label}_{stamp}.db"
        dest=sqlite3.connect(target)
        self.conn.backup(dest)
        dest.close()
        # Keep latest 30 automatic backups
        backups=sorted(BACKUP_DIR.glob("auto_*.db"), key=lambda p:p.stat().st_mtime, reverse=True)
        for old in backups[30:]:
            try: old.unlink()
            except OSError: pass
        return target

    def close(self): self.conn.close()

class App(tk.Tk):
    # Light, high-contrast daytime palette
    BG="#f3f6fb"; PANEL="#ffffff"; PANEL2="#eef3f9"; FG="#172033"
    MUTED="#64748b"; ACCENT="#2563eb"; GREEN="#059669"; RED="#dc2626"
    CATEGORIES=["مصالح","دستمزد","حمل‌ونقل","تجهیزات","اجاره","خدمات","سایر"]

    def __init__(self):
        super().__init__()
        self.title(f"دخل‌وخرج | نسخه {APP_VERSION}")
        screen_w=self.winfo_screenwidth();screen_h=self.winfo_screenheight()
        win_w=max(560,min(1440,int(screen_w*0.90)))
        win_h=max(420,min(900,int(screen_h*0.85)))
        self.geometry(f"{win_w}x{win_h}+{max(0,(screen_w-win_w)//2)}+{max(0,(screen_h-win_h)//2)}")
        self.minsize(min(760,win_w),min(520,win_h))
        self.configure(bg=self.BG)
        self.store=Store()
        self.protocol("WM_DELETE_WINDOW",self.on_close)
        self.style=ttk.Style(self)
        try: self.style.theme_use("clam")
        except: pass
        self.style.configure("Treeview",background="#ffffff",foreground="#1e293b",
            fieldbackground="#ffffff",rowheight=42,borderwidth=0,font=("Tahoma",10))
        self.style.configure("Treeview.Heading",background="#eaf0f8",foreground="#243247",
            relief="flat",font=("Tahoma",10,"bold"),padding=(12,11))
        self.style.map("Treeview",background=[("selected","#dbeafe")],foreground=[("selected","#1e3a8a")])
        self.style.configure("TCombobox",fieldbackground="#f8fafc",background="#f8fafc",
            foreground="#172033",arrowcolor="#475569",padding=9)
        self.style.configure("TButton",font=("Tahoma",9,"bold"),padding=(12,8))
        self.style.configure("Vertical.TScrollbar",background="#dbe4ef",troughcolor="#f1f5f9",borderwidth=0,arrowsize=14)
        # Keep the Tk root mapped while the modal login Toplevel is created.
        # A withdrawn transient parent can cause the login window to remain hidden
        # on some Windows/PyInstaller combinations.
        self.after(300,self.show_login)

    def show_login(self):
        first_run=not AUTH_PATH.exists()
        win=tk.Toplevel(self)
        win.title("ورود امن به دخل‌وخرج")
        win.configure(bg="#f3f6fb"); win.resizable(False,False); win.transient(self); win.grab_set()
        w,h=440,(350 if first_run else 290)
        x=(win.winfo_screenwidth()-w)//2; y=(win.winfo_screenheight()-h)//2
        win.geometry(f"{w}x{h}+{x}+{y}")
        tk.Label(win,text="🔐",bg="#f3f6fb",fg="#1e3a8a",font=("Tahoma",28)).pack(pady=(18,2))
        tk.Label(win,text=("ساخت رمز عبور مدیر" if first_run else "ورود به نرم‌افزار دخل‌وخرج"),
                 bg="#f3f6fb",fg="#172554",font=("Tahoma",16,"bold")).pack(pady=(0,8))
        tk.Label(win,text=("برای اولین ورود، یک رمز عبور تعیین کنید." if first_run else "برای ادامه، رمز عبور خود را وارد کنید."),
                 bg="#f3f6fb",fg="#64748b",font=("Tahoma",9)).pack(pady=(0,14))
        panel=tk.Frame(win,bg="white",padx=24,pady=18,highlightbackground="#dbe4ef",highlightthickness=1)
        panel.pack(fill="x",padx=24)
        tk.Label(panel,text="رمز عبور",bg="white",fg="#334155",font=("Tahoma",9,"bold")).pack(anchor="e")
        password=tk.StringVar()
        e=tk.Entry(panel,textvariable=password,show="●",justify="center",font=("Tahoma",13),relief="flat",
                   bg="#f1f5f9",highlightthickness=1,highlightbackground="#cbd5e1")
        e.pack(fill="x",pady=(6,12),ipady=8)
        confirm=tk.StringVar()
        if first_run:
            tk.Label(panel,text="تکرار رمز عبور",bg="white",fg="#334155",font=("Tahoma",9,"bold")).pack(anchor="e")
            ce=tk.Entry(panel,textvariable=confirm,show="●",justify="center",font=("Tahoma",13),relief="flat",
                        bg="#f1f5f9",highlightthickness=1,highlightbackground="#cbd5e1")
            ce.pack(fill="x",pady=(6,0),ipady=8)
        def submit():
            pw=password.get()
            if first_run:
                if len(pw)<6:
                    messagebox.showwarning("رمز کوتاه","رمز عبور باید حداقل ۶ کاراکتر باشد.",parent=win); return
                if pw!=confirm.get():
                    messagebox.showerror("عدم تطابق","رمز عبور و تکرار آن یکسان نیست.",parent=win); return
                salt=secrets.token_bytes(16)
                digest=hashlib.pbkdf2_hmac("sha256",pw.encode("utf-8"),salt,310000)
                AUTH_PATH.write_text(json.dumps({"salt":salt.hex(),"hash":digest.hex(),"iterations":310000}),encoding="utf-8")
            else:
                try:
                    saved=json.loads(AUTH_PATH.read_text(encoding="utf-8"))
                    actual=hashlib.pbkdf2_hmac("sha256",pw.encode("utf-8"),bytes.fromhex(saved["salt"]),int(saved.get("iterations",310000)))
                    if not hmac.compare_digest(actual,bytes.fromhex(saved["hash"])):
                        messagebox.showerror("رمز اشتباه","رمز عبور صحیح نیست.",parent=win)
                        password.set(""); e.focus_set(); return
                except Exception:
                    messagebox.showerror("خطا","فایل تنظیمات رمز عبور قابل خواندن نیست.",parent=win); return
            win.grab_release(); win.destroy(); self.deiconify(); self.build(); self.refresh_all()
        tk.Button(win,text=("ثبت رمز و ورود" if first_run else "ورود به نرم‌افزار"),command=submit,
                  bg="#2455d6",fg="white",activebackground="#1d4ed8",activeforeground="white",
                  relief="flat",font=("Tahoma",10,"bold"),cursor="hand2",pady=10).pack(fill="x",padx=24,pady=16)
        win.bind("<Return>",lambda e:submit())
        win.protocol("WM_DELETE_WINDOW",self.destroy)
        e.focus_set()

    def label(self,parent,text,size=10,color=None,bold=False):
        return tk.Label(parent,text=text,bg=parent.cget("bg"),fg=color or self.FG,
                        font=("Tahoma",size,"bold" if bold else "normal"))

    def button(self,parent,text,command,kind="normal"):
        colors={"normal":("#e2e8f0","#1e293b"),"accent":("#2563eb","white"),
                "green":("#059669","white"),"red":("#dc2626","white")}
        bg,fg=colors[kind]
        active = {"normal":"#cbd5e1","accent":"#1d4ed8","green":"#047857","red":"#b91c1c"}[kind]
        return tk.Button(parent,text=text,command=command,bg=bg,fg=fg,
                         activebackground=active,activeforeground=fg,relief="raised",bd=1,
                         highlightthickness=0,padx=16,pady=9,cursor="hand2",
                         font=("Tahoma",9,"bold"))

    def entry(self,parent,var,width=20):
        return tk.Entry(parent,textvariable=var,width=width,bg=self.PANEL2,fg=self.FG,
                        insertbackground=self.FG,relief="flat",font=("Tahoma",10),
                        highlightthickness=1,highlightbackground="#cbd5e1")

    def build(self):
        # Responsive workspace: both navigation and page content can scroll in smaller windows.
        self.configure(bg="#f4f7fc")
        top=tk.Frame(self,bg="#10264a",height=82); top.pack(fill="x"); top.pack_propagate(False)
        brand=tk.Frame(top,bg="#10264a"); brand.pack(side="right",padx=28,pady=13)
        tk.Label(brand,text="◈  دخل‌وخرج",bg="#10264a",fg="white",
                 font=("Tahoma",21,"bold")).pack(anchor="e")
        tk.Label(brand,text="سامانه مدیریت مالی پروژه‌ها",bg="#10264a",fg="#b9c9e5",
                 font=("Tahoma",9)).pack(anchor="e",pady=(2,0))
        tk.Label(top,text=f"امروز  {jalali_today()}   |   نسخه {APP_VERSION}",bg="#10264a",fg="#dce7f8",
                 font=("Tahoma",10,"bold")).pack(side="left",padx=28,pady=28)
        body=tk.Frame(self,bg=self.BG); body.pack(fill="both",expand=True)
        sidebar=tk.Frame(body,bg="#142b50",width=218); sidebar.pack(side="right",fill="y"); sidebar.pack_propagate(False)
        tk.Label(sidebar,text="منوی اصلی",bg="#142b50",fg="#9fb5d6",
                 font=("Tahoma",9,"bold")).pack(anchor="e",padx=22,pady=(18,7))
        nav_area=tk.Frame(sidebar,bg="#142b50"); nav_area.pack(fill="both",expand=True)
        nav_canvas=tk.Canvas(nav_area,bg="#142b50",highlightthickness=0)
        nav_canvas.pack(fill="both",expand=True)
        nav_inner=tk.Frame(nav_canvas,bg="#142b50")
        nav_window=nav_canvas.create_window((0,0),window=nav_inner,anchor="nw")
        nav_inner.bind("<Configure>",lambda e:nav_canvas.configure(scrollregion=nav_canvas.bbox("all")))
        nav_canvas.bind("<Configure>",lambda e:nav_canvas.itemconfigure(nav_window,width=e.width))
        nav_items=[("⌂   داشبورد",self.show_dashboard),("＋   ثبت هزینه",self.show_add_expense),
            ("▤   فهرست هزینه‌ها",self.show_expenses),("＋   ثبت درآمد",self.show_add_income),
            ("▥   فهرست درآمدها",self.show_incomes),("♙   هزینه‌کنندگان",self.show_payers),
            ("♧   طرف حساب‌ها",self.show_counterparties),("▰   مدیریت پروژه‌ها",self.show_projects),
            ("⇄   پرداخت و دریافت",self.show_payment_receipts),("◷   گزارش‌های مالی",self.show_reports),
            ("▣   پشتیبان‌گیری",self.backup_now)]
        self._nav_buttons=[]
        def activate_nav(selected, callback):
            for item in self._nav_buttons:
                item.configure(bg=("#d6ad55" if item is selected else "#1b365f"),
                               fg=("#142b50" if item is selected else "#f8fafc"))
            self._active_nav=selected
            callback()
        for txt,cmd in nav_items:
            b=tk.Button(nav_inner,text=txt,command=lambda w=None,fn=cmd: activate_nav(w,fn),anchor="e",
                bg="#1b365f",fg="#f8fafc",activebackground="#d6ad55",activeforeground="#142b50",
                relief="flat",bd=0,font=("Tahoma",10,"bold"),padx=18,pady=9,cursor="hand2",highlightthickness=0)
            b.configure(command=lambda w=b,fn=cmd: activate_nav(w,fn))
            b.pack(fill="x",padx=10,pady=3)
            self._nav_buttons.append(b)
            b.bind("<Enter>",lambda e,w=b: w.configure(bg=("#d6ad55" if getattr(self,"_active_nav",None) is w else "#294a78")))
            b.bind("<Leave>",lambda e,w=b: w.configure(bg=("#d6ad55" if getattr(self,"_active_nav",None) is w else "#1b365f")))
        if self._nav_buttons:
            self._nav_buttons[0].configure(bg="#d6ad55",fg="#142b50")
            self._active_nav=self._nav_buttons[0]
        nav_canvas.bind("<MouseWheel>",lambda e:nav_canvas.yview_scroll(int(-e.delta/120),"units"))
        tk.Label(sidebar,text="اطلاعات شما در پوشه Data\nذخیره می‌شود و مستقل از برنامه است.",
                 bg="#142b50",fg="#a9bbd5",justify="right",font=("Tahoma",8),
                 wraplength=190).pack(side="bottom",anchor="e",padx=18,pady=(5,12))
        main=tk.Frame(body,bg=self.BG); main.pack(side="left",fill="both",expand=True)
        pagebar=tk.Frame(main,bg="#ffffff",height=48,highlightbackground="#e3eaf3",highlightthickness=1)
        pagebar.pack(fill="x")
        tk.Label(pagebar,text="فضای کاری  /  مدیریت مالی",bg="white",fg="#52627a",
                 font=("Tahoma",9,"bold")).pack(side="right",padx=24,pady=14)
        work=tk.Frame(main,bg=self.BG); work.pack(fill="both",expand=True)
        self.content_canvas=tk.Canvas(work,bg=self.BG,highlightthickness=0)
        content_scroll=ttk.Scrollbar(work,orient="vertical",command=self.content_canvas.yview)
        self.content_canvas.configure(yscrollcommand=content_scroll.set)
        content_scroll.pack(side="right",fill="y")
        self.content_canvas.pack(side="left",fill="both",expand=True)
        self.content=tk.Frame(self.content_canvas,bg=self.BG)
        self._content_window=self.content_canvas.create_window((24,18),window=self.content,anchor="nw")
        self.content.bind("<Configure>",lambda e:self.content_canvas.configure(scrollregion=self.content_canvas.bbox("all")))
        self.content_canvas.bind("<Configure>",lambda e:self.content_canvas.itemconfigure(self._content_window,width=max(1,e.width-48)))
        self.content_canvas.bind("<MouseWheel>",lambda e:self.content_canvas.yview_scroll(int(-e.delta/120),"units"))
        self.content.bind("<Enter>",lambda e:self.content_canvas.bind_all("<MouseWheel>",lambda ev:self.content_canvas.yview_scroll(int(-ev.delta/120),"units")))
        self.content.bind("<Leave>",lambda e:self.content_canvas.unbind_all("<MouseWheel>"))
        self.status=tk.Label(main,text=f"●  آماده به کار     |     ذخیره اطلاعات در پوشه Data     |     {jalali_today()}",
            bg="#eaf0f7",fg="#64748b",anchor="w",font=("Tahoma",8),padx=16,pady=9)
        self.status.pack(fill="x",side="bottom")

    def clear(self):
        for w in self.content.winfo_children(): w.destroy()
        if hasattr(self, "content_canvas"):
            self.content_canvas.yview_moveto(0)

    def card(self,parent,title,value,color=None,icon="●",hint=""):
        accent=color or self.ACCENT
        outer=tk.Frame(parent,bg="#dce5f0",padx=1,pady=1)
        f=tk.Frame(outer,bg="#ffffff",padx=18,pady=15)
        f.pack(fill="both",expand=True)
        top=tk.Frame(f,bg="#ffffff"); top.pack(fill="x")
        tk.Label(top,text=icon,bg=accent,fg="white",font=("Tahoma",14,"bold"),
                 width=3,height=1,pady=5).pack(side="right")
        tk.Label(top,text=title,bg="#ffffff",fg="#64748b",font=("Tahoma",9,"bold")).pack(side="right",padx=10)
        tk.Label(f,text=value,bg="#ffffff",fg=accent,font=("Tahoma",18,"bold")).pack(anchor="e",pady=(13,2))
        if hint:
            tk.Label(f,text=hint,bg="#ffffff",fg="#94a3b8",font=("Tahoma",8)).pack(anchor="e")
        return outer

    def totals(self):
        c=self.store.conn
        total=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses").fetchone()[0]
        projects=c.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        count=c.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        general=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE project_id IS NULL").fetchone()[0]
        return total,projects,count,general

    def show_dashboard(self):
        self.clear()
        c=self.store.conn
        total=int(c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses").fetchone()[0] or 0)
        income=int(c.execute("SELECT COALESCE(SUM(amount),0) FROM incomes").fetchone()[0] or 0)
        projects=int(c.execute("SELECT COUNT(*) FROM projects").fetchone()[0] or 0)
        expense_count=int(c.execute("SELECT COUNT(*) FROM expenses").fetchone()[0] or 0)
        # Palette inspired by the supplied navy / gold dashboard reference.
        navy="#102b50"; navy2="#173b68"; gold="#d6ad55"; pale="#f8fbff"
        muted="#708198"; green="#16a56b"; red="#e05252"; blue="#2878d0"

        # Header strip with the live Jalali date.
        hero=tk.Frame(self.content,bg=navy,highlightbackground="#d8b96c",highlightthickness=1)
        hero.pack(fill="x",pady=(0,14))
        hero_inner=tk.Frame(hero,bg=navy); hero_inner.pack(fill="x",padx=20,pady=15)
        tk.Label(hero_inner,text="نمای کلی وضعیت مالی",bg=navy,fg="white",
                 font=("Tahoma",18,"bold")).pack(side="right",anchor="e")
        tk.Label(hero_inner,text=f"امروز  {jalali_today()}   |   خلاصه عملکرد مالی پروژه‌ها",
                 bg=navy,fg="#d5e2f2",font=("Tahoma",9,"bold")).pack(side="left",anchor="w")

        # Four data cards; no income-minus-expense balance card by design.
        cards=tk.Frame(self.content,bg=self.BG); cards.pack(fill="x",pady=(0,13))
        card_data=[("مجموع درآمدها",income,green,"⬆","درآمدهای ثبت‌شده",True),
                   ("مجموع هزینه‌ها",total,red,"▤","هزینه‌های ثبت‌شده",True),
                   ("پروژه‌های فعال",projects,blue,"▦","تعداد پروژه‌ها",False),
                   ("تعداد هزینه‌ها",expense_count,"#b58a32","●","تعداد اسناد هزینه",False)]
        for idx,(title,value,color,icon,hint,is_money) in enumerate(card_data):
            outer=tk.Frame(cards,bg="#dce5ef",padx=1,pady=1)
            outer.pack(side="right",fill="both",expand=True,padx=(4 if idx else 0,4))
            face=tk.Frame(outer,bg="white",padx=13,pady=12); face.pack(fill="both",expand=True)
            top=tk.Frame(face,bg="white"); top.pack(fill="x")
            tk.Label(top,text=icon,bg=color,fg="white",font=("Tahoma",14,"bold"),
                     width=3,pady=4).pack(side="right")
            tk.Label(top,text=title,bg="white",fg="#30435d",font=("Tahoma",9,"bold")).pack(side="right",padx=8)
            amount_lbl=tk.Label(face,text="0",bg="white",fg=color,font=("Tahoma",16,"bold"))
            amount_lbl.pack(anchor="e",pady=(10,0))
            tk.Label(face,text=hint,bg="white",fg=muted,font=("Tahoma",8)).pack(anchor="e",pady=(3,0))
            # Count-up effect uses the actual database value, not placeholder figures.
            if isinstance(value,int) and value>0:
                steps=18; interval=24
                def tick(label=amount_lbl,target=value,n=0,total_steps=steps,with_unit=is_money):
                    try:
                        if not label.winfo_exists(): return
                        current=target if n>=total_steps else int(target*n/total_steps)
                        label.configure(text=money(current)+(" تومان" if with_unit else ""))
                        if n<total_steps:
                            self.after(interval,lambda:tick(label,target,n+1,total_steps,with_unit))
                    except tk.TclError:
                        return
                tick()
            else:
                amount_lbl.configure(text=(money(value)+(" تومان" if is_money else "")))

        # Quick actions, styled as prominent compact buttons.
        quick=tk.Frame(self.content,bg=self.BG); quick.pack(fill="x",pady=(0,14))
        tk.Label(quick,text="دسترسی سریع",bg=self.BG,fg=navy,font=("Tahoma",10,"bold")).pack(side="right",padx=(0,8))
        for text,cmd,bg,fg in [
            ("＋ ثبت هزینه جدید",self.show_add_expense,navy,"white"),
            ("↗ ثبت درآمد جدید",self.show_add_income,"#dff6e9","#087b4b"),
            ("⇄ پرداخت و دریافت",self.show_payment_receipts,"#eee9ff","#6044b4"),
            ("▥ گزارش‌ها",self.show_reports,"#e5efff","#245eae")]:
            b=tk.Button(quick,text=text,command=cmd,bg=bg,fg=fg,activebackground=gold,
                        activeforeground=navy,relief="flat",bd=0,padx=13,pady=9,
                        font=("Tahoma",9,"bold"),cursor="hand2")
            b.pack(side="right",padx=4)
            b.bind("<Enter>",lambda e,w=b:w.configure(highlightthickness=1,highlightbackground=gold))
            b.bind("<Leave>",lambda e,w=b:w.configure(highlightthickness=0))

        # Main analytics row: six-month comparison and real project expense mix.
        analytics=tk.Frame(self.content,bg=self.BG); analytics.pack(fill="x",pady=(0,13))
        left=tk.Frame(analytics,bg="white",highlightbackground="#dbe4ef",highlightthickness=1)
        left.pack(side="left",fill="both",expand=True,padx=(0,7))
        right=tk.Frame(analytics,bg="white",highlightbackground="#dbe4ef",highlightthickness=1,width=310)
        right.pack(side="right",fill="both",padx=(7,0)); right.pack_propagate(False)
        def panel_title(parent,title,icon):
            bar=tk.Frame(parent,bg=navy2); bar.pack(fill="x")
            tk.Label(bar,text=f"{icon}  {title}",bg=navy2,fg="white",
                     font=("Tahoma",10,"bold"),anchor="e",padx=13,pady=10).pack(fill="x")
        panel_title(left,"مقایسه ماهانه درآمد و هزینه","▥")
        panel_title(right,"توزیع هزینه‌ها بر اساس پروژه","◉")

        # Build the last six Jalali month keys and query actual saved rows.
        jy,jm,_=map(int,jalali_today().split("/"))
        month_names=["فروردین","اردیبهشت","خرداد","تیر","مرداد","شهریور","مهر","آبان","آذر","دی","بهمن","اسفند"]
        month_keys=[]
        for back in range(5,-1,-1):
            yy,mm=jy,jm-back
            while mm<=0: yy-=1; mm+=12
            month_keys.append((yy,mm))
        monthly=[]
        for yy,mm in month_keys:
            prefix=f"{yy:04d}/{mm:02d}/"
            ex=int(c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE date LIKE ?",(prefix+"%",)).fetchone()[0] or 0)
            inc=int(c.execute("SELECT COALESCE(SUM(amount),0) FROM incomes WHERE date LIKE ?",(prefix+"%",)).fetchone()[0] or 0)
            monthly.append((month_names[mm-1],inc,ex))
        chart=tk.Canvas(left,height=220,bg="white",highlightthickness=0)
        chart.pack(fill="both",expand=True,padx=12,pady=8)
        def draw_monthly(_event=None):
            chart.delete("all"); w=max(chart.winfo_width(),380); h=max(chart.winfo_height(),190)
            pad_l,pad_r,pad_t,pad_b=52,18,18,34
            plot_w=w-pad_l-pad_r; plot_h=h-pad_t-pad_b
            maxv=max([max(a,b) for _,a,b in monthly]+[1]); step=10**max(0,len(str(maxv))-1)
            ceiling=((maxv+step-1)//step)*step
            for k in range(5):
                y=pad_t+plot_h*k/4
                chart.create_line(pad_l,y,w-pad_r,y,fill="#e9eef5")
                chart.create_text(pad_l-8,y,text=money(int(ceiling*(4-k)/4)),anchor="e",fill="#718198",font=("Tahoma",7))
            group=plot_w/6; bw=max(7,min(22,group*.25))
            for i,(name,inc,ex) in enumerate(monthly):
                center=pad_l+group*(i+.5)
                for val,xoff,color in ((inc,-bw-2,green),(ex,2,red)):
                    bh=plot_h*val/ceiling if ceiling else 0
                    chart.create_rectangle(center+xoff,pad_t+plot_h-bh,center+xoff+bw,pad_t+plot_h,
                                           fill=color,outline="")
                chart.create_text(center,pad_t+plot_h+17,text=name,fill="#42536b",font=("Tahoma",8))
        chart.bind("<Configure>",draw_monthly)
        chart.after(80,draw_monthly)
        legend=tk.Frame(left,bg="white"); legend.pack(anchor="center",pady=(0,9))
        for label,color in (("درآمدها",green),("هزینه‌ها",red)):
            tk.Label(legend,text="●",fg=color,bg="white",font=("Tahoma",10)).pack(side="right",padx=(8,2))
            tk.Label(legend,text=label,fg="#53657c",bg="white",font=("Tahoma",8)).pack(side="right",padx=(0,12))

        all_distribution=c.execute("""SELECT COALESCE(p.name,'عمومی') name, SUM(e.amount) amount
            FROM expenses e LEFT JOIN projects p ON p.id=e.project_id
            GROUP BY e.project_id ORDER BY amount DESC""").fetchall()
        distribution=list(all_distribution[:4])
        if len(all_distribution)>4:
            distribution.append({"name":"سایر پروژه‌ها",
                                 "amount":sum(int(r["amount"] or 0) for r in all_distribution[4:])})
        donut=tk.Canvas(right,width=170,height=170,bg="white",highlightthickness=0)
        donut.pack(pady=(10,0))
        palette=["#2878d0","#f39a28","#22a66a","#8b6bd6","#d6ad55"]
        total_mix=sum(int(r["amount"] or 0) for r in distribution)
        if total_mix:
            angle=0
            for i,r in enumerate(distribution):
                extent=360*int(r["amount"])/total_mix
                donut.create_arc(18,12,152,146,start=angle,extent=extent,style="arc",
                                 outline=palette[i%len(palette)],width=19)
                angle+=extent
            donut.create_text(85,72,text=money(total_mix),fill=navy,font=("Tahoma",10,"bold"))
            donut.create_text(85,91,text="تومان",fill=muted,font=("Tahoma",8))
        else:
            donut.create_oval(22,16,148,142,outline="#e8eef5",width=18)
            donut.create_text(85,79,text="بدون هزینه",fill=muted,font=("Tahoma",9,"bold"))
        legend_box=tk.Frame(right,bg="white"); legend_box.pack(fill="x",padx=14,pady=(0,12))
        if distribution:
            for i,r in enumerate(distribution):
                line=tk.Frame(legend_box,bg="white"); line.pack(fill="x",pady=2)
                tk.Label(line,text="●",bg="white",fg=palette[i%len(palette)],font=("Tahoma",9)).pack(side="right")
                tk.Label(line,text=r["name"],bg="white",fg="#42536b",font=("Tahoma",8)).pack(side="right",padx=5)
                tk.Label(line,text=money(r["amount"]),bg="white",fg="#42536b",font=("Tahoma",8,"bold")).pack(side="left")
        else:
            tk.Label(legend_box,text="هنوز هزینه‌ای برای پروژه‌ها ثبت نشده است",bg="white",fg=muted,
                     font=("Tahoma",8)).pack(anchor="center")

        # Latest real records in two aligned panels.
        tables=tk.Frame(self.content,bg=self.BG); tables.pack(fill="both",expand=True,pady=(0,8))
        exp_panel=tk.Frame(tables,bg="white",highlightbackground="#dbe4ef",highlightthickness=1)
        exp_panel.pack(side="left",fill="both",expand=True,padx=(0,7))
        inc_panel=tk.Frame(tables,bg="white",highlightbackground="#dbe4ef",highlightthickness=1)
        inc_panel.pack(side="right",fill="both",expand=True,padx=(7,0))
        panel_title(exp_panel,"آخرین هزینه‌های ثبت‌شده","▤")
        panel_title(inc_panel,"آخرین درآمدهای ثبت‌شده","↗")
        exrows=c.execute("""SELECT e.date,COALESCE(p.name,'عمومی') project,e.category,e.description,e.amount
            FROM expenses e LEFT JOIN projects p ON p.id=e.project_id ORDER BY e.id DESC LIMIT 5""").fetchall()
        inrows=c.execute("""SELECT i.date,COALESCE(p.name,'عمومی') project,i.description,i.amount
            FROM incomes i LEFT JOIN projects p ON p.id=i.project_id ORDER BY i.id DESC LIMIT 5""").fetchall()
        for parent,rows,cols,heads in [
            (exp_panel,exrows,("date","project","category","amount"),("تاریخ","پروژه","دسته‌بندی","مبلغ (تومان)")),
            (inc_panel,inrows,("date","project","description","amount"),("تاریخ","پروژه","شرح","مبلغ (تومان)"))]:
            wrap=tk.Frame(parent,bg="white"); wrap.pack(fill="both",expand=True,padx=8,pady=8)
            tree=ttk.Treeview(wrap,columns=cols,show="headings",height=5)
            for col,heading in zip(cols,heads):
                tree.heading(col,text=heading); tree.column(col,anchor="center",width=112,stretch=True)
            tree.pack(fill="both",expand=True)
            tree.tag_configure("odd",background="#f3f7fc")
            for n,row in enumerate(rows):
                vals=[]
                for col in cols:
                    val=row[col]
                    vals.append(money(val) if col=="amount" else (val or "—"))
                tree.insert("","end",values=vals,tags=("odd" if n%2 else "even",))
            if not rows:
                tk.Label(parent,text="هنوز اطلاعاتی ثبت نشده است",bg="white",fg=muted,
                         font=("Tahoma",8)).pack(pady=(0,8))

        tk.Label(self.content,text="پرداخت و دریافت در دفتر مستقل خود نگهداری می‌شود و در مجموع درآمد و هزینه محاسبه نمی‌شود.",
                 bg=self.BG,fg="#718198",font=("Tahoma",8)).pack(anchor="e",pady=(4,8))

    def expense_table(self,parent,rows=None,limit=None):
        cols=("date","project","payer","category","description","amount")
        headings={"date":"تاریخ","project":"پروژه","payer":"هزینه‌کننده","category":"دسته‌بندی","description":"شرح","amount":"مبلغ (تومان)"}
        wrap=tk.Frame(parent,bg=self.BG); wrap.pack(fill="both",expand=True)
        tree=ttk.Treeview(wrap,columns=cols,show="headings")
        for col in cols:
            tree.heading(col,text=headings[col],anchor="center")
            tree.column(col,anchor="center",width=150 if col!="description" else 280)
        tree.pack(side="left",fill="both",expand=True)
        sb=ttk.Scrollbar(wrap,orient="vertical",command=tree.yview); sb.pack(side="right",fill="y")
        tree.configure(yscrollcommand=sb.set)
        if rows is None:
            sql="""SELECT e.*, COALESCE(p.name,'عمومی') project, COALESCE(py.name,'—') payer
                   FROM expenses e LEFT JOIN projects p ON p.id=e.project_id
                   LEFT JOIN payers py ON py.id=e.payer_id ORDER BY e.id DESC"""
            if limit: sql+=f" LIMIT {int(limit)}"
            rows=self.store.conn.execute(sql).fetchall()
        for r in rows:
            tree.insert("","end",iid=str(r["id"]),values=(r["date"],r["project"],r["payer"] if "payer" in r.keys() else "—",
                        r["category"],r["description"],money(r["amount"])))
        return tree

    def show_add_expense(self):
        self.clear()
        self.label(self.content,"ثبت هزینه جدید",18,bold=True).pack(anchor="e",pady=(0,16))
        form=tk.Frame(self.content,bg=self.PANEL,padx=24,pady=22); form.pack(anchor="e",fill="x")
        project_var=tk.StringVar(value="بدون پروژه")
        projects=self.store.conn.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        project_map={"بدون پروژه":None}
        for p in projects: project_map[p["name"]]=p["id"]
        cat=tk.StringVar(value=self.CATEGORIES[0]); amount=tk.StringVar()
        payer_rows=self.store.conn.execute("SELECT id,name FROM payers ORDER BY name").fetchall()
        payer_map={"انتخاب نشده":None}
        for person in payer_rows: payer_map[person["name"]]=person["id"]
        payer_var=tk.StringVar(value="انتخاب نشده")
        date=tk.StringVar(value=jalali_today()); desc=tk.StringVar()
        self.form_field(form,"پروژه",ttk.Combobox(form,textvariable=project_var,values=list(project_map),state="readonly",width=35))
        self.form_field(form,"هزینه‌کننده",ttk.Combobox(form,textvariable=payer_var,values=list(payer_map),state="readonly",width=35))
        self.form_field(form,"دسته‌بندی",ttk.Combobox(form,textvariable=cat,values=self.CATEGORIES,state="readonly",width=35))
        amount_entry=self.entry(form,amount,38)
        amount_entry.bind("<KeyRelease>",lambda e:self.format_amount_entry(amount_entry,amount))
        self.form_field(form,"مبلغ (تومان)  |  جداکننده سه‌رقمی با /",amount_entry)
        self.form_field(form,"تاریخ شمسی (سال/ماه/روز)",self.entry(form,date,38))
        self.form_field(form,"شرح هزینه",self.entry(form,desc,55))
        def save():
            try:
                a=int(amount.get().replace(",","").replace("/","").replace("٬","").strip())
                if a<=0: raise ValueError()
                d=normalize_jalali_date(date.get().strip())
                if not d: raise ValueError()
                self.store.backup()
                self.store.conn.execute("""INSERT INTO expenses(project_id,payer_id,category,amount,date,description,created_at)
                    VALUES(?,?,?,?,?,?,?)""",(project_map.get(project_var.get()),payer_map.get(payer_var.get()),cat.get(),a,d,desc.get().strip(),
                    datetime.now().isoformat(timespec="seconds")))
                self.store.conn.commit()
                messagebox.showinfo("ثبت شد","هزینه با موفقیت ثبت شد.")
                self.show_expenses()
            except ValueError:
                messagebox.showerror("ورودی نامعتبر","مبلغ باید عدد صحیح بزرگ‌تر از صفر و تاریخ الزامی است.")
            except Exception as e: messagebox.showerror("خطا",str(e))
        self.button(form,"ثبت هزینه",save,"green").pack(anchor="e",pady=(18,0))

    def format_amount_entry(self, widget, variable):
        raw=variable.get().replace("/","").replace(",","").replace(" ","")
        digits="".join(ch for ch in raw if ch.isdigit())
        if not digits:
            variable.set(""); return
        formatted=f"{int(digits):,}".replace(",","/")
        if variable.get()!=formatted:
            variable.set(formatted)
            widget.icursor(tk.END)

    def form_field(self,parent,title,widget):
        # Pack each widget into its actual Tk master; Tk does not allow
        # packing a child widget into a sibling frame.
        self.label(parent,title,10,self.MUTED).pack(anchor="e",pady=(8,2))
        widget.pack(anchor="e",ipady=5,pady=(0,5))

    def show_payers(self):
        self.clear()
        self.label(self.content,"👤 مدیریت هزینه‌کنندگان / تنخواه‌داران",18,bold=True).pack(anchor="e",pady=(0,14))
        form=tk.Frame(self.content,bg=self.PANEL,padx=18,pady=16); form.pack(fill="x")
        name=tk.StringVar()
        self.form_field(form,"نام و نام خانوادگی",self.entry(form,name,38))
        holder=tk.Frame(self.content,bg=self.BG); holder.pack(fill="both",expand=True,pady=12)
        def load():
            for w in holder.winfo_children(): w.destroy()
            tree=ttk.Treeview(holder,columns=("name","count","total"),show="headings")
            for c,h in zip(("name","count","total"),("نام هزینه‌کننده","تعداد هزینه‌ها","مجموع هزینه (تومان)")):
                tree.heading(c,text=h); tree.column(c,anchor="center",width=220)
            tree.pack(fill="both",expand=True)
            rows=self.store.conn.execute("""SELECT py.id,py.name,COUNT(e.id) count,COALESCE(SUM(e.amount),0) total
                FROM payers py LEFT JOIN expenses e ON e.payer_id=py.id GROUP BY py.id ORDER BY py.name""").fetchall()
            for r in rows: tree.insert("","end",iid=str(r["id"]),values=(r["name"],r["count"],money(r["total"])))
            def delete():
                sel=tree.selection()
                if not sel: return
                if messagebox.askyesno("حذف هزینه‌کننده","نام انتخاب‌شده حذف شود؟ هزینه‌های قبلی بدون نام هزینه‌کننده باقی می‌مانند."):
                    self.store.backup()
                    self.store.conn.execute("DELETE FROM payers WHERE id=?",(int(sel[0]),))
                    self.store.conn.commit(); load()
            self.button(holder,"حذف نام انتخاب‌شده",delete,"red").pack(anchor="e",pady=8)
        def add():
            n=name.get().strip()
            if not n: messagebox.showwarning("نام خالی","نام هزینه‌کننده را وارد کنید."); return
            try:
                self.store.backup()
                self.store.conn.execute("INSERT INTO payers(name,created_at) VALUES(?,?)",(n,datetime.now().isoformat(timespec="seconds")))
                self.store.conn.commit(); name.set(""); load()
            except sqlite3.IntegrityError: messagebox.showerror("نام تکراری","این نام قبلاً ثبت شده است.")
        self.button(form,"افزودن هزینه‌کننده",add,"green").pack(anchor="e",pady=8)
        load()

    def show_add_income(self, income_id=None):
        self.clear()
        editing=income_id is not None
        self.label(self.content,("✎ اصلاح درآمد انتخاب‌شده" if editing else "💰 ثبت درآمد جدید"),18,bold=True).pack(anchor="e",pady=(0,16))
        form=tk.Frame(self.content,bg=self.PANEL,padx=24,pady=22,highlightbackground="#e2e8f0",highlightthickness=1)
        form.pack(anchor="e",fill="x")
        existing=self.store.conn.execute("SELECT * FROM incomes WHERE id=?",(income_id,)).fetchone() if editing else None
        if editing and not existing:
            messagebox.showerror("یافت نشد","رکورد درآمد پیدا نشد."); self.show_incomes(); return
        projects=self.store.conn.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        project_map={"بدون پروژه":None}
        for p in projects: project_map[p["name"]]=p["id"]
        cats=self.store.conn.execute("SELECT id,name FROM income_categories ORDER BY name").fetchall()
        cat_map={"بدون دسته‌بندی":None}
        for c in cats: cat_map[c["name"]]=c["id"]
        def pick(mapping,value,default):
            return next((name for name,v in mapping.items() if v==value),default)
        project_var=tk.StringVar(value=pick(project_map,existing["project_id"] if existing else None,"بدون پروژه"))
        cat_var=tk.StringVar(value=pick(cat_map,existing["category_id"] if existing else None,"بدون دسته‌بندی"))
        amount=tk.StringVar(value=money(existing["amount"]) if existing else "")
        date=tk.StringVar(value=normalize_jalali_date(existing["date"]) if existing else jalali_today())
        desc=tk.StringVar(value=existing["description"] if existing else "")
        self.form_field(form,"پروژه",ttk.Combobox(form,textvariable=project_var,values=list(project_map),state="readonly",width=38))
        self.form_field(form,"دسته‌بندی درآمد",ttk.Combobox(form,textvariable=cat_var,values=list(cat_map),state="readonly",width=38))
        amount_entry=self.entry(form,amount,38); amount_entry.bind("<KeyRelease>",lambda e:self.format_amount_entry(amount_entry,amount))
        self.form_field(form,"مبلغ دریافتی (تومان)",amount_entry)
        self.form_field(form,"تاریخ دریافت (شمسی)",self.entry(form,date,38))
        self.form_field(form,"شرح / نام مشتری",self.entry(form,desc,55))
        def save():
            try:
                a=int(amount.get().replace("/","").replace(",","").replace("٬","").strip())
                if a<=0 or not date.get().strip(): raise ValueError
                self.store.backup()
                if editing:
                    self.store.conn.execute("UPDATE incomes SET project_id=?,category_id=?,amount=?,date=?,description=? WHERE id=?",
                        (project_map[project_var.get()],cat_map[cat_var.get()],a,normalize_jalali_date(date.get().strip()),desc.get().strip(),income_id))
                else:
                    self.store.conn.execute("""INSERT INTO incomes(project_id,category_id,amount,date,description,created_at)
                        VALUES(?,?,?,?,?,?)""",(project_map[project_var.get()],cat_map[cat_var.get()],a,normalize_jalali_date(date.get().strip()),
                        desc.get().strip(),datetime.now().isoformat(timespec="seconds")))
                self.store.conn.commit(); messagebox.showinfo("ذخیره شد","اطلاعات درآمد ذخیره شد."); self.show_incomes()
            except ValueError: messagebox.showerror("ورودی نامعتبر","مبلغ باید عدد صحیح بزرگ‌تر از صفر و تاریخ الزامی است.")
            except Exception as exc: messagebox.showerror("خطا",str(exc))
        self.button(form,("ذخیره اصلاحات" if editing else "ثبت درآمد"),save,"green").pack(anchor="e",pady=18)
        self.button(form,"مدیریت دسته‌بندی‌های درآمد",self.show_income_categories).pack(anchor="e")

    def show_income_categories(self):
        self.clear()
        self.label(self.content,"مدیریت دسته‌بندی‌های درآمد",18,bold=True).pack(anchor="e",pady=(0,14))
        form=tk.Frame(self.content,bg=self.PANEL,padx=18,pady=16); form.pack(fill="x")
        name=tk.StringVar(); self.form_field(form,"نام دسته‌بندی",self.entry(form,name,38))
        holder=tk.Frame(self.content,bg=self.BG); holder.pack(fill="both",expand=True,pady=12)
        def load():
            for w in holder.winfo_children(): w.destroy()
            tree=ttk.Treeview(holder,columns=("name","count","total"),show="headings")
            for c,h in zip(("name","count","total"),("دسته‌بندی","تعداد دریافتی","مجموع درآمد (تومان)")):
                tree.heading(c,text=h); tree.column(c,anchor="center",width=230)
            tree.pack(fill="both",expand=True)
            rows=self.store.conn.execute("""SELECT c.id,c.name,COUNT(i.id) count,COALESCE(SUM(i.amount),0) total
                FROM income_categories c LEFT JOIN incomes i ON i.category_id=c.id GROUP BY c.id ORDER BY c.name""").fetchall()
            for r in rows: tree.insert("","end",iid=str(r["id"]),values=(r["name"],r["count"],money(r["total"])))
            def delete():
                sel=tree.selection()
                if not sel: return
                if messagebox.askyesno("حذف دسته‌بندی","دسته‌بندی حذف شود؟ درآمدهای قبلی بدون دسته‌بندی می‌مانند."):
                    self.store.backup(); self.store.conn.execute("DELETE FROM income_categories WHERE id=?",(int(sel[0]),))
                    self.store.conn.commit(); load()
            self.button(holder,"حذف دسته‌بندی انتخاب‌شده",delete,"red").pack(anchor="e",pady=8)
        def add():
            n=name.get().strip()
            if not n: return
            try:
                self.store.backup(); self.store.conn.execute("INSERT INTO income_categories(name,created_at) VALUES(?,?)",
                    (n,datetime.now().isoformat(timespec="seconds"))); self.store.conn.commit(); name.set(""); load()
            except sqlite3.IntegrityError: messagebox.showerror("تکراری","این دسته‌بندی قبلاً ثبت شده است.")
        self.button(form,"افزودن دسته‌بندی",add,"green").pack(anchor="e",pady=8)
        load()

    def show_incomes(self):
        self.clear()
        self.label(self.content,"📥 فهرست درآمدها",18,bold=True).pack(anchor="e",pady=(0,12))
        bar=tk.Frame(self.content,bg=self.PANEL,padx=12,pady=12); bar.pack(fill="x",pady=(0,12))
        projects=self.store.conn.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        pmap={"همه پروژه‌ها":None,"بدون پروژه":-1}
        for p in projects: pmap[p["name"]]=p["id"]
        cats=self.store.conn.execute("SELECT id,name FROM income_categories ORDER BY name").fetchall()
        cmap={"همه دسته‌ها":None}
        for c in cats: cmap[c["name"]]=c["id"]
        project=tk.StringVar(value="همه پروژه‌ها"); category=tk.StringVar(value="همه دسته‌ها")
        ttk.Combobox(bar,textvariable=project,values=list(pmap),state="readonly",width=20).pack(side="right",padx=5)
        ttk.Combobox(bar,textvariable=category,values=list(cmap),state="readonly",width=20).pack(side="right",padx=5)
        holder=tk.Frame(self.content,bg=self.BG); holder.pack(fill="both",expand=True)
        def load():
            for w in holder.winfo_children(): w.destroy()
            sql="""SELECT i.*,COALESCE(p.name,'بدون پروژه') project,COALESCE(c.name,'بدون دسته') category
                FROM incomes i LEFT JOIN projects p ON p.id=i.project_id
                LEFT JOIN income_categories c ON c.id=i.category_id WHERE 1=1"""
            args=[]
            if project.get()=="بدون پروژه": sql+=" AND i.project_id IS NULL"
            elif project.get()!="همه پروژه‌ها": sql+=" AND i.project_id=?"; args.append(pmap[project.get()])
            if category.get()!="همه دسته‌ها": sql+=" AND i.category_id=?"; args.append(cmap[category.get()])
            sql+=" ORDER BY i.id DESC"
            rows=self.store.conn.execute(sql,args).fetchall()
            tree=ttk.Treeview(holder,columns=("date","project","category","description","amount"),show="headings")
            for c,h in zip(("date","project","category","description","amount"),("تاریخ","پروژه","دسته‌بندی","شرح / مشتری","مبلغ دریافتی (تومان)")):
                tree.heading(c,text=h); tree.column(c,anchor="center",width=190)
            tree.pack(fill="both",expand=True)
            for r in rows: tree.insert("","end",iid=str(r["id"]),values=(r["date"],r["project"],r["category"],r["description"],money(r["amount"])))
            total=sum(r["amount"] for r in rows)
            self.label(holder,f"مجموع درآمدهای فهرست: {money(total)} تومان",11,self.GREEN,bold=True).pack(anchor="e",pady=8)
            def edit():
                sel=tree.selection()
                if not sel:
                    messagebox.showwarning("انتخاب درآمد","ابتدا یک درآمد را انتخاب کنید."); return
                self.show_add_income(int(sel[0]))
            def delete():
                sel=tree.selection()
                if not sel: return
                if messagebox.askyesno("حذف درآمد","درآمد انتخاب‌شده حذف شود؟"):
                    self.store.backup(); self.store.conn.execute("DELETE FROM incomes WHERE id=?",(int(sel[0]),))
                    self.store.conn.commit(); load()
            tree.bind("<Double-1>",lambda e:edit())
            self.button(holder,"✎ اصلاح درآمد انتخاب‌شده",edit,"accent").pack(anchor="e",pady=(8,4))
            self.button(holder,"حذف درآمد انتخاب‌شده",delete,"red").pack(anchor="e",pady=4)
        self.button(bar,"اعمال فیلتر",load,"accent").pack(side="right",padx=5)
        self.button(bar,"مدیریت دسته‌بندی‌ها",self.show_income_categories).pack(side="right",padx=5)
        load()


    def show_counterparties(self):
        """Manage the shared طرف حساب list, kept independent from expense payers."""
        self.clear()
        self.label(self.content,"♧ مدیریت طرف حساب‌ها",18,bold=True).pack(anchor="e",pady=(0,14))
        self.label(self.content,"این فهرست مستقل از هزینه‌کنندگان است و برای انتخاب طرف حساب در پرداخت و دریافت استفاده می‌شود.",
                   9,self.MUTED).pack(anchor="e",pady=(0,12))
        form=tk.Frame(self.content,bg=self.PANEL,padx=18,pady=16); form.pack(fill="x")
        name=tk.StringVar()
        self.form_field(form,"نام طرف حساب",self.entry(form,name,42))
        holder=tk.Frame(self.content,bg=self.BG); holder.pack(fill="both",expand=True,pady=12)
        def load():
            for w in holder.winfo_children(): w.destroy()
            tree=ttk.Treeview(holder,columns=("name","count","total"),show="headings")
            for c,h in zip(("name","count","total"),("نام طرف حساب","تعداد پرداخت و دریافت","جمع مبالغ (تومان)")):
                tree.heading(c,text=h); tree.column(c,anchor="center",width=230)
            tree.pack(fill="both",expand=True)
            rows=self.store.conn.execute("""SELECT c.id,c.name,COUNT(t.id) count,COALESCE(SUM(t.amount),0) total
                FROM counterparties c LEFT JOIN payment_receipts t ON t.counterparty_id=c.id
                GROUP BY c.id ORDER BY c.name""").fetchall()
            for r in rows:
                tree.insert("","end",iid=str(r["id"]),values=(r["name"],r["count"],money(r["total"])))
            def rename():
                sel=tree.selection()
                if not sel: messagebox.showinfo("انتخاب طرف حساب","ابتدا یک طرف حساب را انتخاب کنید."); return
                row=self.store.conn.execute("SELECT * FROM counterparties WHERE id=?",(int(sel[0]),)).fetchone()
                if not row:return
                win=tk.Toplevel(self); win.title("اصلاح طرف حساب"); win.geometry("420x220"); win.configure(bg=self.BG); win.transient(self); win.grab_set()
                var=tk.StringVar(value=row["name"])
                self.label(win,"نام جدید طرف حساب",11,bold=True).pack(anchor="e",padx=20,pady=(20,8))
                self.entry(win,var,38).pack(anchor="e",padx=20,ipady=6)
                def save():
                    new_name=var.get().strip()
                    if not new_name: messagebox.showwarning("نام خالی","نام طرف حساب را وارد کنید.",parent=win); return
                    try:
                        self.store.backup()
                        self.store.conn.execute("UPDATE counterparties SET name=? WHERE id=?",(new_name,int(sel[0])))
                        self.store.conn.execute("UPDATE payment_receipts SET recipient=? WHERE counterparty_id=?",(new_name,int(sel[0])))
                        self.store.conn.commit(); win.destroy(); load()
                    except sqlite3.IntegrityError: messagebox.showerror("نام تکراری","این طرف حساب قبلاً ثبت شده است.",parent=win)
                self.button(win,"ذخیره تغییرات",save,"green").pack(anchor="e",padx=20,pady=14)
            def delete():
                sel=tree.selection()
                if not sel: messagebox.showinfo("انتخاب طرف حساب","ابتدا یک طرف حساب را انتخاب کنید."); return
                if messagebox.askyesno("حذف طرف حساب","طرف حساب حذف شود؟ نام ثبت‌شده در سوابق قبلی حفظ می‌شود."):
                    self.store.backup()
                    self.store.conn.execute("DELETE FROM counterparties WHERE id=?",(int(sel[0]),))
                    self.store.conn.commit(); load()
            actions=tk.Frame(holder,bg=self.BG); actions.pack(fill="x",pady=8)
            self.button(actions,"✎ اصلاح نام انتخاب‌شده",rename,"accent").pack(side="right",padx=4)
            self.button(actions,"حذف طرف حساب انتخاب‌شده",delete,"red").pack(side="right",padx=4)
        def add():
            n=name.get().strip()
            if not n: messagebox.showwarning("نام خالی","نام طرف حساب را وارد کنید."); return
            try:
                self.store.backup()
                self.store.conn.execute("INSERT INTO counterparties(name,created_at) VALUES(?,?)",
                    (n,datetime.now().isoformat(timespec="seconds")))
                self.store.conn.commit(); name.set(""); load()
            except sqlite3.IntegrityError: messagebox.showerror("نام تکراری","این طرف حساب قبلاً ثبت شده است.")
        self.button(form,"＋ افزودن طرف حساب",add,"green").pack(anchor="e",pady=8)
        load()

    def show_payment_receipts(self):
        """Independent cash-transfer ledger; never included in income/expense totals."""
        self.clear()
        self.label(self.content,"⇄  ثبت و پیگیری پرداخت و دریافت",18,bold=True).pack(anchor="e",pady=(0,12))
        self.label(self.content,"این بخش مستقل از ماژول‌های هزینه و درآمد است و در جمع‌های آن‌ها محاسبه نمی‌شود.",
                   9,self.MUTED).pack(anchor="e",pady=(0,12))
        filters=tk.Frame(self.content,bg=self.PANEL,padx=12,pady=12); filters.pack(fill="x",pady=(0,12))
        op_var=tk.StringVar(value="همه موارد"); payer_var=tk.StringVar(value="همه پرداخت‌کنندگان")
        counterparty_var=tk.StringVar(value="همه طرف حساب‌ها"); query_var=tk.StringVar()
        payers=self.store.conn.execute("SELECT id,name FROM payers ORDER BY name").fetchall()
        payer_map={"همه پرداخت‌کنندگان":None}
        for person in payers:payer_map[person["name"]]=person["id"]
        counterparties=self.store.conn.execute("SELECT id,name FROM counterparties ORDER BY name").fetchall()
        counterparty_map={"همه طرف حساب‌ها":None}
        for cp in counterparties:counterparty_map[cp["name"]]=cp["id"]
        ttk.Combobox(filters,textvariable=op_var,values=["همه موارد","پرداخت","دریافت"],state="readonly",width=13).pack(side="right",padx=4)
        ttk.Combobox(filters,textvariable=payer_var,values=list(payer_map),state="readonly",width=17).pack(side="right",padx=4)
        ttk.Combobox(filters,textvariable=counterparty_var,values=list(counterparty_map),state="readonly",width=17).pack(side="right",padx=4)
        self.entry(filters,query_var,20).pack(side="right",padx=4,ipady=5)
        self.label(filters,"جست‌وجو",9,self.MUTED).pack(side="right",padx=4)
        summary=tk.Frame(self.content,bg=self.BG); summary.pack(fill="x",pady=(0,10))
        table_holder=tk.Frame(self.content,bg=self.BG); table_holder.pack(fill="both",expand=True)
        actions=tk.Frame(self.content,bg=self.BG); actions.pack(fill="x",pady=8)
        tree_ref={"tree":None}
        def refresh():
            for w in table_holder.winfo_children():w.destroy()
            sql="""SELECT t.*,COALESCE(py.name,'—') payer_name,
                   COALESCE(cp.name,t.recipient) counterparty_name
                   FROM payment_receipts t LEFT JOIN payers py ON py.id=t.payer_id
                   LEFT JOIN counterparties cp ON cp.id=t.counterparty_id WHERE 1=1"""
            args=[]
            if op_var.get()!="همه موارد":sql+=" AND t.operation_type=?";args.append(op_var.get())
            if payer_var.get()!="همه پرداخت‌کنندگان":sql+=" AND t.payer_id=?";args.append(payer_map[payer_var.get()])
            if counterparty_var.get()!="همه طرف حساب‌ها":sql+=" AND t.counterparty_id=?";args.append(counterparty_map[counterparty_var.get()])
            term=query_var.get().strip()
            if term:
                sql+=" AND (t.recipient LIKE ? OR t.reference LIKE ? OR t.description LIKE ? OR t.date LIKE ? OR py.name LIKE ? OR cp.name LIKE ?)"
                args.extend([f"%{term}%"]*6)
            sql+=" ORDER BY t.date DESC,t.id DESC"
            rows=self.store.conn.execute(sql,args).fetchall()
            tree=ttk.Treeview(table_holder,columns=("date","type","payer","counterparty","amount","method","reference","description"),show="headings")
            headings={"date":"تاریخ","type":"نوع","payer":"پرداخت‌کننده","counterparty":"طرف حساب","amount":"مبلغ (تومان)","method":"روش پرداخت","reference":"شماره پیگیری","description":"توضیحات"}
            widths={"date":105,"type":85,"payer":125,"counterparty":145,"amount":135,"method":110,"reference":120,"description":180}
            for col in headings:tree.heading(col,text=headings[col]);tree.column(col,anchor="center",width=widths[col])
            tree.pack(side="left",fill="both",expand=True)
            sb=ttk.Scrollbar(table_holder,orient="vertical",command=tree.yview);sb.pack(side="right",fill="y");tree.configure(yscrollcommand=sb.set)
            for r in rows:
                tree.insert("","end",iid=str(r["id"]),values=(r["date"],r["operation_type"],r["payer_name"],r["counterparty_name"],money(r["amount"]),r["payment_method"],r["reference"],r["description"]))
            tree_ref["tree"]=tree
            paid=sum(r["amount"] for r in rows if r["operation_type"]=="پرداخت")
            received=sum(r["amount"] for r in rows if r["operation_type"]=="دریافت")
            for w in summary.winfo_children():w.destroy()
            for title,val,color in [("جمع پرداخت‌ها",paid,self.RED),("جمع دریافت‌ها",received,self.GREEN),("تعداد رکوردها",len(rows),self.ACCENT)]:
                shown=(money(val)+" تومان") if title!="تعداد رکوردها" else str(val)
                self.card(summary,title,shown,color).pack(side="right",fill="x",expand=True,padx=5)
            return tree
        def open_form(record_id=None):
            existing=self.store.conn.execute("SELECT * FROM payment_receipts WHERE id=?",(record_id,)).fetchone() if record_id else None
            if record_id and not existing:messagebox.showerror("یافت نشد","رکورد انتخاب‌شده پیدا نشد.");return
            win=tk.Toplevel(self);win.title("ثبت پرداخت / دریافت" if not existing else "اصلاح پرداخت / دریافت")
            win.geometry(f"560x{min(690,max(500,self.winfo_screenheight()-100))}");win.minsize(440,420);win.configure(bg=self.BG);win.transient(self);win.grab_set()
            modal_canvas=tk.Canvas(win,bg=self.BG,highlightthickness=0)
            modal_scroll=ttk.Scrollbar(win,orient="vertical",command=modal_canvas.yview)
            modal_canvas.configure(yscrollcommand=modal_scroll.set)
            modal_scroll.pack(side="right",fill="y");modal_canvas.pack(side="left",fill="both",expand=True)
            modal_inner=tk.Frame(modal_canvas,bg=self.BG)
            modal_window=modal_canvas.create_window((0,0),window=modal_inner,anchor="nw")
            modal_inner.bind("<Configure>",lambda e:modal_canvas.configure(scrollregion=modal_canvas.bbox("all")))
            modal_canvas.bind("<Configure>",lambda e:modal_canvas.itemconfigure(modal_window,width=e.width))
            self.label(modal_inner,"اطلاعات انتقال وجه",16,bold=True).pack(anchor="e",padx=22,pady=16)
            form=tk.Frame(modal_inner,bg=self.PANEL,padx=22,pady=18);form.pack(fill="both",expand=True,padx=18,pady=8)
            type_var=tk.StringVar(value=existing["operation_type"] if existing else "پرداخت")
            payer_options={"انتخاب نشده":None}
            for p in payers:payer_options[p["name"]]=p["id"]
            current_payer=self.store.conn.execute("SELECT name FROM payers WHERE id=?",(existing["payer_id"],)).fetchone() if existing and existing["payer_id"] else None
            payer_var=tk.StringVar(value=current_payer["name"] if current_payer and current_payer["name"] in payer_options else "انتخاب نشده")
            cp_options={"انتخاب طرف حساب":None}
            for cp in counterparties:cp_options[cp["name"]]=cp["id"]
            current_cp=self.store.conn.execute("SELECT name FROM counterparties WHERE id=?",(existing["counterparty_id"],)).fetchone() if existing and existing["counterparty_id"] else None
            cp_value=current_cp["name"] if current_cp and current_cp["name"] in cp_options else "انتخاب طرف حساب"
            if existing and cp_value=="انتخاب طرف حساب":
                cp_value=existing["recipient"] if existing["recipient"] in cp_options else cp_value
            cp_var=tk.StringVar(value=cp_value)
            amount_var=tk.StringVar(value=(f"{existing['amount']:,}".replace(",","/") if existing else ""))
            date_var=tk.StringVar(value=existing["date"] if existing else jalali_today())
            method_var=tk.StringVar(value=existing["payment_method"] if existing else "کارت‌به‌کارت")
            reference_var=tk.StringVar(value=existing["reference"] if existing else "")
            description_var=tk.StringVar(value=existing["description"] if existing else "")
            self.form_field(form,"نوع عملیات",ttk.Combobox(form,textvariable=type_var,values=["پرداخت","دریافت"],state="readonly",width=38))
            self.form_field(form,"پرداخت‌کننده (از فهرست هزینه‌کنندگان)",ttk.Combobox(form,textvariable=payer_var,values=list(payer_options),state="readonly",width=38))
            self.form_field(form,"طرف حساب (از فهرست طرف حساب‌ها)",ttk.Combobox(form,textvariable=cp_var,values=list(cp_options),state="readonly",width=38))
            amount_entry=self.entry(form,amount_var,41);amount_entry.bind("<KeyRelease>",lambda e:self.format_amount_entry(amount_entry,amount_var))
            self.form_field(form,"مبلغ (تومان)",amount_entry)
            self.form_field(form,"تاریخ انتقال (شمسی)",self.entry(form,date_var,41))
            self.form_field(form,"روش پرداخت",ttk.Combobox(form,textvariable=method_var,values=["نقدی","کارت‌به‌کارت","واریز بانکی","چک","سایر"],width=38))
            self.form_field(form,"شماره پیگیری / مرجع",self.entry(form,reference_var,41))
            self.form_field(form,"توضیحات",self.entry(form,description_var,48))
            def save():
                try:
                    amount=int(amount_var.get().replace("/","").replace(",","").replace("٬","").strip())
                    cp_id=cp_options.get(cp_var.get())
                    if amount<=0 or not date_var.get().strip() or not cp_id:raise ValueError
                    cp_name=cp_var.get().strip()
                    values=(type_var.get(),payer_options.get(payer_var.get()),cp_id,cp_name,amount,normalize_jalali_date(date_var.get().strip()),method_var.get().strip(),reference_var.get().strip(),description_var.get().strip())
                    self.store.backup()
                    if existing:
                        self.store.conn.execute("""UPDATE payment_receipts SET operation_type=?,payer_id=?,counterparty_id=?,recipient=?,amount=?,date=?,payment_method=?,reference=?,description=? WHERE id=?""",values+(record_id,))
                    else:
                        self.store.conn.execute("""INSERT INTO payment_receipts(operation_type,payer_id,counterparty_id,recipient,amount,date,payment_method,reference,description,created_at)
                            VALUES(?,?,?,?,?,?,?,?,?,?)""",values+(datetime.now().isoformat(timespec="seconds"),))
                    self.store.conn.commit();win.destroy();refresh();messagebox.showinfo("ذخیره شد","اطلاعات پرداخت / دریافت ذخیره شد.")
                except ValueError:messagebox.showerror("ورودی نامعتبر","مبلغ مثبت، تاریخ و انتخاب طرف حساب الزامی است.",parent=win)
                except Exception as exc:messagebox.showerror("خطا",str(exc),parent=win)
            self.button(form,"ذخیره اطلاعات",save,"green").pack(anchor="e",pady=18)
            self.button(form,"انصراف",win.destroy).pack(anchor="e")
        def edit_selected():
            tree=tree_ref["tree"];sel=tree.selection() if tree else ()
            if not sel:messagebox.showwarning("انتخاب رکورد","ابتدا یک ردیف را انتخاب کنید.");return
            open_form(int(sel[0]))
        def delete_selected():
            tree=tree_ref["tree"];sel=tree.selection() if tree else ()
            if not sel:messagebox.showwarning("انتخاب رکورد","ابتدا یک ردیف را انتخاب کنید.");return
            if messagebox.askyesno("حذف رکورد","این رکورد پرداخت / دریافت حذف شود؟"):
                self.store.backup();self.store.conn.execute("DELETE FROM payment_receipts WHERE id=?",(int(sel[0]),));self.store.conn.commit();refresh()
        self.button(filters,"اعمال فیلتر",refresh,"accent").pack(side="right",padx=4)
        self.button(filters,"پاک‌کردن",lambda:(op_var.set("همه موارد"),payer_var.set("همه پرداخت‌کنندگان"),counterparty_var.set("همه طرف حساب‌ها"),query_var.set(""),refresh())).pack(side="right",padx=4)
        self.button(actions,"＋ ثبت مورد جدید",lambda:open_form(),"green").pack(side="right",padx=4)
        self.button(actions,"✎ اصلاح مورد انتخاب‌شده",edit_selected,"accent").pack(side="right",padx=4)
        self.button(actions,"حذف مورد انتخاب‌شده",delete_selected,"red").pack(side="right",padx=4)
        tree=refresh();tree.bind("<Double-1>",lambda e:edit_selected())

    def show_projects(self):
        self.clear()
        self.label(self.content,"مدیریت پروژه‌ها",18,bold=True).pack(anchor="e",pady=(0,14))
        form=tk.Frame(self.content,bg=self.PANEL,padx=16,pady=14); form.pack(fill="x")
        name=tk.StringVar(); desc=tk.StringVar()
        self.form_field(form,"نام پروژه",self.entry(form,name,35))
        self.form_field(form,"توضیحات",self.entry(form,desc,55))
        def add():
            n=name.get().strip()
            if not n: messagebox.showwarning("نام پروژه","نام پروژه را وارد کنید."); return
            try:
                self.store.backup()
                self.store.conn.execute("INSERT INTO projects(name,description,created_at) VALUES(?,?,?)",
                    (n,desc.get().strip(),datetime.now().isoformat(timespec="seconds")))
                self.store.conn.commit(); name.set(""); desc.set(""); self.show_projects()
            except sqlite3.IntegrityError: messagebox.showerror("تکراری","این نام پروژه قبلاً ثبت شده است.")
        self.button(form,"افزودن پروژه",add,"green").pack(anchor="e",pady=(10,0))
        self.label(self.content,"پروژه‌های ثبت‌شده",13,bold=True).pack(anchor="e",pady=14)
        cols=("name","description","count","total")
        tree=ttk.Treeview(self.content,columns=cols,show="headings")
        for c,h in zip(cols,["نام پروژه","توضیحات","تعداد هزینه","مجموع هزینه (تومان)"]):
            tree.heading(c,text=h); tree.column(c,anchor="center",width=220)
        tree.pack(fill="both",expand=True)
        rows=self.store.conn.execute("""SELECT p.*,COUNT(e.id) cnt,COALESCE(SUM(e.amount),0) total
            FROM projects p LEFT JOIN expenses e ON e.project_id=p.id GROUP BY p.id ORDER BY p.id DESC""").fetchall()
        for r in rows: tree.insert("","end",iid=str(r["id"]),values=(r["name"],r["description"],r["cnt"],money(r["total"])))
        def delete():
            sel=tree.selection()
            if not sel: return
            if messagebox.askyesno("حذف پروژه","پروژه حذف شود؟ هزینه‌های آن به هزینه‌های عمومی تبدیل می‌شوند."):
                self.store.backup()
                self.store.conn.execute("DELETE FROM projects WHERE id=?",(int(sel[0]),))
                self.store.conn.commit(); self.show_projects()
        self.button(self.content,"حذف پروژه انتخاب‌شده",delete,"red").pack(anchor="e",pady=10)

    def show_expenses(self):
        self.clear()
        self.label(self.content,"فهرست هزینه‌ها",18,bold=True).pack(anchor="e",pady=(0,12))
        bar=tk.Frame(self.content,bg=self.PANEL,padx=12,pady=12); bar.pack(fill="x",pady=(0,12))
        q=tk.StringVar(); project=tk.StringVar(value="همه پروژه‌ها"); category=tk.StringVar(value="همه دسته‌ها")
        payer=tk.StringVar(value="همه هزینه‌کنندگان")
        payer_rows=self.store.conn.execute("SELECT id,name FROM payers ORDER BY name").fetchall()
        payermap={"همه هزینه‌کنندگان":None}
        for person in payer_rows: payermap[person["name"]]=person["id"]
        projects=self.store.conn.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        pmap={"همه پروژه‌ها":None,"هزینه‌های عمومی":-1}
        for p in projects: pmap[p["name"]]=p["id"]
        self.entry(bar,q,28).pack(side="right",padx=5,ipady=5)
        self.label(bar,"جست‌وجو",9,self.MUTED).pack(side="right",padx=4)
        ttk.Combobox(bar,textvariable=project,values=list(pmap),state="readonly",width=20).pack(side="right",padx=5)
        ttk.Combobox(bar,textvariable=category,values=["همه دسته‌ها"]+self.CATEGORIES,state="readonly",width=17).pack(side="right",padx=5)
        ttk.Combobox(bar,textvariable=payer,values=list(payermap),state="readonly",width=17).pack(side="right",padx=5)
        holder=tk.Frame(self.content,bg=self.BG); holder.pack(fill="both",expand=True)
        tree=None
        def load():
            nonlocal tree
            for w in holder.winfo_children(): w.destroy()
            sql="""SELECT e.*,COALESCE(p.name,'عمومی') project,COALESCE(py.name,'—') payer FROM expenses e
                   LEFT JOIN projects p ON p.id=e.project_id LEFT JOIN payers py ON py.id=e.payer_id WHERE 1=1"""
            args=[]
            if project.get()=="هزینه‌های عمومی": sql+=" AND e.project_id IS NULL"
            elif project.get()!="همه پروژه‌ها": sql+=" AND e.project_id=?"; args.append(pmap[project.get()])
            if category.get()!="همه دسته‌ها": sql+=" AND e.category=?"; args.append(category.get())
            if payer.get()!="همه هزینه‌کنندگان": sql+=" AND e.payer_id=?"; args.append(payermap[payer.get()])
            term=q.get().strip()
            if term:
                sql+=" AND (e.description LIKE ? OR e.date LIKE ? OR p.name LIKE ? OR py.name LIKE ?)"
                args += [f"%{term}%"]*4
            sql+=" ORDER BY e.id DESC"
            rows=self.store.conn.execute(sql,args).fetchall()
            tree=self.expense_table(holder,rows)
            self.label(bar,f"تعداد: {len(rows)}",9,self.GREEN).pack(side="left",padx=8)
        self.button(bar,"اعمال فیلتر",load,"accent").pack(side="right",padx=5)
        self.button(bar,"پاک کردن",lambda:(q.set(""),project.set("همه پروژه‌ها"),category.set("همه دسته‌ها"),load())).pack(side="right",padx=5)
        load()
        actions=tk.Frame(self.content,bg=self.BG); actions.pack(fill="x",pady=10)
        def delete_expense():
            sel=tree.selection() if tree else ()
            if not sel: messagebox.showinfo("انتخاب هزینه","ابتدا یک هزینه را انتخاب کنید."); return
            if messagebox.askyesno("حذف هزینه","هزینه انتخاب‌شده حذف شود؟"):
                self.store.backup()
                self.store.conn.execute("DELETE FROM expenses WHERE id=?",(int(sel[0]),))
                self.store.conn.commit(); load()
        self.button(actions,"✏️ اصلاح هزینه انتخاب‌شده",lambda:self.edit_expense(tree,load),"accent").pack(side="right",padx=5)
        self.button(actions,"🗑 حذف هزینه انتخاب‌شده",delete_expense,"red").pack(side="right",padx=5)
        self.button(actions,"📤 خروجی CSV",self.export_csv).pack(side="right",padx=5)

    def edit_expense(self, tree, reload_callback):
        selected=tree.selection()
        if not selected:
            messagebox.showinfo("انتخاب هزینه","ابتدا یک هزینه را از فهرست انتخاب کنید."); return
        expense_id=int(selected[0])
        row=self.store.conn.execute("SELECT * FROM expenses WHERE id=?",(expense_id,)).fetchone()
        if not row: return
        win=tk.Toplevel(self); win.title("اصلاح هزینه"); win.geometry("520x590"); win.configure(bg=self.BG); win.transient(self); win.grab_set()
        self.label(win,"✏️ اصلاح اطلاعات هزینه",16,bold=True).pack(anchor="e",padx=22,pady=18)
        form=tk.Frame(win,bg=self.PANEL,padx=22,pady=18); form.pack(fill="both",expand=True,padx=18,pady=8)
        projects=self.store.conn.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        pmap={"بدون پروژه":None}
        for pr in projects: pmap[pr["name"]]=pr["id"]
        current_project=next((name for name,pid in pmap.items() if pid==row["project_id"]),"بدون پروژه")
        project_var=tk.StringVar(value=current_project); category_var=tk.StringVar(value=row["category"])
        payer_rows=self.store.conn.execute("SELECT id,name FROM payers ORDER BY name").fetchall()
        payer_map={"انتخاب نشده":None}
        for person in payer_rows: payer_map[person["name"]]=person["id"]
        current_payer=self.store.conn.execute("SELECT name FROM payers WHERE id=?",(row["payer_id"],)).fetchone() if row["payer_id"] else None
        payer_var=tk.StringVar(value=current_payer["name"] if current_payer else "انتخاب نشده")
        amount_var=tk.StringVar(value=f"{row['amount']:,}".replace(",","/")); date_var=tk.StringVar(value=normalize_jalali_date(row["date"])); desc_var=tk.StringVar(value=row["description"])
        self.form_field(form,"پروژه",ttk.Combobox(form,textvariable=project_var,values=list(pmap),state="readonly",width=38))
        self.form_field(form,"هزینه‌کننده",ttk.Combobox(form,textvariable=payer_var,values=list(payer_map),state="readonly",width=38))
        self.form_field(form,"دسته‌بندی",ttk.Combobox(form,textvariable=category_var,values=self.CATEGORIES,state="readonly",width=38))
        amount_entry=self.entry(form,amount_var,40); amount_entry.bind("<KeyRelease>",lambda e:self.format_amount_entry(amount_entry,amount_var))
        self.form_field(form,"مبلغ (تومان)",amount_entry)
        self.form_field(form,"تاریخ (شمسی)",self.entry(form,date_var,40))
        self.form_field(form,"شرح هزینه",self.entry(form,desc_var,50))
        def save_edit():
            try:
                amount=int(amount_var.get().replace("/","").replace(",","").strip())
                if amount<=0 or not date_var.get().strip(): raise ValueError
                self.store.backup()
                self.store.conn.execute("""UPDATE expenses SET project_id=?,payer_id=?,category=?,amount=?,date=?,description=? WHERE id=?""",
                    (pmap[project_var.get()],payer_map.get(payer_var.get()),category_var.get(),amount,normalize_jalali_date(date_var.get().strip()),desc_var.get().strip(),expense_id))
                self.store.conn.commit(); win.destroy(); reload_callback()
                messagebox.showinfo("ذخیره شد","اصلاحات هزینه با موفقیت ذخیره شد.")
            except ValueError: messagebox.showerror("ورودی نامعتبر","مبلغ باید عدد صحیح بزرگ‌تر از صفر باشد و تاریخ خالی نباشد.")
            except Exception as exc: messagebox.showerror("خطا",str(exc))
        self.button(form,"💾 ذخیره اصلاحات",save_edit,"green").pack(anchor="e",pady=18)

    def show_reports(self):
        self.clear()
        self.label(self.content,"📊 گزارش‌گیری مالی",18,bold=True).pack(anchor="e",pady=(0,14))
        controls=tk.Frame(self.content,bg=self.PANEL,padx=14,pady=12);controls.pack(fill="x")
        kind=tk.StringVar(value="هزینه به تفکیک هزینه‌کننده و پروژه")
        start=tk.StringVar();end=tk.StringVar()
        payer_rows=self.store.conn.execute("SELECT id,name FROM payers ORDER BY name").fetchall()
        payer_map={"همه هزینه‌کنندگان":None}
        for p in payer_rows:payer_map[p["name"]]=p["id"]
        projects=self.store.conn.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        project_map={"همه پروژه‌ها":None}
        for p in projects:project_map[p["name"]]=p["id"]
        categories=self.store.conn.execute("SELECT id,name FROM income_categories ORDER BY name").fetchall()
        income_cat_map={"همه دسته‌های درآمد":None}
        for c in categories:income_cat_map[c["name"]]=c["id"]
        cps=self.store.conn.execute("SELECT id,name FROM counterparties ORDER BY name").fetchall()
        cp_map={"همه طرف حساب‌ها":None}
        for cp in cps:cp_map[cp["name"]]=cp["id"]
        payer=tk.StringVar(value="همه هزینه‌کنندگان");project=tk.StringVar(value="همه پروژه‌ها")
        incat=tk.StringVar(value="همه دسته‌های درآمد");counterparty=tk.StringVar(value="همه طرف حساب‌ها")
        operation=tk.StringVar(value="همه موارد")
        kinds=["هزینه به تفکیک هزینه‌کننده و پروژه","هزینه به تفکیک پروژه","هزینه به تفکیک دسته‌بندی","ریز هزینه‌ها",
               "درآمد به تفکیک پروژه","درآمد به تفکیک دسته‌بندی","ریز درآمدها","خلاصه مالی",
               "پرداخت و دریافت به تفکیک طرف حساب","ریز پرداخت و دریافت","خلاصه پرداخت و دریافت"]
        filter_grid=tk.Frame(controls,bg=self.PANEL);filter_grid.pack(fill="x")
        for col in range(3):filter_grid.grid_columnconfigure(col,weight=1)
        def add_filter(row,col,title,widget_factory,span=1):
            cell=tk.Frame(filter_grid,bg=self.PANEL);cell.grid(row=row,column=col,columnspan=span,sticky="ew",padx=5,pady=4)
            self.label(cell,title,9,self.MUTED).pack(anchor="e",pady=(0,3))
            widget=widget_factory(cell);widget.pack(fill="x")
        add_filter(0,0,"نوع گزارش",lambda parent:ttk.Combobox(parent,textvariable=kind,state="readonly",values=kinds),3)
        add_filter(1,0,"هزینه‌کننده",lambda parent:ttk.Combobox(parent,textvariable=payer,values=list(payer_map),state="readonly"))
        add_filter(1,1,"طرف حساب",lambda parent:ttk.Combobox(parent,textvariable=counterparty,values=list(cp_map),state="readonly"))
        add_filter(1,2,"نوع عملیات",lambda parent:ttk.Combobox(parent,textvariable=operation,values=["همه موارد","پرداخت","دریافت"],state="readonly"))
        add_filter(2,0,"پروژه",lambda parent:ttk.Combobox(parent,textvariable=project,values=list(project_map),state="readonly"))
        add_filter(2,1,"دسته درآمد",lambda parent:ttk.Combobox(parent,textvariable=incat,values=list(income_cat_map),state="readonly"))
        add_filter(2,2,"از تاریخ (شمسی)",lambda parent:self.entry(parent,start,14))
        add_filter(3,0,"تا تاریخ (شمسی)",lambda parent:self.entry(parent,end,14))
        report_buttons=tk.Frame(controls,bg=self.PANEL);report_buttons.pack(fill="x",pady=(8,0))
        holder=tk.Frame(self.content,bg=self.BG);holder.pack(fill="both",expand=True,pady=12)
        summary=tk.Label(self.content,text="",bg=self.BG,fg=self.GREEN,font=("Tahoma",12,"bold"));summary.pack(anchor="e",pady=5)
        current_rows=[];current_headers=[]
        def generate():
            nonlocal current_rows,current_headers
            for w in holder.winfo_children():w.destroy()
            k=kind.get();args=[]
            start_date=normalize_jalali_date(start.get().strip()) if start.get().strip() else ""
            end_date=normalize_jalali_date(end.get().strip()) if end.get().strip() else ""
            if k in ("هزینه به تفکیک هزینه‌کننده و پروژه","هزینه به تفکیک پروژه","هزینه به تفکیک دسته‌بندی","ریز هزینه‌ها"):
                sql="""SELECT e.date,COALESCE(py.name,'ثبت نشده') payer,COALESCE(p.name,'عمومی') project,e.category,e.amount,e.description
                       FROM expenses e LEFT JOIN payers py ON py.id=e.payer_id LEFT JOIN projects p ON p.id=e.project_id WHERE 1=1"""
                if start_date:sql+=" AND e.date>=?";args.append(start_date)
                if end_date:sql+=" AND e.date<=?";args.append(end_date)
                if payer.get()!="همه هزینه‌کنندگان":sql+=" AND e.payer_id=?";args.append(payer_map[payer.get()])
                if project.get()!="همه پروژه‌ها":sql+=" AND e.project_id=?";args.append(project_map[project.get()])
                if k=="هزینه به تفکیک هزینه‌کننده و پروژه":
                    sql="SELECT payer,project,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY payer,project ORDER BY amount DESC";current_headers=["هزینه‌کننده","پروژه","تعداد","مجموع هزینه (تومان)"]
                elif k=="هزینه به تفکیک پروژه":
                    sql="SELECT project,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY project ORDER BY amount DESC";current_headers=["پروژه","تعداد","مجموع هزینه (تومان)"]
                elif k=="هزینه به تفکیک دسته‌بندی":
                    sql="SELECT category,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY category ORDER BY amount DESC";current_headers=["دسته‌بندی","تعداد","مجموع هزینه (تومان)"]
                else:sql+=" ORDER BY e.date DESC,e.id DESC";current_headers=["تاریخ","هزینه‌کننده","پروژه","دسته‌بندی","مبلغ (تومان)","شرح"]
                current_rows=self.store.conn.execute(sql,args).fetchall()
            elif k in ("درآمد به تفکیک پروژه","درآمد به تفکیک دسته‌بندی","ریز درآمدها"):
                sql="""SELECT i.date,COALESCE(p.name,'عمومی') project,COALESCE(c.name,'بدون دسته') category,i.amount,i.description
                       FROM incomes i LEFT JOIN projects p ON p.id=i.project_id LEFT JOIN income_categories c ON c.id=i.category_id WHERE 1=1"""
                if start_date:sql+=" AND i.date>=?";args.append(start_date)
                if end_date:sql+=" AND i.date<=?";args.append(end_date)
                if project.get()!="همه پروژه‌ها":sql+=" AND i.project_id=?";args.append(project_map[project.get()])
                if incat.get()!="همه دسته‌های درآمد":sql+=" AND i.category_id=?";args.append(income_cat_map[incat.get()])
                if k=="درآمد به تفکیک پروژه":sql="SELECT project,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY project ORDER BY amount DESC";current_headers=["پروژه","تعداد","مجموع درآمد (تومان)"]
                elif k=="درآمد به تفکیک دسته‌بندی":sql="SELECT category,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY category ORDER BY amount DESC";current_headers=["دسته‌بندی","تعداد","مجموع درآمد (تومان)"]
                else:sql+=" ORDER BY i.date DESC,i.id DESC";current_headers=["تاریخ","پروژه","دسته‌بندی","مبلغ (تومان)","شرح"]
                current_rows=self.store.conn.execute(sql,args).fetchall()
            elif k in ("پرداخت و دریافت به تفکیک طرف حساب","ریز پرداخت و دریافت","خلاصه پرداخت و دریافت"):
                sql="""SELECT t.date,t.operation_type,COALESCE(cp.name,t.recipient) counterparty,
                       COALESCE(py.name,'—') payer,t.amount,t.payment_method,t.reference,t.description
                       FROM payment_receipts t LEFT JOIN counterparties cp ON cp.id=t.counterparty_id
                       LEFT JOIN payers py ON py.id=t.payer_id WHERE 1=1"""
                if start_date:sql+=" AND t.date>=?";args.append(start_date)
                if end_date:sql+=" AND t.date<=?";args.append(end_date)
                if counterparty.get()!="همه طرف حساب‌ها":sql+=" AND t.counterparty_id=?";args.append(cp_map[counterparty.get()])
                if operation.get()!="همه موارد":sql+=" AND t.operation_type=?";args.append(operation.get())
                if k=="پرداخت و دریافت به تفکیک طرف حساب":
                    sql="SELECT operation_type,counterparty,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY operation_type,counterparty ORDER BY operation_type,amount DESC"
                    current_headers=["نوع عملیات","طرف حساب","تعداد","مجموع (تومان)"]
                elif k=="خلاصه پرداخت و دریافت":
                    rows=self.store.conn.execute(sql,args).fetchall()
                    paid=sum(r["amount"] for r in rows if r["operation_type"]=="پرداخت")
                    received=sum(r["amount"] for r in rows if r["operation_type"]=="دریافت")
                    current_headers=["عنوان","مبلغ (تومان)","تعداد رکورد"]
                    current_rows=[("مجموع پرداخت‌ها",paid,sum(1 for r in rows if r["operation_type"]=="پرداخت")),
                                  ("مجموع دریافت‌ها",received,sum(1 for r in rows if r["operation_type"]=="دریافت"))]
                else:
                    sql+=" ORDER BY t.date DESC,t.id DESC";current_headers=["تاریخ","نوع عملیات","طرف حساب","پرداخت‌کننده","مبلغ (تومان)","روش پرداخت","شماره پیگیری","توضیحات"]
                if k!="خلاصه پرداخت و دریافت":current_rows=self.store.conn.execute(sql,args).fetchall()
            else:
                income=self.store.conn.execute("SELECT COALESCE(SUM(amount),0) FROM incomes WHERE date>=? AND date<=?",(start_date or "0000",end_date or "9999")).fetchone()[0]
                expense=self.store.conn.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE date>=? AND date<=?",(start_date or "0000",end_date or "9999")).fetchone()[0]
                current_headers=["عنوان","مبلغ (تومان)"];current_rows=[("مجموع درآمد",income),("مجموع هزینه",expense),("مانده",income-expense)]
            tree=ttk.Treeview(holder,columns=[f"c{i}" for i in range(len(current_headers))],show="headings")
            for i,h in enumerate(current_headers):tree.heading(f"c{i}",text=h);tree.column(f"c{i}",anchor="center",width=160)
            tree.pack(fill="both",expand=True)
            for r in current_rows:
                vals=[]
                for v in tuple(r):vals.append(money(v) if isinstance(v,(int,float)) else v)
                tree.insert("","end",values=vals)
            money_cols=[i for i,h in enumerate(current_headers) if "مبلغ" in h or "مجموع" in h]
            total=0
            if current_rows and money_cols:
                ix=money_cols[-1]
                total=sum(int(r[ix] or 0) for r in current_rows)
            summary.config(text=f"مجموع مبالغ این گزارش: {money(total)} تومان  |  تعداد ردیف: {len(current_rows)}")
        def export_report():
            generate()
            path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")],initialfile="financial_report.csv")
            if not path:return
            with open(path,"w",newline="",encoding="utf-8-sig") as f:
                w=csv.writer(f);w.writerow(current_headers)
                for r in current_rows:w.writerow(list(r))
            messagebox.showinfo("گزارش ذخیره شد","فایل CSV گزارش ذخیره شد.")
        def export_pdf():
            generate();self.export_pdf_report(current_headers,current_rows,"گزارش مالی دخل‌وخرج")
        self.button(report_buttons,"🔎 تهیه گزارش",generate,"accent").pack(side="right",padx=4)
        self.button(report_buttons,"📄 خروجی PDF",export_pdf,"green").pack(side="right",padx=4)
        self.button(report_buttons,"📤 خروجی CSV",export_report).pack(side="right",padx=4)
        self.label(self.content,"تاریخ‌ها را شمسی و با قالب YYYY/MM/DD وارد کنید؛ فیلترها را می‌توانید ترکیبی استفاده کنید.",9,self.MUTED).pack(anchor="e",pady=(0,10))
        generate()

    def export_pdf_report(self, headers, rows, title="گزارش مالی"):
        path=filedialog.asksaveasfilename(defaultextension=".pdf",filetypes=[("PDF","*.pdf")],
                                          initialfile="DakhlKharj_Report.pdf")
        if not path: return
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.enums import TA_RIGHT, TA_CENTER
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            import arabic_reshaper
            from bidi.algorithm import get_display
            winfonts=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
            candidates=[winfonts/"tahoma.ttf",winfonts/"arial.ttf",
                        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]
            font=next((f for f in candidates if f.exists()),None)
            if font is None: raise RuntimeError("فونت فارسی Tahoma یا Arial پیدا نشد.")
            if "PersianFont" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("PersianFont",str(font)))
            def rtl(v): return get_display(arabic_reshaper.reshape(str(v if v is not None else "")))
            doc=SimpleDocTemplate(path,pagesize=landscape(A4),rightMargin=28,leftMargin=28,topMargin=30,bottomMargin=28)
            styles=getSampleStyleSheet()
            title_style=ParagraphStyle("PersianTitle",parent=styles["Title"],fontName="PersianFont",fontSize=16,
                leading=24,alignment=TA_CENTER,textColor=colors.HexColor("#172554"))
            cell_style=ParagraphStyle("PersianCell",parent=styles["Normal"],fontName="PersianFont",fontSize=8,
                leading=12,alignment=TA_RIGHT)
            story=[Paragraph(rtl(title),title_style),Spacer(1,12),
                   Paragraph(rtl("تاریخ تهیه گزارش: "+jalali_today()),cell_style),Spacer(1,10)]
            data=[[Paragraph(rtl(h),cell_style) for h in headers]]
            for row in rows: data.append([Paragraph(rtl(v),cell_style) for v in list(row)])
            widths=[(landscape(A4)[0]-56)/max(1,len(headers))]*len(headers)
            table=Table(data,colWidths=widths,repeatRows=1,hAlign="RIGHT")
            table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#1e3a8a")),
                ("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.35,colors.HexColor("#d7dfeb")),
                ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f1f5f9")]),
                ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("LEFTPADDING",(0,0),(-1,-1),7),
                ("RIGHTPADDING",(0,0),(-1,-1),7),("TOPPADDING",(0,0),(-1,-1),7),
                ("BOTTOMPADDING",(0,0),(-1,-1),7)]))
            story.append(table); doc.build(story)
            messagebox.showinfo("خروجی PDF","گزارش PDF با موفقیت ذخیره شد.")
        except ImportError:
            messagebox.showerror("کتابخانه لازم","برای PDF باید reportlab، arabic-reshaper و python-bidi نصب باشند.")
        except Exception as exc: messagebox.showerror("خطا در PDF",str(exc))

    def export_csv(self):
        path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")],initialfile="expenses.csv")
        if not path: return
        rows=self.store.conn.execute("""SELECT e.date,COALESCE(p.name,'عمومی'),COALESCE(py.name,'—'),e.category,e.amount,e.description
            FROM expenses e LEFT JOIN projects p ON p.id=e.project_id
            LEFT JOIN payers py ON py.id=e.payer_id ORDER BY e.id DESC""").fetchall()
        with open(path,"w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f); w.writerow(["تاریخ","پروژه","هزینه‌کننده","دسته‌بندی","مبلغ تومان","شرح"])
            for r in rows: w.writerow(list(r))
        messagebox.showinfo("خروجی آماده شد","فایل گزارش ذخیره شد.")

    def backup_now(self):
        try:
            p=self.store.backup("manual")
            messagebox.showinfo("پشتیبان‌گیری موفق",f"نسخه پشتیبان ذخیره شد:\n{p}")
        except Exception as e: messagebox.showerror("خطا در پشتیبان‌گیری",str(e))

    def refresh_all(self):
        self.show_dashboard()

    def on_close(self):
        try: self.store.conn.commit(); self.store.close()
        finally: self.destroy()

if __name__=="__main__":
    try: App().mainloop()
    except Exception:
        traceback.print_exc()
        try: messagebox.showerror("خطای اجرای برنامه",traceback.format_exc())
        except: pass

