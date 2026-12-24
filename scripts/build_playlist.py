#!/usr/bin/env python3
"""Baut mama.m3u aus channels.json.

Pro Sender werden Kandidaten gesammelt, in dieser Reihenfolge:
  1. aktuelle Adressen aus TDTChannels (TELEVISION.md, offizielle Senderquellen)
  2. Adressen aus iptv-org (streams/es.m3u, streams/pt.m3u), nicht geo-gesperrte zuerst
  3. die zuletzt funktionierende Adresse aus der bisherigen mama.m3u
  4. die festen Ersatzadressen aus channels.json
Der erste Kandidat, der eine gueltige HLS-Playlist liefert, gewinnt.
Liefert keiner eine Antwort (z. B. weil der GitHub-Server in den USA steht und
der Sender nur in Europa sendet), bleibt die bisherige Adresse stehen:
ein Sender verschwindet nie aus Mamas Liste.

Aufruf: build_playlist.py --tdt TELEVISION.md --iptv es.m3u pt.m3u [--no-check]
"""
import argparse, json, re, sys, urllib.request, concurrent.futures as cf
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA_DEFAULT = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"


def parse_tdt(path):
    """Name -> Liste von m3u8-Adressen, ohne Kanaele mit Info GEO."""
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.startswith("| ") or line.startswith("| Canal | M3U8") or line.startswith("| -"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if len(cells) < 6:
            continue
        name, m3u, info = cells[0], cells[1], cells[5]
        urls = re.findall(r"\[m3u8[^\]]*\]\((https?://[^)\s]+)\)", m3u)
        if urls and name not in out:
            out[name] = {"urls": urls, "geo": "GEO" in info.split(",")}
    return out


def parse_m3u(path):
    """tvg-id (ohne @...) -> Liste von (url, user_agent, geo_blocked)."""
    out, ua, meta = {}, None, None
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line.startswith("#EXTINF"):
            m = re.search(r'tvg-id="([^"]*)"', line)
            meta = ((m.group(1).split("@")[0] if m else ""), "[Geo-blocked]" in line)
            ua = None
        elif line.startswith("#EXTVLCOPT:http-user-agent="):
            ua = line.split("=", 1)[1]
        elif line and not line.startswith("#") and meta:
            out.setdefault(meta[0], []).append((line, ua, meta[1]))
            meta, ua = None, None
    return out


def previous(path):
    """Sendername -> (url, ua) aus der bisherigen mama.m3u (nach Name, damit Umnummerieren nichts vertauscht)."""
    res, nr, ua = {}, None, None
    if not Path(path).exists():
        return res
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("#EXTINF"):
            nr, ua = line.rsplit(",", 1)[-1].strip(), None
        elif line.startswith("#EXTVLCOPT:http-user-agent="):
            ua = line.split("=", 1)[1]
        elif line and not line.startswith("#") and nr is not None:
            res[nr] = (line, ua)
            nr = None
    return res


def works(url, ua, referrer=None, timeout=12):
    try:
        headers = {"User-Agent": ua or UA_DEFAULT}
        if referrer:
            headers["Referer"] = referrer
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            head = r.read(2048)
            return r.status == 200 and b"#EXTM3U" in head
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tdt", required=True)
    ap.add_argument("--iptv", nargs="+", default=[])
    ap.add_argument("--out", default=str(ROOT / "mama.m3u"))
    ap.add_argument("--status", default=str(ROOT / "STATUS.md"))
    ap.add_argument("--no-check", action="store_true", help="Streams nicht abfragen (Test ohne Internet)")
    a = ap.parse_args()

    spec = json.loads((ROOT / "channels.json").read_text(encoding="utf-8"))
    tdt = parse_tdt(a.tdt)
    iptv = {}
    for p in a.iptv:
        for k, v in parse_m3u(p).items():
            iptv.setdefault(k, []).extend(v)
    prev = previous(a.out)

    def candidates(ch):
        c = []
        t = tdt.get(ch.get("tdt", ""))
        if t and not t["geo"]:
            c += [(u, None, "TDTChannels") for u in t["urls"]]
        for url, ua, geo in sorted(iptv.get(ch.get("iptv", ""), []), key=lambda x: x[2]):
            c.append((url, ua, "iptv-org" + (" (geo)" if geo else "")))
        if t and t["geo"]:
            c += [(u, None, "TDTChannels (geo)") for u in t["urls"]]
        if ch["name"] in prev:
            c.append((prev[ch["name"]][0], prev[ch["name"]][1], "letzte Liste"))
        c += [(u, None, "Ersatz") for u in ch.get("fallback", [])]
        # "nur": nur Adressen des Senders selbst zulassen, keine fremden Server
        if ch.get("nur"):
            c = [x for x in c if ch["nur"] in x[0]]
        seen, uniq = set(), []
        for item in c:
            if item[0] not in seen:
                seen.add(item[0]); uniq.append(item)
        return uniq

    def choose(ch):
        cands = candidates(ch)
        if not cands:
            return ch, None, "keine Adresse gefunden"
        if a.no_check:
            return ch, cands[0], "ungeprueft"
        for cand in cands:
            if works(cand[0], cand[1], ch.get("referrer")):
                return ch, cand, "ok"
        keep = next((c for c in cands if c[2] == "letzte Liste"), cands[0])
        return ch, keep, "keine Antwort vom Server (behalten)"

    with cf.ThreadPoolExecutor(8) as ex:
        results = sorted(ex.map(choose, spec["channels"]), key=lambda r: r[0]["nr"])

    lines = [f'#EXTM3U x-tvg-url="{spec["epg"]}"']
    status = ["# Status von Mamas Senderliste", "", "| Nr | Sender | Ergebnis | Quelle |", "| - | - | - | - |"]
    for ch, cand, state in results:
        status.append(f'| {ch["nr"]} | {ch["name"]} | {state} | {cand[2] if cand else "-"} |')
        if not cand:
            continue
        epg = f' tvg-id="{ch["epg"]}"' if ch.get("epg") else ""
        lines.append(f'#EXTINF:-1{epg} tvg-chno="{ch["nr"]}" group-title="{ch["group"]}",{ch["name"]}')
        if cand[1]:
            lines.append(f"#EXTVLCOPT:http-user-agent={cand[1]}")
        if ch.get("referrer"):
            lines.append(f"#EXTVLCOPT:http-referrer={ch['referrer']}")
        lines.append(cand[0])
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    Path(a.status).write_text("\n".join(status) + "\n", encoding="utf-8")
    bad = [r for r in results if r[2] not in ("ok", "ungeprueft")]
    print(f"{len(results)} Sender, {len(results) - len(bad)} ok, {len(bad)} ohne Antwort")
    return 0


if __name__ == "__main__":
    sys.exit(main())
