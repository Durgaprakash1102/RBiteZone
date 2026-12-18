"""RBiteZone external job aggregator using public, no-key feeds.

External listings are stored in BASE_DIR/data/external_jobs.json.
Sources: Arbeitnow, We Work Remotely, Jobicy, Himalayas, RemoteOK,
Remotive, Jobr, OnJob.io, and optional public YubHub JSON feeds.
"""

import hashlib
import html
import json
import logging
import os
import re
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import requests
from django.conf import settings

logger = logging.getLogger(__name__)
DATA_DIR = Path(settings.BASE_DIR) / "data"
EXTERNAL_JOBS_FILE = DATA_DIR / "external_jobs.json"
REQUEST_TIMEOUT = 25
USER_AGENT = "RBiteZone-JobAggregator/1.0 (+https://rbitezone.com)"
_FILE_LOCK = threading.RLock()

SOURCE_INTERVALS = {
    "Arbeitnow": 6 * 60 * 60,
    "We Work Remotely": 6 * 60 * 60,
    "Jobicy": 6 * 60 * 60,
    "Himalayas": 24 * 60 * 60,
    "RemoteOK": 60 * 60,
    "Remotive": 6 * 60 * 60,
    "Jobr": 60 * 60,
    "OnJob.io": 24 * 60 * 60,
    "YubHub": 24 * 60 * 60,
}

COUNTRY_CHOICES = {
    "india": "India", "usa": "USA", "uk": "UK", "canada": "Canada",
    "australia": "Australia", "remote": "Remote", "other": "Other",
}

# Country inference is intentionally conservative. City names are included
# because some public feeds omit the country in the location field.
INDIAN_CITIES = {
    "ahmedabad", "bengaluru", "bangalore", "bhopal", "bhubaneswar", "chandigarh",
    "chennai", "coimbatore", "delhi", "gurgaon", "gurugram", "hyderabad", "indore",
    "jaipur", "kochi", "kolkata", "lucknow", "mumbai", "mysuru", "mysore", "noida",
    "patna", "pune", "surat", "thiruvananthapuram", "trivandrum", "vadodara", "visakhapatnam",
}
USA_CITIES = {
    "austin", "boston", "chicago", "dallas", "denver", "houston", "los angeles",
    "miami", "new york", "new york city", "san diego", "san francisco", "seattle",
    "washington dc", "washington, dc", "atlanta", "phoenix", "portland",
}


def infer_country(location="", explicit_country="", work_mode=""):
    """Return one of india/usa/uk/canada/australia/remote/other."""
    explicit = str(explicit_country or "").strip().lower()
    text = f"{location or ''} {explicit_country or ''}".lower()
    text = re.sub(r"\s+", " ", text)

    if any(term in text for term in ("worldwide remote", "remote worldwide", "fully remote", "remote anywhere", "work from anywhere")):
        return "remote"
    if str(work_mode or "").lower() in {"remote", "fully remote", "remote-first", "work from anywhere"}:
        return "remote"
    if explicit in {"india", "in", "ind", "indian"} or re.search(r"\b(india|indian)\b", text):
        return "india"
    if explicit in {"usa", "us", "united states", "united states of america"} or re.search(r"\b(usa|u\.s\.a\.|united states|united states of america)\b", text):
        return "usa"
    if explicit in {"uk", "gb", "united kingdom", "great britain"} or re.search(r"\b(uk|u\.k\.|united kingdom|great britain|england|scotland|wales)\b", text):
        return "uk"
    if explicit in {"canada", "ca"} or re.search(r"\b(canada|canadian)\b", text):
        return "canada"
    if explicit in {"australia", "au"} or re.search(r"\b(australia|australian)\b", text):
        return "australia"
    if any(city in text for city in INDIAN_CITIES):
        return "india"
    if any(city in text for city in USA_CITIES):
        return "usa"
    if re.search(r"\b(remote|work from home|wfh|anywhere)\b", text):
        return "remote"
    # Some feeds use explicit ISO country codes in a separate field.
    if explicit in {"us", "usa"}:
        return "usa"
    return "other"


def _empty_data():
    return {"jobs": [], "last_sync": {}, "updated_at": None}


def load_external_jobs_data():
    """Load the JSON store; missing/empty files are treated as an empty store."""
    with _FILE_LOCK:
        if not EXTERNAL_JOBS_FILE.exists():
            return _empty_data()
        try:
            content = EXTERNAL_JOBS_FILE.read_text(encoding="utf-8-sig").strip()
            if not content:
                logger.warning("External jobs JSON is empty; treating it as empty: %s", EXTERNAL_JOBS_FILE)
                return _empty_data()
            data = json.loads(content)
            if not isinstance(data, dict):
                raise ValueError("External jobs JSON must contain an object.")
            jobs = data.get("jobs", [])
            last_sync = data.get("last_sync", {})
            return {
                "jobs": [j for j in jobs if isinstance(j, dict)] if isinstance(jobs, list) else [],
                "last_sync": last_sync if isinstance(last_sync, dict) else {},
                "updated_at": data.get("updated_at"),
            }
        except (json.JSONDecodeError, OSError, ValueError):
            logger.exception("Could not read external jobs file %s; preserving it.", EXTERNAL_JOBS_FILE)
            raise


def save_external_jobs_data(data):
    """Atomically save jobs, sync timestamps, and updated_at."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "jobs": data.get("jobs", []),
        "last_sync": data.get("last_sync", {}),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    temp_path = None
    with _FILE_LOCK:
        try:
            fd, temp_path = tempfile.mkstemp(prefix="external_jobs_", suffix=".tmp", dir=str(DATA_DIR))
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp_path, EXTERNAL_JOBS_FILE)
            temp_path = None
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)


def get_external_jobs():
    """Return usable external jobs in the normalized common schema."""
    data = load_external_jobs_data()
    jobs = []
    for job in data["jobs"]:
        if not isinstance(job, dict) or not job.get("title") or not job.get("apply_url"):
            continue
        url = canonical_url(job.get("apply_url"))
        if not url:
            continue
        job["apply_url"] = url
        job["dedupe_url"] = canonical_url(job.get("dedupe_url") or url) or url
        job["is_external"] = True
        job.setdefault("source", "External board")
        job.setdefault("company_name", "Employer")
        job.setdefault("location", "Location not specified")
        job.setdefault("description", "")
        job.setdefault("employment_type", "")
        job.setdefault("work_mode", "")
        job.setdefault("published_at", "")
        job["country"] = job.get("country") or infer_country(job.get("location"), job.get("country_name"), job.get("work_mode"))
        jobs.append(job)
    return jobs


def clean_text(value):
    """Strip HTML and normalize text fields."""
    if value is None or isinstance(value, (dict, list)):
        return ""
    value = html.unescape(str(value))
    value = re.sub(r"<script\b[^>]*>.*?</script>", " ", value, flags=re.I | re.S)
    value = re.sub(r"<style\b[^>]*>.*?</style>", " ", value, flags=re.I | re.S)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def get_value(data, *keys, default=""):
    if not isinstance(data, dict):
        return default
    for key in keys:
        value = data.get(key)
        if value is not None and value != "":
            return value
    return default


def canonical_url(url):
    """Normalize HTTP(S) URLs and strip common tracking query parameters."""
    url = html.unescape(str(url or "")).strip()
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
            return ""
        hostname = parts.hostname.lower()
        if parts.port:
            is_default = (parts.scheme.lower() == "http" and parts.port == 80) or (parts.scheme.lower() == "https" and parts.port == 443)
            if not is_default:
                hostname = f"{hostname}:{parts.port}"
        tracking = {"fbclid", "gclid", "ref", "source", "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"}
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in tracking]
        return urlunsplit((parts.scheme.lower(), hostname, parts.path.rstrip("/") or "/", urlencode(query, doseq=True), ""))
    except (ValueError, TypeError):
        return ""


def normalize_date(value):
    if value is None or value == "":
        return ""
    if isinstance(value, (int, float)):
        try:
            timestamp = float(value)
            if timestamp > 10_000_000_000:
                timestamp /= 1000
            return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()
        except (ValueError, OSError, OverflowError):
            return ""
    value = str(value).strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.isoformat()
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.isoformat()
        except (ValueError, TypeError, OverflowError):
            return value


def normalize_job(raw, source, title, company, location, description, apply_url,
                  published_at="", employment_type="", work_mode="", external_id="", country=""):
    title = clean_text(title)
    company = clean_text(company) or "Employer"
    location = clean_text(location) or "Location not specified"
    description = clean_text(description)
    apply_url = canonical_url(apply_url)
    if not title or not apply_url:
        return None
    published_at = normalize_date(published_at)
    work_mode = clean_text(work_mode)
    country_key = infer_country(location, country, work_mode)
    identity = "|".join([company.casefold(), title.casefold(), location.casefold()])
    fingerprint = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    job_id = hashlib.sha256(f"{source}|{apply_url}".encode("utf-8")).hexdigest()[:24]
    return {
        "id": job_id, "external_id": str(external_id or ""), "fingerprint": fingerprint,
        "dedupe_url": apply_url, "is_external": True, "source": source, "title": title,
        "company_name": company, "location": location, "description": description,
        "apply_url": apply_url, "published_at": published_at,
        "employment_type": clean_text(employment_type), "work_mode": work_mode,
        "country": country_key,
    }


def deduplicate_jobs(jobs):
    result, seen_urls, seen_fingerprints = [], set(), set()
    for job in jobs:
        if not isinstance(job, dict):
            continue
        url = canonical_url(job.get("dedupe_url") or job.get("apply_url"))
        if not url or url in seen_urls:
            continue
        fingerprint = job.get("fingerprint", "")
        if fingerprint and fingerprint in seen_fingerprints:
            continue
        job["dedupe_url"] = job["apply_url"] = url
        job["is_external"] = True
        job["country"] = job.get("country") or infer_country(job.get("location"), job.get("country_name"), job.get("work_mode"))
        seen_urls.add(url)
        if fingerprint:
            seen_fingerprints.add(fingerprint)
        result.append(job)
    return result


def fetch_response(url):
    response = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/rss+xml, application/xml, text/xml, */*"}, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response


def fetch_json(url):
    return fetch_response(url).json()


def fetch_xml(url):
    return ET.fromstring(fetch_response(url).content)


def normalize_api_job(raw, source, title_keys, company_keys, location_keys, description_keys,
                       url_keys, date_keys=(), type_keys=(), work_mode_keys=(), id_keys=(), country_keys=()):
    return normalize_job(
        raw=raw, source=source,
        title=get_value(raw, *title_keys),
        company=get_value(raw, *company_keys, default="Employer"),
        location=get_value(raw, *location_keys),
        description=get_value(raw, *description_keys),
        apply_url=get_value(raw, *url_keys),
        published_at=get_value(raw, *date_keys),
        employment_type=get_value(raw, *type_keys),
        work_mode=get_value(raw, *work_mode_keys),
        external_id=get_value(raw, *id_keys),
        country=get_value(raw, *country_keys),
    )


def fetch_arbeitnow():
    data = fetch_json("https://www.arbeitnow.com/api/job-board-api")
    records = data.get("data", []) if isinstance(data, dict) else []
    jobs = []
    for raw in records if isinstance(records, list) else []:
        if isinstance(raw, dict):
            job = normalize_api_job(raw, "Arbeitnow", ("title",), ("company_name", "company"), ("location",), ("description",), ("url",), ("created_at",), ("job_types", "job_type"), ("remote",), ("slug", "id"), ("country",))
            if job: jobs.append(job)
    return jobs


def parse_rss_feed(url, source):
    root = fetch_xml(url)
    jobs = []
    def local_name(tag): return tag.rsplit("}", 1)[-1].lower()
    items = [el for el in root.iter() if local_name(el.tag) in {"item", "entry"}]
    for item in items:
        fields = {}
        for child in item.iter():
            name = local_name(child.tag)
            value = (child.text or "").strip()
            if name and value and name not in fields:
                fields[name] = value
            if name in {"link", "guid"}:
                href = child.attrib.get("href")
                if href and name not in fields: fields[name] = href
        link = fields.get("link", "") or fields.get("guid", "")
        if link: link = urljoin(url, link)
        job = normalize_job(
            raw=fields, source=source, title=fields.get("title", ""),
            company=fields.get("company", "") or fields.get("author", "") or "Employer",
            location=fields.get("location", ""),
            description=fields.get("description", "") or fields.get("summary", "") or fields.get("content", ""),
            apply_url=link,
            published_at=fields.get("pubdate", "") or fields.get("published", "") or fields.get("updated", ""),
            employment_type=fields.get("jobtype", ""), work_mode=fields.get("workmode", ""),
            external_id=fields.get("guid", ""), country=fields.get("country", ""),
        )
        if job: jobs.append(job)
    return jobs


def fetch_we_work_remotely():
    return parse_rss_feed("https://weworkremotely.com/remote-jobs.rss", "We Work Remotely")


def fetch_jobicy():
    data = fetch_json("https://jobicy.com/api/jobs?count=100&geo=usa")
    records = data.get("jobs", []) if isinstance(data, dict) else []
    jobs = []
    for raw in records if isinstance(records, list) else []:
        if isinstance(raw, dict):
            job = normalize_api_job(raw, "Jobicy", ("jobTitle", "title"), ("companyName", "company_name"), ("jobGeo", "location"), ("jobDescription", "description"), ("url",), ("pubDate", "publication_date"), ("jobType", "type"), ("jobGeo", "location"), ("id", "jobId"), ("country",))
            if job: jobs.append(job)
    return jobs


def fetch_himalayas():
    jobs = []
    for page in range(4):
        data = fetch_json(f"https://himalayas.app/jobs/api?limit=20&offset={page * 20}")
        records = data.get("jobs", []) if isinstance(data, dict) else []
        if not isinstance(records, list) or not records: break
        for raw in records:
            if isinstance(raw, dict):
                job = normalize_api_job(raw, "Himalayas", ("title", "name"), ("companyName", "company", "company_name"), ("location", "locationRestrictions"), ("description", "excerpt"), ("applicationLink", "applicationUrl", "url"), ("pubDate", "publishedAt", "createdAt"), ("employmentType", "type"), ("remote", "location"), ("id", "slug"), ("country", "countryCode"))
                if job: jobs.append(job)
        if len(records) < 20: break
    return jobs


def fetch_remoteok():
    data = fetch_json("https://remoteok.com/api")
    records = data[1:] if isinstance(data, list) else []
    jobs = []
    for raw in records:
        if isinstance(raw, dict):
            job = normalize_api_job(raw, "RemoteOK", ("position", "title"), ("company", "company_name"), ("location",), ("description",), ("url", "apply_url"), ("date", "epoch"), ("job_type", "type"), ("remote",), ("id",), ("country",))
            if job: jobs.append(job)
    return jobs


def fetch_remotive():
    data = fetch_json("https://remotive.com/api/remote-jobs?limit=100")
    records = data.get("jobs", []) if isinstance(data, dict) else []
    jobs = []
    for raw in records if isinstance(records, list) else []:
        if isinstance(raw, dict):
            job = normalize_api_job(raw, "Remotive", ("title",), ("company_name", "company"), ("candidate_required_location", "location"), ("description",), ("url",), ("publication_date",), ("job_type",), ("candidate_required_location", "remote"), ("id",), ("country",))
            if job: jobs.append(job)
    return jobs


def fetch_jobr():
    return parse_rss_feed("https://jobr.pro/feed.xml", "Jobr")


def _extract_records(data):
    if isinstance(data, list): return data
    if isinstance(data, dict):
        for key in ("jobs", "data", "results", "items"):
            if isinstance(data.get(key), list): return data[key]
    return []


def _normalize_onjob_record(raw):
    # OnJob feed fields may be nested in schema.org JobPosting JSON-LD.
    nested = raw.get("jobPosting") if isinstance(raw.get("jobPosting"), dict) else raw
    company = nested.get("hiringOrganization", {})
    if isinstance(company, dict): company = company.get("name", "Employer")
    location = nested.get("jobLocation", nested.get("location", ""))
    if isinstance(location, dict):
        address = location.get("address", location)
        if isinstance(address, dict):
            location = ", ".join(str(address.get(k, "")).strip() for k in ("addressLocality", "addressRegion", "addressCountry") if address.get(k))
        else: location = str(address)
    if isinstance(location, list):
        location = ", ".join(str(x) for x in location)
    url = get_value(nested, "url", "apply_url", "application_url", "link")
    if not url and isinstance(raw.get("url"), str): url = raw["url"]
    return normalize_job(raw, "OnJob.io", get_value(nested, "title", "name", "job_title"), company,
                         location, get_value(nested, "description", "job_description", "summary"), url,
                         get_value(nested, "datePosted", "published_at", "date", "created_at"),
                         get_value(nested, "employmentType", "employment_type", "job_type"),
                         get_value(nested, "work_mode", "remote"), get_value(nested, "identifier", "id", "job_id"),
                         get_value(nested, "country", "addressCountry"))


def fetch_onjob():
    """Fetch OnJob's public feed and follow its documented next/pages pagination."""
    url = "https://onjob.io/feeds/jobs.json"
    visited, jobs = set(), []
    for _ in range(20):
        if not url or url in visited: break
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in {"onjob.io", "www.onjob.io"}:
            logger.warning("Skipping unexpected OnJob pagination URL: %s", url)
            break
        visited.add(url)
        data = fetch_json(url)
        records = _extract_records(data)
        for raw in records:
            if isinstance(raw, dict):
                job = _normalize_onjob_record(raw)
                if job: jobs.append(job)
        if not isinstance(data, dict): break
        next_url = data.get("next")
        if not next_url:
            pages = data.get("pages")
            if isinstance(pages, list):
                next_url = next((p for p in pages if isinstance(p, str) and urljoin(url, p) not in visited), None)
                if isinstance(next_url, str): next_url = urljoin(url, next_url)
        url = urljoin(url, next_url) if next_url else ""
    return jobs


def fetch_yubhub():
    """Read exact public YubHub JSON feed URLs from RBITEZONE_YUBHUB_FEEDS.

    YubHub free feeds require attribution. Do not guess feed URLs; configure
    verified URLs copied from https://yubhub.co/free-job-feeds.
    """
    jobs = []
    urls = getattr(settings, "RBITEZONE_YUBHUB_FEEDS", []) or []
    for url in urls:
        try:
            for raw in _extract_records(fetch_json(url)):
                if not isinstance(raw, dict): continue
                job = normalize_api_job(raw, "YubHub", ("title", "name", "job_title"),
                    ("company", "company_name", "hiringOrganization"), ("location", "job_location"),
                    ("description", "summary"), ("url", "apply_url", "application_url", "link"),
                    ("datePosted", "published_at", "published", "created_at", "date"),
                    ("employmentType", "employment_type", "job_type"), ("work_mode", "remote"),
                    ("id", "job_id"), ("country", "addressCountry"))
                if job:
                    # Preserve the provider's required attribution in the rendered card.
                    job["attribution_url"] = "https://yubhub.co"
                    jobs.append(job)
        except Exception:
            logger.exception("YubHub feed failed: %s", url)
    return jobs


SOURCE_FETCHERS = {
    "Arbeitnow": fetch_arbeitnow,
    "We Work Remotely": fetch_we_work_remotely,
    "Jobicy": fetch_jobicy,
    "Himalayas": fetch_himalayas,
    "RemoteOK": fetch_remoteok,
    "Remotive": fetch_remotive,
    "Jobr": fetch_jobr,
    "OnJob.io": fetch_onjob,
    "YubHub": fetch_yubhub,
}


def _source_is_due(source, last_sync, now, force=False):
    if force: return True
    previous = last_sync.get(source)
    if not previous: return True
    try: previous = float(previous)
    except (TypeError, ValueError): return True
    return now - previous >= SOURCE_INTERVALS.get(source, 6 * 60 * 60)


def sync_external_jobs(force=False):
    """Sync feeds; preserve old source data if a request fails or returns empty."""
    data = load_external_jobs_data()
    last_sync = data["last_sync"]
    jobs_by_source = {}
    for job in data["jobs"]:
        jobs_by_source.setdefault(job.get("source", "Unknown"), []).append(job)
    now, successful_sources = time.time(), []
    for source, fetcher in SOURCE_FETCHERS.items():
        if not _source_is_due(source, last_sync, now, force): continue
        try:
            fetched = fetcher()
            if not isinstance(fetched, list):
                logger.warning("%s returned an unexpected response; preserving stored jobs.", source)
                continue
            fetched = [j for j in fetched if isinstance(j, dict) and j.get("title") and j.get("apply_url")]
            if not fetched:
                logger.warning("%s returned zero jobs; preserving its previous snapshot.", source)
                continue
            by_url = {}
            for job in jobs_by_source.get(source, []) + fetched:
                url = canonical_url(job.get("dedupe_url") or job.get("apply_url"))
                if url:
                    job["dedupe_url"] = job["apply_url"] = url
                    job["country"] = job.get("country") or infer_country(job.get("location"), job.get("country_name"), job.get("work_mode"))
                    by_url[url] = job
            jobs_by_source[source] = list(by_url.values())
            last_sync[source] = now
            successful_sources.append(source)
            logger.info("%s: fetched %d jobs", source, len(fetched))
        except Exception:
            logger.exception("Failed to refresh %s; retaining its previous jobs.", source)
    merged = deduplicate_jobs([job for group in jobs_by_source.values() for job in group])
    data["jobs"], data["last_sync"] = merged, last_sync
    save_external_jobs_data(data)
    logger.info("External sync complete: %d unique jobs; refreshed: %s", len(merged), ", ".join(successful_sources) or "none")
    return merged


def delete_oldest_external_jobs(count):
    """Delete up to count external listings, oldest/undated first."""
    try: count = int(count)
    except (TypeError, ValueError): raise ValueError("Enter a valid whole number.")
    if count < 1: raise ValueError("The number of jobs to delete must be at least 1.")
    data = load_external_jobs_data()
    jobs = [j for j in data["jobs"] if isinstance(j, dict)]
    def deletion_key(job):
        value = job.get("published_at")
        if not value: return (0, 0.0)
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is None: parsed = parsed.replace(tzinfo=timezone.utc)
            return (1, parsed.timestamp())
        except (ValueError, TypeError, OverflowError, OSError): return (0, 0.0)
    ordered = sorted(jobs, key=deletion_key)
    delete_ids = {id(j) for j in ordered[:min(count, len(ordered))]}
    remaining = [j for j in jobs if id(j) not in delete_ids]
    data["jobs"] = remaining
    save_external_jobs_data(data)
    return {"deleted": len(jobs) - len(remaining), "remaining": len(remaining)}


def delete_all_external_jobs():
    """Clear external jobs and source sync timestamps, without touching DB jobs."""
    data = load_external_jobs_data()
    deleted = len(data["jobs"])
    data["jobs"], data["last_sync"] = [], {}
    save_external_jobs_data(data)
    return deleted
