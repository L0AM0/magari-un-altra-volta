"""
Prova senza rete: titoli finti per le regole, poi due giri simulati con un feed finto.
Si lancia dalla cartella dell'app con:  python prove/prova_giro.py
Esce con 0 se tutto torna, con 1 e l'elenco degli errori se qualcosa non torna.
"""
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import controlla as c  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
FONTI = json.loads((c.QUI / "fonti.json").read_text(encoding="utf-8"))
REGOLE = c.prepara_regole(FONTI["regole"])
FILM = FONTI["film"]
errori = []


def controlla_che(condizione, descrizione):
    print(("ok    " if condizione else "SBAGLIA ") + descrizione)
    if not condizione:
        errori.append(descrizione)


def voce(titolo, giorno="2026-12-10T10:00:00+01:00"):
    return {"titolo": titolo, "link": "https://esempio.it/notizia", "guid": titolo,
            "data": datetime.fromisoformat(giorno), "testata": "Esempio", "descrizione": ""}


FEED = {"nome": "prova", "etichetta": "Prova", "tipo": "google", "q": "x"}
ORA = datetime(2026, 12, 10, 21, 0, tzinfo=c.FUSO)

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

scheda = dict(voce("Trailer Magari un'altra volta"), testata="MYmovies")
controlla_che(c.notizia_da_voce(scheda, FEED, REGOLE, FILM, ORA) is None,
              "scartata la pagina fissa «Trailer» di MYmovies, che il trailer non ce l'ha")
tonda = c.notizia_da_voce(voce("Magari un'altra volta, il film del trio al cinema dal 28 gennaio",
                               "2026-07-02T07:00:00+00:00"), FEED, REGOLE, FILM, ORA)
precisa = c.notizia_da_voce(voce("Magari un'altra volta, il film del trio al cinema dal 28 gennaio",
                                 "2026-12-10T11:33:00+01:00"), FEED, REGOLE, FILM, ORA)
messaggio = c.pacchetto_notizia(tonda, "")["message"]
controlla_che(tonda["solo_giorno"] and not precisa["solo_giorno"],
              "le 07:00 GMT di Google News valgono solo come giorno, le 11:33 come ora vera")
controlla_che("2 lug 2026" in messaggio and "09:00" not in messaggio,
              f"la notifica scrive il giorno senza l'ora finta ({messaggio.splitlines()[-1]})")
vero = dict(voce("Magari un'altra volta, ecco il trailer ufficiale"), testata="MYmovies")
n = c.notizia_da_voce(vero, FEED, REGOLE, FILM, ORA)
controlla_che(n is not None and n["etichette"] == ["trailer"], "tenuta una notizia vera di MYmovies sul trailer")

# ----- due giri simulati: il primo fa da partenza, il secondo trova tre notizie nuove alle 21
RSS = """<?xml version="1.0"?><rss version="2.0"><channel>{}</channel></rss>"""
ITEM = "<item><title>{t} - Esempio</title><link>https://esempio.it/{i}</link><guid>{i}</guid>" \
       "<pubDate>{d}</pubDate><source url=\"https://esempio.it\">Esempio</source></item>"
OGGI_RSS = "Thu, 10 Dec 2026 09:00:00 GMT"
voci_feed = [("Aldo, Giovanni e Giacomo, prime foto dal set di Magari un'altra volta", "a1", OGGI_RSS)]


def scarica_finto(url, **_):
    if "news.google.com" in url:
        corpo = RSS.format("".join(ITEM.format(t=t, i=i, d=d) for t, i, d in voci_feed))
        return 200, corpo.encode("utf-8"), "utf-8"
    return 404, b"", None


mandate = []
c.scarica = scarica_finto
c.manda_notifica = lambda pacchetto, a_schermo: mandate.append(pacchetto) or True
c.adesso = lambda: ORA
fonti_prova = dict(FONTI, feed=[FEED], pagine=[])
stato = {}
c.giro(fonti_prova, stato, a_schermo=True, pagina_url="https://esempio.github.io/film/")
controlla_che(stato.get("avviato") and not mandate, "primo giro: partenza senza notifiche")

voci_feed += [
    ("Magari un'altra volta: anteprime e saluti in sala con il cast", "a2", OGGI_RSS),
    ("Magari un'altra volta, il nuovo poster", "a3", OGGI_RSS),
    ("Aldo, Giovanni e Giacomo raccontano il nuovo film", "a4", OGGI_RSS),
    # un articolo di luglio che Google News ripesca solo a dicembre: sulla pagina sì, notifica no
    ("Magari un'altra volta, le riprese del film sulla spiaggia di Marsala", "a5", "Mon, 06 Jul 2026 09:00:00 GMT"),
]
c.adesso = lambda: ORA + timedelta(minutes=31)  # dal 2 dicembre Google News si rilegge dopo 30 minuti
pagina, _ = c.giro(fonti_prova, stato, a_schermo=True, pagina_url="https://esempio.github.io/film/")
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
c.giro(fonti_prova, stato, a_schermo=True, pagina_url="https://esempio.github.io/film/")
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
# Google News si legge al massimo ogni 30 minuti, anche con i giri ogni 5
letture_google = []


def scarica_contata(url, **k):
    if "news.google.com" in url:
        letture_google.append(url)
    return scarica_finto(url, **k)


c.scarica = scarica_contata
stato_passo = {}
for minuti in (0, 5, 10, 29, 30, 35, 61):
    c.adesso = lambda m=minuti: ORA + timedelta(minutes=m)
    c.giro(fonti_prova, stato_passo, a_schermo=True, pagina_url="https://esempio.github.io/film/")
controlla_che(len(letture_google) == 3,
              f"giri ai minuti 0, 5, 10, 29, 30, 35, 61: Google News letto 3 volte (letto {len(letture_google)})")
c.adesso = lambda: ORA + timedelta(minutes=66)
saltato, _ = c.giro(fonti_prova, stato_passo, a_schermo=True, pagina_url="https://esempio.github.io/film/")
controlla_che(len(letture_google) == 3 and saltato["giro"]["feed_ok"] == 1,
              "un giro che salta Google News lo conta come letto bene la volta prima")

# l'avviso «nessuna fonte risponde» si conta in ore: dopo 3 ore e dopo un giorno, una volta sola
c.scarica = lambda url, **k: (503, b"", None)
mandate.clear()
stato_guasto = {}
for minuti in range(0, 24 * 60 + 61, 30):
    c.adesso = lambda m=minuti: ORA + timedelta(minutes=m)
    c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url="https://esempio.github.io/film/")
guasti = [p["message"] for p in mandate if p["title"] == "Il controllo del film non legge le fonti"]
controlla_che(len(guasti) == 2 and guasti[0].startswith("Da circa 3 ore") and guasti[1].startswith("Da circa 24 ore"),
              f"fonti ferme per 25 ore: due avvisi, a 3 ore e a 24 ore ({[g[:16] for g in guasti]})")
c.scarica = scarica_finto
c.adesso = lambda: ORA + timedelta(minutes=24 * 60 + 91)
c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url="https://esempio.github.io/film/")
controlla_che("fonti_ferme_dal" not in stato_guasto and not stato_guasto.get("avvisi_guasto"),
              "quando una fonte torna a rispondere il conto riparte da zero")

# la pagina dice quando arriva il giro dopo: fra 5 minuti con il Worker, fra 30 con la pianificazione di GitHub
os.environ["OGNI_MINUTI"] = "5"
c.adesso = lambda: ORA + timedelta(days=3)
p5, _ = c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url="https://esempio.github.io/film/")
del os.environ["OGNI_MINUTI"]
p30, _ = c.giro(fonti_prova, stato_guasto, a_schermo=True, pagina_url="https://esempio.github.io/film/")


def passo(p):
    return datetime.fromisoformat(p["giro"]["prossimo"]) - datetime.fromisoformat(p["giro"]["quando"])


controlla_che(passo(p5) == timedelta(minutes=5) and passo(p30) == timedelta(minutes=30),
              f"giro dopo fra 5 minuti con il Worker e fra 30 senza ({passo(p5)}, {passo(p30)})")

print(f"\n{len(errori)} errori")
sys.exit(1 if errori else 0)
