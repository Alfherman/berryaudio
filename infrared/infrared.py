import asyncio
import logging
import threading
import time
import evdev
import subprocess
import json
import pathlib

from core.actor import Actor
from core.types import Command

logger = logging.getLogger(__name__)

IR_PATH = "/usr/bin/ir-keytable"

# While a key is held the remote resends its frame about every 108 ms.
# A longer pause than RELEASE_GAP means the key was released in between.
RELEASE_GAP = 0.25
# Holding a key repeats it after REPEAT_DELAY; only these commands repeat,
# every given number of seconds (one volume step per frame, ~9 steps/s).
REPEAT_DELAY = 0.4
REPEAT_INTERVAL = {
    Command.VOLUME_UP: 0.09,
    Command.VOLUME_DOWN: 0.09,
    Command.UP: 0.2,
    Command.DOWN: 0.2,
    Command.LEFT: 0.2,
    Command.RIGHT: 0.2,
}
# Holding a key with "long_press" (see remotes/*.json) at least LONG_PRESS
# seconds additionally sends that command once (MENU: short = "..." menu,
# long = start page).
LONG_PRESS = 0.8

# Key mappings of the remotes, one JSON file per remote (see README.md).
REMOTES_DIR = pathlib.Path(__file__).resolve().parent / "remotes"


def _parse_code(value) -> int:
    if isinstance(value, int):
        return value
    return int(str(value).strip(), 0)  # "0x8888E0" or "8970464"


def _parse_command(value, source: str) -> Command | None:
    if value in (None, ""):
        return None
    try:
        return Command(value)
    except ValueError:
        logger.warning(
            f"{source}: unknown command '{value}' "
            f"(valid: {', '.join(c.value for c in Command)})"
        )
        return None


def load_remotes(directory: pathlib.Path = REMOTES_DIR):
    """
    Read all remotes/*.json files (in name order, a later file overrides
    codes of an earlier one).
    Returns (mapping code -> command, long press code -> command, protocols).
    """
    mapping: dict[int, Command] = {}
    long_press: dict[int, Command] = {}
    protocols: list[str] = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            logger.error(f"Cannot read remote file {path.name}: {e}")
            continue
        protocol = str(data.get("protocol") or "nec").strip()
        if protocol not in protocols:
            protocols.append(protocol)
        count = 0
        for key in data.get("keys", []):
            source = f"{path.name} {key.get('button') or key.get('code')}"
            try:
                code = _parse_code(key["code"])
            except (KeyError, ValueError):
                logger.warning(f"{source}: invalid or missing code")
                continue
            command = _parse_command(key.get("command"), source)
            if command is None:
                continue  # unassigned / reserved key
            mapping[code] = command
            count += 1
            long_command = _parse_command(key.get("long_press"), source)
            if long_command is not None:
                long_press[code] = long_command
        logger.info(f"Remote '{data.get('name', path.stem)}': {count} keys ({protocol})")
    return mapping, long_press, protocols or ["nec"]


class InfraredExtension(Actor):
    def __init__(self, name, core, db, config):
        super().__init__()
        self._name = name
        self._core = core
        self._db = db
        self._config = config
        self._ir_device = None
        self._last_code = None
        self._last_frame = 0.0
        self._press_start = 0.0
        self._last_sent = 0.0
        self._long_sent = False
        self._volume = 0
        self._mute = False
        self._thread = None
        self._proc = None
        self._mapping, self._long_press, self._protocols = load_remotes()

    async def on_start(self):
        devices = [evdev.InputDevice(path) for path in evdev.list_devices()]
        for device in devices:
            if "gpio_ir" in device.name.lower():
                self._ir_device = device
                break

        if not self._ir_device:
            logger.error("No IR device found")
            return

        logger.info(f"IR device found: {self._ir_device.name}")
        self._ir_init()

        if self._proc is not None:
            self._thread = threading.Thread(
                target=self._handle_receive, daemon=True
            ).start()

    def _ir_init(self):
        cmd = [
            "sudo",
            IR_PATH,
            "-c",
            "-p",
            # Only the protocols of the configured remotes (e.g. "nec");
            # "all" decodes noise as bogus codes (0x7fffffff, 0x4fffffff)
            # that also broke held keys.
            ",".join(self._protocols),
            "-t",
        ]
        self._proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1
        )

        def log(stream, label):
            for line in iter(stream.readline, ""):
                if "warning" in line:
                    logger.warning(line.strip())
            stream.close()

        threading.Thread(
            target=log, args=(self._proc.stdout, "STDOUT"), daemon=True
        ).start()

    async def on_event(self, message):
        pass

    async def on_stop(self):
        if self._thread is not None:
            self._thread.terminate()
            self._thread.kill()

        if self._proc is not None:
            self._proc.terminate()
            self._proc.kill()

        if self._ir_device:
            self._ir_device.close()

        logger.info("Stopped")

    def _emit_command(self, action, code):
        self._core.send(
            target=["web", "display", "command"],
            event="command",
            action=action,
        )
        logger.info(f"IR code 0x{code:x} {action}")

    def _handle_receive(self):
        try:
            for event in self._ir_device.read_loop():
                if event.type != evdev.ecodes.EV_MSC:
                    continue
                code = event.value
                now = time.monotonic()
                action = self._mapping.get(code)
                if not action:
                    # Shown once per key press: to find the codes of a remote,
                    # see infrared/README.md.
                    if code != self._last_code or (now - self._last_frame) > RELEASE_GAP:
                        logger.info(f"Unmapped IR code: 0x{code:X}")
                    self._last_code = code
                    self._last_frame = now
                    continue

                new_press = (
                    code != self._last_code
                    or (now - self._last_frame) > RELEASE_GAP
                )
                self._last_code = code
                self._last_frame = now

                if new_press:
                    self._press_start = now
                    self._last_sent = now
                    self._long_sent = False
                    self._emit_command(action, code)
                    continue

                long_action = self._long_press.get(code)
                if (
                    long_action is not None
                    and not self._long_sent
                    and (now - self._press_start) >= LONG_PRESS
                ):
                    self._long_sent = True
                    self._emit_command(long_action, code)
                    continue

                interval = REPEAT_INTERVAL.get(action)
                if (
                    interval is not None
                    and (now - self._press_start) >= REPEAT_DELAY
                    and (now - self._last_sent) >= interval
                ):
                    self._last_sent = now
                    self._emit_command(action, code)
        except Exception as e:
            logger.error(f"IR read loop error: {e}")
