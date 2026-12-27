"""CareFlow Windows desktop launcher."""
import os
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import simpledialog, messagebox

import webview
from waitress import create_server
from sqlalchemy import select
from sqlalchemy.orm import Session

from careflow import create_app
from careflow.models import Base, User
from careflow.seed import initialize
from maintenance import run_locked, show_maintenance


def setup_admin():
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    try:
        while True:
            password = simpledialog.askstring(
                "CareFlow - First Time Setup",
                "Create your administrator password:",
                show="*",
                parent=root
            )
            if password is None:
                return None

            if (
                not 12 <= len(password) <= 128
                or not any(c.isalpha() for c in password)
                or not any(c.isdigit() for c in password)
            ):
                messagebox.showerror(
                    "Invalid Password",
                    "Password must contain 12-128 characters, "
                    "including a letter and a number.",
                    parent=root
                )
                continue

            confirm = simpledialog.askstring(
                "Confirm Password",
                "Enter the password again:",
                show="*",
                parent=root
            )
            if confirm is None:
                return None
            if password != confirm:
                messagebox.showerror(
                    "Password Mismatch",
                    "Passwords do not match.",
                    parent=root
                )
                continue
            return password
    finally:
        root.destroy()


def main(profile="CareFlow"):
    print("Starting CareFlow Advanced...", flush=True)
    data_dir = Path(os.environ["LOCALAPPDATA"]) / profile / "instance"
    data_dir.mkdir(parents=True, exist_ok=True)

    app = create_app(
        {
            "HOSTED": False,
            "DATABASE_URL": None,
            "DEMO_SEED": False,
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD": ""
        },
        instance_path=str(data_dir)
    )
    engine = app.extensions["careflow_engine"]
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            first_install = db.scalar(select(User.id).limit(1)) is None

        if first_install:
            password = setup_admin()
            if password is None:
                print("Installation setup cancelled.", flush=True)
                return
            app.config["ADMIN_PASSWORD"] = password

        try:
            initialize(app, engine)
        finally:
            app.config["ADMIN_PASSWORD"] = ""

        print("Database initialized.", flush=True)
        print(f"Database location: {data_dir}", flush=True)
        server = create_server(app, host="127.0.0.1", port=0, threads=4)
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        url = f"http://127.0.0.1:{server.effective_port}"
        print(f"Local server: {url}", flush=True)

        try:
            webview.create_window(
                title="CareFlow Advanced",
                url=url,
                width=1280,
                height=800,
                min_size=(900, 600),
                maximized=True,
                resizable=True
            )
            webview.start(debug=False)
        finally:
            server.close()
            server_thread.join(timeout=5)
    finally:
        engine.dispose()


if __name__ == "__main__":
    profile = "CareFlow-Test" if "--test-first-run" in sys.argv else "CareFlow"

    if "--maintenance" in sys.argv:
        run_locked(profile, lambda: show_maintenance(profile))
    else:
        run_locked(profile, lambda: main(profile))
