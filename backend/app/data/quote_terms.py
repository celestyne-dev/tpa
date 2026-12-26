"""Initial quote taxonomies (editable in Quotes Studio › Categories / Emotional themes).

These are site configuration, not demonstration content: the migration creates them once
(and ``flask quotes seed-terms`` adds any that are missing, never changing edited ones).
Emotional themes are for general inspiration and reflection only: no diagnosis, no
health profiles.
"""

QUOTE_CATEGORIES = [
    "Motivation and Inspiration",
    "Positive Thinking",
    "Self-Love",
    "Self-Worth",
    "Confidence",
    "Courage",
    "Healing",
    "Letting Go",
    "Resilience",
    "Gratitude",
    "Happiness",
    "Inner Peace",
    "Mindfulness",
    "Life Lessons",
    "Wisdom",
    "Personal Growth",
    "Discipline",
    "Consistency",
    "Success",
    "Ambition",
    "Love",
    "Relationships",
    "Boundaries",
    "Self-Respect",
    "Hope",
    "Encouragement",
    "New Beginnings",
    "Morning Motivation",
    "Patience",
    "Purpose",
    "Friendship",
    "Kindness",
    "Forgiveness",
    "Emotional Strength",
    "Overcoming Challenges",
]

EMOTIONAL_THEMES = [
    "Feeling overwhelmed",
    "Feeling lost",
    "Feeling lonely",
    "Feeling discouraged",
    "Feeling heartbroken",
    "Feeling disappointed",
    "Feeling exhausted",
    "Feeling anxious",
    "Feeling unappreciated",
    "Feeling uncertain",
    "Struggling with self-doubt",
    "Going through change",
    "Starting over",
    "Seeking peace",
    "Seeking confidence",
    "Looking for motivation",
    "Ready to grow",
    "Feeling grateful",
    "Celebrating progress",
    "Feeling hopeful",
]

AFFIRMATION_CATEGORIES = [
    "Self-love",
    "Self-worth",
    "Confidence",
    "Gratitude",
    "Inner peace",
    "Healing",
    "Morning mindset",
    "Evening reflection",
    "Personal growth",
    "Emotional resilience",
    "Career confidence",
    "New beginnings",
    "Positive thinking",
    "Purpose",
    "Healthy boundaries",
]


def slug(name: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def defaults() -> list[tuple[str, str, str, int]]:
    """(kind, slug, name, position) for every initial term."""
    rows = []
    for kind, names in (
        ("category", QUOTE_CATEGORIES),
        ("emotion", EMOTIONAL_THEMES),
        ("affirmation", AFFIRMATION_CATEGORIES),
    ):
        rows += [(kind, slug(n), n, i) for i, n in enumerate(names)]
    return rows
