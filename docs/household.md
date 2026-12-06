# Home and life (`household`)

Everything the household has to keep doing, in one place: daily, weekly, monthly and yearly jobs, from vacuuming and
washing the bed linen to the tax return, plus dates World Assistant already knows (a car's MOT and tax). Each job can
be assigned, reminds the person it is for on their own phone, and is ticked off with a record of who did it and when.

Inside → **Home and life** (`/household`). Switch it on in Settings → Modules (Home).

## Jobs

- **What and where**: a title, an area (home, kitchen, laundry, garden, car, money and admin, health, safety, pets)
  and notes.
- **How it repeats**:
  - *every so often, from when it was last done*: vacuuming a week after the last time;
  - *on a schedule*: every other Tuesday (the bins), the 1st or the last day of each month, 31 January each year (the
    tax return). A missed one stays due, shown as overdue, until it is done or skipped; doing it early covers that
    date (a return filed on 20 January covers 31 January), so the next one is a year on;
  - *once*, by a date.
- **Coming up**: how many days ahead it shows in "Coming up" (and, if chosen, when the first reminder goes).
- **Who**: people from the People page (add children, or anyone without a login, there). Several people share a job;
  with **Take turns**, one person each time, in order. Nobody ticked: anyone's.
- **Remind**: on the day and each day it is overdue; or also when it comes into view; or never.

**Add common jobs** offers a starter library (vacuum, bed linen, towels, bathroom, kitchen, fridge, kettle, bins,
plants, lawn, gutters, smoke alarms, radiators, boiler service, Self Assessment and payment on account, TV licence,
insurance renewals, car service, tyres, dentist, eye test, pet treatments); each can be changed afterwards.

## Ticking off

The tick box marks it done by whoever is acting: the person signed in through Tailscale. When that cannot be told, it
is recorded as **someone**. A note is optional (the assistant takes one). **Skip** covers this time without doing it,
marked skipped. Unticking within a day takes it back. **History** lists every time, by whom and for which due date.

## Dates other modules know

A module offers dates at the module SDK's `household.due` point, and they join the page by themselves, to be
assigned, reminded and ticked off ("booked"). Its title and date are the module's; who, how far ahead and the
reminder are yours. When the module's date moves on (the MOT was passed and runs to next year), the job is due again.
Today: **Tax and MOT** offers each vehicle's MOT expiry (six weeks ahead) and tax due date (two weeks ahead).

## The menu (KitchenOwl)

KitchenOwl already plans meals: in its **Planner**, choose recipes and give each a day, and their ingredients are
offered on the shopping list. So the menu is planned there, and Home and life:

- shows **This week's menu** from KitchenOwl's planner, day by day, with the days that have nothing planned and a link
  straight to the planner (needs the Shopping module set up, with KitchenOwl's household chosen);
- offers **Plan the menu (KitchenOwl)** in the starter library: every Sunday by default; tick another weekday too (say
  Wednesday) to plan twice a week;
- lets that job **tick itself off**: once every day from the day after it is due until the next planning day has a
  recipe in KitchenOwl (Sunday's planning covers Monday to Wednesday when it is next planned on Wednesday), it is
  marked done by "World Assistant (shopping)". Planned early counts. Any job can be set to tick itself this way
  (**Ticks itself when**), from the ways the modules that are on offer (the module SDK's `household.checks` point).

## Reminders

Sent once an hour's check finds them, at the household's reminder hour (08:00 by default, on the page), through
Notifications (the **Household jobs** kind). Each goes to the assigned person's **own topic**: the Notifications page
lists each person's topic to subscribe to on their own phone. A job nobody is assigned to goes to the household's
topic. Quiet hours apply. Each reminder goes once (an overdue one once a day).

## The assistant

`household_due` (what is overdue or due soon, for the person asking with the unassigned ones, or for everyone) and
`household_done` (tick a job off by name, as the person asking).

## API

| | |
|---|---|
| `GET /v1/household` | every job with due date, status (overdue, today, soon, later, done), who it is for now and the last time it was done |
| `POST /v1/household/jobs`, `PUT`/`DELETE /v1/household/jobs/{id}` | add, change, delete a job |
| `POST /v1/household/jobs/{id}/done`, `/skip`, `/undo` | tick off (with `note`), skip, take back |
| `GET /v1/household/jobs/{id}/history` | each time it was done or skipped |
| `GET`/`POST /v1/household/starters` | the starter library; add the chosen ones (`keys`, `assignees`) |
| `GET`/`PUT /v1/household/settings` | the reminder hour |
| `GET /v1/shopping/menu?days=7` | (Shopping) each day's recipes from KitchenOwl's planner, the empty days, and the planner's link |
