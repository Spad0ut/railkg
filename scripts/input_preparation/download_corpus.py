"""Corpus acquisition: discovers and downloads report pdfs from the ERA reports folder, recording every attempt in the manifest"""

import datetime
import hashlib
import html.parser
import re
import time
import urllib.parse
from collections import Counter

import pandas
import requests

from modules.config import CONFIG, RAW
from modules.countries import COUNTRY_TO_CODE
from modules.erail import MIN_DATE, read_erail_window
from modules.manifest import append_row, read_manifest

FOLDER_HUB_URL = "https://www.era.europa.eu/era-folder/accident-investigation-reports"
FOLDER_PATTERN = re.compile(r"([A-Z]{2}) [Ii]nvestigations")   # country folder on the hub
# link-text markers of pdfs that are not the investigation report
NOT_REPORT_MARKERS = ("interim", "intermediate", "zwischenbericht", "note-etape", "decision", "excerpt")
# summary translations, taken only when no full report exists
SUMMARY_MARKERS = ("summary", "samenvatting", "résumé", "resume", "resumé", "resumo", "zusammenfassung", "sintesi", "shrnutí",
                   "sažetak", "összefoglalás", "kopsavilkums", "súhrn", "streszczenie", "sammanfattning", "συνοψη")
# occurrence-date formats of the file names, with the group order of each
DATE_PATTERNS = [(re.compile(r"(?<!\d)(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})(?!\d)"), "ymd"),
                 (re.compile(r"(?<!\d)(\d{1,2})[-_. ](\d{1,2})[-_. ](\d{4})(?!\d)"), "dmy"),
                 (re.compile(r"(?<!\d)(\d{2})[-_.]?(\d{2})[-_.]?(\d{2})(?!\d)"), "dmy"),
                 (re.compile(r"(?<!\d)(\d{2})(\d{2})(\d{4})(?!\d)"), "dmy")]
FETCH_DELAY_SECONDS = 4
RETRY_ATTEMPTS = 5
RETRY_WAIT_SECONDS = 30


class LinkCollector(html.parser.HTMLParser):
    """Collects (href, text) for every anchor in a page"""

    def __init__(self):
        super().__init__()
        self.links = []
        self._href = None
        self._fragments = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._fragments = []

    def handle_data(self, data):
        if self._href is not None:
            self._fragments.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.links.append({"href": self._href, "text": " ".join("".join(self._fragments).split())})
            self._href = None


def crawl_report_index(countries: list[str], investigations: pandas.DataFrame) -> dict[str, list[dict]]:
    """Pdf links per occurrence id, crawled from the given countries' year folders"""
    min_year = int(MIN_DATE[:4])
    unique_dates = investigations.drop_duplicates(subset=["country", "Date of occurrence"], keep=False)
    dated_occurrences = unique_dates.set_index(["country", "Date of occurrence"])["ERAIL Occurrence"].to_dict()

    hub_links = fetch_links(FOLDER_HUB_URL)
    folders = {match.group(1): link for link in hub_links if (match := FOLDER_PATTERN.fullmatch(link["text"]))}

    index = {}
    for country in countries:
        if country not in folders:
            print(f"{country}: no folder on the hub page")
            continue

        country_url = urllib.parse.urljoin(FOLDER_HUB_URL, folders[country]["href"])
        year_links = [link for link in fetch_links(country_url)
                      if link["text"].isdigit() and int(link["text"]) >= min_year]
        print(f"{country}: year folders {sorted(link['text'] for link in year_links)}")

        for year_link in year_links:
            year_url = urllib.parse.urljoin(country_url, year_link["href"])
            for link in fetch_links(year_url):
                occurrence = identify_occurrence(link["text"], country, int(year_link["text"]), dated_occurrences)
                if occurrence:
                    entry = {"text": link["text"], "url": urllib.parse.urljoin(year_url, link["href"])}
                    index.setdefault(occurrence, []).append(entry)
    return index


def identify_occurrence(text: str, country: str, year: int, dated_occurrences: dict) -> str | None:
    """The occurrence a link text names: the ERAIL id it starts with, else the country's only occurrence on a date it spells"""
    match = re.match(r"[A-Z]{2}-\d+", text)
    if match:
        return match.group()

    occurrences = {dated_occurrences[(country, date)] for date in find_dates(text, year) if (country, date) in dated_occurrences}
    return occurrences.pop() if len(occurrences) == 1 else None


def find_dates(text: str, year: int) -> set[str]:
    """ISO dates a link text spells, keeping valid days within two years of the folder year"""
    found = set()
    for pattern, order in DATE_PATTERNS:
        for match in pattern.finditer(text):
            parts = dict(zip(order, (int(group) for group in match.groups())))
            spelled_year = parts["y"] + 2000 if parts["y"] < 100 else parts["y"]
            if 1 <= parts["m"] <= 12 and 1 <= parts["d"] <= 31 and year - 2 <= spelled_year <= year + 1:
                found.add(f"{spelled_year:04d}-{parts['m']:02d}-{parts['d']:02d}")

    return found


def fetch_links(url: str) -> list[dict]:
    """All anchors on one page"""
    collector = LinkCollector()
    collector.feed(fetch_url(url).text)
    return collector.links


def fetch_url(url: str) -> requests.Response:
    """One GET after the crawl delay, retried on a failure"""
    time.sleep(FETCH_DELAY_SECONDS)

    for attempt in range(RETRY_ATTEMPTS):
        try:
            response = requests.get(url, timeout=120)
            response.raise_for_status()
            return response
        except requests.RequestException as error:
            last_error = error
            print(f"attempt {attempt + 1} failed: {url}: {error}")
            time.sleep(RETRY_WAIT_SECONDS)

    raise last_error


def closed_investigations() -> pandas.DataFrame:
    """Closed non-urban ERAIL rows of the window, with the country code as a column"""
    frame = read_erail_window()
    frame = frame[frame["Investigation Status"] == "Closed"]
    frame = frame[~frame["Railway System type"].isin(["Tramway", "Metro"])]   # urban rail
    return frame.assign(country=frame["Country"].map(lambda name: COUNTRY_TO_CODE[name]))


def candidate_rows(investigations: pandas.DataFrame, manifest_ids: set[str]) -> list[dict]:
    """Closed-investigation ERAIL rows of the corpus countries not in the manifest"""
    population = Counter(type_cell(row) for row in investigations.to_dict("records"))

    ordered = []
    for country in CONFIG["corpus"]["countries"]:
        rows = investigations[investigations["country"] == country]
        in_manifest = rows["ERAIL Occurrence"].isin(manifest_ids)
        coverage = Counter(type_cell(row) for row in rows[in_manifest].to_dict("records"))

        candidates = rows[~in_manifest].to_dict("records")
        while candidates:
            chosen = min(candidates, key=lambda row: (coverage[type_cell(row)], population[type_cell(row)]))
            coverage[type_cell(chosen)] += 1
            candidates.remove(chosen)
            ordered.append(chosen)
    return ordered


def type_cell(row: dict) -> tuple[str, str]:
    """The row's (Location type, Occurrence type) with case and whitespace canonicalized"""
    return tuple(" ".join(row[column].split()).casefold() for column in ("Location type", "Occurrence type"))


def choose_report(links: list[dict]) -> dict | None:
    """The occurrence's investigation report among its pdfs, a full report over its summary translations"""
    reports = [link for link in links if not any(marker in link["text"].casefold() for marker in NOT_REPORT_MARKERS)]
    full_reports = [link for link in reports if not any(marker in link["text"].casefold() for marker in SUMMARY_MARKERS)]
    return (full_reports or reports)[-1] if reports else None


def download_report(doc_id: str, url: str) -> str | None:
    """Fetches one pdf to data/raw/reports/{doc_id}.pdf"""
    try:
        response = fetch_url(url)
    except requests.RequestException as error:
        print(f"{doc_id}: download failed: {error}")
        return None
    if not response.content.startswith(b"%PDF"):
        print(f"{doc_id}: not a pdf: {url}")
        return None

    report_path = RAW / "reports" / f"{doc_id}.pdf"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_bytes(response.content)
    return hashlib.sha256(response.content).hexdigest()


def main() -> None:
    countries, per_country = CONFIG["corpus"]["countries"], CONFIG["corpus"]["per_country"]
    manifest = read_manifest()
    manifest_ids = {row["doc_id"] for row in manifest}
    acquired = {country: sum(row["country"] == country and row["status"] == "downloaded" for row in manifest) for country in countries}
    extras = [doc_id for doc_id in CONFIG["corpus"]["extra_documents"] if doc_id not in manifest_ids]
    if all(acquired[country] >= per_country for country in countries) and not extras:
        print(f"every country at {per_country}, nothing to do")
        return

    investigations = closed_investigations()
    extra_countries = {doc_id[:2] for doc_id in extras}
    wanted = [country for country in countries if acquired[country] < per_country or country in extra_countries]
    index = crawl_report_index(wanted, investigations)
    unretrievable = dict.fromkeys(countries, 0)
    for row in candidate_rows(investigations, manifest_ids):
        country = row["country"]
        doc_id = row["ERAIL Occurrence"]
        if acquired[country] >= per_country and doc_id not in extras:
            continue

        links = index.get(doc_id, [])
        chosen = choose_report(links)
        if chosen and "/era-folder/" in chosen["url"]:   # occurrence subfolder, the pdfs are inside
            links = [{"text": link["text"], "url": urllib.parse.urljoin(chosen["url"], link["href"])}
                     for link in fetch_links(chosen["url"]) if "/system/files/" in link["href"]]
            chosen = choose_report(links)
        sha256 = download_report(doc_id, chosen["url"]) if chosen else None
        status = "downloaded" if sha256 else "unretrievable"

        if sha256:
            acquired[country] += 1
            print(f"{doc_id} ({country}): downloaded")
        else:
            unretrievable[country] += 1
            reason = "download failed" if chosen else "interim material only" if links else "not in the reports folder"
            print(f"{doc_id} ({country}): unretrievable ({reason})")

        append_row({"doc_id": doc_id, "url": chosen["url"] if chosen else "", "country": country,
                    "download_date": datetime.date.today().isoformat(), "sha256": sha256 or "", "status": status})

    for country in countries:
        print(f"{country}: {acquired[country]} of {per_country} acquired, {unretrievable[country]} unretrievable this run")


if __name__ == "__main__":
    main()
