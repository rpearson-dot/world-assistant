"""Application settings.

Plain settings come from WA_* environment variables. Secrets come from one place,
app/secretstore.py: an optional key vault, then files under /run/secrets, then the
environment.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

from app import secretstore

SECRETS_DIR = Path(os.environ.get("WA_SECRETS_DIR", "/run/secrets"))


def read_secret(name: str, default: str = "") -> str:
    """Return the secret called `name` from the configured key vault, the secrets directory
    (<name> or <name>.txt) or the upper-cased environment variable. See app/secretstore.py."""
    return secretstore.read_secret(name, SECRETS_DIR, default)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WA_", extra="ignore")

    env: str = "production"
    log_level: str = "INFO"

    # Requests from the local network need no token (app/localnet.py). WA_LOCAL_HOSTS adds host names that
    # count as home ones (comma separated), beyond IP addresses, single-label names and .lan/.local and so on.
    local_no_token: bool = True
    local_hosts: str = ""
    # The Tailscale sidecar's name on the stack's network (docker-compose.tailscale.yml sets it). Its browser
    # requests from signed-in tailnet users need no token for the web pages; the API, MCP and Siri still do.
    tailscale_proxy: str = ""
    tailnet_web_no_token: bool = True
    # The stack's own front door (docker-compose.yml sets wa-proxy). Requests through it say, in X-WA-Peer and
    # X-WA-Hops, who connected and whether another proxy came first; believed only from this container.
    front_proxy: str = ""

    db_host: str = "wa-db"
    db_port: int = 5432
    db_name: str = "worldassistant"
    db_user: str = "worldassistant"

    # Shared Redis: every key this app writes is prefixed "wa:".
    redis_url: str = "redis://wa-redis:6379/0"

    # The MQTT broker Home Assistant uses. Empty: nothing is published (Home Assistant is optional).
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_user: str = ""
    mqtt_publish_port: int = 1883  # the bundled broker's port on this server, shown on the /ha page
    # TLS to the broker (docs/mqtt-tls.md). The certificate must match WA_MQTT_HOST; WA_MQTT_TLS_CA is only
    # needed for a private certificate authority (a public one, such as Let's Encrypt, is trusted already).
    mqtt_tls: bool = False
    mqtt_tls_ca: str = ""
    mqtt_enabled: bool = True
    mqtt_topic_prefix: str = "world_assistant"
    mqtt_discovery_prefix: str = "homeassistant"
    # Home Assistant sensors: the worker reads this API and publishes the results over MQTT.
    ha_publish: bool = True
    ha_api_url: str = "http://api:8000"
    ha_interval_min: int = 5
    # Extra places Home Assistant can ask for events at (on top of its home zone). Each place costs
    # (24 / refresh) searches a day on every events source, so the number is capped and they time out.
    ha_locations_max: int = 8
    ha_location_ttl_days: int = 30  # a place not renewed for this long is dropped
    ha_location_pressure_ttl_days: int = 7  # the shorter time once 75% of the cap is used
    ha_location_refresh_h: int = 12  # how often each place's events are searched again
    ha_location_radius_km: float = 8.0
    ha_location_days: int = 7
    ha_fuel_max_age_h: float = (
        720.0  # fuel prices up to this old are published; the dashboards show each price's age
    )
    ha_routes_max: int = 12  # trips (one direction each) Home Assistant may add; they are routed locally, so no provider cost

    # The map page. Tiles are the one thing a browser fetches from outside; point these at your own
    # tile server to stop that. The attribution is shown on the map and the licence requires it.
    map_tile_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_tile_attribution: str = "© OpenStreetMap contributors"
    map_max_zoom: int = 19

    # The knowledge graph (optional, docker-compose.graph.yml). Neo4j holds relationships derived
    # from Postgres and owns no data of its own: it can be dropped and rebuilt at any time.
    graph_enabled: bool = False
    worker_max_mb: int = 1500  # the worker restarts itself between jobs above this (app/workermem.py); 0: never
    graph_url: str = "bolt://wa-graph:7687"
    graph_user: str = "neo4j"
    enrich_refresh_limit: int = 120  # companies re-read from Companies House each day (it allows 600 calls in 5 minutes)
    enrich_seed_limit: int = 12  # new businesses and venues near your places looked into each day
    buzz_area_limit: int = 12  # areas read on Bluesky each 15 minutes
    buzz_backfill_pages: int = 8  # pages of an area's history read at each poll until it has four weeks
    graph_near_km: float = 3.0  # how close a station or location must be to a place to be "near" it
    graph_along_km: float = 2.0  # how close a station must be to a corridor to be "along" it

    # Shopping (docs/shopping.md). Set by docker-compose.kitchenowl.yml and docker-compose.supermarket.yml; empty means
    # that part is not installed. The public URL is the address the family's KitchenOwl apps use (on the tailnet).
    kitchenowl_url: str = ""
    kitchenowl_public_url: str = ""
    ollama_url: str = ""  # the bundled model for the shared inbox (docker-compose.ollama.yml: http://ollama:11434)
    ollama_model: str = ""  # the model it downloads (WA_OLLAMA_MODEL)
    ollama_vision_model: str = ""  # the bundled Ollama's vision model, for pages that are hard to read (setup asks)
    ntfy_url: str = ""  # the ntfy server World Assistant posts to (docker-compose.tailscale.yml: http://ntfy:80)
    ntfy_public_url: str = (
        ""  # the address the phone subscribes to (https://<device>.<tailnet>:8443)
    )
    supermarket_url: str = ""
    # Records (docs/records.md). docker-compose.paperless.yml sets the archive's addresses (inside the stack, and the one
    # people use on the tailnet); docker-compose.scanner.yml sets where the scan listener leaves the pages it receives.
    paperless_url: str = ""
    paperless_public_url: str = ""
    paperless_user: str = "admin"
    scans_dir: str = ""

    # National Highways allows 10 calls per subscription key per minute.
    # Stay under it so retries and clock skew never trip the upstream limit.
    nh_rate_limit_per_minute: int = 8
    nh_base_url: str = "https://api.data.nationalhighways.co.uk"

    # Raw-response capture (temporary: used to learn real payload shapes).
    nh_capture_enabled: bool = False
    nh_capture_retention_days: int = 3
    # Live polling of closures, speed limits and signs, stored in Postgres.
    nh_poll_enabled: bool = False
    local_tz: str = "Europe/London"
    syslog_port: int = (
        5514  # the host's UDP port for the network module's syslog listener (WA_SYSLOG_PORT)
    )
    bus_poll_enabled: bool = True
    bus_live_enabled: bool = (
        True  # GPS positions of followed buses (needs the BODS key), inside the journey window only
    )
    ticketmaster_base_url: str = ""  # empty = https://app.ticketmaster.com/discovery/v2
    skiddle_base_url: str = ""  # empty = https://www.skiddle.com/api/v1
    pollen_base_url: str = ""  # empty = https://www.polleninformation.at/api/forecast/public
    pollen_country: str = "GB"  # two-letter country code the pollen service is asked about
    pollen_grid_step_deg: float = 1.0  # spacing of the nationwide pollen lattice (0.25 to 3)
    # The provider allows 40 requests a day per key. Everything draws from one budget below that.
    pollen_daily_limit: int = 36
    pollen_grid_calls_per_run: int = (
        12  # the grid job runs twice a day: about every point every two days
    )
    pollen_reserve_calls: int = 6  # kept back from the grid for saved places and live look-ups
    nr_base_url: str = ""  # National Rail (Rail Data Marketplace) base URL; empty = the default
    tfl_naive_tz: str = "Europe/London"  # zone for TfL times that carry no offset
    valhalla_url: str = "http://valhalla:8002"
    geocoder_url: str = "https://nominatim.openstreetmap.org"  # place-name search; point at a self-hosted Nominatim to avoid the public one
    fuel_poll_enabled: bool = False
    codepoint_poll_enabled: bool = False  # the compose file turns it on; CI and tests leave it off
    boundary_poll_enabled: bool = False  # the compose file turns it on; CI and tests leave it off
    tfwm_base_url: str = ""  # default https://api.tfwm.org.uk; the portal documents plain http, which this will not use unasked
    boundary_kinds: str = "region,county,district"  # also: ward, parish, constituency (much bigger)
    boundary_simplify_m: float = 20.0  # metres of detail dropped from each boundary as it is loaded
    boundary_url: str = "https://api.os.uk/downloads/v1/products/BoundaryLine/downloads?area=GB&format=GeoPackage&redirect"
    usrn_poll_enabled: bool = False  # large (a million and more streets), so opt in
    usrn_url: str = "https://api.os.uk/downloads/v1/products/OpenUSRN/downloads?area=GB&format=GeoPackage&redirect"
    events_sync_enabled: bool = (
        True  # copies what's on near your places every six hours; needs an events key
    )
    events_sync_days: int = 14
    events_sync_places: int = 20  # was 5: places past the fifth (by name) had no events at all
    events_sync_pages: int = (
        3  # pages of 100 per place and source; a 10 km circle in London fills one in a day
    )
    events_sync_radius_km: float = 10.0
    codepoint_url: str = "https://api.os.uk/downloads/v1/products/CodePointOpen/downloads?area=GB&format=CSV&redirect"
    tflroads_poll_enabled: bool = False  # the compose file turns it on; CI and tests leave it off
    tfl_stations_poll_enabled: bool = (
        False  # TfL stations' layout, facilities and lift closures; compose turns it on
    )
    # UK Power Networks (London, South East, East): power cuts, street works. Reads nothing unless
    # a saved place is on their network. The compose file turns it on.
    ukpn_poll_enabled: bool = False
    ukpn_fault_interval_min: int = 60  # how often power cuts are read normally
    ukpn_fault_alert_interval_min: int = (
        15  # while a cut affects home (the job runs every 15 minutes and decides)
    )
    # GRIDSERVE's EV chargers (their open data API, needs a key): sites, chargers and whether each works, prices.
    # The compose file turns it on; it reads nothing without the key.
    gridserve_poll_enabled: bool = False
    gridserve_interval_min: int = 60  # the whole network (about 2 MB) each read: hourly by default
    # Bus disruptions published to BODS (SIRI-SX) by 12 or so authorities, none of them London or the Midlands
    # yet: off unless you live where they publish (python -m app.modules.bods.sources.bods.disruptions_probe shows it).
    bus_disruptions_poll_enabled: bool = False
    bus_disruptions_km: float = (
        25.0  # kept when a stop or place it names is this close to a saved place
    )
    bus_disruptions_stale_days: int = (
        90  # an open-ended one that started longer ago than this is dropped
    )
    # Tradeinn's shops the Outdoors list searches (trekkinn, bikeinn, snowinn, runnerinn, waveinn...); empty: none
    outdoors_tradeinn_shops: str = "trekkinn,bikeinn"
    # Sigma Sports: searched for items without a link (False: only its pasted product links are read). Its search
    # address is found by trying the likely ones; this sets it instead, with {q} where the words go.
    outdoors_sigma: bool = True
    outdoors_sigma_search: str = ""
    # Shops whose price is shown beside the cheapest even when it is not the cheapest (a local shop to collect from),
    # by name as the page shows it; Bikesy deals at the shop count too.
    outdoors_preferred_shops: str = "Sigma Sports"
    # Data Thistle's free tier allows 1,000 requests a month: stop at this many, leaving room for checks by hand
    datathistle_monthly_limit: int = 900
    # what3words' free plan: 100 three-word look-ups (words to a place) a month; stop short of it. Showing the words for
    # a place is not counted.
    what3words_monthly_limit: int = 90
    # Which bank holidays count (GOV.UK's feed): england-and-wales, scotland or northern-ireland
    bank_holiday_division: str = "england-and-wales"
    energy_poll_enabled: bool = False  # the compose file turns it on; CI and tests leave it off
    # e.g. A-1234ABCD; with the octopus_api_key secret this finds the tariff. Set in .env (WA_OCTOPUS_ACCOUNT) as before,
    # or on the Setup / Modules page or the command-line walk (the octopus_account key); the page's value wins.
    octopus_account_env: str = Field("", validation_alias="WA_OCTOPUS_ACCOUNT")
    octopus_tariff: str = ""  # optional override, e.g. E-1R-COSY-22-12-08-A; needs no key
    flood_poll_enabled: bool = False  # the compose file turns it on; CI and tests leave it off
    naptan_poll_enabled: bool = False  # the compose file turns it on; CI and tests leave it off
    rail_codes_url: str = (
        "https://raw.githubusercontent.com/davwheat/uk-railway-stations/main/stations.csv"
    )
    naptan_url: str = "https://naptan.api.dft.gov.uk/v1/access-nodes?dataFormat=csv"
    fuel_price_interval_min: int = 30
    nh_live_interval_min: int = 10
    nh_planned_interval_hours: int = 2
    nh_planned_days: int = 14
    nh_planned_max_pages: int = 40
    # lower-left lat, lower-left lon, upper-right lat, upper-right lon (WGS84).
    # A rough box around M25 J10 -> M40 -> M42 -> M6. Tighten once we have data.
    nh_vms_bbox: str = "51.20,-2.05,52.60,-0.30"

    @property
    def db_password(self) -> str:
        return read_secret("postgres_password")

    @property
    def api_token(self) -> str:
        return read_secret("api_token")

    @property
    def tfl_app_key(self) -> str:
        """Optional: TfL allows a low unauthenticated rate, so an empty key still works."""
        return read_secret("tfl_app_key")

    @property
    def fuel_finder_client_id(self) -> str:
        return read_secret("fuel_finder_client_id")

    @property
    def fuel_finder_client_secret(self) -> str:
        return read_secret("fuel_finder_client_secret")

    @property
    def nr_access_token(self) -> str:
        return read_secret("nr_access_token")

    @property
    def ticketmaster_api_key(self) -> str:
        return read_secret("ticketmaster_api_key")

    @property
    def datathistle_token(self) -> str:
        return read_secret("datathistle_token")

    @property
    def datathistle_refresh_token(self) -> str:
        return read_secret("datathistle_refresh_token")

    @property
    def what3words_api_key(self) -> str:
        return read_secret("what3words_api_key")

    @property
    def octopus_api_key(self) -> str:
        return read_secret("octopus_api_key")

    @property
    def pihole_app_password(self) -> str:
        return read_secret("pihole_app_password")

    @property
    def bods_api_key(self) -> str:
        return read_secret("bods_api_key")

    @property
    def tfwm_app_id(self) -> str:
        return read_secret("tfwm_app_id")

    @property
    def tfwm_app_key(self) -> str:
        return read_secret("tfwm_app_key")

    @property
    def companies_house_api_key(self) -> str:
        return read_secret("companies_house_api_key")

    @property
    def charity_commission_api_key(self) -> str:
        return read_secret("charity_commission_api_key")

    @property
    def land_registry_api_key(self) -> str:
        return read_secret("land_registry_api_key")

    @property
    def tariffcompare_url(self) -> str:
        return read_secret("tariffcompare_url").rstrip("/")

    @property
    def tariffcompare_token(self) -> str:
        return read_secret("tariffcompare_token")

    @property
    def octopus_account(self) -> str:
        return read_secret("octopus_account") or self.octopus_account_env

    @property
    def guardian_api_key(self) -> str:
        return read_secret("guardian_api_key")

    @property
    def tmdb_api_key(self) -> str:
        return read_secret("tmdb_api_key")

    @property
    def alpha_vantage_api_key(self) -> str:
        return read_secret("alpha_vantage_api_key")

    @property
    def twelve_data_api_key(self) -> str:
        return read_secret("twelve_data_api_key")

    @property
    def bluesky_handle(self) -> str:
        return read_secret("bluesky_handle")

    @property
    def bluesky_app_password(self) -> str:
        return read_secret("bluesky_app_password")

    @property
    def ukpn_api_key(self) -> str:
        """Optional: the UK Power Networks portal answers some datasets without one."""
        return read_secret("ukpn_api_key")

    @property
    def gridserve_api_key(self) -> str:
        return read_secret("gridserve_api_key")

    @property
    def skiddle_api_key(self) -> str:
        return read_secret("skiddle_api_key")

    @property
    def redis_dsn(self) -> str:
        """redis_url with the redis_password secret added, unless the URL already carries a password."""
        pw = read_secret("redis_password")
        parts = urlsplit(self.redis_url)
        if not pw or parts.password or parts.scheme not in ("redis", "rediss"):
            return self.redis_url
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        netloc = f":{quote(pw, safe='')}@{host}" + (f":{parts.port}" if parts.port else "")
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))

    @property
    def pollen_api_key(self) -> str:
        return read_secret("pollen_api_key")

    @property
    def mqtt_active(self) -> bool:
        """Publishing to Home Assistant is on: a broker is set and nothing turned it off."""
        return self.mqtt_enabled and bool(self.mqtt_host.strip())

    @property
    def mqtt_password(self) -> str:
        return read_secret("mqtt_password")

    @property
    def graph_password(self) -> str:
        return read_secret("graph_password")

    @property
    def nh_primary_key(self) -> str:
        return read_secret("nh_subscription_key")

    @property
    def nh_secondary_key(self) -> str:
        return read_secret("nh_subscription_key_secondary")

    @property
    def database_url(self) -> URL:
        # psycopg 3 serves both the async app engine and the sync Alembic engine.
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
