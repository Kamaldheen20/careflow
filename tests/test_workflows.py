"""Integration smoke tests using Flask's request client and a fresh SQLite database."""
import os, sys, tempfile, unittest, re
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash
from careflow import create_app
from careflow.seed import initialize
from careflow.models import Branch, Doctor, Patient, User, Appointment, Queue
from careflow.services import today

class HospitalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.app=create_app(dict(TESTING=True,SECRET_KEY="unit-test-only",DATABASE_URL="sqlite:///"+str(Path(self.temp.name)/"test.sqlite3"),ADMIN_PASSWORD="FictionalTest123!",DEMO_SEED=True))
        initialize(self.app,self.app.extensions["careflow_engine"])
        self.client=self.app.test_client();self.login(self.client,"admin","FictionalTest123!")
        with Session(self.app.extensions["careflow_engine"]) as db:
            self.main=db.scalar(select(Branch).where(Branch.code=="MAIN")).id
            self.west=db.scalar(select(Branch).where(Branch.code=="WEST")).id
            self.doc=db.scalar(select(Doctor).where(Doctor.branch_id==self.main,Doctor.code=="D-001")).id
            self.westdoc=db.scalar(select(Doctor).where(Doctor.branch_id==self.west)).id
    def tearDown(self):self.app.extensions["careflow_engine"].dispose();self.temp.cleanup()
    def csrf(self,client):
        with client.session_transaction() as s:return s["csrf"]
    def login(self,client,username,password):
        self.assertEqual(client.get("/login").status_code,200)
        r=client.post("/login",data=dict(username=username,password=password,csrf=self.csrf(client)),follow_redirects=True)
        self.assertEqual(r.status_code,200);self.assertIn(b"Hospital overview",r.data)
    def post(self,path,data,client=None):
        c=client or self.client
        c.get("/")
        return c.post(path,data=dict(data,csrf=self.csrf(c)),follow_redirects=True)
    def test_all_screens(self):
        for path in ["/","/patients","/book","/appointments","/queue","/display","/departments","/doctors","/schedules","/branches","/staff","/reports","/audit","/password","/health","/reports.csv"]:
            with self.subTest(path=path):
                r=self.client.get(path);self.assertEqual(r.status_code,200,path)
        self.assertNotIn(b"Fictional Patient",self.client.get("/display").data)
        self.assertNotIn(b"MRN-",self.client.get("/display").data)
    def test_book_and_conflict_persistence(self):
        day=(today()+timedelta(days=2)).isoformat()
        api=f"/api/slots?doctor={self.doc}&day={day}"
        slots=self.client.get(api).json["slots"];self.assertTrue(slots)
        start=slots[0]["start"]
        data=dict(doctor=self.doc,mrn="MRN-MAIN-001",day=day,start=start,mode="scheduled",visit="new")
        self.assertIn(b"Appointment saved.",self.post("/book",data).data)
        self.assertNotIn(start,[s["start"] for s in self.client.get(api).json["slots"]])
        self.assertIn(b"Time slot is unavailable",self.post("/book",dict(data,mrn="MRN-MAIN-002")).data)
        with Session(self.app.extensions["careflow_engine"]) as db:
            self.assertEqual(len(list(db.scalars(select(Appointment).where(Appointment.doctor_id==self.doc,Appointment.start==start,Appointment.day==today()+timedelta(days=2))))),1)
        # Independent browser sessions observe a shared database.
        second=self.app.test_client();self.login(second,"admin","FictionalTest123!")
        self.assertNotIn(start,[s["start"] for s in second.get(api).json["slots"]])
    def test_checkin_and_queue_lifecycle(self):
        with Session(self.app.extensions["careflow_engine"]) as db:
            a=db.scalar(select(Appointment).where(Appointment.branch_id==self.main,Appointment.status=="booked",Appointment.day==today()))
            aid=a.id;did=a.doctor_id
        r=self.post("/appointments",dict(action="checkin",id=aid,day=today().isoformat()));self.assertIn(b"Checked in",r.data)
        r=self.post("/queue",dict(action="next",doctor=did));self.assertIn(b"Called",r.data)
        with Session(self.app.extensions["careflow_engine"]) as db:
            token=db.scalar(select(Queue).where(Queue.appointment_id==aid));qid=token.id;self.assertEqual(token.status,"called")
        r=self.post("/queue",dict(action="next",doctor=did));self.assertIn(b"Finish or hold",r.data)
        self.post("/queue",dict(action="start",id=qid));self.post("/queue",dict(action="complete",id=qid))
        with Session(self.app.extensions["careflow_engine"]) as db:
            self.assertEqual(db.get(Queue,qid).status,"completed");self.assertEqual(db.get(Appointment,aid).status,"completed")
    def test_authorization_and_csrf(self):
        guest=self.app.test_client();self.assertEqual(guest.get("/").status_code,302)
        self.assertEqual(self.client.post("/patients",data={"name":"Bad"}).status_code,400)
        with Session(self.app.extensions["careflow_engine"]) as db:
            db.add(User(username="reception",name="Demo receptionist",role="receptionist",branch_id=self.main,password_hash=generate_password_hash("ReceptionTest123")));db.commit()
        c=self.app.test_client();self.login(c,"reception","ReceptionTest123")
        self.assertEqual(c.get("/staff").status_code,403)
        self.assertEqual(c.get("/branches").status_code,403)
        self.assertEqual(c.get(f"/api/slots?doctor={self.westdoc}&day={today()+timedelta(days=1)}").status_code,400)
        self.assertEqual(c.post("/switch-branch",data={"branch":self.west,"csrf":self.csrf(c)}).status_code,403)
    def test_branch_switch(self):
        r=self.post("/switch-branch",dict(branch=self.west))
        self.assertIn(b"CareFlow West Hospital",r.data)
        self.assertEqual(self.client.get(f"/api/slots?doctor={self.doc}&day={today()+timedelta(days=1)}").status_code,400)
        self.assertEqual(self.client.get(f"/api/slots?doctor={self.westdoc}&day={today()+timedelta(days=1)}").status_code,200)
    def test_simultaneous_booking(self):
        day=(today()+timedelta(days=3)).isoformat();start=self.client.get(f"/api/slots?doctor={self.doc}&day={day}").json["slots"][0]["start"]
        def worker(mrn):
            c=self.app.test_client();self.login(c,"admin","FictionalTest123!")
            return b"Appointment saved." in self.post("/book",dict(doctor=self.doc,mrn=mrn,day=day,start=start,mode="scheduled"),c).data
        with ThreadPoolExecutor(max_workers=2) as ex: rs=list(ex.map(worker,["MRN-MAIN-001","MRN-MAIN-002"]))
        self.assertEqual(sum(rs),1)
    def test_walkin_and_admin_setup(self):
        self.assertIn(b"Patient saved", self.post("/patients",dict(name="Fictional New",gender="unspecified",city="Chennai")).data)
        with Session(self.app.extensions["careflow_engine"]) as db:mrn=db.scalar(select(Patient.mrn).where(Patient.name=="Fictional New"))
        self.assertIn(b"Walk-in checked in",self.post("/book",dict(mrn=mrn,doctor=self.doc,mode="walk_in",visit="new")).data)
        self.assertIn(b"Record added",self.post("/departments",dict(kind="department",code="NEURO",name="Neurology")).data)
        self.assertIn(b"Staff account saved",self.post("/staff",dict(action="create",role="analyst",name="Demo analyst",username="analyst",password="AnalystTest123")).data)
        c=self.app.test_client();self.login(c,"analyst","AnalystTest123");self.assertEqual(c.get("/patients").status_code,403);self.assertEqual(c.get("/reports").status_code,200)
if __name__=="__main__":unittest.main()
