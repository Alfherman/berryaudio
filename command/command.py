import logging
import time

from core.actor import Actor
from core.types import Command, PlaybackState

logger = logging.getLogger(__name__)

# A second STOP within this time also clears the tracklist (playlist, album...).
STOP_CLEAR_WINDOW = 3.0


class CommandExtension(Actor):
    def __init__(self, name, core, db, config):
        super().__init__()
        self._name = name
        self._core = core
        self._db = db
        self._config = config
        self._last_stop = 0.0

    async def on_config_update(self, config):
        pass

    async def on_event(self, message):
        event = message.get("event")
        if event == "command":
            action = message.get("action")

            if action == Command.STANDBY:
                await self._core.request("system.standby")

            elif action == Command.PLAY_PAUSE:
                await self._core.request("playback.play")

            elif action == Command.PLAY:
                # Never toggles: resumes a paused track, (re)starts the last
                # track when stopped, keeps playing when already playing.
                state = await self._core.request("playback.get_state")
                if state != PlaybackState.PLAYING:
                    current = await self._core.request("playback.get_current_tl_track")
                    if current is not None:
                        await self._core.request("playback.play")

            elif action == Command.PAUSE:
                state = await self._core.request("playback.get_state")
                if state == PlaybackState.PLAYING:
                    await self._core.request("playback.pause")

            elif action == Command.STOP:
                now = time.monotonic()
                if now - self._last_stop <= STOP_CLEAR_WINDOW:
                    self._last_stop = 0.0
                    await self._core.request("tracklist.clear")
                    logger.info("Stop pressed twice: tracklist cleared")
                else:
                    self._last_stop = now
                    await self._core.request("playback.stop")

            elif action == Command.NEXT:
                await self._core.request("playback.next")

            elif action == Command.PREVIOUS:
                await self._core.request("playback.previous")

            elif action == Command.MUTE:
                await self._core.request("mixer.toggle_mute")

    async def on_start(self):
        logger.info("Started")

    async def on_stop(self):
        logger.info("Stopped")
