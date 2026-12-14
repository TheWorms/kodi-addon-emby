# Gnu General Public License - see LICENSE.TXT
"""v1.22.9 : playlists Emby (liste et contenu).

- Liste : Emby ne renvoie les playlists qu'en requete recursive filtree sur
  le type Playlist (avis d'Emby : « playlists can be queried just like any
  other kind of item », avec Recursive=true). L'ancienne requete (enfants
  directs de la bibliotheque Playlists) ne donnait que des dossiers, ecartes
  comme vides : la liste restait vide alors que l'appli Android les montre.
  La correction s'applique aussi aux raccourcis deja enregistres dans le
  skin (meme URL), puisqu'elle est faite a l'ouverture de la liste.
- Contenu : point d'acces dedie /Playlists/{Id}/Items, dans l'ordre de la
  playlist.

Module sans dependance Kodi : testable hors Kodi.
"""

from __future__ import annotations

import re
import urllib.parse

_DROPPED = {"parentid", "includeitemtypes", "recursive", "isvirtualunaired"}

# v1.22.9 : liste de lecture ouverte en dernier (enchainement de ses elements)
CONTEXT_PROPERTY = "embycon_last_playlist_id"
PLAYLIST_STRING = 30917


# v1.22.9 : facons de demander les playlists, essayees dans l'ordre quand
# la premiere ne renvoie rien (le journal dit laquelle marche sur le serveur)
PROBES: list[tuple[str, list[tuple[str, str]]]] = [
    ("recursive", [("IncludeItemTypes", "Playlist"), ("Recursive", "true")]),
    ("bibliotheque", [("IncludeItemTypes", "Playlist"), ("Recursive", "true")]),
    ("bibliotheque-tout", [("Recursive", "true")]),
    ("enfants", []),
]


def _probe_params(name: str, library_id: str | None) -> list[tuple[str, str]] | None:
    for probe_name, params in PROBES:
        if probe_name == name:
            if probe_name == "recursive":
                return list(params)
            if not library_id:
                return None
            return [("ParentId", library_id)] + list(params)
    return None


def library_id_from_url(url: str) -> str | None:
    """Bibliotheque Playlists d'une ancienne URL (raccourci du skin)."""
    match = re.search(r"[?&]ParentId=([0-9A-Za-z]+)", url)
    return match.group(1) if match else None


def playlists_library_id(views: dict | None) -> str | None:
    """Bibliotheque de type « playlists » parmi les vues de l'utilisateur."""
    for view in (views or {}).get("Items") or []:
        if str(view.get("CollectionType") or "").lower() == "playlists":
            return view.get("Id")
    return None


def describe_items(items: list, count: int = 6) -> str:
    """« Nom [Type], ... » pour le journal."""
    parts = ["%s [%s]" % (i.get("Name") or i.get("Id"), i.get("Type")) for i in items[:count]]
    if len(items) > count:
        parts.append("... +%d" % (len(items) - count))
    return ", ".join(parts)


def probe_playlists(fetch, library_id: str | None) -> tuple[str | None, list[str]]:
    """Essaie chaque facon de demander les playlists.

    fetch(url) -> reponse JSON d'Emby. Renvoie (premier essai qui trouve
    des playlists ou None, lignes de journal).
    """
    chosen = None
    report = []
    for name, _ in PROBES:
        params = _probe_params(name, library_id)
        if params is None:
            report.append("essai %s : pas de bibliotheque Playlists" % name)
            continue
        url = (
            "{server}/emby/Users/{userid}/Items?"
            + "&".join(k + "=" + v for k, v in params)
            + "&Limit=50&format=json"
        )
        result = fetch(url) or {}
        items = result.get("Items") or []
        found = [i for i in items if i.get("Type") == "Playlist"]
        report.append(
            "essai %s : %d element(s), %d playlist(s) : %s"
            % (name, result.get("TotalRecordCount", len(items)), len(found), describe_items(items))
        )
        if found and chosen is None:
            chosen = name
    return chosen, report


def playlists_list_url(
    url: str, probe: str = "recursive", library_id: str | None = None
) -> str:
    """URL de la liste des playlists de l'utilisateur, triees par nom."""
    base, _, query = url.partition("?")
    kept = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(query, keep_blank_values=True)
        if key.lower() not in _DROPPED
    ]
    keys = {key.lower() for key, _ in kept}
    params = _probe_params(probe, library_id)
    if params is None:
        params = _probe_params("recursive", None) or []
    kept = list(params) + kept
    if "sortby" not in keys:
        kept += [("SortBy", "SortName"), ("SortOrder", "Ascending")]
    if "format" not in keys:
        kept.append(("format", "json"))
    return (
        base
        + "?"
        + "&".join(
            key + "=" + urllib.parse.quote_plus(value, safe="{},") for key, value in kept
        )
    )


def playlist_items_url(playlist_id: str, extra_fields: str = "") -> str:
    """URL du contenu d'une playlist, dans l'ordre de la playlist."""
    return (
        "{server}/emby/Playlists/"
        + playlist_id
        + "/Items?UserId={userid}&Fields="
        + extra_fields
        + "{field_filters}&format=json"
    )


def keep_folder(item_type: str | None, recursive_count, show_empty: bool) -> bool:
    """Dossier affiche ? Une playlist l'est toujours : Emby ne compte pas
    toujours ses elements (RecursiveItemCount a 0 pour une playlist pleine)."""
    return show_empty or item_type == "Playlist" or recursive_count != 0


def playlist_id_from_url(url: str) -> str | None:
    """Identifiant de la liste de lecture dont l'URL liste le contenu."""
    match = re.search(r"/Playlists/([0-9A-Za-z]+)/Items", url) or re.search(
        r"[?&]ParentId=([0-9A-Za-z]+)", url
    )
    return match.group(1) if match else None


def context_after_listing(
    media_type: str | None, in_videos_window: bool, url: str
) -> tuple[str, str | None]:
    """Que faire de la liste de lecture memorisee quand une liste s'ouvre.

    - contenu d'une liste de lecture : ("set", id) ;
    - autre contenu ouvert dans la fenetre Videos : ("clear", None), un
      element lance ailleurs ne doit pas enchainer sur la liste ;
    - widget de l'accueil, ou liste des listes de lecture : ("keep", None).
    """
    media_type = str(media_type or "").lower()
    if media_type == "playlist":
        playlist_id = playlist_id_from_url(url)
        return ("set", playlist_id) if playlist_id else ("keep", None)
    if media_type == "playlists" or not in_videos_window:
        return ("keep", None)
    return ("clear", None)


def next_in_playlist(
    items: list, item_id: str | None, playlist_item_id: str | None = None
) -> tuple[bool, dict | None, int]:
    """(present, element suivant ou None si dernier, position 0..n-1).

    PlaylistItemId (transmis pendant un enchainement) situe l'element meme
    s'il figure plusieurs fois dans la liste ; sinon, premiere occurrence.
    """
    position = -1
    if playlist_item_id:
        for index, item in enumerate(items):
            if item.get("PlaylistItemId") == playlist_item_id and item.get("Id") == item_id:
                position = index
                break
    if position < 0:
        for index, item in enumerate(items):
            if item.get("Id") == item_id:
                position = index
                break
    if position < 0:
        return False, None, -1
    following = items[position + 1] if position + 1 < len(items) else None
    return True, following, position


# v1.22.10 : type de contenu Kodi du contenu d'une liste de lecture
_CONTENT_BY_TYPE = {
    "Episode": "episodes",
    "MusicVideo": "musicvideos",
    "Audio": "songs",
}


def playlist_content_type(detected_type: str | None) -> str:
    """Type de contenu a declarer a Kodi pour le contenu d'une liste.

    Une liste melangee (films et episodes) n'avait aucun type : le skin
    n'offrait alors que sa liste « fichiers », sans note ni marque « vu ».
    Elle est declaree comme des films (vues Liste, Affiches... avec note et
    statut vu) ; une liste d'episodes, de clips ou de musique garde son type.
    """
    return _CONTENT_BY_TYPE.get(str(detected_type or ""), "movies")


# v1.22.11 : curseur du contenu d'une liste de lecture. Le plugin calcule
# l'element a selectionner (FOCUS_PROPERTY, JSON) ; le moniteur des vues du
# service le selectionne une fois la liste affichee (et apres son
# rafraichissement au retour d'une lecture).
FOCUS_PROPERTY = "embycon_playlist_focus"


def focus_position(entries: list) -> int | None:
    """Element a selectionner : entries = [(id, vu, en_cours, derniere_lecture)].

    - element lu le plus recemment, arrete en cours : lui ;
    - lu jusqu'au bout : le suivant (lui s'il est le dernier) ;
    - aucun element lu : None (Kodi garde sa selection).
    """
    latest = -1
    latest_date = ""
    for index, entry in enumerate(entries):
        date = entry[3] or ""
        if date and date > latest_date:
            latest, latest_date = index, date
    if latest < 0:
        return None
    _, played, resumable, _ = entries[latest]
    if played and not resumable and latest + 1 < len(entries):
        return latest + 1
    return latest


def playlist_id_from_folder(folder_path: str) -> str | None:
    """Liste de lecture affichee par un dossier EmbyCon (Container.FolderPath)."""
    params = urllib.parse.parse_qs(urllib.parse.urlparse(folder_path or "").query)
    if (params.get("media_type") or [""])[0].lower() != "playlist":
        return None
    return playlist_id_from_url((params.get("url") or [""])[0])


def item_id_from_path(path: str) -> str | None:
    """Element Emby d'un chemin d'element EmbyCon (?item_id=...&mode=PLAY)."""
    params = urllib.parse.parse_qs(urllib.parse.urlparse(path or "").query)
    return (params.get("item_id") or [None])[0]


def pick_display_index(paths: list, item_id: str, position: int) -> int | None:
    """Rang affiche de l'element (un « .. » peut preceder la liste) ; s'il y
    figure plusieurs fois, l'occurrence la plus proche de sa position."""
    matches = [i for i, path in enumerate(paths) if item_id_from_path(path) == item_id]
    if not matches:
        return None
    return min(matches, key=lambda i: min(abs(i - position), abs(i - position - 1)))
