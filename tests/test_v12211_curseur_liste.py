"""Tests v1.22.11 : curseur du contenu d'une liste de lecture."""

import json
import sys
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))

import kodi_stubs  # noqa: E402

kodi_stubs.install()

from lib import playlists  # noqa: E402
from lib.item_functions import GuiItem  # noqa: E402

LISTE = "pl7"
CONTENU = playlists.playlist_items_url(LISTE)
DOSSIER = (
    "plugin://plugin.video.embycon/?url="
    + urllib.parse.quote(CONTENU)
    + "&mode=GET_CONTENT&media_type=Playlist&sort=none"
)


def _chemin(item_id: str) -> str:
    return "plugin://plugin.video.embycon/?item_id=%s&mode=PLAY" % item_id


# --- element a selectionner -----------------------------------------------

def test_film_arrete_en_cours_reste_selectionne() -> None:
    entrees = [
        ("a", True, False, "2026-12-13T20:00:00.0000000Z"),
        ("b", False, True, "2026-12-14T21:30:00.0000000Z"),  # arrete en cours
        ("c", False, False, ""),
    ]
    assert playlists.focus_position(entrees) == 1


def test_film_lu_jusqu_au_bout_curseur_sur_le_suivant() -> None:
    entrees = [
        ("a", True, False, "2026-12-13T20:00:00.0000000Z"),
        ("b", True, False, "2026-12-14T21:30:00.0000000Z"),  # fini
        ("c", False, False, ""),
    ]
    assert playlists.focus_position(entrees) == 2


def test_dernier_de_la_liste_fini_reste_dessus() -> None:
    entrees = [("a", True, False, "2026-12-13T20:00:00Z"), ("b", True, False, "2026-12-14T20:00:00Z")]
    assert playlists.focus_position(entrees) == 1


def test_film_revu_et_arrete_en_cours() -> None:
    # deja vu autrefois, relance puis arrete : on revient dessus
    entrees = [("a", True, True, "2026-12-14T20:00:00Z"), ("b", False, False, "")]
    assert playlists.focus_position(entrees) == 0


def test_liste_jamais_lue() -> None:
    assert playlists.focus_position([("a", False, False, ""), ("b", False, False, "")]) is None
    assert playlists.focus_position([]) is None


# --- dossier affiche et rang dans la vue -----------------------------------

def test_liste_de_lecture_du_dossier_affiche() -> None:
    assert playlists.playlist_id_from_folder(DOSSIER) == LISTE
    assert playlists.playlist_id_from_folder(DOSSIER.replace("media_type=Playlist", "media_type=movies")) is None
    assert playlists.playlist_id_from_folder("") is None


def test_rang_affiche_avec_dossier_parent_et_doublon() -> None:
    chemins = ["plugin://plugin.video.embycon/?mode=GET_CONTENT", _chemin("a"), _chemin("b"), _chemin("a"), ""]
    # « .. » en tete : l'element de position 0 est au rang 1
    assert playlists.pick_display_index(chemins, "a", 0) == 1
    # doublon : l'occurrence la plus proche de sa position dans la liste
    assert playlists.pick_display_index(chemins, "a", 2) == 3
    assert playlists.pick_display_index(chemins, "b", 1) == 2
    assert playlists.pick_display_index(chemins, "zz", 0) is None
    # pas de confusion entre identifiants qui se ressemblent
    assert playlists.pick_display_index([_chemin("ab")], "a", 0) is None


# --- demande publiee par le plugin ------------------------------------------

def test_demande_de_curseur_publiee(monkeypatch) -> None:
    from lib import dir_functions as df

    proprietes = {}
    fenetre = SimpleNamespace(
        set_property=lambda k, v: proprietes.__setitem__(k, v),
        clear_property=lambda k: proprietes.pop(k, None),
    )
    monkeypatch.setattr(df, "HomeWindow", lambda: fenetre)

    def element(item_id, vu, en_cours, date):
        return GuiItem(
            url=_chemin(item_id), list_item=None, is_folder=False, play_count=1 if vu else 0,
            item_id=item_id, resumable=en_cours, last_played=date,
        )

    elements = [element("a", True, False, "2026-12-14T20:00:00Z"), element("b", False, False, "")]
    df._request_playlist_focus(CONTENU, elements)
    demande = json.loads(proprietes[playlists.FOCUS_PROPERTY])
    assert demande["playlist_id"] == LISTE and demande["item_id"] == "b" and demande["position"] == 1

    # liste jamais lue : plus de demande en attente
    df._request_playlist_focus(CONTENU, [element("a", False, False, "")])
    assert playlists.FOCUS_PROPERTY not in proprietes


def test_derniere_lecture_lue_dans_les_donnees_emby() -> None:
    source = (Path(__file__).resolve().parents[1] / "plugin.video.embycon/resources/lib/item_functions.py").read_text(
        encoding="utf-8"
    )
    assert 'item_details.last_played = str(user_data.get("LastPlayedDate") or "")' in source
    assert "resumable=(item_details.resume_time or 0) > 0," in source


# --- moniteur des vues : selection dans la liste affichee --------------------

class FauxKodi:
    def __init__(self, chemins, vue=50) -> None:
        self.chemins = chemins
        self.vue = vue
        self.selection = 0
        self.ordres = []

    def getInfoLabel(self, label: str) -> str:
        if label == "Container.NumItems":
            return str(len(self.chemins) - 1)  # sans le « .. »
        prefixe = "Container(%s).ListItemAbsolute(" % self.vue
        if label.startswith(prefixe):
            rang = int(label[len(prefixe):].split(")")[0])
            return self.chemins[rang] if rang < len(self.chemins) else ""
        if label == "Container(%s).ListItem.FileNameAndPath" % self.vue:
            return self.chemins[self.selection]
        return ""

    def executebuiltin(self, ordre: str) -> None:
        self.ordres.append(ordre)
        if ordre.startswith("SetFocus("):
            self.selection = int(ordre[len("SetFocus("):].split(",")[1])


def _moniteur(monkeypatch, kodi, demande):
    import lib.view_memory as vm

    monkeypatch.setattr(vm.xbmc, "getInfoLabel", kodi.getInfoLabel, raising=False)
    monkeypatch.setattr(vm.xbmc, "executebuiltin", kodi.executebuiltin, raising=False)
    monkeypatch.setattr(vm.xbmcgui, "Window", lambda _id: SimpleNamespace(getFocusId=lambda: kodi.vue), raising=False)
    monkeypatch.setattr(
        vm, "HomeWindow",
        lambda: SimpleNamespace(get_property=lambda k: json.dumps(demande) if k == playlists.FOCUS_PROPERTY else ""),
    )
    return vm.ViewMonitor.__new__(vm.ViewMonitor)


def test_curseur_place_une_seule_fois(monkeypatch) -> None:
    kodi = FauxKodi(["plugin://plugin.video.embycon/?mode=GET_CONTENT", _chemin("a"), _chemin("b"), _chemin("c")])
    demande = {"playlist_id": LISTE, "item_id": "c", "position": 2, "stamp": 1.0}
    moniteur = _moniteur(monkeypatch, kodi, demande)
    moniteur._playlist_focus(DOSSIER, None)
    assert kodi.ordres == ["SetFocus(50,3,absolute)"]
    # selection verifiee au tour suivant, puis plus rien : l'utilisateur garde la main
    moniteur._playlist_focus(DOSSIER, None)
    kodi.selection = 1
    moniteur._playlist_focus(DOSSIER, None)
    assert kodi.ordres == ["SetFocus(50,3,absolute)"]


def test_autre_liste_affichee_pas_de_curseur(monkeypatch) -> None:
    kodi = FauxKodi(["", _chemin("a")])
    demande = {"playlist_id": "autre", "item_id": "a", "position": 0, "stamp": 2.0}
    moniteur = _moniteur(monkeypatch, kodi, demande)
    moniteur._playlist_focus(DOSSIER, None)
    assert kodi.ordres == []
