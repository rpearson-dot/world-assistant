# Roadmap

Ideas parked for later. None of these are built. What is built is in the [README](../README.md) and the
[changelog](../CHANGELOG.md).

* **Ticketmaster Inventory Status (live ticket availability):** says whether an event has tickets, few left,
  or none (`TICKETS_AVAILABLE`, `FEW_TICKETS_LEFT`, `TICKETS_NOT_AVAILABLE`), near real time, for up to ~350
  events per request. Not open to a normal key: access is for authorised clients by email request
  (devportalinquiry@ticketmaster.com) and is under the Partner API terms, so a personal project may not
  qualify. The Discovery API we already use gives only the sale status and sale window, not seats left.
  If access is ever granted: a separate key secret, one batched call per search for the Ticketmaster
  events on the page, never mixing sources or regions in one batch.
* **More event sources:** many local councils and venues publish no event feed, so local events there would
  have to be entered by hand. Skiddle and Ticketmaster are built (see docs/data-sources.md).
* **Live traffic journey times:** needs a traffic-aware routing provider (TomTom, HERE or similar);
  check its terms on traffic-aware routing and on storing results first.
* **Fill-up and efficiency log, and insurance reminders.** (Tax and MOT are built: the Vehicles page, from DVLA
  and DVSA.)
* **Dover to Calais crossings (ferries and Eurotunnel):** parked (Oct 2026). Looked for feeds and found none
  offered: Port of Dover, P&O, DFDS and Irish Ferries publish only web pages and social posts for people, no
  API or open data. Eurotunnel's own website board (`.../api/v1/departures/GetCombinedBoardResults`) is
  undocumented and token-protected; terms unchecked. Revisit if an operator offers a feed, or by asking
  Port of Dover and Eurotunnel whether they share data with personal projects.
* **3rd party modules, next steps** (3rd party modules themselves are built in 0.55.0: [guide](outside-modules.md)):
  a directory of modules people have published; letting one module offer an API to another, with the owner's
  agreement; an end-to-end check in CI that builds the example module, installs it in a real stack and removes it.
