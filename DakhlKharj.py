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

APP_VERSION = "1.0.0"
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
    BG="#111827"; PANEL="#1f2937"; PANEL2="#273449"; FG="#f3f4f6"
    MUTED="#9ca3af"; ACCENT="#38bdf8"; GREEN="#34d399"; RED="#fb7185"
    CATEGORIES=["مصالح","دستمزد","حمل‌ونقل","تجهیزات","اجاره","خدمات","سایر"]

    def __init__(self):
        super().__init__()
        self.title(f"دخل‌وخرج | نسخه {APP_VERSION}")
        self.geometry("1180x760")
        self.minsize(980,650)
        self.configure(bg=self.BG)
        self.store=Store()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.style=ttk.Style(self)
        try: self.style.theme_use("clam")
        except: pass
        self.style.configure("Treeview", background=self.PANEL, foreground=self.FG,
                             fieldbackground=self.PANEL, rowheight=30, borderwidth=0)
        self.style.configure("Treeview.Heading", background=self.PANEL2, foreground=self.FG,
                             relief="flat", font=("Tahoma",10,"bold"))
        self.style.map("Treeview", background=[("selected","#164e63")], foreground=[("selected","white")])
        self.style.configure("TCombobox", fieldbackground=self.PANEL2, background=self.PANEL2,
                             foreground=self.FG, arrowcolor=self.FG)
        self.build()
        self.refresh_all()

    def label(self,parent,text,size=10,color=None,bold=False):
        return tk.Label(parent,text=text,bg=parent.cget("bg"),fg=color or self.FG,
                        font=("Tahoma",size,"bold" if bold else "normal"))

    def button(self,parent,text,command,kind="normal"):
        colors={"normal":("#334155",self.FG),"accent":("#0369a1","white"),
                "green":("#047857","white"),"red":("#9f1239","white")}
        bg,fg=colors[kind]
        return tk.Button(parent,text=text,command=command,bg=bg,fg=fg,
                         activebackground=bg,activeforeground=fg,relief="flat",
                         padx=14,pady=8,cursor="hand2",font=("Tahoma",9,"bold"))

    def entry(self,parent,var,width=20):
        return tk.Entry(parent,textvariable=var,width=width,bg=self.PANEL2,fg=self.FG,
                        insertbackground=self.FG,relief="flat",font=("Tahoma",10),
                        highlightthickness=1,highlightbackground="#475569")

    def build(self):
        top=tk.Frame(self,bg="#0b1220",height=76); top.pack(fill="x")
        tk.Label(top,text="دخل‌وخرج",bg="#0b1220",fg="white",
                 font=("Tahoma",22,"bold")).pack(side="right",padx=24,pady=18)
        tk.Label(top,text=f"مدیریت هزینه پروژه‌ها  |  نسخه {APP_VERSION}",
                 bg="#0b1220",fg=self.MUTED,font=("Tahoma",10)).pack(side="right",pady=27)
        nav=tk.Frame(self,bg=self.BG); nav.pack(fill="x",padx=18,pady=(12,4))
        for txt,cmd in [("داشبورد",self.show_dashboard),("ثبت هزینه",self.show_add_expense),
                        ("پروژه‌ها",self.show_projects),("فهرست هزینه‌ها",self.show_expenses),
                        ("پشتیبان‌گیری",self.backup_now)]:
            self.button(nav,txt,cmd,"accent" if txt=="داشبورد" else "normal").pack(side="right",padx=4)
        self.content=tk.Frame(self,bg=self.BG); self.content.pack(fill="both",expand=True,padx=20,pady=14)
        self.status=tk.Label(self,text=f"اطلاعات در مسیر محلی Data ذخیره می‌شود: {DATA_DIR}",
                             bg="#0b1220",fg=self.MUTED,anchor="w",font=("Tahoma",8),padx=10,pady=6)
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
        self.form_field(form,"مبلغ (تومان)",self.entry(form,amount,38))
        self.form_field(form,"تاریخ (شمسی یا دلخواه)",self.entry(form,date,38))
        self.form_field(form,"شرح هزینه",self.entry(form,desc,55))
        def save():
            try:
                a=int(amount.get().replace(",","").strip())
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
        self.button(actions,"حذف هزینه انتخاب‌شده",delete_expense,"red").pack(side="right")
        self.button(actions,"خروجی CSV",self.export_csv).pack(side="right",padx=8)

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
