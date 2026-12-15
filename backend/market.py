"""Local charging marketplace. No trained model or vehicle telemetry required."""
import hashlib
import secrets
import sqlite3
import time
from contextlib import contextmanager, asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))
AREAS = ["Koregaon Park", "Kalyani Nagar", "Boat Club Road", "Viman Nagar",
         "Yerawada", "Mundhwa", "Bund Garden", "Camp"]
SEED = [
    ("Gulmohar Residency", 0, "Type 2", 7.4, 65, "Home", 7, 23),
    ("Riverside Plaza", 1, "CCS2", 60, 240, "Public", 0, 24),
    ("Palm Court", 2, "Type 2", 3.3, 45, "Home", 6, 22),
    ("Skyline Apartments", 3, "Type 2", 7.4, 80, "Home", 8, 21),
    ("Orchid Square", 4, "CCS2", 30, 150, "Public", 0, 24),
    ("Mango Grove", 5, "Type 2", 7.4, 55, "Home", 7, 21),
    ("Garden Walk", 6, "Type 2", 11, 90, "Public", 6, 23),
    ("Eastwood House", 7, "Type 2", 3.3, 50, "Home", 8, 22),
]
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, salt BLOB, digest BLOB);
CREATE TABLE IF NOT EXISTS sessions(
 token TEXT PRIMARY KEY, uid INTEGER REFERENCES users, expires INTEGER);
CREATE TABLE IF NOT EXISTS stations(
 id INTEGER PRIMARY KEY, owner INTEGER REFERENCES users, title TEXT, area INTEGER,
 plug TEXT, kw REAL, price INTEGER, kind TEXT, opens INTEGER, closes INTEGER,
 enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS bookings(
 id INTEGER PRIMARY KEY, driver INTEGER REFERENCES users, station INTEGER REFERENCES stations,
 day TEXT, start INTEGER, end INTEGER, amount INTEGER, status TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_request ON bookings(driver,station,day,start)
 WHERE status IN ('Requested','Confirmed');
"""


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Account(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{3,24}$")
    password: str = Field(min_length=8, max_length=128)


class Station(Payload):
    title: str = Field(min_length=3, max_length=50)
    area: int = Field(ge=0, lt=len(AREAS))
    plug: Literal["Type 2", "CCS2"]
    kw: float = Field(gt=0, le=350)
    price: int = Field(gt=0, le=5000)
    opens: int = Field(ge=0, le=23)
    closes: int = Field(ge=1, le=24)


class Reservation(Payload):
    station: int
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start: int = Field(ge=0, le=23)
    hours: int = Field(ge=1, le=4)


def user_id(db, request, required=True):
    row = db.execute("SELECT uid FROM sessions WHERE token=? AND expires>?",
                     (request.cookies.get("vg"), time.time())).fetchone()
    if not row and required:
        raise HTTPException(401, "Sign in to continue.")
    return row[0] if row else None


def check_slot(db, station, day, start, end):
    now = datetime.now(IST)
    try:
        chosen = date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, "Invalid date.")
    if not now.date() <= chosen <= now.date() + timedelta(days=7) or (
            chosen == now.date() and start <= now.hour):
        raise HTTPException(409, "Choose a future slot within the next seven days.")
    if not station["enabled"] or not station["opens"] <= start < end <= station["closes"]:
        raise HTTPException(409, "Outside available hours.")
    if db.execute("""SELECT 1 FROM bookings WHERE station=? AND day=?
        AND status='Confirmed' AND start<? AND end>?""",
                  (station["id"], day, end, start)).fetchone():
        raise HTTPException(409, "That slot is already booked. Choose another time.")


def create_market(path=ROOT / "market.sqlite3"):
    @contextmanager
    def connect(write=False):
        db = sqlite3.connect(path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    @asynccontextmanager
    async def lifespan(_):
        with connect() as db:
            db.executescript(SCHEMA)
            db.executemany("""INSERT OR IGNORE INTO stations
                (id,title,area,plug,kw,price,kind,opens,closes) VALUES(?,?,?,?,?,?,?,?,?)""",
                           [(i, *row) for i, row in enumerate(SEED, 1)])
        yield

    api = FastAPI(title="VoltGuard Charging", lifespan=lifespan)
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @api.post("/api/account/{action}")
    def account(action: Literal["register", "login"], data: Account, response: Response):
        with connect(True) as db:
            row = db.execute("SELECT * FROM users WHERE name=?", (data.name,)).fetchone()
            salt = row["salt"] if row else secrets.token_bytes(16)
            digest = hashlib.scrypt(data.password.encode(), salt=salt, n=16384, r=8, p=1)
            if action == "register":
                if row:
                    raise HTTPException(409, "Username taken. Sign in or pick another name.")
                uid = db.execute("INSERT INTO users(name,salt,digest) VALUES(?,?,?)",
                                 (data.name, salt, digest)).lastrowid
            else:
                if not row or not secrets.compare_digest(row["digest"], digest):
                    raise HTTPException(401, "Incorrect username or password.")
                uid = row["id"]
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (token, uid, time.time()+86400))
            response.set_cookie("vg", token, httponly=True, samesite="strict", max_age=86400)
        return {"id": uid}

    @api.post("/api/logout")
    def logout(request: Request, response: Response):
        with connect(True) as db:
            db.execute("DELETE FROM sessions WHERE token=?", (request.cookies.get("vg"),))
        response.delete_cookie("vg")
        return {}

    @api.get("/api/market")
    def market(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with connect() as db:
            uid = user_id(db, request, False)
            user = db.execute("SELECT name FROM users WHERE id=?", (uid,)).fetchone()
            stations = db.execute("""SELECT id,title,area,plug,kw,price,kind,opens,closes,
                enabled,owner IS NULL AS instant,coalesce(owner=?,0) AS mine
                FROM stations WHERE enabled OR owner=?""", (uid, uid))
            bookings = db.execute("""SELECT b.*,s.title,s.area,s.owner=? AS hosting
                FROM bookings b JOIN stations s ON b.station=s.id
                WHERE b.driver=? OR s.owner=? ORDER BY b.id DESC""", (uid,uid,uid))
            now = datetime.now(IST)
            busy = db.execute("""SELECT station,day,start,end FROM bookings
                WHERE status='Confirmed' AND day>=?""", (now.date().isoformat(),))
            return dict(user=user[0] if user else None, areas=AREAS, now=now.isoformat(),
                        stations=list(map(dict, stations)), bookings=list(map(dict, bookings)),
                        busy=list(map(dict, busy)))

    @api.post("/api/stations", status_code=201)
    def publish(data: Station, request: Request):
        if data.closes <= data.opens:
            raise HTTPException(422, "Closing time must follow opening time.")
        with connect(True) as db:
            uid = user_id(db, request)
            key = db.execute("""INSERT INTO stations(owner,title,area,plug,kw,price,opens,closes,kind)
                VALUES(?,?,?,?,?,?,?,?,'Home')""", (uid, data.title, data.area, data.plug,
                data.kw, data.price, data.opens, data.closes)).lastrowid
            return {"id": key}

    @api.post("/api/stations/{key}/{action}")
    def toggle(key: int, action: Literal["pause", "resume"], request: Request):
        with connect(True) as db:
            uid = user_id(db, request)
            if not db.execute("UPDATE stations SET enabled=? WHERE id=? AND owner=?",
                              (action == "resume", key, uid)).rowcount:
                raise HTTPException(404, "Listing unavailable.")
        return {}

    @api.post("/api/bookings", status_code=201)
    def reserve(data: Reservation, request: Request):
        with connect(True) as db:
            uid = user_id(db, request)
            s = db.execute("SELECT * FROM stations WHERE id=?", (data.station,)).fetchone()
            if not s or s["kind"] != "Home" or s["owner"] == uid:
                raise HTTPException(403, "This listing cannot be booked.")
            end = data.start + data.hours
            check_slot(db, s, data.day, data.start, end)
            status = "Confirmed" if s["owner"] is None else "Requested"
            try:
                key = db.execute("""INSERT INTO bookings(driver,station,day,start,end,amount,status)
                    VALUES(?,?,?,?,?,?,?)""", (uid, data.station, data.day, data.start, end,
                                               s["price"] * data.hours, status)).lastrowid
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Booking already requested.")
            return {"id": key, "status": status}

    @api.post("/api/bookings/{key}/{action}")
    def change(key: int, action: Literal["accept", "decline", "cancel"], request: Request):
        with connect(True) as db:
            uid = user_id(db, request)
            b = db.execute("SELECT * FROM bookings WHERE id=?", (key,)).fetchone()
            if not b:
                raise HTTPException(404, "Unknown booking.")
            s = db.execute("SELECT * FROM stations WHERE id=?", (b["station"],)).fetchone()
            if uid != s["owner"] and not (action == "cancel" and uid == b["driver"]):
                raise HTTPException(403, "Access denied.")
            if b["status"] != "Requested" and not (action == "cancel" and b["status"] == "Confirmed"):
                raise HTTPException(409, "Booking has already changed.")
            if action == "accept":
                check_slot(db, s, b["day"], b["start"], b["end"])
                db.execute("""UPDATE bookings SET status='Declined' WHERE station=? AND day=?
                    AND status='Requested' AND id!=? AND start<? AND end>?""",
                    (s["id"], b["day"], key, b["end"], b["start"]))
            status = {"accept":"Confirmed", "decline":"Declined", "cancel":"Cancelled"}[action]
            db.execute("UPDATE bookings SET status=? WHERE id=?", (status, key))
            return {"status": status}

    api.mount("/", StaticFiles(directory=ROOT / "web", html=True))
    return api


app = create_market()
