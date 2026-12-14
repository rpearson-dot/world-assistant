"""The starter library: common household jobs, one tap each on the page, all editable afterwards.

Each is (key, title, area, rule, lead_days). A rule on a schedule gets its start filled in (the next such day) when it
is added."""

from __future__ import annotations

from typing import Any

AREAS = {"home": "Home", "kitchen": "Kitchen", "laundry": "Laundry", "garden": "Garden", "car": "Car", "money": "Money and admin",
         "health": "Health", "safety": "Safety", "pets": "Pets",
         "family": "Family (school and clubs)"}  # fmt: skip

STARTERS: list[tuple[str, str, str, dict[str, Any], int]] = [
    ("vacuum", "Vacuum", "home", {"every": 1, "unit": "week"}, 1),
    ("dust", "Dust", "home", {"every": 2, "unit": "week"}, 2),
    ("bathroom", "Clean the bathroom", "home", {"every": 1, "unit": "week"}, 1),
    ("kitchen", "Clean the kitchen surfaces and hob", "kitchen", {"every": 1, "unit": "week"}, 1),
    ("fridge", "Clean out the fridge", "kitchen", {"every": 1, "unit": "month"}, 3),
    ("kettle", "Descale the kettle", "kitchen", {"every": 2, "unit": "month"}, 3),
    ("dishwasher", "Clean the dishwasher filter", "kitchen", {"every": 1, "unit": "month"}, 3),
    ("bedlinen", "Wash the bed linen", "laundry", {"every": 1, "unit": "week"}, 1),
    ("towels", "Change the towels", "laundry", {"every": 1, "unit": "week"}, 1),
    ("bins", "Put the bins out", "home", {"every": 1, "unit": "week", "from": "schedule", "weekdays": [1]}, 0),
    ("plants", "Water the house plants", "home", {"every": 1, "unit": "week"}, 0),
    ("lawn", "Mow the lawn", "garden", {"every": 2, "unit": "week"}, 2),
    ("gutters", "Clear the gutters", "garden", {"every": 1, "unit": "year"}, 14),
    ("smoke", "Test the smoke and CO alarms", "safety", {"every": 1, "unit": "month", "from": "schedule", "monthday": 1}, 2),
    ("radiators", "Bleed the radiators", "home", {"every": 1, "unit": "year", "from": "schedule", "month_day": "10-01"}, 14),
    ("boiler", "Book the boiler or heat pump service", "home", {"every": 1, "unit": "year"}, 30),
    ("tax_return", "Self Assessment tax return (and pay)", "money", {"every": 1, "unit": "year", "from": "schedule", "month_day": "01-31"}, 45),
    ("poa", "Second payment on account (Self Assessment)", "money", {"every": 1, "unit": "year", "from": "schedule", "month_day": "07-31"}, 21),
    ("tv_licence", "Renew the TV licence", "money", {"every": 1, "unit": "year"}, 30),
    ("home_insurance", "Home insurance renewal: compare before it renews", "money", {"every": 1, "unit": "year"}, 30),
    ("car_insurance", "Car insurance renewal: compare before it renews", "car", {"every": 1, "unit": "year"}, 30),
    ("car_service", "Book the car's service", "car", {"every": 1, "unit": "year"}, 30),
    ("tyres", "Check the tyre pressures and tread", "car", {"every": 1, "unit": "month"}, 3),
    ("dentist", "Dentist check-up", "health", {"every": 6, "unit": "month"}, 21),
    ("optician", "Eye test", "health", {"every": 2, "unit": "year"}, 30),
    ("flea", "Flea and worming treatment", "pets", {"every": 1, "unit": "month"}, 2),
    ("menu", "Plan the menu (KitchenOwl)", "kitchen", {"every": 1, "unit": "week", "from": "schedule", "weekdays": [6]}, 1),
]
# How often, in plain words, for the quick choices on the page (a rule each; "twice a week" keeps to Monday and
# Thursday, starting today, the others count from when it was last done)
OFTEN: dict[str, tuple[str, dict[str, Any]]] = {
    "daily": ("Every day", {"every": 1, "unit": "day"}),
    "2days": ("Every other day", {"every": 2, "unit": "day"}),
    "twice_week": ("Twice a week (Mon and Thu)", {"every": 1, "unit": "week", "from": "schedule", "weekdays": [0, 3]}),
    "weekly": ("Every week", {"every": 1, "unit": "week"}),
    "fortnightly": ("Every two weeks", {"every": 2, "unit": "week"}),
    "monthly": ("Every month", {"every": 1, "unit": "month"}),
    "quarterly": ("Every three months", {"every": 3, "unit": "month"}),
    "half_yearly": ("Every six months", {"every": 6, "unit": "month"}),
    "yearly": ("Every year", {"every": 1, "unit": "year"}),
}

# Cleaning a room: (key, task, how often by default, which rooms it suits by name: None for any room)
CLEANING: list[tuple[str, str, str, tuple[str, ...] | None]] = [
    ("tidy", "Tidy", "daily", None),
    ("vacuum", "Vacuum", "weekly", None),
    ("dust", "Dust", "fortnightly", None),
    ("mop", "Mop the floor", "weekly", ("kitchen", "bath", "shower", "toilet", "wc", "loo", "lav", "utility", "hall", "en suite", "ensuite", "en-suite", "cloak")),
    ("bedlinen", "Change the bed linen", "weekly", ("bed", "nursery", "guest")),
    ("bathroom", "Clean the toilet, basin, bath and shower", "weekly", ("bath", "shower", "toilet", "wc", "loo", "lav", "en suite", "ensuite", "en-suite", "cloak")),
    ("surfaces", "Wipe the surfaces", "weekly", None),
    ("bins", "Empty the bins", "weekly", None),
    ("windows", "Clean the windows and mirrors", "monthly", None),
    ("skirting", "Skirting boards, doors and light switches", "quarterly", None),
    ("wardrobe", "Sort the wardrobe and drawers", "half_yearly", ("bed",)),
]


def suits(task: tuple[str, str, str, tuple[str, ...] | None], *names: str) -> bool:
    """Whether a cleaning task is offered for a room by default (bed linen for bedrooms, the toilet for bathrooms), by
    its name or the name of any room merged into it ("Downstairs loo" merged into "Ground floor WC")."""
    words = task[3]
    return words is None or any(w in n.lower() for n in names for w in words)


# starters that tick themselves off (the household.checks point): the menu, once KitchenOwl has a recipe for each day
TICKS = {"menu": "menu"}
