"""All business rules are server-side. Writes are serialized per branch."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from uuid import uuid4
from sqlalchemy import select, func
from .models import *

IST=ZoneInfo("Asia/Kolkata")
TERMINAL={"completed","cancelled","no_show"}
BOOKABLE={"booked","confirmed"}
ACTIVE={"called","in_service"}
ROLES={"super_admin":"Super administrator","branch_admin":"Branch administrator","receptionist":"Receptionist",
       "queue_operator":"Queue operator","doctor":"Doctor","analyst":"Reporting analyst","display_operator":"Display operator"}
ACCESS={
 "dashboard":set(ROLES), "book":{"super_admin","branch_admin","receptionist"},
 "appointments":{"super_admin","branch_admin","receptionist","queue_operator","doctor"},
 "patients":{"super_admin","branch_admin","receptionist"},
 "queue":{"super_admin","branch_admin","receptionist","queue_operator","doctor"},
 "display":{"super_admin","branch_admin","receptionist","queue_operator","display_operator"},
 "departments":{"super_admin","branch_admin"}, "doctors":{"super_admin","branch_admin"},
 "schedules":{"super_admin","branch_admin"}, "branches":{"super_admin"},
 "staff":{"super_admin","branch_admin"}, "audit":{"super_admin","branch_admin"},
 "reports":{"super_admin","branch_admin","analyst"},
 "checkin":{"super_admin","branch_admin","receptionist","queue_operator"},
 "control":{"super_admin","branch_admin","queue_operator","doctor"}
}
class RuleError(ValueError): pass

def today(): return datetime.now(IST).date()
def clock(): return datetime.now(IST).strftime("%H:%M")
def code(prefix): return f"{prefix}-{uuid4().hex[:12].upper()}"
def rows(db, model, branch, *conditions):
    return list(db.scalars(select(model).where(model.branch_id==branch,*conditions)))
def scoped(db,model,branch,ident):
    try: k=int(ident)
    except (ValueError,TypeError): raise RuleError("Select a valid record.")
    record=db.scalar(select(model).where(model.branch_id==branch,model.id==k))
    if not record: raise RuleError("That record is unavailable in this branch.")
    return record
def lock_branch(db, branch):
    # SQLite obtains a write lock before any POST reads; PostgreSQL row-locks the branch.
    if not db.scalar(select(Branch).where(Branch.id==branch,Branch.active.is_(True)).with_for_update()):
        raise RuleError("This branch is inactive.")
def audit(db, branch, user, action, ref=""):
    db.add(Audit(branch_id=branch,actor=user.username,action=action,reference=ref))
def require(condition,msg):
    if not condition: raise RuleError(msg)
def date_input(value):
    try: return date.fromisoformat(value)
    except (ValueError,TypeError): raise RuleError("Enter a valid date.")
def time_input(value):
    try:
        t=datetime.strptime(value,"%H:%M")
        require(t.strftime("%H:%M")==value,"Enter time as HH:MM.")
        return value
    except (ValueError,TypeError): raise RuleError("Enter a valid time.")
def addmins(value, delta):
    h,m=map(int,value.split(":")); n=h*60+m+delta
    return f"{n//60:02d}:{n%60:02d}"
def available(db,branch,doctor,day,exclude=None):
    if not doctor.active or day<today() or rows(db,Leave,branch,Leave.doctor_id==doctor.id,Leave.day==day):
        return []
    schedules=rows(db,Schedule,branch,Schedule.doctor_id==doctor.id,Schedule.weekday==day.isoweekday())
    booked=rows(db,Appointment,branch,Appointment.doctor_id==doctor.id,Appointment.day==day,Appointment.source=="scheduled",Appointment.status.notin_(("cancelled","no_show")))
    out=[]
    for s in sorted(schedules,key=lambda x:x.start):
        start=s.start
        while addmins(start,s.slot)<=s.end:
            end=addmins(start,s.slot)
            if (day!=today() or start>clock()) and not any(a.id!=exclude and start<a.end and end>a.start for a in booked):
                out.append((start,end))
            start=end
    return out
def patient_by_mrn(db,branch,mrn):
    p=db.scalar(select(Patient).where(Patient.branch_id==branch,Patient.mrn==mrn.strip().upper()))
    require(p is not None,"Patient MRN was not found in this branch.")
    return p
def check_overlap(db,branch,patient,day,start,end,exclude=None):
    booked=rows(db,Appointment,branch,Appointment.patient_id==patient.id,Appointment.day==day,Appointment.source=="scheduled",Appointment.status.notin_(("cancelled","no_show")))
    require(not any(a.id!=exclude and start<a.end and end>a.start for a in booked),"This patient already has an overlapping appointment.")
def issue_token(db,branch,appointment):
    require(appointment.day==today() and appointment.status in BOOKABLE,"Only today's booked or confirmed visits can check in.")
    require(not db.scalar(select(Queue).where(Queue.appointment_id==appointment.id)),"This visit already has a token.")
    active=db.scalar(select(Queue.id).join(Appointment,Appointment.id==Queue.appointment_id).where(Queue.branch_id==branch,Appointment.patient_id==appointment.patient_id,Queue.status.notin_(TERMINAL)).limit(1))
    require(not active,"Patient already has an unfinished queue token.")
    n=(db.scalar(select(func.max(Queue.number)).where(Queue.branch_id==branch,Queue.department_id==appointment.department_id,Queue.day==today())) or 0)+1
    dept=db.get(Department,appointment.department_id)
    q=Queue(branch_id=branch,department_id=dept.id,doctor_id=appointment.doctor_id,appointment_id=appointment.id,day=today(),number=n,token=f"{dept.code}-{n:03d}",status="waiting")
    db.add(q); appointment.status="checked_in"; db.flush()
    return q
def book(db,branch,user,f,existing=None):
    lock_branch(db,branch)
    doctor=scoped(db,Doctor,branch,existing.doctor_id if existing else f.get("doctor"))
    patient=scoped(db,Patient,branch,existing.patient_id) if existing else patient_by_mrn(db,branch,f.get("mrn",""))
    require(doctor.active,"Doctor is inactive.")
    mode="scheduled" if existing else f.get("mode","scheduled")
    visit=f.get("visit","new")
    require(visit in {"new","follow_up"},"Invalid visit type.")
    if mode=="walk_in":
        day=today()
        require(rows(db,Schedule,branch,Schedule.doctor_id==doctor.id,Schedule.weekday==day.isoweekday()) and not rows(db,Leave,branch,Leave.doctor_id==doctor.id,Leave.day==day),"Doctor has no available roster today.")
        require(not rows(db,Appointment,branch,Appointment.patient_id==patient.id,Appointment.doctor_id==doctor.id,Appointment.day==day,Appointment.status.notin_(TERMINAL)),"Patient already has an open visit for this doctor.")
        a=Appointment(branch_id=branch,doctor_id=doctor.id,department_id=doctor.department_id,patient_id=patient.id,reference=code("APT"),day=day,start=clock(),end=clock(),source="walk_in",visit=visit,status="booked")
        db.add(a);db.flush();q=issue_token(db,branch,a);audit(db,branch,user,"Walk-in checked in",a.reference)
        return a,q
    require(mode=="scheduled","Invalid booking mode.")
    day=date_input(f.get("day")); start=time_input(f.get("start")); require(day<=today()+timedelta(days=365),"Bookings are limited to the next 365 days.")
    if existing: require(existing.status in BOOKABLE,"Only pending bookings can be rescheduled.")
    slot=next((s for s in available(db,branch,doctor,day,existing.id if existing else None) if s[0]==start),None)
    require(slot is not None,"Time slot is unavailable. Select another slot.")
    check_overlap(db,branch,patient,day,start,slot[1],existing.id if existing else None)
    if existing:
        a=existing;a.day=day;a.start=start;a.end=slot[1];a.visit=visit;a.status="booked"
    else:
        a=Appointment(branch_id=branch,doctor_id=doctor.id,department_id=doctor.department_id,patient_id=patient.id,reference=code("APT"),day=day,start=start,end=slot[1],source="scheduled",visit=visit,status="booked")
        db.add(a)
    audit(db,branch,user,"Appointment rescheduled" if existing else "Appointment booked",a.reference)
    return a,None

def queue_next(db,branch,user,doctor_id):
    lock_branch(db,branch); d=scoped(db,Doctor,branch,doctor_id)
    require(user.role!="doctor" or user.doctor_id==d.id,"Doctor queue is outside your access.")
    require(not rows(db,Queue,branch,Queue.doctor_id==d.id,Queue.status.in_(ACTIVE)),"Finish or hold the active consultation first.")
    q=db.scalar(select(Queue).where(Queue.branch_id==branch,Queue.doctor_id==d.id,Queue.day==today(),Queue.status=="waiting").order_by(Queue.issued,Queue.id).limit(1))
    require(q is not None,"No waiting tokens for this doctor today.")
    q.status="called"; q.called=q.called or now();db.get(Appointment,q.appointment_id).status="called"
    audit(db,branch,user,"Token called",q.token)
    return q
def queue_transition(db,branch,user,ident,action):
    lock_branch(db,branch);q=scoped(db,Queue,branch,ident)
    require(user.role!="doctor" or user.doctor_id==q.doctor_id,"Token outside your access.")
    mapping={"start":({"called"},"in_service","in_consultation"),"complete":({"in_service"},"completed","completed"),"hold":({"waiting","called"},"hold","checked_in"),"resume":({"hold"},"waiting","checked_in"),"no_show":({"waiting","called","hold"},"no_show","no_show"),"cancel":({"waiting","hold"},"cancelled","cancelled")}
    require(action in mapping,"Invalid queue action."); allowed,target,ap=mapping[action]
    require(q.status in allowed,"That queue transition is not allowed.")
    q.status=target
    if target=="in_service":q.started=q.started or now()
    if target in TERMINAL:q.completed=now()
    db.get(Appointment,q.appointment_id).status=ap
    audit(db,branch,user,f"Token {target.replace('_',' ')}",q.token)
    return q
def minutes(a,b):
    return max(0,round((b-a).total_seconds()/60,1)) if a and b else None
