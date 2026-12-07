# -*- coding: utf-8 -*-
"""
DakhlKharj v1.0 - Portable project expense manager
Run with Python 3.10+; build on Windows with build_windows.bat.
"""
import os, sys, sqlite3, shutil, csv, subprocess, traceback, json, hashlib, hmac, secrets
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

APP_VERSION = "1.5.0"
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
        cur.execute("CREATE INDEX IF NOT EXISTS idx_payment_receipts_date ON payment_receipts(date)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_payment_receipts_payer ON payment_receipts(payer_id)")
        cur.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('schema_version','3')")
        cur.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('app_version','1.5.0')")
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
        self.geometry("1440x900")
        self.minsize(1120,720)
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
        # Modern light workspace: strong header, clear navigation and generous spacing.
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
        sidebar=tk.Frame(body,bg="#142b50",width=236); sidebar.pack(side="right",fill="y"); sidebar.pack_propagate(False)
        tk.Label(sidebar,text="منوی اصلی",bg="#142b50",fg="#9fb5d6",
                 font=("Tahoma",9,"bold")).pack(anchor="e",padx=22,pady=(25,10))
        nav_items=[("⌂   داشبورد",self.show_dashboard),("＋   ثبت هزینه",self.show_add_expense),
            ("▤   فهرست هزینه‌ها",self.show_expenses),("＋   ثبت درآمد",self.show_add_income),
            ("▥   فهرست درآمدها",self.show_incomes),("♙   هزینه‌کنندگان",self.show_payers),
            ("▰   مدیریت پروژه‌ها",self.show_projects),("⇄   پرداخت و دریافت",self.show_payment_receipts),
            ("◷   گزارش‌های مالی",self.show_reports),("▣   پشتیبان‌گیری",self.backup_now)]
        for idx,(txt,cmd) in enumerate(nav_items):
            b=tk.Button(sidebar,text=txt,command=cmd,anchor="e",bg="#1b365f",fg="#f8fafc",
                activebackground="#315b91",activeforeground="white",relief="flat",bd=0,
                font=("Tahoma",10,"bold"),padx=18,pady=13,cursor="hand2",highlightthickness=0)
            b.pack(fill="x",padx=12,pady=4)
            b.bind("<Enter>",lambda e,w=b: w.configure(bg="#294a78"))
            b.bind("<Leave>",lambda e,w=b: w.configure(bg="#1b365f"))
        tk.Frame(sidebar,bg="#304b70",height=1).pack(fill="x",padx=18,pady=18)
        tk.Label(sidebar,text="اطلاعات شما در پوشه Data\nذخیره می‌شود و مستقل از برنامه است.",
                 bg="#142b50",fg="#a9bbd5",justify="right",font=("Tahoma",8),
                 wraplength=190).pack(side="bottom",anchor="e",padx=18,pady=(0,22))
        main=tk.Frame(body,bg=self.BG); main.pack(side="left",fill="both",expand=True)
        pagebar=tk.Frame(main,bg="#ffffff",height=48,highlightbackground="#e3eaf3",highlightthickness=1)
        pagebar.pack(fill="x")
        tk.Label(pagebar,text="فضای کاری  /  مدیریت مالی",bg="white",fg="#52627a",
                 font=("Tahoma",9,"bold")).pack(side="right",padx=24,pady=14)
        self.content=tk.Frame(main,bg=self.BG); self.content.pack(fill="both",expand=True,padx=26,pady=22)
        self.status=tk.Label(main,text=f"●  آماده به کار     |     ذخیره اطلاعات در پوشه Data     |     {jalali_today()}",
            bg="#eaf0f7",fg="#64748b",anchor="w",font=("Tahoma",8),padx=16,pady=9)
        self.status.pack(fill="x",side="bottom")

    def clear(self):
        for w in self.content.winfo_children(): w.destroy()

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
        total,projects,count,general=self.totals()
        income=self.store.conn.execute("SELECT COALESCE(SUM(amount),0) FROM incomes").fetchone()[0]
        net=income-total
        # Welcome banner
        hero=tk.Frame(self.content,bg="#1d4274",padx=24,pady=18)
        hero.pack(fill="x",pady=(0,18))
        hero_right=tk.Frame(hero,bg="#1d4274"); hero_right.pack(side="right",fill="x",expand=True)
        tk.Label(hero_right,text="نمای کلی وضعیت مالی",bg="#1d4274",fg="white",
                 font=("Tahoma",19,"bold")).pack(anchor="e")
        tk.Label(hero_right,text="خلاصه‌ای از درآمدها، هزینه‌ها و فعالیت پروژه‌های شما",
                 bg="#1d4274",fg="#d9e7fa",font=("Tahoma",9)).pack(anchor="e",pady=(6,0))
        tk.Label(hero,text=f"{jalali_today()}\nامروز",bg="#2b568e",fg="white",
                 font=("Tahoma",10,"bold"),justify="center",padx=18,pady=10).pack(side="left")

        metrics=tk.Frame(self.content,bg=self.BG); metrics.pack(fill="x",pady=(0,18))
        metric_data=[("مجموع درآمدها",money(income)+" تومان",self.GREEN,"↗","ثبت‌شده تا امروز"),
            ("مجموع هزینه‌ها",money(total)+" تومان",self.RED,"↘","ثبت‌شده تا امروز"),
            ("مانده درآمد منهای هزینه",money(net)+" تومان",("#059669" if net>=0 else "#dc2626"),"◈","بدون احتساب پرداخت و دریافت مستقل"),
            ("پروژه‌های فعال",str(projects),self.ACCENT,"▰",f"{count:,} مورد هزینه ثبت شده")]
        for title,val,col,ico,hint in metric_data:
            self.card(metrics,title,val,col,ico,hint).pack(side="right",fill="both",expand=True,padx=5)

        quick=tk.Frame(self.content,bg=self.BG); quick.pack(fill="x",pady=(0,16))
        tk.Label(quick,text="دسترسی سریع",bg=self.BG,fg="#243247",font=("Tahoma",11,"bold")).pack(side="right",padx=(0,12))
        self.button(quick,"＋ ثبت هزینه",self.show_add_expense,"accent").pack(side="right",padx=4)
        self.button(quick,"＋ ثبت درآمد",self.show_add_income,"green").pack(side="right",padx=4)
        self.button(quick,"⇄ پرداخت و دریافت",self.show_payment_receipts).pack(side="right",padx=4)
        self.button(quick,"◷ گزارش‌ها",self.show_reports).pack(side="right",padx=4)

        panels=tk.Frame(self.content,bg=self.BG); panels.pack(fill="both",expand=True)
        left=tk.Frame(panels,bg="#ffffff",padx=16,pady=14,highlightbackground="#e1e8f1",highlightthickness=1)
        left.pack(side="left",fill="both",expand=True,padx=(0,8))
        right=tk.Frame(panels,bg="#ffffff",padx=16,pady=14,highlightbackground="#e1e8f1",highlightthickness=1)
        right.pack(side="right",fill="both",expand=True,padx=(8,0))
        self.label(left,"آخرین هزینه‌های ثبت‌شده",12,"#243247",True).pack(anchor="e",pady=(0,10))
        self.expense_table(left,limit=6)
        self.label(right,"آخرین درآمدهای ثبت‌شده",12,"#243247",True).pack(anchor="e",pady=(0,10))
        rows=self.store.conn.execute("""SELECT i.date,COALESCE(p.name,'عمومی') project,
            COALESCE(c.name,'بدون دسته') category,i.description,i.amount FROM incomes i
            LEFT JOIN projects p ON p.id=i.project_id LEFT JOIN income_categories c ON c.id=i.category_id
            ORDER BY i.id DESC LIMIT 6""").fetchall()
        tree=ttk.Treeview(right,columns=("date","project","category","amount"),show="headings",height=6)
        for c,h in zip(("date","project","category","amount"),("تاریخ","پروژه","دسته‌بندی","مبلغ (تومان)")):
            tree.heading(c,text=h); tree.column(c,anchor="center",width=125)
        tree.pack(fill="both",expand=True)
        tree.tag_configure("odd",background="#f7f9fc")
        for idx,r in enumerate(rows):
            tree.insert("","end",values=(r["date"],r["project"],r["category"],money(r["amount"])),
                        tags=("odd" if idx%2 else "even",))
        # compact footer note keeps independent cash transfers clearly separate
        tk.Label(self.content,text="نکته: پرداخت و دریافت در بخش مستقل خود نگهداری می‌شود و در جمع درآمد و هزینه بالا محاسبه نشده است.",
                 bg=self.BG,fg="#8492a6",font=("Tahoma",8)).pack(anchor="e",pady=(10,0))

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
        date=tk.StringVar(value=datetime.now().strftime("%Y/%m/%d")); desc=tk.StringVar()
        self.form_field(form,"پروژه",ttk.Combobox(form,textvariable=project_var,values=list(project_map),state="readonly",width=35))
        self.form_field(form,"هزینه‌کننده",ttk.Combobox(form,textvariable=payer_var,values=list(payer_map),state="readonly",width=35))
        self.form_field(form,"دسته‌بندی",ttk.Combobox(form,textvariable=cat,values=self.CATEGORIES,state="readonly",width=35))
        amount_entry=self.entry(form,amount,38)
        amount_entry.bind("<KeyRelease>",lambda e:self.format_amount_entry(amount_entry,amount))
        self.form_field(form,"مبلغ (تومان)  |  جداکننده سه‌رقمی با /",amount_entry)
        self.form_field(form,"تاریخ (شمسی یا دلخواه)",self.entry(form,date,38))
        self.form_field(form,"شرح هزینه",self.entry(form,desc,55))
        def save():
            try:
                a=int(amount.get().replace(",","").replace("/","").replace("٬","").strip())
                if a<=0: raise ValueError()
                d=date.get().strip()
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
        date=tk.StringVar(value=existing["date"] if existing else datetime.now().strftime("%Y/%m/%d"))
        desc=tk.StringVar(value=existing["description"] if existing else "")
        self.form_field(form,"پروژه",ttk.Combobox(form,textvariable=project_var,values=list(project_map),state="readonly",width=38))
        self.form_field(form,"دسته‌بندی درآمد",ttk.Combobox(form,textvariable=cat_var,values=list(cat_map),state="readonly",width=38))
        amount_entry=self.entry(form,amount,38); amount_entry.bind("<KeyRelease>",lambda e:self.format_amount_entry(amount_entry,amount))
        self.form_field(form,"مبلغ دریافتی (تومان)",amount_entry)
        self.form_field(form,"تاریخ دریافت",self.entry(form,date,38))
        self.form_field(form,"شرح / نام مشتری",self.entry(form,desc,55))
        def save():
            try:
                a=int(amount.get().replace("/","").replace(",","").replace("٬","").strip())
                if a<=0 or not date.get().strip(): raise ValueError
                self.store.backup()
                if editing:
                    self.store.conn.execute("UPDATE incomes SET project_id=?,category_id=?,amount=?,date=?,description=? WHERE id=?",
                        (project_map[project_var.get()],cat_map[cat_var.get()],a,date.get().strip(),desc.get().strip(),income_id))
                else:
                    self.store.conn.execute("""INSERT INTO incomes(project_id,category_id,amount,date,description,created_at)
                        VALUES(?,?,?,?,?,?)""",(project_map[project_var.get()],cat_map[cat_var.get()],a,date.get().strip(),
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


    def show_payment_receipts(self):
        """Independent cash-transfer ledger; never included in income/expense totals."""
        self.clear()
        self.label(self.content,"⇄  ثبت و پیگیری پرداخت و دریافت",18,bold=True).pack(anchor="e",pady=(0,12))
        self.label(self.content,"این بخش مستقل از ماژول‌های هزینه و درآمد است و در جمع‌های مالی آن‌ها محاسبه نمی‌شود.",
                   9,self.MUTED).pack(anchor="e",pady=(0,12))

        filters=tk.Frame(self.content,bg=self.PANEL,padx=12,pady=12)
        filters.pack(fill="x",pady=(0,12))
        op_var=tk.StringVar(value="همه موارد")
        payer_var=tk.StringVar(value="همه پرداخت‌کنندگان")
        query_var=tk.StringVar()
        payers=self.store.conn.execute("SELECT id,name FROM payers ORDER BY name").fetchall()
        payer_map={"همه پرداخت‌کنندگان":None}
        for person in payers:
            payer_map[person["name"]]=person["id"]
        ttk.Combobox(filters,textvariable=op_var,values=["همه موارد","پرداخت","دریافت"],
                     state="readonly",width=14).pack(side="right",padx=4)
        ttk.Combobox(filters,textvariable=payer_var,values=list(payer_map),
                     state="readonly",width=20).pack(side="right",padx=4)
        self.entry(filters,query_var,25).pack(side="right",padx=4,ipady=5)
        self.label(filters,"جست‌وجو",9,self.MUTED).pack(side="right",padx=4)

        summary=tk.Frame(self.content,bg=self.BG)
        summary.pack(fill="x",pady=(0,10))
        table_holder=tk.Frame(self.content,bg=self.BG)
        table_holder.pack(fill="both",expand=True)
        actions=tk.Frame(self.content,bg=self.BG)
        actions.pack(fill="x",pady=8)
        tree_ref={"tree":None}

        def refresh():
            for w in table_holder.winfo_children():
                w.destroy()
            sql="""SELECT t.*,COALESCE(py.name,'—') payer_name
                   FROM payment_receipts t LEFT JOIN payers py ON py.id=t.payer_id
                   WHERE 1=1"""
            args=[]
            if op_var.get()!="همه موارد":
                sql+=" AND t.operation_type=?"; args.append(op_var.get())
            if payer_var.get()!="همه پرداخت‌کنندگان":
                sql+=" AND t.payer_id=?"; args.append(payer_map[payer_var.get()])
            term=query_var.get().strip()
            if term:
                sql+=" AND (t.recipient LIKE ? OR t.reference LIKE ? OR t.description LIKE ? OR t.date LIKE ? OR py.name LIKE ?)"
                args.extend([f"%{term}%"]*5)
            sql+=" ORDER BY t.date DESC,t.id DESC"
            rows=self.store.conn.execute(sql,args).fetchall()
            tree=ttk.Treeview(table_holder,columns=("date","type","payer","recipient","amount","method","reference","description"),
                              show="headings")
            headings={"date":"تاریخ انتقال","type":"نوع","payer":"پرداخت‌کننده","recipient":"دریافت‌کننده",
                      "amount":"مبلغ (تومان)","method":"روش پرداخت","reference":"شماره پیگیری","description":"توضیحات"}
            widths={"date":105,"type":85,"payer":125,"recipient":140,"amount":135,"method":110,"reference":120,"description":180}
            for col in headings:
                tree.heading(col,text=headings[col])
                tree.column(col,anchor="center",width=widths[col])
            tree.pack(side="left",fill="both",expand=True)
            sb=ttk.Scrollbar(table_holder,orient="vertical",command=tree.yview)
            sb.pack(side="right",fill="y"); tree.configure(yscrollcommand=sb.set)
            for r in rows:
                tree.insert("","end",iid=str(r["id"]),values=(r["date"],r["operation_type"],r["payer_name"],
                    r["recipient"],money(r["amount"]),r["payment_method"],r["reference"],r["description"]))
            tree_ref["tree"]=tree
            paid=sum(r["amount"] for r in rows if r["operation_type"]=="پرداخت")
            received=sum(r["amount"] for r in rows if r["operation_type"]=="دریافت")
            for w in summary.winfo_children(): w.destroy()
            for title,val,color in [("جمع پرداخت‌ها",paid,self.RED),("جمع دریافت‌ها",received,self.GREEN),
                                    ("تعداد رکوردها",len(rows),self.ACCENT)]:
                self.card(summary,title,(money(val)+" تومان") if isinstance(val,int) and title!="تعداد رکوردها" else str(val),color).pack(
                    side="right",fill="x",expand=True,padx=5)
            return tree

        def open_form(record_id=None):
            existing=self.store.conn.execute("SELECT * FROM payment_receipts WHERE id=?",(record_id,)).fetchone() if record_id else None
            if record_id and not existing:
                messagebox.showerror("یافت نشد","رکورد انتخاب‌شده پیدا نشد."); return
            win=tk.Toplevel(self); win.title("ثبت پرداخت / دریافت" if not existing else "اصلاح پرداخت / دریافت")
            win.geometry("560x690"); win.configure(bg=self.BG); win.transient(self); win.grab_set()
            self.label(win,"اطلاعات انتقال وجه",16,bold=True).pack(anchor="e",padx=22,pady=16)
            form=tk.Frame(win,bg=self.PANEL,padx=22,pady=18); form.pack(fill="both",expand=True,padx=18,pady=8)
            type_var=tk.StringVar(value=existing["operation_type"] if existing else "پرداخت")
            payer_options={"انتخاب نشده":None}
            for p in payers: payer_options[p["name"]]=p["id"]
            current_payer=self.store.conn.execute("SELECT name FROM payers WHERE id=?",
                (existing["payer_id"],)).fetchone() if existing and existing["payer_id"] else None
            payer_name=current_payer["name"] if current_payer and current_payer["name"] in payer_options else "انتخاب نشده"
            payer_name_var=tk.StringVar(value=payer_name)
            recipient_var=tk.StringVar(value=existing["recipient"] if existing else "")
            amount_var=tk.StringVar(value=(f"{existing['amount']:,}".replace(",","/") if existing else ""))
            date_var=tk.StringVar(value=existing["date"] if existing else jalali_today())
            method_var=tk.StringVar(value=existing["payment_method"] if existing else "کارت‌به‌کارت")
            reference_var=tk.StringVar(value=existing["reference"] if existing else "")
            description_var=tk.StringVar(value=existing["description"] if existing else "")
            self.form_field(form,"نوع عملیات",ttk.Combobox(form,textvariable=type_var,
                values=["پرداخت","دریافت"],state="readonly",width=38))
            self.form_field(form,"پرداخت‌کننده (از فهرست هزینه‌کنندگان)",ttk.Combobox(form,textvariable=payer_name_var,
                values=list(payer_options),state="readonly",width=38))
            self.form_field(form,"دریافت‌کننده / طرف حساب",self.entry(form,recipient_var,41))
            amount_entry=self.entry(form,amount_var,41)
            amount_entry.bind("<KeyRelease>",lambda e:self.format_amount_entry(amount_entry,amount_var))
            self.form_field(form,"مبلغ (تومان)",amount_entry)
            self.form_field(form,"تاریخ انتقال",self.entry(form,date_var,41))
            self.form_field(form,"روش پرداخت",ttk.Combobox(form,textvariable=method_var,
                values=["نقدی","کارت‌به‌کارت","واریز بانکی","چک","سایر"],width=38))
            self.form_field(form,"شماره پیگیری / مرجع",self.entry(form,reference_var,41))
            self.form_field(form,"توضیحات",self.entry(form,description_var,48))
            def save():
                try:
                    amount=int(amount_var.get().replace("/","").replace(",","").replace("٬","").strip())
                    if amount<=0 or not date_var.get().strip() or not recipient_var.get().strip():
                        raise ValueError
                    values=(type_var.get(),payer_options.get(payer_name_var.get()),recipient_var.get().strip(),
                            amount,date_var.get().strip(),method_var.get().strip(),reference_var.get().strip(),
                            description_var.get().strip())
                    self.store.backup()
                    if existing:
                        self.store.conn.execute("""UPDATE payment_receipts SET operation_type=?,payer_id=?,recipient=?,
                            amount=?,date=?,payment_method=?,reference=?,description=? WHERE id=?""",values+(record_id,))
                    else:
                        self.store.conn.execute("""INSERT INTO payment_receipts(operation_type,payer_id,recipient,
                            amount,date,payment_method,reference,description,created_at)
                            VALUES(?,?,?,?,?,?,?,?,?)""",values+(datetime.now().isoformat(timespec="seconds"),))
                    self.store.conn.commit(); win.destroy(); refresh()
                    messagebox.showinfo("ذخیره شد","اطلاعات پرداخت / دریافت ذخیره شد.")
                except ValueError:
                    messagebox.showerror("ورودی نامعتبر","مبلغ مثبت، تاریخ و نام دریافت‌کننده را وارد کنید.",parent=win)
                except Exception as exc:
                    messagebox.showerror("خطا",str(exc),parent=win)
            self.button(form,"ذخیره اطلاعات",save,"green").pack(anchor="e",pady=18)
            self.button(form,"انصراف",win.destroy).pack(anchor="e")

        def edit_selected():
            tree=tree_ref["tree"]
            sel=tree.selection() if tree else ()
            if not sel:
                messagebox.showwarning("انتخاب رکورد","ابتدا یک ردیف را انتخاب کنید."); return
            open_form(int(sel[0]))
        def delete_selected():
            tree=tree_ref["tree"]
            sel=tree.selection() if tree else ()
            if not sel:
                messagebox.showwarning("انتخاب رکورد","ابتدا یک ردیف را انتخاب کنید."); return
            if messagebox.askyesno("حذف رکورد","این رکورد پرداخت / دریافت حذف شود؟"):
                self.store.backup()
                self.store.conn.execute("DELETE FROM payment_receipts WHERE id=?",(int(sel[0]),))
                self.store.conn.commit(); refresh()
        self.button(filters,"اعمال فیلتر",refresh,"accent").pack(side="right",padx=4)
        self.button(filters,"پاک‌کردن",lambda:(op_var.set("همه موارد"),payer_var.set("همه پرداخت‌کنندگان"),query_var.set(""),refresh())).pack(side="right",padx=4)
        self.button(actions,"＋ ثبت مورد جدید",lambda:open_form(),"green").pack(side="right",padx=4)
        self.button(actions,"✎ اصلاح مورد انتخاب‌شده",edit_selected,"accent").pack(side="right",padx=4)
        self.button(actions,"حذف مورد انتخاب‌شده",delete_selected,"red").pack(side="right",padx=4)
        tree=refresh()
        tree.bind("<Double-1>",lambda e:edit_selected())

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
        amount_var=tk.StringVar(value=f"{row['amount']:,}".replace(",","/")); date_var=tk.StringVar(value=row["date"]); desc_var=tk.StringVar(value=row["description"])
        self.form_field(form,"پروژه",ttk.Combobox(form,textvariable=project_var,values=list(pmap),state="readonly",width=38))
        self.form_field(form,"هزینه‌کننده",ttk.Combobox(form,textvariable=payer_var,values=list(payer_map),state="readonly",width=38))
        self.form_field(form,"دسته‌بندی",ttk.Combobox(form,textvariable=category_var,values=self.CATEGORIES,state="readonly",width=38))
        amount_entry=self.entry(form,amount_var,40); amount_entry.bind("<KeyRelease>",lambda e:self.format_amount_entry(amount_entry,amount_var))
        self.form_field(form,"مبلغ (تومان)",amount_entry)
        self.form_field(form,"تاریخ",self.entry(form,date_var,40))
        self.form_field(form,"شرح هزینه",self.entry(form,desc_var,50))
        def save_edit():
            try:
                amount=int(amount_var.get().replace("/","").replace(",","").strip())
                if amount<=0 or not date_var.get().strip(): raise ValueError
                self.store.backup()
                self.store.conn.execute("""UPDATE expenses SET project_id=?,payer_id=?,category=?,amount=?,date=?,description=? WHERE id=?""",
                    (pmap[project_var.get()],payer_map.get(payer_var.get()),category_var.get(),amount,date_var.get().strip(),desc_var.get().strip(),expense_id))
                self.store.conn.commit(); win.destroy(); reload_callback()
                messagebox.showinfo("ذخیره شد","اصلاحات هزینه با موفقیت ذخیره شد.")
            except ValueError: messagebox.showerror("ورودی نامعتبر","مبلغ باید عدد صحیح بزرگ‌تر از صفر باشد و تاریخ خالی نباشد.")
            except Exception as exc: messagebox.showerror("خطا",str(exc))
        self.button(form,"💾 ذخیره اصلاحات",save_edit,"green").pack(anchor="e",pady=18)

    def show_reports(self):
        self.clear()
        self.label(self.content,"📊 گزارش‌گیری مالی",18,bold=True).pack(anchor="e",pady=(0,14))
        controls=tk.Frame(self.content,bg=self.PANEL,padx=14,pady=12); controls.pack(fill="x")
        kind=tk.StringVar(value="هزینه به تفکیک هزینه‌کننده و پروژه")
        start=tk.StringVar(); end=tk.StringVar()
        payer_rows=self.store.conn.execute("SELECT id,name FROM payers ORDER BY name").fetchall()
        payer_map={"همه هزینه‌کنندگان":None}
        for p in payer_rows: payer_map[p["name"]]=p["id"]
        projects=self.store.conn.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        project_map={"همه پروژه‌ها":None}
        for p in projects: project_map[p["name"]]=p["id"]
        categories=self.store.conn.execute("SELECT id,name FROM income_categories ORDER BY name").fetchall()
        income_cat_map={"همه دسته‌های درآمد":None}
        for c in categories: income_cat_map[c["name"]]=c["id"]
        payer=tk.StringVar(value="همه هزینه‌کنندگان")
        project=tk.StringVar(value="همه پروژه‌ها")
        incat=tk.StringVar(value="همه دسته‌های درآمد")
        self.label(controls,"نوع گزارش",9,self.MUTED).pack(side="right",padx=4)
        ttk.Combobox(controls,textvariable=kind,state="readonly",width=34,values=[
            "هزینه به تفکیک هزینه‌کننده و پروژه","هزینه به تفکیک پروژه","هزینه به تفکیک دسته‌بندی",
            "ریز هزینه‌ها","درآمد به تفکیک پروژه","درآمد به تفکیک دسته‌بندی","ریز درآمدها","خلاصه مالی"]).pack(side="right",padx=4)
        self.label(controls,"هزینه‌کننده",9,self.MUTED).pack(side="right",padx=3)
        ttk.Combobox(controls,textvariable=payer,values=list(payer_map),state="readonly",width=17).pack(side="right",padx=3)
        self.label(controls,"پروژه",9,self.MUTED).pack(side="right",padx=3)
        ttk.Combobox(controls,textvariable=project,values=list(project_map),state="readonly",width=17).pack(side="right",padx=3)
        self.label(controls,"دسته درآمد",9,self.MUTED).pack(side="right",padx=3)
        ttk.Combobox(controls,textvariable=incat,values=list(income_cat_map),state="readonly",width=17).pack(side="right",padx=3)
        self.label(controls,"از تاریخ",9,self.MUTED).pack(side="right",padx=3)
        self.entry(controls,start,11).pack(side="right",padx=3,ipady=4)
        self.label(controls,"تا تاریخ",9,self.MUTED).pack(side="right",padx=3)
        self.entry(controls,end,11).pack(side="right",padx=3,ipady=4)
        holder=tk.Frame(self.content,bg=self.BG); holder.pack(fill="both",expand=True,pady=12)
        summary=tk.Label(self.content,text="",bg=self.BG,fg=self.GREEN,font=("Tahoma",12,"bold")); summary.pack(anchor="e",pady=5)
        current_rows=[]
        current_headers=[]
        def generate():
            nonlocal current_rows,current_headers
            for w in holder.winfo_children(): w.destroy()
            k=kind.get()
            if k in ("هزینه به تفکیک هزینه‌کننده و پروژه","هزینه به تفکیک پروژه","هزینه به تفکیک دسته‌بندی","ریز هزینه‌ها"):
                sql="""SELECT e.date,COALESCE(py.name,'ثبت نشده') payer,COALESCE(p.name,'عمومی') project,
                       e.category,e.amount,e.description FROM expenses e
                       LEFT JOIN payers py ON py.id=e.payer_id LEFT JOIN projects p ON p.id=e.project_id WHERE 1=1"""
                args=[]
                if start.get().strip(): sql+=" AND e.date>=?"; args.append(start.get().strip())
                if end.get().strip(): sql+=" AND e.date<=?"; args.append(end.get().strip())
                if payer.get()!="همه هزینه‌کنندگان": sql+=" AND e.payer_id=?"; args.append(payer_map[payer.get()])
                if project.get()!="همه پروژه‌ها": sql+=" AND e.project_id=?"; args.append(project_map[project.get()])
                if k=="هزینه به تفکیک هزینه‌کننده و پروژه":
                    sql="SELECT payer,project,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY payer,project ORDER BY amount DESC"
                    current_headers=["هزینه‌کننده","پروژه","تعداد","مجموع هزینه (تومان)"]
                    current_rows=self.store.conn.execute(sql,args).fetchall()
                elif k=="هزینه به تفکیک پروژه":
                    sql="SELECT project,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY project ORDER BY amount DESC"
                    current_headers=["پروژه","تعداد","مجموع هزینه (تومان)"]
                    current_rows=self.store.conn.execute(sql,args).fetchall()
                elif k=="هزینه به تفکیک دسته‌بندی":
                    sql="SELECT category,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY category ORDER BY amount DESC"
                    current_headers=["دسته‌بندی","تعداد","مجموع هزینه (تومان)"]
                    current_rows=self.store.conn.execute(sql,args).fetchall()
                else:
                    sql+=" ORDER BY e.date DESC,e.id DESC"
                    current_headers=["تاریخ","هزینه‌کننده","پروژه","دسته‌بندی","مبلغ (تومان)","شرح"]
                    current_rows=self.store.conn.execute(sql,args).fetchall()
            elif k in ("درآمد به تفکیک پروژه","درآمد به تفکیک دسته‌بندی","ریز درآمدها"):
                sql="""SELECT i.date,COALESCE(p.name,'عمومی') project,COALESCE(c.name,'بدون دسته') category,
                       i.amount,i.description FROM incomes i LEFT JOIN projects p ON p.id=i.project_id
                       LEFT JOIN income_categories c ON c.id=i.category_id WHERE 1=1"""
                args=[]
                if start.get().strip(): sql+=" AND i.date>=?"; args.append(start.get().strip())
                if end.get().strip(): sql+=" AND i.date<=?"; args.append(end.get().strip())
                if project.get()!="همه پروژه‌ها": sql+=" AND i.project_id=?"; args.append(project_map[project.get()])
                if incat.get()!="همه دسته‌های درآمد": sql+=" AND i.category_id=?"; args.append(income_cat_map[incat.get()])
                if k=="درآمد به تفکیک پروژه":
                    sql="SELECT project,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY project ORDER BY amount DESC"
                    current_headers=["پروژه","تعداد","مجموع درآمد (تومان)"]
                elif k=="درآمد به تفکیک دسته‌بندی":
                    sql="SELECT category,COUNT(*) count,SUM(amount) amount FROM ("+sql+") GROUP BY category ORDER BY amount DESC"
                    current_headers=["دسته‌بندی","تعداد","مجموع درآمد (تومان)"]
                else:
                    sql+=" ORDER BY i.date DESC,i.id DESC"
                    current_headers=["تاریخ","پروژه","دسته‌بندی","مبلغ (تومان)","شرح"]
                current_rows=self.store.conn.execute(sql,args).fetchall()
            else:
                income=self.store.conn.execute("SELECT COALESCE(SUM(amount),0) FROM incomes WHERE date>=? AND date<=?",
                    (start.get().strip() or "0000",end.get().strip() or "9999")).fetchone()[0]
                expense=self.store.conn.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE date>=? AND date<=?",
                    (start.get().strip() or "0000",end.get().strip() or "9999")).fetchone()[0]
                current_headers=["عنوان","مبلغ (تومان)"]
                current_rows=[("مجموع درآمد",income),("مجموع هزینه",expense),("مانده",income-expense)]
            tree=ttk.Treeview(holder,columns=[f"c{i}" for i in range(len(current_headers))],show="headings")
            for i,h in enumerate(current_headers):
                tree.heading(f"c{i}",text=h); tree.column(f"c{i}",anchor="center",width=170)
            tree.pack(fill="both",expand=True)
            for r in current_rows:
                vals=[]
                for v in tuple(r):
                    vals.append(money(v) if isinstance(v,(int,float)) and len(vals)==len(current_headers)-1 else v)
                tree.insert("","end",values=vals)
            amount_index = current_headers.index("مجموع هزینه (تومان)") if "مجموع هزینه (تومان)" in current_headers else (
                current_headers.index("مجموع درآمد (تومان)") if "مجموع درآمد (تومان)" in current_headers else (
                current_headers.index("مبلغ (تومان)") if "مبلغ (تومان)" in current_headers else -1))
            total=sum(int(r[amount_index] or 0) for r in current_rows) if amount_index>=0 and current_rows else 0
            summary.config(text=f"مجموع مبالغ این گزارش: {money(total)} تومان  |  تعداد ردیف: {len(current_rows)}")
        def export_report():
            if not current_rows: generate()
            path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")],initialfile="financial_report.csv")
            if not path: return
            with open(path,"w",newline="",encoding="utf-8-sig") as f:
                w=csv.writer(f); w.writerow(current_headers)
                for r in current_rows: w.writerow(list(r))
            messagebox.showinfo("گزارش ذخیره شد","فایل CSV گزارش ذخیره شد.")
        def export_pdf():
            generate()
            self.export_pdf_report(current_headers,current_rows,"گزارش مالی دخل‌وخرج")
        self.button(controls,"🔎 تهیه گزارش",generate,"accent").pack(side="right",padx=5)
        self.button(controls,"📄 خروجی PDF",export_pdf,"green").pack(side="right",padx=5)
        self.button(controls,"📤 خروجی CSV",export_report).pack(side="right",padx=5)
        self.label(self.content,"تاریخ‌ها را با قالب YYYY/MM/DD وارد کنید؛ فیلترها را می‌توانید ترکیبی استفاده کنید.",9,self.MUTED).pack(anchor="e")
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

