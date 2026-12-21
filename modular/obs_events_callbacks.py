#  OBS Smart Replays is an OBS script that allows more flexible replay buffer management:
#  set the clip name depending on the current window, set the file name format, etc.
#  Copyright (C) 2024 qvvonk
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU Affero General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU Affero General Public License for more details.

from .globals import VARIABLES, PN, CONSTANTS, PopupPathDisplayModes
from .tech import log
from .obs_related import (get_replay_buffer_max_time, request_buffer_restart, begin_restart_polling,
                          get_current_scene_name)
from .script_helpers import notify
from .other_callbacks import restart_replay_buffering_callback, append_clip_exe_history, append_video_exe_history
from .save_buffer import move_clip_file
from pathlib import Path

import obspython as obs
from collections import deque, defaultdict
import traceback


def on_scene_changed_callback(event):
    if event not in (obs.OBS_FRONTEND_EVENT_SCENE_CHANGED,
                     obs.OBS_FRONTEND_EVENT_FINISHED_LOADING,
                     obs.OBS_FRONTEND_EVENT_SCENE_COLLECTION_CHANGED):
        return

    try:
        VARIABLES.current_scene_name = get_current_scene_name()
    except Exception:
        log.debug(traceback.format_exc())


def on_buffer_recording_started_callback(event):
    """
    Resets and starts recording executables history.
    Starts replay buffer auto restart loop.
    """
    if event is not obs.OBS_FRONTEND_EVENT_REPLAY_BUFFER_STARTED:
        return

    log.debug("Replay buffer started.")

    # Reset and restart exe history
    VARIABLES.clip_exe_history = deque([], maxlen=max(1, get_replay_buffer_max_time()))
    log.debug(f"Exe history deque created. Maxlen={VARIABLES.clip_exe_history.maxlen}.")
    obs.timer_add(append_clip_exe_history, 1000)

    # Start replay buffer auto restart loop.
    if restart_loop_time := obs.obs_data_get_int(VARIABLES.script_settings, PN.PROP_RESTART_BUFFER_LOOP):
        obs.timer_add(restart_replay_buffering_callback, restart_loop_time * 1000)


def on_buffer_recording_stopped_callback(event):
    """
    Stops recording executables history.
    Stops replay buffer auto restart loop.
    """
    if event is not obs.OBS_FRONTEND_EVENT_REPLAY_BUFFER_STOPPED:
        return

    obs.timer_remove(append_clip_exe_history)
    obs.timer_remove(restart_replay_buffering_callback)
    if VARIABLES.clip_exe_history is not None:
        VARIABLES.clip_exe_history.clear()

    if CONSTANTS.CLIPS_FORCE_MODE_LOCK.locked():
        log.warning("Replay buffer stopped while a save was pending. Releasing the save lock.")
        VARIABLES.force_mode = None
        VARIABLES.instant_popup_shown = False
        VARIABLES.pending_clip_name = None
        CONSTANTS.CLIPS_FORCE_MODE_LOCK.release()

    if VARIABLES.restart_pending:
        VARIABLES.restart_pending = False
        log.debug("Replay buffer stopped for a restart.")
        begin_restart_polling()
    else:
        log.warning("Replay buffer stopped. Clips cannot be saved until it is running again.")


def on_buffer_save_callback(event):
    if event is not obs.OBS_FRONTEND_EVENT_REPLAY_BUFFER_SAVED:
        return

    path_display_type = obs.obs_data_get_int(VARIABLES.script_settings,
                                             PN.PROP_POPUP_PATH_DISPLAY_MODE)
    path_display_type = PopupPathDisplayModes(path_display_type)

    log.debug(f"{'SAVING BUFFER':->50}")

    try:
        clip_name, path = move_clip_file(mode=VARIABLES.force_mode)
        if obs.obs_data_get_bool(VARIABLES.script_settings, PN.PROP_RESTART_BUFFER):
            request_buffer_restart()

        notify(True, path, path_display_mode=path_display_type, skip_popup=VARIABLES.instant_popup_shown)
    except Exception:
        log.error("An error occurred while moving file to the new destination.")
        log.debug(traceback.format_exc())
        notify(False, Path(), path_display_mode=path_display_type)
    finally:
        VARIABLES.force_mode = None
        VARIABLES.instant_popup_shown = False
        VARIABLES.pending_clip_name = None
        if CONSTANTS.CLIPS_FORCE_MODE_LOCK.locked():
            CONSTANTS.CLIPS_FORCE_MODE_LOCK.release()
    log.debug("-" * 50)


def on_video_recording_started_callback(event):  # todo: for future updates
    if event is not obs.OBS_FRONTEND_EVENT_RECORDING_STARTED:
        return

    VARIABLES.video_exe_history = defaultdict(int)
    obs.timer_add(append_video_exe_history, 1000)


def on_video_recording_stopping_callback(event):  # todo: for future updates
    if event is not obs.OBS_FRONTEND_EVENT_RECORDING_STOPPING:
        return

    obs.timer_remove(append_video_exe_history)


def on_video_recording_stopped_callback(event):  # todo: for future updates
    if event is not obs.OBS_FRONTEND_EVENT_RECORDING_STOPPED:
        return

    VARIABLES.video_exe_history = None
