"""
CWSRBS - Co-Working Space Resource Booking System
Backend: Python Flask + SQLite
"""
import sqlite3, os, datetime
from flask import Flask, request, jsonify, send_from_directory, g
from flask_cors import CORS
from flask_jwt_extended import (
    JWTManager, create_access_token,
    jwt_required, get_jwt_identity
)
import bcrypt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)
app.config['JWT_SECRET_KEY'] = os.environ.get('JWT_SECRET_KEY', 'cwsrbs-demo-secret-2026-fallback')
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = datetime.timedelta(hours=8)

CORS(app)
jwt = JWTManager(app)

DB_PATH = os.path.join(BASE_DIR, 'cwsrbs.db')

# ─── Database ────────────────────────────────────────────────────────────────

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop('db', None)
    if db: db.close()

def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        first_name TEXT NOT NULL,
        last_name  TEXT NOT NULL,
        email      TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role       TEXT NOT NULL DEFAULT 'member',
        membership TEXT NOT NULL DEFAULT 'standard',
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS resource_types (
        id   INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        icon TEXT NOT NULL DEFAULT '🏢'
    );

    CREATE TABLE IF NOT EXISTS resources (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        type_id     INTEGER NOT NULL REFERENCES resource_types(id),
        name        TEXT NOT NULL,
        capacity    INTEGER NOT NULL DEFAULT 1,
        hourly_rate REAL NOT NULL,
        location    TEXT NOT NULL,
        status      TEXT NOT NULL DEFAULT 'available',
        description TEXT
    );

    CREATE TABLE IF NOT EXISTS bookings (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER NOT NULL REFERENCES users(id),
        resource_id INTEGER NOT NULL REFERENCES resources(id),
        start_dt    TEXT NOT NULL,
        end_dt      TEXT NOT NULL,
        total_cost  REAL NOT NULL,
        status      TEXT NOT NULL DEFAULT 'confirmed',
        created_at  TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS payments (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        booking_id  INTEGER NOT NULL UNIQUE REFERENCES bookings(id),
        amount      REAL NOT NULL,
        method      TEXT NOT NULL DEFAULT 'card',
        tx_ref      TEXT,
        status      TEXT NOT NULL DEFAULT 'paid',
        paid_at     TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """)

    # Seed resource types
    db.execute("INSERT OR IGNORE INTO resource_types(id,name,icon) VALUES(1,'Hot Desk','🪑')")
    db.execute("INSERT OR IGNORE INTO resource_types(id,name,icon) VALUES(2,'Private Office','🏢')")
    db.execute("INSERT OR IGNORE INTO resource_types(id,name,icon) VALUES(3,'Meeting Room','📋')")
    db.execute("INSERT OR IGNORE INTO resource_types(id,name,icon) VALUES(4,'Event Space','🎤')")

    # Seed resources
    seed_resources = [
        (1,'Hot Desk A1',1,8.50,'Floor 1','Perfect for solo focused work'),
        (1,'Hot Desk A2',1,8.50,'Floor 1','Quiet corner near window'),
        (1,'Hot Desk B1',1,8.50,'Floor 2','Collaborative zone with standing option'),
        (2,'The Studio',4,35.00,'Floor 2','Private 4-person office with whiteboards'),
        (2,'The Loft',6,55.00,'Floor 3','Panoramic views, ideal for small teams'),
        (3,'Boardroom Alpha',12,75.00,'Floor 1','Full AV, video conferencing suite'),
        (3,'Meeting Pod Zeta',4,30.00,'Floor 2','Soundproofed, TV screen included'),
        (3,'Huddle Room',2,20.00,'Ground','Quick catch-up space, no booking fee'),
        (4,'Main Hall',80,200.00,'Ground','For workshops, pitch events, launches'),
    ]
    for r in seed_resources:
        db.execute("""INSERT OR IGNORE INTO resources(type_id,name,capacity,hourly_rate,location,description)
                      VALUES(?,?,?,?,?,?)""", r)

    # Seed admin user  (password: admin123)
    pw = bcrypt.hashpw(b'admin123', bcrypt.gensalt()).decode()
    db.execute("""INSERT OR IGNORE INTO users(id,first_name,last_name,email,password_hash,role,membership)
                  VALUES(1,'Admin','User','admin@cwsrbs.com',?,'admin','premium')""", (pw,))

    # Seed demo member  (password: member123)
    pw2 = bcrypt.hashpw(b'member123', bcrypt.gensalt()).decode()
    db.execute("""INSERT OR IGNORE INTO users(id,first_name,last_name,email,password_hash,role,membership)
                  VALUES(2,'Jane','Smith','jane@demo.com',?,'member','standard')""", (pw2,))

    db.commit()
    db.close()
    print("✅ Database initialised at", DB_PATH)

# ─── Auth Routes ─────────────────────────────────────────────────────────────

@app.route('/api/auth/register', methods=['POST'])
def register():
    d = request.json or {}
    required = ['first_name','last_name','email','password']
    if not all(d.get(k) for k in required):
        return jsonify(error='All fields required'), 400
    db = get_db()
    if db.execute('SELECT id FROM users WHERE email=?', (d['email'],)).fetchone():
        return jsonify(error='Email already registered'), 409
    pw_hash = bcrypt.hashpw(d['password'].encode(), bcrypt.gensalt()).decode()
    cur = db.execute(
        'INSERT INTO users(first_name,last_name,email,password_hash) VALUES(?,?,?,?)',
        (d['first_name'], d['last_name'], d['email'], pw_hash)
    )
    db.commit()
    token = create_access_token(identity=str(cur.lastrowid))
    user = db.execute('SELECT * FROM users WHERE id=?', (cur.lastrowid,)).fetchone()
    return jsonify(token=token, user=_user_dict(user)), 201

@app.route('/api/auth/login', methods=['POST'])
def login():
    d = request.json or {}
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE email=?', (d.get('email',''),)).fetchone()
    if not user or not bcrypt.checkpw(d.get('password','').encode(), user['password_hash'].encode()):
        return jsonify(error='Invalid email or password'), 401
    token = create_access_token(identity=str(user['id']))
    return jsonify(token=token, user=_user_dict(user))

@app.route('/api/auth/me', methods=['GET'])
@jwt_required()
def me():
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE id=?', (get_jwt_identity(),)).fetchone()
    return jsonify(_user_dict(user))

def _user_dict(u):
    return dict(id=u['id'], first_name=u['first_name'], last_name=u['last_name'],
                email=u['email'], role=u['role'], membership=u['membership'],
                created_at=u['created_at'])

# ─── Resources ───────────────────────────────────────────────────────────────

@app.route('/api/resources', methods=['GET'])
def get_resources():
    db = get_db()
    rows = db.execute("""
        SELECT r.*, t.name as type_name, t.icon
        FROM resources r JOIN resource_types t ON r.type_id=t.id
        WHERE r.status='available'
        ORDER BY r.type_id, r.name
    """).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route('/api/resources/availability', methods=['GET'])
def check_availability():
    rid   = request.args.get('resource_id')
    start = request.args.get('start')
    end   = request.args.get('end')
    if not all([rid, start, end]):
        return jsonify(error='resource_id, start, end required'), 400
    db = get_db()
    clash = db.execute("""
        SELECT id FROM bookings
        WHERE resource_id=? AND status='confirmed'
          AND NOT (end_dt <= ? OR start_dt >= ?)
    """, (rid, start, end)).fetchone()
    return jsonify(available=clash is None)

@app.route('/api/resource-types', methods=['GET'])
def get_types():
    db = get_db()
    rows = db.execute('SELECT * FROM resource_types').fetchall()
    return jsonify([dict(r) for r in rows])

# ─── Bookings ────────────────────────────────────────────────────────────────

@app.route('/api/bookings', methods=['GET'])
@jwt_required()
def get_bookings():
    uid = get_jwt_identity()
    db  = get_db()
    rows = db.execute("""
        SELECT b.*, r.name as resource_name, r.location,
               t.icon, t.name as type_name,
               u.first_name, u.last_name, u.email
        FROM bookings b
        JOIN resources r ON b.resource_id=r.id
        JOIN resource_types t ON r.type_id=t.id
        JOIN users u ON b.user_id=u.id
        WHERE b.user_id=?
        ORDER BY b.start_dt DESC
    """, (uid,)).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route('/api/bookings', methods=['POST'])
@jwt_required()
def create_booking():
    uid = get_jwt_identity()
    d   = request.json or {}
    required = ['resource_id','start_dt','end_dt']
    if not all(d.get(k) for k in required):
        return jsonify(error='resource_id, start_dt, end_dt required'), 400

    db  = get_db()
    res = db.execute('SELECT * FROM resources WHERE id=? AND status="available"',
                     (d['resource_id'],)).fetchone()
    if not res:
        return jsonify(error='Resource not found or unavailable'), 404

    # Check clash
    clash = db.execute("""
        SELECT id FROM bookings WHERE resource_id=? AND status='confirmed'
          AND NOT (end_dt<=? OR start_dt>=?)
    """, (d['resource_id'], d['start_dt'], d['end_dt'])).fetchone()
    if clash:
        return jsonify(error='Resource already booked for this time'), 409

    # Calculate cost
    fmt = '%Y-%m-%dT%H:%M'
    try:
        s = datetime.datetime.strptime(d['start_dt'], fmt)
        e = datetime.datetime.strptime(d['end_dt'],   fmt)
    except ValueError:
        return jsonify(error='Invalid datetime format. Use YYYY-MM-DDTHH:MM'), 400
    if e <= s:
        return jsonify(error='End time must be after start time'), 400
    hours = (e - s).total_seconds() / 3600
    cost  = round(res['hourly_rate'] * hours, 2)

    cur = db.execute("""
        INSERT INTO bookings(user_id,resource_id,start_dt,end_dt,total_cost)
        VALUES(?,?,?,?,?)
    """, (uid, d['resource_id'], d['start_dt'], d['end_dt'], cost))
    bid = cur.lastrowid

    # Simulate payment record
    import random, string
    tx = 'TXN-' + ''.join(random.choices(string.ascii_uppercase+string.digits, k=10))
    db.execute("INSERT INTO payments(booking_id,amount,tx_ref) VALUES(?,?,?)", (bid, cost, tx))
    db.commit()

    booking = db.execute("""
        SELECT b.*, r.name as resource_name, r.location, t.icon, t.name as type_name
        FROM bookings b JOIN resources r ON b.resource_id=r.id
        JOIN resource_types t ON r.type_id=t.id WHERE b.id=?
    """, (bid,)).fetchone()
    return jsonify(dict(booking)), 201

@app.route('/api/bookings/<int:bid>', methods=['DELETE'])
@jwt_required()
def cancel_booking(bid):
    uid = get_jwt_identity()
    db  = get_db()
    b   = db.execute('SELECT * FROM bookings WHERE id=? AND user_id=?', (bid, uid)).fetchone()
    if not b:
        return jsonify(error='Booking not found'), 404
    if b['status'] == 'cancelled':
        return jsonify(error='Already cancelled'), 400
    db.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (bid,))
    db.execute("UPDATE payments SET status='refunded' WHERE booking_id=?", (bid,))
    db.commit()
    return jsonify(message='Booking cancelled successfully')

# ─── Admin Routes ─────────────────────────────────────────────────────────────

def require_admin():
    db   = get_db()
    user = db.execute('SELECT role FROM users WHERE id=?', (get_jwt_identity(),)).fetchone()
    return user and user['role'] == 'admin'

@app.route('/api/admin/resources', methods=['POST'])
@jwt_required()
def admin_add_resource():
    if not require_admin(): return jsonify(error='Admin only'), 403
    d  = request.json or {}
    db = get_db()
    cur = db.execute("""
        INSERT INTO resources(type_id,name,capacity,hourly_rate,location,description)
        VALUES(?,?,?,?,?,?)
    """, (d['type_id'],d['name'],d['capacity'],d['hourly_rate'],d['location'],d.get('description','')))
    db.commit()
    return jsonify(id=cur.lastrowid, message='Resource added'), 201

@app.route('/api/admin/resources/<int:rid>', methods=['PUT'])
@jwt_required()
def admin_update_resource(rid):
    if not require_admin(): return jsonify(error='Admin only'), 403
    d  = request.json or {}
    db = get_db()
    db.execute("""UPDATE resources SET name=?,hourly_rate=?,status=?,capacity=?,location=?
                  WHERE id=?""",
               (d['name'],d['hourly_rate'],d['status'],d['capacity'],d['location'],rid))
    db.commit()
    return jsonify(message='Updated')

@app.route('/api/admin/resources/<int:rid>', methods=['DELETE'])
@jwt_required()
def admin_delete_resource(rid):
    if not require_admin(): return jsonify(error='Admin only'), 403
    db = get_db()
    db.execute("UPDATE resources SET status='deactivated' WHERE id=?", (rid,))
    db.commit()
    return jsonify(message='Resource deactivated')

@app.route('/api/admin/all-bookings', methods=['GET'])
@jwt_required()
def admin_all_bookings():
    if not require_admin(): return jsonify(error='Admin only'), 403
    db = get_db()
    rows = db.execute("""
        SELECT b.*, r.name as resource_name, t.icon,
               u.first_name, u.last_name, u.email
        FROM bookings b
        JOIN resources r ON b.resource_id=r.id
        JOIN resource_types t ON r.type_id=t.id
        JOIN users u ON b.user_id=u.id
        ORDER BY b.created_at DESC LIMIT 100
    """).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route('/api/admin/reports', methods=['GET'])
@jwt_required()
def admin_reports():
    if not require_admin(): return jsonify(error='Admin only'), 403
    db = get_db()
    total_bookings    = db.execute("SELECT COUNT(*) c FROM bookings WHERE status='confirmed'").fetchone()['c']
    total_revenue     = db.execute("SELECT COALESCE(SUM(amount),0) s FROM payments WHERE status='paid'").fetchone()['s']
    total_members     = db.execute("SELECT COUNT(*) c FROM users WHERE role='member'").fetchone()['c']
    top_resources     = db.execute("""
        SELECT r.name, COUNT(b.id) bookings, SUM(b.total_cost) revenue
        FROM bookings b JOIN resources r ON b.resource_id=r.id
        WHERE b.status='confirmed'
        GROUP BY r.id ORDER BY bookings DESC LIMIT 5
    """).fetchall()
    monthly           = db.execute("""
        SELECT strftime('%Y-%m', start_dt) month, COUNT(*) bookings, SUM(total_cost) revenue
        FROM bookings WHERE status='confirmed'
        GROUP BY month ORDER BY month DESC LIMIT 6
    """).fetchall()
    return jsonify(
        total_bookings=total_bookings,
        total_revenue=round(float(total_revenue),2),
        total_members=total_members,
        top_resources=[dict(r) for r in top_resources],
        monthly=[dict(r) for r in monthly]
    )

@app.route('/api/admin/users', methods=['GET'])
@jwt_required()
def admin_users():
    if not require_admin(): return jsonify(error='Admin only'), 403
    db = get_db()
    rows = db.execute("""
        SELECT u.*, COUNT(b.id) total_bookings
        FROM users u LEFT JOIN bookings b ON u.id=b.user_id AND b.status='confirmed'
        GROUP BY u.id ORDER BY u.created_at DESC
    """).fetchall()
    return jsonify([_user_dict(r) | {'total_bookings': r['total_bookings']} for r in rows])

# ─── Serve Frontend ───────────────────────────────────────────────────────────

# HTML is embedded directly — no file-system path dependency on Render
_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>CWSRBS – Co-Working Space Booking</title>
<style>
  :root{
    --blue:#2563EB;--blue-dark:#1D4ED8;--blue-light:#EFF6FF;
    --green:#16A34A;--red:#DC2626;--amber:#D97706;
    --gray-50:#F9FAFB;--gray-100:#F3F4F6;--gray-200:#E5E7EB;
    --gray-400:#9CA3AF;--gray-600:#4B5563;--gray-800:#1F2937;
    --white:#FFFFFF;--shadow:0 2px 12px rgba(0,0,0,.1);
    --radius:10px;
  }
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:'Segoe UI',Arial,sans-serif;background:var(--gray-50);color:var(--gray-800);min-height:100vh}
  a{color:var(--blue);text-decoration:none}
  button{cursor:pointer;border:none;border-radius:var(--radius);font-family:inherit;font-size:.9rem;transition:.2s}
  input,select,textarea{font-family:inherit;font-size:.9rem;border:1.5px solid var(--gray-200);border-radius:8px;padding:.6rem .9rem;width:100%;outline:none;transition:border .2s}
  input:focus,select:focus,textarea:focus{border-color:var(--blue)}
  label{display:block;font-size:.82rem;font-weight:600;color:var(--gray-600);margin-bottom:.3rem}
  .form-group{margin-bottom:1rem}
  .btn{padding:.65rem 1.4rem;font-weight:600}
  .btn-primary{background:var(--blue);color:#fff}.btn-primary:hover{background:var(--blue-dark)}
  .btn-danger{background:var(--red);color:#fff}.btn-danger:hover{background:#B91C1C}
  .btn-success{background:var(--green);color:#fff}
  .btn-ghost{background:transparent;color:var(--gray-600);border:1.5px solid var(--gray-200)}.btn-ghost:hover{border-color:var(--blue);color:var(--blue)}
  .card{background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);padding:1.5rem}
  .badge{display:inline-block;padding:.2rem .7rem;border-radius:20px;font-size:.75rem;font-weight:700}
  .badge-green{background:#DCFCE7;color:#166534}
  .badge-red{background:#FEE2E2;color:#991B1B}
  .badge-amber{background:#FEF3C7;color:#92400E}
  .badge-blue{background:#DBEAFE;color:#1E40AF}
  .alert{padding:.8rem 1rem;border-radius:8px;margin-bottom:1rem;font-size:.9rem}
  .alert-error{background:#FEE2E2;color:#991B1B;border:1px solid #FECACA}
  .alert-success{background:#DCFCE7;color:#166534;border:1px solid #BBF7D0}
  .grid-2{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
  .grid-3{display:grid;grid-template-columns:repeat(3,1fr);gap:1rem}
  @media(max-width:700px){.grid-2,.grid-3{grid-template-columns:1fr}}
  /* ─── NAV ────────────────────────────────── */
  nav{background:var(--white);box-shadow:0 1px 4px rgba(0,0,0,.08);position:sticky;top:0;z-index:100}
  .nav-inner{max-width:1100px;margin:0 auto;padding:.9rem 1.5rem;display:flex;align-items:center;gap:1rem}
  .nav-brand{font-size:1.15rem;font-weight:700;color:var(--blue);margin-right:auto;display:flex;align-items:center;gap:.5rem}
  .nav-links{display:flex;gap:.5rem}
  .nav-link{padding:.45rem .9rem;border-radius:8px;font-size:.88rem;font-weight:600;color:var(--gray-600);transition:.2s}
  .nav-link:hover,.nav-link.active{background:var(--blue-light);color:var(--blue)}
  .nav-user{font-size:.82rem;color:var(--gray-400);display:flex;align-items:center;gap:.5rem}
  /* ─── PAGES ──────────────────────────────── */
  .page{display:none;max-width:1100px;margin:2rem auto;padding:0 1.5rem}
  .page.active{display:block}
  .page-title{font-size:1.5rem;font-weight:700;margin-bottom:1.5rem;color:var(--gray-800)}
  /* ─── AUTH ───────────────────────────────── */
  #authWrap{min-height:100vh;display:flex;align-items:center;justify-content:center;background:linear-gradient(135deg,#1D4ED8 0%,#2563EB 60%,#3B82F6 100%)}
  .auth-card{background:var(--white);border-radius:16px;padding:2.5rem;width:100%;max-width:420px;box-shadow:0 20px 60px rgba(0,0,0,.2)}
  .auth-logo{text-align:center;margin-bottom:1.5rem}
  .auth-logo .icon{font-size:2.5rem}
  .auth-logo h1{font-size:1.4rem;font-weight:800;color:var(--blue);margin-top:.5rem}
  .auth-logo p{font-size:.85rem;color:var(--gray-400);margin-top:.2rem}
  .auth-tabs{display:flex;background:var(--gray-100);border-radius:8px;padding:4px;margin-bottom:1.5rem}
  .auth-tab{flex:1;text-align:center;padding:.5rem;border-radius:6px;font-size:.87rem;font-weight:600;cursor:pointer;color:var(--gray-600);transition:.2s}
  .auth-tab.active{background:var(--white);color:var(--blue);box-shadow:0 1px 4px rgba(0,0,0,.1)}
  /* ─── RESOURCES ──────────────────────────── */
  .filter-bar{display:flex;gap:.6rem;flex-wrap:wrap;margin-bottom:1.5rem;align-items:center}
  .filter-btn{padding:.4rem 1rem;border-radius:20px;font-size:.83rem;font-weight:600;border:1.5px solid var(--gray-200);background:var(--white);color:var(--gray-600);cursor:pointer;transition:.2s}
  .filter-btn.active,.filter-btn:hover{background:var(--blue);color:#fff;border-color:var(--blue)}
  .resource-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:1.2rem}
  .resource-card{background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);overflow:hidden;transition:.2s;cursor:pointer;border:2px solid transparent}
  .resource-card:hover{transform:translateY(-3px);border-color:var(--blue)}
  .resource-card-top{padding:1.2rem 1.2rem .8rem;display:flex;gap:.8rem;align-items:flex-start}
  .resource-icon{font-size:2rem;background:var(--blue-light);border-radius:10px;width:52px;height:52px;display:flex;align-items:center;justify-content:center;flex-shrink:0}
  .resource-info h3{font-size:1rem;font-weight:700;margin-bottom:.2rem}
  .resource-info .type{font-size:.78rem;color:var(--gray-400);font-weight:600;text-transform:uppercase;letter-spacing:.5px}
  .resource-card-bottom{padding:.8rem 1.2rem 1.2rem;border-top:1px solid var(--gray-100);display:flex;justify-content:space-between;align-items:center}
  .resource-meta{font-size:.82rem;color:var(--gray-600)}
  .resource-rate{font-size:1rem;font-weight:700;color:var(--blue)}
  /* ─── MODAL ──────────────────────────────── */
  .modal-overlay{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:200;display:flex;align-items:center;justify-content:center;padding:1rem;backdrop-filter:blur(2px)}
  .modal{background:var(--white);border-radius:14px;max-width:500px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.25);max-height:90vh;overflow-y:auto}
  .modal-header{padding:1.2rem 1.5rem;border-bottom:1px solid var(--gray-200);display:flex;justify-content:space-between;align-items:center}
  .modal-header h2{font-size:1.1rem;font-weight:700}
  .modal-close{background:var(--gray-100);border:none;width:30px;height:30px;border-radius:50%;font-size:1.1rem;cursor:pointer;display:flex;align-items:center;justify-content:center}
  .modal-close:hover{background:var(--gray-200)}
  .modal-body{padding:1.5rem}
  .modal-footer{padding:1rem 1.5rem;border-top:1px solid var(--gray-200);display:flex;gap:.8rem;justify-content:flex-end}
  .cost-box{background:var(--blue-light);border-radius:8px;padding:.8rem 1rem;margin-top:.5rem;display:flex;justify-content:space-between;align-items:center}
  .cost-box .label{font-size:.85rem;color:var(--blue);font-weight:600}
  .cost-box .amount{font-size:1.3rem;font-weight:800;color:var(--blue)}
  /* ─── BOOKINGS ───────────────────────────── */
  .booking-list{display:flex;flex-direction:column;gap:.9rem}
  .booking-item{background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);padding:1.2rem;display:flex;gap:1rem;align-items:flex-start}
  .booking-icon{font-size:1.6rem;background:var(--gray-100);width:48px;height:48px;border-radius:10px;display:flex;align-items:center;justify-content:center;flex-shrink:0}
  .booking-details{flex:1}
  .booking-details h3{font-weight:700;font-size:.95rem;margin-bottom:.3rem}
  .booking-details p{font-size:.82rem;color:var(--gray-600);margin:.1rem 0}
  .booking-actions{display:flex;gap:.5rem;align-items:center;flex-shrink:0}
  /* ─── STATS ──────────────────────────────── */
  .stat-card{background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);padding:1.3rem;display:flex;align-items:center;gap:1rem}
  .stat-icon{font-size:1.8rem;width:52px;height:52px;border-radius:12px;display:flex;align-items:center;justify-content:center}
  .stat-icon.blue{background:#DBEAFE}.stat-icon.green{background:#DCFCE7}
  .stat-icon.amber{background:#FEF3C7}.stat-icon.purple{background:#F3E8FF}
  .stat-val{font-size:1.6rem;font-weight:800;line-height:1}
  .stat-label{font-size:.8rem;color:var(--gray-400);margin-top:.3rem}
  /* ─── TABLE ──────────────────────────────── */
  .tbl-wrap{overflow-x:auto;border-radius:var(--radius);box-shadow:var(--shadow)}
  table{width:100%;border-collapse:collapse;background:var(--white)}
  th{background:var(--blue);color:#fff;padding:.75rem 1rem;text-align:left;font-size:.82rem;font-weight:700}
  td{padding:.7rem 1rem;border-bottom:1px solid var(--gray-100);font-size:.85rem}
  tr:last-child td{border-bottom:none}
  tr:hover td{background:var(--gray-50)}
  /* ─── CHART ──────────────────────────────── */
  .chart-bar{display:flex;align-items:center;gap:.7rem;margin:.5rem 0}
  .chart-label{font-size:.82rem;width:130px;flex-shrink:0;text-align:right;color:var(--gray-600)}
  .chart-track{flex:1;background:var(--gray-100);border-radius:4px;height:20px;overflow:hidden}
  .chart-fill{height:100%;background:linear-gradient(90deg,var(--blue),#60A5FA);border-radius:4px;transition:width .6s ease}
  .chart-val{font-size:.82rem;font-weight:700;color:var(--gray-600);width:60px}
  /* ─── TOAST ──────────────────────────────── */
  #toast{position:fixed;bottom:2rem;right:2rem;z-index:999;display:flex;flex-direction:column;gap:.5rem}
  .toast-msg{background:var(--gray-800);color:#fff;padding:.8rem 1.3rem;border-radius:10px;font-size:.88rem;animation:slideIn .3s ease;box-shadow:0 4px 16px rgba(0,0,0,.3)}
  .toast-msg.success{background:var(--green)}.toast-msg.error{background:var(--red)}
  @keyframes slideIn{from{transform:translateX(100%);opacity:0}to{transform:translateX(0);opacity:1}}
  /* ─── EMPTY STATE ────────────────────────── */
  .empty{text-align:center;padding:3rem;color:var(--gray-400)}
  .empty .emoji{font-size:3rem;margin-bottom:.8rem}
  .empty p{font-size:.95rem}
  /* ─── LOADER ─────────────────────────────── */
  .spinner{width:36px;height:36px;border:3px solid var(--gray-200);border-top-color:var(--blue);border-radius:50%;animation:spin .7s linear infinite;margin:2rem auto}
  @keyframes spin{to{transform:rotate(360deg)}}
</style>
</head>
<body>

<!-- ═══ AUTH SCREEN ════════════════════════════════════════════════════════════ -->
<div id="authWrap">
  <div class="auth-card">
    <div class="auth-logo">
      <div class="icon">🏢</div>
      <h1>CWSRBS</h1>
      <p>Co-Working Space Resource Booking System</p>
    </div>
    <div class="auth-tabs">
      <div class="auth-tab active" id="tabLogin" onclick="switchAuthTab('login')">Sign In</div>
      <div class="auth-tab" id="tabRegister" onclick="switchAuthTab('register')">Register</div>
    </div>
    <div id="authAlert"></div>

    <!-- LOGIN -->
    <div id="loginForm">
      <div class="form-group"><label>Email Address</label>
        <input type="email" id="loginEmail" placeholder="you@example.com" value="jane@demo.com"/>
      </div>
      <div class="form-group"><label>Password</label>
        <input type="password" id="loginPassword" placeholder="Your password" value="member123"/>
      </div>
      <button class="btn btn-primary" style="width:100%;padding:.8rem" onclick="doLogin()">Sign In →</button>
      <p style="text-align:center;margin-top:.8rem;font-size:.8rem;color:var(--gray-400)">
        Demo: <b>jane@demo.com / member123</b> &nbsp;|&nbsp; Admin: <b>admin@cwsrbs.com / admin123</b>
      </p>
    </div>

    <!-- REGISTER -->
    <div id="registerForm" style="display:none">
      <div class="grid-2">
        <div class="form-group"><label>First Name</label><input type="text" id="regFirst" placeholder="Jane"/></div>
        <div class="form-group"><label>Last Name</label><input type="text" id="regLast" placeholder="Smith"/></div>
      </div>
      <div class="form-group"><label>Email Address</label><input type="email" id="regEmail" placeholder="you@example.com"/></div>
      <div class="form-group"><label>Password</label><input type="password" id="regPass" placeholder="Minimum 6 characters"/></div>
      <button class="btn btn-primary" style="width:100%;padding:.8rem" onclick="doRegister()">Create Account →</button>
    </div>
  </div>
</div>

<!-- ═══ APP SHELL ══════════════════════════════════════════════════════════════ -->
<div id="appShell" style="display:none">

  <!-- NAV -->
  <nav>
    <div class="nav-inner">
      <div class="nav-brand">🏢 <span>CWSRBS</span></div>
      <div class="nav-links" id="navLinks">
        <a class="nav-link active" onclick="showPage('resources')" href="#">Resources</a>
        <a class="nav-link" onclick="showPage('myBookings')" href="#">My Bookings</a>
        <a class="nav-link" id="navAdmin" style="display:none" onclick="showPage('admin')" href="#">Admin Panel</a>
      </div>
      <div class="nav-user">
        <span id="navUsername"></span>
        <button class="btn btn-ghost" style="padding:.35rem .8rem;font-size:.8rem" onclick="logout()">Logout</button>
      </div>
    </div>
  </nav>

  <!-- RESOURCES PAGE -->
  <div class="page active" id="pg-resources">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:.8rem;margin-bottom:1.2rem">
      <h1 class="page-title" style="margin:0">Browse Resources</h1>
      <input type="text" id="searchBox" placeholder="🔍  Search by name or location…" style="max-width:280px" oninput="renderResources()"/>
    </div>
    <div class="filter-bar" id="typeFilters">
      <button class="filter-btn active" onclick="setFilter('all',this)">All</button>
    </div>
    <div class="resource-grid" id="resourceGrid">
      <div class="spinner"></div>
    </div>
  </div>

  <!-- MY BOOKINGS PAGE -->
  <div class="page" id="pg-myBookings">
    <h1 class="page-title">My Bookings</h1>
    <div class="booking-list" id="bookingList"><div class="spinner"></div></div>
  </div>

  <!-- ADMIN PAGE -->
  <div class="page" id="pg-admin">
    <h1 class="page-title">⚙️ Admin Panel</h1>
    <div class="grid-3" id="statsGrid" style="margin-bottom:1.5rem"></div>

    <!-- Tab bar -->
    <div class="filter-bar" style="margin-bottom:1rem">
      <button class="filter-btn active" onclick="adminTab('overview',this)">📊 Overview</button>
      <button class="filter-btn" onclick="adminTab('bookings',this)">📋 All Bookings</button>
      <button class="filter-btn" onclick="adminTab('resources',this)">🛠 Manage Resources</button>
      <button class="filter-btn" onclick="adminTab('users',this)">👥 Members</button>
    </div>

    <!-- Overview / Reports -->
    <div id="admin-overview">
      <div class="card">
        <h3 style="margin-bottom:1rem;font-size:1rem">Top Resources by Bookings</h3>
        <div id="topResourcesChart"></div>
      </div>
    </div>

    <!-- All Bookings -->
    <div id="admin-bookings" style="display:none">
      <div class="tbl-wrap">
        <table id="allBookingsTable">
          <thead><tr><th>ID</th><th>Member</th><th>Resource</th><th>Start</th><th>End</th><th>Cost</th><th>Status</th></tr></thead>
          <tbody id="allBookingsTbody"></tbody>
        </table>
      </div>
    </div>

    <!-- Manage Resources -->
    <div id="admin-resources" style="display:none">
      <div style="display:flex;justify-content:flex-end;margin-bottom:1rem">
        <button class="btn btn-primary" onclick="openAddResourceModal()">+ Add Resource</button>
      </div>
      <div class="tbl-wrap">
        <table>
          <thead><tr><th>Name</th><th>Type</th><th>Capacity</th><th>Rate/hr</th><th>Location</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody id="adminResourcesTbody"></tbody>
        </table>
      </div>
    </div>

    <!-- Members -->
    <div id="admin-users" style="display:none">
      <div class="tbl-wrap">
        <table>
          <thead><tr><th>Name</th><th>Email</th><th>Membership</th><th>Bookings</th><th>Joined</th></tr></thead>
          <tbody id="adminUsersTbody"></tbody>
        </table>
      </div>
    </div>
  </div>

</div>

<!-- ═══ BOOKING MODAL ══════════════════════════════════════════════════════════ -->
<div class="modal-overlay" id="bookModal" style="display:none">
  <div class="modal">
    <div class="modal-header">
      <h2 id="bookModalTitle">Book a Resource</h2>
      <button class="modal-close" onclick="closeModal('bookModal')">✕</button>
    </div>
    <div class="modal-body">
      <div id="bookAlert"></div>
      <div style="display:flex;gap:.8rem;align-items:center;margin-bottom:1rem;padding:.9rem;background:var(--gray-50);border-radius:8px">
        <span id="bookIcon" style="font-size:1.8rem"></span>
        <div>
          <div style="font-weight:700" id="bookResourceName"></div>
          <div style="font-size:.82rem;color:var(--gray-400)" id="bookResourceMeta"></div>
        </div>
      </div>
      <div class="grid-2">
        <div class="form-group">
          <label>Start Date & Time</label>
          <input type="datetime-local" id="bookStart" onchange="calcCost()"/>
        </div>
        <div class="form-group">
          <label>End Date & Time</label>
          <input type="datetime-local" id="bookEnd" onchange="calcCost()"/>
        </div>
      </div>
      <div class="cost-box" id="costBox" style="display:none">
        <span class="label">💷 Estimated Total</span>
        <span class="amount" id="costAmount">£0.00</span>
      </div>
      <p style="font-size:.78rem;color:var(--gray-400);margin-top:.7rem">
        ✅ Payment is simulated for demo purposes. No real card is needed.
      </p>
    </div>
    <div class="modal-footer">
      <button class="btn btn-ghost" onclick="closeModal('bookModal')">Cancel</button>
      <button class="btn btn-primary" onclick="confirmBooking()">Confirm & Pay</button>
    </div>
  </div>
</div>

<!-- ═══ ADD RESOURCE MODAL ═════════════════════════════════════════════════════ -->
<div class="modal-overlay" id="addResourceModal" style="display:none">
  <div class="modal">
    <div class="modal-header">
      <h2>Add New Resource</h2>
      <button class="modal-close" onclick="closeModal('addResourceModal')">✕</button>
    </div>
    <div class="modal-body">
      <div class="form-group"><label>Resource Name</label><input type="text" id="arName" placeholder="e.g. Meeting Room Gamma"/></div>
      <div class="grid-2">
        <div class="form-group"><label>Type</label>
          <select id="arType">
            <option value="1">🪑 Hot Desk</option>
            <option value="2">🏢 Private Office</option>
            <option value="3">📋 Meeting Room</option>
            <option value="4">🎤 Event Space</option>
          </select>
        </div>
        <div class="form-group"><label>Capacity (people)</label><input type="number" id="arCapacity" value="4" min="1"/></div>
      </div>
      <div class="grid-2">
        <div class="form-group"><label>Hourly Rate (£)</label><input type="number" id="arRate" value="25" step="0.50" min="0"/></div>
        <div class="form-group"><label>Location / Floor</label><input type="text" id="arLocation" placeholder="Floor 2"/></div>
      </div>
      <div class="form-group"><label>Description</label><textarea id="arDesc" rows="2" placeholder="Brief description…"></textarea></div>
    </div>
    <div class="modal-footer">
      <button class="btn btn-ghost" onclick="closeModal('addResourceModal')">Cancel</button>
      <button class="btn btn-success" onclick="submitNewResource()">Add Resource</button>
    </div>
  </div>
</div>

<!-- TOAST -->
<div id="toast"></div>

<script>
// ═══════════════════════════════════════════════════════════
//  STATE
// ═══════════════════════════════════════════════════════════
const API = '';
let token = localStorage.getItem('cwsrbs_token') || '';
let currentUser = null;
let resources = [];
let currentFilter = 'all';
let selectedResource = null;
let adminCurrentTab = 'overview';
let allAdminResources = [];

// ═══════════════════════════════════════════════════════════
//  UTILITIES
// ═══════════════════════════════════════════════════════════
async function req(method, url, body){
  const opts = {
    method, headers: {'Content-Type':'application/json'},
    ...(token ? {'headers':{'Content-Type':'application/json','Authorization':'Bearer '+token}} : {})
  };
  // override headers if token
  opts.headers = {'Content-Type':'application/json'};
  if(token) opts.headers['Authorization'] = 'Bearer '+token;
  if(body) opts.body = JSON.stringify(body);
  const r = await fetch(API+url, opts);
  const data = await r.json();
  if(!r.ok) throw data;
  return data;
}

function toast(msg, type='success'){
  const el = document.createElement('div');
  el.className = `toast-msg ${type}`;
  el.textContent = msg;
  document.getElementById('toast').appendChild(el);
  setTimeout(()=>el.remove(), 3500);
}

function fmtDate(dt){
  return new Date(dt).toLocaleString('en-GB',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'});
}
function fmtMoney(n){ return '£'+Number(n).toFixed(2); }

function showAlert(elId, msg, type='error'){
  const el = document.getElementById(elId);
  if(!el) return;
  el.innerHTML = `<div class="alert alert-${type}">${msg}</div>`;
}
function clearAlert(elId){ const el = document.getElementById(elId); if(el) el.innerHTML=''; }

function closeModal(id){ document.getElementById(id).style.display='none'; }

// ═══════════════════════════════════════════════════════════
//  AUTH
// ═══════════════════════════════════════════════════════════
function switchAuthTab(tab){
  document.getElementById('loginForm').style.display    = tab==='login'    ? '' : 'none';
  document.getElementById('registerForm').style.display = tab==='register' ? '' : 'none';
  document.getElementById('tabLogin').classList.toggle('active',    tab==='login');
  document.getElementById('tabRegister').classList.toggle('active', tab==='register');
  clearAlert('authAlert');
}

async function doLogin(){
  clearAlert('authAlert');
  try{
    const d = await req('POST','/api/auth/login',{
      email:    document.getElementById('loginEmail').value,
      password: document.getElementById('loginPassword').value
    });
    token = d.token;
    localStorage.setItem('cwsrbs_token', token);
    currentUser = d.user;
    enterApp();
  } catch(e){ showAlert('authAlert', e.error||'Login failed'); }
}

async function doRegister(){
  clearAlert('authAlert');
  try{
    const d = await req('POST','/api/auth/register',{
      first_name: document.getElementById('regFirst').value,
      last_name:  document.getElementById('regLast').value,
      email:      document.getElementById('regEmail').value,
      password:   document.getElementById('regPass').value,
    });
    token = d.token;
    localStorage.setItem('cwsrbs_token', token);
    currentUser = d.user;
    enterApp();
  } catch(e){ showAlert('authAlert', e.error||'Registration failed'); }
}

function logout(){
  token=''; currentUser=null;
  localStorage.removeItem('cwsrbs_token');
  document.getElementById('authWrap').style.display='flex';
  document.getElementById('appShell').style.display='none';
}

async function enterApp(){
  document.getElementById('authWrap').style.display='none';
  document.getElementById('appShell').style.display='block';
  document.getElementById('navUsername').textContent =
    `👤 ${currentUser.first_name} ${currentUser.last_name}`;
  if(currentUser.role==='admin'){
    document.getElementById('navAdmin').style.display='';
  }
  showPage('resources');
}

// ═══════════════════════════════════════════════════════════
//  NAV / PAGES
// ═══════════════════════════════════════════════════════════
function showPage(name){
  document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
  document.querySelectorAll('.nav-link').forEach(l=>l.classList.remove('active'));
  document.getElementById('pg-'+name).classList.add('active');
  const link = Array.from(document.querySelectorAll('.nav-link'))
    .find(l=>l.getAttribute('onclick')&&l.getAttribute('onclick').includes(name));
  if(link) link.classList.add('active');

  if(name==='resources') loadResources();
  if(name==='myBookings') loadMyBookings();
  if(name==='admin') loadAdmin();
}

// ═══════════════════════════════════════════════════════════
//  RESOURCES
// ═══════════════════════════════════════════════════════════
async function loadResources(){
  try{
    resources = await req('GET','/api/resources');
    // Build type filters
    const types = [...new Map(resources.map(r=>[r.type_id,{id:r.type_id,name:r.type_name,icon:r.icon}])).values()];
    const fb = document.getElementById('typeFilters');
    fb.innerHTML = `<button class="filter-btn active" onclick="setFilter('all',this)">All</button>`;
    types.forEach(t=>{
      const b = document.createElement('button');
      b.className='filter-btn';
      b.textContent=`${t.icon} ${t.name}`;
      b.onclick=function(){ setFilter(t.id, this); };
      fb.appendChild(b);
    });
    renderResources();
  } catch(e){ console.error(e); }
}

function setFilter(id, btn){
  currentFilter = id;
  document.querySelectorAll('.filter-btn').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active');
  renderResources();
}

function renderResources(){
  const q = document.getElementById('searchBox').value.toLowerCase();
  const grid = document.getElementById('resourceGrid');
  const filtered = resources.filter(r=>{
    const matchType = currentFilter==='all' || r.type_id==currentFilter;
    const matchSearch = !q || r.name.toLowerCase().includes(q) || r.location.toLowerCase().includes(q);
    return matchType && matchSearch;
  });
  if(!filtered.length){
    grid.innerHTML=`<div class="empty"><div class="emoji">🔍</div><p>No resources match your search</p></div>`;
    return;
  }
  grid.innerHTML = filtered.map(r=>`
    <div class="resource-card" onclick="openBookModal(${r.id})">
      <div class="resource-card-top">
        <div class="resource-icon">${r.icon}</div>
        <div class="resource-info">
          <div class="type">${r.type_name}</div>
          <h3>${r.name}</h3>
          <p style="font-size:.82rem;color:var(--gray-600);margin-top:.3rem">${r.description||''}</p>
        </div>
      </div>
      <div class="resource-card-bottom">
        <div class="resource-meta">
          <span>👤 ${r.capacity} ${r.capacity===1?'person':'people'}</span> &nbsp;
          <span>📍 ${r.location}</span>
        </div>
        <div class="resource-rate">${fmtMoney(r.hourly_rate)}<span style="font-size:.72rem;font-weight:400">/hr</span></div>
      </div>
    </div>
  `).join('');
}

// ═══════════════════════════════════════════════════════════
//  BOOKING MODAL
// ═══════════════════════════════════════════════════════════
function openBookModal(rid){
  selectedResource = resources.find(r=>r.id===rid);
  if(!selectedResource) return;
  clearAlert('bookAlert');
  document.getElementById('bookModalTitle').textContent = 'Book: '+selectedResource.name;
  document.getElementById('bookIcon').textContent = selectedResource.icon;
  document.getElementById('bookResourceName').textContent = selectedResource.name;
  document.getElementById('bookResourceMeta').textContent =
    `📍 ${selectedResource.location}  ·  👤 Up to ${selectedResource.capacity}  ·  ${fmtMoney(selectedResource.hourly_rate)}/hr`;

  // Default: next working hour
  const now = new Date(); now.setMinutes(0,0,0);
  now.setHours(now.getHours()+1);
  const end = new Date(now); end.setHours(end.getHours()+2);
  const toLocal = d => new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
  document.getElementById('bookStart').value = toLocal(now);
  document.getElementById('bookEnd').value   = toLocal(end);
  calcCost();

  document.getElementById('bookModal').style.display='flex';
}

function calcCost(){
  const s = document.getElementById('bookStart').value;
  const e = document.getElementById('bookEnd').value;
  const box = document.getElementById('costBox');
  if(!s||!e||!selectedResource){ box.style.display='none'; return; }
  const hours = (new Date(e)-new Date(s))/3600000;
  if(hours<=0){ box.style.display='none'; return; }
  const cost = (selectedResource.hourly_rate * hours).toFixed(2);
  document.getElementById('costAmount').textContent = `£${cost}`;
  box.style.display='flex';
}

async function confirmBooking(){
  clearAlert('bookAlert');
  const start = document.getElementById('bookStart').value;
  const end   = document.getElementById('bookEnd').value;
  if(!start||!end){ showAlert('bookAlert','Please select start and end times'); return; }
  try{
    await req('POST','/api/bookings',{
      resource_id: selectedResource.id,
      start_dt: start, end_dt: end
    });
    closeModal('bookModal');
    toast(`✅ Booking confirmed for ${selectedResource.name}!`);
  } catch(e){ showAlert('bookAlert', e.error||'Booking failed'); }
}

// ═══════════════════════════════════════════════════════════
//  MY BOOKINGS
// ═══════════════════════════════════════════════════════════
async function loadMyBookings(){
  const el = document.getElementById('bookingList');
  el.innerHTML='<div class="spinner"></div>';
  try{
    const bks = await req('GET','/api/bookings');
    if(!bks.length){
      el.innerHTML=`<div class="empty"><div class="emoji">📅</div><p>No bookings yet. <a href="#" onclick="showPage('resources')">Browse resources →</a></p></div>`;
      return;
    }
    el.innerHTML = bks.map(b=>{
      const badge = b.status==='confirmed'
        ? '<span class="badge badge-green">✓ Confirmed</span>'
        : '<span class="badge badge-red">✕ Cancelled</span>';
      const btn   = b.status==='confirmed'
        ? `<button class="btn btn-danger" style="font-size:.8rem;padding:.4rem .9rem" onclick="cancelBooking(${b.id})">Cancel</button>` : '';
      return `<div class="booking-item">
        <div class="booking-icon">${b.icon}</div>
        <div class="booking-details">
          <h3>${b.resource_name} <span style="font-size:.78rem;color:var(--gray-400)">#BK-${String(b.id).padStart(4,'0')}</span></h3>
          <p>📍 ${b.location}</p>
          <p>🕐 ${fmtDate(b.start_dt)} → ${fmtDate(b.end_dt)}</p>
          <p style="margin-top:.4rem">${badge} &nbsp; <strong>${fmtMoney(b.total_cost)}</strong></p>
        </div>
        <div class="booking-actions">${btn}</div>
      </div>`;
    }).join('');
  } catch(e){ el.innerHTML='<p>Failed to load bookings</p>'; }
}

async function cancelBooking(id){
  if(!confirm('Cancel this booking?')) return;
  try{
    await req('DELETE',`/api/bookings/${id}`);
    toast('Booking cancelled','');
    loadMyBookings();
  } catch(e){ toast(e.error||'Failed','error'); }
}

// ═══════════════════════════════════════════════════════════
//  ADMIN
// ═══════════════════════════════════════════════════════════
async function loadAdmin(){
  try{
    const rep = await req('GET','/api/admin/reports');
    document.getElementById('statsGrid').innerHTML = `
      <div class="stat-card"><div class="stat-icon blue">📋</div><div><div class="stat-val">${rep.total_bookings}</div><div class="stat-label">Active Bookings</div></div></div>
      <div class="stat-card"><div class="stat-icon green">💷</div><div><div class="stat-val">${fmtMoney(rep.total_revenue)}</div><div class="stat-label">Total Revenue</div></div></div>
      <div class="stat-card"><div class="stat-icon amber">👥</div><div><div class="stat-val">${rep.total_members}</div><div class="stat-label">Members</div></div></div>
    `;
    const maxBk = Math.max(...rep.top_resources.map(r=>r.bookings),1);
    document.getElementById('topResourcesChart').innerHTML =
      rep.top_resources.length
        ? rep.top_resources.map(r=>`
          <div class="chart-bar">
            <span class="chart-label">${r.name}</span>
            <div class="chart-track"><div class="chart-fill" style="width:${(r.bookings/maxBk*100)}%"></div></div>
            <span class="chart-val">${r.bookings} bk</span>
          </div>`).join('')
        : '<p style="color:var(--gray-400);font-size:.9rem">No booking data yet.</p>';
  } catch(e){ console.error(e); }

  await loadAdminBookings();
  await loadAdminResources();
  await loadAdminUsers();
}

async function loadAdminBookings(){
  try{
    const bks = await req('GET','/api/admin/all-bookings');
    document.getElementById('allBookingsTbody').innerHTML = bks.map(b=>`
      <tr>
        <td>#BK-${String(b.id).padStart(4,'0')}</td>
        <td>${b.first_name} ${b.last_name}</td>
        <td>${b.icon} ${b.resource_name}</td>
        <td>${fmtDate(b.start_dt)}</td>
        <td>${fmtDate(b.end_dt)}</td>
        <td>${fmtMoney(b.total_cost)}</td>
        <td>${b.status==='confirmed'
          ? '<span class="badge badge-green">Confirmed</span>'
          : '<span class="badge badge-red">Cancelled</span>'}</td>
      </tr>`).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--gray-400)">No bookings yet</td></tr>';
  } catch(e){}
}

async function loadAdminResources(){
  try{
    const res = await req('GET','/api/resources');
    allAdminResources = res;
    document.getElementById('adminResourcesTbody').innerHTML = res.map(r=>`
      <tr>
        <td>${r.icon} ${r.name}</td>
        <td>${r.type_name}</td>
        <td>${r.capacity}</td>
        <td>${fmtMoney(r.hourly_rate)}</td>
        <td>${r.location}</td>
        <td><span class="badge badge-${r.status==='available'?'green':'amber'}">${r.status}</span></td>
        <td>
          <button class="btn btn-danger" style="font-size:.75rem;padding:.3rem .7rem"
            onclick="deactivateResource(${r.id})">Deactivate</button>
        </td>
      </tr>`).join('');
  } catch(e){}
}

async function loadAdminUsers(){
  try{
    const users = await req('GET','/api/admin/users');
    document.getElementById('adminUsersTbody').innerHTML = users.map(u=>`
      <tr>
        <td>${u.first_name} ${u.last_name} ${u.role==='admin'?'<span class="badge badge-blue">Admin</span>':''}</td>
        <td>${u.email}</td>
        <td><span class="badge badge-${u.membership==='premium'?'amber':'blue'}">${u.membership}</span></td>
        <td>${u.total_bookings}</td>
        <td>${new Date(u.created_at).toLocaleDateString('en-GB')}</td>
      </tr>`).join('');
  } catch(e){}
}

function adminTab(name, btn){
  ['overview','bookings','resources','users'].forEach(t=>{
    document.getElementById('admin-'+t).style.display = t===name ? '' : 'none';
  });
  document.querySelectorAll('.filter-bar .filter-btn').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active');
  adminCurrentTab = name;
}

function openAddResourceModal(){
  document.getElementById('addResourceModal').style.display='flex';
}

async function submitNewResource(){
  try{
    await req('POST','/api/admin/resources',{
      type_id:     parseInt(document.getElementById('arType').value),
      name:        document.getElementById('arName').value,
      capacity:    parseInt(document.getElementById('arCapacity').value),
      hourly_rate: parseFloat(document.getElementById('arRate').value),
      location:    document.getElementById('arLocation').value,
      description: document.getElementById('arDesc').value,
    });
    closeModal('addResourceModal');
    toast('Resource added successfully!');
    loadResources();
    loadAdminResources();
  } catch(e){ toast(e.error||'Failed','error'); }
}

async function deactivateResource(id){
  if(!confirm('Deactivate this resource? It will no longer appear for booking.')) return;
  try{
    await req('DELETE',`/api/admin/resources/${id}`);
    toast('Resource deactivated');
    loadResources();
    loadAdminResources();
  } catch(e){ toast(e.error||'Failed','error'); }
}

// ═══════════════════════════════════════════════════════════
//  INIT – auto-login if token exists
// ═══════════════════════════════════════════════════════════
(async ()=>{
  if(token){
    try{
      currentUser = await req('GET','/api/auth/me');
      enterApp();
    } catch(e){
      token=''; localStorage.removeItem('cwsrbs_token');
    }
  }
})();
</script>
</body>
</html>
"""

@app.route('/')
def index():
    return _HTML, 200, {'Content-Type': 'text/html'}

@app.route('/<path:path>')
def catch_all(path):
    # Let API routes handle /api/* — everything else serves the SPA
    if path.startswith('api/'):
        from flask import abort
        abort(404)
    return _HTML, 200, {'Content-Type': 'text/html'}

# ─── Run ─────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    port = int(os.environ.get('PORT', 5000))
    print(f"\n🚀 CWSRBS running at http://localhost:{port}")
    print("   Admin login:  admin@cwsrbs.com / admin123")
    print("   Demo member:  jane@demo.com / member123\n")
    app.run(debug=True, host='0.0.0.0', port=port)

# ─── Render/Gunicorn compatibility ──────────────────────────────────────────
# When deployed on Render, gunicorn calls `app` directly (not __main__)
# So we must initialise the DB here too.
import os as _os
if _os.environ.get('RENDER'):
    init_db()
