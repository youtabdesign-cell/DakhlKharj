# -*- coding: utf-8 -*-
"""
DakhlKharj v1.0 - Portable project expense manager
Run with Python 3.10+; build on Windows with build_windows.bat.
"""
import os, sys, sqlite3, shutil, csv, subprocess, traceback
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

APP_VERSION = "1.1.0"
APP_NAME = "دخل‌وخرج"

def app_root():
    # In a frozen EXE, keep Data beside the EXE. In source mode, beside this file.
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent

ROOT = app_root()
DATA_DIR = ROOT / "Data"
BACKUP_DIR = DATA_DIR / "Backups"
DB_PATH = DATA_DIR / "database.db"
DATA_DIR.mkdir(exist_ok=True)
BACKUP_DIR.mkdir(exist_ok=True)

def money(n):
    try: return f"{int(n):,}"
    except Exception: return str(n)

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
        cur.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('schema_version','1')")
        cur.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('app_version','1.0.0')")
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
        self.geometry("1280x820")
        self.minsize(1060,700)
        self.configure(bg=self.BG)
        self.store=Store()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.style=ttk.Style(self)
        try: self.style.theme_use("clam")
        except: pass
        self.style.configure("Treeview", background=self.PANEL, foreground=self.FG,
                             fieldbackground=self.PANEL, rowheight=36, borderwidth=0,
                             font=("Tahoma",10))
        self.style.configure("Treeview.Heading", background="#e5edf7", foreground="#243247",
                             relief="flat", font=("Tahoma",10,"bold"), padding=9)
        self.style.map("Treeview", background=[("selected","#dbeafe")], foreground=[("selected","#1e3a8a")])
        self.style.configure("TCombobox", fieldbackground=self.PANEL2, background=self.PANEL2,
                             foreground=self.FG, arrowcolor=self.FG, padding=6)
        self.build()
        self.refresh_all()

    def label(self,parent,text,size=10,color=None,bold=False):
        return tk.Label(parent,text=text,bg=parent.cget("bg"),fg=color or self.FG,
                        font=("Tahoma",size,"bold" if bold else "normal"))

    def button(self,parent,text,command,kind="normal"):
        colors={"normal":("#e2e8f0","#1e293b"),"accent":("#2563eb","white"),
                "green":("#059669","white"),"red":("#dc2626","white")}
        bg,fg=colors[kind]
        return tk.Button(parent,text=text,command=command,bg=bg,fg=fg,
                         activebackground=bg,activeforeground=fg,relief="flat",
                         padx=14,pady=8,cursor="hand2",font=("Tahoma",9,"bold"))

    def entry(self,parent,var,width=20):
        return tk.Entry(parent,textvariable=var,width=width,bg=self.PANEL2,fg=self.FG,
                        insertbackground=self.FG,relief="flat",font=("Tahoma",10),
                        highlightthickness=1,highlightbackground="#cbd5e1")

    def build(self):
        top=tk.Frame(self,bg="#ffffff",height=82,highlightbackground="#dbe4ef",highlightthickness=1); top.pack(fill="x")
        tk.Label(top,text="💼  دخل‌وخرج",bg="#ffffff",fg="#172554",
                 font=("Tahoma",23,"bold")).pack(side="right",padx=24,pady=18)
        tk.Label(top,text=f"مدیریت هوشمند هزینه پروژه‌ها  |  نسخه {APP_VERSION}",
                 bg="#ffffff",fg=self.MUTED,font=("Tahoma",10)).pack(side="right",pady=29)
        nav=tk.Frame(self,bg=self.BG); nav.pack(fill="x",padx=18,pady=(14,4))
        for txt,cmd in [("🏠 داشبورد",self.show_dashboard),("➕ ثبت هزینه",self.show_add_expense),
                        ("🏗 پروژه‌ها",self.show_projects),("📋 هزینه‌ها",self.show_expenses),
                        ("📊 گزارش‌ها",self.show_reports),("💾 پشتیبان",self.backup_now)]:
            self.button(nav,txt,cmd,"accent" if "داشبورد" in txt else "normal").pack(side="right",padx=4)
        self.content=tk.Frame(self,bg=self.BG); self.content.pack(fill="both",expand=True,padx=20,pady=14)
        self.status=tk.Label(self,text=f"اطلاعات در مسیر محلی Data ذخیره می‌شود: {DATA_DIR}",
                             bg="#e8eef6",fg=self.MUTED,anchor="w",font=("Tahoma",8),padx=10,pady=7)
        self.status.pack(fill="x",side="bottom")

    def clear(self):
        for w in self.content.winfo_children(): w.destroy()

    def card(self,parent,title,value,color=None):
        f=tk.Frame(parent,bg=self.PANEL,padx=18,pady=16)
        self.label(f,title,10,self.MUTED).pack(anchor="e")
        tk.Label(f,text=value,bg=self.PANEL,fg=color or self.FG,font=("Tahoma",19,"bold")).pack(anchor="e",pady=(8,0))
        return f

    def totals(self):
        c=self.store.conn
        total=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses").fetchone()[0]
        projects=c.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        count=c.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        general=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE project_id IS NULL").fetchone()[0]
        return total,projects,count,general

    def show_dashboard(self):
        self.clear()
        self.label(self.content,"داشبورد مالی",18,bold=True).pack(anchor="e",pady=(0,16))
        total,projects,count,general=self.totals()
        row=tk.Frame(self.content,bg=self.BG); row.pack(fill="x")
        for title,val,col in [("مجموع کل هزینه‌ها",money(total)+" تومان",self.GREEN),
                              ("هزینه‌های عمومی",money(general)+" تومان",self.ACCENT),
                              ("تعداد پروژه‌ها",str(projects),self.FG),
                              ("تعداد ثبت هزینه",str(count),self.FG)]:
            self.card(row,title,val,col).pack(side="right",fill="x",expand=True,padx=5)
        self.label(self.content,"آخرین هزینه‌های ثبت‌شده",13,bold=True).pack(anchor="e",pady=(28,10))
        self.expense_table(self.content,limit=10)

    def expense_table(self,parent,rows=None,limit=None):
        cols=("date","project","category","description","amount")
        headings={"date":"تاریخ","project":"پروژه","category":"دسته‌بندی","description":"شرح","amount":"مبلغ (تومان)"}
        wrap=tk.Frame(parent,bg=self.BG); wrap.pack(fill="both",expand=True)
        tree=ttk.Treeview(wrap,columns=cols,show="headings")
        for col in cols:
            tree.heading(col,text=headings[col],anchor="center")
            tree.column(col,anchor="center",width=150 if col!="description" else 280)
        tree.pack(side="left",fill="both",expand=True)
        sb=ttk.Scrollbar(wrap,orient="vertical",command=tree.yview); sb.pack(side="right",fill="y")
        tree.configure(yscrollcommand=sb.set)
        if rows is None:
            sql="""SELECT e.*, COALESCE(p.name,'عمومی') project FROM expenses e
                   LEFT JOIN projects p ON p.id=e.project_id ORDER BY e.id DESC"""
            if limit: sql+=f" LIMIT {int(limit)}"
            rows=self.store.conn.execute(sql).fetchall()
        for r in rows:
            tree.insert("","end",iid=str(r["id"]),values=(r["date"],r["project"],r["category"],
                        r["description"],money(r["amount"])))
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
        date=tk.StringVar(value=datetime.now().strftime("%Y/%m/%d")); desc=tk.StringVar()
        self.form_field(form,"پروژه",ttk.Combobox(form,textvariable=project_var,values=list(project_map),state="readonly",width=35))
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
                self.store.conn.execute("""INSERT INTO expenses(project_id,category,amount,date,description,created_at)
                    VALUES(?,?,?,?,?,?)""",(project_map.get(project_var.get()),cat.get(),a,d,desc.get().strip(),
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
        projects=self.store.conn.execute("SELECT id,name FROM projects ORDER BY name").fetchall()
        pmap={"همه پروژه‌ها":None,"هزینه‌های عمومی":-1}
        for p in projects: pmap[p["name"]]=p["id"]
        self.entry(bar,q,28).pack(side="right",padx=5,ipady=5)
        self.label(bar,"جست‌وجو",9,self.MUTED).pack(side="right",padx=4)
        ttk.Combobox(bar,textvariable=project,values=list(pmap),state="readonly",width=20).pack(side="right",padx=5)
        ttk.Combobox(bar,textvariable=category,values=["همه دسته‌ها"]+self.CATEGORIES,state="readonly",width=17).pack(side="right",padx=5)
        holder=tk.Frame(self.content,bg=self.BG); holder.pack(fill="both",expand=True)
        tree=None
        def load():
            nonlocal tree
            for w in holder.winfo_children(): w.destroy()
            sql="""SELECT e.*,COALESCE(p.name,'عمومی') project FROM expenses e
                   LEFT JOIN projects p ON p.id=e.project_id WHERE 1=1"""
            args=[]
            if project.get()=="هزینه‌های عمومی": sql+=" AND e.project_id IS NULL"
            elif project.get()!="همه پروژه‌ها": sql+=" AND e.project_id=?"; args.append(pmap[project.get()])
            if category.get()!="همه دسته‌ها": sql+=" AND e.category=?"; args.append(category.get())
            term=q.get().strip()
            if term:
                sql+=" AND (e.description LIKE ? OR e.date LIKE ? OR p.name LIKE ?)"
                args += [f"%{term}%"]*3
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
        amount_var=tk.StringVar(value=f"{row['amount']:,}".replace(",","/")); date_var=tk.StringVar(value=row["date"]); desc_var=tk.StringVar(value=row["description"])
        self.form_field(form,"پروژه",ttk.Combobox(form,textvariable=project_var,values=list(pmap),state="readonly",width=38))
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
                self.store.conn.execute("""UPDATE expenses SET project_id=?,category=?,amount=?,date=?,description=? WHERE id=?""",
                    (pmap[project_var.get()],category_var.get(),amount,date_var.get().strip(),desc_var.get().strip(),expense_id))
                self.store.conn.commit(); win.destroy(); reload_callback()
                messagebox.showinfo("ذخیره شد","اصلاحات هزینه با موفقیت ذخیره شد.")
            except ValueError: messagebox.showerror("ورودی نامعتبر","مبلغ باید عدد صحیح بزرگ‌تر از صفر باشد و تاریخ خالی نباشد.")
            except Exception as exc: messagebox.showerror("خطا",str(exc))
        self.button(form,"💾 ذخیره اصلاحات",save_edit,"green").pack(anchor="e",pady=18)

    def show_reports(self):
        self.clear()
        self.label(self.content,"📊 گزارش‌گیری هزینه‌ها",18,bold=True).pack(anchor="e",pady=(0,14))
        controls=tk.Frame(self.content,bg=self.PANEL,padx=16,pady=14); controls.pack(fill="x")
        report_type=tk.StringVar(value="خلاصه به تفکیک پروژه")
        start_var=tk.StringVar(); end_var=tk.StringVar()
        self.label(controls,"نوع گزارش",9,self.MUTED).pack(side="right",padx=5)
        ttk.Combobox(controls,textvariable=report_type,state="readonly",width=25,values=[
            "خلاصه به تفکیک پروژه","خلاصه به تفکیک دسته‌بندی","گزارش ماهانه","هزینه‌های عمومی","ریز تمام هزینه‌ها"]).pack(side="right",padx=6)
        self.label(controls,"از تاریخ",9,self.MUTED).pack(side="right",padx=4)
        self.entry(controls,start_var,13).pack(side="right",padx=4,ipady=5)
        self.label(controls,"تا تاریخ",9,self.MUTED).pack(side="right",padx=4)
        self.entry(controls,end_var,13).pack(side="right",padx=4,ipady=5)
        holder=tk.Frame(self.content,bg=self.BG); holder.pack(fill="both",expand=True,pady=12)
        summary=tk.Label(self.content,text="",bg=self.BG,fg=self.GREEN,font=("Tahoma",12,"bold")); summary.pack(anchor="e",pady=6)
        current_rows=[]
        def generate():
            nonlocal current_rows
            for w in holder.winfo_children(): w.destroy()
            where=[]; params=[]
            if start_var.get().strip(): where.append("e.date>=?"); params.append(start_var.get().strip())
            if end_var.get().strip(): where.append("e.date<=?"); params.append(end_var.get().strip())
            clause=(" WHERE "+" AND ".join(where)) if where else ""
            kind=report_type.get()
            if kind=="خلاصه به تفکیک پروژه":
                sql="SELECT COALESCE(p.name,'عمومی') AS label,COUNT(e.id) AS cnt,SUM(e.amount) AS total FROM expenses e LEFT JOIN projects p ON p.id=e.project_id"+clause+" GROUP BY e.project_id ORDER BY total DESC"
                headers=("label","cnt","total"); titles=("پروژه","تعداد هزینه","مجموع (تومان)")
            elif kind=="خلاصه به تفکیک دسته‌بندی":
                sql="SELECT e.category AS label,COUNT(*) AS cnt,SUM(e.amount) AS total FROM expenses e"+clause+" GROUP BY e.category ORDER BY total DESC"
                headers=("label","cnt","total"); titles=("دسته‌بندی","تعداد هزینه","مجموع (تومان)")
            elif kind=="گزارش ماهانه":
                sql="SELECT substr(e.date,1,7) AS label,COUNT(*) AS cnt,SUM(e.amount) AS total FROM expenses e"+clause+" GROUP BY substr(e.date,1,7) ORDER BY label"
                headers=("label","cnt","total"); titles=("ماه (بر اساس متن تاریخ)","تعداد هزینه","مجموع (تومان)")
            elif kind=="هزینه‌های عمومی":
                extra=(" AND " if clause else " WHERE ")+"e.project_id IS NULL"
                sql="SELECT e.date AS label,e.category AS cnt,e.amount AS total FROM expenses e"+clause+extra+" ORDER BY e.date DESC"
                headers=("label","cnt","total"); titles=("تاریخ","دسته‌بندی","مبلغ (تومان)")
            else:
                sql="SELECT e.date AS label,COALESCE(p.name,'عمومی') AS cnt,e.amount AS total FROM expenses e LEFT JOIN projects p ON p.id=e.project_id"+clause+" ORDER BY e.date DESC"
                headers=("label","cnt","total"); titles=("تاریخ","پروژه","مبلغ (تومان)")
            current_rows=self.store.conn.execute(sql,params).fetchall()
            tree=ttk.Treeview(holder,columns=headers,show="headings")
            for col,title in zip(headers,titles): tree.heading(col,text=title); tree.column(col,anchor="center",width=260)
            tree.pack(fill="both",expand=True)
            for r in current_rows: tree.insert("","end",values=(r[headers[0]],r[headers[1]],money(r[headers[2]])))
            total=sum(int(r[headers[2]] or 0) for r in current_rows)
            summary.config(text=f"مجموع گزارش: {money(total)} تومان     |     تعداد ردیف: {len(current_rows)}")
        def export_report():
            if not current_rows: generate()
            path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")],initialfile="expense_report.csv")
            if not path: return
            with open(path,"w",newline="",encoding="utf-8-sig") as f:
                w=csv.writer(f); w.writerow(["ستون اول","ستون دوم","مبلغ/مجموع تومان"])
                for r in current_rows: w.writerow(list(r))
            messagebox.showinfo("گزارش ذخیره شد","فایل CSV گزارش ذخیره شد.")
        self.button(controls,"🔎 تهیه گزارش",generate,"accent").pack(side="right",padx=8)
        self.button(controls,"📤 خروجی گزارش",export_report).pack(side="right",padx=4)
        self.label(self.content,"برای محدود کردن گزارش، تاریخ شروع و پایان را با قالب YYYY/MM/DD وارد کنید.",9,self.MUTED).pack(anchor="e")
        generate()

    def export_csv(self):
        path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")],initialfile="expenses.csv")
        if not path: return
        rows=self.store.conn.execute("""SELECT e.date,COALESCE(p.name,'عمومی'),e.category,e.amount,e.description
            FROM expenses e LEFT JOIN projects p ON p.id=e.project_id ORDER BY e.id DESC""").fetchall()
        with open(path,"w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f); w.writerow(["تاریخ","پروژه","دسته‌بندی","مبلغ تومان","شرح"])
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
