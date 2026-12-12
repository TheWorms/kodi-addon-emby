"""Tests v1.22.9 : liste et contenu des playlists Emby."""

import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import kodi_stubs  # noqa: E402

kodi_stubs.install()

from lib import playlists  # noqa: E402

RACINE = Path(__file__).resolve().parents[1] / "plugin.video.embycon"

# URL enregistree par les versions precedentes (menu Bibliotheques et
# raccourcis du skin) : enfants directs de la bibliotheque Playlists
ANCIENNE = (
    "{server}/emby/Users/{userid}/Items?ParentId=1a2b3c"
    "&Fields={field_filters}&ImageTypeLimit=1&format=json"
)


def _params(url: str) -> dict:
    return dict(urllib.parse.parse_qsl(url.partition("?")[2]))


def test_liste_recursive_filtree_sur_les_playlists() -> None:
    url = playlists.playlists_list_url(ANCIENNE)
    assert url.startswith("{server}/emby/Users/{userid}/Items?")
    p = _params(url)
    assert p["IncludeItemTypes"] == "Playlist"
    assert p["Recursive"] == "true"
    assert "ParentId" not in p
    assert p["SortBy"] == "SortName"
    assert p["ImageTypeLimit"] == "1"
    assert p["format"] == "json"
    # les marqueurs remplaces au telechargement restent lisibles
    assert "Fields={field_filters}" in url


def test_correction_idempotente_et_tri_conserve() -> None:
    une_fois = playlists.playlists_list_url(ANCIENNE)
    assert playlists.playlists_list_url(une_fois) == une_fois
    avec_tri = playlists.playlists_list_url(ANCIENNE + "&SortBy=DateCreated")
    assert _params(avec_tri)["SortBy"] == "DateCreated"
    assert avec_tri.count("SortBy=") == 1


def test_contenu_d_une_playlist() -> None:
    url = playlists.playlist_items_url("pl9")
    assert url == (
        "{server}/emby/Playlists/pl9/Items?UserId={userid}"
        "&Fields={field_filters}&format=json"
    )
    assert "Fields=Chapters,{field_filters}" in playlists.playlist_items_url("pl9", "Chapters,")


def test_playlist_jamais_ecartee_comme_dossier_vide() -> None:
    assert playlists.keep_folder("Playlist", 0, False)
    assert not playlists.keep_folder("Folder", 0, False)
    assert playlists.keep_folder("Folder", 0, True)
    assert playlists.keep_folder("Folder", None, False)


def test_branchements() -> None:
    menu = (RACINE / "resources/lib/menu_functions.py").read_text(encoding="utf-8")
    assert "playlists_list_url(get_emby_url(" in menu
    contenu = (RACINE / "resources/lib/dir_functions.py").read_text(encoding="utf-8")
    assert 'if media_type == "playlists":\n        url = _resolve_playlists_url(url)' in contenu
    assert "u = playlist_items_url(item_details.id)" in contenu
    lecture = (RACINE / "resources/lib/play_utils.py").read_text(encoding="utf-8")
    assert 'if result_type == "Playlist" and shuffle:' in lecture


def test_menu_bibliotheques_pointe_vers_la_bonne_liste(monkeypatch) -> None:
    from lib import menu_functions

    monkeypatch.setattr(menu_functions.sys, "argv", ["plugin://plugin.video.embycon/", "1", ""])
    chemin = menu_functions.get_playlist_path({"Id": "1a2b3c"})
    url = urllib.parse.unquote(chemin.split("?url=", 1)[1].split("&mode=")[0])
    assert chemin.endswith("&mode=GET_CONTENT&media_type=playlists")
    assert _params(url)["IncludeItemTypes"] == "Playlist"
    assert "ParentId" not in _params(url)


# --- enchainement des elements d'une liste de lecture --------------------

from types import SimpleNamespace  # noqa: E402

import lib.play_utils as pu  # noqa: E402
from lib.playnext import next_trigger_time  # noqa: E402

LISTE = "pl7"
ELEMENTS = [
    {"Id": "m1", "Name": "Film A", "Type": "Movie", "PlaylistItemId": "p1"},
    {"Id": "e1", "Name": "Episode B", "Type": "Episode", "PlaylistItemId": "p2"},
    {"Id": "m1", "Name": "Film A", "Type": "Movie", "PlaylistItemId": "p3"},
    {"Id": "v1", "Name": "Clip C", "Type": "Video", "PlaylistItemId": "p4"},
]


def test_contexte_memorise_selon_la_liste_ouverte() -> None:
    contenu = playlists.playlist_items_url(LISTE)
    assert playlists.context_after_listing("Playlist", True, contenu) == ("set", LISTE)
    assert playlists.context_after_listing("playlist", False, contenu) == ("set", LISTE)
    assert playlists.context_after_listing("playlists", True, ANCIENNE) == ("keep", None)
    # widget de l'accueil : ne touche pas a la liste memorisee
    assert playlists.context_after_listing("movies", False, "x") == ("keep", None)
    # autre contenu ouvert dans la fenetre Videos : enchainement annule
    assert playlists.context_after_listing("movies", True, "x") == ("clear", None)


def test_suivant_dans_la_liste_meme_avec_un_doublon() -> None:
    assert playlists.next_in_playlist(ELEMENTS, "m1") == (True, ELEMENTS[1], 0)
    # pendant l'enchainement, PlaylistItemId situe la 2e occurrence
    assert playlists.next_in_playlist(ELEMENTS, "m1", "p3") == (True, ELEMENTS[3], 2)
    assert playlists.next_in_playlist(ELEMENTS, "v1") == (True, None, 3)
    assert playlists.next_in_playlist(ELEMENTS, "absent") == (False, None, -1)


def _serveur(monkeypatch, mode="2", contexte=LISTE):
    class Donnees:
        def get_content(self, url):
            if "/Playlists/" + LISTE + "/Items" in url:
                return {"Items": [dict(i) for i in ELEMENTS]}
            if "/Items/" + LISTE in url:
                return {"Name": "Soirée"}
            return {"Items": []}

    reglages = {"playlist_next_mode": mode}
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
            get_property=lambda k: contexte if k == playlists.CONTEXT_PROPERTY else ""
        ),
    )


def test_suivant_de_la_liste_memorisee(monkeypatch) -> None:
    _serveur(monkeypatch)
    present, suivant = pu.find_next_in_playlist({"Id": "m1", "Name": "Film A"})
    assert present and suivant["Id"] == "e1"
    assert suivant["PlaylistId"] == LISTE and suivant["PlaylistName"] == "Soirée"
    assert pu.playlist_chain_info(suivant) == {"playlist_id": LISTE, "playlist_item_id": "p2"}


def test_dernier_element_arrete_la_liste(monkeypatch) -> None:
    _serveur(monkeypatch)
    assert pu.find_next_in_playlist({"Id": "v1", "Name": "Clip C"}) == (True, None)


def test_hors_liste_ou_reglage_coupe_comportement_d_avant(monkeypatch) -> None:
    _serveur(monkeypatch)
    assert pu.find_next_in_playlist({"Id": "autre"}) == (False, None)
    _serveur(monkeypatch, mode="0")
    assert pu.find_next_in_playlist({"Id": "m1"}) == (False, None)
    _serveur(monkeypatch, contexte="")
    assert pu.find_next_in_playlist({"Id": "m1"}) == (False, None)
    # l'enchainement en cours garde sa liste meme sans contexte
    present, suivant = pu.find_next_in_playlist({"Id": "m1"}, LISTE, "p3")
    assert present and suivant["Id"] == "v1"


def test_fin_d_element_enchaine_le_suivant_de_la_liste(monkeypatch) -> None:
    envoyes = []
    monkeypatch.setattr(pu, "send_event_notification", lambda nom, info: envoyes.append(info))
    reglages = {
        "promptDeleteEpisodePercentage": "100",
        "promptDeleteMoviePercentage": "100",
        "playlist_next_mode": "2",
        "next_movie_mode": "0",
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
    suivant = dict(ELEMENTS[3], PlaylistId=LISTE, PlaylistName="Soirée")
    data = {
        "currentPossition": 100,
        "duration": 100,
        "item_type": "Movie",
        "playback_ended": True,
        "next_source": "playlist",
        "next_episode": suivant,
    }
    # le film suivant d'une collection est coupe, la liste enchaine quand meme
    pu.prompt_for_stop_actions("m1", data)
    assert envoyes == [
        {
            "item_id": "v1",
            "auto_resume": "-1",
            "force_transcode": False,
            "playlist_id": LISTE,
            "playlist_item_id": "p4",
        }
    ]
    # un clip (type Video) enchaine aussi
    envoyes.clear()
    pu.prompt_for_stop_actions("v0", dict(data, item_type="Video"))
    assert len(envoyes) == 1
    # reglage sur « Ne rien faire » : plus d'enchainement
    envoyes.clear()
    reglages["playlist_next_mode"] = "0"
    pu.prompt_for_stop_actions("m1", data)
    assert envoyes == []


def test_proposition_avant_la_fin() -> None:
    def reglages(**valeurs):
        return SimpleNamespace(getSetting=lambda k: valeurs.get(k, ""))

    data = {"next_source": "playlist", "next_episode": {"Id": "x"}, "item_type": "Movie"}
    r = reglages(playlist_next_mode="1", next_movie_trigger_time="180", play_next_trigger_time="30")
    assert next_trigger_time(data, r, 7200) == 180
    assert next_trigger_time(dict(data, item_type="Episode"), r, 1800) == 30
    assert next_trigger_time(dict(data, credits_start=7000 * 10000000), r, 7200) == 200
    # « Enchaîner sans demander » : pas de fenetre
    assert next_trigger_time(data, reglages(playlist_next_mode="2"), 7200) == 0


def test_reglage_par_defaut_enchainer() -> None:
    reglages = (RACINE / "resources/settings.xml").read_text(encoding="utf-8")
    bloc = reglages.split('id="playlist_next_mode"', 1)[1].split("</setting>", 1)[0]
    assert "<default>2</default>" in bloc
    po = (RACINE / "resources/language/resource.language.fr_fr/strings.po").read_text(encoding="utf-8")
    assert 'msgstr "À la fin d\'un élément d\'une liste de lecture"' in po
    assert 'msgctxt "#30917"\nmsgid "Playlist"\nmsgstr "Liste de lecture"' in po


# --- essais quand la requete recursive ne renvoie rien ------------------

BIBLIO = "lib42"
VUES = {"Items": [
    {"Id": "m", "Name": "Films", "CollectionType": "movies"},
    {"Id": BIBLIO, "Name": "Listes de lecture", "CollectionType": "playlists"},
]}


def _repondeur(reponses):
    demandes = []

    def fetch(url):
        demandes.append(url)
        for marqueur, reponse in reponses:
            if marqueur(url):
                return reponse
        return {"Items": [], "TotalRecordCount": 0}

    return fetch, demandes


def test_bibliotheque_retrouvee_dans_les_vues() -> None:
    assert playlists.playlists_library_id(VUES) == BIBLIO
    assert playlists.playlists_library_id({"Items": []}) is None
    assert playlists.library_id_from_url(ANCIENNE) == "1a2b3c"


def test_premier_essai_qui_trouve_des_playlists() -> None:
    fetch, demandes = _repondeur([
        (lambda u: "ParentId=" + BIBLIO in u and "IncludeItemTypes=Playlist" in u,
         {"Items": [{"Id": "p1", "Name": "Soirée", "Type": "Playlist"}], "TotalRecordCount": 1}),
        (lambda u: "ParentId=" + BIBLIO in u,
         {"Items": [{"Id": "d1", "Name": "playlists", "Type": "Folder"}], "TotalRecordCount": 1}),
    ])
    choisi, rapport = playlists.probe_playlists(fetch, BIBLIO)
    assert choisi == "bibliotheque"
    assert len(demandes) == 4 and len(rapport) == 4
    assert rapport[0].startswith("essai recursive : 0 element(s), 0 playlist(s)")
    assert rapport[1] == "essai bibliotheque : 1 element(s), 1 playlist(s) : Soirée [Playlist]"
    assert "playlists [Folder]" in rapport[3]


def test_sans_bibliotheque_seul_l_essai_recursif() -> None:
    fetch, demandes = _repondeur([])
    choisi, rapport = playlists.probe_playlists(fetch, None)
    assert choisi is None and len(demandes) == 1
    assert rapport[1] == "essai bibliotheque : pas de bibliotheque Playlists"


def test_url_de_liste_selon_l_essai_retenu() -> None:
    url = playlists.playlists_list_url(ANCIENNE, "bibliotheque", BIBLIO)
    p = _params(url)
    assert p["ParentId"] == BIBLIO and p["IncludeItemTypes"] == "Playlist" and p["Recursive"] == "true"
    assert _params(playlists.playlists_list_url(ANCIENNE, "enfants", BIBLIO)) == {
        "ParentId": BIBLIO, "Fields": "{field_filters}", "ImageTypeLimit": "1",
        "format": "json", "SortBy": "SortName", "SortOrder": "Ascending",
    }
    # essai inconnu ou sans bibliotheque : requete recursive
    assert "ParentId" not in _params(playlists.playlists_list_url(ANCIENNE, "bibliotheque", None))


def test_resolution_et_journal(monkeypatch) -> None:
    from lib import dir_functions as df

    reponses = {
        "Views": VUES,
        "System/Info/Public": {"Version": "4.9.1.80"},
    }
    lignes = []

    class Donnees:
        def get_content(self, url):
            for cle, rep in reponses.items():
                if cle in url:
                    return rep
            if "ParentId=" + BIBLIO in url and "IncludeItemTypes=Playlist" in url:
                return {"Items": [{"Id": "p1", "Name": "Soirée", "Type": "Playlist"}]}
            return {"Items": []}

    monkeypatch.setattr(df, "DataManager", Donnees)
    monkeypatch.setattr(df.log, "info", lambda msg, *a: lignes.append(msg.format(*a)))
    url = df._resolve_playlists_url(ANCIENNE)
    assert _params(url)["ParentId"] == BIBLIO
    assert "Playlists : aucune en requete recursive, serveur Emby 4.9.1.80" in lignes
    assert any(ligne.startswith("Playlists, vue : Listes de lecture") for ligne in lignes)
    assert "Playlists : essai bibliotheque retenu" in lignes


def test_resolution_directe_si_la_requete_recursive_marche(monkeypatch) -> None:
    from lib import dir_functions as df

    class Donnees:
        def get_content(self, url):
            return {"Items": [{"Id": "p1", "Name": "Soirée", "Type": "Playlist"}]}

    monkeypatch.setattr(df, "DataManager", Donnees)
    url = df._resolve_playlists_url(ANCIENNE)
    assert url == playlists.playlists_list_url(ANCIENNE)


# --- v1.22.10 : note et statut vu dans le contenu d'une liste ------------

def test_type_de_contenu_d_une_liste() -> None:
    # liste melangee : declaree comme des films (vues avec note et « vu »)
    assert playlists.playlist_content_type("mixed") == "movies"
    assert playlists.playlist_content_type("Movie") == "movies"
    assert playlists.playlist_content_type("Video") == "movies"
    assert playlists.playlist_content_type(None) == "movies"
    assert playlists.playlist_content_type("Episode") == "episodes"
    assert playlists.playlist_content_type("MusicVideo") == "musicvideos"
    assert playlists.playlist_content_type("Audio") == "songs"


def test_type_de_contenu_branche() -> None:
    contenu = (RACINE / "resources/lib/dir_functions.py").read_text(encoding="utf-8")
    assert 'if media_type == "playlist" and dir_items:\n        content_type = playlist_content_type(detected_type)' in contenu
    assert contenu.index("playlist_content_type(detected_type)") < contenu.index("xbmcplugin.setContent(pluginhandle, content_type)")
