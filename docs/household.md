# Home and life (`household`)

Everything the household has to keep doing, in one place: daily, weekly, monthly and yearly jobs, from vacuuming and
washing the bed linen to the tax return, plus dates World Assistant already knows (a car's MOT and tax). Each job can
be assigned, reminds the person it is for on their own phone, and is ticked off with a record of who did it and when.

The **Tasks** tab (`/household`). Switch it on in Admin → Modules (Household and post).

## Jobs

- **What and where**: a title, an area (home, kitchen, laundry, garden, car, money and admin, health, safety, pets),
  optionally a **room**, and notes.
- **How often**: a quick choice (every day, every other day, twice a week on Monday and Thursday, every week, every two
  weeks, every month, every three or six months, every year), once by a date, or **Something else…** for any rule:
  - *every so often, from when it was last done*: vacuuming a week after the last time;
  - *on a schedule*: every other Tuesday (the bins), the 1st or the last day of each month, 31 January each year (the
    tax return). A missed one stays due, shown as overdue, until it is done or skipped; doing it early covers that
    date (a return filed on 20 January covers 31 January), so the next one is a year on;
  - *once*, by a date.
- **Coming up**: how many days ahead it shows in "Coming up" (and, if chosen, when the first reminder goes).
- **Who**: people from the People page (add children, or anyone without a login, there). Several people share a job;
  with **Take turns**, one person each time, in order. Nobody ticked: the room's people, if it is a room's job and the
  room has any; otherwise anyone's.
- **Remind**: on the day and each day it is overdue; or also when it comes into view; or never.

**Add common jobs** offers a starter library (vacuum, bed linen, towels, bathroom, kitchen, fridge, kettle, bins,
plants, lawn, gutters, smoke alarms, radiators, boiler service, Self Assessment and payment on account, TV licence,
insurance renewals, car service, tyres, dentist, eye test, pet treatments), each with how often to change before adding;
each can be changed afterwards.

## Rooms

The **Rooms** card lists Home Assistant's areas as the Rooms page has them: areas merged there into one room (a
"Downstairs loo" and a "Ground floor loo" that are the same room) are one room here too, shown under the room kept
"(with Downstairs loo)". A job or people given to an area before it was merged follow it into its room. For each:

- **its people**: whoever looks after it (a child's bedroom to that child). The room's jobs go to them, and remind
  them, unless a job names someone else; change them and every such job follows.
- **Cleaning jobs**: tidy, vacuum, dust, mop, change the bed linen, the toilet and basin, wipe the surfaces, empty the
  bins, windows and mirrors, skirting boards and switches, sort the wardrobe, each with how often. The ones that suit the
  room are ticked already (bed linen for a bedroom, the toilet for a bathroom). One already added for that room is left
  alone. Each shows with the room's name and can be changed like any other job.

Filter the list by room at the top.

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
  straight to the planner (needs the Shopping module set up, with KitchenOwl's household chosen). Each day also says
  whether it is a school day (lunches to plan), a school holiday or INSET day (from the Bus route log's school
  calendar), or a bank holiday, and lists what is in the calendar (events accepted from the inbox, and the shared
  calendar);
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

Over MCP (Claude, or any MCP client) and Siri:

- `household_due`: what is overdue or due soon, for the person asking (with the unassigned ones), a named person, or
  everyone; optionally one room.
- `household_add`: a new job: what, how often (the quick choices, or once with a date), for whom (names from the People
  page; the person asking by default), a room, an area.
- `household_done`: tick a job off by name (and room, when several rooms have one).

Who is asking is the person signed in through Tailscale. An assistant reached from outside cannot be signed in, so it
names the person: "what are Person B's jobs", "Person B did the bins" (`by`). A signed-in person is always recorded
as themselves.

## API

| | |
|---|---|
| `GET /v1/household` | every job with due date, status (overdue, today, soon, later, done), who it is for now and the last time it was done |
| `POST /v1/household/jobs`, `PUT`/`DELETE /v1/household/jobs/{id}` | add, change, delete a job |
| `POST /v1/household/jobs/{id}/done`, `/skip`, `/undo` | tick off (with `note`), skip, take back |
| `GET /v1/household/jobs/{id}/history` | each time it was done or skipped |
| `GET`/`POST /v1/household/starters` | the starter library; add the chosen ones (`keys`, `assignees`, `often` per key) |
| `GET /v1/household/rooms` | each room, its people and the cleaning jobs it could have (`suggested`, `added`) |
| `PUT /v1/household/rooms/{id}` | the room's people (`people`) |
| `POST /v1/household/rooms/{id}/cleaning` | cleaning jobs for the room (`tasks`: `key`, optional `often`) |
| `GET`/`PUT /v1/household/settings` | the reminder hour |
| `GET /v1/shopping/menu?days=7` | (Shopping) each day's recipes from KitchenOwl's planner, the empty days, and the planner's link |

## From the shared inbox
Things to do accepted on the Inbox page (a form to return, a trip to pay for) join the list by themselves, in the Family area, with their link, and are reminded and ticked off like any job. See [inbox.md](inbox.md).
