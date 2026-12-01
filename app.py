import os
import secrets
from datetime import datetime
from urllib.parse import urlsplit, urljoin, urlencode
from typing import Optional

from fastapi import (
    FastAPI, Request, HTTPException, Form, File,
    UploadFile, Depends, status
)
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.routing import Match
from jinja2 import pass_context
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from config import Config
from database import get_db, init_db

# Initialize FastAPI application
app = FastAPI(
    title="FindIt: Intelligent Lost & Found System",
    description="An Intelligent Lost and Found Management System with Automated Item Matching for Campuses.",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Session middleware for authenticated cookies & CSRF
app.add_middleware(
    SessionMiddleware,
    secret_key=Config.SECRET_KEY,
    session_cookie="findit_session",
    max_age=14 * 24 * 3600  # 14 days
)

# Mount static directory
STATIC_DIR = os.path.join(Config.BASE_DIR, "static")
os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Jinja2 Templates Engine
TEMPLATES_DIR = os.path.join(Config.BASE_DIR, "templates")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

# --- Template Helpers: Jinja2 Compatibility with url_for and get_flashed_messages ---

orig_url_for = templates.env.globals['url_for']

@pass_context
def custom_url_for(context: dict, name: str, **params):
    """Enhanced url_for compatible with query parameters and Flask-style filename kwargs."""
    request = context.get("request")
    if not request:
        return f"/{name}"
    
    if name == 'static' and 'filename' in params:
        params['path'] = params.pop('filename')

    # Find the target route in app
    route = None
    for r in request.app.routes:
        if getattr(r, 'name', None) == name:
            route = r
            break

    if route and hasattr(route, 'path'):
        path_param_names = set(getattr(route, 'param_convertors', {}).keys())
        path_params = {k: v for k, v in params.items() if k in path_param_names}
        query_params = {k: v for k, v in params.items() if k not in path_param_names and v is not None and v != ''}
        
        url_str = str(request.url_for(name, **path_params))
        if query_params:
            url_str += '?' + urlencode(query_params)
        return url_str

    try:
        return str(orig_url_for(context, name, **params))
    except Exception:
        return f"/{name}"

templates.env.globals['url_for'] = custom_url_for

@pass_context
def get_flashed_messages(context: dict, with_categories: bool = True):
    """Retrieves session flash messages compatible with Jinja2 templates."""
    request = context.get("request")
    if not request or "_flashes" not in request.session:
        return []
    flashes = request.session.pop("_flashes", [])
    if with_categories:
        return flashes
    return [msg for _, msg in flashes]

templates.env.globals['get_flashed_messages'] = get_flashed_messages

def flash(request: Request, message: str, category: str = "cobalt"):
    """Appends a flash message to user's session."""
    if "_flashes" not in request.session:
        request.session["_flashes"] = []
    request.session["_flashes"].append((category, message))

# CSRF Protection
def get_csrf_token(request: Request) -> str:
    if "_csrf_token" not in request.session:
        request.session["_csrf_token"] = secrets.token_hex(32)
    return request.session["_csrf_token"]

def verify_csrf(request: Request, submitted_token: str):
    if getattr(request.app.state, "disable_csrf", False):
        return
    expected = request.session.get("_csrf_token")
    if not expected or not submitted_token or not secrets.compare_digest(submitted_token, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing or invalid. Please refresh the page and try again."
        )

# Open Redirect Protection
def is_safe_url(request: Request, target: str) -> bool:
    if not target:
        return False
    ref_url = urlsplit(str(request.base_url))
    test_url = urlsplit(urljoin(str(request.base_url), target))
    return test_url.scheme in ('http', 'https') and ref_url.netloc == test_url.netloc

# Rate Limiter (sliding window per IP)
RATE_LIMIT_STORE = {}

def is_rate_limited(client_ip: str, max_attempts: int = 10, window_secs: int = 60) -> bool:
    now = datetime.now().timestamp()
    attempts = RATE_LIMIT_STORE.get(client_ip, [])
    attempts = [t for t in attempts if now - t < window_secs]
    if len(attempts) >= max_attempts:
        RATE_LIMIT_STORE[client_ip] = attempts
        return True
    attempts.append(now)
    RATE_LIMIT_STORE[client_ip] = attempts
    return False

# Deep image content inspection using Pillow
async def validate_and_save_image(upload_file: UploadFile, prefix: str = '') -> Optional[str]:
    if not upload_file or not upload_file.filename:
        return None

    filename = secure_filename(upload_file.filename)
    if not ('.' in filename and filename.rsplit('.', 1)[1].lower() in Config.ALLOWED_EXTENSIONS):
        raise ValueError("Invalid file extension. Permitted formats: PNG, JPG, JPEG, WEBP.")

    if upload_file.content_type not in Config.ALLOWED_IMAGE_MIMES:
        raise ValueError(f"Unacceptable MIME type '{upload_file.content_type}'.")

    # Read binary bytes for Pillow inspection
    content = await upload_file.read()
    if len(content) > Config.MAX_CONTENT_LENGTH:
        raise ValueError("File size exceeds 5 MB limit.")

    import io
    from PIL import Image
    try:
        img = Image.open(io.BytesIO(content))
        img.verify()
        if img.format not in Config.ALLOWED_IMAGE_FORMATS:
            raise ValueError(f"Disallowed image format '{img.format}'.")
    except Exception as e:
        raise ValueError(f"File content is not a valid image: {e}")

    timestamp = int(datetime.now().timestamp())
    lead = f"{prefix}_" if prefix else ""
    safe_filename = f"{lead}{timestamp}_{filename}"
    save_path = os.path.join(Config.UPLOAD_FOLDER, safe_filename)
    
    with open(save_path, "wb") as f:
        f.write(content)
        
    return safe_filename

# Template response wrapper injecting global context
def render_template(request: Request, name: str, context: dict = None) -> HTMLResponse:
    ctx = context.copy() if context else {}
    ctx["request"] = request
    request.args = request.query_params

    # Determine endpoint name for active navbar highlighting
    endpoint = None
    for route in request.app.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            endpoint = route.name
            break
    request.endpoint = endpoint

    # Inject global user stats & notification count
    user = None
    unread_notifications = 0
    active_matches_count = 0
    user_id = request.session.get("user_id")

    if user_id:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        user_row = cursor.fetchone()
        if user_row:
            user = dict(user_row)
            cursor.execute("SELECT COUNT(*) AS count FROM notifications WHERE user_id = ? AND is_read = 0", (user_id,))
            unread_notifications = cursor.fetchone()['count']

            cursor.execute("""
                SELECT COUNT(DISTINCT m.id) AS count 
                FROM matches m
                JOIN items lost ON m.lost_item_id = lost.id
                JOIN items found ON m.found_item_id = found.id
                WHERE (lost.user_id = ? OR found.user_id = ?) AND m.status = 'pending'
            """, (user_id, user_id))
            active_matches_count = cursor.fetchone()['count']
        conn.close()

    ctx["current_user"] = user
    ctx["unread_notifications"] = unread_notifications
    ctx["active_matches_count"] = active_matches_count
    ctx["csrf_token"] = get_csrf_token(request)
    ctx["now"] = datetime.now()
    ctx["session"] = request.session

    return templates.TemplateResponse(request, name, ctx)

def get_current_user(request: Request):
    user_id = request.session.get("user_id")
    if not user_id:
        flash(request, "Please sign in to access this page.", "amber")
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": f"/login?next={request.url.path}"}
        )
    return user_id

# Exception handler for 303 redirects raised by dependencies
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    if exc.status_code == status.HTTP_303_SEE_OTHER and "Location" in exc.headers:
        return RedirectResponse(url=exc.headers["Location"], status_code=status.HTTP_303_SEE_OTHER)
    if exc.status_code == status.HTTP_403_FORBIDDEN:
        return HTMLResponse(content=f"<h3>Forbidden: {exc.detail}</h3>", status_code=403)
    return HTMLResponse(content=f"<h3>Error {exc.status_code}: {exc.detail}</h3>", status_code=exc.status_code)

# --- ROUTES ---

@app.get("/", name="index", response_class=HTMLResponse)
async def index(
    request: Request,
    q: Optional[str] = "",
    type: Optional[str] = "all",
    category: Optional[str] = "all",
    location: Optional[str] = "all"
):
    query = (q or "").strip()
    report_type = type or "all"
    selected_category = category or "all"
    selected_location = location or "all"

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) AS total FROM items")
    total_items = cursor.fetchone()['total']

    cursor.execute("SELECT COUNT(*) AS recovered FROM items WHERE status = 'recovered'")
    total_recovered = cursor.fetchone()['recovered']

    recovery_rate = round((total_recovered / total_items * 100), 1) if total_items > 0 else 0.0

    sql = "SELECT items.*, users.name as reporter_name FROM items JOIN users ON items.user_id = users.id WHERE 1=1"
    params = []

    if report_type in ['lost', 'found']:
        sql += " AND items.report_type = ?"
        params.append(report_type)

    if selected_category != 'all' and selected_category:
        sql += " AND items.category = ?"
        params.append(selected_category)

    if selected_location != 'all' and selected_location:
        sql += " AND items.location LIKE ?"
        params.append(f"%{selected_location}%")

    if query:
        sql += " AND (items.title LIKE ? OR items.description LIKE ? OR items.location LIKE ?)"
        query_param = f"%{query}%"
        params.extend([query_param, query_param, query_param])

    sql += " ORDER BY items.created_at DESC"
    cursor.execute(sql, params)
    items = [dict(row) for row in cursor.fetchall()]

    top_match = None
    user_id = request.session.get("user_id")
    if user_id:
        cursor.execute("""
            SELECT m.*, 
                   lost.title as lost_title, lost.location as lost_location, lost.event_date as lost_date, lost.user_id as lost_user_id,
                   found.title as found_title, found.location as found_location, found.event_date as found_date, found.user_id as found_user_id
            FROM matches m
            JOIN items lost ON m.lost_item_id = lost.id
            JOIN items found ON m.found_item_id = found.id
            WHERE (lost.user_id = ? OR found.user_id = ?) AND m.status = 'pending'
            ORDER BY m.score DESC LIMIT 1
        """, (user_id, user_id))
        match_row = cursor.fetchone()
        if match_row:
            top_match = dict(match_row)
            top_match['percentage'] = round(top_match['score'] * 100, 1)

    conn.close()

    return render_template(
        request,
        "index.html",
        {
            "items": items,
            "total_items": total_items,
            "total_recovered": total_recovered,
            "recovery_rate": recovery_rate,
            "top_match": top_match,
            "selected_type": report_type,
            "selected_category": selected_category,
            "search_query": query
        }
    )

@app.get("/register", name="register", response_class=HTMLResponse)
async def register_page(request: Request):
    return render_template(request, "register.html")

@app.post("/register", response_class=HTMLResponse)
async def register_submit(
    request: Request,
    csrf_token: str = Form(""),
    name: str = Form(""),
    email: str = Form(""),
    password: str = Form(""),
    role: str = Form("owner")
):
    verify_csrf(request, csrf_token)

    client_ip = request.client.host if request.client else "unknown"
    if is_rate_limited(f"reg_{client_ip}", max_attempts=Config.RATE_LIMIT_LOGIN_MAX):
        flash(request, "Too many registration attempts. Please wait a minute.", "crimson")
        return render_template(request, "register.html"), 429

    clean_name = name.strip()
    clean_email = email.strip().lower()
    clean_role = role.strip().lower() if role.strip().lower() in Config.ALLOWED_ROLES else "owner"

    if not clean_name or not clean_email or not password:
        flash(request, "Please fill in all required fields.", "crimson")
        return render_template(request, "register.html", {"name": clean_name, "email": clean_email, "role": clean_role})

    if len(password) < 6:
        flash(request, "Password must be at least 6 characters.", "crimson")
        return render_template(request, "register.html", {"name": clean_name, "email": clean_email, "role": clean_role})

    password_hash = generate_password_hash(password, method='pbkdf2:sha256')
    conn = get_db()
    try:
        conn.execute("""
            INSERT INTO users (name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
        """, (clean_name, clean_email, password_hash, clean_role))
        conn.commit()
        flash(request, "Account created successfully! Please sign in.", "emerald")
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    except Exception:
        flash(request, "An account with this email address already exists.", "crimson")
        return render_template(request, "register.html", {"name": clean_name, "email": clean_email, "role": clean_role})
    finally:
        conn.close()

@app.get("/login", name="login", response_class=HTMLResponse)
async def login_page(request: Request):
    return render_template(request, "login.html")

@app.post("/login", response_class=HTMLResponse)
async def login_submit(
    request: Request,
    csrf_token: str = Form(""),
    email: str = Form(""),
    password: str = Form(""),
    next: Optional[str] = None
):
    verify_csrf(request, csrf_token)

    client_ip = request.client.host if request.client else "unknown"
    if is_rate_limited(f"login_{client_ip}", max_attempts=Config.RATE_LIMIT_LOGIN_MAX):
        flash(request, "Too many login attempts. Please wait a minute.", "crimson")
        return render_template(request, "login.html"), 429

    clean_email = email.strip().lower()
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE email = ?", (clean_email,))
    user = cursor.fetchone()
    conn.close()

    if user and check_password_hash(user['password_hash'], password):
        request.session['user_id'] = user['id']
        request.session['user_name'] = user['name']
        request.session['user_role'] = user['role']
        request.session['user_email'] = user['email']
        flash(request, f"Welcome back, {user['name']}!", "emerald")

        next_url = request.query_params.get("next") or next
        if next_url and is_safe_url(request, next_url):
            return RedirectResponse(url=next_url, status_code=status.HTTP_303_SEE_OTHER)
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    else:
        flash(request, "Invalid email or password. Please try again.", "crimson")
        return render_template(request, "login.html")

@app.get("/logout", name="logout")
async def logout(request: Request):
    request.session.clear()
    flash(request, "You have been signed out.", "cobalt")
    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

@app.get("/report", name="report_item", response_class=HTMLResponse)
async def report_page(request: Request, type: Optional[str] = "lost"):
    get_current_user(request)
    return render_template(request, "report.html", {"initial_type": type or "lost"})

@app.post("/report", response_class=HTMLResponse)
async def report_submit(
    request: Request,
    csrf_token: str = Form(""),
    report_type: str = Form("lost"),
    title: str = Form(""),
    category: str = Form(""),
    description: str = Form(""),
    location: str = Form(""),
    event_date: str = Form(""),
    image: Optional[UploadFile] = File(None)
):
    user_id = get_current_user(request)
    verify_csrf(request, csrf_token)

    clean_title = title.strip()
    clean_cat = category.strip()
    clean_desc = description.strip()
    clean_loc = location.strip()
    clean_date = event_date.strip()

    if not clean_title or not clean_cat or not clean_desc or not clean_loc or not clean_date:
        flash(request, "Please fill in all required fields.", "crimson")
        return render_template(request, "report.html", {"initial_type": report_type})

    image_filename = None
    if image and image.filename:
        try:
            image_filename = await validate_and_save_image(image, prefix="item")
        except ValueError as e:
            flash(request, f"Image upload rejected: {e}", "crimson")
            return render_template(request, "report.html", {"initial_type": report_type})

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO items (user_id, report_type, title, category, description, location, event_date, image_path, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open')
    """, (user_id, report_type, clean_title, clean_cat, clean_desc, clean_loc, clean_date, image_filename))
    conn.commit()
    new_item_id = cursor.lastrowid
    conn.close()

    from matching import run_matching_for_item
    matches = run_matching_for_item(new_item_id)
    if matches:
        strong_matches = [m for m in matches if m['is_strong']]
        if strong_matches:
            flash(request, f"Report logged! High-confidence match detected ({strong_matches[0]['percentage']}%).", "emerald")
            return RedirectResponse(url="/matches", status_code=status.HTTP_303_SEE_OTHER)
        else:
            flash(request, f"Report logged! Found {len(matches)} potential match candidate(s).", "cobalt")
            return RedirectResponse(url="/matches", status_code=status.HTTP_303_SEE_OTHER)

    flash(request, "Report registered in campus registry. You will be alerted upon matches!", "emerald")
    return RedirectResponse(url=f"/item/{new_item_id}", status_code=status.HTTP_303_SEE_OTHER)

@app.get("/item/{item_id}", name="item_detail", response_class=HTMLResponse)
async def item_detail(request: Request, item_id: int):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT items.*, users.name as reporter_name, users.email as reporter_email 
        FROM items JOIN users ON items.user_id = users.id 
        WHERE items.id = ?
    """, (item_id,))
    item = cursor.fetchone()

    if not item:
        conn.close()
        flash(request, "Item not found.", "crimson")
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

    item_dict = dict(item)

    cursor.execute("""
        SELECT m.*, 
               cand.id as cand_id, cand.title as cand_title, cand.category as cand_category,
               cand.location as cand_location, cand.event_date as cand_date, cand.description as cand_desc,
               cand.image_path as cand_image
        FROM matches m
        JOIN items cand ON (
            CASE WHEN ? = 'lost' THEN m.found_item_id = cand.id ELSE m.lost_item_id = cand.id END
        )
        WHERE (m.lost_item_id = ? OR m.found_item_id = ?)
        ORDER BY m.score DESC
    """, (item_dict['report_type'], item_id, item_id))
    matches_raw = cursor.fetchall()
    
    matches = []
    for m in matches_raw:
        m_dict = dict(m)
        m_dict['percentage'] = round(m_dict['score'] * 100, 1)
        matches.append(m_dict)

    cursor.execute("""
        SELECT c.*, u.name as claimant_name, u.email as claimant_email
        FROM claims c
        JOIN users u ON c.claimant_id = u.id
        WHERE c.item_id = ?
        ORDER BY c.created_at DESC
    """, (item_id,))
    claims = [dict(c) for c in cursor.fetchall()]

    conn.close()
    return render_template(request, "item_detail.html", {"item": item_dict, "matches": matches, "claims": claims})

@app.post("/item/{item_id}/status")
async def update_item_status(
    request: Request,
    item_id: int,
    csrf_token: str = Form(""),
    status_val: str = Form("", alias="status")
):
    user_id = get_current_user(request)
    verify_csrf(request, csrf_token)

    raw_status = status_val.strip().lower()
    if raw_status not in Config.ALLOWED_ITEM_STATUSES:
        flash(request, f"Invalid status '{raw_status}'. Allowed: {', '.join(Config.ALLOWED_ITEM_STATUSES)}", "crimson")
        return RedirectResponse(url=f"/item/{item_id}", status_code=status.HTTP_303_SEE_OTHER)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM items WHERE id = ?", (item_id,))
    item = cursor.fetchone()

    if not item:
        conn.close()
        flash(request, "Item not found.", "crimson")
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

    if item['user_id'] != user_id and request.session.get('user_role') != 'admin':
        conn.close()
        flash(request, "Unauthorized to update this item.", "crimson")
        return RedirectResponse(url=f"/item/{item_id}", status_code=status.HTTP_303_SEE_OTHER)

    cursor.execute("UPDATE items SET status = ? WHERE id = ?", (raw_status, item_id))
    conn.commit()
    conn.close()

    flash(request, f"Item status updated to {raw_status.capitalize()}.", "emerald")
    return RedirectResponse(url=f"/item/{item_id}", status_code=status.HTTP_303_SEE_OTHER)

@app.post("/claim/{item_id}")
async def submit_claim(
    request: Request,
    item_id: int,
    csrf_token: str = Form(""),
    proof_text: str = Form(""),
    proof_image: Optional[UploadFile] = File(None)
):
    user_id = get_current_user(request)
    verify_csrf(request, csrf_token)

    clean_proof = proof_text.strip()
    if not clean_proof:
        flash(request, "Please provide verification details or identifying marks.", "crimson")
        return RedirectResponse(url=f"/item/{item_id}", status_code=status.HTTP_303_SEE_OTHER)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM items WHERE id = ?", (item_id,))
    item = cursor.fetchone()

    if not item or item['report_type'] != 'found':
        conn.close()
        flash(request, "Claims can only be filed against found items.", "crimson")
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

    if item['user_id'] == user_id:
        conn.close()
        flash(request, "You cannot claim an item you reported found.", "amber")
        return RedirectResponse(url=f"/item/{item_id}", status_code=status.HTTP_303_SEE_OTHER)

    proof_image_filename = None
    if proof_image and proof_image.filename:
        try:
            proof_image_filename = await validate_and_save_image(proof_image, prefix="proof")
        except ValueError as e:
            conn.close()
            flash(request, f"Proof image rejected: {e}", "crimson")
            return RedirectResponse(url=f"/item/{item_id}", status_code=status.HTTP_303_SEE_OTHER)

    cursor.execute("""
        INSERT INTO claims (item_id, claimant_id, proof_text, proof_image, status)
        VALUES (?, ?, ?, ?, 'pending')
    """, (item_id, user_id, clean_proof, proof_image_filename))
    
    cursor.execute("UPDATE items SET status = 'claimed' WHERE id = ?", (item_id,))

    claimant_name = request.session.get('user_name', 'A user')
    notif_msg = f"{claimant_name} submitted an ownership claim with verification proof on your found item: '{item['title']}'."
    cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?, ?)", (item['user_id'], notif_msg))

    conn.commit()
    conn.close()

    flash(request, "Ownership claim submitted! Finder has been notified to review your verification proof.", "emerald")
    return RedirectResponse(url="/claims", status_code=status.HTTP_303_SEE_OTHER)

@app.get("/claims", name="claims_management", response_class=HTMLResponse)
async def claims_management(request: Request):
    user_id = get_current_user(request)
    conn = get_db()
    cursor = conn.cursor()

    is_admin = request.session.get('user_role') == 'admin'

    if is_admin:
        cursor.execute("""
            SELECT c.*, i.title as item_title, i.category as item_category, i.location as item_location,
                   u_claim.name as claimant_name, u_claim.email as claimant_email,
                   u_find.name as finder_name, u_find.email as finder_email
            FROM claims c
            JOIN items i ON c.item_id = i.id
            JOIN users u_claim ON c.claimant_id = u_claim.id
            JOIN users u_find ON i.user_id = u_find.id
            ORDER BY c.created_at DESC
        """)
        claims_to_review = [dict(c) for c in cursor.fetchall()]
        my_claims = []
    else:
        cursor.execute("""
            SELECT c.*, i.title as item_title, i.category as item_category, i.location as item_location,
                   u_claim.name as claimant_name, u_claim.email as claimant_email
            FROM claims c
            JOIN items i ON c.item_id = i.id
            JOIN users u_claim ON c.claimant_id = u_claim.id
            WHERE i.user_id = ?
            ORDER BY c.created_at DESC
        """, (user_id,))
        claims_to_review = [dict(c) for c in cursor.fetchall()]

        cursor.execute("""
            SELECT c.*, i.title as item_title, i.category as item_category, i.location as item_location,
                   u_find.name as finder_name
            FROM claims c
            JOIN items i ON c.item_id = i.id
            JOIN users u_find ON i.user_id = u_find.id
            WHERE c.claimant_id = ?
            ORDER BY c.created_at DESC
        """, (user_id,))
        my_claims = [dict(c) for c in cursor.fetchall()]

    conn.close()
    return render_template(request, "claims.html", {"claims_to_review": claims_to_review, "my_claims": my_claims, "is_admin": is_admin})

@app.post("/claim/{claim_id}/action")
async def claim_action(
    request: Request,
    claim_id: int,
    csrf_token: str = Form(""),
    action: str = Form("")
):
    user_id = get_current_user(request)
    verify_csrf(request, csrf_token)

    clean_action = action.strip().lower()
    if clean_action not in ('approve', 'reject'):
        flash(request, "Invalid claim action.", "crimson")
        return RedirectResponse(url="/claims", status_code=status.HTTP_303_SEE_OTHER)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT c.*, i.user_id as finder_id, i.title as item_title
        FROM claims c
        JOIN items i ON c.item_id = i.id
        WHERE c.id = ?
    """, (claim_id,))
    claim = cursor.fetchone()

    if not claim:
        conn.close()
        flash(request, "Claim not found.", "crimson")
        return RedirectResponse(url="/claims", status_code=status.HTTP_303_SEE_OTHER)

    if claim['finder_id'] != user_id and request.session.get('user_role') != 'admin':
        conn.close()
        flash(request, "Unauthorized to review this claim.", "crimson")
        return RedirectResponse(url="/claims", status_code=status.HTTP_303_SEE_OTHER)

    if clean_action == 'approve':
        cursor.execute("UPDATE claims SET status = 'approved' WHERE id = ?", (claim_id,))
        cursor.execute("UPDATE items SET status = 'recovered' WHERE id = ?", (claim['item_id'],))
        notif_msg = f"Your claim for '{claim['item_title']}' has been APPROVED! Please arrange handoff with finder."
        cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?, ?)", (claim['claimant_id'], notif_msg))
        flash(request, "Claim approved! Item is now marked as Recovered.", "emerald")
    else:
        cursor.execute("UPDATE claims SET status = 'rejected' WHERE id = ?", (claim_id,))
        cursor.execute("UPDATE items SET status = 'open' WHERE id = ?", (claim['item_id'],))
        notif_msg = f"Your claim for '{claim['item_title']}' was not verified by the finder. The item remains open."
        cursor.execute("INSERT INTO notifications (user_id, message) VALUES (?, ?)", (claim['claimant_id'], notif_msg))
        flash(request, "Claim rejected. Item returned to open status.", "amber")

    conn.commit()
    conn.close()
    return RedirectResponse(url="/claims", status_code=status.HTTP_303_SEE_OTHER)

@app.get("/matches", name="matches_center", response_class=HTMLResponse)
async def matches_center(request: Request):
    user_id = get_current_user(request)
    conn = get_db()
    cursor = conn.cursor()

    is_admin = request.session.get('user_role') == 'admin'

    if is_admin:
        cursor.execute("""
            SELECT m.*, 
                   lost.title as lost_title, lost.category as lost_category, lost.location as lost_location, lost.event_date as lost_date, lost.description as lost_desc,
                   found.title as found_title, found.category as found_category, found.location as found_location, found.event_date as found_date, found.description as found_desc,
                   u_lost.name as owner_name, u_found.name as finder_name
            FROM matches m
            JOIN items lost ON m.lost_item_id = lost.id
            JOIN items found ON m.found_item_id = found.id
            JOIN users u_lost ON lost.user_id = u_lost.id
            JOIN users u_found ON found.user_id = u_found.id
            ORDER BY m.score DESC
        """)
    else:
        cursor.execute("""
            SELECT m.*, 
                   lost.title as lost_title, lost.category as lost_category, lost.location as lost_location, lost.event_date as lost_date, lost.description as lost_desc,
                   found.title as found_title, found.category as found_category, found.location as found_location, found.event_date as found_date, found.description as found_desc,
                   u_lost.name as owner_name, u_found.name as finder_name
            FROM matches m
            JOIN items lost ON m.lost_item_id = lost.id
            JOIN items found ON m.found_item_id = found.id
            JOIN users u_lost ON lost.user_id = u_lost.id
            JOIN users u_found ON found.user_id = u_found.id
            WHERE lost.user_id = ? OR found.user_id = ?
            ORDER BY m.score DESC
        """, (user_id, user_id))

    raw_matches = cursor.fetchall()
    matches = []
    
    from matching import evaluate_pair
    for row in raw_matches:
        m = dict(row)
        m['percentage'] = round(m['score'] * 100, 1)
        m['is_strong'] = m['score'] >= Config.THRESHOLD_STRONG

        pair_eval = evaluate_pair({
            'title': m['lost_title'],
            'category': m['lost_category'],
            'description': m['lost_desc'],
            'location': m['lost_location'],
            'event_date': m['lost_date']
        }, {
            'title': m['found_title'],
            'category': m['found_category'],
            'description': m['found_desc'],
            'location': m['found_location'],
            'event_date': m['found_date']
        })
        m['breakdown'] = pair_eval['breakdown']
        matches.append(m)

    conn.close()
    return render_template(request, "matches.html", {"matches": matches, "is_admin": is_admin})

@app.get("/analytics", name="analytics_dashboard", response_class=HTMLResponse)
async def analytics_dashboard(request: Request):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) AS total FROM items WHERE report_type = 'lost'")
    total_lost = cursor.fetchone()['total']

    cursor.execute("SELECT COUNT(*) AS total FROM items WHERE report_type = 'found'")
    total_found = cursor.fetchone()['total']

    cursor.execute("SELECT COUNT(*) AS total FROM items WHERE status = 'recovered'")
    total_recovered = cursor.fetchone()['total']

    cursor.execute("SELECT COUNT(*) AS total FROM matches")
    total_matches = cursor.fetchone()['total']

    recovery_rate = round((total_recovered / (total_lost + total_found) * 100), 1) if (total_lost + total_found) > 0 else 0.0

    cursor.execute("""
        SELECT category, COUNT(*) as count 
        FROM items 
        WHERE report_type = 'lost' 
        GROUP BY category 
        ORDER BY count DESC
    """)
    category_counts = [dict(r) for r in cursor.fetchall()]

    cursor.execute("""
        SELECT location, COUNT(*) as count 
        FROM items 
        GROUP BY location 
        ORDER BY count DESC LIMIT 8
    """)
    location_counts = [dict(r) for r in cursor.fetchall()]

    conn.close()
    return render_template(
        request,
        "analytics.html",
        {
            "total_lost": total_lost,
            "total_found": total_found,
            "total_recovered": total_recovered,
            "total_matches": total_matches,
            "recovery_rate": recovery_rate,
            "category_counts": category_counts,
            "location_counts": location_counts
        }
    )

@app.get("/notifications", name="notifications", response_class=HTMLResponse)
async def notifications(request: Request):
    user_id = get_current_user(request)
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM notifications 
        WHERE user_id = ? 
        ORDER BY created_at DESC
    """, (user_id,))
    notifs = [dict(n) for n in cursor.fetchall()]

    cursor.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

    return render_template(request, "notifications.html", {"notifications": notifs})

if __name__ == "__main__":
    import uvicorn
    init_db()
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("DEBUG", "False").lower() in ("true", "1")
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=debug_mode)
