"""Nagebootste RTSP-kant van de recorder: leest starttime als klok met `offset` seconden verschil met UTC."""
import asyncio
import re
import time
from datetime import datetime, timezone


class FakeRtsp:
    def __init__(self, offset, spans, now=time.time):
        self.offset, self.spans, self.now = offset, spans, now      # spans: opgenomen stukken in echte tijd
        self.bezet = False
        self.asked = []

    async def start(self):
        self.srv = await asyncio.start_server(self._client, "127.0.0.1", 0)
        self.port = self.srv.sockets[0].getsockname()[1]
        return self

    async def _client(self, r, w):
        url = ""
        try:
            while line := (await r.readline()).decode():
                m, uri, _ = line.split()
                cseq = ""
                while h := (await r.readline()).decode().strip():
                    if h.lower().startswith("cseq"):
                        cseq = h
                st, extra, body = 200, "", ""
                if m == "DESCRIBE":
                    url = uri
                    body = "v=0\r\nm=video 0 RTP/AVP 96\r\na=rtpmap:96 H265/90000\r\na=control:track1\r\n"
                elif m == "SETUP":
                    st, extra = (453 if self.bezet else 200), "Session: abc;timeout=60\r\n"
                elif m == "PLAY":
                    a, b = (datetime.strptime(x, "%Y%m%dt%H%M%Sz").replace(tzinfo=timezone.utc).timestamp() - self.offset
                            for x in re.search(r"starttime=(\w+)&endtime=(\w+)", url).groups())
                    self.asked.append(a)
                    st = 200 if any(a < e and b > s for s, e in self.spans) else 454
                w.write(f"RTSP/1.0 {st} X\r\n{cseq}\r\n{extra}Content-Length: {len(body)}\r\n\r\n{body}".encode())
                if m == "PLAY" and st == 200:
                    w.write(b"$\x00\x00\x04abcd" * 3)
                await w.drain()
        except (ConnectionError, ValueError):
            pass
        finally:
            w.close()
