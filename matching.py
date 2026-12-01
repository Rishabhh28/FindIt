import datetime
from difflib import SequenceMatcher
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from config import Config
from database import get_db

CAMPUS_ZONES = {
    'academic': ['academic block 1', 'academic block 2', 'academic block 3', 'hall 304', 'cs lab', 'ece lab'],
    'library': ['central library', 'library 1st flr', 'library 2nd flr', 'reading room'],
    'canteen': ['student canteen', 'canteen cash counter', 'cafeteria', 'food court'],
    'sports': ['main sports arena', 'basketball court', 'football ground', 'gymnasium'],
    'parking': ['parking bay 1', 'parking bay 2', 'parking stand 4', 'two wheeler parking'],
    'admin': ['administrative block', 'reception', 'dean office', 'student affairs']
}

def calculate_category_score(cat1: str, cat2: str) -> float:
    if not cat1 or not cat2:
        return 0.0
    return 1.0 if cat1.strip().lower() == cat2.strip().lower() else 0.0

def calculate_description_score(desc1: str, desc2: str) -> float:
    if not desc1 or not desc2:
        return 0.0
    
    text1 = desc1.strip().lower()
    text2 = desc2.strip().lower()

    # 1. Fuzzy string similarity via difflib (helps for typos and short phrases)
    fuzzy_sim = SequenceMatcher(None, text1, text2).ratio()

    # 2. TF-IDF Cosine Similarity via scikit-learn
    try:
        vectorizer = TfidfVectorizer(stop_words='english', token_pattern=r'(?u)\b\w+\b')
        tfidf_matrix = vectorizer.fit_transform([text1, text2])
        cosine_sim = float(cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:2])[0][0])
    except Exception:
        cosine_sim = fuzzy_sim

    # Blended similarity score (60% TF-IDF, 40% Fuzzy)
    return round((0.60 * cosine_sim) + (0.40 * fuzzy_sim), 4)

def get_zone_group(location_str: str):
    loc_clean = location_str.lower()
    for zone, keywords in CAMPUS_ZONES.items():
        if any(kw in loc_clean for kw in keywords):
            return zone
    return None

def calculate_location_score(loc1: str, loc2: str) -> float:
    if not loc1 or not loc2:
        return 0.0
    
    l1, l2 = loc1.strip().lower(), loc2.strip().lower()
    if l1 == l2 or l1 in l2 or l2 in l1:
        return 1.0
    
    # Check zone grouping
    z1 = get_zone_group(l1)
    z2 = get_zone_group(l2)
    if z1 and z2 and z1 == z2:
        return 0.7  # Same campus zone / facility

    # Partial fuzzy match
    ratio = SequenceMatcher(None, l1, l2).ratio()
    if ratio > 0.6:
        return 0.5
    return 0.0

def calculate_date_score(lost_date_str, found_date_str) -> float:
    try:
        if isinstance(lost_date_str, str):
            lost_date = datetime.date.fromisoformat(lost_date_str[:10])
        else:
            lost_date = lost_date_str
            
        if isinstance(found_date_str, str):
            found_date = datetime.date.fromisoformat(found_date_str[:10])
        else:
            found_date = found_date_str
    except Exception:
        return 0.5  # Neutral fallback if date parsing fails

    delta_days = (found_date - lost_date).days

    # Found on same day
    if delta_days == 0:
        return 1.0
    
    # Found after lost (natural progression)
    if delta_days > 0:
        if delta_days <= 14:
            # Linear decay over 14 days
            return round(max(0.0, 1.0 - (delta_days / 14.0)), 4)
        return 0.1  # Minimal score beyond 14 days
    
    # Found before lost date:
    # If 1 day difference (e.g. reporting delay/memory confusion)
    if delta_days == -1:
        return 0.4
    
    # Found > 1 day before lost date (heavily penalized per PRD)
    return 0.0

def evaluate_pair(lost_item: dict, found_item: dict) -> dict:
    """Evaluates a lost-item and found-item candidate pair across all 4 weighted parameters."""
    cat_score = calculate_category_score(lost_item.get('category'), found_item.get('category'))
    
    # Combine title + description for richer context
    text_lost = f"{lost_item.get('title', '')} {lost_item.get('description', '')}"
    text_found = f"{found_item.get('title', '')} {found_item.get('description', '')}"
    desc_score = calculate_description_score(text_lost, text_found)

    loc_score = calculate_location_score(lost_item.get('location', ''), found_item.get('location', ''))
    date_score = calculate_date_score(lost_item.get('event_date'), found_item.get('event_date'))

    total_score = (
        (Config.WEIGHT_CATEGORY * cat_score) +
        (Config.WEIGHT_DESCRIPTION * desc_score) +
        (Config.WEIGHT_LOCATION * loc_score) +
        (Config.WEIGHT_DATE * date_score)
    )

    total_score = round(total_score, 4)

    return {
        'total_score': total_score,
        'percentage': round(total_score * 100, 1),
        'breakdown': {
            'category': round(cat_score * 100, 1),
            'description': round(desc_score * 100, 1),
            'location': round(loc_score * 100, 1),
            'date': round(date_score * 100, 1)
        },
        'is_strong': total_score >= Config.THRESHOLD_STRONG,
        'is_possible': total_score >= Config.THRESHOLD_POSSIBLE
    }

def run_matching_for_item(new_item_id: int, db_path: str = None):
    """
    Triggers automated matching when a new item is submitted.
    Compares against all open items of the opposite type.
    Records matches >= 60% and notifies users.
    """
    conn = get_db(db_path)
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM items WHERE id = ?", (new_item_id,))
    item = cursor.fetchone()
    if not item or item['status'] != 'open':
        conn.close()
        return []

    item_dict = dict(item)
    opposite_type = 'found' if item_dict['report_type'] == 'lost' else 'lost'

    cursor.execute("SELECT * FROM items WHERE report_type = ? AND status = 'open'", (opposite_type,))
    candidates = cursor.fetchall()

    recorded_matches = []

    for candidate in candidates:
        cand_dict = dict(candidate)
        
        if item_dict['report_type'] == 'lost':
            lost_item = item_dict
            found_item = cand_dict
        else:
            lost_item = cand_dict
            found_item = item_dict

        result = evaluate_pair(lost_item, found_item)

        if result['is_possible']:
            score = result['total_score']
            pct = result['percentage']
            
            # Upsert into matches table
            cursor.execute("""
                INSERT INTO matches (lost_item_id, found_item_id, score, status)
                VALUES (?, ?, ?, 'pending')
                ON CONFLICT(lost_item_id, found_item_id) DO UPDATE SET
                    score = excluded.score
            """, (lost_item['id'], found_item['id'], score))
            
            match_id = cursor.lastrowid
            if not match_id:
                cursor.execute("SELECT id FROM matches WHERE lost_item_id = ? AND found_item_id = ?", 
                               (lost_item['id'], found_item['id']))
                row = cursor.fetchone()
                if row:
                    match_id = row['id']

            priority_prefix = "Strong Match" if result['is_strong'] else "Possible Match"

            # Create notification for lost item owner
            msg_owner = f"[{priority_prefix} {pct}%] A candidate found item '{found_item['title']}' matches your lost report."
            cursor.execute("""
                INSERT INTO notifications (user_id, match_id, message)
                VALUES (?, ?, ?)
            """, (lost_item['user_id'], match_id, msg_owner))

            # Create notification for finder
            msg_finder = f"[{priority_prefix} {pct}%] A lost report '{lost_item['title']}' may correspond to the item you found."
            cursor.execute("""
                INSERT INTO notifications (user_id, match_id, message)
                VALUES (?, ?, ?)
            """, (found_item['user_id'], match_id, msg_finder))

            recorded_matches.append({
                'match_id': match_id,
                'lost_item_id': lost_item['id'],
                'found_item_id': found_item['id'],
                'score': score,
                'percentage': pct,
                'is_strong': result['is_strong']
            })

    conn.commit()
    conn.close()
    return recorded_matches
