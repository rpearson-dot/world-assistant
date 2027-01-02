# Schools

Every school and college in the UK, each nation from its own government's open list, with no key.

- **Wales**: the Welsh Government's DataMapWales layers of maintained schools and pupil referral units (code, sector, governance, Welsh-medium category, type, religious character, address, pupils, position).
- **Scotland**: the Scottish Government's "School contact details" spreadsheet (SEED code, authority, departments, denomination, roll, Gaelic medium), placed by postcode from Code-Point Open.
- **Northern Ireland**: the Department of Education's school-level enrolment spreadsheets (DE reference, management type, enrolment, free school meals where given), placed by postcode through postcodes.io.
- School ids are the URN in England and `wal-`, `sco-` or `ni-` and the nation's reference elsewhere. Results are England only: no other nation publishes them school by school as open data. Each nation is fetched weekly and on its own: one list failing leaves the others.

## England

- **The register** comes from [Get Information about Schools](https://get-information-schools.service.gov.uk/) (GIAS): its daily "all establishment data" file, fetched weekly by the `schools_sync` job (a daily job that acts only when the register is a week old). About 50,000 schools, open and closed; only open ones are shown nearby. Kept: phase, ages, type, trust, size and capacity, free school meals, religious character, admissions, sixth form, last Ofsted inspection, address, website and phone. **Not kept:** the headteacher's name, or anyone else's.
- **Results and pupils** come from [Explore Education Statistics](https://explore-education-statistics.service.gov.uk/) (EES) when a school is first looked at, and are kept 30 days (they are published once a year):
  - key stage 2 (end of primary) for schools teaching ages 7 to 11;
  - key stage 4 (GCSE) for secondary schools;
  - 16 to 18 for sixth forms and colleges;
  - the January census (pupils and their characteristics) for state-funded schools.
  
  Each is the newest year, for all pupils. Suppressed figures (published as c, x, z or low) are left out, never shown as numbers. The headline figures are picked by name (Attainment 8, Progress 8, reading, writing and maths at the expected standard...); the rest are in the answer's `values`.

## Where it shows
- **Here**: a "Schools" part, by phase, nearest first; tap a school for its results and links (GIAS, Ofsted reports, the DfE's performance tables, its website).
- **Tell me about** a place: the schools within 1.5 km.
- **The assistant**: `schools_near` and `school` (by URN or name).
- **API**: `GET /v1/schools/near?lat=&lon=&km=&phase=`, `GET /v1/schools/search?q=`, `GET /v1/schools/{urn}`.

## Licence
Both sources are Crown copyright under the Open Government Licence v3.0.

## Disadvantaged pupils and funding
- **Results for disadvantaged pupils** (England): beside each headline figure, where Explore Education Statistics publishes a "Disadvantaged" breakdown for the school.
- **Pupil premium** (England): each school's allocation for the financial year from GOV.UK's published spreadsheet. Only the deprivation (FSM6) element is published per school; the service and looked-after child elements are not.
- **Pupil Development Grant** (Wales): each school's allocation for the academic year from gov.wales.
- Both are read monthly by `schools_sync`.

## Exam boards
No official source says which board a school uses for each subject: the Department for Education's data names the qualification, not the awarding body, and the boards do not publish their centres. When asked (`GET /v1/schools/{id}/boards`, the `school_exam_boards` tool, or "Exam boards" on a school's card), World Assistant reads the school's own website: its home page, then the pages linked from it about the curriculum, subjects, options, exams, GCSE, A level or the sixth form, and the PDFs and shared Google Sheets where many schools list subjects, boards and codes.

- A board (AQA, Pearson Edexcel, Pearson BTEC, OCR, WJEC, Eduqas, CCEA, SQA, Cambridge International, IB) named in the same line or row as a subject, or just after a subject heading, is given with its page.
- The board's own code for the subject is given where the school says it (`codes`: AQA 8461, Edexcel 9MA0). It also tells a GCSE from an A level where the school does not.
- Where the exams office publishes one list of subjects and boards, that list is the answer, and passing mentions on other pages are left out.
- A sixth form with its own website: `GET /v1/schools/boards?url=`.
- An answer is kept until the next 1 July to 1 October: monthly from July to October (when a school may change a board for the new school year, `schools_sync` reads again the schools already asked about, 20 a day), then until the next July. When nothing was found it is kept two days. `?refresh=1` reads again.
- A site that does not say is reported as such; nothing is guessed.

## Term dates
No official source publishes these either. `GET /v1/schools/{id}/calendar` (or `/v1/schools/calendar?url=` for a college or a school not in the lists), the `school_calendar` tool and "Term dates" on a school's card read them from the school's own website: web pages, PDFs and shared Google Sheets.

- **What comes back:** `terms`, `breaks`, `inset` and `notes` (mocks, exams, results days), each with its `year`, the `page` and the `line` it was read from, for a person to check. `calendar` is the same in World Assistant's own school calendar shape, ready to save.
- **`unsure`:** lines that look like dates but could not be read safely, each with why: no year, a weekday that is not that date's, only one end of a term, two pages that disagree. Never put among the rest.
- **`documents`:** exam and mock timetables as links, and term dates drawn as a grid. Timetables are not read: every school lays them out its own way, many give lesson periods, not times, and some name pupils.
- **Years** come from the date, or from the school year or term named above it ("2026-27", "Spring Term 2027"). Numbers alone (03/04/2027) are day first for UK schools; elsewhere they are `unsure`.
- **Kept** 30 days (two when nothing was found, one for a web address). `?refresh=1` reads again.
- **Not found:** dates in a picture, on a page that only a script draws, or behind a sign-in.

## How a school's site is read
Only when someone asks about that school: at most 12 pages and 4 documents, one a second, about 45 seconds in all, and 30 schools an hour. Public addresses only, each redirect checked. It says who it is, and a page that refuses it is left alone. robots.txt is for programs that gather pages by themselves, so a lookup someone asked for is not held to it, as their browser would not be; the yearly reading again by `schools_sync` is.

## Revision Assistant
Revision Assistant can ask for a school's exam boards and term dates to fill in its school calendars. In World Assistant, make a client called Revision Assistant with Read access limited to `/v1/schools`, and give its token to Revision Assistant (For parents, "World Assistant (school lookups)"). It only sends a school's name, id or web address.
