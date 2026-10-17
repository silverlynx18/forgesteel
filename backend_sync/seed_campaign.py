"""
Pre-seed Forge Steel central database with Owen & Finn Mefford's
Draw Steel campaign party ('The Sovereign Vanguard'), heroes, and shared retainers.
"""

import sys
import os
import uuid
from datetime import datetime, timezone

REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from database import init_db, SessionLocal
from models import Party, Hero, Retainer, HeroRetainerAssignment, utc_now


def seed_campaign():
    init_db()
    db = SessionLocal()

    # 1. Create or retrieve Party: "The Sovereign Vanguard"
    party = db.query(Party).filter(Party.name == "The Sovereign Vanguard").first()
    if not party:
        party = Party(
            name="The Sovereign Vanguard",
            description="Draw Steel primary campaign party led by Owen Martin & Finn Mefford. Based out of the Highspire Citadel.",
            
        )
        db.add(party)
        db.flush()

    # 2. Heroes
    heroes_data = [
        {
            "id": "hero-owen-kaelen",
            "name": "Kaelen Stoneforge",
            "ancestry": "Dwarf",
            "hero_class": "Conduit",
            "level": 3,
            "stats": {"might": 2, "agility": 1, "reason": 3, "intuition": 2, "presence": 1},
            "stamina_max": 36,
            "stamina_current": 36,
            "recoveries_max": 8,
            "recoveries_current": 8,
            "speed": 5,
            "stability": 2,
            "victories": 4,
            "user_id": "owen",
        },
        {
            "id": "hero-finn-vane",
            "name": "Vane Shadowstep",
            "ancestry": "Human",
            "hero_class": "Shadow",
            "level": 3,
            "stats": {"might": 1, "agility": 3, "reason": 2, "intuition": 2, "presence": 1},
            "stamina_max": 32,
            "stamina_current": 32,
            "recoveries_max": 8,
            "recoveries_current": 8,
            "speed": 6,
            "stability": 1,
            "victories": 4,
            "user_id": "finn",
        },
    ]

    hero_objs = []
    for hd in heroes_data:
        hero = db.query(Hero).filter(Hero.id == hd["id"]).first()
        if not hero:
            hero = Hero(
                id=hd["id"],
                party_id=party.id,
                name=hd["name"],
                ancestry=hd["ancestry"],
                hero_class=hd["hero_class"],
                level=hd["level"],
                stats=hd["stats"],
                stamina_max=hd["stamina_max"],
                stamina_current=hd["stamina_current"],
                recoveries_max=hd["recoveries_max"],
                recoveries_current=hd["recoveries_current"],
                speed=hd["speed"],
                stability=hd["stability"],
                victories=hd["victories"],
                user_id=hd["user_id"],
            )
            db.add(hero)
        hero_objs.append(hero)
    db.flush()

    # 3. Shared Party Retainers
    retainers_data = [
        {
            "id": "ret-brakus-shield",
            "name": "Brakus Ironhide",
            "retainer_type": "Soldier",
            "level": 2,
            "stats": {"might": 3, "agility": 0, "reason": 0, "intuition": 1, "presence": 1},
            "stamina_max": 24,
            "stamina_current": 24,
            "recoveries_max": 4,
            "recoveries_current": 4,
            "abilities": [
                {"name": "Shield Wall", "type": "Maneuver", "effect": "Grants +2 Stability to adjacent allies and intercepts melee strikes."},
                {"name": "Brutal Cleave", "type": "Attack", "effect": "+3 vs Might; 2d6+3 slashing damage, knocks target prone on tier 3."},
            ],
        },
        {
            "id": "ret-lyra-scout",
            "name": "Lyra Nightbreeze",
            "retainer_type": "Scout",
            "level": 2,
            "stats": {"might": 0, "agility": 3, "reason": 1, "intuition": 2, "presence": 0},
            "stamina_max": 18,
            "stamina_current": 18,
            "recoveries_max": 4,
            "recoveries_current": 4,
            "abilities": [
                {"name": "Pinning Volley", "type": "Ranged Attack", "effect": "+3 vs Agility; 2d6+3 piercing, target cannot move on tier 2+."},
                {"name": "Perimeter Snare", "type": "Reaction", "effect": "Triggers alert when hidden foes approach within 8 squares."},
            ],
        },
        {
            "id": "ret-corvus-healer",
            "name": "Brother Corvus",
            "retainer_type": "Priest",
            "level": 2,
            "stats": {"might": 1, "agility": 0, "reason": 2, "intuition": 3, "presence": 1},
            "stamina_max": 20,
            "stamina_current": 20,
            "recoveries_max": 4,
            "recoveries_current": 4,
            "abilities": [
                {"name": "Radiant Mend", "type": "Action", "effect": "Target ally spends 1 recovery to heal Stamina equal to recovery value + 4."},
                {"name": "Consecrated Ward", "type": "Zone", "effect": "Allies in 3-square burst gain +1 on saving throws and defense."},
            ],
        },
    ]

    ret_objs = []
    for rd in retainers_data:
        ret = db.query(Retainer).filter(Retainer.id == rd["id"]).first()
        if not ret:
            ret = Retainer(
                id=rd["id"],
                party_id=party.id,
                name=rd["name"],
                retainer_type=rd["retainer_type"],
                level=rd["level"],
                stats=rd["stats"],
                stamina_max=rd["stamina_max"],
                stamina_current=rd["stamina_current"],
                recoveries_max=rd["recoveries_max"],
                recoveries_current=rd["recoveries_current"],
                abilities=rd["abilities"],
            )
            db.add(ret)
        ret_objs.append(ret)
    db.flush()

    # 4. Shared Assignments (usable across both heroes)
    assignments = [
        ("hero-owen-kaelen", "ret-brakus-shield", True),
        ("hero-owen-kaelen", "ret-corvus-healer", True),
        ("hero-finn-vane", "ret-lyra-scout", True),
        ("hero-finn-vane", "ret-brakus-shield", False), # also assigned as backup
    ]

    for h_id, r_id, is_act in assignments:
        existing = db.query(HeroRetainerAssignment).filter(
            HeroRetainerAssignment.hero_id == h_id,
            HeroRetainerAssignment.retainer_id == r_id
        ).first()
        if not existing:
            assign = HeroRetainerAssignment(
                hero_id=h_id,
                retainer_id=r_id,
                active=is_act,
            )
            db.add(assign)

    db.commit()
    print("Successfully seeded 'The Sovereign Vanguard' party, heroes, and shared retainers for Forge Steel!")
    db.close()


if __name__ == "__main__":
    seed_campaign()
