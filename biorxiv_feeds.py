#!/usr/bin/env python3
"""Write RSS feeds of bioRxiv preprints matching chosen authors and topics.

bioRxiv only offers whole-subject feeds, so this searches Europe PMC instead.
people.xml has papers by PEOPLE; topics.xml has papers matching TOPICS that
aren't already in people.xml. To change what is followed, edit those lists.

Usage: python3 biorxiv_feeds.py           write people.xml and topics.xml here
       python3 biorxiv_feeds.py --check   only list what each feed matches now
"""
import datetime as dt
import email.utils
import html
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

DAYS = 90  # how far back each feed goes
API = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

# (surname, first name). The first name is checked too, which removes most namesakes.
PEOPLE = [
    ("Deane", "Charlotte"),
    ("Fernández-Quintero", "Monica"),
    ("Georgiev", "Ivelin"),
    ("Baker", "David"),
    ("Briney", "Bryan"),
    ("Greiff", "Victor"),
    ("Ruffolo", "Jeffrey"),
    ("Gray", "Jeffrey"),
    ("Sormanni", "Pietro"),
    ("Tessier", "Peter"),
    ("Kleinstein", "Steven"),
    ("Yaari", "Gur"),
    ("Matsen", "Frederick"),
    ("Hie", "Brian"),
]


def any_of(field, *terms):
    return "(" + " OR ".join(f'{field}:"{t}"' for t in terms) + ")"


ANTIBODY = any_of("TITLE", "antibody", "antibodies", "nanobody", "nanobodies", "immunoglobulin")
AI = any_of("TITLE_ABS", "machine learning", "deep learning", "language model", "language models")

TOPICS = [
    # antibody informatics, sequence analysis, developability
    f"{ANTIBODY} AND ({AI} OR "
    + any_of("TITLE_ABS", "bioinformatics", "structure prediction", "sequence analysis", "developability")
    + " OR " + any_of("TITLE", "computational", "in silico") + ")",
    # BCR repertoires
    any_of("TITLE_ABS", "BCR repertoire", "BCR repertoires", "B cell receptor repertoire",
           "B cell receptor repertoires", "antibody repertoire", "antibody repertoires",
           "immunoglobulin repertoire", "immunoglobulin repertoires", "AIRR-seq"),
    # protein and antibody language models
    any_of("TITLE", "protein language model", "protein language models")
    + " OR " + any_of("TITLE_ABS", "antibody language model", "antibody language models"),
    # structure prediction
    any_of("TITLE", "structure prediction")
    + " OR " + any_of("TITLE_ABS", "protein structure prediction", "antibody structure prediction",
                      "complex structure prediction"),
    # antibody design
    any_of("TITLE_ABS", "antibody", "antibodies", "nanobody", "nanobodies") + " AND ("
    + any_of("TITLE_ABS", "de novo design", "de novo antibody design", "inverse folding")
    + f' OR (TITLE_ABS:"affinity maturation" AND {AI}))',
    # B-cell epitope prediction
    any_of("TITLE", "epitope", "epitopes") + ' AND TITLE:"prediction" AND TITLE_ABS:"B-cell"',
    # T cell receptor modelling
    any_of("TITLE", "TCR", "T cell receptor", "T cell receptors") + f" AND {AI}",
]


def plain(s):
    """Lower case, without accents."""
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


WANTED = [(plain(last), plain(first)) for last, first in PEOPLE]


def followed(paper):
    authors = (paper.get("authorList") or {}).get("author", [])
    names = [(plain(a.get("lastName")), plain(a.get("firstName"))) for a in authors]
    if any(last == w and re.match(rf"{f}\b", first)
           for last, first in names for w, f in WANTED if w != "baker"):
        return True
    # Too many David Bakers: the protein designer publishes without a middle initial.
    return any(a.get("fullName") == "Baker D" and plain(a.get("firstName")) == "david" for a in authors)


def fetch(req):
    for wait in (10, 30, None):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (OSError, ValueError):
            if wait is None:
                raise
            time.sleep(wait)


def search(query):
    since = dt.date.today() - dt.timedelta(days=DAYS)
    full = (f'({query}) AND SRC:PPR AND PUBLISHER:"bioRxiv" '
            f"AND FIRST_PDATE:[{since} TO {dt.date.today()}]")
    papers, cursor = [], "*"
    while True:
        data = urllib.parse.urlencode({
            "query": full, "format": "json", "resultType": "core",
            "pageSize": 200, "cursorMark": cursor}).encode()
        req = urllib.request.Request(API + "POST", data=data)
        page = fetch(req)
        if "hitCount" not in page:
            raise RuntimeError(f"unexpected Europe PMC reply: {str(page)[:200]}")
        papers += page["resultList"]["result"]
        nxt = page.get("nextCursorMark")
        if len(papers) >= page["hitCount"] or not nxt or nxt == cursor:
            break
        cursor = nxt
    papers = [p for p in papers if p.get("doi") and p.get("firstPublicationDate")]
    return sorted(papers, key=lambda p: p["firstPublicationDate"], reverse=True)


def people():
    # Surname only: Europe PMC needs exact initials, and those vary between papers.
    names = {n for last, _ in PEOPLE for n in (last, plain(last))}
    return [p for p in search(any_of("AUTH", *sorted(names))) if followed(p)]


def topics():
    return [p for p in search(" OR ".join(f"({t})" for t in TOPICS)) if not followed(p)]


FEEDS = {"people": ("bioRxiv - People", people), "topics": ("bioRxiv - Topics", topics)}


def rss(title, papers):
    items = []
    for p in papers:
        day = dt.datetime.fromisoformat(p["firstPublicationDate"]).replace(tzinfo=dt.timezone.utc)
        link = "https://doi.org/" + p["doi"]
        name = " ".join(html.unescape(re.sub(r"<[^>]+>", "", p.get("title", ""))).split())
        body = f"<p><i>{html.escape(p.get('authorString', ''))}</i></p><p>{p.get('abstractText', '')}</p>"
        items.append(
            f"<item><title>{escape(name)}</title><link>{escape(link)}</link>"
            f'<guid isPermaLink="false">{escape(p["doi"])}</guid>'
            f"<pubDate>{email.utils.format_datetime(day)}</pubDate>"
            f"<description>{escape(body)}</description></item>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
            f"<title>{escape(title)}</title><link>https://www.biorxiv.org/</link>"
            f"<description>{escape(title)}, via Europe PMC</description>\n"
            + "\n".join(items) + "\n</channel></rss>\n").encode()


if __name__ == "__main__":
    # Search for both before writing either, so a failure leaves the old feeds in place.
    results = {name: (title, find()) for name, (title, find) in FEEDS.items()}
    for name, (title, papers) in results.items():
        print(f"{title}: {len(papers)} in the last {DAYS} days")
        if sys.argv[1:] == ["--check"]:
            for p in papers:
                print(" ", p["firstPublicationDate"], p["title"][:110])
        elif not papers:
            sys.exit("No papers matched, which is unlikely to be true; feeds not written.")
    if sys.argv[1:] != ["--check"]:
        for name, (title, papers) in results.items():
            Path(__file__).with_name(f"{name}.xml").write_bytes(rss(title, papers))
