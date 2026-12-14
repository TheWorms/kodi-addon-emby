"""Notes des releases GitHub tirées du <news> d'addon.xml (action Release)."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/release_notes.py"
_spec = importlib.util.spec_from_file_location("release_notes", SCRIPT)
notes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(notes)

NEWS = (
    "1.22.11 : curseur sur le dernier élément lu. "
    "1.22.10 : note et statut vu (une liste mêlant films et épisodes). "
    "1.22.9 : playlists visibles ; voir la v1.20.0 : rien. "
    "1.22.8 : film suivant."
)


def test_decoupage_par_version() -> None:
    segments = notes.news_segments(NEWS)
    assert [v for v, _ in segments] == ["1.22.11", "1.22.10", "1.22.9", "1.22.8"]
    # « v1.20.0 : » dans un texte n'est pas une nouvelle version
    assert segments[2][1] == "playlists visibles ; voir la v1.20.0 : rien."


def test_versions_depuis_le_tag_precedent() -> None:
    texte = notes.build_notes("v1.22.11", NEWS, "v1.22.9", "TheWorms/kodi-addon-emby")
    assert texte.startswith("### 1.22.11\n\nCurseur sur le dernier élément lu.")
    assert "### 1.22.10\n\nNote et statut vu" in texte
    assert "1.22.9" not in texte.split("Toutes les modifications")[0]
    assert texte.rstrip().endswith("compare/v1.22.9...v1.22.11")


def test_sans_tag_precedent_seulement_la_version() -> None:
    texte = notes.build_notes("v1.22.8", NEWS, None, None)
    assert texte == "### 1.22.8\n\nFilm suivant.\n"
