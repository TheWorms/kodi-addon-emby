# Gnu General Public License - see LICENSE.TXT
from __future__ import annotations

from typing import cast
import os
import threading

import xbmc
import xbmcgui
import xbmcaddon
import xbmcvfs

from .simple_logging import SimpleLogging
from .play_utils import PlaybackMonitorService
from .utils import send_event_notification
from .auto_close import ActionAutoClose
from .translation import string_load


log = SimpleLogging(__name__)


def next_trigger_time(
    play_data: dict | None, settings: xbmcaddon.Addon, duration: float
) -> float:
    """Secondes avant la fin ou proposer l'element suivant (0 = jamais).

    - Episode (v1.20.0, « À la fin d'un épisode » = Proposer) :
      play_next_trigger_time avant la fin.
    - Film d'une collection (v1.17, mode « dialogue ») : au marqueur de
      generique s'il existe, sinon next_movie_trigger_time avant la fin.
    """
    if not play_data or play_data.get("next_episode") is None:
        return 0
    item_type = play_data.get("item_type")
    # v1.22.9 : element d'une liste de lecture (reglage propre, memes delais)
    if play_data.get("next_source") == "playlist":
        if settings.getSetting("playlist_next_mode") != "1":
            return 0
        if item_type == "Movie":
            return _movie_trigger(play_data, settings, duration)
        return _int(settings.getSetting("play_next_trigger_time"))
    if item_type == "Episode":
        if settings.getSetting("next_episode_mode") != "1":
            return 0
        return _int(settings.getSetting("play_next_trigger_time"))
    if item_type == "Movie":
        if settings.getSetting("next_movie_mode") != "1":
            return 0
        return _movie_trigger(play_data, settings, duration)
    return 0


def _movie_trigger(play_data: dict, settings: xbmcaddon.Addon, duration: float) -> float:
    """Film : au marqueur de generique s'il existe, sinon le delai reglé."""
    credits_start = play_data.get("credits_start") or 0
    if credits_start > 0 and duration > 0:
        remaining = duration - credits_start / 10000000.0
        if remaining > 0:
            return remaining
    return _int(settings.getSetting("next_movie_trigger_time"))


def _int(value: str) -> int:
    try:
        return int(value or 0)
    except ValueError:
        return 0


class PlayNextService(threading.Thread):
    stop_thread: bool = False
    monitor: PlaybackMonitorService

    def __init__(self, play_monitor: PlaybackMonitorService) -> None:
        super(PlayNextService, self).__init__()
        self.monitor = play_monitor

    def run(self) -> None:
        from .play_utils import get_playing_data

        settings = xbmcaddon.Addon()
        play_next_dialog = None
        play_next_triggered = False
        is_playing = False

        while not xbmc.Monitor().abortRequested() and not self.stop_thread:
            try:
                player = xbmc.Player()
                if player.isPlaying():
                    if not is_playing:
                        # reglages relus a chaque nouvelle lecture
                        settings = xbmcaddon.Addon()

                    duration = player.getTotalTime()
                    position = player.getTime()
                    time_to_end = duration - position

                    if not play_next_triggered and play_next_dialog is None:
                        play_data = get_playing_data(self.monitor.played_information)
                        trigger_time = next_trigger_time(play_data, settings, duration)

                        if trigger_time > 0 and trigger_time > time_to_end:
                            play_next_triggered = True
                            log.debug(
                                "play_next_triggered duration: {0}, position: {1} time to end: {2} seconds from end",
                                duration,
                                position,
                                time_to_end,
                            )
                            next_item = (play_data or {}).get("next_episode")
                            plugin_path = settings.getAddonInfo("path")
                            plugin_path_real = xbmcvfs.translatePath(
                                os.path.join(plugin_path)
                            )
                            play_next_dialog = PlayNextDialog(
                                "PlayNextDialog.xml",
                                plugin_path_real,
                                "default",
                                "720p",
                            )
                            play_next_dialog.set_episode_info(next_item)
                            play_next_dialog.play_data = play_data
                            play_next_dialog.show()

                    is_playing = True

                else:
                    play_next_triggered = False
                    if play_next_dialog is not None:
                        play_next_dialog.stop_auto_close()
                        play_next_dialog.close()
                        del play_next_dialog
                        play_next_dialog = None

                    is_playing = False
            except Exception as err:
                # v1.14.1 (audit T1) : la boucle ne doit jamais mourir —
                # getTime()/getTotalTime() levent si la lecture
                # s'arrete entre isPlaying() et la lecture de la position
                log.error("PlayNextService : {0}", err)

            if xbmc.Monitor().waitForAbort(1):
                break

    def stop_service(self) -> None:
        log.debug("PlayNextService Stop Called")
        self.stop_thread = True


class PlayNextDialog(xbmcgui.WindowXMLDialog):
    action_exitkeys_id: list[int] | None = None
    episode_info: dict | None = None
    play_called: bool = False
    auto_close_thread: ActionAutoClose | None = None
    # v1.18.1 : donnees de lecture du film en cours, pour noter que le
    # « suivant » a ete traite (lance ou refuse) -> pas de double lancement
    play_data: dict | None = None

    def _mark_handled(self) -> None:
        if self.play_data is not None:
            self.play_data["next_handled"] = True

    def __init__(
        self,
        xmlFilename: str,
        scriptPath: str,
        defaultSkin: str = "default",
        defaultRes: str = "720p",
    ) -> None:
        log.debug("PlayNextDialog: __init__")
        xbmcgui.WindowXML.__init__(
            self, xmlFilename, scriptPath, defaultSkin, defaultRes
        )
        self.auto_close_thread = ActionAutoClose(self)
        self.auto_close_thread.set_timeout(30)
        self.auto_close_thread.start()

    def onInit(self) -> None:
        log.debug("PlayNextDialog: onInit")
        self.action_exitkeys_id = [10, 13]

        log.debug("PlayNextDialog: episode_info : {0}", self.episode_info)

        if self.auto_close_thread is not None:
            self.auto_close_thread.set_callback(self)

        if self.episode_info is None:
            return

        series_name = self.episode_info.get("SeriesName", "n/a")
        season_name = self.episode_info.get("SeasonName", "n/a")
        next_epp_name = self.episode_info.get("Name", "n/a")

        epp_index = self.episode_info.get("IndexNumber", -1)
        season_index = self.episode_info.get("ParentIndexNumber", -1)
        epp_season_number = "s%02d-e%02d" % (season_index, epp_index)

        # v1.17 : film suivant d'une collection (memes controles que l'episode)
        if self.episode_info.get("Type") == "Movie":
            series_name = self.episode_info.get("CollectionName") or ""
            season_name = str(self.episode_info.get("ProductionYear") or "")
            epp_season_number = string_load(30572)

        # v1.22.9 : suivant d'une liste de lecture -> nom de la liste en titre
        if self.episode_info.get("PlaylistId"):
            playlist_name = self.episode_info.get("PlaylistName") or string_load(30917)
            if self.episode_info.get("Type") == "Episode":
                season_name = "%s · %s" % (series_name, season_name)
            else:
                season_name = str(self.episode_info.get("ProductionYear") or "")
                epp_season_number = string_load(30917)
            series_name = playlist_name

        rating = self.episode_info.get("CommunityRating")
        if rating:
            next_epp_name += " (%s)" % (rating,)

        overview = self.episode_info.get("Overview", "n/a")

        overview_label: xbmcgui.ControlTextBox = cast(
            xbmcgui.ControlTextBox, self.getControl(3018)
        )
        overview_label.setText(overview)

        series_label: xbmcgui.ControlLabel = cast(
            xbmcgui.ControlLabel, self.getControl(3011)
        )
        series_label.setLabel(series_name)

        season_label: xbmcgui.ControlLabel = cast(
            xbmcgui.ControlLabel, self.getControl(3016)
        )
        season_label.setLabel(season_name)

        epp_season_num: xbmcgui.ControlLabel = cast(
            xbmcgui.ControlLabel, self.getControl(3017)
        )
        epp_season_num.setLabel(epp_season_number)

        series_label: xbmcgui.ControlLabel = cast(
            xbmcgui.ControlLabel, self.getControl(3012)
        )
        series_label.setLabel(next_epp_name)

        epp_image: xbmcgui.ControlImage = cast(
            xbmcgui.ControlImage, self.getControl(3015)
        )
        epp_image.setImage((self.episode_info.get("art") or {}).get("thumb", ""))

        runtime_ticks = self.episode_info.get("RunTimeTicks", 0)
        if runtime_ticks is None:
            runtime_ticks = 0
        duration = (runtime_ticks / 10000000.0) / 60.0  # convert ticks to minutes
        duration = int(round(duration, 0))
        duration_string = "%s m" % (duration,)
        duration_label: xbmcgui.ControlLabel = cast(
            xbmcgui.ControlLabel, self.getControl(3019)
        )
        duration_label.setLabel(duration_string)

    def update_progress(self, percentage: float) -> None:
        count_down: xbmcgui.ControlProgress = cast(
            xbmcgui.ControlProgress, self.getControl(3030)
        )
        count_down.setPercent(percentage)

    def onFocus(self, controlId: int) -> None:
        pass

    def onAction(self, action: xbmcgui.Action) -> None:
        if action.getId() == 10:  # ACTION_PREVIOUS_MENU
            self._mark_handled()
            if self.auto_close_thread is not None:
                self.auto_close_thread.stop()
            self.close()
        elif action.getId() == 92:  # ACTION_NAV_BACK
            self._mark_handled()
            if self.auto_close_thread is not None:
                self.auto_close_thread.stop()
            self.close()
        else:
            if self.auto_close_thread is not None:
                self.auto_close_thread.set_last()
            log.debug("PlayNextDialog: onAction: {0}", action.getId())

    def onClick(self, controlId: int) -> None:
        if controlId == 3013:
            log.debug("PlayNextDialog: Play Next Episode")
            self.play_called = True
            self._mark_handled()
            if self.auto_close_thread is not None:
                self.auto_close_thread.stop()
            self.close()
            next_item_id = "-1"
            if self.episode_info is not None:
                next_item_id = self.episode_info.get("Id")
            log.debug("Playing Next Episode: {0}", next_item_id)
            play_info = {}
            play_info["item_id"] = next_item_id
            play_info["auto_resume"] = "-1"
            play_info["force_transcode"] = False
            # v1.22.7 : le film suivant garde la collection de l'enchainement
            if self.episode_info is not None and self.episode_info.get("CollectionId"):
                play_info["collection_id"] = self.episode_info.get("CollectionId")
            # v1.22.9 : et la liste de lecture de l'enchainement
            if self.episode_info is not None and self.episode_info.get("PlaylistId"):
                play_info["playlist_id"] = self.episode_info.get("PlaylistId")
                if self.episode_info.get("PlaylistItemId"):
                    play_info["playlist_item_id"] = self.episode_info.get("PlaylistItemId")
            send_event_notification("embycon_play_action", play_info)

        if self.auto_close_thread is not None:
            self.auto_close_thread.set_last()

    def set_episode_info(self, info: dict) -> None:
        self.episode_info = info

    def get_play_called(self) -> bool:
        return self.play_called

    def stop_auto_close(self) -> None:
        if self.auto_close_thread is not None:
            self.auto_close_thread.stop()
            # EmbyCon FR: attendre la fin reelle du thread avant que l'appelant
            # ne detruise le dialogue (close + del) : sinon le thread peut
            # encore toucher getControl() sur un objet libere -> segfault.
            if self.auto_close_thread.is_alive():
                self.auto_close_thread.join(2)
            self.auto_close_thread = None
