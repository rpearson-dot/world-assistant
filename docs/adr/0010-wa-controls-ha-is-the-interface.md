# 0010 — World Assistant controls devices; Home Assistant is the main interface

**Status:** accepted, 2026-11-28. Supersedes the last paragraph of [0008](0008-domain-modules.md) ("WA reports, HA acts").

## Context
0008 kept World Assistant to reporting and left every change to Home Assistant automations. Since then WA has taken on the car charger (its own OCPP server and the ocpp2mqtt bridge), the air conditioners, the heat pump's hot water, and now the inverter, and the planner needs to share one power budget between them. Split across Home Assistant packages that cannot be done: each automation decides for itself. Home Assistant has also become the main place many users see and operate the house, not the place where the house's logic lives.

## Decision
- **World Assistant decides and acts** for the flexible loads (car, battery, hot water, air conditioning, later appliances), through the planner's one plan (see `claude/flexible-loads-design.md`).
- **Home Assistant is the main user interface.** Every device WA reads or controls is offered to Home Assistant (MQTT discovery) as entities a user can see and use, and the settings that matter (mode, behaviours, quiet hours) should be reachable there. The WA pages stay for set-up and detail.
- **Nothing acts without a path back.** Every controlling module starts in **shadow**: it records what it would do and why, and sends nothing, until a per-module (and per-behaviour) setting is switched to act. Every change that is sent is kept with its reason and outcome, and is read back to confirm where the device allows.
- **One writer per setting.** While an existing Home Assistant automation writes a device's settings (the energy plan's inverter slots), the WA module for that device stays in shadow. Moving a job from Home Assistant to WA is a switch, not an overlap.
- Comfort and safety floors, quiet hours and the device's own limits always win over cost.

## Consequences
Control logic moves into WA, where it is shared, tested and logged; Home Assistant packages that duplicate it (the energy plan) are retired one at a time. Credentials for controlled devices are held by WA (Modules page), so they are handled like the other keys. Home Assistant stays optional for WA's own pages.
