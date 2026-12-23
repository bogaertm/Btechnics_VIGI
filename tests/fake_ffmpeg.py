#!/usr/bin/env python3
"""Nagebootste ffmpeg voor de tests van clips.py: schrijft een bestand en meldt time= zoals ffmpeg."""
import os
import sys
import time

args = sys.argv[1:]
out = args[-1]
if "concat" in args:
    lst = args[args.index("-i") + 1]
    folder = os.path.dirname(lst)
    with open(out, "wb") as o:
        for line in open(lst):
            o.write(open(os.path.join(folder, line.strip()[6:-1]), "rb").read())
    sys.exit(0)
busy = os.environ.get("FAKE_BUSY_FILE")
if busy and os.path.exists(busy):   # eerste poging: recorder bezet
    try:
        os.remove(busy)
    except FileNotFoundError:   # twee delen tegelijk: ook het tweede was bezet
        pass
    sys.stderr.write("Server returned 4XX Client Error, but not one of 40{0,1,3,4}\n")
    sys.exit(1)
kapot = os.environ.get("FAKE_NO_PARAMS_FILE")
if kapot and os.path.exists(kapot):   # stroom begint zonder beeldinstellingen, zo vaak als het bestand zegt
    n = int(open(kapot).read())
    if n > 1:
        open(kapot, "w").write(str(n - 1))
    else:
        os.remove(kapot)
    sys.stderr.write("[mp4 @ 0x1] dimensions not set\nCould not write header (incorrect codec parameters ?): Invalid argument\n"
                     "Stream #0:0: Video: hevc, none, 90k tbr, 90k tbn\n")
    sys.exit(1)
if "-frames:v" in args:   # losse foto voor het overzicht van een dossier
    from PIL import Image
    Image.new("RGB", (640, 360), (90, 60, 80)).save(out, "JPEG")
    sys.exit(0)
if "image2" in args:   # foto's voor een dossier: om de 6 s een echte jpg
    from PIL import Image
    traag = os.environ.get("FAKE_SLOW")
    if traag:
        time.sleep(float(traag))
    dur = int(args[args.index("-t") + 1])
    kort = os.environ.get("FAKE_CUT_FILE")
    if kort and os.path.exists(kort):   # stroom breekt halverwege af, ffmpeg eindigt zonder foutcode; "altijd" = blijft zo
        dur //= 2
        if open(kort).read() != "altijd":
            os.remove(kort)
    vf = args[args.index("-vf") + 1]
    if "fps=5" in vf:   # vloeiend fragment
        for t in range(0, dur * 1000, 200):
            Image.new("RGB", (640, 360), (t // 100, 60, 80)).save(out.replace("%d", str(t)), "JPEG")
        sys.exit(0)
    for t in range(0, dur, 2 if ",1.8)" in vf else 6):
        Image.new("RGB", (640, 360), (40, 60, 80)).save(out.replace("%d", str(t * 1000 + 40)), "JPEG")
    sys.stderr.write("frame= 1 time=00:00:01.00\n")
    sys.exit(0)
dur = float(args[args.index("-t") + 1])
sys.stderr.write("Stream #0:0: Video: hevc (Main), yuv420p, 3288x1850\n")
sys.stderr.flush()
for t in range(1, int(dur) + 1):
    sys.stderr.write(f"frame=  1 time=00:00:{t:02d}.00 bitrate= speed=1x\n")
sys.stderr.flush()
with open(out, "wb") as f:
    f.write(b"x" * int(dur))
