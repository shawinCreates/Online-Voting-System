"""
scheduler.py — APScheduler-based election lifecycle automation
==============================================================
Fix #23: Each tick processes ALL required transitions for an election,
not just one — so if the scheduler was offline for multiple phases,
the election will fast-forward correctly in a single tick.
"""
from __future__ import annotations
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler

from .database import SessionLocal
from .models import Election, ElectionStatus
from . import crud


def _tick() -> None:
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)   # Fix #27: timezone-aware
        elections = (db.query(Election)
                     .filter(Election.status.in_([
                         ElectionStatus.DRAFT,
                         ElectionStatus.NOMINATION_OPEN,
                         ElectionStatus.VOTING_OPEN,
                     ]))
                     .all())
        for e in elections:
            # Fix #23: Loop so multiple missed transitions are applied in one tick
            changed = True
            while changed:
                changed = False
                if e.status == ElectionStatus.DRAFT and e.nomination_start <= now:
                    crud.open_nominations(db, e)
                    # Reload from DB so status is current for next iteration
                    db.refresh(e)
                    changed = True
                elif e.status == ElectionStatus.NOMINATION_OPEN and e.voting_start <= now:
                    crud.open_voting(db, e)
                    db.refresh(e)
                    changed = True
                elif e.status == ElectionStatus.VOTING_OPEN and e.voting_end <= now:
                    crud.close_voting_and_tally(db, e)
                    db.refresh(e)
                    changed = True   # no further transition possible after CLOSED

    except Exception as err:
        db.rollback()
        print(f"[Scheduler] Error: {err}")
    finally:
        db.close()


def start() -> BackgroundScheduler:
    scheduler = BackgroundScheduler()
    scheduler.add_job(
        _tick, "interval", seconds=60, id="election_tick",
        max_instances=1, coalesce=True,
    )
    scheduler.start()
    # Run immediately on startup to catch anything missed while offline
    _tick()
    return scheduler
