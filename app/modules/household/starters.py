"""The starter library: common household jobs, one tap each on the page, all editable afterwards.

Each is (key, title, area, rule, lead_days). A rule on a schedule gets its start filled in (the next such day) when it
is added."""

from __future__ import annotations

from typing import Any

AREAS = {"home": "Home", "kitchen": "Kitchen", "laundry": "Laundry", "garden": "Garden", "car": "Car", "money": "Money and admin",
         "health": "Health", "safety": "Safety", "pets": "Pets"}  # fmt: skip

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
# starters that tick themselves off (the household.checks point): the menu, once KitchenOwl has a recipe for each day
TICKS = {"menu": "menu"}
