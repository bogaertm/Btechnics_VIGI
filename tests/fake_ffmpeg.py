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
if "segment" in args:   # deel van een dossier: stukjes video van 2 s met hun naam op stdout, en een foto per stukje
    from PIL import Image
    time.sleep(float(os.environ.get("FAKE_SLOW") or 0))
    tempo = float(os.environ.get("FAKE_TEMPO") or 0)
    dur = int(args[args.index("-t") + 1])
    kort = os.environ.get("FAKE_CUT_FILE")
    if kort and os.path.exists(kort):   # stroom breekt halverwege af, ffmpeg eindigt zonder foutcode; "altijd" = blijft zo
        if open(kort).read() != "altijd":
            os.remove(kort)
            dur //= 2
        else:
            dur = 60 if dur > 60 else 0
    stuk = args[args.index("csv") + 1]
    kop = args[args.index("-i") + 1].encode()   # de tests zien zo van waar het stukje komt
    for i, t in enumerate(range(0, dur, 2)):
        time.sleep(tempo)
        naam = stuk.replace("%06d", f"{i:06d}")
        with open(naam, "wb") as f:
            f.write(b"ftyp hev1 " + kop + b" %d" % t)
        Image.new("RGB", (640, 360), (40, 60, 80)).save(out.replace("%d", str(t * 1000)), "JPEG")
        # de tijden van ffmpeg beginnen niet op nul
        print(f"{os.path.basename(naam)},{t + 1.4:.6f},{min(t + 2, dur) + 1.4:.6f}", flush=True)
    sys.exit(0)
dur = float(args[args.index("-t") + 1])
sys.stderr.write("Stream #0:0: Video: hevc (Main), yuv420p, 3288x1850\n")
sys.stderr.flush()
for t in range(1, int(dur) + 1):
    sys.stderr.write(f"frame=  1 time=00:00:{t:02d}.00 bitrate= speed=1x\n")
sys.stderr.flush()
with open(out, "wb") as f:
    f.write(b"x" * int(dur))
