"""Runs the virtual camera: draws frames, encodes them, and serves them over RTSP.

An ONVIF service next to it lets clients turn the camera and zoom.
"""

import os
import signal
import subprocess
import sys
import time
from datetime import timedelta

from onvif_server import PORT, OnvifService, start_onvif_server
from scene import FRAME, View, draw_background, render

FRAMES_PER_SECOND = 10

ENCODER = [
    "ffmpeg", "-hide_banner", "-loglevel", "error",
    "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{FRAME[0]}x{FRAME[1]}", "-r", str(FRAMES_PER_SECOND), "-i", "-",
    "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-pix_fmt", "yuv420p",
    # A key frame every second, so that viewers get a picture quickly.
    "-g", str(FRAMES_PER_SECOND), "-threads", "1",
    "-f", "rtsp", "-rtsp_transport", "tcp", "rtsp://127.0.0.1:8554/stream",
]  # fmt: skip


def main() -> int:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    server = subprocess.Popen(["mediamtx", "/app/mediamtx.yml"])
    time.sleep(1)
    encoder = subprocess.Popen(ENCODER, stdin=subprocess.PIPE)

    background, view = draw_background(), View()
    # A clock that is wrong on purpose, to test how clients deal with it.
    clock_offset = timedelta(seconds=int(os.environ.get("CLOCK_OFFSET_SECONDS", "0")))
    onvif = OnvifService(view, clock_offset)
    start_onvif_server(onvif)

    print("Virtual camera is running: rtsp://camera:demo@<host>:8554/stream")
    print(f"ONVIF answers on port {PORT}, with the same user and password")
    next_frame = time.monotonic()
    try:
        while server.poll() is None and encoder.poll() is None:
            onvif.motor.advance()
            encoder.stdin.write(render(background, view, time.time()))
            next_frame += 1 / FRAMES_PER_SECOND
            time.sleep(max(0.0, next_frame - time.monotonic()))
    except BrokenPipeError:
        pass
    finally:
        encoder.terminate()
        server.terminate()
    # Reaching this point means that a part of the camera failed; a restart helps.
    return 1


if __name__ == "__main__":
    sys.exit(main())
