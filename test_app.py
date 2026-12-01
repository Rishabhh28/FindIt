import unittest
import os
import io
import warnings
from PIL import Image

# Suppress Starlette deprecation warning about httpx2
warnings.filterwarnings("ignore", category=DeprecationWarning)

from fastapi.testclient import TestClient
from app import app
from config import TestingConfig
from database import get_db, init_db, set_custom_database
from seed_data import seed

def create_valid_test_image_bytes(format_name='JPEG'):
    file_bytes = io.BytesIO()
    image = Image.new('RGB', (100, 100), color=(73, 109, 137))
    image.save(file_bytes, format=format_name)
    file_bytes.seek(0)
    return file_bytes

class FindItFastAPITestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Configure app specifically for testing environment with isolated database
        cls.test_db_path = TestingConfig.DATABASE
        set_custom_database(cls.test_db_path)
        app.state.disable_csrf = True
        
        # Seed only the isolated test database
        seed(db_path=cls.test_db_path, force=True)

    @classmethod
    def tearDownClass(cls):
        # Clean up test database file
        set_custom_database(None)
        if os.path.exists(cls.test_db_path):
            try:
                os.remove(cls.test_db_path)
            except Exception:
                pass

    def setUp(self):
        self.client = TestClient(app, follow_redirects=False)

    def test_database_isolation(self):
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) as count FROM users")
        self.assertGreaterEqual(cursor.fetchone()['count'], 4)
        conn.close()

    def test_homepage_loads(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("FindIt", response.text)
        self.assertIn("Active Registry Records", response.text)

    def test_privilege_escalation_prevented(self):
        # Attempt to register with role 'admin'
        reg_response = self.client.post("/register", data={
            "name": "Malicious User",
            "email": "attacker_fastapi@ksvcem.edu.in",
            "password": "password123",
            "role": "admin"  # Malicious attempt
        })
        self.assertEqual(reg_response.status_code, 303)

        # Verify the stored role is clamped to 'owner', NOT 'admin'
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT role FROM users WHERE email = 'attacker_fastapi@ksvcem.edu.in'")
        user = cursor.fetchone()
        self.assertIsNotNone(user)
        self.assertEqual(user['role'], 'owner')
        conn.close()

    def test_open_redirect_prevented(self):
        # Attempt to log in with an external open redirect target
        login_response = self.client.post("/login?next=https://evil-phishing.com/steal", data={
            "email": "rishabh@ksvcem.edu.in",
            "password": "password123"
        })

        # Must redirect to internal index, NOT to evil-phishing.com
        self.assertEqual(login_response.status_code, 303)
        location = login_response.headers.get("location")
        self.assertNotIn("evil-phishing.com", location)
        self.assertTrue(location.endswith("/") or location == "/")

    def test_item_status_allowlist_validation(self):
        # Create session as student
        client = TestClient(app, follow_redirects=True)
        client.post("/login", data={
            "email": "rishabh@ksvcem.edu.in",
            "password": "password123"
        })

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id, status FROM items WHERE user_id = 1 LIMIT 1")
        item = cursor.fetchone()
        item_id = item['id']
        original_status = item['status']
        conn.close()

        # Attempt to submit an illegal status
        resp = client.post(f"/item/{item_id}/status", data={
            "status": "unauthorized_hacked_status"
        })
        self.assertIn("Invalid status", resp.text)

        # Status must remain unchanged
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT status FROM items WHERE id = ?", (item_id,))
        self.assertEqual(cursor.fetchone()['status'], original_status)
        conn.close()

    def test_deep_image_validation_rejects_fake_image(self):
        client = TestClient(app, follow_redirects=True)
        client.post("/login", data={
            "email": "rishabh@ksvcem.edu.in",
            "password": "password123"
        })

        fake_file = io.BytesIO(b"<?php echo 'malicious code'; ?>")
        resp = client.post("/report", data={
            "report_type": "lost",
            "title": "Test Item With Fake Image",
            "category": "Electronics",
            "description": "Description here",
            "location": "Library",
            "event_date": "2026-11-25"
        }, files={"image": ("exploit.jpg", fake_file, "image/jpeg")})

        self.assertIn("Image upload rejected", resp.text)

    def test_deep_image_validation_accepts_valid_image(self):
        client = TestClient(app, follow_redirects=True)
        client.post("/login", data={
            "email": "rishabh@ksvcem.edu.in",
            "password": "password123"
        })

        valid_file = create_valid_test_image_bytes('JPEG')
        resp = client.post("/report", data={
            "report_type": "lost",
            "title": "Test Item With Real Image",
            "category": "Electronics",
            "description": "Legitimate test item with verified JPEG image",
            "location": "Library",
            "event_date": "2026-11-25"
        }, files={"image": ("real_photo.jpg", valid_file, "image/jpeg")})

        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("Image upload rejected", resp.text)

    def test_claim_verification_workflow_with_valid_proof_image(self):
        # 1. Login as student
        client = TestClient(app, follow_redirects=True)
        client.post("/login", data={
            "email": "rishabh@ksvcem.edu.in",
            "password": "password123"
        })

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM items WHERE title LIKE '%Casio fx-991CW Scientific Calculator%'")
        calc = cursor.fetchone()
        calc_id = calc['id']
        conn.close()

        # 2. Submit valid proof image (PNG)
        proof_img = create_valid_test_image_bytes('PNG')
        claim_resp = client.post(f"/claim/{calc_id}", data={
            "proof_text": "Initials R.S. carved onto the back cover."
        }, files={"proof_image": ("receipt_proof.png", proof_img, "image/png")})
        self.assertEqual(claim_resp.status_code, 200)

        # 3. Verify claim recorded with proof image in isolated test database
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT id, proof_image FROM claims WHERE item_id = ? ORDER BY id DESC LIMIT 1", (calc_id,))
        claim_row = cursor.fetchone()
        self.assertIsNotNone(claim_row['proof_image'])
        self.assertTrue(claim_row['proof_image'].endswith('.png'))
        claim_id = claim_row['id']
        conn.close()

        # 4. Login as Finder (Anjali) to approve
        client_finder = TestClient(app, follow_redirects=True)
        client_finder.post("/login", data={
            "email": "anjali@ksvcem.edu.in",
            "password": "password123"
        })

        approve_resp = client_finder.post(f"/claim/{claim_id}/action", data={
            "action": "approve"
        })
        self.assertEqual(approve_resp.status_code, 200)

        # 5. Verify item status marked recovered
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT status FROM items WHERE id = ?", (calc_id,))
        self.assertEqual(cursor.fetchone()['status'], 'recovered')
        conn.close()

if __name__ == '__main__':
    unittest.main()
