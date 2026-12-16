import time

import numpy as np


def wait(app, cond, timeout=10):
    """Run the Qt event loop until `cond()` is true."""
    t0 = time.time()
    while not cond() and time.time() - t0 < timeout:
        app.processEvents()
        time.sleep(0.01)
    assert cond(), "timed out"


def make_video(path):
    import av

    c = av.open(str(path), "w")
    v = c.add_stream("mpeg4", rate=24)
    v.width, v.height, v.pix_fmt = 160, 120, "yuv420p"
    a = c.add_stream("aac", rate=44100)
    a.layout = "stereo"
    for i in range(48):
        f = av.VideoFrame.from_ndarray(
            np.full((120, 160, 3), i * 4 % 255, np.uint8), format="rgb24"
        )
        for p in v.encode(f.reformat(format="yuv420p")):
            c.mux(p)
    sig = (np.sin(np.arange(44100 * 2) / 20) * 9000).astype(np.int16)
    for k in range(0, 44100 * 2, 1024):
        ch = np.ascontiguousarray(np.vstack([sig[k : k + 1024]] * 2).T.reshape(1, -1))
        fr = av.AudioFrame.from_ndarray(ch, format="s16", layout="stereo")
        fr.sample_rate = 44100
        fr.pts = k
        for p in a.encode(fr):
            c.mux(p)
    for p in v.encode(None):
        c.mux(p)
    for p in a.encode(None):
        c.mux(p)
    c.close()
