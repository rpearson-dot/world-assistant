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
No official source says which board a school uses for each subject: the Department for Education's data names the qualification, not the awarding body, and the boards do not publish their centres. When asked (`GET /v1/schools/{id}/boards`, the `school_exam_boards` tool, or "Exam boards" on a school's card), World Assistant reads the school's own website: its home page and up to 12 pages linked from it about the curriculum, subjects, options, exams, GCSE, A level or the sixth form. A board (AQA, Pearson Edexcel, Pearson BTEC, OCR, WJEC, Eduqas, CCEA, SQA, Cambridge International, IB) named on the same line as a subject, or just after a subject heading, is recorded with its page. It obeys robots.txt, reads public addresses only, web pages only (no PDFs), one page a second, and keeps the answer until the next 1 July to 1 October: monthly from July to October (when a school may change a subject's board for the new school year, `schools_sync` reads again the schools already asked about, 20 a day), then until the next July. A site that does not say is reported as such; nothing is guessed.

## Revision Assistant
Revision Assistant can ask for a school's exam boards to fill in its school calendars. In World Assistant, make a client called Revision Assistant with Read access limited to `/v1/schools`, and give its token to Revision Assistant (For parents, "World Assistant (school lookups)"). It only sends a school's name or id.
