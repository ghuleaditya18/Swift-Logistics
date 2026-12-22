"""Deterministic fictional name generator for development and demo users only.

Never assigns real employee identities. Intended solely for local development
seed data and idempotent demo backfills.
"""

from __future__ import annotations

import hashlib

ADMIN_FIRST_NAMES: tuple[str, ...] = (
    "Aarav",
    "Vikramaditya",
    "Siddharth",
    "Devika",
    "Ananya",
    "Raghav",
)

DISPATCHER_FIRST_NAMES: tuple[str, ...] = (
    "Nandini",
    "Karanveer",
    "Meera",
    "Pranav",
    "Tanvi",
    "Aayush",
    "Shruti",
    "Harshvardhan",
)

DRIVER_FIRST_NAMES: tuple[str, ...] = (
    "Rohan",
    "Kabir",
    "Vihaan",
    "Arjun",
    "Reyansh",
    "Vivaan",
    "Atharva",
    "Ishaan",
    "Shaurya",
    "Advait",
    "Dhruv",
    "Krish",
    "Omkar",
    "Nikhil",
    "Saurabh",
    "Tushar",
    "Kunal",
    "Yashwant",
    "Chetan",
    "Mayur",
    "Sandeep",
    "Prashant",
    "Ritesh",
    "Gaurav",
    "Akash",
    "Varun",
    "Harish",
    "Manish",
    "Deepak",
    "Tejas",
    "Nitin",
    "Swapnil",
    "Amol",
    "Pankaj",
    "Ashwin",
    "Sagar",
)

DEMO_LAST_NAMES: tuple[str, ...] = (
    "Deshmukh",
    "Kulkarni",
    "Joshi",
    "Patwardhan",
    "Gokhale",
    "Bhide",
    "Apte",
    "Phadke",
    "Chitale",
    "Marathe",
    "Sawant",
    "Kamble",
    "Bhosale",
    "Chavan",
    "Jadhav",
    "Shinde",
    "More",
    "Gaikwad",
    "Salunkhe",
    "Suryavanshi",
    "Deshpande",
    "Khadse",
    "Kelkar",
    "Nene",
    "Pawar",
    "Kale",
    "Kadam",
    "Rane",
    "Thorat",
    "Bapat",
)

CANONICAL_DEMO_NAMES: dict[str, str] = {
    "admin@swiftlogistics.com": "Aarav Deshmukh",
    "dispatcher@swiftlogistics.com": "Nandini Kulkarni",
}


def pick_demo_full_name(
    *,
    email: str,
    role: str,
    used_names: set[str],
) -> str:
    """Return a unique, deterministic fictional full_name for a demo user."""
    normalized_email = email.strip().lower()
    normalized_role = role.strip().lower()

    canonical = CANONICAL_DEMO_NAMES.get(normalized_email)
    if canonical and canonical.lower() not in used_names:
        used_names.add(canonical.lower())
        return canonical

    if normalized_role == "admin":
        first_pool = ADMIN_FIRST_NAMES
    elif normalized_role == "dispatcher":
        first_pool = DISPATCHER_FIRST_NAMES
    else:
        first_pool = DRIVER_FIRST_NAMES

    digest = hashlib.sha256(
        f"{normalized_role}:{normalized_email}".encode("utf-8")
    ).digest()
    base_first = int.from_bytes(digest[0:4], "big")
    base_last = int.from_bytes(digest[4:8], "big")

    total_pairs = len(first_pool) * len(DEMO_LAST_NAMES)
    for attempt in range(total_pairs):
        f_idx = (base_first + attempt) % len(first_pool)
        l_idx = (base_last + (attempt // len(first_pool)) + attempt * 7) % len(
            DEMO_LAST_NAMES
        )
        candidate = f"{first_pool[f_idx]} {DEMO_LAST_NAMES[l_idx]}"
        if candidate.lower() not in used_names:
            used_names.add(candidate.lower())
            return candidate

    # Deterministic numbered fallback if pools are ever exhausted.
    suffix = 1
    while True:
        candidate = (
            f"{first_pool[base_first % len(first_pool)]} "
            f"{DEMO_LAST_NAMES[base_last % len(DEMO_LAST_NAMES)]} {suffix}"
        )[:120]
        if candidate.lower() not in used_names:
            used_names.add(candidate.lower())
            return candidate
        suffix += 1
