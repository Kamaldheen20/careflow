"""Idempotent first-install schema and fictional demonstration records."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash
from .models import *
from .services import today, code, addmins, ROLES

def initialize(app,engine):
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        if db.scalar(select(User.id).limit(1)):
            return
        pw=app.config["ADMIN_PASSWORD"];u=app.config["ADMIN_USERNAME"].strip().lower()
        if not 12<=len(pw)<=128 or not any(x.isalpha() for x in pw) or not any(x.isdigit() for x in pw):
            raise RuntimeError("For first installation, set ADMIN_PASSWORD to 12–128 characters including a letter and number.")
        if not u or len(u)>50:raise RuntimeError("Set a valid ADMIN_USERNAME.")
        b=Branch(code="MAIN",name="CareFlow Medical Centre",city="Chennai");db.add(b);db.flush()
        db.add(User(username=u,name="CareFlow administrator",role="super_admin",password_hash=generate_password_hash(pw)))
        if app.config["DEMO_SEED"]:
            b2=Branch(code="WEST",name="CareFlow West Hospital",city="Coimbatore");db.add(b2);db.flush()
            for branch,departments in [(b,[("GEN","General Medicine","Dr. Aditi Rao"),("CARD","Cardiology","Dr. Arjun Menon"),("ORTHO","Orthopaedics","Dr. Vivek Iyer"),("DERM","Dermatology","Dr. Meera Shah"),("ENT","ENT","Dr. Nisha Varma")]),(b2,[("GEN","General Medicine","Dr. Kavya Kumar"),("PAED","Paediatrics","Dr. Anand")])]:
                docs=[]
                for idx,(dep,name,doctor) in enumerate(departments,1):
                    d=Department(branch_id=branch.id,code=dep,name=name);db.add(d);db.flush()
                    r=Room(branch_id=branch.id,department_id=d.id,code=f"OPD-{idx:02}",name=name+" consultation");db.add(r);db.flush()
                    doc=Doctor(branch_id=branch.id,department_id=d.id,room_id=r.id,code=f"D-{idx:03}",name=doctor,specialty=name);db.add(doc);db.flush();docs.append(doc)
                    for wd in range(1,8):db.add(Schedule(branch_id=branch.id,doctor_id=doc.id,weekday=wd,start="09:00",end="17:00",slot=15))
                for i in range(1,7):
                    p=Patient(branch_id=branch.id,name=f"Fictional Patient {chr(64+i)}",mrn=f"MRN-{branch.code}-{i:03}",city=branch.city,gender="unspecified")
                    db.add(p);db.flush();doc=docs[(i-1)%len(docs)]
                    status=["booked","confirmed","checked_in","called","completed","booked"][i-1];day=today() if i<6 else today()+timedelta(days=1)
                    start=f"{9+i:02}:00"
                    a=Appointment(branch_id=branch.id,department_id=doc.department_id,doctor_id=doc.id,patient_id=p.id,reference=code("APT"),day=day,start=start,end=addmins(start,15),source="scheduled",visit="new",status=status)
                    db.add(a);db.flush()
                    if status in {"checked_in","called","completed"}:
                        dept=db.get(Department,doc.department_id)
                        q=Queue(branch_id=branch.id,department_id=dept.id,doctor_id=doc.id,appointment_id=a.id,day=day,number=i,token=f"{dept.code}-{i:03}",status={"checked_in":"waiting","called":"called","completed":"completed"}[status],issued=now()-timedelta(minutes=25),called=now()-timedelta(minutes=15) if status!="checked_in" else None,started=now()-timedelta(minutes=10) if status=="completed" else None,completed=now() if status=="completed" else None)
                        db.add(q)
        db.add(Audit(branch_id=b.id,actor=u,action="CareFlow initialized"))
        db.commit()
