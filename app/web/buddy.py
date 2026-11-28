"""Gindee buddy: the home-screen character's mood, from today's eating.

Moods are about energy, never body size: the buddy looks happy after
balanced meals, sluggish after a heavy or unbalanced day, sleepy in the
morning before anything is logged and hungry later in the day.
"""

from __future__ import annotations

from typing import Optional

MOODS = ("sleepy", "hungry", "happy", "okay", "sluggish", "stuffed")


def mood(meals_logged: int, score: Optional[int], kcal: float, budget: float,
         local_hour: int, active_min: float = 0) -> str:
    if meals_logged == 0:
        return "sleepy" if local_hour < 10 else "hungry"
    if budget and kcal > budget * 1.15:
        return "stuffed"
    if score is None:
        return "okay"
    if score >= 70:
        return "happy"
    if score >= 40:
        return "okay"
    return "sluggish"
