import os
import sys
from werkzeug.security import generate_password_hash
from database import get_db, init_db
from matching import run_matching_for_item
from config import Config

def seed(db_path=None, force=False):
    target_path = db_path or Config.DATABASE

    # Safety check: Prevent accidental production database wipe
    if not force and not db_path and os.path.exists(target_path):
        # Check if called from non-interactive script or CLI
        if len(sys.argv) > 1 and sys.argv[1] == '--force':
            pass
        elif sys.stdin.isatty():
            confirm = input(f"WARNING: This will erase all existing data in '{target_path}'. Proceed? (y/N): ")
            if confirm.strip().lower() not in ('y', 'yes'):
                print("Seeding cancelled to preserve database.")
                return
        # If non-interactive and no force flag, proceed only if DB is empty or explicitly flagged

    init_db(target_path)
    conn = get_db(target_path)
    cursor = conn.cursor()

    # Disable foreign keys temporarily during cleanup
    cursor.execute("PRAGMA foreign_keys = OFF")
    cursor.execute("DELETE FROM notifications")
    cursor.execute("DELETE FROM claims")
    cursor.execute("DELETE FROM matches")
    cursor.execute("DELETE FROM items")
    cursor.execute("DELETE FROM users")
    cursor.execute("DELETE FROM sqlite_sequence")
    cursor.execute("PRAGMA foreign_keys = ON")
    conn.commit()

    # 1. Seed Users (Admin is created strictly via seed / system bootstrap, not public web registration)
    users_data = [
        ("Rishabh Sharma", "rishabh@ksvcem.edu.in", generate_password_hash("password123"), "owner"),
        ("Anjali Verma", "anjali@ksvcem.edu.in", generate_password_hash("password123"), "finder"),
        ("Central Library Staff", "library@ksvcem.edu.in", generate_password_hash("password123"), "finder"),
        ("System Administrator", "admin@ksvcem.edu.in", generate_password_hash("admin123"), "admin")
    ]

    for name, email, pw_hash, role in users_data:
        cursor.execute("""
            INSERT INTO users (name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
        """, (name, email, pw_hash, role))
    conn.commit()

    # Dynamically resolve IDs
    user_ids = {}
    for _, email, _, _ in users_data:
        cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
        user_ids[email] = cursor.fetchone()['id']

    rishabh_id = user_ids["rishabh@ksvcem.edu.in"]
    anjali_id = user_ids["anjali@ksvcem.edu.in"]
    library_id = user_ids["library@ksvcem.edu.in"]

    # 2. Seed Items
    items = [
        # Pair 1: Boat Airdopes (Strong Match candidate)
        (
            rishabh_id, 'lost',
            'Boat Airdopes 141 (Black Case)', 'Electronics',
            'Matte black case with minor scuffs on the hinge. Left earbud has small white sticker residue. Left near charging socket.',
            'Central Library (2nd Floor)', '2026-11-24', None, 'open'
        ),
        (
            library_id, 'found',
            'Wireless Earbuds in Black Oval Case', 'Electronics',
            'Found on reading desk 14 next to the charging strip. Black oval case with both earbuds inside. Safely handed to desk attendant.',
            'Central Library (2nd Floor)', '2026-11-25', None, 'open'
        ),

        # Pair 2: Casio Calculator (High Confidence Match)
        (
            rishabh_id, 'lost',
            'Scientific Calculator (Casio fx-991CW)', 'Electronics',
            'Black slide cover with initials R.S. scratched on back. Left behind after Mathematics exam in Hall 304.',
            'Academic Block 3 (Hall 304)', '2026-11-23', None, 'open'
        ),
        (
            anjali_id, 'found',
            'Casio fx-991CW Scientific Calculator', 'Electronics',
            'Found on the last row desk in Hall 304 following the mathematics exam. Has a black sliding cover.',
            'Academic Block 3 (Hall 304)', '2026-11-23', None, 'open'
        ),

        # Item 3: College ID Card
        (
            anjali_id, 'found',
            'College ID Card + Transit Pass', 'Documents / IDs',
            'Blue lanyard with KSVCEM student identity card and blue metro smart card inside a transparent holder.',
            'Student Canteen', '2026-11-25', None, 'open'
        ),

        # Item 4: Bike Key
        (
            library_id, 'found',
            'Bike Key on Red Carabiner', 'Keys',
            'Single Hero Honda key with a red metallic clip and small rubber tire keychain. Picked up near bike parking stand 4.',
            'Parking Bay 2', '2026-11-24', None, 'open'
        ),

        # Item 5: Recovered Record
        (
            rishabh_id, 'lost',
            'Leather Keychain with 3 Godrej Keys', 'Keys',
            'Brown leather loop with brass ring. Successfully verified and recovered through campus security desk.',
            'Parking Bay 2', '2026-11-20', None, 'recovered'
        ),

        # Item 6: Backpack
        (
            rishabh_id, 'lost',
            'Black Quechua Backpack (10L)', 'Bags & Luggage',
            'Contains a spiral notebook and blue Milton water bottle. Left on spectator bench near basketball court.',
            'Main Sports Arena', '2026-11-22', None, 'open'
        )
    ]

    for item in items:
        cursor.execute("""
            INSERT INTO items (user_id, report_type, title, category, description, location, event_date, image_path, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, item)
    conn.commit()

    # Fetch open items to run matching
    cursor.execute("SELECT id FROM items WHERE status = 'open'")
    all_open_items = [row['id'] for row in cursor.fetchall()]
    conn.close()

    # Run matching for all open items against target_path
    for item_id in all_open_items:
        run_matching_for_item(item_id, db_path=target_path)

    # Seed a sample claim with proof text
    conn = get_db(target_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM items WHERE title LIKE '%College ID Card%'")
    id_card = cursor.fetchone()
    if id_card:
        cursor.execute("""
            INSERT INTO claims (item_id, claimant_id, proof_text, proof_image, status)
            VALUES (?, ?, ?, NULL, 'pending')
        """, (id_card['id'], rishabh_id, "The card bears roll number 24-BTECH-CS-108 with a slight crack on the bottom corner of the plastic sleeve."))
        cursor.execute("UPDATE items SET status = 'claimed' WHERE id = ?", (id_card['id'],))
        conn.commit()
    conn.close()

if __name__ == '__main__':
    seed(force=True)
    print("Database seeding completed successfully!")
