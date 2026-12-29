"""Looking a game up: the answers of the registers, made up here so that no test needs the internet."""
import json

import pytest

from omacad.model.game_insert import lookup as L

SEARCH = b'<items><item type="boardgame" id="1"><name type="primary" value="Azul Extra"/><yearpublished value="2020"/></item>' \
         b'<item type="boardgame" id="2"><name type="primary" value="Azul"/><yearpublished value="2017"/></item></items>'
VERSION = '<item type="boardgameversion"><width value="{}"/><length value="{}"/><depth value="{}"/></item>'
THING = ('<items><item type="boardgame" id="2"><image>https://cf.example/azul.jpg</image><name type="alternate" value="Azulejo"/>'
         '<name type="primary" value="Azul"/><yearpublished value="2017"/><maxplayers value="4"/><versions>'
         + VERSION.format(0, 0, 0) + VERSION.format(10, 10, 3) + VERSION.format(8, 12, 2.5) + VERSION.format(12, 8, 2.5)
         + "</versions></item></items>").encode()


def test_boardgamegeek_box_and_players(monkeypatch):
    asked = []

    def fetch(url, token=""):
        asked.append((url, token))
        return SEARCH if "/search?" in url else THING
    monkeypatch.setattr(L, "fetch", fetch)
    game = L.search("azul", "key")[0]
    assert (game.name, game.players, game.picture) == ("Azul", 4, "https://cf.example/azul.jpg")
    assert game.box == (305.0, 203.0, 64.0)                         # the size most editions share, inches to mm
    assert all(token == "key" for _, token in asked) and "id=2%2C1" in asked[1][0]
    assert L.inside(game.box) == [301.0, 199.0, 62.0]


def test_wikidata_knows_other_names_and_pictures(monkeypatch):
    claim = lambda v: [{"mainsnak": {"datavalue": {"value": v}}}]
    entity = {"labels": {"en": {"value": "The Settlers of Catan"}}, "aliases": {"en": [{"value": "Catan"}]},
              "descriptions": {"en": {"value": "board game (1995)"}},
              "claims": {"P1873": claim({"amount": "+4"}), "P18": claim("Box.jpg")}}
    answers = {"list=search": {"query": {"search": [{"title": "Q9"}, {"title": "Q1"}]}},
               "wbgetentities": {"entities": {"Q9": {"labels": {"en": {"value": "Catan Dice"}}}, "Q1": entity}},
               "imageinfo": {"query": {"pages": {"5": {"imageinfo": [{"url": "https://u/big", "thumburl": "https://u/small", "extmetadata": {
                   "Artist": {"value": "<a href=x>Ann</a>"}, "LicenseShortName": {"value": "CC BY 4.0"}}}]}}}}}

    def fetch(url, _token=""):
        return b"jpg" if url == "https://u/small" else json.dumps(next(v for k, v in answers.items() if k in url)).encode()
    monkeypatch.setattr(L, "fetch", fetch)
    game = next(g for g in L.search("Catan") if g.players)
    assert game.name == "Catan (The Settlers of Catan)" and game.players == 4 and game.box is None
    assert L.picture(game) == (b"jpg", "Ann, CC BY 4.0, Wikimedia Commons")


def test_a_strange_answer_is_said_and_plain_http_refused(monkeypatch):
    with pytest.raises(L.LookupFailed):
        L.fetch("http://example.org/")
    monkeypatch.setattr(L, "fetch", lambda *_a: b"<html>")
    with pytest.raises(L.LookupFailed):
        L.search("Azul")
    with pytest.raises(L.LookupFailed):
        L.search("Azul", "key")
