"""CareFlow Windows database maintenance utility."""
import os
import sqlite3
import tkinter as tk
import msvcrt
from pathlib import Path
from datetime import datetime
from contextlib import closing
from tkinter import filedialog, messagebox


def data_folder(profile):
    return Path(os.environ["LOCALAPPDATA"]) / profile / "instance"


def run_locked(profile, action):
    folder = data_folder(profile)
    folder.mkdir(parents=True, exist_ok=True)
    lock_path = folder / "careflow.lock"

    with open(lock_path, "a+b") as lock:
        lock.seek(0, os.SEEK_END)
        if lock.tell() == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)

        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            root = tk.Tk()
            root.withdraw()
            try:
                messagebox.showerror(
                    "CareFlow",
                    "Another CareFlow window is running or the "
                    "database lock is unavailable. Close other "
                    "CareFlow windows before continuing.",
                    parent=root
                )
            finally:
                root.destroy()
            return

        try:
            action()
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def verify_database(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError("Database not found.")
    with closing(sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro", uri=True
    )) as conn:
        result = conn.execute("PRAGMA quick_check").fetchall()
        if result != [("ok",)]:
            raise ValueError("Database integrity check failed.")
        tables = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        required = {"users", "patients", "branches"}
        if not required.issubset(tables):
            raise ValueError("Invalid CareFlow database.")


def copy_database(source, destination):
    source = Path(source)
    destination = Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Source and destination are identical.")
    verify_database(source)
    with closing(sqlite3.connect(
        source.resolve().as_uri() + "?mode=ro", uri=True
    )) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
    verify_database(destination)


def show_maintenance(profile="CareFlow"):
    folder = data_folder(profile)
    database = folder / "careflow.sqlite3"
    backups = folder.parent / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.title("CareFlow - Backup and Recovery")
    root.geometry("460x280")
    root.resizable(False, False)

    def backup():
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        selected = filedialog.asksaveasfilename(
            parent=root,
            defaultextension=".sqlite3",
            initialdir=backups,
            initialfile=f"CareFlow_{timestamp}.sqlite3",
            filetypes=[("SQLite Database", "*.sqlite3")]
        )
        if not selected:
            return
        try:
            destination = Path(selected)
            if destination.exists():
                raise ValueError("Choose a new backup filename.")
            copy_database(database, destination)
            messagebox.showinfo(
                "Success", f"Backup created successfully:\n{destination}",
                parent=root
            )
        except Exception as error:
            messagebox.showerror("Backup Failed", str(error), parent=root)

    def restore():
        selected = filedialog.askopenfilename(
            parent=root,
            filetypes=[("SQLite Database", "*.sqlite3")]
        )
        if not selected:
            return
        source = Path(selected)
        if not messagebox.askyesno(
            "Confirm Restore",
            "Restoring will replace the current database and its "
            "administrator accounts. A safety backup will be created "
            "first. Continue?",
            parent=root
        ):
            return
        try:
            if source.resolve() == database.resolve():
                raise ValueError("Choose a backup, not the active database.")
            verify_database(source)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            safety = backups / f"Before_Restore_{timestamp}.sqlite3"
            copy_database(database, safety)
            copy_database(source, database)
            messagebox.showinfo(
                "Success", "Database restored successfully.", parent=root
            )
        except Exception as error:
            messagebox.showerror("Restore Failed", str(error), parent=root)

    tk.Label(
        root, text="CareFlow Database Maintenance",
        font=("Segoe UI", 16, "bold")
    ).pack(pady=20)
    tk.Button(
        root, text="Create Database Backup", command=backup,
        width=28, height=2
    ).pack(pady=8)
    tk.Button(
        root, text="Restore Database", command=restore,
        width=28, height=2
    ).pack(pady=8)
    tk.Button(
        root, text="Close", command=root.destroy, width=15
    ).pack(pady=10)
    root.mainloop()
