"""Local developer start on Windows/macOS/Linux. Never used by hosted Gunicorn."""
import getpass
from sqlalchemy import select
from sqlalchemy.orm import Session
from careflow import create_app
from careflow.seed import initialize
from careflow.models import Base, User

if __name__=="__main__":
    app=create_app()
    engine=app.extensions["careflow_engine"]
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        first_install=db.scalar(select(User.id).limit(1)) is None
    if first_install and not app.config["ADMIN_PASSWORD"]:
        print("First setup: choose an administrator password (12+ characters, a letter and a number).")
        app.config["ADMIN_PASSWORD"]=getpass.getpass("Administrator password: ")
    initialize(app,engine)
    print("Open http://127.0.0.1:5000 — username: admin unless ADMIN_USERNAME was configured.")
    app.run(host="127.0.0.1",port=5000,debug=False)
