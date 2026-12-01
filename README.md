# FindIt: Intelligent Lost & Found System
> **An Intelligent Lost & Found Management System with Automated Item Matching for Campuses.**  
> *Developed for KSVCEM B.Tech 5th Semester Mini Project.*  
> Built strictly in accordance with the **Product Requirements Document (PRD)** using **FastAPI**, **Starlette**, **Uvicorn**, **SQLite**, **Scikit-learn**, and the confirmed **Swiss Civic Utility on Oatmeal Canvas** design system.

---

## 📋 Table of Contents
- [Project Overview](#-project-overview)
- [System Architecture & Tech Stack](#-system-architecture--tech-stack)
- [Core Features & PRD Alignment](#-core-features--prd-alignment)
- [Intelligent Matching Engine](#-intelligent-matching-engine-prd-section-4)
- [Security Architecture & Hardening](#-security-architecture--hardening)
- [UI & Mobile Responsiveness](#-ui--mobile-responsiveness)
- [Directory Structure](#-directory-structure)
- [Quick Start Guide](#-quick-start-guide)
- [Automated Testing Suite](#-automated-testing-suite)
- [Pre-Seeded Demo Accounts](#-pre-seeded-demo-accounts)
- [API Documentation (Swagger / ReDoc)](#-api-documentation)
- [Production Deployment](#-production-deployment)

---

## 🎯 Project Overview
In typical educational institutions, lost-and-found management is fragmented across physical custodian desks, WhatsApp chat groups, and physical bulletin boards. This causes low item recovery rates, high manual coordination overhead, and identity verification risks during returns.

**FindIt** resolves these bottlenecks by providing:
1. **Centralized Digital Registry:** Structured logging of lost and found items with photographic evidence and categorical indexing.
2. **Automated Intelligent Matching:** A multi-attribute scoring engine combining Natural Language Processing (TF-IDF + Cosine Similarity), campus zone spatial clustering, and directional time decay to automatically connect owners with finders.
3. **Fraud-Resistant Claim Verification:** Requiring detailed proof-of-ownership descriptions and optional historic/identifying proof photographs before an item is marked as recovered.
4. **Real-Time Notification Dispatch:** Alerting users instantly when high-confidence matches are discovered or when claims are lodged/approved.

---

## 🛠️ System Architecture & Tech Stack

| Layer | Technologies | Description |
| :--- | :--- | :--- |
| **Backend Framework** | **FastAPI** (v0.110+) | High-performance asynchronous ASGI web framework. |
| **Server Engine** | **Uvicorn** (v0.28+) | Lightning-fast ASGI production web server. |
| **Session & Security** | **Starlette SessionMiddleware** | Encrypted client-side session cookies with CSRF token generation. |
| **Database** | **SQLite3** | Relational storage with foreign key constraints and transaction integrity. |
| **Matching & AI** | **Scikit-learn**, **NumPy**, **Difflib** | TF-IDF Vectorization, Cosine Similarity, and spatial clustering algorithms. |
| **Image Processing** | **Pillow (PIL)** | Deep binary header validation and MIME inspection for file uploads. |
| **Templating** | **Jinja2** | Server-side rendering with custom URL routing and session flash messaging. |
| **Frontend Styling** | **CSS3 Modern Variables** | Swiss Civic Utility on Tactile Oatmeal Canvas (`#F4F1EA`) with 28px civic grid backdrop. |
| **Interactivity** | **Vanilla JavaScript (ES6)** | Touch-friendly mobile dropdown navigation and client-side validation. |

---

## ⚡ Core Features & PRD Alignment

1. **Item Logging & Classification (`/report`):**
   * Report items as **Lost** or **Found**.
   * Inputs: Title, Category (Electronics, Stationery, Books, Wallets, IDs, Accessories), Description, Campus Location, Date, and Image Upload.
   * Deep file inspection via Pillow rejects malicious scripts disguised as images.

2. **Automated Match Discovery (`/matches`):**
   * Automated matching runs immediately upon item submission.
   * Categorized into **Strong Matches** ($\ge 80\%$) and **Possible Matches** ($60\% - 79\%$).
   * Interactive matching center with side-by-side attribute comparisons.

3. **Ownership Claim Verification (`/claim/{item_id}`):**
   * Claimants provide unique identifying features and can upload historic proof photographs (receipts, serial numbers, older photos).
   * Finders or Custodians review claims and photographic proof before approving or rejecting.
   * Approved claims transition item status to `recovered`, trigger ownership notifications, and automatically resolve associated pending matches.

4. **Campus Analytics Dashboard (`/analytics`):**
   * Real-time metrics: Total items logged, recovery rate, category breakdowns, and resolution times.

5. **In-App Notification Center (`/notifications`):**
   * Unread badge indicators in the navigation bar.
   * Event triggers: High-confidence match alerts, incoming claim requests, and claim resolution status updates.

---

## 🧠 Intelligent Matching Engine (PRD Section 4)

FindIt evaluates candidate pairs using a calibrated multi-attribute scoring model:

$$\text{Match Score} = (0.25 \times \text{Category}) + (0.35 \times \text{Description}) + (0.20 \times \text{Location}) + (0.20 \times \text{Date})$$

### Component Breakdown
1. **Description Similarity (35%):**
   * Words are processed using `TfidfVectorizer(stop_words='english', ngram_range=(1, 2))`.
   * Cosine similarity is computed between lost and found descriptions.
   * A secondary character-level sequence matcher (`difflib.SequenceMatcher`) catches typos and specific model numbers (e.g., `fx-991CW` vs `fx991cw`).

2. **Category Exact Match (25%):**
   * Matches receive a score of $1.0$; cross-category mismatches receive $0.0$.

3. **Spatial Campus Zone Proximity (20%):**
   * Evaluates proximity across campus facilities (e.g., *Central Library*, *Computer Lab 2*, *Cafeteria*, *Seminar Hall*).
   * Exact room/bench: $1.0$ | Same building/facility: $0.7$ | Partial keyword overlap: $0.5$ | Distinct locations: $0.0$.

4. **Temporal Date Proximity (20%):**
   * Implements a 14-day directional decay function:
     $$\text{Score} = \max\left(0.0, 1.0 - \frac{|\Delta\text{days}|}{14}\right)$$
   * If an item is reported found more than 1 day before the stated loss date, a heavy penalty is applied.

### Threshold Gateways
* **$\ge 80\%$ (Strong Match):** Spotlight banner displayed on homepage and matches hub; urgent notification sent.
* **$60\% - 79\%$ (Possible Match):** Displayed in matching candidates list for user verification.
* **$< 60\%$ (Noise Suppression):** Suppressed to prevent alert fatigue.

---

## 🛡️ Security Architecture & Hardening

1. **Privilege-Escalation Prevention:**
   * Removed administrative role selection from the public registration form (`templates/register.html`).
   * The backend strictly clamps submitted roles to `{'owner', 'finder'}`. Administrator accounts cannot be created via public routes.

2. **Secret Key Isolation:**
   * Hardcoded fallback secrets removed. The system dynamically reads `SECRET_KEY` from the environment or persists an auto-generated 256-bit cryptographically secure token (`.secret_key`).

3. **Deep Image Content & MIME Inspection:**
   * Validates header bytes and formats (`JPEG`, `PNG`, `WEBP`) using Pillow. Disallowed MIME types or disguised executable payloads are rejected with clear error feedback.

4. **Session-Bound CSRF Defense:**
   * All state-changing POST forms (`/report`, `/claim`, `/login`, `/register`, `/item/{id}/status`) require valid, session-tied CSRF tokens.

5. **Open Redirect Mitigation:**
   * Login redirect target URLs are parsed using `urllib.parse.urlsplit` and verified via `is_safe_url` to prevent external phishing redirects.

6. **Status Allowlists:**
   * Item status changes are constrained to `{'open', 'claimed', 'recovered', 'closed'}`.
   * Claim actions are constrained to `{'approve', 'reject'}`.

7. **Rate Limiting:**
   * Sliding-window rate limiter restricts `/login` and `/register` endpoints to 10 attempts per minute per IP address.

8. **Test Database Isolation:**
   * The automated test suite executes strictly against `test_findit.db`, guaranteeing that active and demo records in `findit.db` remain untouched.

---

## 🎨 UI & Mobile Responsiveness

* **Civic Design System:** Developed using the **Option C Oatmeal Canvas** (`#F4F1EA`) with a crisp 28px civic grid pattern, paired with **Option B Swiss Civic Utility** design tokens (`Jet Charcoal #141413`, `Signal Ochre #D97706`, `Academic Cobalt #1E40AF`, `Forest Emerald #059669`).
* **Mobile Responsiveness:** Tested and verified across major mobile device dimensions:
  * `360 x 800` (Standard Android)
  * `412 x 924` (Samsung Galaxy / Google Pixel)
  * `440 x 956` (iPhone Pro Max / Modern Flagships)
* **Mobile Navigation:** Employs a 3-dash hamburger menu dropdown that expands smoothly without layout shifts or clumsy overflow.

---

## 📂 Directory Structure

```text
FindIt/
├── app.py                  # Core FastAPI application & route controllers
├── config.py               # Hardened multi-environment configuration
├── database.py             # SQLite connection factory & schema migrations
├── matching.py             # Scikit-learn TF-IDF & multi-attribute scoring engine
├── schema.sql              # Database schema (users, items, matches, claims, notifications)
├── seed_data.py            # Safety-guarded realistic demo database seeder
├── test_app.py             # Automated unit & integration test suite
├── requirements.txt        # Production Python dependencies
├── README.md               # System documentation & setup guide
├── static/
│   ├── css/
│   │   └── style.css       # Swiss Civic design tokens, grid backdrop & responsive rules
│   ├── js/
│   │   └── main.js         # Mobile navigation toggle & file validation logic
│   └── uploads/            # Secure directory for item and proof image uploads
└── templates/
    ├── base.html           # Master layout with responsive navbar, flash alerts & footer
    ├── index.html          # Registry feed, stats summary, and filter controls
    ├── report.html         # Item logging form with deep image upload
    ├── item_detail.html    # Detailed item view, status controls & claim launcher
    ├── matches.html        # Intelligent matching hub with score breakdowns
    ├── claims.html         # Claim management dashboard with proof photos
    ├── analytics.html      # Campus recovery statistics & category distribution
    ├── notifications.html  # In-app notification center
    ├── login.html          # Authentication portal with CSRF protection
    └── register.html       # Public registration clamped to owner/finder roles
```

---

## 🚀 Quick Start Guide

### 1. Prerequisites
* Python 3.10+ (Tested through Python 3.14)
* pip package manager

### 2. Environment Setup
```bash
# Clone or navigate to the project directory
cd FindIt

# Create a virtual environment (recommended)
python -m venv venv

# Activate the virtual environment
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Linux / macOS:
source venv/bin/activate

# Install required dependencies
pip install -r requirements.txt
```

### 3. Initialize & Seed Database
```bash
# Seed demo accounts, items, and initial matches with confirmation guard
python seed_data.py --force
```

### 4. Run the Web Application
```bash
# Direct Python execution:
python app.py

# Or run directly via Uvicorn with auto-reload:
uvicorn app:app --port 5000 --reload
```

Open your browser and navigate to:
* **Web Application:** `http://127.0.0.1:5000`
* **Swagger Interactive API Documentation:** `http://127.0.0.1:5000/docs`
* **ReDoc API Documentation:** `http://127.0.0.1:5000/redoc`

---

## 🧪 Automated Testing Suite

FindIt includes a full suite of automated unit and workflow tests covering security validations, file integrity checks, and matching workflows. Tests run on a completely isolated database (`test_findit.db`) and do not modify live data:

```bash
python test_app.py
```

### Test Coverage Highlights
* `test_database_isolation`: Confirms test runs isolate from production database.
* `test_homepage_loads`: Verifies full UI compilation and stats rendering.
* `test_privilege_escalation_prevented`: Verifies public registration cannot escalate to admin.
* `test_open_redirect_prevented`: Validates external redirect blocking during login.
* `test_item_status_allowlist_validation`: Ensures unauthorized statuses are rejected.
* `test_deep_image_validation_rejects_fake_image`: Verifies malicious fake files are blocked.
* `test_deep_image_validation_accepts_valid_image`: Verifies genuine image uploads succeed.
* `test_claim_verification_workflow_with_valid_proof_image`: Verifies full lifecycle of claim submission, proof photo upload, finder approval, and item status update to `recovered`.

---

## 👥 Pre-Seeded Demo Accounts

| Role | Email | Password | Privileges / Purpose |
| :--- | :--- | :--- | :--- |
| **Owner (Student)** | `rishabh@ksvcem.edu.in` | `password123` | Reports lost belongings, reviews incoming matches, files ownership claims with proof. |
| **Finder (Student)** | `anjali@ksvcem.edu.in` | `password123` | Logs items found around campus, reviews filed claims, approves returns. |
| **Custodian (Staff)** | `library@ksvcem.edu.in` | `password123` | Manages facility drop-off items, verifies student IDs and proof documentation. |
| **Administrator** | `admin@ksvcem.edu.in` | `admin123` | System oversight, full registry management, and item status overriding. |

---

## 📖 API Documentation

FastAPI generates standards-compliant OpenAPI 3.0 documentation automatically. When the server is running, explore and test the endpoints directly:
* **Swagger UI:** `http://127.0.0.1:5000/docs`
* **ReDoc:** `http://127.0.0.1:5000/redoc`

---

## 🌐 Production Deployment

### Linux / Container (Docker / Uvicorn Multi-Worker)
```bash
uvicorn app:app --host 0.0.0.0 --port 5000 --workers 4
```

### Windows Service / Production Host
```bash
uvicorn app:app --host 127.0.0.1 --port 5000 --workers 2
```
