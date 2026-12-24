"""Saved CVs, analyses and comparisons, always scoped to their owner.

The pages call these functions and never query the database themselves. Every
read, update and delete filters on user_id as well as the record id, so a page
that passes another user's id gets nothing back and changes nothing.

Records returned from a list or get are detached from their session; their
columns stay readable because nothing commits after they are loaded.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from src.database import CV, Analysis, Comparison, get_db

# ─── Saved CVs ────────────────────────────────────────────────────────────────


def list_cvs(user_id: str) -> list[CV]:
    """The user's saved CVs, most recently edited first."""
    if not user_id:
        return []
    db = get_db()
    try:
        return db.query(CV).filter(CV.user_id == user_id).order_by(CV.updated_at.desc()).all()
    finally:
        db.close()


def get_cv(user_id: str, cv_id: str) -> CV | None:
    db = get_db()
    try:
        return db.query(CV).filter(CV.id == cv_id, CV.user_id == user_id).first()
    finally:
        db.close()


def save_cv(
    user_id: str, cv_id: str | None, *, title: str, template: str, data: dict[str, Any]
) -> str:
    """Update the user's CV cv_id, or add a new one if there is none. Returns its id.

    A cv_id that belongs to someone else, or no longer exists, is treated as no id,
    so the save adds a new CV instead of touching another user's.
    """
    db = get_db()
    try:
        cv = None
        if cv_id:
            cv = db.query(CV).filter(CV.id == cv_id, CV.user_id == user_id).first()
        if cv is None:
            cv = CV(user_id=user_id, title=title, template=template, data=data)
            db.add(cv)
        else:
            cv.title = title
            cv.template = template
            cv.data = data
        db.commit()
        return str(cv.id)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def delete_cv(user_id: str, cv_id: str) -> bool:
    """Delete the user's CV. Returns False if they have no CV with that id."""
    db = get_db()
    try:
        deleted = db.query(CV).filter(CV.id == cv_id, CV.user_id == user_id).delete()
        db.commit()
        return bool(deleted)
    finally:
        db.close()


# ─── Analyses ─────────────────────────────────────────────────────────────────


def list_analyses(user_id: str) -> list[Analysis]:
    """The user's saved analyses, newest first."""
    db = get_db()
    try:
        return (
            db.query(Analysis)
            .filter(Analysis.user_id == user_id)
            .order_by(Analysis.created_at.desc())
            .all()
        )
    finally:
        db.close()


def save_analysis(
    user_id: str, *, cv_name: str, job_description: str, result: dict[str, Any]
) -> str:
    db = get_db()
    try:
        record = Analysis(
            user_id=user_id,
            cv_name=cv_name,
            job_description=job_description,
            result=result,
            match_score=float(result.get("match_score", 0)),
        )
        db.add(record)
        db.commit()
        return str(record.id)
    finally:
        db.close()


def delete_analyses(user_id: str, ids: Iterable[str]) -> int:
    """Delete those of the user's analyses with these ids. Returns how many went."""
    id_list = [str(i) for i in ids if i]
    if not user_id or not id_list:
        return 0
    db = get_db()
    try:
        deleted = (
            db.query(Analysis)
            .filter(Analysis.id.in_(id_list), Analysis.user_id == user_id)
            .delete(synchronize_session=False)
        )
        db.commit()
        return int(deleted or 0)
    finally:
        db.close()


# ─── Comparisons ──────────────────────────────────────────────────────────────


def list_comparisons(user_id: str) -> list[Comparison]:
    """The user's saved comparisons, newest first."""
    db = get_db()
    try:
        return (
            db.query(Comparison)
            .filter(Comparison.user_id == user_id)
            .order_by(Comparison.created_at.desc())
            .all()
        )
    finally:
        db.close()


def get_comparison(user_id: str, comparison_id: str) -> Comparison | None:
    db = get_db()
    try:
        return (
            db.query(Comparison)
            .filter(Comparison.id == comparison_id, Comparison.user_id == user_id)
            .first()
        )
    finally:
        db.close()


def save_comparison(
    user_id: str,
    *,
    job_description: str,
    rows: list[dict[str, Any]],
    errors: Iterable[object] = (),
    warnings: Iterable[object] = (),
) -> str:
    """Save a ranked comparison; rows are ordered best first. Returns its id."""
    top_row = rows[0] if rows else {}
    db = get_db()
    try:
        record = Comparison(
            user_id=user_id,
            job_description=job_description or "",
            rows=rows,
            errors=list(errors),
            warnings=list(warnings),
            resume_count=len(rows),
            top_score=float(top_row.get("Final Score", 0) or 0),
            top_resume_name=str(top_row.get("Resume", "") or ""),
        )
        db.add(record)
        db.commit()
        return str(record.id)
    finally:
        db.close()


def delete_comparison(user_id: str, comparison_id: str) -> bool:
    """Delete the user's comparison. Returns False if they have none with that id."""
    db = get_db()
    try:
        deleted = (
            db.query(Comparison)
            .filter(Comparison.id == comparison_id, Comparison.user_id == user_id)
            .delete()
        )
        db.commit()
        return bool(deleted)
    finally:
        db.close()


def count_records(user_id: str) -> dict[str, int]:
    """How many CVs, analyses and comparisons the user has saved."""
    db = get_db()
    try:
        return {
            "cvs": db.query(CV).filter(CV.user_id == user_id).count(),
            "analyses": db.query(Analysis).filter(Analysis.user_id == user_id).count(),
            "comparisons": db.query(Comparison).filter(Comparison.user_id == user_id).count(),
        }
    finally:
        db.close()
