import os, sqlite3, uuid, csv, io, hashlib
from datetime import datetime, date, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE = os.path.abspath(os.path.dirname(__file__))
DB = os.path.join(BASE, 'beata_school.db')
UPLOAD = os.path.join(BASE, 'uploads')
os.makedirs(UPLOAD, exist_ok=True)
app = Flask(__name__)
app.secret_key = os.environ.get('BEATA_SECRET_KEY', 'CHANGE-THIS-SECRET-KEY-BEFORE-PRODUCTION')
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')
app.config.update(UPLOAD_FOLDER=UPLOAD, MAX_CONTENT_LENGTH=8*1024*1024)
ALLOWED = {'png','jpg','jpeg','pdf','webp'}
GRADES = ['KG 1','KG 2','Grade 1','Grade 2','Grade 3','Grade 4','Grade 5','Grade 6','Grade 7','Grade 8']
MONTHS = ['መስከረም','ጥቅምት','ኅዳር','ታኅሣሥ','ጥር','የካቲት','መጋቢት','ሚያዝያ','ግንቦት','ሰኔ','ሐምሌ','ነሐሴ']
BANKS = ['Commercial Bank of Ethiopia','Amhara Bank','Ahadu Bank','Awash Bank','Other']
SUBJECTS = ['Amharic','English','Mathematics','Environmental Science','General Science','Social Studies','Afan Oromo','ICT','Civics and Ethical Education','Physical Education','Art','Moral Education','Afaan Oromoo','Amharic Literature','English Language','Basic Technology','Health Education','Citizenship Education','Music','Environmental Studies']

def db():
    con=sqlite3.connect(DB); con.row_factory=sqlite3.Row; return con

def init_db():
    c=db()
    c.executescript('''
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, full_name TEXT NOT NULL, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','teacher')));
    CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY, full_name TEXT NOT NULL, sex TEXT NOT NULL, age INTEGER NOT NULL, grade TEXT NOT NULL, student_type TEXT NOT NULL, parent_phone TEXT NOT NULL, telecom TEXT NOT NULL, photo TEXT, document TEXT, document_type TEXT, enrollment_date TEXT NOT NULL, registration_status TEXT NOT NULL DEFAULT 'Pending', service_user TEXT NOT NULL DEFAULT 'No', initial_bank TEXT, initial_transaction TEXT, initial_receipt TEXT, notes TEXT, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS service_payments(id INTEGER PRIMARY KEY, student_name TEXT NOT NULL, month TEXT NOT NULL, ethiopian_year TEXT NOT NULL, amount REAL, bank TEXT NOT NULL, transaction_no TEXT NOT NULL UNIQUE, receipt TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending', submitted_at TEXT NOT NULL, reviewed_by TEXT, UNIQUE(student_name, month, ethiopian_year));
    CREATE TABLE IF NOT EXISTS grades(id INTEGER PRIMARY KEY, student_name TEXT NOT NULL, grade TEXT NOT NULL, subject TEXT NOT NULL, term TEXT NOT NULL, score REAL NOT NULL CHECK(score>=0 AND score<=100), teacher_name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pending', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(student_name, grade, subject, term));
    CREATE TABLE IF NOT EXISTS complaints(id INTEGER PRIMARY KEY, full_name TEXT NOT NULL, grade TEXT NOT NULL, recipient TEXT NOT NULL, message TEXT NOT NULL, reply TEXT, status TEXT NOT NULL DEFAULT 'Open', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL, details TEXT, created_at TEXT NOT NULL);
    ''')
    if not c.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
        c.execute('INSERT INTO users(full_name,username,password,role) VALUES(?,?,?,?)',('System Administrator','admin',generate_password_hash('Admin@12345'),'admin'))
    for table, column in [('students','initial_receipt_hash'),('service_payments','receipt_hash')]:
        cols=[r['name'] for r in c.execute(f'PRAGMA table_info({table})').fetchall()]
        if column not in cols: c.execute(f'ALTER TABLE {table} ADD COLUMN {column} TEXT')
    c.commit(); c.close()

# Ethiopian calendar display/conversion. Enrollment dates and deadlines use Ethiopian dates.
def gregorian_to_ethiopian(g):
    # Uses the Ethiopian calendar epoch and a 4-year leap cycle.
    # Ethiopian new year is September 11, or September 12 before a Gregorian leap year.
    gy,gm,gd = g.year,g.month,g.day
    new_year_day = 12 if (gy%4==3) else 11
    if gm > 9 or (gm == 9 and gd >= new_year_day): ey=gy-7
    else: ey=gy-8
    # Ethiopian year starts on Sep 11/12 of preceding Gregorian year.
    start_year = ey+7
    start_g = date(start_year,9,12 if (start_year%4==3) else 11)
    delta=(g-start_g).days
    em=delta//30+1; ed=delta%30+1
    if em>13: em=13; ed=min(delta-360+1,6)
    return ey,em,ed

def ethiopian_to_gregorian(year, month, day):
    """Convert an Ethiopian calendar date to Gregorian without external packages."""
    if year < 1 or month < 1 or month > 13 or day < 1:
        raise ValueError('Invalid Ethiopian calendar date.')
    start_year = year + 7
    start_day = 12 if start_year % 4 == 3 else 11
    start = date(start_year, 9, start_day)
    month_length = 6 if month == 13 and year % 4 == 3 else (5 if month == 13 else 30)
    if month == 13 and day > month_length or month < 13 and day > 30:
        raise ValueError('Invalid Ethiopian calendar day.')
    return start + timedelta(days=(month - 1) * 30 + day - 1)

def today_ethiopian():
    y,m,d = gregorian_to_ethiopian(date.today())
    return f'{y:04d}-{m:02d}-{d:02d}'

def registration_is_open(student_type, settings):
    prefix = 'old' if student_type == 'Existing' else 'new'
    if settings.get(prefix + '_open', '1') != '1':
        return False
    deadline = settings.get(prefix + '_deadline', '').strip()
    if deadline:
        try:
            y,m,d = [int(x) for x in deadline.split('-')]
            return date.today() <= ethiopian_to_gregorian(y,m,d)
        except Exception:
            return False
    return True

def now_iso(): return datetime.now().isoformat(timespec='seconds')
def logged_in(): return 'user_id' in session

def role_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapped(*a,**kw):
            if not logged_in(): return redirect(url_for('login'))
            if session.get('role') not in roles: abort(403)
            return fn(*a,**kw)
        return wrapped
    return deco

def audit(action, details=''):
    if logged_in():
        c=db(); c.execute('INSERT INTO audit(actor,action,details,created_at) VALUES(?,?,?,?)',(session.get('full_name'),action,details,now_iso())); c.commit(); c.close()

def upload_hash(name):
    if not name: return None
    h=hashlib.sha256()
    with open(os.path.join(UPLOAD,name),'rb') as f:
        for chunk in iter(lambda:f.read(65536),b''): h.update(chunk)
    return h.hexdigest()

def save_upload(field, required=False):
    f=request.files.get(field)
    if not f or not f.filename:
        if required: raise ValueError('Please upload the required file.')
        return None
    ext=f.filename.rsplit('.',1)[-1].lower() if '.' in f.filename else ''
    if ext not in ALLOWED: raise ValueError('Only JPG, PNG, WEBP and PDF files are accepted.')
    name=uuid.uuid4().hex+'.'+ext
    f.save(os.path.join(UPLOAD,name)); return name

@app.after_request
def security_headers(response):
    response.headers.setdefault('X-Content-Type-Options','nosniff')
    response.headers.setdefault('X-Frame-Options','DENY')
    response.headers.setdefault('Referrer-Policy','strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy','camera=(), microphone=(), geolocation=()')
    return response

@app.context_processor
def inject():
    lang=session.get('lang','en')
    return dict(lang=lang, grades=GRADES, months=MONTHS, current_user=session.get('full_name'), role=session.get('role'))

@app.route('/language/<value>')
def language(value):
    if value not in ('en','am'): abort(404)
    session['lang']=value
    return redirect(request.referrer or url_for('index'))

@app.route('/')
def index():
    if logged_in(): return redirect(url_for('dashboard'))
    return render_template('home.html')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method=='POST':
        username=request.form.get('username','').strip(); password=request.form.get('password','')
        c=db(); u=c.execute('SELECT * FROM users WHERE username=?',(username,)).fetchone(); c.close()
        if u and check_password_hash(u['password'],password):
            session.update(user_id=u['id'],full_name=u['full_name'],username=u['username'],role=u['role'])
            audit('Login'); return redirect(url_for('dashboard'))
        flash('Invalid username or password.','error')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear(); return redirect(url_for('index'))

@app.route('/dashboard')
@role_required('admin','teacher')
def dashboard():
    c=db()
    stats={
      'students':c.execute('SELECT COUNT(*) n FROM students').fetchone()['n'],
      'pending':c.execute("SELECT COUNT(*) n FROM students WHERE registration_status='Pending'").fetchone()['n'],
      'grades':c.execute("SELECT COUNT(*) n FROM grades WHERE status='Pending'").fetchone()['n'],
      'payments':c.execute("SELECT COUNT(*) n FROM service_payments WHERE status='Pending'").fetchone()['n']}
    recent=c.execute('SELECT * FROM students ORDER BY id DESC LIMIT 8').fetchall(); c.close()
    return render_template('dashboard.html',stats=stats,recent=recent)

@app.route('/students/new',methods=['GET','POST'])
def student_new():
    c=db(); settings={r['key']:r['value'] for r in c.execute('SELECT * FROM settings')}; c.close()
    requested_type = request.args.get('type', 'New')
    if requested_type not in ('New','Existing'): requested_type='New'
    if not registration_is_open(requested_type, settings): flash('This registration period is closed or its Ethiopian-calendar deadline has passed.','error'); return redirect(url_for('index'))
    if request.method=='POST':
      try:
        full=request.form.get('full_name','').strip(); sex=request.form.get('sex',''); grade=request.form.get('grade',''); stype=request.form.get('student_type',requested_type)
        if stype not in ('New','Existing') or not registration_is_open(stype, settings): raise ValueError('The selected registration period is closed.')
        age=int(request.form.get('age','0')); phone=request.form.get('parent_phone','').strip(); telecom=request.form.get('telecom','')
        if not full or sex not in ('Male','Female') or grade not in GRADES or age<1 or age>30: raise ValueError('Check full name, sex, grade and age.')
        if not (phone.startswith('+251') and len(phone)==13 and phone[1:].isdigit()): raise ValueError('Parent phone must use +251 followed by 9 digits.')
        if telecom not in ('Safaricom','Ethio telecom'): raise ValueError('Choose Safaricom or Ethio telecom.')
        if grade=='KG 1': doc=save_upload('birth_card',True); dtype='Birth card'
        else: doc=save_upload('transcript',True); dtype='Transcript'
        photo=save_upload('photo',True)
        receipt=save_upload('registration_receipt',True)
        receipt_hash=upload_hash(receipt)
        bank=request.form.get('initial_bank',''); txn=request.form.get('initial_transaction','').strip()
        if not bank or not txn: raise ValueError('Registration bank and transaction reference are required.')
        c=db(); dup=c.execute('SELECT id FROM students WHERE initial_transaction=? OR initial_receipt_hash=?',(txn,receipt_hash)).fetchone()
        if dup: raise ValueError('This transaction reference has already been submitted.')
        c.execute('''INSERT INTO students(full_name,sex,age,grade,student_type,parent_phone,telecom,photo,document,document_type,enrollment_date,service_user,initial_bank,initial_transaction,initial_receipt,created_at,initial_receipt_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          (full,sex,age,grade,stype,phone,telecom,photo,doc,dtype,today_ethiopian(),request.form.get('service_user','No'),bank,txn,receipt,now_iso(),receipt_hash))
        c.commit(); c.close(); flash('Registration submitted. Save your full name; the school will review your application.','success'); return redirect(url_for('index'))
      except Exception as e: flash(str(e),'error')
    return render_template('student_form.html')

@app.route('/admin/students')
@role_required('admin')
def students():
    status=request.args.get('status','All'); c=db()
    if status=='All': rows=c.execute('SELECT * FROM students ORDER BY id DESC').fetchall()
    else: rows=c.execute('SELECT * FROM students WHERE registration_status=? ORDER BY id DESC',(status,)).fetchall()
    c.close(); return render_template('students.html',rows=rows,status=status)

@app.route('/admin/student/<int:sid>/<action>',methods=['POST'])
@role_required('admin')
def student_action(sid,action):
    if action not in ('Approved','Rejected','Pending','delete'): abort(400)
    c=db()
    if action=='delete': c.execute('DELETE FROM students WHERE id=?',(sid,))
    else: c.execute('UPDATE students SET registration_status=? WHERE id=?',(action,sid))
    c.commit(); c.close(); audit('Student '+action,str(sid)); flash('Student record updated.','success'); return redirect(url_for('students'))

@app.route('/teacher/grades',methods=['GET','POST'])
@role_required('teacher','admin')
def grade_entry():
    if request.method=='POST':
      try:
        name=request.form.get('student_name','').strip(); grade=request.form.get('grade',''); subject=request.form.get('subject',''); term=request.form.get('term',''); score=float(request.form.get('score','-1'))
        if not name or grade not in GRADES or subject not in SUBJECTS or term not in ('Term 1','Term 2','Term 3') or not 0<=score<=100: raise ValueError('Enter a valid student full name, grade, subject, term and score from 0 to 100.')
        c=db(); s=c.execute("SELECT id FROM students WHERE full_name=? AND grade=? AND registration_status='Approved'",(name,grade)).fetchone()
        if not s: raise ValueError('No approved student found with that full name and grade.')
        old=c.execute('SELECT id FROM grades WHERE student_name=? AND grade=? AND subject=? AND term=?',(name,grade,subject,term)).fetchone()
        if old:
          c.execute('UPDATE grades SET score=?,teacher_name=?,status="Pending",updated_at=? WHERE id=?',(score,session['full_name'],now_iso(),old['id']))
        else:
          c.execute('INSERT INTO grades(student_name,grade,subject,term,score,teacher_name,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',(name,grade,subject,term,score,session['full_name'],now_iso(),now_iso()))
        c.commit(); c.close(); audit('Grade submitted',f'{name}: {subject} {score}'); flash('Result sent to administrator for approval.','success')
      except Exception as e: flash(str(e),'error')
    c=db(); rows=c.execute('SELECT * FROM grades ORDER BY id DESC LIMIT 100').fetchall(); c.close()
    return render_template('grades.html',rows=rows,subjects=SUBJECTS)

@app.route('/admin/grades')
@role_required('admin')
def grade_review():
    c=db(); rows=c.execute('SELECT * FROM grades ORDER BY CASE status WHEN "Pending" THEN 0 ELSE 1 END, id DESC').fetchall(); c.close(); return render_template('grade_review.html',rows=rows)

@app.route('/admin/grade/<int:gid>/<action>',methods=['POST'])
@role_required('admin')
def grade_action(gid,action):
    if action not in ('Approved','Rejected','delete'): abort(400)
    c=db()
    if action=='delete': c.execute('DELETE FROM grades WHERE id=?',(gid,))
    else: c.execute('UPDATE grades SET status=?,updated_at=? WHERE id=?',(action,now_iso(),gid))
    c.commit(); c.close(); audit('Grade '+action,str(gid)); return redirect(url_for('grade_review'))

@app.route('/student-portal',methods=['GET','POST'])
def student_portal():
    student=None; results=[]; payments=[]
    if request.method=='POST':
      name=request.form.get('full_name','').strip(); c=db()
      student=c.execute("SELECT * FROM students WHERE full_name=? AND registration_status='Approved'",(name,)).fetchone()
      rankings={}
      if student:
        results=c.execute("SELECT * FROM grades WHERE student_name=? AND status='Approved' ORDER BY term,subject",(name,)).fetchall()
        payments=c.execute('SELECT * FROM service_payments WHERE student_name=? ORDER BY id DESC',(name,)).fetchall()
        terms=sorted(set(r['term'] for r in results))
        for term in terms:
          averages=c.execute("SELECT student_name, AVG(score) AS avg_score FROM grades WHERE grade=? AND term=? AND status='Approved' GROUP BY student_name ORDER BY avg_score DESC",(student['grade'],term)).fetchall()
          ordered=[round(x['avg_score'],6) for x in averages]
          target=next((round(x['avg_score'],6) for x in averages if x['student_name']==name),None)
          rankings[term]={'average':target,'rank':(ordered.index(target)+1 if target is not None else None),'count':len(averages)}
      else: flash('No approved student record found. Check the full name.','error')
      c.close()
    if request.method!='POST': rankings={}
    return render_template('student_portal.html',student=student,results=results,payments=payments,rankings=rankings)

@app.route('/service-payment',methods=['GET','POST'])
def service_payment():
    if request.method=='POST':
      try:
        name=request.form.get('student_name','').strip(); month=request.form.get('month',''); year=request.form.get('ethiopian_year','').strip(); bank=request.form.get('bank',''); txn=request.form.get('transaction_no','').strip(); amount=request.form.get('amount')
        if not name or month not in MONTHS or not year.isdigit() or bank not in BANKS or not txn: raise ValueError('Complete all required payment fields.')
        receipt=save_upload('receipt',True); receipt_hash=upload_hash(receipt); c=db()
        if not c.execute("SELECT id FROM students WHERE full_name=? AND registration_status='Approved' AND service_user='Yes'",(name,)).fetchone(): raise ValueError('Approved service-using student not found.')
        if c.execute('SELECT id FROM service_payments WHERE transaction_no=? OR receipt_hash=?',(txn,receipt_hash)).fetchone(): raise ValueError('This transaction reference or receipt image has already been submitted.')
        c.execute('INSERT INTO service_payments(student_name,month,ethiopian_year,amount,bank,transaction_no,receipt,submitted_at,receipt_hash) VALUES(?,?,?,?,?,?,?,?,?)',(name,month,year,float(amount) if amount else None,bank,txn,receipt,now_iso(),receipt_hash))
        c.commit(); c.close(); flash('Monthly service payment submitted for review.','success'); return redirect(url_for('service_payment'))
      except Exception as e: flash(str(e),'error')
    return render_template('service_payment.html',banks=BANKS)

@app.route('/admin/payments')
@role_required('admin')
def payments():
    c=db(); rows=c.execute('SELECT * FROM service_payments ORDER BY id DESC').fetchall(); c.close(); return render_template('payments.html',rows=rows)

@app.route('/admin/payment/<int:pid>/<action>',methods=['POST'])
@role_required('admin')
def payment_action(pid,action):
    if action not in ('Approved','Rejected'): abort(400)
    c=db(); c.execute('UPDATE service_payments SET status=?,reviewed_by=? WHERE id=?',(action,session['full_name'],pid)); c.commit(); c.close(); audit('Service payment '+action,str(pid)); return redirect(url_for('payments'))

@app.route('/complaints',methods=['GET','POST'])
def complaints():
    if request.method=='POST':
      name=request.form.get('full_name','').strip(); grade=request.form.get('grade',''); recipient=request.form.get('recipient',''); msg=request.form.get('message','').strip()
      if name and grade in GRADES and recipient in ('Admin','Teacher') and msg:
        c=db(); c.execute('INSERT INTO complaints(full_name,grade,recipient,message,created_at) VALUES(?,?,?,?,?)',(name,grade,recipient,msg,now_iso())); c.commit(); c.close(); flash('Your message has been submitted.','success')
      else: flash('Please complete all fields.','error')
    c=db(); rows=c.execute('SELECT * FROM complaints ORDER BY id DESC').fetchall() if logged_in() and session['role']=='admin' else []; c.close()
    return render_template('complaints.html',rows=rows)

@app.route('/admin/complaint/<int:cid>/reply',methods=['POST'])
@role_required('admin')
def complaint_reply(cid):
    c=db(); c.execute('UPDATE complaints SET reply=?,status="Replied" WHERE id=?',(request.form.get('reply','').strip(),cid)); c.commit(); c.close(); return redirect(url_for('complaints'))

@app.route('/admin/settings',methods=['GET','POST'])
@role_required('admin')
def settings():
    c=db()
    if request.method=='POST':
      for key in ('old_open','new_open','old_deadline','new_deadline'):
        value=request.form.get(key,'').strip()
        if key.endswith('_deadline') and value:
          try:
            yy,mm,dd=[int(x) for x in value.split('-')]; ethiopian_to_gregorian(yy,mm,dd)
          except Exception:
            c.close(); flash('Enter a valid Ethiopian date in YYYY-MM-DD format.','error'); return redirect(url_for('settings'))
        c.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,request.form.get(key,'')))
      c.commit(); audit('Registration settings changed'); flash('Settings saved.','success')
    values={r['key']:r['value'] for r in c.execute('SELECT * FROM settings')}; c.close(); return render_template('settings.html',values=values, today_eth=today_ethiopian())

@app.route('/admin/users',methods=['GET','POST'])
@role_required('admin')
def users():
    c=db()
    if request.method=='POST':
      name=request.form.get('full_name','').strip(); username=request.form.get('username','').strip(); password=request.form.get('password',''); role=request.form.get('role','teacher')
      try:
        if not name or not username or len(password)<10 or role not in ('admin','teacher'): raise ValueError('Provide name, username, a password of at least 10 characters, and a valid role.')
        c.execute('INSERT INTO users(full_name,username,password,role) VALUES(?,?,?,?)',(name,username,generate_password_hash(password),role)); c.commit(); flash('Account created.','success')
      except Exception as e: flash(str(e),'error')
    rows=c.execute('SELECT id,full_name,username,role FROM users ORDER BY id').fetchall(); c.close(); return render_template('users.html',rows=rows)

@app.route('/account/password',methods=['GET','POST'])
@role_required('admin','teacher')
def change_password():
    if request.method=='POST':
      old=request.form.get('old_password',''); new=request.form.get('new_password',''); c=db(); u=c.execute('SELECT * FROM users WHERE id=?',(session['user_id'],)).fetchone()
      if not check_password_hash(u['password'],old) or len(new)<10: flash('Current password is incorrect or new password is shorter than 10 characters.','error')
      else: c.execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(new),session['user_id'])); c.commit(); flash('Password updated.','success')
      c.close()
    return render_template('password.html')

@app.route('/admin/export/students.csv')
@role_required('admin')
def export_students():
    c=db(); rows=c.execute('SELECT full_name,sex,age,grade,student_type,parent_phone,telecom,enrollment_date,registration_status,service_user FROM students ORDER BY full_name').fetchall(); c.close()
    out=io.StringIO(); w=csv.writer(out); w.writerow(['Full name','Sex','Age','Grade','Type','Parent phone','Telecom','Registration date','Status','School service']); w.writerows([tuple(r) for r in rows]); mem=io.BytesIO(('\ufeff'+out.getvalue()).encode('utf-8')); mem.seek(0)
    return send_file(mem,mimetype='text/csv',as_attachment=True,download_name='beata_students.csv')

@app.route('/admin/export/students.pdf')
@role_required('admin')
def export_students_pdf():
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
    except ImportError:
        flash('PDF library is missing. Run run_windows.bat again to install requirements.','error')
        return redirect(url_for('students'))
    c=db(); rows=c.execute('SELECT full_name,sex,age,grade,student_type,parent_phone,enrollment_date,registration_status,service_user FROM students ORDER BY grade,full_name').fetchall(); c.close()
    mem=io.BytesIO(); doc=SimpleDocTemplate(mem,pagesize=landscape(A4),rightMargin=24,leftMargin=24,topMargin=24,bottomMargin=24)
    styles=getSampleStyleSheet(); story=[Paragraph('Beata School — Student Register',styles['Title']),Spacer(1,12)]
    data=[['Full name','Sex','Age','Grade','Type','Parent phone','Registered','Status','Service']]
    data += [[r['full_name'],r['sex'],str(r['age']),r['grade'],r['student_type'],r['parent_phone'],r['enrollment_date'],r['registration_status'],r['service_user']] for r in rows]
    table=Table(data,repeatRows=1)
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#183153')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('GRID',(0,0),(-1,-1),.35,colors.HexColor('#d6deea')),('FONTSIZE',(0,0),(-1,-1),7),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f3f6fa')]),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
    story.append(table); doc.build(story); mem.seek(0)
    return send_file(mem,mimetype='application/pdf',as_attachment=True,download_name='beata_student_register.pdf')

@app.route('/uploads/<path:name>')
@role_required('admin','teacher')
def uploaded_file(name):
    from flask import send_from_directory
    return send_from_directory(UPLOAD,name,as_attachment=False)

@app.errorhandler(403)
def forbidden(e): return render_template('error.html',code=403,message='You do not have permission to access this page.'),403
@app.errorhandler(404)
def not_found(e): return render_template('error.html',code=404,message='The requested page was not found.'),404

init_db()
if __name__=='__main__': app.run(host='127.0.0.1',port=5000,debug=False)
