"""Tests v1.22.8 : le film suivant suit l'ordre de sortie, quel que soit le sens de « Tout lire »."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))

import kodi_stubs  # noqa: E402

kodi_stubs.install()

import lib.play_utils as pu  # noqa: E402

SAGA = "60140"
FILMS = [
    {"Id": "b3", "Name": "Barbershop 3", "Type": "Movie", "PremiereDate": "2016-04-15T00:00:00.0000000Z"},
    {"Id": "b1", "Name": "Barbershop", "Type": "Movie", "PremiereDate": "2002-09-13T00:00:00.0000000Z"},
    {"Id": "b2", "Name": "Barbershop 2", "Type": "Movie", "ProductionYear": 2004},
    {"Id": "doc", "Name": "Making-of", "Type": "Video"},
]


def _serveur(monkeypatch, ordre):
    class Donnees:
        def get_content(self, url):
            if "ParentId=" + SAGA in url:
                return {"Items": [dict(i) for i in FILMS]}
            if "/Items/" in url:
                return {"Name": "Barbershop - Saga"}
            return {"Items": []}

    reglages = {"next_movie_mode": "1", "collection_play_order": ordre}
    monkeypatch.setattr(pu, "DataManager", Donnees)
    monkeypatch.setattr(
        pu.xbmcaddon,
        "Addon",
        lambda: SimpleNamespace(getSetting=lambda k: reglages.get(k, "")),
        raising=False,
    )
    monkeypatch.setattr(
        pu,
        "HomeWindow",
        lambda: SimpleNamespace(
            get_property=lambda k: SAGA if k == "embycon_last_boxset_id" else ""
        ),
    )


def test_ordre_du_film_suivant() -> None:
    assert pu.next_movie_order("0") == "0"
    assert pu.next_movie_order("1") == "0"
    assert pu.next_movie_order("") == "0"
    assert pu.next_movie_order("2") == "2"


def test_premier_film_enchaine_meme_en_ordre_decroissant(monkeypatch) -> None:
    _serveur(monkeypatch, ordre="1")
    suivant = pu.find_next_movie({"Id": "b1", "Type": "Movie"})
    assert suivant["Id"] == "b2"
    assert suivant["CollectionId"] == SAGA
    suivant = pu.find_next_movie({"Id": "b2", "Type": "Movie"}, SAGA)
    assert suivant["Id"] == "b3"
    assert pu.find_next_movie({"Id": "b3", "Type": "Movie"}, SAGA) is None


def test_par_titre_reste_par_titre(monkeypatch) -> None:
    _serveur(monkeypatch, ordre="2")
    assert pu.find_next_movie({"Id": "b1", "Type": "Movie"})["Id"] == "b2"


def test_journal_de_la_collection() -> None:
    texte = pu.describe_collection(FILMS[:3])
    assert texte == "Barbershop 3 (2016-04-15), Barbershop (2002-09-13), Barbershop 2 (2004)"
    assert pu.describe_collection(FILMS, count=2).endswith("... +2")


def test_aide_du_reglage() -> None:
    racine = Path(__file__).resolve().parents[1] / "plugin.video.embycon"
    po = (racine / "resources/language/resource.language.fr_fr/strings.po").read_text(encoding="utf-8")
    assert "Le film suivant suit toujours l'ordre de sortie" in po
    reglages = (racine / "resources/settings.xml").read_text(encoding="utf-8")
    assert 'id="collection_play_order" type="integer" label="30694" help="30913"' in reglages
