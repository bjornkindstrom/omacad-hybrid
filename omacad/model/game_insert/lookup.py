"""Looks a game up by its name: players, box size and a picture.

Wikidata and Wikimedia Commons are open and always asked; they rarely have a picture and never a box size. BoardGameGeek has
both, but its XML API needs a key of one's own (free, https://boardgamegeek.com/applications): it is asked when there is one.
Only the name that was typed is sent. Standard library only, so it works the same on Windows."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from typing import List, NamedTuple, Optional, Tuple

AGENT = "Omacad game insert"
WIKIDATA = "https://www.wikidata.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
BGG = "https://boardgamegeek.com/xmlapi2/"
LARGEST = 12_000_000        # bytes of one answer
CARDBOARD = 2.0             # a box's sides, to get from its outside to its inside


class Game(NamedTuple):
    name: str
    about: str                                      # "2017 board game"
    source: str
    players: int = 0                                # most players, 0 when unknown
    box: Optional[Tuple[float, float, float]] = None        # outside, mm
    picture: str = ""                               # address
    credit: str = ""                                # who made the picture, for one from Commons


class LookupFailed(Exception):
    """Said to the user as it is."""


def fetch(url: str, token: str = "") -> bytes:
    if not url.startswith("https://"):
        raise LookupFailed("Only secure addresses are fetched.")
    headers = {"User-Agent": AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as answer:
            data = answer.read(LARGEST + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403) and token:
            raise LookupFailed("BoardGameGeek did not accept the key.") from exc
        if exc.code == 429:
            raise LookupFailed("The game register was asked too often. Wait a minute and try again.") from exc
        raise LookupFailed(f"The game register answered with error {exc.code}. Try again later.") from exc
    except (OSError, ValueError) as exc:
        raise LookupFailed("No contact with the game registers. Is the computer online?") from exc
    if len(data) > LARGEST:
        raise LookupFailed("The answer was too large.")
    return data


def _ask(base: str, **values) -> dict:
    values.setdefault("format", "json")
    return json.loads(fetch(f"{base}?{urllib.parse.urlencode(values)}"))


def _plain(name: str) -> str:
    return re.sub(r"[\W_]+", " ", name.casefold()).strip()


def _nearest(name: str, games: List[Game]) -> List[Game]:
    """The same name first, then names that begin with it; otherwise as the register ranked them."""
    want = _plain(name)
    return sorted(games, key=lambda g: (_plain(g.name) != want, not _plain(g.name).startswith(want)))


# ---- Wikidata -------------------------------------------------------------------------------------------------------
def _claims(entity, prop) -> list:
    return [c["mainsnak"]["datavalue"]["value"] for c in entity.get("claims", {}).get(prop, []) if "datavalue" in c["mainsnak"]]


def from_wikidata(name: str) -> List[Game]:
    words = re.sub(r'[":|]+', " ", name)
    hits = _ask(WIKIDATA, action="query", list="search", srsearch=f"{words} haswbstatement:P2339", srlimit=20)  # P2339: on BGG
    ids = [h["title"] for h in hits.get("query", {}).get("search", [])]
    if not ids:
        return []
    found = _ask(WIKIDATA, action="wbgetentities", ids="|".join(ids), props="labels|aliases|descriptions|claims", languages="en|sv")
    out, also = [], _plain(name)
    for i in ids:
        e = found.get("entities", {}).get(i, {})
        text = lambda part: next((e[part][k]["value"] for k in ("en", "sv") if k in e.get(part, {})), "")
        if not text("labels"):
            continue
        title = text("labels")
        other = {_plain(a["value"]) for one in e.get("aliases", {}).values() for a in one}
        if also in other and _plain(title) != also:         # The Settlers of Catan is also called Catan
            title = f"{name} ({title})"
        most = [int(float(v["amount"])) for v in _claims(e, "P1873")]
        files = _claims(e, "P18")
        out.append(Game(title, text("descriptions"), "Wikidata", max(most, default=0),
                        picture=f"commons:{files[0]}" if files else ""))
    return _nearest(name, out)[:8]


def _from_commons(file: str) -> Tuple[str, str]:
    """(address of a small version, who made it and its licence)."""
    got = _ask(COMMONS, action="query", titles=f"File:{file}", prop="imageinfo", iiprop="url|extmetadata", iiurlwidth=640)
    info = next(iter(got["query"]["pages"].values()))["imageinfo"][0]
    more = info.get("extmetadata", {})
    text = lambda k: re.sub(r"<[^>]+>", "", more.get(k, {}).get("value", "")).strip()
    return info.get("thumburl") or info["url"], ", ".join(t for t in (text("Artist"), text("LicenseShortName"), "Wikimedia Commons") if t)


# ---- BoardGameGeek --------------------------------------------------------------------------------------------------
def _value(item, tag: str) -> str:
    found = item.find(tag)
    return found.get("value", "") if found is not None else ""


def _box(item) -> Optional[Tuple[float, float, float]]:
    """The outside of the box most of the game's editions share. The register keeps it in inches."""
    sizes = []
    for v in item.iterfind("versions/item"):
        try:
            a, b, c = (float(_value(v, k) or 0) * 25.4 for k in ("length", "width", "depth"))
        except ValueError:
            continue
        if min(a, b, c) > 10.0 and max(a, b, c) < 900.0:
            low, middle, high = sorted((a, b, c))
            sizes.append((round(high), round(middle), round(low)))
    return tuple(float(v) for v in Counter(sizes).most_common(1)[0][0]) if sizes else None


def from_bgg(name: str, token: str) -> List[Game]:
    ask = lambda what, **v: ET.fromstring(fetch(f"{BGG}{what}?{urllib.parse.urlencode(v)}", token))
    hits = []
    for item in ask("search", query=name, type="boardgame").iterfind("item"):
        hits.append(Game(_value(item, "name"), _value(item, "yearpublished"), item.get("id", "")))
    ids = [g.source for g in _nearest(name, hits)[:8] if g.source.isdigit()]
    if not ids:
        return []
    out = {}
    for item in ask("thing", id=",".join(ids), versions=1).iterfind("item"):
        title = next((n.get("value", "") for n in item.iterfind("name") if n.get("type") == "primary"), "")
        most, year = _value(item, "maxplayers"), _value(item, "yearpublished")
        out[item.get("id")] = Game(title, f"{year} board game".strip(), "BoardGameGeek", int(most) if most.isdigit() else 0,
                                   _box(item), (item.findtext("image") or "").strip())
    return [out[i] for i in ids if i in out]


# ---- both -----------------------------------------------------------------------------------------------------------
def search(name: str, token: str = "") -> List[Game]:
    """Games with this name, the likeliest first."""
    name = name.strip()
    if len(name) < 2:
        return []
    try:
        if token:
            found = from_bgg(name, token)
            if found:
                return found
        return from_wikidata(name)
    except (KeyError, TypeError, ValueError, ET.ParseError) as exc:
        raise LookupFailed("The game register gave an answer that could not be read.") from exc


def picture(game: Game) -> Tuple[bytes, str]:
    """(the picture file, whom to credit); empty when the register has none."""
    if not game.picture:
        return b"", ""
    try:
        if game.picture.startswith("commons:"):
            address, credit = _from_commons(game.picture[len("commons:"):])
            return fetch(address), credit
        return fetch(game.picture), game.source
    except (KeyError, IndexError, TypeError, StopIteration, ValueError) as exc:
        raise LookupFailed("The picture could not be fetched.") from exc


def inside(box) -> List[float]:
    """A first guess of the inside from the outside: to be measured."""
    return [round(v - 2 * CARDBOARD, 1) for v in box[:2]] + [round(box[2] - CARDBOARD, 1)]
