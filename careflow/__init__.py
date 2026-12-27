"""CareFlow Flask application; configuration is entirely environment-based."""
import os, secrets, hashlib, csv, io, re
from functools import wraps
from datetime import timedelta
from pathlib import Path
from sqlalchemy import create_engine, select, text, event, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from flask import Flask, g, session, request, render_template, redirect, url_for, flash, abort, jsonify, Response
from werkzeug.security import generate_password_hash, check_password_hash
from .models import *
from .services import *

NAV=[("Operations",[("dashboard","Overview"),("book_visit","Book appointment"),("appointments","Appointments"),("patients","Patients / MRN"),("queue","Live queue"),("display","Display board")]),("Hospital configuration",[("departments","Departments & rooms"),("doctors","Doctors"),("schedules","Doctor schedules"),("branches","Hospital branches")]),("Administration",[("reports","Reports"),("staff","Staff & access"),("audit_view","Audit trail")])]
PERMS={"book_visit":"book","audit_view":"audit"}
DUMMY_HASH=generate_password_hash("not a valid account password")
def allowed(permission): return bool(g.get("user") and g.user.role in ACCESS.get(permission,set()))
def page(permission):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*a,**kw):
            if not g.get("user"): return redirect(url_for("login"))
            if not allowed(permission): abort(403)
            return fn(*a,**kw)
        return wrapper
    return decorator
def as_bool(v):return str(v).lower() in {"1","true","yes"}
def val(f,name,maxlen=100,required=True):
    v=f.get(name,"").strip()
    require(not required or bool(v),f"{name.replace('_',' ').title()} is required.")
    require(len(v)<=maxlen,f"{name.replace('_',' ').title()} is too long.")
    return v
def short_code(f,name="code",maxlen=20):
    v=val(f,name,maxlen).upper();require(re.fullmatch(r"[A-Z0-9_-]+",v) is not None,"Code must contain only letters, digits, underscores or hyphens.");return v
def password_ok(p):
    require(12<=len(p)<=128 and any(c.isalpha() for c in p) and any(c.isdigit() for c in p),"Password must be 12–128 characters with a letter and a number.")
def user_filter(model):
    return [model.doctor_id==g.user.doctor_id] if g.user.role=="doctor" else []
def scope_rows(model,*conditions): return rows(g.db,model,g.branch.id,*conditions)
def scoped_get(model,ident): return scoped(g.db,model,g.branch.id,ident)
def page_data():
    return {"doctors":{x.id:x for x in scope_rows(Doctor)},"departments":{x.id:x for x in scope_rows(Department)},"rooms":{x.id:x for x in scope_rows(Room)}}
def commit_message(message):
    g.db.commit();flash(message,"success")
def do_write(handler,endpoint,**kwargs):
    try: message=handler();commit_message(message)
    except RuleError as e: g.db.rollback();flash(str(e),"danger")
    except IntegrityError: g.db.rollback();flash("A duplicate record or linked record prevented that change.","danger")
    return redirect(url_for(endpoint,**kwargs))
def user_branch():
    if g.user.role=="super_admin":
        return g.db.scalar(select(Branch).where(Branch.active.is_(True),Branch.id==session.get("branch"))) or g.db.scalar(select(Branch).where(Branch.active.is_(True)).order_by(Branch.id).limit(1))
    return g.db.scalar(select(Branch).where(Branch.active.is_(True),Branch.id==g.user.branch_id))
def create_app(config=None, instance_path=None):
    app = Flask(
        __name__,
        instance_relative_config=True,
        instance_path=instance_path
    )
    Path(app.instance_path).mkdir(parents=True,exist_ok=True)
    hosted=as_bool(os.environ.get("CARE_FLOW_HOSTED","0"))
    app.config.update(SECRET_KEY=os.getenv("SECRET_KEY"), DATABASE_URL=os.getenv("DATABASE_URL"),HOSTED=hosted,
        ADMIN_USERNAME=os.getenv("ADMIN_USERNAME","admin"),ADMIN_PASSWORD=os.getenv("ADMIN_PASSWORD",""),DEMO_SEED=as_bool(os.getenv("DEMO_SEED","1")),
        SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Lax",SESSION_COOKIE_SECURE=hosted,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),MAX_CONTENT_LENGTH=256*1024)
    if config: app.config.update(config)
    if not app.config["SECRET_KEY"]:
        if app.config["HOSTED"]: raise RuntimeError("Set SECRET_KEY on the host.")
        secret_path=Path(app.instance_path)/"local-secret"
        if not secret_path.exists(): secret_path.write_text(secrets.token_hex(32),encoding="utf-8")
        app.config["SECRET_KEY"]=secret_path.read_text().strip()
    dburl=app.config["DATABASE_URL"]
    if not dburl:
        if app.config["HOSTED"]: raise RuntimeError("Hosted mode requires DATABASE_URL.")
        dburl="sqlite:///"+str(Path(app.instance_path)/"careflow.sqlite3")
    if dburl.startswith("postgres://"): dburl="postgresql+psycopg://"+dburl[len("postgres://"):]
    elif dburl.startswith("postgresql://"):dburl="postgresql+psycopg://"+dburl[len("postgresql://"):]
    engine=create_engine(dburl,pool_pre_ping=True,**({"connect_args":{"timeout":15}} if dburl.startswith("sqlite:") else {"pool_size":3,"max_overflow":3,"pool_recycle":300}))
    if engine.dialect.name=="sqlite":
        @event.listens_for(engine,"connect")
        def sqlite_pragmas(conn,_):
            conn.execute("PRAGMA foreign_keys=ON");conn.execute("PRAGMA busy_timeout=15000")
    app.extensions["careflow_engine"]=engine
    @app.cli.command("init-db")
    def init_db_cmd():
        from .seed import initialize
        initialize(app,engine);print("CareFlow database initialized.")
    @app.before_request
    def open_session():
        g.db=Session(engine)
        # Serialize local SQLite writes before authorization queries; PostgreSQL uses row locks.
        if request.method=="POST" and engine.dialect.name=="sqlite":
            g.db.execute(text("BEGIN IMMEDIATE"))
        g.user=None;g.branch=None
        if "uid" in session:
            u=g.db.get(User,session["uid"])
            if u and u.active and u.version==session.get("version"):
                g.user=u;g.branch=user_branch()
            if not g.user or not g.branch:
                session.clear();g.user=None;g.branch=None
        if request.method=="POST":
            expected=session.get("csrf",""); supplied=request.form.get("csrf","")
            if not expected or not secrets.compare_digest(expected,supplied): abort(400,"Invalid or expired form token.")
    @app.teardown_request
    def cleanup(_):
        if "db" in g:g.db.close()
    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"]="nosniff";resp.headers["X-Frame-Options"]="DENY"
        resp.headers["Referrer-Policy"]="same-origin"
        if request.endpoint!="static":resp.headers["Cache-Control"]="no-store"
        return resp
    @app.context_processor
    def common():
        if "csrf" not in session:session["csrf"]=secrets.token_hex(24)
        branches_list=list(g.db.scalars(select(Branch).where(Branch.active.is_(True)).order_by(Branch.name))) if g.user and g.user.role=="super_admin" else []
        return dict(csrf=session["csrf"],user=g.user,branch=g.branch,branch_options=branches_list,nav=NAV,roles=ROLES,can=allowed,permission_for=lambda x:PERMS.get(x,x),today=today(),clock=clock(),demo=app.config["DEMO_SEED"])
    @app.template_filter("status")
    def status_string(v): return str(v).replace("_"," ").title()
    @app.template_filter("localtime")
    def localtime(t): return t.replace(tzinfo=timezone.utc).astimezone(IST).strftime("%d %b %Y, %I:%M %p") if t else "—"

    @app.route("/health")
    def health():
        try:g.db.execute(text("SELECT 1"));return jsonify(status="ok")
        except SQLAlchemyError:return jsonify(status="unavailable"),503
    @app.route("/login",methods=["GET","POST"])
    def login():
        if g.user:return redirect(url_for("dashboard"))
        if request.method=="POST":
            username=request.form.get("username","").strip().lower()[:50]
            password=request.form.get("password","")
            if len(password)>128:flash("Invalid username or password.","danger");return redirect(url_for("login"))
            key=hashlib.sha256(username.encode()).hexdigest()
            attempt=g.db.get(LoginAttempt,key,with_for_update=True)
            cutoff=now()-timedelta(minutes=15)
            if attempt and attempt.failures>=8 and attempt.last>cutoff:
                flash("Too many sign-in attempts. Try again after 15 minutes.","danger");return redirect(url_for("login"))
            u=g.db.scalar(select(User).where(User.username==username))
            valid=check_password_hash(u.password_hash if u else DUMMY_HASH,password)
            if not u or not u.active or not valid:
                if attempt:attempt.failures=1 if attempt.last<cutoff else attempt.failures+1;attempt.last=now()
                else:g.db.add(LoginAttempt(key=key,failures=1,last=now()))
                try:g.db.commit()
                except IntegrityError:g.db.rollback()
                flash("Invalid username or password.","danger");return redirect(url_for("login"))
            if attempt:g.db.delete(attempt)
            g.db.commit();session.clear();session["uid"]=u.id;session["version"]=u.version;session.permanent=True
            return redirect(url_for("dashboard"))
        return render_template("login.html")
    @app.post("/logout")
    def logout():
        session.clear();return redirect(url_for("login"))
    @app.post("/switch-branch")
    @page("branches")
    def switch_branch():
        try:
            b=g.db.get(Branch,int(request.form.get("branch","0")));require(b and b.active,"Invalid hospital branch.")
            session["branch"]=b.id
        except (RuleError,ValueError):flash("Invalid branch.","danger")
        return redirect(url_for("dashboard"))
    @app.route("/password",methods=["GET","POST"])
    @page("dashboard")
    def password():
        if request.method=="POST":
            def run():
                require(check_password_hash(g.user.password_hash,request.form.get("current","")[:129]),"Current password is incorrect.")
                p=request.form.get("password","");password_ok(p)
                g.user.password_hash=generate_password_hash(p);g.user.version+=1;session["version"]=g.user.version
                audit(g.db,g.branch.id,g.user,"Password changed");return "Password updated."
            return do_write(run,"password")
        return render_template("password.html")

    @app.get("/")
    @page("dashboard")
    def dashboard():
        branch=g.branch.id
        a=scope_rows(Appointment,Appointment.day==today(),*user_filter(Appointment));q=scope_rows(Queue,Queue.day==today(),*user_filter(Queue))
        waiting=sum(x.status=="waiting" for x in q);active=sum(x.status in ACTIVE for x in q);complete=sum(x.status=="completed" for x in a)
        waits=[minutes(x.issued,x.called) for x in q if x.called]
        dept=[(d.name,sum(x.department_id==d.id for x in a),sum(x.department_id==d.id and x.status=="completed" for x in a)) for d in scope_rows(Department)]
        details=page_data(); details["patients"]={p.id:p for p in scope_rows(Patient)} if allowed("appointments") else {}
        return render_template("dashboard.html",appointments=sorted(a,key=lambda x:x.start)[:8],metrics=[("Appointments today",len(a),"Scheduled and walk-in visits"),("Pending bookings",sum(x.status in BOOKABLE for x in a),"Awaiting check-in"),("Completed visits",complete,"Recorded consultations"),("Avg. first-call wait",f"{sum(waits)/len(waits):.1f} min" if waits else "—","From issue to initial call")],waiting=waiting,active=active,dept=dept,**details)
    @app.route("/patients",methods=["GET","POST"])
    @page("patients")
    def patients():
        if request.method=="POST":
            def run():
                lock_branch(g.db,g.branch.id);f=request.form
                ident=f.get("id"); p=scoped_get(Patient,ident) if ident else Patient(branch_id=g.branch.id,mrn=code("MRN"))
                p.name=val(f,"name",120);p.city=val(f,"city",80,False);p.phone=val(f,"phone",30,False)
                p.gender=val(f,"gender",15);require(p.gender in {"female","male","other","unspecified"},"Invalid gender.")
                p.dob=date_input(f.get("dob")) if f.get("dob") else None;require(not p.dob or p.dob<=today(),"Birth date cannot be in the future.")
                if not ident:g.db.add(p)
                audit(g.db,g.branch.id,g.user,"Patient updated" if ident else "Patient registered",p.mrn)
                return f"Patient saved · {p.mrn}"
            return do_write(run,"patients")
        q=request.args.get("q","").strip().lower();ps=scope_rows(Patient)
        if q:ps=[x for x in ps if q in (x.name+" "+x.mrn+" "+x.phone).lower()]
        edit=scoped_get(Patient,request.args["edit"]) if request.args.get("edit") else None
        return render_template("patients.html",patients=sorted(ps,key=lambda x:x.name)[:200],edit=edit,q=q)
    @app.route("/book",methods=["GET","POST"])
    @app.route("/book/<int:ident>",methods=["GET","POST"])
    @page("book")
    def book_visit(ident=None):
        existing=scoped_get(Appointment,ident) if ident else None
        if request.method=="POST":
            try:
                # Lock before re-reading an appointment to serialize reschedules.
                lock_branch(g.db,g.branch.id)
                if existing:g.db.refresh(existing)
                a,q=book(g.db,g.branch.id,g.user,request.form,existing)
                commit_message(f"Walk-in checked in · {q.token}" if q else "Appointment saved.")
                return redirect(url_for("queue" if q else "appointments",**({} if q else {"day":a.day.isoformat()})))
            except RuleError as e:g.db.rollback();flash(str(e),"danger")
            except IntegrityError:g.db.rollback();flash("Booking conflicts with an existing record.","danger")
            return redirect(url_for("book_visit",**({"ident":ident} if ident else {})))
        require(not existing or existing.status in BOOKABLE,"This visit cannot be rescheduled.")
        return render_template("book.html",doctors=[d for d in scope_rows(Doctor) if d.active],patients=sorted(scope_rows(Patient),key=lambda x:x.name)[:200],existing=existing,preset=g.db.get(Patient,existing.patient_id) if existing else None)
    @app.get("/api/slots")
    @page("book")
    def slots():
        try:
            d=scoped_get(Doctor,request.args.get("doctor")); day=date_input(request.args.get("day"))
            exclude=None
            if request.args.get("exclude"): 
                a=scoped_get(Appointment,request.args["exclude"]);require(a.doctor_id==d.id and a.status in BOOKABLE,"Invalid reschedule.");exclude=a.id
            require(day<=today()+timedelta(days=365),"Date out of range.")
            return jsonify(slots=[{"start":s,"end":e} for s,e in available(g.db,g.branch.id,d,day,exclude)])
        except RuleError as e:return jsonify(error=str(e)),400
    @app.route("/appointments",methods=["GET","POST"])
    @page("appointments")
    def appointments():
        if request.method=="POST":
            action=request.form.get("action")
            def run():
                lock_branch(g.db,g.branch.id);a=scoped_get(Appointment,request.form.get("id"))
                if action=="checkin":
                    require(allowed("checkin"),"Your role cannot check patients in.");q=issue_token(g.db,g.branch.id,a);message=f"Checked in · {q.token}"
                elif action in {"confirm","cancel","no_show"}:
                    require(allowed("book"),"Your role cannot change bookings.")
                    require(a.status in BOOKABLE,"This appointment has already entered the queue.")
                    require(action!="no_show" or a.day<=today(),"Future appointments cannot be marked no-show.")
                    a.status={"confirm":"confirmed","cancel":"cancelled","no_show":"no_show"}[action];message=f"Appointment {a.status.replace('_',' ')}."
                else:raise RuleError("Unknown appointment action.")
                audit(g.db,g.branch.id,g.user,message,a.reference);return message
            return do_write(run,"appointments",day=request.form.get("day",today().isoformat()))
        day=request.args.get("day",today().isoformat());state=request.args.get("status","");q=request.args.get("q","").lower().strip()
        cond=user_filter(Appointment)
        if day:cond.append(Appointment.day==date_input(day))
        if state:cond.append(Appointment.status==state)
        data=page_data();data["patients"]={p.id:p for p in scope_rows(Patient)}
        records=scope_rows(Appointment,*cond)
        if q:records=[a for a in records if q in (a.reference+" "+data["patients"][a.patient_id].name+" "+data["patients"][a.patient_id].mrn).lower()]
        return render_template("appointments.html",appointments=sorted(records,key=lambda a:(a.day,a.start))[:300],tokens={x.appointment_id:x for x in scope_rows(Queue,*user_filter(Queue))},day=day,state=state,q=q,**data)
    @app.route("/queue",methods=["GET","POST"])
    @page("queue")
    def queue():
        if request.method=="POST":
            if not allowed("control"):abort(403)
            def run():
                action=request.form.get("action")
                q=queue_next(g.db,g.branch.id,g.user,request.form.get("doctor")) if action=="next" else queue_transition(g.db,g.branch.id,g.user,request.form.get("id"),action)
                return f"{q.token} · {q.status.replace('_',' ').title()}"
            return do_write(run,"queue")
        day=request.args.get("day",today().isoformat());cond=user_filter(Queue);doctor=request.args.get("doctor","")
        if day:cond.append(Queue.day==date_input(day))
        else:cond.append(Queue.status.notin_(TERMINAL))
        if doctor:cond.append(Queue.doctor_id==scoped_get(Doctor,doctor).id)
        data=page_data(); ap={a.id:a for a in scope_rows(Appointment,*user_filter(Appointment))}
        ps={p.id:p for p in scope_rows(Patient)}
        q=sorted(scope_rows(Queue,*cond),key=lambda x:(x.day,x.issued,x.id))
        docs=[d for d in data["doctors"].values() if g.user.role!="doctor" or g.user.doctor_id==d.id]
        allq=scope_rows(Queue,*user_filter(Queue))
        lanes=[(d,next((x for x in allq if x.doctor_id==d.id and x.status in ACTIVE),None),sum(x.doctor_id==d.id and x.day==today() and x.status=="waiting" for x in allq)) for d in docs]
        return render_template("queue.html",tokens=q[:300],appointments=ap,patients=ps,lanes=lanes,day=day,doctor=doctor,doctor_list=docs,**data)
    @app.get("/ticket/<int:ident>")
    @page("queue")
    def ticket(ident):
        q=scoped_get(Queue,ident);require(g.user.role!="doctor" or q.doctor_id==g.user.doctor_id,"Token outside your access.")
        return render_template("ticket.html",q=q,doc=g.db.get(Doctor,q.doctor_id),dept=g.db.get(Department,q.department_id))
    @app.get("/display")
    @page("display")
    def display():
        q=scope_rows(Queue,Queue.day==today(),Queue.status.in_({"called","in_service","waiting"}));data=page_data()
        return render_template("display.html",current=sorted([x for x in q if x.status in ACTIVE],key=lambda x:x.token),waiting=sorted([x for x in q if x.status=="waiting"],key=lambda x:x.issued)[:20],**data)
    @app.route("/departments",methods=["GET","POST"])
    @page("departments")
    def departments():
        if request.method=="POST":
            def run():
                lock_branch(g.db,g.branch.id);f=request.form;kind=f.get("kind");branch=g.branch.id
                if kind=="department":r=Department(branch_id=branch,code=short_code(f,maxlen=12),name=val(f,"name",100))
                elif kind=="room":
                    d=scoped_get(Department,f.get("department"));r=Room(branch_id=branch,department_id=d.id,code=short_code(f,maxlen=24),name=val(f,"name",100))
                else:raise RuleError("Unknown record type.")
                g.db.add(r);audit(g.db,branch,g.user,f"{kind.title()} added",r.code);return "Record added."
            return do_write(run,"departments")
        return render_template("departments.html",**page_data())
    @app.route("/doctors",methods=["GET","POST"])
    @page("doctors")
    def doctors():
        if request.method=="POST":
            def run():
                lock_branch(g.db,g.branch.id);f=request.form;branch=g.branch.id
                if f.get("action")=="toggle":
                    d=scoped_get(Doctor,f.get("id"))
                    if d.active:
                        require(not scope_rows(Appointment,Appointment.doctor_id==d.id,Appointment.status.notin_(TERMINAL)),"Close or reschedule all unfinished appointments before disabling a doctor.")
                    d.active=not d.active
                else:
                    dept=scoped_get(Department,f.get("department"));room=scoped_get(Room,f.get("room")) if f.get("room") else None
                    require(not room or room.department_id==dept.id,"Room must belong to the selected department.")
                    d=Doctor(branch_id=branch,department_id=dept.id,room_id=room.id if room else None,code=short_code(f),name=val(f,"name",100),specialty=val(f,"specialty",100))
                    g.db.add(d)
                audit(g.db,branch,g.user,"Doctor roster updated",d.code);return "Doctor saved."
            return do_write(run,"doctors")
        return render_template("doctors.html",**page_data())
    @app.route("/schedules",methods=["GET","POST"])
    @page("schedules")
    def schedules():
        if request.method=="POST":
            def run():
                lock_branch(g.db,g.branch.id);f=request.form;branch=g.branch.id;kind=f.get("kind")
                if kind=="remove_leave":
                    leave=scoped_get(Leave,f.get("id"));g.db.delete(leave);audit(g.db,branch,g.user,"Doctor leave removed",str(leave.id));return "Leave removed."
                d=scoped_get(Doctor,f.get("doctor"))
                if kind=="schedule":
                    try: wd=int(f.get("weekday","0"));slot=int(f.get("slot","0"))
                    except ValueError:raise RuleError("Invalid weekday or slot length.")
                    start=time_input(f.get("start"));end=time_input(f.get("end"));require(1<=wd<=7 and 5<=slot<=120 and addmins(start,slot)<=end,"Invalid roster interval.")
                    require(not any(start<s.end and end>s.start for s in scope_rows(Schedule,Schedule.doctor_id==d.id,Schedule.weekday==wd)),"This roster overlaps another interval.")
                    g.db.add(Schedule(branch_id=branch,doctor_id=d.id,weekday=wd,start=start,end=end,slot=slot))
                elif kind=="leave":
                    day=date_input(f.get("day"));require(day>=today(),"Leave date cannot be in the past.")
                    require(not scope_rows(Appointment,Appointment.doctor_id==d.id,Appointment.day==day,Appointment.status.notin_(TERMINAL)),"Move or close open appointments before adding leave.")
                    g.db.add(Leave(branch_id=branch,doctor_id=d.id,day=day,reason=val(f,"reason",150)))
                else:raise RuleError("Unknown schedule action.")
                audit(g.db,branch,g.user,f"Doctor {kind} added",d.code);return "Roster updated."
            return do_write(run,"schedules")
        return render_template("schedules.html",schedules=sorted(scope_rows(Schedule),key=lambda s:(s.doctor_id,s.weekday,s.start)),leaves=sorted(scope_rows(Leave),key=lambda s:s.day),weekdays=["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"],**page_data())
    @app.route("/branches",methods=["GET","POST"])
    @page("branches")
    def branches():
        if request.method=="POST":
            def run():
                lock_branch(g.db,g.branch.id);f=request.form
                b=Branch(name=val(f,"name",120),code=short_code(f,maxlen=12),city=val(f,"city",80))
                g.db.add(b);audit(g.db,g.branch.id,g.user,"Hospital branch created",b.code);return "Branch created."
            return do_write(run,"branches")
        return render_template("branches.html",branches=list(g.db.scalars(select(Branch).order_by(Branch.name))))
    @app.route("/staff",methods=["GET","POST"])
    @page("staff")
    def staff():
        if request.method=="POST":
            def run():
                lock_branch(g.db,g.branch.id);f=request.form;branch=g.branch.id;action=f.get("action","create")
                if action=="create":
                    role=val(f,"role",30);require(role in ROLES and role!="super_admin","Cannot create that role.")
                    if g.user.role=="branch_admin":require(role!="branch_admin","Only super administrators can create branch administrators.")
                    username=val(f,"username",50).lower();require(re.fullmatch(r"[a-z0-9_.-]+",username) is not None,"Invalid username.")
                    p=f.get("password","");password_ok(p);doc=scoped_get(Doctor,f.get("doctor")) if role=="doctor" else None
                    u=User(branch_id=branch,doctor_id=doc.id if doc else None,username=username,name=val(f,"name",100),password_hash=generate_password_hash(p),role=role)
                    g.db.add(u)
                else:
                    u=scoped_get(User,f.get("id"));require(u.id!=g.user.id and u.role!="super_admin","Cannot modify this account.")
                    if g.user.role=="branch_admin":require(u.role!="branch_admin","Cannot modify another branch administrator.")
                    if action=="toggle":u.active=not u.active
                    elif action=="reset":
                        p=f.get("password","");password_ok(p);u.password_hash=generate_password_hash(p)
                    else:raise RuleError("Invalid staff action.")
                    u.version+=1
                audit(g.db,branch,g.user,"Staff account "+action,u.username);return "Staff account saved."
            return do_write(run,"staff")
        return render_template("staff.html",staff=scope_rows(User),roles_allowed={k:v for k,v in ROLES.items() if k!="super_admin" and (g.user.role=="super_admin" or k!="branch_admin")},**page_data())
    def report_data():
        start=date_input(request.args.get("start",(today()-timedelta(days=6)).isoformat()));end=date_input(request.args.get("end",today().isoformat()))
        require(start<=end and (end-start).days<=366,"Report range must be ordered and no longer than 366 days.")
        appointments=scope_rows(Appointment,Appointment.day>=start,Appointment.day<=end)
        q=scope_rows(Queue,Queue.day>=start,Queue.day<=end)
        results=[]
        for d in scope_rows(Department):
            a=[x for x in appointments if x.department_id==d.id];tokens=[x for x in q if x.department_id==d.id]
            waits=[minutes(x.issued,x.called) for x in tokens if x.called];durations=[minutes(x.started,x.completed) for x in tokens if x.status=="completed" and x.started and x.completed]
            results.append(dict(department=d.name,total=len(a),complete=sum(x.status=="completed" for x in a),cancelled=sum(x.status in {"cancelled","no_show"} for x in a),avg_wait=round(sum(waits)/len(waits),1) if waits else None,avg_consult=round(sum(durations)/len(durations),1) if durations else None))
        return start,end,results
    @app.get("/reports")
    @page("reports")
    def reports():
        start,end,results=report_data();return render_template("reports.html",start=start,end=end,results=results)
    @app.get("/reports.csv")
    @page("reports")
    def report_csv():
        start,end,results=report_data();out=io.StringIO();w=csv.writer(out)
        w.writerow(["Department","Appointments","Completed","Cancelled/no-show","Mean wait (minutes)","Mean consultation (minutes)"])
        for r in results:
            n=r["department"];n="'"+n if n.startswith(("=","+","-","@","\t","\r")) else n
            w.writerow([n,r["total"],r["complete"],r["cancelled"],r["avg_wait"],r["avg_consult"]])
        return Response(out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":f'attachment; filename="careflow-{start}-{end}.csv"'})
    @app.get("/audit")
    @page("audit")
    def audit_view():
        events=list(g.db.scalars(select(Audit).where(Audit.branch_id==g.branch.id).order_by(Audit.created.desc(),Audit.id.desc()).limit(200)))
        return render_template("audit.html",events=events)
    @app.errorhandler(RuleError)
    def validation_error(e):return render_template("error.html",message=str(e),code=400),400
    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def friendly_error(e):return render_template("error.html",message=e.description,code=e.code),e.code
    return app
