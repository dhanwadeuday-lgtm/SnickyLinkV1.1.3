"""Seed script — imports the real Snick library from SNICKS_UPDATED_V.2.1.xlsx
(495 tasks: 308 Daily / 69 Weekly / 108 Monthly / 10 Challenge) plus demo users.
"""
import json
import os
import sys
sys.path.insert(0, os.path.dirname(__file__))

import openpyxl
from app.database import SessionLocal, engine, Base
from app import models
from app.security import hash_password

Base.metadata.create_all(bind=engine)

XLSX = os.path.join(os.path.dirname(__file__), "data", "SNICKS_UPDATED_V.2.1.xlsx")

CATEGORY_EMOJI = {
    "Communication": "💬",
    "Playful & Fun": "😄",
    "Wellness Together": "🌿",
    "Gratitude & Appreciation": "💝",
    "Trust & Vulnerability": "🔐",
    "Creative Expression": "🎨",
    "Digital Mindfulness": "📵",
}

EFFORT_META = {
    # effort level → (difficulty 1-3, estimated minutes)
    "Very Low (under 2 min)": (1, 2),
    "Low (under 2 min)": (1, 2),
    "Low (2-5 min, gamified)": (1, 5),
    "Medium (10-20 min)": (2, 15),
    "Medium-High (30-60 min)": (2, 45),
    "High (requires in-person meetup)": (3, 90),
}


def map_verification(method: str, frequency: str) -> str:
    m = (method or "").lower()
    if "simultaneous reveal" in m or "score" in m:
        return "TEXT"                      # gamified in-app reveal → typed answer
    if "mutual confirmation" in m:
        return "PARTNER_CONFIRMATION"
    return "PARTNER_CONFIRMATION"


def import_snicks(db) -> int:
    wb = openpyxl.load_workbook(XLSX, data_only=True)
    ws = wb["GenZ Couples Habit Tasks"]
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        (task_id, frequency, category, pillar, life_stage, effort, title, desc,
         habit_cue, craving, base_xp, streak_logic, variable, identity,
         verification, vibes) = row[:16]
        diff, minutes = EFFORT_META.get(str(effort).strip(), (2, 10))
        # Monthly in-person tasks: photo evidence fits "requires in-person meetup"
        vtype = map_verification(str(verification), str(frequency))
        if str(frequency).strip() == "Monthly":
            vtype = "PHOTO_AI"
        db.add(models.SnickDefinition(
            task_code=str(task_id).strip(),
            title=str(title).strip(),
            description=str(desc or "").strip(),
            category=str(category).strip(),
            pillar=str(pillar).strip().replace("Efforts", "Efforts"),
            frequency=str(frequency).strip(),
            life_stage=str(life_stage or "").strip(),
            effort_level=str(effort or "").strip(),
            difficulty=diff,
            estimated_minutes=minutes,
            habit_cue=str(habit_cue or "").strip(),
            craving_hook=str(craving or "").strip(),
            identity_statement=str(identity or "").strip(),
            vibe_tags=str(vibes or "").strip(),
            verification_type=vtype,
            verification_config=json.dumps(
                {"verification_type": vtype,
                 "requirements": {"min_people": 2 if "in-person" in str(effort).lower() else 1,
                                  "same_scene": True}}),
            xp=int(base_xp or 5),
            streak_bonus_logic=str(streak_logic or "").strip(),
            variable_reward=str(variable or "").strip().lower().startswith("yes"),
            is_mystery=False,               # mystery is chosen at generation time
            emoji=CATEGORY_EMOJI.get(str(category).strip(), "💫"),
        ))
        count += 1
    return count


def run():
    db = SessionLocal()
    try:
        if db.query(models.SnickDefinition).count() == 0:
            n = import_snicks(db)
            db.commit()
            print(f"Imported {n} snick definitions from SNICKS_UPDATED_V.2.1.xlsx")
        else:
            print(f"Snick library already seeded "
                  f"({db.query(models.SnickDefinition).count()} definitions)")

        if not db.query(models.User).filter_by(email="riya@snickylink.app").first():
            a = models.User(email="riya@snickylink.app",
                            password_hash=hash_password("demo123"),
                            display_name="Riya", avatar_emoji="🌸")
            b = models.User(email="arjun@snickylink.app",
                            password_hash=hash_password("demo123"),
                            display_name="Arjun", avatar_emoji="🌿", is_admin=True)
            db.add_all([a, b])
            db.flush()
            couple = models.Couple(nickname="Riya & Arjun")
            db.add(couple)
            db.flush()
            db.add_all([models.CoupleMember(couple_id=couple.id, user_id=a.id),
                        models.CoupleMember(couple_id=couple.id, user_id=b.id)])
            db.add(models.TimelineEvent(couple_id=couple.id, kind="PAIRED",
                                        title="You got paired! 💚",
                                        detail="Your journey together begins."))
            db.add(models.ChatMessage(couple_id=couple.id, sender_id=a.id,
                                      body="That Snick was so much fun! 😄"))
            db.add(models.ChatMessage(couple_id=couple.id, sender_id=b.id,
                                      body="I loved it! You're the best 😊"))
            db.add(models.CommunityPost(
                couple_id=couple.id, author_id=a.id, likes=12,
                body="We completed the \"No phones\" Snick today. It was harder than we thought! 😅 But so worth it 💚"))
            db.commit()
            print("Seeded demo users: riya@snickylink.app / arjun@snickylink.app (password: demo123)")
        print("Seed complete ✅")
    finally:
        db.close()


if __name__ == "__main__":
    run()
