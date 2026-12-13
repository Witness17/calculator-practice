import os, sys, json, re, hmac, hashlib, secrets, subprocess, webbrowser
from pathlib import Path
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

try:
    import mysql.connector
    from mysql.connector import Error, IntegrityError
except ImportError:
    mysql = None
    Error = Exception
    IntegrityError = Exception

APP_TITLE = 'Калькулятор стоимости работ'

def app_dir():
    return Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent

def load_config():
    path = app_dir() / 'config.json'
    if not path.exists():
        example = app_dir() / 'config.example.json'
        if example.exists():
            path.write_text(example.read_text(encoding='utf-8'), encoding='utf-8')
    return json.loads(path.read_text(encoding='utf-8'))

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 240_000)
    return salt.hex() + '$' + digest.hex()

def verify_password(password, stored):
    try:
        salt_hex, digest_hex = stored.split('$', 1)
        actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt_hex), 240_000).hex()
        return hmac.compare_digest(actual, digest_hex)
    except Exception:
        return False

def money(value):
    return Decimal(str(value).replace(',', '.')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

def calculate(project, hours, rate, expenses):
    project = project.strip()
    if not project or len(project) > 150:
        raise ValueError('Название проекта должно содержать от 1 до 150 символов.')
    vals = []
    for label, raw in [('Количество часов', hours), ('Стоимость часа', rate), ('Дополнительные расходы', expenses)]:
        try:
            val = money(raw)
        except (InvalidOperation, ValueError):
            raise ValueError(f'Поле «{label}» должно содержать число.')
        if val < 0 or val > Decimal('999999999.99'):
            raise ValueError(f'Поле «{label}» должно быть неотрицательным числом.')
        vals.append(val)
    total = (vals[0] * vals[1] + vals[2]).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return project, vals[0], vals[1], vals[2], total

class Database:
    def __init__(self, cfg):
        if mysql is None:
            raise RuntimeError('Не установлен mysql-connector-python. Запустите install.bat.')
        self.cfg = cfg
        self.conn = mysql.connector.connect(host=cfg['host'], port=int(cfg.get('port',3306)), user=cfg['user'], password=cfg['password'], database=cfg['database'], autocommit=False, connection_timeout=8)
        self.ensure_schema()

    def cursor(self, dictionary=True):
        return self.conn.cursor(dictionary=dictionary)

    def ensure_schema(self):
        cur = self.cursor(False)
        cur.execute('''CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            login VARCHAR(60) NOT NULL UNIQUE,
            display_name VARCHAR(120) NOT NULL,
            password_hash VARCHAR(160) NOT NULL,
            role ENUM('admin','user') NOT NULL DEFAULT 'user',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
        cur.execute('''CREATE TABLE IF NOT EXISTS calculations (
            id BIGINT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            project VARCHAR(150) NOT NULL,
            hours DECIMAL(12,2) NOT NULL,
            rate DECIMAL(12,2) NOT NULL,
            expenses DECIMAL(12,2) NOT NULL DEFAULT 0,
            total DECIMAL(14,2) NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_calculations_user FOREIGN KEY (user_id) REFERENCES users(id)
                ON UPDATE CASCADE ON DELETE RESTRICT,
            INDEX idx_calculations_user_created (user_id, created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
        self.conn.commit()
        cur.execute('SELECT COUNT(*) AS n FROM users')
        if cur.fetchone()[0] == 0:
            cur.execute('INSERT INTO users(login,display_name,password_hash,role) VALUES(%s,%s,%s,%s)', ('1','Администратор',hash_password('1'),'admin'))
            cur.execute('INSERT INTO users(login,display_name,password_hash,role) VALUES(%s,%s,%s,%s)', ('2','Сотрудник',hash_password('1'),'user'))
            self.conn.commit()
        cur.close()

    def authenticate(self, login, password):
        cur = self.cursor(); cur.execute('SELECT * FROM users WHERE login=%s', (login.strip(),)); row=cur.fetchone(); cur.close()
        return row if row and verify_password(password, row['password_hash']) else None

    def list_calculations(self, actor):
        cur=self.cursor()
        if actor['role']=='admin':
            cur.execute('''SELECT c.*,u.display_name,u.login FROM calculations c JOIN users u ON u.id=c.user_id ORDER BY c.created_at DESC,c.id DESC''')
        else:
            cur.execute('''SELECT c.*,u.display_name,u.login FROM calculations c JOIN users u ON u.id=c.user_id WHERE c.user_id=%s ORDER BY c.created_at DESC,c.id DESC''',(actor['id'],))
        rows=cur.fetchall(); cur.close(); return rows

    def save_calculation(self, actor, data, calc_id=None):
        project,hours,rate,expenses,total=data
        cur=self.cursor(False)
        if calc_id is None:
            cur.execute('INSERT INTO calculations(user_id,project,hours,rate,expenses,total) VALUES(%s,%s,%s,%s,%s,%s)',(actor['id'],project,hours,rate,expenses,total))
        else:
            if actor['role']=='admin':
                cur.execute('UPDATE calculations SET project=%s,hours=%s,rate=%s,expenses=%s,total=%s WHERE id=%s',(project,hours,rate,expenses,total,calc_id))
            else:
                cur.execute('UPDATE calculations SET project=%s,hours=%s,rate=%s,expenses=%s,total=%s WHERE id=%s AND user_id=%s',(project,hours,rate,expenses,total,calc_id,actor['id']))
            if cur.rowcount == 0: raise PermissionError('Запись не найдена или нет прав на изменение.')
        self.conn.commit(); cur.close()

    def delete_calculation(self, actor, calc_id):
        cur=self.cursor(False)
        if actor['role']=='admin': cur.execute('DELETE FROM calculations WHERE id=%s',(calc_id,))
        else: cur.execute('DELETE FROM calculations WHERE id=%s AND user_id=%s',(calc_id,actor['id']))
        if cur.rowcount==0: raise PermissionError('Запись не найдена или нет прав на удаление.')
        self.conn.commit(); cur.close()

    def users(self):
        cur=self.cursor(); cur.execute('SELECT id,login,display_name,role,created_at FROM users ORDER BY id'); rows=cur.fetchall(); cur.close(); return rows

    def save_user(self, login, display_name, role, password, user_id=None):
        if not login.strip() or not display_name.strip(): raise ValueError('Заполните логин и отображаемое имя.')
        cur=self.cursor(False)
        if user_id:
            if password.strip(): cur.execute('UPDATE users SET login=%s,display_name=%s,role=%s,password_hash=%s WHERE id=%s',(login.strip(),display_name.strip(),role,hash_password(password),user_id))
            else: cur.execute('UPDATE users SET login=%s,display_name=%s,role=%s WHERE id=%s',(login.strip(),display_name.strip(),role,user_id))
        else:
            if not password: raise ValueError('Для нового пользователя задайте пароль.')
            cur.execute('INSERT INTO users(login,display_name,role,password_hash) VALUES(%s,%s,%s,%s)',(login.strip(),display_name.strip(),role,hash_password(password)))
        self.conn.commit(); cur.close()

    def delete_user(self, user_id):
        cur=self.cursor(False); cur.execute('SELECT role FROM users WHERE id=%s',(user_id,)); row=cur.fetchone()
        if not row: cur.close(); return
        if row[0]=='admin':
            cur.execute("SELECT COUNT(*) FROM users WHERE role='admin'"); count=cur.fetchone()[0]
            if count<=1: cur.close(); raise ValueError('Нельзя удалить последнего администратора.')
        cur.execute('DELETE FROM users WHERE id=%s',(user_id,)); self.conn.commit(); cur.close()

class App:
    def __init__(self, root, db):
        self.root=root; self.db=db; self.actor=None; self.selected_id=None; self.rows=[]
        self.root.title(APP_TITLE); self.root.geometry('1080x700'); self.root.minsize(900,600)
        self.style=ttk.Style(); self.style.theme_use('clam')
        self.style.configure('Treeview',rowheight=28,font=('Segoe UI',10)); self.style.configure('Treeview.Heading',font=('Segoe UI',10,'bold'))
        self.login_screen()

    def clear(self):
        for w in self.root.winfo_children(): w.destroy()

    def login_screen(self):
        self.actor=None; self.clear(); frame=ttk.Frame(self.root,padding=40); frame.place(relx=.5,rely=.5,anchor='center')
        ttk.Label(frame,text='Калькулятор стоимости работ',font=('Segoe UI',20,'bold')).pack(pady=(0,8))
        ttk.Label(frame,text='Войдите в систему для продолжения',font=('Segoe UI',10)).pack(pady=(0,22))
        self.login_var=tk.StringVar(); self.pass_var=tk.StringVar()
        ttk.Label(frame,text='Логин').pack(anchor='w'); le=ttk.Entry(frame,textvariable=self.login_var,width=34); le.pack(pady=(4,12))
        ttk.Label(frame,text='Пароль').pack(anchor='w'); pe=ttk.Entry(frame,textvariable=self.pass_var,show='*',width=34); pe.pack(pady=(4,16))
        ttk.Button(frame,text='Войти',command=self.login).pack(fill='x')
        ttk.Label(frame,text='Начальные учётные записи: администратор 1 / 1; пользователь 2 / 1',foreground='#555').pack(pady=(18,0))
        le.focus_set(); self.root.bind('<Return>',lambda e:self.login())

    def login(self):
        try: user=self.db.authenticate(self.login_var.get(),self.pass_var.get())
        except Exception as e: messagebox.showerror('Ошибка базы данных',str(e)); return
        if not user: messagebox.showerror('Авторизация','Неверный логин или пароль.'); return
        self.actor=user; self.root.unbind('<Return>'); self.main_screen()

    def main_screen(self):
        self.clear(); top=ttk.Frame(self.root,padding=(16,12)); top.pack(fill='x')
        ttk.Label(top,text=APP_TITLE,font=('Segoe UI',18,'bold')).pack(side='left')
        role='Администратор' if self.actor['role']=='admin' else 'Пользователь'
        ttk.Label(top,text=f"{self.actor['display_name']} · {role}").pack(side='right')
        form=ttk.LabelFrame(self.root,text='Данные расчёта',padding=12); form.pack(fill='x',padx=16,pady=8)
        self.vars={k:tk.StringVar() for k in ('project','hours','rate','expenses')}
        self.vars['expenses'].set('0')
        labels=[('Название проекта','project'),('Количество часов','hours'),('Стоимость часа, ₽','rate'),('Дополнительные расходы, ₽','expenses')]
        for i,(label,key) in enumerate(labels):
            ttk.Label(form,text=label).grid(row=0,column=i,sticky='w',padx=5)
            ttk.Entry(form,textvariable=self.vars[key],width=25).grid(row=1,column=i,sticky='ew',padx=5,pady=5)
        form.columnconfigure((0,1,2,3),weight=1)
        actions=ttk.Frame(form); actions.grid(row=2,column=0,columnspan=4,sticky='w',pady=(8,0))
        ttk.Button(actions,text='Рассчитать',command=self.calculate).pack(side='left',padx=3)
        ttk.Button(actions,text='Добавить',command=self.add_record).pack(side='left',padx=3)
        ttk.Button(actions,text='Изменить',command=self.edit_record).pack(side='left',padx=3)
        ttk.Button(actions,text='Удалить',command=self.delete_record).pack(side='left',padx=3)
        ttk.Button(actions,text='Очистить поля',command=self.clear_fields).pack(side='left',padx=3)
        self.total_var=tk.StringVar(value='Итог: —'); ttk.Label(form,textvariable=self.total_var,font=('Segoe UI',13,'bold')).grid(row=3,column=0,columnspan=4,sticky='w',padx=5,pady=8)
        bar=ttk.Frame(self.root,padding=(16,4)); bar.pack(fill='x')
        ttk.Button(bar,text='Обновить',command=self.refresh).pack(side='left',padx=3)
        ttk.Button(bar,text='Печать / PDF',command=self.export_pdf).pack(side='left',padx=3)
        if self.actor['role']=='admin': ttk.Button(bar,text='Пользователи',command=self.users_window).pack(side='left',padx=3)
        ttk.Button(bar,text='Выйти',command=self.login_screen).pack(side='right',padx=3)
        cols=('id','project','hours','rate','expenses','total','display_name','created_at')
        self.tree=ttk.Treeview(self.root,columns=cols,show='headings',selectmode='browse')
        headings={'id':'№','project':'Проект','hours':'Часы','rate':'Ставка, ₽','expenses':'Расходы, ₽','total':'Итого, ₽','display_name':'Пользователь','created_at':'Дата'}
        widths={'id':50,'project':220,'hours':80,'rate':100,'expenses':110,'total':110,'display_name':140,'created_at':150}
        for c in cols: self.tree.heading(c,text=headings[c]); self.tree.column(c,width=widths[c],anchor='center' if c not in ('project','display_name') else 'w')
        self.tree.pack(fill='both',expand=True,padx=16,pady=(4,16)); self.tree.bind('<<TreeviewSelect>>',self.select_record)
        self.refresh()

    def calculate(self):
        try:
            d=calculate(*(self.vars[k].get() for k in ('project','hours','rate','expenses')))
            self.total_var.set(f'Итог: {d[4]:,.2f} ₽'.replace(',',' ')); return d
        except ValueError as e: messagebox.showerror('Проверка данных',str(e)); return None

    def add_record(self):
        data=self.calculate()
        if data:
            try: self.db.save_calculation(self.actor,data); self.refresh(); self.clear_fields(); messagebox.showinfo('Сохранение','Расчёт добавлен.')
            except Exception as e: messagebox.showerror('Ошибка',str(e))

    def edit_record(self):
        if not self.selected_id: messagebox.showwarning('Изменение','Выберите запись в таблице.'); return
        data=self.calculate()
        if data:
            try: self.db.save_calculation(self.actor,data,self.selected_id); self.refresh(); messagebox.showinfo('Изменение','Запись изменена.')
            except Exception as e: messagebox.showerror('Ошибка',str(e))

    def delete_record(self):
        if not self.selected_id: messagebox.showwarning('Удаление','Выберите запись в таблице.'); return
        if not messagebox.askyesno('Подтверждение','Удалить выбранный расчёт?'): return
        try: self.db.delete_calculation(self.actor,self.selected_id); self.selected_id=None; self.refresh(); self.clear_fields()
        except Exception as e: messagebox.showerror('Ошибка',str(e))

    def clear_fields(self):
        for v in self.vars.values(): v.set('')
        self.total_var.set('Итог: —'); self.selected_id=None
        if hasattr(self,'tree'): self.tree.selection_remove(self.tree.selection())

    def refresh(self):
        try: self.rows=self.db.list_calculations(self.actor)
        except Exception as e: messagebox.showerror('Ошибка БД',str(e)); return
        for item in self.tree.get_children(): self.tree.delete(item)
        for r in self.rows:
            self.tree.insert('', 'end', iid=str(r['id']), values=(r['id'],r['project'],r['hours'],r['rate'],r['expenses'],r['total'],r['display_name'],str(r['created_at'])))

    def select_record(self,event=None):
        sel=self.tree.selection()
        if not sel: return
        self.selected_id=int(sel[0]); row=next((x for x in self.rows if x['id']==self.selected_id),None)
        if row:
            for k in ('project','hours','rate','expenses'): self.vars[k].set(str(row[k]))
            self.total_var.set(f"Итог: {Decimal(str(row['total'])):,.2f} ₽".replace(',',' '))

    def export_pdf(self):
        path=filedialog.asksaveasfilename(defaultextension='.pdf',filetypes=[('PDF','*.pdf')],initialfile='Расчёты_стоимости_работ.pdf')
        if not path: return
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            fonts=[Path('C:/Windows/Fonts/arial.ttf'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
            font=next((p for p in fonts if p.exists()),None)
            if font: pdfmetrics.registerFont(TTFont('ReportFont',str(font))); fname='ReportFont'
            else: fname='Helvetica'
            doc=SimpleDocTemplate(path,pagesize=landscape(A4),rightMargin=24,leftMargin=24,topMargin=24,bottomMargin=24)
            style=ParagraphStyle('TitleRu',parent=getSampleStyleSheet()['Title'],fontName=fname,fontSize=16)
            story=[Paragraph('Отчёт по расчётам стоимости работ',style),Spacer(1,12)]
            data=[['№','Проект','Часы','Ставка, ₽','Расходы, ₽','Итого, ₽','Пользователь','Дата']]
            for r in self.rows: data.append([str(r['id']),str(r['project']),str(r['hours']),str(r['rate']),str(r['expenses']),str(r['total']),str(r['display_name']),str(r['created_at'])])
            table=Table(data,repeatRows=1,colWidths=[32,170,55,70,75,75,105,110])
            table.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),fname),('FONTSIZE',(0,0),(-1,-1),8),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#dce6f1')),('GRID',(0,0),(-1,-1),.4,colors.grey),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f4f7fb')])]))
            story.append(table); doc.build(story)
            messagebox.showinfo('PDF','Отчёт сохранён. Для печати откройте PDF и нажмите Ctrl+P.')
            if messagebox.askyesno('Печать','Открыть созданный PDF?'): os.startfile(path) if os.name=='nt' else webbrowser.open(Path(path).as_uri())
        except Exception as e: messagebox.showerror('Экспорт PDF',f'Не удалось создать PDF: {e}')

    def users_window(self):
        win=tk.Toplevel(self.root); win.title('Управление пользователями'); win.geometry('700x470'); win.transient(self.root)
        tree=ttk.Treeview(win,columns=('id','login','name','role'),show='headings',height=10)
        for c,t,w in [('id','ID',50),('login','Логин',130),('name','Имя',260),('role','Роль',120)]: tree.heading(c,text=t); tree.column(c,width=w)
        tree.pack(fill='both',expand=True,padx=12,pady=12)
        frm=ttk.LabelFrame(win,text='Учётная запись',padding=10); frm.pack(fill='x',padx=12)
        login=tk.StringVar(); name=tk.StringVar(); role=tk.StringVar(value='user'); password=tk.StringVar(); current={'id':None}
        for i,(lab,var) in enumerate([('Логин',login),('Имя',name),('Новый пароль',password)]):
            ttk.Label(frm,text=lab).grid(row=0,column=i,sticky='w'); ttk.Entry(frm,textvariable=var,show='*' if i==2 else '').grid(row=1,column=i,padx=4,sticky='ew')
        ttk.Label(frm,text='Роль').grid(row=0,column=3,sticky='w'); ttk.Combobox(frm,textvariable=role,values=['admin','user'],state='readonly',width=10).grid(row=1,column=3,padx=4)
        frm.columnconfigure((0,1,2),weight=1)
        def reload():
            for x in tree.get_children(): tree.delete(x)
            for u in self.db.users(): tree.insert('','end',iid=str(u['id']),values=(u['id'],u['login'],u['display_name'],u['role']))
        def pick(e=None):
            s=tree.selection()
            if not s:return
            vals=tree.item(s[0],'values'); current['id']=int(vals[0]); login.set(vals[1]); name.set(vals[2]); role.set(vals[3]); password.set('')
        def save():
            try: self.db.save_user(login.get(),name.get(),role.get(),password.get(),current['id']); reload(); messagebox.showinfo('Пользователи','Учётная запись сохранена.',parent=win)
            except Exception as e: messagebox.showerror('Ошибка',str(e),parent=win)
        def new(): current['id']=None; login.set(''); name.set(''); role.set('user'); password.set('')
        def delete():
            if not current['id']: return
            if messagebox.askyesno('Удаление','Удалить выбранного пользователя?',parent=win):
                try: self.db.delete_user(current['id']); new(); reload()
                except Exception as e: messagebox.showerror('Ошибка',str(e),parent=win)
        tree.bind('<<TreeviewSelect>>',pick)
        buttons=ttk.Frame(win,padding=10); buttons.pack(fill='x')
        ttk.Button(buttons,text='Новый',command=new).pack(side='left',padx=3); ttk.Button(buttons,text='Сохранить',command=save).pack(side='left',padx=3); ttk.Button(buttons,text='Удалить',command=delete).pack(side='left',padx=3); ttk.Button(buttons,text='Обновить',command=reload).pack(side='left',padx=3)
        reload()

def main():
    root=tk.Tk()
    try:
        cfg=load_config(); db=Database(cfg)
    except Exception as e:
        root.withdraw(); messagebox.showerror('Подключение к MySQL',f'Не удалось подключиться к базе данных.\n\n{e}\n\nПроверьте config.json, доступность MySQL и настройки сети.'); root.destroy(); return
    App(root,db); root.mainloop(); db.conn.close()

if __name__=='__main__': main()
