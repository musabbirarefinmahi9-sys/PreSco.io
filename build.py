"""Builds docs/index.html from free football-data.co.uk CSVs. Standard library only."""
import csv, io, math, html, pathlib, urllib.request
from datetime import datetime, timedelta, timezone

BASE = "https://www.football-data.co.uk/"
LEAGUES = {"E0":"England Premier League","E1":"England Championship","E2":"England League One",
 "E3":"England League Two","EC":"England National League","SC0":"Scotland Premiership",
 "SC1":"Scotland Championship","SC2":"Scotland League One","SC3":"Scotland League Two",
 "D1":"Germany Bundesliga","D2":"Germany 2. Bundesliga","I1":"Italy Serie A","I2":"Italy Serie B",
 "SP1":"Spain La Liga","SP2":"Spain Segunda","F1":"France Ligue 1","F2":"France Ligue 2",
 "N1":"Netherlands Eredivisie","B1":"Belgium Pro League","P1":"Portugal Liga",
 "T1":"Turkey Super Lig","G1":"Greece Super League"}
BDT = timezone(timedelta(hours=6))

def fetch(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "free-predictor"})
    text = urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig", "replace")
    return list(csv.DictReader(io.StringIO(text)))

def when(r):
    d = r["Date"]; fmt = "%d/%m/%Y" if len(d) == 10 else "%d/%m/%y"
    t = datetime.strptime(d + " " + (r.get("Time") or "12:00"), fmt + " %H:%M")
    return t.replace(tzinfo=timezone.utc)  # site times are UK time; equals UTC in winter

def num(r, k):
    try: return float(r[k])
    except (KeyError, ValueError, TypeError): return None

def seasons(now):
    y = now.year % 100 - (0 if now.month >= 7 else 1)
    return [f"{a:02d}{a+1:02d}" for a in (y-2, y-1, y)]

def games(rows, team, n=10):
    out = []
    for r in reversed(rows):
        if team not in (r["HomeTeam"], r["AwayTeam"]): continue
        a, b = ("H", "A") if r["HomeTeam"] == team else ("A", "H")
        g = {"gf": num(r, f"FT{a}G"), "ga": num(r, f"FT{b}G"), "home": a == "H"}
        g["gf_a"] = g["ga"]
        for k, c in (("sot","ST"), ("cor","C"), ("yel","Y")):
            g[k], g[k+"_a"] = num(r, a+c), num(r, b+c)
        out.append(g)
        if len(out) == n: break
    return out

def avg(gs, key, prior, weight=5):
    """Mean shrunk towards the league mean."""
    v = [g[key] for g in gs if g[key] is not None]
    return (sum(v) + prior*weight) / (len(v) + weight)

def pois(mu, n=26):
    p = [math.exp(-mu)]
    for k in range(1, n): p.append(p[-1]*mu/k)
    return p

def league_mean(rows, key):
    v = [x for r in rows if (x := num(r, key)) is not None]
    return sum(v)/len(v) if v else None

def expected(rows, hg, ag, key, hcol, acol):
    lh, la = league_mean(rows, hcol), league_mean(rows, acol)
    if not lh or not la: return None
    mid = (lh+la)/2
    return (lh * avg(hg,key,mid)/mid * avg(ag,key+"_a",mid)/mid,
            la * avg(ag,key,mid)/mid * avg(hg,key+"_a",mid)/mid)

def analyse(rows, home, away):
    hg, ag = games(rows, home), games(rows, away)
    if min(len(hg), len(ag)) < 5: return None
    lh, la = expected(rows, hg, ag, "gf", "FTHG", "FTAG")
    ph, pa = pois(lh), pois(la)
    cells = {(i,j): ph[i]*pa[j] for i in range(11) for j in range(11)}
    tau = {(0,0): 1+0.05*lh*la, (0,1): 1-0.05*lh, (1,0): 1-0.05*la, (1,1): 1.05}
    for k, v in tau.items(): cells[k] *= max(v, 0)
    s = sum(cells.values())
    prob = lambda f: sum(p for (i,j), p in cells.items() if f(i,j))/s
    res = {"lh": lh, "la": la, "1": prob(lambda i,j: i>j), "X": prob(lambda i,j: i==j),
           "2": prob(lambda i,j: i<j), "over": prob(lambda i,j: i+j>2), "btts": prob(lambda i,j: i>0 and j>0),
           "score": "%d-%d" % max(cells, key=cells.get),
           "cor": expected(rows,hg,ag,"cor","HC","AC"), "yel": expected(rows,hg,ag,"yel","HY","AY"),
           "sot": expected(rows,hg,ag,"sot","HST","AST")}
    if res["sot"]:
        a, b = pois(res["sot"][0]), pois(res["sot"][1])
        res["sot_win"] = (sum(a[i]*b[j] for i in range(26) for j in range(i)),
                          sum(a[i]*b[j] for j in range(26) for i in range(j)))
    res["form"] = ["".join("W" if g["gf"]>g["ga"] else "L" if g["gf"]<g["ga"] else "D" for g in x)
                   for x in (hg, ag)]
    res["goals"] = [(sum(g["gf"] for g in x), sum(g["ga"] for g in x), len(x)) for x in (hg, ag)]
    meet = [r for r in rows if {r["HomeTeam"], r["AwayTeam"]} == {home, away}][-10:]
    h = {"n": len(meet), "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "sh": 0, "sa": 0, "cor": [], "yel": []}
    for r in meet:
        m = games([r], home)[0]
        h["w" if m["gf"]>m["ga"] else "l" if m["gf"]<m["ga"] else "d"] += 1
        h["gf"] += int(m["gf"]); h["ga"] += int(m["ga"])
        if m["sot"] is not None and m["sot_a"] is not None:
            h["sh"] += m["sot"] > m["sot_a"]; h["sa"] += m["sot"] < m["sot_a"]
        for k in ("cor","yel"):
            if m[k] is not None and m[k+"_a"] is not None: h[k].append(m[k]+m[k+"_a"])
    res["h2h"] = h
    return res

def card(f, r):
    e = html.escape; home, away = f["HomeTeam"], f["AwayTeam"]
    pc = lambda x: f"{round(x*100)}%"
    pair = lambda v: f"{v[0]:.1f} – {v[1]:.1f} (মোট {sum(v):.1f})" if v else "ডেটা নেই"
    mean = lambda v: f"{sum(v)/len(v):.1f}" if v else "ডেটা নেই"
    h = r["h2h"]; t = when(f).astimezone(BDT)
    best = max(("1","X","2"), key=r.get)
    pick = {"1": e(home)+" জিতবে", "X": "ড্র", "2": e(away)+" জিতবে"}[best]
    sw = r.get("sot_win")
    rows = [("সম্ভাব্য স্কোর", r["score"]), ("গোল 2.5 এর বেশি", pc(r["over"])),
            ("দুই দলই গোল করবে", pc(r["btts"])), ("কর্নার", pair(r["cor"])),
            ("হলুদ কার্ড", pair(r["yel"])), ("শট অন টার্গেট", pair(r["sot"]))]
    if sw: rows.append(("শটে বেশি এগিয়ে থাকবে", f"{e(home if sw[0]>sw[1] else away)} ({pc(max(sw))})"))
    for name, form, g in zip((home, away), r["form"], r["goals"]):
        rows.append((f"{e(name)} ফর্ম (নতুন আগে)", f"{form}, গোল {g[0]:.0f}-{g[1]:.0f}"))
    if h["n"]:
        rows += [(f"H2H শেষ {h['n']} ম্যাচ", f"{e(home)} {h['w']}, ড্র {h['d']}, {e(away)} {h['l']}; গোল {h['gf']}-{h['ga']}"),
                 ("H2H গড় কর্নার / কার্ড", f"{mean(h['cor'])} / {mean(h['yel'])}"),
                 ("H2H শটে জয়", f"{h['sh']} – {h['sa']}")]
    body = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows)
    return f"""<article data-l="{f['Div']}"><p class=meta>{LEAGUES[f['Div']]}, {t:%d %b %I:%M %p}</p>
<h2>{e(home)} <small>বনাম</small> {e(away)}</h2>
<div class=bar><i style="flex:{r['1']}"></i><i style="flex:{r['X']}"></i><i style="flex:{r['2']}"></i></div>
<p class=odds><span>{pc(r['1'])}</span><span>ড্র {pc(r['X'])}</span><span>{pc(r['2'])}</span></p>
<p><b>{pick}</b> ({pc(r[best])})</p><details><summary>পুরো বিশ্লেষণ</summary><dl>{body}</dl></details></article>"""

def page(cards, used, now):
    opts = "".join(f'<option value="{k}">{LEAGUES[k]}</option>' for k in LEAGUES if k in used)
    return f"""<!doctype html><html lang=bn><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>আজকের ম্যাচ প্রেডিকশন</title>
<link href="https://fonts.googleapis.com/css2?family=Anek+Bangla:wght@400;600;800&display=swap" rel=stylesheet>
<style>
:root{{color-scheme:light dark;--bg:#eef3ef;--card:#fff;--ink:#10291d;--mute:#557062;--h:#0b7a45;--d:#aab8b0;--a:#e8a500}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0d1f17;--card:#163025;--ink:#eaf5ee;--mute:#9dbbab;--h:#35c47c;--d:#5d7468;--a:#ffc02e}}}}
body{{margin:0 auto;max-width:620px;padding:16px;background:var(--bg);color:var(--ink);font:16px/1.5 'Anek Bangla',sans-serif}}
h1{{font-size:2rem;font-weight:800;margin:8px 0}}h2{{font-size:1.25rem;margin:2px 0 10px}}small,.meta,dt,footer{{color:var(--mute)}}
select{{width:100%;padding:10px;font:inherit}}article{{background:var(--card);padding:14px;margin:12px 0;border-radius:6px}}
.meta{{margin:0;font-size:.85rem}}.bar{{display:flex;gap:3px;height:12px}}.bar i{{background:var(--h)}}.bar i+i{{background:var(--d)}}.bar i+i+i{{background:var(--a)}}
.odds{{display:flex;justify-content:space-between;margin:4px 0;font-weight:600}}dt{{font-size:.85rem;margin-top:8px}}dd{{margin:0}}summary{{cursor:pointer}}
</style>
<h1>ম্যাচ প্রেডিকশন</h1><p>আপডেট: {now.astimezone(BDT):%d %b %Y, %I:%M %p} (বাংলাদেশ সময়)</p>
<select aria-label="লিগ বাছুন" onchange="for(const a of document.querySelectorAll('article'))a.hidden=this.value&&a.dataset.l!==this.value"><option value="">সব লিগ</option>{opts}</select>
{"".join(cards) or "<p>এই মুহূর্তে নতুন কোনো ম্যাচ পাওয়া যায়নি। পরের আপডেটে আবার দেখুন।</p>"}
<footer><p>পরিসংখ্যান থেকে হিসাব করা অনুমান, নিশ্চিত ফল নয়, বেটিং পরামর্শও নয়। ইনজুরি ও লাইনআপ ধরা হয়নি। ডেটা: football-data.co.uk</p></footer></html>"""

def main():
    now = datetime.now(timezone.utc)
    fixtures = [f for f in fetch("fixtures.csv") if f.get("Div") in LEAGUES and f.get("HomeTeam")
                and now < when(f) < now + timedelta(days=4)]
    cache, cards, used = {}, [], set()
    for f in sorted(fixtures, key=when):
        d = f["Div"]
        if d not in cache:
            rows = []
            for s in seasons(now):
                try: rows += [r for r in fetch(f"mmz4281/{s}/{d}.csv") if r.get("HomeTeam") and num(r,"FTHG") is not None]
                except OSError as err: print("skip", d, s, err)
            cache[d] = sorted(rows, key=when)
        r = analyse(cache[d], f["HomeTeam"], f["AwayTeam"])
        if r: cards.append(card(f, r)); used.add(d)
    out = pathlib.Path("docs"); out.mkdir(exist_ok=True)
    (out/"index.html").write_text(page(cards, used, now), encoding="utf-8")
    print(len(cards), "matches")

if __name__ == "__main__":
    main()
