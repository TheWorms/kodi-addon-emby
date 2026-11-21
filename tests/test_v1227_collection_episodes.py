"""Tests v1.22.7 : enchainement des films d'une collection et tri des episodes."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))

import kodi_stubs  # noqa: E402

kodi_stubs.install()

import lib.play_utils as pu  # noqa: E402

RACINE = Path(__file__).resolve().parents[1] / "plugin.video.embycon"

SAGA = "box-saga"
AUTRE = "box-autre"
FILMS = {
    SAGA: [
        {"Id": "f1", "Name": "Film 1", "Type": "Movie", "PremiereDate": "2001-01-01"},
        {"Id": "f2", "Name": "Film 2", "Type": "Movie", "PremiereDate": "2004-01-01"},
        {"Id": "f3", "Name": "Film 3", "Type": "Movie", "PremiereDate": "2007-01-01"},
    ],
    # une autre collection qui contient aussi le film 3, suivi d'un autre film
    AUTRE: [
        {"Id": "f3", "Name": "Film 3", "Type": "Movie", "PremiereDate": "2007-01-01"},
        {
            "Id": "f9",
            "Name": "Autre film",
            "Type": "Movie",
            "PremiereDate": "2010-01-01",
        },
    ],
}


def _serveur(monkeypatch, derniere_collection):
    class Donnees:
        def get_content(self, url):
            for boxset_id, items in FILMS.items():
                if "ParentId=" + boxset_id in url:
                    return {"Items": [dict(i) for i in items]}
            if "/Items/" in url:
                return {"Name": "Saga"}
            return {"Items": []}

    reglages = {"next_movie_mode": "2", "collection_play_order": "0"}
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
            get_property=lambda k: (
                derniere_collection if k == "embycon_last_boxset_id" else ""
            )
        ),
    )


def test_ordre_des_collections_sans_doublon() -> None:
    autres = [(AUTRE, "Autre"), (SAGA, "Saga")]
    assert pu.order_candidates(SAGA, AUTRE, autres) == [(SAGA, ""), (AUTRE, "")]
    assert pu.order_candidates(None, SAGA, autres) == [(SAGA, ""), (AUTRE, "Autre")]
    assert pu.order_candidates(None, "", []) == []


def test_film_suivant_dans_la_collection_de_l_enchainement(monkeypatch) -> None:
    # une autre collection a ete ouverte pendant le film 1
    _serveur(monkeypatch, derniere_collection=AUTRE)
    suivant = pu.find_next_movie({"Id": "f2", "Type": "Movie"}, SAGA)
    assert suivant["Id"] == "f3"
    assert suivant["CollectionId"] == SAGA


def test_dernier_film_de_la_collection_arrete_l_enchainement(monkeypatch) -> None:
    # le film 3 est aussi dans une autre collection : on ne part pas sur elle
    _serveur(monkeypatch, derniere_collection=AUTRE)
    assert pu.find_next_movie({"Id": "f3", "Type": "Movie"}, SAGA) is None


def test_sans_collection_transmise_comportement_d_avant(monkeypatch) -> None:
    _serveur(monkeypatch, derniere_collection=SAGA)
    suivant = pu.find_next_movie({"Id": "f1", "Type": "Movie"})
    assert suivant["Id"] == "f2" and suivant["CollectionId"] == SAGA


def test_repetition_de_kodi_coupee() -> None:
    assert pu.repeat_to_turn_off(True, False)
    assert pu.repeat_to_turn_off(False, True)
    assert not pu.repeat_to_turn_off(False, False)


def test_enchainement_transmet_la_collection(monkeypatch) -> None:
    envoyes = []
    monkeypatch.setattr(
        pu, "send_event_notification", lambda nom, info: envoyes.append(info)
    )
    reglages = {
        "promptDeleteEpisodePercentage": "100",
        "promptDeleteMoviePercentage": "100",
        "next_movie_mode": "2",
    }
    monkeypatch.setattr(
        pu.xbmcaddon,
        "Addon",
        lambda: SimpleNamespace(getSetting=lambda k: reglages.get(k, "")),
        raising=False,
    )
    monkeypatch.setattr(pu.random_session, "consume_stop_for_random", lambda now: False)
    monkeypatch.setattr(pu.random_session, "is_random", lambda item_id: False)
    monkeypatch.setattr(pu.random_session, "handle_stop", lambda item_id, pct: False)
    monkeypatch.setattr(pu, "string_load", lambda i: "#%s" % i)
    data = {
        "currentPossition": 100,
        "duration": 100,
        "item_type": "Movie",
        "playback_ended": True,
        "next_episode": {"Id": "f3", "Name": "Film 3", "CollectionId": SAGA},
    }
    pu.prompt_for_stop_actions("f2", data)
    assert envoyes == [
        {
            "item_id": "f3",
            "auto_resume": "-1",
            "force_transcode": False,
            "collection_id": SAGA,
        }
    ]


def test_serie_ouverte_sur_ses_episodes_garde_le_tri_de_la_serie() -> None:
    source = (RACINE / "resources/lib/dir_functions.py").read_text(encoding="utf-8")
    assert 'params["media_type"] = "Episodes"' not in source
    assert source.count('params["media_type"] = "Season"') == 2
    from lib.sort_options import sort_context

    assert sort_context("Season") == "InSeries"
