"""
Prova senza rete: titoli finti per le regole, poi giri simulati con feed finti.
Si lancia dalla cartella dell'app con:  python prove/prova_giro.py
Esce con 0 se tutto torna, con 1 e l'elenco degli errori se qualcosa non torna.
"""
import email.message
import io
import json
import os
import sys
import urllib.error
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import controlla as c  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
for variabile in ("YOUTUBE_API_KEY", "GH_TOKEN", "GITHUB_EVENT_NAME", "GITHUB_REPOSITORY", "OGNI_MINUTI"):
    os.environ.pop(variabile, None)  # la prova non usa chiavi vere, neanche per sbaglio
FONTI = json.loads((c.QUI / "fonti.json").read_text(encoding="utf-8"))
REGOLE = c.prepara_regole(FONTI["regole"])
FILM = FONTI["film"]
SCARICA_VERA = c.scarica
ADESSO_VERO = c.adesso
UTC = timezone.utc
errori = []


def controlla_che(condizione, descrizione):
    print(("ok    " if condizione else "SBAGLIA ") + descrizione)
    if not condizione:
        errori.append(descrizione)


def voce(titolo, giorno="2026-12-10T10:00:00+01:00"):
    return {"titolo": titolo, "link": "https://esempio.it/notizia", "guid": titolo,
            "data": datetime.fromisoformat(giorno), "testata": "Esempio", "descrizione": ""}


FEED = {"nome": "prova", "etichetta": "Prova", "tipo": "rss", "url": "https://esempio.it/feed"}
ORA = datetime(2026, 12, 10, 21, 0, tzinfo=c.FUSO)
PAGINA = "https://esempio.github.io/film/"

casi = [
    ("Magari un'altra volta: anteprime e saluti in sala con il cast", ["anteprima"], True),
    ("Aldo, Giovanni e Giacomo incontrano il pubblico per Magari un'altra volta", ["anteprima"], True),
    ("Magari un'altra volta, ecco in anteprima il trailer del film", ["trailer"], False),
    ("Magari un'altra volta: aperte le prevendite dei biglietti", ["biglietti"], True),
    ("Il film Magari un'altra volta slitta: al cinema dal 5 febbraio", ["data"], True),
    ("Magari un'altra volta, il film del trio al cinema dal 28 gennaio", ["conferma"], False),
    ("Aldo, Giovanni e Giacomo sul set del nuovo film a Marsala", ["notizia"], False),
]
for titolo, attese, urgente in casi:
    n = c.notizia_da_voce(voce(titolo), FEED, REGOLE, FILM, ORA)
    controlla_che(n is not None and n["etichette"] == attese and n["urgente"] == urgente,
                  f"«{titolo}» → {attese}, urgente {urgente}"
                  + ("" if n is None else f" (trovato {n['etichette']}, urgente {n['urgente']})"))

scartate = [
    "Db-Line e Aldo, Giovanni e Giacomo: con MYAGG il Garpez esiste davvero. La video anteprima",
    "Stasera in tv il film Tre uomini e una gamba con Aldo, Giovanni e Giacomo",
    "Lo faremo magari un'altra volta, ha detto il ministro",
    "Aldo, Giovanni e Giacomo colpiscono ancora: stavolta col trailer di Avengers Doomsday",
]
for titolo in scartate:
    controlla_che(c.notizia_da_voce(voce(titolo), FEED, REGOLE, FILM, ORA) is None, f"scartata: «{titolo}»")

# il 9 dicembre 2026 la ricerca di Bing sulle anteprime ha messo fra le urgenti un video de La Stampa su una gag
# del trio in GTA 6, con una parola del film nella descrizione: senza il titolo del film la scartano «gta» e
# «videogioc». La seconda voce e le descrizioni sono di prova: quella di Bing del 9 dicembre non c'è più.
for titolo, descrizione in [
    ('Aldo, Giovanni e Giacomo: "Tre uomini e una gamba" diventa GTA 6, la gag è tutta da ridere',
     "Un'anteprima della gag che gira sui social"),
    ("Aldo, Giovanni e Giacomo nel videogioco: un'anteprima della scena di Tre uomini e una gamba", ""),
]:
    controlla_che(c.notizia_da_voce(dict(voce(titolo), descrizione=descrizione), FEED, REGOLE, FILM, ORA) is None,
                  f"scartata: «{titolo}»")

scheda = dict(voce("Trailer Magari un'altra volta"), testata="MYmovies")
controlla_che(c.notizia_da_voce(scheda, FEED, REGOLE, FILM, ORA) is None,
              "scartata la pagina fissa «Trailer» di MYmovies, che il trailer non ce l'ha")
tonda = c.notizia_da_voce(voce("Magari un'altra volta, il film del trio al cinema dal 28 gennaio",
                               "2026-07-02T00:00:00+02:00"), FEED, REGOLE, FILM, ORA)
precisa = c.notizia_da_voce(voce("Magari un'altra volta, il film del trio al cinema dal 28 gennaio",
                                 "2026-12-10T11:33:00+01:00"), FEED, REGOLE, FILM, ORA)
messaggio = c.pacchetto_notizia(tonda, "")["message"]
controlla_che(tonda["solo_giorno"] and not precisa["solo_giorno"],
              "la mezzanotte esatta vale solo come giorno, le 11:33 come ora vera")
controlla_che("2 lug 2026" in messaggio and "00:00" not in messaggio,
              f"la notifica scrive il giorno senza l'ora finta ({messaggio.splitlines()[-1]})")
vero = dict(voce("Magari un'altra volta, ecco il trailer ufficiale"), testata="MYmovies")
n = c.notizia_da_voce(vero, FEED, REGOLE, FILM, ORA)
controlla_che(n is not None and n["etichette"] == ["trailer"], "tenuta una notizia vera di MYmovies sul trailer")

# ----- date e collegamenti dei feed dei giornali (dal 9 dicembre 2026)
controlla_che(c.data_da_testo("mar, 08 dic 2026 22:16:48 GMT") == datetime(2026, 12, 8, 22, 16, 48, tzinfo=UTC),
              "la data in italiano di Sky TG24 («mar, 08 dic 2026 22:16:48 GMT») si legge")
controlla_che(c.data_da_testo("gio, 07 mag 2026 10:00:00 +0200") == datetime(2026, 5, 7, 8, 0, tzinfo=UTC),
              "anche maggio («mag») e un fuso «+0200»")
controlla_che(c.data_da_testo("Tue, 08 Dec 2026 22:16:48 GMT") == datetime(2026, 12, 8, 22, 16, 48, tzinfo=UTC)
              and c.data_da_testo("2026-12-05T15:00:07Z") == datetime(2026, 12, 5, 15, 0, 7, tzinfo=UTC),
              "le date in inglese e quelle ISO si leggono come prima")
controlla_che(c.data_da_testo("domani sera") is None and c.data_da_testo("mar, 08 xyz 2026 10:00:00 GMT") is None,
              "una data che non è una data resta senza data")
sky = c.leggi_feed(("<rss><channel><item><title><![CDATA[Addio Frank Miller]]></title>"
                    "<pubDate>mar, 08 dic 2026 21:49:01 GMT</pubDate>"
                    "<guid>https://tg24.sky.it/spettacolo/video/2026/12/08/addio-1146157</guid></item>"
                    "<item><title>Senza collegamento</title><guid isPermaLink=\"false\">abc-123</guid></item>"
                    "</channel></rss>").encode("utf-8"))
controlla_che(sky[0]["link"] == "https://tg24.sky.it/spettacolo/video/2026/12/08/addio-1146157"
              and sky[0]["data"] is not None and sky[1]["link"] == "" and sky[1]["guid"] == "abc-123",
              "senza <link> l'indirizzo dell'articolo si prende dal <guid>, solo se è un indirizzo web")

# ----- robots.txt, come nella RFC 9309
ROBOTS = """﻿# prova
User-agent: *
Disallow: /rss/search
Allow: /rss/search/ok
Disallow: /*.pdf$
Disallow:

User-agent: controllo-notizie-film
User-agent: altro
Disallow: /segreto # commento
"""
nostre = c.regole_robots(ROBOTS)
generali = c.regole_robots(ROBOTS, nome="un-altro-programma")
controlla_che(not c.permesso_da_regole("https://x.it/segreto/a", nostre)
              and c.permesso_da_regole("https://x.it/rss/search?q=film", nostre),
              "il gruppo che nomina il programma vale al posto di quello con l'asterisco")
controlla_che(not c.permesso_da_regole("https://x.it/rss/search?q=film", generali)
              and c.permesso_da_regole("https://x.it/rss/search/ok?q=1", generali),
              "vince la regola più lunga: Disallow /rss/search, Allow /rss/search/ok")
controlla_che(not c.permesso_da_regole("https://x.it/doc.pdf", generali)
              and c.permesso_da_regole("https://x.it/doc.pdf?pagina=2", generali),
              "«*» vale qualunque cosa e «$» chiude il percorso")
controlla_che(c.permesso_da_regole("https://x.it/a", [(False, "/a"), (True, "/a")])
              and c.permesso_da_regole("https://x.it/robots.txt", [(False, "/")])
              and c.permesso_da_regole("https://x.it/qualsiasi", []),
              "a parità di lunghezza vince Allow; /robots.txt sempre permesso; senza regole tutto permesso")
GOOGLE = "User-agent: *\nDisallow: /rss/search\nAllow: /rss/\n"
controlla_che(not c.permesso_da_regole(
    c.indirizzo_feed({"tipo": "google", "q": "\"Magari un'altra volta\""}), c.regole_robots(GOOGLE)),
    "una ricerca di Google News con un robots.txt che vieta /rss/search non si legge")

chiesti = []


def robots_finto(testi):
    """testi: sito → (codice, testo); un sito che manca non si raggiunge."""
    def scarica(url, **k):
        chiesti.append(url)
        parti = urllib.parse.urlsplit(url)
        valore = testi.get(f"{parti.scheme}://{parti.netloc}")
        if valore is None:
            raise c.ErroreFonte("rete: giù")
        return valore[0], valore[1].encode("utf-8"), "utf-8"
    return scarica


c.scarica = robots_finto({"https://a.it": (200, "User-agent: *\nDisallow: /vietato"), "https://b.it": (404, "")})
stato_r, giro_r = {}, {}
p1 = c.controlla_robots("https://a.it/vietato/feed", stato_r, ORA, giro_r)
p2 = c.controlla_robots("https://a.it/permesso/feed", stato_r, ORA, giro_r)
p3 = c.controlla_robots("https://b.it/feed", stato_r, ORA, giro_r)
controlla_che(p1[0] is False and "vieta" in p1[1] and p2 == (True, "") and p3 == (True, ""),
              "un indirizzo vietato non si legge, uno permesso sì, un robots.txt che risponde 404 non vieta niente")
controlla_che(len(chiesti) == 2, f"un robots.txt per sito in un giro (chiesti {len(chiesti)})")
chiesti.clear()
c.controlla_robots("https://a.it/vietato/feed", stato_r, ORA + timedelta(hours=23), {})
controlla_che(not chiesti, "entro 24 ore il robots.txt non si richiede")
c.scarica = robots_finto({})  # dopo 25 ore il sito non risponde: vale il giudizio di prima
vecchio = c.controlla_robots("https://a.it/vietato/feed", stato_r, ORA + timedelta(hours=25), {})
mai_visto = c.controlla_robots("https://c.it/feed", stato_r, ORA + timedelta(hours=25), {})
controlla_che(vecchio[0] is False and mai_visto[0] is False and "non risponde" in mai_visto[1],
              "robots.txt irraggiungibile: vale il giudizio di prima; senza giudizio la fonte aspetta")

# ----- due giri simulati: il primo fa da partenza, il secondo trova tre notizie nuove alle 21
RSS = """<?xml version="1.0"?><rss version="2.0"><channel>{}</channel></rss>"""
ITEM = "<item><title>{t} - Esempio</title><link>https://esempio.it/{i}</link><guid>{i}</guid>" \
       "<pubDate>{d}</pubDate><source url=\"https://esempio.it\">Esempio</source></item>"
OGGI_RSS = "Thu, 10 Dec 2026 09:00:00 GMT"
voci_feed = [("Aldo, Giovanni e Giacomo, prime foto dal set di Magari un'altra volta", "a1", OGGI_RSS)]


def scarica_finto(url, **_):
    if url.endswith("/robots.txt"):
        return 404, b"", None  # nessun robots.txt: niente divieti
    if url == FEED["url"]:
        corpo = RSS.format("".join(ITEM.format(t=t, i=i, d=d) for t, i, d in voci_feed))
        return 200, corpo.encode("utf-8"), "utf-8"
    return 404, b"", None


mandate = []
c.scarica = scarica_finto
c.manda_notifica = lambda pacchetto, a_schermo: mandate.append(pacchetto) or True
c.adesso = lambda: ORA
fonti_prova = dict(FONTI, feed=[FEED], pagine=[])
stato = {}
c.giro(fonti_prova, stato, a_schermo=True, pagina_url=PAGINA)
controlla_che(stato.get("avviato") and not mandate, "primo giro: partenza senza notifiche")

voci_feed += [
    ("Magari un'altra volta: anteprime e saluti in sala con il cast", "a2", OGGI_RSS),
    ("Magari un'altra volta, il nuovo poster", "a3", OGGI_RSS),
    ("Aldo, Giovanni e Giacomo raccontano il nuovo film", "a4", OGGI_RSS),
    # un articolo di luglio che una ricerca ripesca solo a dicembre: sulla pagina sì, notifica no
    ("Magari un'altra volta, le riprese del film sulla spiaggia di Marsala", "a5", "Mon, 06 Jul 2026 09:00:00 GMT"),
]
c.adesso = lambda: ORA + timedelta(minutes=31)
pagina, _ = c.giro(fonti_prova, stato, a_schermo=True, pagina_url=PAGINA)
vecchia = [n for n in pagina["notizie"] if "Marsala" in n["titolo"]]
controlla_che(len(vecchia) == 1 and not vecchia[0]["nuova"],
              "l'articolo di luglio ripescato va sulla pagina, senza il segno «nuova»")
titoli = [p["title"] for p in mandate]
controlla_che(len(mandate) == 2, f"secondo giro: 2 notifiche (trovate {len(mandate)}: {titoli})")
controlla_che(any(t.startswith("Anteprima") for t in titoli)
              and any(t.startswith("Riepilogo del giorno: 2 notizie") for t in titoli),
              "una notifica subito per l'anteprima e un riepilogo con le altre due")
controlla_che(mandate and mandate[0].get("priority") == 5, "l'anteprima ha la priorità massima")
controlla_che(c.PRIORITA["biglietti"] == 5, "la prevendita dei biglietti ha la priorità massima, come chiesto il 29 novembre")
controlla_che(all(len(json.dumps(p, ensure_ascii=False).encode()) < 4096 for p in mandate),
              "ogni notifica sta sotto i 4.096 byte di ntfy")
mandate.clear()
c.adesso = lambda: ORA + timedelta(minutes=62)
c.giro(fonti_prova, stato, a_schermo=True, pagina_url=PAGINA)
controlla_che(not mandate, "terzo giro uguale: nessuna notifica ripetuta")

# il 27 novembre 2026 alle 12:53 Medusa ha dato ai computer di GitHub una pagina diversa dalla scheda:
# una risposta 200 senza il titolo del film non deve diventare «È online»
scheda_medusa = next(p for p in FONTI["pagine"] if p["tipo"] == "esiste")
diversa = ("<html><body><p>" + "Medusa Film, i nostri film al cinema. " * 20 + "</p></body></html>").encode("utf-8")
ricordo = {"letta": True, "esiste": False}
try:
    nuove, _ = c.guarda_pagina(scheda_medusa, 200, diversa, "utf-8", ricordo, REGOLE, FILM, ORA)
except c.ErroreFonte:
    nuove = []
controlla_che(not nuove and ricordo["esiste"] is False,
              "una risposta 200 senza il titolo del film non fa scrivere «È online» la scheda di Medusa")
vera = ("<html><body><h1>Magari un’altra volta</h1><p>" + "Un film di Aldo, Giovanni e Giacomo. " * 20
        + "</p></body></html>").encode("utf-8")
nuove, _ = c.guarda_pagina(scheda_medusa, 200, vera, "utf-8", ricordo, REGOLE, FILM, ORA)
controlla_che(len(nuove) == 1 and ricordo["esiste"] is True,
              "la scheda vera, con il titolo del film, fa scrivere «È online»")
nuove, _ = c.guarda_pagina(scheda_medusa, 404, b"", "utf-8", {"letta": True, "esiste": False}, REGOLE, FILM, ORA)
controlla_che(not nuove, "la scheda che risponde 404 resta «non ancora online»")

# ----- dal 2 dicembre 2026 il giro parte ogni 5 minuti dal Worker di Cloudflare (la E)
# una fonte con «ogni_minuti» si legge al massimo con quel passo, anche con i giri ogni 5
FEED_LENTO = dict(FEED, nome="prova lenta", ogni_minuti=30)
fonti_lente = dict(FONTI, feed=[FEED_LENTO], pagine=[])
letture_feed = []


def scarica_contata(url, **k):
    if url == FEED["url"]:
        letture_feed.append(url)
    return scarica_finto(url, **k)


c.scarica = scarica_contata
stato_passo = {}
for minuti in (0, 5, 10, 29, 30, 35, 61):
    c.adesso = lambda m=minuti: ORA + timedelta(minutes=m)
    c.giro(fonti_lente, stato_passo, a_schermo=True, pagina_url=PAGINA)
controlla_che(len(letture_feed) == 3,
              f"giri ai minuti 0, 5, 10, 29, 30, 35, 61: la fonte con passo 30 letta 3 volte (letta {len(letture_feed)})")
c.adesso = lambda: ORA + timedelta(minutes=66)
saltato, _ = c.giro(fonti_lente, stato_passo, a_schermo=True, pagina_url=PAGINA)
controlla_che(len(letture_feed) == 3 and saltato["giro"]["feed_ok"] == 1,
              "un giro che salta la fonte la conta come letta bene la volta prima")

# l'avviso «nessuna fonte risponde» si conta in ore: dopo 3 ore e dopo un giorno, una volta sola.
# Prima un giro buono, che legge i robots.txt: con la rete giù vale il giudizio di prima e il feed si prova.
c.scarica = scarica_finto
c.adesso = lambda: ORA - timedelta(minutes=30)
stato_guasto = {}
c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url=PAGINA)


def rete_giu(url, **k):
    raise c.ErroreFonte("rete: giù")


c.scarica = rete_giu
mandate.clear()
for minuti in range(0, 24 * 60 + 61, 30):
    c.adesso = lambda m=minuti: ORA + timedelta(minutes=m)
    c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url=PAGINA)
guasti = [p["message"] for p in mandate if p["title"] == "Il controllo del film non legge le fonti"]
controlla_che(len(guasti) == 2 and guasti[0].startswith("Da circa 3 ore") and guasti[1].startswith("Da circa 24 ore"),
              f"fonti ferme per 25 ore: due avvisi, a 3 ore e a 24 ore ({[g[:16] for g in guasti]})")
c.scarica = scarica_finto
c.adesso = lambda: ORA + timedelta(minutes=24 * 60 + 91)
c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url=PAGINA)
controlla_che("fonti_ferme_dal" not in stato_guasto and not stato_guasto.get("avvisi_guasto"),
              "quando una fonte torna a rispondere il conto riparte da zero")

# la pagina dice quando arriva il giro dopo: fra 5 minuti con il Worker, fra 30 con la pianificazione di GitHub
os.environ["OGNI_MINUTI"] = "5"
c.adesso = lambda: ORA + timedelta(days=3)
p5, _ = c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url=PAGINA)
del os.environ["OGNI_MINUTI"]
p30, _ = c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url=PAGINA)


def passo(p):
    return datetime.fromisoformat(p["giro"]["prossimo"]) - datetime.fromisoformat(p["giro"]["quando"])


controlla_che(passo(p5) == timedelta(minutes=5) and passo(p30) == timedelta(minutes=30),
              f"giro dopo fra 5 minuti con il Worker e fra 30 senza ({passo(p5)}, {passo(p30)})")

# ----- dal 9 dicembre 2026: robots.txt in un giro intero
GOOGLE_FEED = {"nome": "Google News: prova", "etichetta": "Google News", "tipo": "google", "q": "x"}
PAGINA_VIETATA = {"nome": "pagina vietata", "tipo": "esiste", "url": "https://vietato.it/film/",
                  "deve_contenere": "magari"}
letti_davvero = []


def scarica_con_robots(url, **k):
    letti_davvero.append(url)
    if url == "https://news.google.com/robots.txt":
        return 200, GOOGLE.encode(), "utf-8"
    if url == "https://vietato.it/robots.txt":
        return 200, b"User-agent: *\nDisallow: /", "utf-8"
    return scarica_finto(url, **k)


c.scarica = scarica_con_robots
c.adesso = lambda: ORA
mandate.clear()
stato_robots = {}
pagina_r, riassunto_r = c.giro(dict(FONTI, feed=[FEED, GOOGLE_FEED], pagine=[PAGINA_VIETATA]),
                               stato_robots, a_schermo=True, pagina_url=PAGINA)
esito_google = next(e for e in pagina_r["controlli"]["feed"] if e["nome"] == "Google News: prova")
esito_vietata = pagina_r["controlli"]["pagine"][0]
controlla_che(not esito_google["ok"] and esito_google.get("saltata") and "vieta" in esito_google["nota"]
              and not any("news.google.com/rss" in u for u in letti_davvero),
              "Google News, vietata dal suo robots.txt, non si legge e lo dice nella nota")
controlla_che(not esito_vietata["ok"] and "vieta" in esito_vietata["nota"]
              and "https://vietato.it/film/" not in letti_davvero,
              "una pagina vietata dal robots.txt non si legge")
controlla_che("Il controllo del film non legge le fonti" not in [p["title"] for p in mandate]
              and "fonti_ferme_dal" not in stato_robots,
              "una fonte vietata non conta come guasto")

# ----- dal 9 dicembre 2026: YouTube con la YouTube Data API v3 e la chiave
YT = {"nome": "YouTube: prova", "etichetta": "YouTube di prova", "tipo": "youtube",
      "channel_id": "UCuDqeGdhlLCmPLWAeZriz9w", "solo_titolo": True}
chiamate_yt = []


def risposta_yt(codice, corpo):
    def scarica(url, **k):
        chiamate_yt.append((url, k.get("intestazioni") or {}))
        if url.endswith("/robots.txt"):
            return 404, b"", None
        if url.startswith(c.YOUTUBE_API):
            return codice, json.dumps(corpo).encode("utf-8"), "utf-8"
        return scarica_finto(url, **k)
    return scarica


VIDEO = {"items": [
    {"snippet": {"title": "Magari un'altra volta - Trailer ufficiale", "publishedAt": "2026-12-10T10:00:00Z",
                 "channelTitle": "Medusa Film", "description": "Dal 28 gennaio al cinema.",
                 "resourceId": {"videoId": "AbC_12-xyz9"}},
     "contentDetails": {"videoId": "AbC_12-xyz9", "videoPublishedAt": "2026-12-10T09:59:00Z"}},
    {"snippet": {"title": "Private video", "resourceId": {"videoId": "ZZZZZZZZZZZ"}}, "contentDetails": {}},
]}
c.scarica = risposta_yt(200, VIDEO)
chiamate_yt.clear()
mandate.clear()
c.adesso = lambda: ORA
stato_yt = {"avviato": True, "fonti_lette": ["YouTube: prova"]}
pagina_yt, _ = c.giro(dict(FONTI, feed=[YT], pagine=[]), stato_yt, a_schermo=True, pagina_url=PAGINA)
controlla_che(not chiamate_yt and "manca la chiave" in pagina_yt["controlli"]["feed"][0]["nota"]
              and "fonti_ferme_dal" not in stato_yt,
              "senza YOUTUBE_API_KEY YouTube non si legge, lo dice, e non conta come guasto")
os.environ["YOUTUBE_API_KEY"] = "chiave-di-prova-123"
voci_yt = c.leggi_youtube(YT, "chiave-di-prova-123")
url_yt, intestazioni_yt = chiamate_yt[-1]
controlla_che(intestazioni_yt.get("X-Goog-Api-Key") == "chiave-di-prova-123" and "chiave-di-prova" not in url_yt
              and "playlistId=UUuDqeGdhlLCmPLWAeZriz9w" in url_yt,
              "la chiave va nell'intestazione e non nell'indirizzo; la playlist è quella dei caricamenti (UU…)")
controlla_che(len(voci_yt) == 1 and voci_yt[0]["guid"] == "yt:video:AbC_12-xyz9"
              and voci_yt[0]["link"] == "https://www.youtube.com/watch?v=AbC_12-xyz9"
              and voci_yt[0]["data"] == datetime(2026, 12, 10, 9, 59, tzinfo=UTC)
              and voci_yt[0]["testata"] == "Medusa Film",
              "un video diventa una voce come nel feed di prima; il video privato si salta")
chiamate_yt.clear()
c.giro(dict(FONTI, feed=[YT], pagine=[]), stato_yt, a_schermo=True, pagina_url=PAGINA)
trovata = [n for n in stato_yt["notizie"] if n["titolo"].startswith("Magari un'altra volta - Trailer")]
controlla_che(len(trovata) == 1 and trovata[0]["id"] == c.impronta("youtube|yt:video:AbC_12-xyz9")
              and trovata[0]["etichette"] == ["trailer"],
              "il trailer da YouTube entra con lo stesso id del feed di prima: niente doppioni")
controlla_che(len(chiamate_yt) == 1 and not any(u.endswith("/robots.txt") for u, _ in chiamate_yt),
              "per la YouTube Data API una sola chiamata a giro e nessun robots.txt")
for codice, corpo, attesa in [
    (400, {"error": {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT",
                     "errors": [{"reason": "badRequest"}], "details": [{"reason": "API_KEY_INVALID"}]}},
     "non è valida"),
    (403, {"error": {"code": 403, "errors": [{"reason": "quotaExceeded"}]}}, "quota"),
    (403, {"error": {"code": 403, "message": "YouTube Data API v3 has not been used in project 123456789",
                     "errors": [{"reason": "accessNotConfigured"}]}}, "non è attivata"),
    (403, {"error": {"code": 403, "details": [{"reason": "API_KEY_IP_ADDRESS_BLOCKED"}]}}, "restrizioni"),
    (404, {"error": {"code": 404, "errors": [{"reason": "playlistNotFound"}]}}, "non trovato"),
    (500, {}, "HTTP 500"),
]:
    c.scarica = risposta_yt(codice, corpo)
    try:
        c.leggi_youtube(YT, "chiave-di-prova-123")
        nota = "nessun errore"
    except c.ErroreFonte as errore:
        nota = str(errore)
    controlla_che(attesa in nota and "123456789" not in nota and "chiave-di-prova" not in nota,
                  f"errore {codice} della YouTube Data API detto in italiano, senza numeri del progetto («{nota}»)")
del os.environ["YOUTUBE_API_KEY"]

# la scarica vera, senza rete: un errore 403 con il corpo, dove la YouTube Data API scrive il motivo
intestazioni_viste = []


def apri_rotto(richiesta, timeout):
    intestazioni_viste.append(richiesta.get_header("X-goog-api-key"))
    risposta = email.message.Message()
    risposta["Content-Type"] = "application/json; charset=UTF-8"
    raise urllib.error.HTTPError(richiesta.full_url, 403, "Forbidden", risposta,
                                 io.BytesIO(b'{"error": {"errors": [{"reason": "quotaExceeded"}]}}'))


apri_vero = c.urllib.request.urlopen
c.urllib.request.urlopen = apri_rotto
try:
    risultato = SCARICA_VERA("https://esempio.invalid/api", intestazioni={"X-Goog-Api-Key": "k"},
                             restituisci=(403,))
finally:
    c.urllib.request.urlopen = apri_vero
controlla_che(intestazioni_viste == ["k"] and risultato[0] == 403 and b"quotaExceeded" in risultato[1]
              and risultato[2] == "utf-8",
              "scarica manda le intestazioni aggiunte e restituisce codice, corpo e charset dell'errore")

# ----- dal 9 dicembre 2026: una fonte nuova fa da partenza alla sua prima lettura
NUOVO = {"nome": "giornale nuovo", "etichetta": "Giornale", "tipo": "rss", "url": "https://giornale.it/feed",
         "aggiunta": "2026-12-09"}
voci_giornale = [("Magari un'altra volta: aperte le prevendite dei biglietti", "g1", OGGI_RSS)]
voci_feed = [("Magari un'altra volta, il trio incontra il pubblico in sala", "v1", OGGI_RSS)]


def scarica_due(url, **k):
    if url == NUOVO["url"]:
        corpo = RSS.format("".join(ITEM.format(t=t, i=i, d=d) for t, i, d in voci_giornale))
        return 200, corpo.encode("utf-8"), "utf-8"
    return scarica_finto(url, **k)


c.scarica = scarica_finto
c.adesso = lambda: ORA - timedelta(hours=1)
stato_nuovo = {}
c.giro(dict(FONTI, feed=[FEED], pagine=[]), stato_nuovo, a_schermo=True, pagina_url=PAGINA)
del stato_nuovo["fonti_lette"]  # com'era la memoria prima del 9 dicembre
voci_feed.append(("Magari un'altra volta: saluti in sala con il cast", "v2", OGGI_RSS))
c.scarica = scarica_due
c.adesso = lambda: ORA
mandate.clear()
pagina_n, riassunto_n = c.giro(dict(FONTI, feed=[FEED, NUOVO], pagine=[]), stato_nuovo,
                               a_schermo=True, pagina_url=PAGINA)
titoli = [p["message"].splitlines()[0] for p in mandate]
controlla_che(titoli == ["Magari un'altra volta: saluti in sala con il cast"],
              f"al primo giro del giornale nuovo arriva solo la notizia nuova della fonte di prima ({titoli})")
prevendita = next(n for n in pagina_n["notizie"] if "prevendite" in n["titolo"])
controlla_che(not prevendita["nuova"] and "prima lettura" in riassunto_n
              and stato_nuovo["fonti_lette"] == ["prova", "giornale nuovo"],
              "la prevendita già nel giornale va sulla pagina senza «nuova»; il registro dice «prima lettura»")
voci_giornale.append(("Magari un'altra volta, biglietti in prevendita per le anteprime", "g2", OGGI_RSS))
mandate.clear()
c.adesso = lambda: ORA + timedelta(minutes=5)
c.giro(dict(FONTI, feed=[FEED, NUOVO], pagine=[]), stato_nuovo, a_schermo=True, pagina_url=PAGINA)
controlla_che(len(mandate) == 1 and "anteprime" in mandate[0]["message"],
              "dal secondo giro il giornale nuovo avvisa come le altre fonti")
stato_nuovo["letture"]["fonte tolta"] = {"quando": c.iso(ORA), "ok": True}
stato_nuovo["robots"]["https://tolto.it/feed"] = {"letto": c.iso(ORA), "codice": 404, "permesso": True}
c.giro(dict(FONTI, feed=[FEED], pagine=[]), stato_nuovo, a_schermo=True, pagina_url=PAGINA)
controlla_che("fonte tolta" not in stato_nuovo["letture"] and "https://tolto.it/feed" not in stato_nuovo["robots"]
              and stato_nuovo["fonti_lette"] == ["prova"],
              "le fonti tolte da fonti.json spariscono dalla memoria (letture, robots.txt, fonti lette)")

# ----- dal 9 dicembre 2026: la seconda sentinella, nei giri pianificati di GitHub
risposte_worker = []


def controllo_finto(ora):
    risposta = risposte_worker[0]
    if isinstance(risposta, Exception):
        raise risposta
    return risposta(ora) if callable(risposta) else risposta


c.scarica = scarica_finto
stato_s = {}
c.adesso = lambda: ORA - timedelta(days=1)
c.giro(fonti_prova, stato_s, a_schermo=True, pagina_url=PAGINA)


def giro_sentinella(minuti, risposta):
    risposte_worker[:] = [risposta]
    mandate.clear()
    c.adesso = lambda: ORA + timedelta(minutes=minuti)
    _, riassunto = c.giro(fonti_prova, stato_s, a_schermo=True, pagina_url=PAGINA, controllo_worker=controllo_finto)
    return [p for p in mandate if p["title"] == "Il controllo ogni 5 minuti è fermo"], riassunto


avvisi, riassunto_s = giro_sentinella(0, (ORA - timedelta(hours=2), 300))
controlla_che(len(avvisi) == 1 and avvisi[0]["message"].startswith("Da circa 2 ore il Worker di Cloudflare")
              and avvisi[0]["priority"] == 4 and "sentinella" not in avvisi[0]["tags"]
              and "avviso mandato" in riassunto_s,
              "Worker fermo da 2 ore, con 300 giri in settimana: arriva l'avviso (senza l'etichetta del Worker)")
avvisi, riassunto_s = giro_sentinella(60, (ORA - timedelta(hours=2), 300))
controlla_che(not avvisi and "già mandato" in riassunto_s, "un'ora dopo, ancora fermo: niente avviso ripetuto")
avvisi, _ = giro_sentinella(6 * 60 + 1, (ORA - timedelta(hours=2), 300))
controlla_che(len(avvisi) == 1, "dopo 6 ore, se è ancora fermo, l'avviso si ripete")
avvisi, riassunto_s = giro_sentinella(6 * 60 + 30, lambda ora: (ora - timedelta(minutes=3), 300))
controlla_che(not avvisi and "avvisato" not in stato_s["sentinella_worker"] and "nessun avviso" in riassunto_s,
              "il Worker ripartito: niente avviso, e il conto degli avvisi riparte")
avvisi, _ = giro_sentinella(7 * 60, lambda ora: (ora - timedelta(minutes=45), 300))
controlla_che(not avvisi, "fermo da 45 minuti: ancora niente (la soglia è un'ora)")
avvisi, _ = giro_sentinella(8 * 60, lambda ora: (ora - timedelta(hours=5), 12))
controlla_che(not avvisi, "con meno di 20 giri del Worker in settimana non avvisa (Worker spento apposta)")
avvisi, _ = giro_sentinella(9 * 60, (None, 0))
controlla_che(not avvisi, "nessun giro del Worker in 7 giorni: nessun avviso")
avvisi, riassunto_s = giro_sentinella(10 * 60, c.ErroreFonte("HTTP 502"))
controlla_che(not avvisi and "non risponde" in riassunto_s,
              "l'API di GitHub che non risponde non ferma il giro e non manda avvisi")
risposte_worker[:] = [(ORA - timedelta(hours=9), 300)]
mandate.clear()
c.adesso = lambda: ORA + timedelta(hours=11)
c.giro(fonti_prova, stato_s, a_schermo=True, pagina_url=PAGINA)
controlla_che(not mandate, "nei giri del Worker (senza controllo del Worker) la sentinella non lavora")

chiamate_gh = []


def scarica_github(url, **k):
    chiamate_gh.append((url, k))
    return 200, json.dumps({"total_count": 250, "workflow_runs": [
        {"created_at": "2026-12-10T19:55:00Z", "event": "workflow_dispatch"}]}).encode(), "utf-8"


c.scarica = scarica_github
ultimo, quanti = c.giri_del_worker("utente/repo", "gettone-di-prova", ORA)
url_gh, opzioni_gh = chiamate_gh[0]
domanda = urllib.parse.parse_qs(urllib.parse.urlsplit(url_gh).query)
controlla_che(ultimo == datetime(2026, 12, 10, 19, 55, tzinfo=UTC) and quanti == 250
              and url_gh.startswith("https://api.github.com/repos/utente/repo/actions/workflows/controlla.yml/runs?")
              and domanda == {"event": ["workflow_dispatch"], "per_page": ["1"], "created": [">=2026-12-03"]}
              and opzioni_gh["intestazioni"]["Authorization"] == "Bearer gettone-di-prova"
              and "gettone" not in url_gh,
              "giri_del_worker chiede a GitHub i giri del Worker da 7 giorni fa, col gettone nell'intestazione")

presi = []
giro_intero = c.giro  # serve più sotto
c.giro = lambda fonti, stato, a_schermo, pagina_url, controllo=None: (presi.append(controllo) or ({}, "giro finto"))
c.carica_stato = lambda: {}
c.salva_json = lambda percorso, dati: None
os.environ.update(GITHUB_REPOSITORY="utente/repo", GH_TOKEN="gettone-di-prova", GITHUB_EVENT_NAME="schedule")
c.main([])
os.environ["GITHUB_EVENT_NAME"] = "workflow_dispatch"
c.main([])
for variabile in ("GH_TOKEN", "GITHUB_EVENT_NAME", "GITHUB_REPOSITORY"):
    del os.environ[variabile]
controlla_che(len(presi) == 2 and callable(presi[0]) and presi[1] is None,
              "main accende la seconda sentinella solo nei giri pianificati («schedule»)")
c.adesso = ADESSO_VERO

# ----- dal 12 dicembre 2026: la data scritta accanto al titolo nelle pagine a elenco
# quel giorno alle 16:05 la pagina delle notizie di Medusa è passata da 13 a 104 link, tutto l'archivio:
# due notizie del trio del 2022 e del 2020 sono finite nel riepilogo della sera come novità
elenco_medusa = next(p for p in FONTI["pagine"] if p["tipo"] == "elenco")


def pagina_elenco(*voci):
    righe = "".join(f'<li><a href="/notizia/{indirizzo}/">{testo}</a></li>' for indirizzo, testo in voci)
    return ("<html><body><h1>Medusa Film: notizie</h1><p>" + "Le notizie di Medusa Film. " * 15
            + "</p><ul>" + righe + "</ul></body></html>").encode("utf-8")


partenza = ("ficarra-e-picone-iniziano-le-riprese", "Dal set Ficarra e Picone iniziano le riprese 3 ottobre 2025")
ricordo = {}
nuove, _ = c.guarda_pagina(elenco_medusa, 200, pagina_elenco(partenza), "utf-8", ricordo, REGOLE, FILM, ORA)
controlla_che(not nuove and ricordo.get("letta"), "la prima lettura della pagina a elenco fa solo da partenza")
archivio = [
    ("aldo-giovanni-e-giacomo-sul-set-del-nuovo-film-il-piu-bel-giorno-della-nostra-vita",
     "Dal set ALDO, GIOVANNI e GIACOMO sul set del nuovo film IL PIÙ BEL GIORNO DELLA NOSTRA VITA 21 giugno 2022"),
    ("dal-15-maggio-sulle-piattaforme-tvod-lultimo-film-di-aldo-giovanni-e-giacomo",
     "Annunci e uscite Dal 15 maggio sulle piattaforme TVOD l’ultimo film di Aldo, Giovanni e Giacomo 13 maggio 2020"),
    ("magari-unaltra-volta-le-anteprime-con-il-cast",
     "Anteprime Magari un’altra volta: le anteprime con il cast 9 dicembre 2026"),
    ("aldo-giovanni-e-giacomo-tornano-al-cinema", "Aldo, Giovanni e Giacomo tornano al cinema"),
]
nuove, _ = c.guarda_pagina(elenco_medusa, 200, pagina_elenco(partenza, *archivio), "utf-8", ricordo, REGOLE, FILM,
                           ORA)
per_link = {n["link"].rstrip("/").rsplit("/", 1)[-1]: n for n in nuove}
vecchia, tvod, anteprima, senza_data = (per_link.get(indirizzo) for indirizzo, _ in archivio)
controlla_che(len(nuove) == 4, "le quattro notizie nuove dell'elenco diventano notizie")
controlla_che(vecchia and vecchia["data"][:10] == "2022-06-21" and not c.recente(vecchia, ORA),
              "una notizia d'archivio del 21 giugno 2022 prende la sua data e l'avviso non parte")
controlla_che(tvod and tvod["data"][:10] == "2020-05-13" and not c.recente(tvod, ORA),
              "«Dal 15 maggio … 13 maggio 2020»: vale la data con l'anno in fondo, non il 15 maggio")
controlla_che(anteprima and anteprima["data"][:10] == "2026-12-09" and anteprima["solo_giorno"]
              and c.recente(anteprima, ORA),
              "una notizia del giorno prima prende la sua data, solo il giorno, e l'avviso parte")
controlla_che(senza_data and senza_data["data"] == "" and c.recente(senza_data, ORA),
              "una notizia senza data nel testo resta com'era: l'avviso parte")

# ----- dal 23 dicembre 2026: parole, date, articoli aggiornati, ComingSoon, Bing per data, elenchi vuoti
TRIO, FILM_NOME = "Aldo, Giovanni e Giacomo", "Magari un'altra volta"
QUEL_GIORNO = c.datetime(2027, 1, 14, 10, 2, tzinfo=c.FUSO)


def gruppi_di(titolo, descrizione="", quando=QUEL_GIORNO):
    n = c.notizia_da_voce({"titolo": titolo, "descrizione": descrizione, "link": "https://giornale.example/a", "guid": titolo,
                           "testata": "", "data": quando}, {"tipo": "rss", "etichetta": "Giornale"}, REGOLE, FILM, quando)
    return n["etichette"] if n else []


for titolo, descrizione, atteso in (
        (f"{FILM_NOME}: al via le pre-vendite del film di {TRIO}", "", "biglietti"),
        (f"{FILM_NOME}: il film di {TRIO} è già prenotabile nei cinema", "", "biglietti"),
        (f"{TRIO}, gli incontri con il pubblico per {FILM_NOME}", "", "anteprima"),
        (f"{TRIO} in sala a Bergamo con {FILM_NOME}", "", "anteprima"),
        (f"{TRIO} al cinema Jolly di Olginate per presentare {FILM_NOME}", "", "anteprima"),
        (f"{FILM_NOME}, l'anteprima a Roma", f"Il film di {TRIO}: guarda il trailer in anteprima.", "anteprima"),
        (f"{FILM_NOME} rimandato a febbraio", f"Il film di {TRIO}.", "data"),
        (f"{FILM_NOME} passa dal 28 gennaio al 4 febbraio", f"Il film di {TRIO}.", "data"),
        (f"{FILM_NOME} non esce più il 28 gennaio", f"Il film di {TRIO} arriva il 4 febbraio.", "data")):
    controlla_che(atteso in gruppi_di(titolo, descrizione), f"suona ({atteso}): «{titolo}»")
for titolo, descrizione in (
        (f"{TRIO} saranno in sala dal 28 gennaio con {FILM_NOME}", ""),
        (f"{TRIO} tornano in sala con {FILM_NOME}", ""),
        (f"{FILM_NOME}, una clip in anteprima del film di {TRIO}", ""),
        (f"{FILM_NOME}, la troupe di {TRIO} si è spostata a Tunisi", ""),
        ("I film in uscita a gennaio", f"Mercy, al cinema dal 21 gennaio, poi {FILM_NOME} di {TRIO}, in sala dal 28 gennaio."),
        ("I film in uscita a gennaio", f"Mercy, al cinema dal 21 gennaio, poi {FILM_NOME} di {TRIO}."),
        (f"Checco Zalone, prevendite da record: superati {TRIO}", "La corsa ai biglietti continua."),
        (f"Chiedimi se sono felice torna al cinema: biglietti in vendita per il film di {TRIO}", "")):
    trovati = gruppi_di(titolo, descrizione)
    controlla_che(trovati and not set(trovati) & set(REGOLE["urgenti"]), f"non suona, va nel riepilogo: «{titolo}» → {trovati}")
controlla_che(c.date_di_uscita("al cinema dal 28 gennaio", c.date(2027, 2, 3)) == ["2027-01-28"],
              "a febbraio «dal 28 gennaio» è quello appena passato, non il 2028")
controlla_che(c.date_di_uscita("al cinema dal 25 dicembre", c.date(2027, 1, 10)) == ["2026-12-25"],
              "a gennaio «dal 25 dicembre» è quello appena passato")

campo = next(p for p in FONTI["pagine"] if p["tipo"] == "campo")


def scheda(data_scritta):
    return ("<html><body><h1>Magari un'altra volta</h1><p>" + "Scheda del film. " * 30
            + f"Genere: Commedia Data di uscita: {data_scritta} Cast: Aldo, Giovanni, Giacomo</p></body></html>").encode("utf-8")


ricordo = {"letta": True, "valore": "28 gennaio 2027 cast: aldo , giovanni e mezza pagina della scheda"}
nuove, _ = c.guarda_pagina(campo, 200, scheda("28 gennaio 2027"), "utf-8", ricordo, REGOLE, FILM, ORA)
controlla_che(not nuove and ricordo["valore"] == "28 gennaio 2027",
              "ComingSoon: stessa data con un testo diverso, si aggiorna la memoria e nessuna notizia")
nuove, _ = c.guarda_pagina(campo, 200, scheda("4 febbraio 2027"), "utf-8", ricordo, REGOLE, FILM, ORA)
controlla_che(len(nuove) == 1 and nuove[0]["etichette"] == ["data"], "ComingSoon: una data nuova suona")
nuove, _ = c.guarda_pagina(campo, 200, scheda("n.d."), "utf-8", ricordo, REGOLE, FILM, ORA)
controlla_che(len(nuove) == 1 and not nuove[0]["urgente"], "ComingSoon: la data che sparisce va nel riepilogo")

ricordo = {"letta": True, "link_visti": []}
nuove, _ = c.guarda_pagina(elenco_medusa, 200, pagina_elenco(
    ("magari-unaltra-volta-dal-4-febbraio", "Annunci e uscite Magari un’altra volta: al cinema dal 4 febbraio 14 gennaio 2027 · Magari un’altra volta"),
    ("magari-unaltra-volta-il-trailer", "Annunci e uscite Magari un’altra volta: il trailer. Solo al cinema 14 gennaio 2027 · Magari un’altra volta")),
    "utf-8", ricordo, REGOLE, FILM, ORA)
controlla_che([n["urgente"] for n in nuove] == [True, False],
              "Medusa: «al cinema dal 4 febbraio» suona, la data di pubblicazione da sola no")

per_data = [f for f in FONTI["feed"] if f.get("per_data")]
controlla_che(len(per_data) == 3 and all("qft=sortbydate" in c.indirizzo_feed(f) for f in per_data)
              and not any("qft" in c.indirizzo_feed(f) for f in FONTI["feed"] if f["tipo"] == "bing" and not f.get("per_data")),
              "tre ricerche di Bing partono dalla notizia più recente, le altre tre restano com'erano")

# un giro intero con la rete finta: un articolo già visto a cui si aggiungono le prevendite, poi un elenco vuoto
finte = {"film": FONTI["film"], "notifiche": FONTI["notifiche"], "regole": FONTI["regole"], "pagine": [],
         "feed": [{"nome": "Giornale", "etichetta": "Giornale", "tipo": "rss", "url": "https://giornale.example/feed"}]}
risposta = {"voci": ""}


def scarica_finta(url, **altro):
    return 200, ('<?xml version="1.0"?><rss version="2.0"><channel>' + risposta["voci"] + "</channel></rss>").encode("utf-8"), "utf-8"


def articolo(descrizione):
    return (f"<item><title>{FILM_NOME}, tutto sul film di {TRIO}</title><link>https://giornale.example/tutto</link>"
            f"<guid>tutto</guid><pubDate>Thu, 14 Jan 2027 09:00:00 GMT</pubDate><description>{descrizione}</description></item>")


veri = c.scarica, c.controlla_robots, c.manda_notifica, c.adesso
suonate = []
c.scarica, c.controlla_robots = scarica_finta, lambda *a: (True, "")
c.manda_notifica = lambda pacchetto, a_schermo: suonate.append(pacchetto) or True
c.adesso = lambda: QUEL_GIORNO
memoria_finta = {"avviato": True}
risposta["voci"] = articolo("La trama.")
giro_intero(finte, memoria_finta, False, "")
prima_delle_prevendite = len(suonate)
risposta["voci"] = articolo("La trama. Aggiornamento: aperte le prevendite.")
giro_intero(finte, memoria_finta, False, "")
giro_intero(finte, memoria_finta, False, "")
controlla_che(prima_delle_prevendite == 0 and len(suonate) == 1 and suonate[0]["priority"] == 5
              and len(memoria_finta["notizie"]) == 1 and memoria_finta["notizie"][0]["urgente"],
              "un articolo già visto che aggiunge le prevendite suona una volta sola, e sulla pagina resta una voce")
risposta["voci"] = ""
pagina_vuota, _ = giro_intero(finte, memoria_finta, False, "")
controlla_che(not pagina_vuota["controlli"]["feed"][0]["ok"] and "vuoto" in pagina_vuota["controlli"]["feed"][0]["nota"],
              "un giornale con l'elenco vuoto risulta non letto")
c.scarica, c.controlla_robots, c.manda_notifica, c.adesso = veri
altre = c.pacchetto_altre([{"titolo": "a", "testata": "b", "etichette": ["data"]}, {"titolo": "a", "testata": "b", "etichette": ["biglietti"]}], "")
controlla_che(altre["priority"] == 5, "«Altre notizie importanti» prende la priorità della più urgente")

print(f"\n{len(errori)} errori")
sys.exit(1 if errori else 0)
