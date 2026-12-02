#!/usr/bin/env python3
"""
Controllo delle notizie sul film «Magari un'altra volta» di Aldo, Giovanni e Giacomo.

Un giro legge le fonti scritte in fonti.json, ricorda quello che ha già visto in
stato/stato.json, scrive docs/notizie.json per la pagina e manda le notifiche con ntfy.
Usa solo la libreria standard di Python: non c'è niente da installare.

Uso:
  python controlla.py                    un giro normale
  python controlla.py --senza-notifiche  un giro che scrive a schermo le notifiche invece di mandarle
  python controlla.py --prova-notifica   manda solo la notifica di prova

Variabili d'ambiente:
  NTFY_TOPIC   l'argomento ntfy, segreto; se manca le notifiche non partono
  NTFY_SERVER  il server ntfy (di norma https://ntfy.sh)
  PAGINA_URL   l'indirizzo della pagina, aperto toccando il riepilogo
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

QUI = Path(__file__).resolve().parent
FILE_FONTI = QUI / "fonti.json"
FILE_STATO = QUI / "stato" / "stato.json"
FILE_PAGINA = QUI / "docs" / "notizie.json"
FUSO = ZoneInfo("Europe/Rome")
AGENTE = "Mozilla/5.0 (compatible; controllo-notizie-film/1.0)"
TEMPO_MASSIMO = 300  # secondi: oltre, le fonti rimaste si saltano e si riprova al giro dopo
# Dal 2 dicembre 2026 (la strategia E) il giro lo fa partire ogni 5 minuti un Worker di Cloudflare.
# Google News e i feed di YouTube si leggono comunque al massimo ogni 30 minuti, come prima: i loro
# robots.txt non permettono questa lettura ai programmi, e con la E non deve diventare sei volte più fitta.
PASSO_MINIMO = {"google": 30, "youtube": 30}
# L'avviso «nessuna fonte risponde» parte dopo 3 ore e dopo un giorno. Si conta in ore e non in giri:
# i giri sono ogni 5 minuti con il Worker, ogni 30 o più con la pianificazione di GitHub.
SOGLIE_GUASTO = (3, 24)
ATOM = "{http://www.w3.org/2005/Atom}"
MEDIA = "{http://search.yahoo.com/mrss/}"
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
        "agosto", "settembre", "ottobre", "novembre", "dicembre"]
MESI_BREVI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]
RE_DATA = re.compile(r"\b(\d{1,2})(?:°|o)?\s+(" + "|".join(MESI) + r")(?:\s+(20\d\d))?\b")
RE_DATA_NUMERI = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b")
RE_SEGNALE_USCITA = re.compile(
    r"\b(?:in sala|nelle sale|al cinema|nei cinema|uscita|uscira|esce|escono|arriva|arrivera|"
    r"debutta|debuttera|sbarca|sbarchera)\b")
RE_ANTEPRIMA_DI_CONTENUTI = re.compile(
    r"in anteprima (?:esclusiva )?(?:il |la |le |lo |i |gli |l')?(?:nuov[oaie] |prim[oaie] )?"
    r"(?:trailer|teaser|clip|poster|locandina|foto|immagin|video|scen)"
    r"|(?:video|foto|clip|trailer|teaser|immagini) (?:in )?anteprima"
    r"|anteprima (?:del |della |dei |delle )?(?:video|trailer|teaser|clip|foto|immagini|poster|locandina)")
ACCETTA_FEED = ("application/rss+xml, application/atom+xml, application/xml, text/xml, "
                "text/html;q=0.9, */*;q=0.5")
ACCETTA_PAGINA = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
APOSTROFI = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'"})
MASSIMO_NOTIZIE = 400
GIORNI_MEMORIA = 400
# Google News a volte ripesca articoli di mesi prima: vanno sulla pagina, ma la notifica
# parte solo per quelli usciti negli ultimi 10 giorni (o senza data, come le pagine sorvegliate)
GIORNI_PER_AVVISARE = 10
ORDINE_GRUPPI = ["anteprima", "biglietti", "data", "trailer", "conferma", "notizia"]
NOMI_GRUPPI = {
    "anteprima": "Anteprima o incontro",
    "biglietti": "Biglietti",
    "data": "Data d'uscita",
    "trailer": "Trailer e immagini",
    "conferma": "Conferma della data",
    "notizia": "Notizia",
}
EMOJI = {"anteprima": "rotating_light", "biglietti": "ticket", "data": "calendar",
         "trailer": "clapper", "conferma": "calendar", "notizia": "newspaper"}
PRIORITA = {"anteprima": 5, "biglietti": 5, "data": 4}


# ---------------------------------------------------------------- piccoli attrezzi

def ogni_minuti() -> int:
    """Ogni quanti minuti parte il giro: il Worker passa 5, la pianificazione di GitHub niente (30)."""
    try:
        valore = int(os.environ.get("OGNI_MINUTI", "") or 30)
    except ValueError:
        return 30
    return valore if 1 <= valore <= 60 else 30


def adesso() -> datetime:
    return datetime.now(FUSO)


def in_italia(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(FUSO)


def iso(dt: datetime) -> str:
    return in_italia(dt).isoformat(timespec="seconds")


def ora_leggibile(testo_iso: str, solo_giorno: bool = False) -> str:
    try:
        dt = in_italia(datetime.fromisoformat(testo_iso))
    except (TypeError, ValueError):
        return ""
    giorno = f"{dt.day} {MESI_BREVI[dt.month - 1]} {dt.year}"
    return giorno if solo_giorno else f"{giorno}, {dt:%H:%M}"


def ora_inventata(pubblicata: datetime, tipo_fonte: str) -> bool:
    """Vero quando la fonte dà il giorno ma non l'ora. Google News mette le 07:00 GMT
    agli articoli non recentissimi (il 27 novembre 2026: 46 notizie su 48)."""
    utc = pubblicata.astimezone(timezone.utc)
    if tipo_fonte == "google" and (utc.hour, utc.minute, utc.second) == (7, 0, 0):
        return True
    return (pubblicata.hour, pubblicata.minute, pubblicata.second) == (0, 0, 0)


def data_leggibile(testo_iso: str) -> str:
    try:
        giorno = date.fromisoformat(testo_iso[:10])
    except ValueError:
        return testo_iso
    return f"{giorno.day} {MESI[giorno.month - 1]} {giorno.year}"


def normalizza(testo: str) -> str:
    """Minuscole, senza accenti, apostrofi dritti, spazi semplici: così le parole si confrontano."""
    testo = (testo or "").translate(APOSTROFI)
    testo = unicodedata.normalize("NFKD", testo)
    testo = "".join(c for c in testo if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", testo.lower()).strip()


def contiene(testo: str, parole) -> bool:
    return any(p in testo for p in parole)


def impronta(testo: str) -> str:
    return hashlib.sha1(testo.encode("utf-8")).hexdigest()[:16]


def link_sicuro(url: str) -> str:
    url = (url or "").strip()
    try:
        parti = urllib.parse.urlsplit(url)
    except ValueError:
        return ""
    return url if parti.scheme in ("http", "https") and parti.netloc else ""


def taglia(testo: str, massimo_byte: int = 3500) -> str:
    """ntfy accetta messaggi fino a 4.096 byte: si resta sotto."""
    dati = testo.encode("utf-8")
    if len(dati) <= massimo_byte:
        return testo
    return dati[:massimo_byte].decode("utf-8", errors="ignore").rstrip() + "…"


# ---------------------------------------------------------------- rete

class ErroreFonte(Exception):
    pass


def descrivi_errore(errore: BaseException | None) -> str:
    if isinstance(errore, urllib.error.HTTPError):
        return f"HTTP {errore.code}"
    if isinstance(errore, urllib.error.URLError):
        return f"rete: {errore.reason}"
    if errore is None:
        return "errore sconosciuto"
    return f"{type(errore).__name__}: {errore}"[:200]


def scarica(url: str, tentativi: int = 2, timeout: int = 15, massimo: int = 5_000_000,
            accetta: str = ACCETTA_FEED):
    """Restituisce (codice HTTP, byte, charset). Un 404 o un 410 tornano come codice, senza errore."""
    ultimo = None
    for prova in range(tentativi):
        richiesta = urllib.request.Request(url, headers={
            "User-Agent": AGENTE,
            "Accept": accetta,
            "Accept-Language": "it-IT,it;q=0.9,en;q=0.5",
        })
        try:
            with urllib.request.urlopen(richiesta, timeout=timeout) as risposta:
                dati = risposta.read(massimo + 1)
                if len(dati) > massimo:
                    raise ErroreFonte("risposta troppo grande")
                return risposta.status, dati, risposta.headers.get_content_charset()
        except urllib.error.HTTPError as errore:
            if errore.code in (404, 410):
                return errore.code, b"", None
            ultimo = errore
            if errore.code in (401, 403):
                break
        except (OSError, http.client.HTTPException, ErroreFonte) as errore:
            ultimo = errore
        if prova + 1 < tentativi:
            time.sleep(3)
    raise ErroreFonte(descrivi_errore(ultimo))


def decodifica(dati: bytes, charset: str | None) -> str:
    for codifica in (charset, "utf-8", "cp1252"):
        if not codifica:
            continue
        try:
            return dati.decode(codifica)
        except (LookupError, UnicodeDecodeError):
            continue
    return dati.decode("utf-8", errors="replace")


# ---------------------------------------------------------------- lettura di HTML e feed

class LettoreHtml(HTMLParser):
    """Tiene il testo visibile e i collegamenti con il loro testo."""
    SALTA = {"script", "style", "noscript", "template", "svg"}
    BLOCCHI = {"br", "p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th",
               "section", "article", "header", "footer", "nav", "title", "a", "button", "span", "label"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pezzi: list[str] = []
        self.link: list[tuple[str, str]] = []
        self._salta = 0
        self._link_aperto: list | None = None

    def handle_starttag(self, tag, attrs):
        if tag in self.SALTA:
            self._salta += 1
            return
        if tag in self.BLOCCHI:
            self.pezzi.append(" ")
        if tag == "a":
            self._link_aperto = [dict(attrs).get("href") or "", []]

    def handle_endtag(self, tag):
        if tag in self.SALTA:
            self._salta = max(0, self._salta - 1)
            return
        if tag in self.BLOCCHI:
            self.pezzi.append(" ")
        if tag == "a" and self._link_aperto is not None:
            href, testo = self._link_aperto
            self.link.append((href, re.sub(r"\s+", " ", "".join(testo)).strip()))
            self._link_aperto = None

    def handle_data(self, data):
        if self._salta:
            return
        self.pezzi.append(data)
        if self._link_aperto is not None:
            self._link_aperto[1].append(data)

    def testo(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.pezzi)).strip()


def leggi_html(testo_html: str) -> LettoreHtml:
    lettore = LettoreHtml()
    try:
        lettore.feed(testo_html)
        lettore.close()
    except Exception:  # HTML rotto: resta quello letto fino a lì
        pass
    return lettore


def pulisci_html(testo: str) -> str:
    if not testo or ("<" not in testo and "&" not in testo):
        return (testo or "").strip()
    return leggi_html(testo).testo()


def figlio(elemento, *nomi):
    for nome in nomi:
        trovato = elemento.find(nome)
        if trovato is not None:
            return trovato
    return None


def testo_figlio(elemento, *nomi) -> str:
    trovato = figlio(elemento, *nomi)
    return (trovato.text or "").strip() if trovato is not None else ""


def data_da_testo(testo: str) -> datetime | None:
    testo = (testo or "").strip()
    if not testo:
        return None
    try:
        dt = parsedate_to_datetime(testo)
    except (TypeError, ValueError, IndexError):
        try:
            dt = datetime.fromisoformat(testo.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def link_reale(link: str) -> str:
    """Bing mette l'indirizzo vero del giornale nel parametro url del suo collegamento."""
    try:
        parti = urllib.parse.urlsplit(link)
    except ValueError:
        return link
    if parti.netloc.endswith("bing.com"):
        valori = urllib.parse.parse_qs(parti.query).get("url")
        if valori and link_sicuro(valori[0]):
            return valori[0]
    return link


def leggi_feed(dati: bytes) -> list[dict]:
    # niente defusedxml (andrebbe installato): ElementTree non segue le entità esterne
    # e un feed vero non dichiara entità, quindi chi le dichiara si scarta
    if b"<!ENTITY" in dati or b"<!entity" in dati:
        raise ErroreFonte("feed con entità XML, scartato")
    radice = ET.fromstring(dati)
    voci = []
    if radice.tag == ATOM + "feed":
        for entry in radice.findall(ATOM + "entry"):
            link = ""
            for elemento in entry.findall(ATOM + "link"):
                if elemento.get("rel", "alternate") == "alternate":
                    link = elemento.get("href", "")
                    break
            gruppo = entry.find(MEDIA + "group")
            autore = entry.find(ATOM + "author")
            voci.append({
                "titolo": testo_figlio(entry, ATOM + "title"),
                "link": link,
                "guid": testo_figlio(entry, ATOM + "id") or link,
                "data": data_da_testo(testo_figlio(entry, ATOM + "published", ATOM + "updated")),
                "testata": testo_figlio(autore, ATOM + "name") if autore is not None else "",
                "descrizione": testo_figlio(gruppo, MEDIA + "description")[:800] if gruppo is not None else "",
            })
        return voci
    for item in radice.iter("item"):
        testata = ""
        sorgente = item.find("source")
        if sorgente is not None and sorgente.text:
            testata = sorgente.text.strip()
        else:
            for parte in item:
                if isinstance(parte.tag, str) and parte.tag.endswith("}Source") and parte.text:
                    testata = parte.text.strip()
        link = link_reale(testo_figlio(item, "link"))
        voci.append({
            "titolo": pulisci_html(testo_figlio(item, "title")),
            "link": link,
            "guid": testo_figlio(item, "guid") or link,
            "data": data_da_testo(testo_figlio(item, "pubDate", "{http://purl.org/dc/elements/1.1/}date")),
            "testata": testata,
            "descrizione": pulisci_html(testo_figlio(item, "description"))[:800],
        })
    return voci


def indirizzo_feed(fonte: dict) -> str:
    tipo = fonte["tipo"]
    if tipo == "google":
        return "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": fonte["q"], "hl": "it", "gl": "IT", "ceid": "IT:it"})
    if tipo == "bing":
        return "https://www.bing.com/news/search?" + urllib.parse.urlencode(
            {"q": fonte["q"], "format": "rss", "mkt": "it-IT"})
    if tipo == "youtube":
        return "https://www.youtube.com/feeds/videos.xml?channel_id=" + urllib.parse.quote(fonte["channel_id"])
    return fonte["url"]


# ---------------------------------------------------------------- che cosa dice una notizia

def prepara_regole(regole: dict) -> dict:
    pronte = dict(regole)
    for chiave in ("titolo", "contesto", "trio", "parole_film", "escludi_senza_titolo", "anteprima_forte"):
        pronte[chiave] = [normalizza(p) for p in regole.get(chiave, [])]
    pronte["gruppi"] = {g: [normalizza(p) for p in parole] for g, parole in regole["gruppi"].items()}
    pronte["pagine_scheda"] = {(normalizza(p["testata"]), normalizza(p["titolo"]))
                               for p in regole.get("pagine_scheda", [])}
    return pronte


def pertinente(testo: str, regole: dict, solo_titolo: bool = False, extra=()) -> bool:
    if contiene(testo, regole["titolo"]):
        return solo_titolo or contiene(testo, regole["contesto"])
    if extra and contiene(testo, [normalizza(p) for p in extra]):
        return True
    if solo_titolo:
        return False
    if not all(nome in testo for nome in regole["trio"]) or contiene(testo, regole["escludi_senza_titolo"]):
        return False
    parole = {p for p in regole["parole_film"] if p in testo}
    if parole == {"anteprim"} and RE_ANTEPRIMA_DI_CONTENUTI.search(testo):
        return False  # «la video anteprima» di un prodotto del trio non parla del film
    return bool(parole)


def etichette_di(testo: str, regole: dict) -> list[str]:
    trovate = [g for g, parole in regole["gruppi"].items() if contiene(testo, parole)]
    if ("anteprima" in trovate and RE_ANTEPRIMA_DI_CONTENUTI.search(testo)
            and not contiene(testo, regole["anteprima_forte"])):
        # «in anteprima il trailer» vuol dire in esclusiva, non una proiezione
        trovate.remove("anteprima")
        if "trailer" not in trovate:
            trovate.append("trailer")
    return trovate


def date_di_uscita(testo: str, riferimento: date) -> list[str]:
    """Le date che il testo lega all'uscita in sala («al cinema dal 28 gennaio»)."""
    trovate = []
    for m in RE_DATA.finditer(testo):
        if not RE_SEGNALE_USCITA.search(testo[max(0, m.start() - 50):m.start()]):
            continue
        giorno, mese = int(m.group(1)), MESI.index(m.group(2)) + 1
        if m.group(3):
            anno = int(m.group(3))
        else:
            anno = riferimento.year + (1 if (mese, giorno) < (riferimento.month, riferimento.day) else 0)
        try:
            valore = date(anno, mese, giorno).isoformat()
        except ValueError:
            continue
        if valore not in trovate:
            trovate.append(valore)
    return trovate


def date_da_campo(valore: str, riferimento: date) -> list[str]:
    trovate = []
    for m in RE_DATA_NUMERI.finditer(valore):
        try:
            trovate.append(date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat())
        except ValueError:
            pass
    for m in RE_DATA.finditer(valore):
        anno = int(m.group(3)) if m.group(3) else riferimento.year
        try:
            trovate.append(date(anno, MESI.index(m.group(2)) + 1, int(m.group(1))).isoformat())
        except ValueError:
            pass
    return trovate


def crea_notizia(*, chiave: str, titolo: str, link: str, testata: str, fonte: str,
                 pubblicata: datetime | None, ora: datetime, etichette, regole: dict,
                 date_citate=(), solo_giorno: bool = False) -> dict:
    etichette = [g for g in ORDINE_GRUPPI if g in etichette] or ["notizia"]
    quando = pubblicata or ora
    return {
        "id": impronta(chiave),
        "titolo": titolo[:300],
        "link": link_sicuro(link),
        "testata": testata[:120],
        "fonte": fonte,
        "data": iso(pubblicata) if pubblicata else "",
        "solo_giorno": bool(pubblicata) and solo_giorno,
        "trovata": iso(ora),
        "ts": int(quando.timestamp()),
        "etichette": etichette,
        "urgente": bool(set(regole["urgenti"]).intersection(etichette)),
        "date_uscita": list(date_citate),
    }


def notizia_da_voce(voce: dict, fonte: dict, regole: dict, film: dict, ora: datetime) -> dict | None:
    titolo = re.sub(r"\s+", " ", voce["titolo"]).strip()
    testata = voce["testata"]
    if testata and titolo.endswith(" - " + testata):
        titolo = titolo[: -len(" - " + testata)].rstrip()
    if not titolo:
        return None
    if (normalizza(testata or ""), normalizza(titolo)) in regole["pagine_scheda"]:
        return None  # la pagina fissa di un archivio di film, non una notizia
    testo = normalizza(f"{titolo} {voce['descrizione']}")
    if not pertinente(testo, regole, fonte.get("solo_titolo", False), fonte.get("parole_extra", ())):
        return None
    pubblicata = voce["data"]
    etichette = etichette_di(testo, regole)
    riferimento = in_italia(pubblicata).date() if pubblicata else ora.date()
    date_citate = date_di_uscita(testo, riferimento)
    nota = film["uscita_nota"]
    diverse = [d for d in date_citate if d != nota and "2026-12-01" <= d <= "2027-12-31"]
    if diverse and contiene(testo, regole["titolo"]) and "anteprima" not in etichette:
        etichette.append("data")
    elif nota in date_citate:
        etichette.append("conferma")
    return crea_notizia(
        chiave=f"{fonte['tipo']}|{voce['guid'] or voce['link'] or titolo}",
        titolo=titolo, link=voce["link"], testata=testata or fonte["etichetta"],
        fonte=fonte["etichetta"], pubblicata=pubblicata, ora=ora,
        etichette=etichette, regole=regole, date_citate=date_citate,
        solo_giorno=bool(pubblicata) and ora_inventata(pubblicata, fonte["tipo"]))


# ---------------------------------------------------------------- pagine sorvegliate

def notizia_da_pagina(pagina: dict, titolo: str, gruppi, regole: dict, ora: datetime,
                      date_citate=(), link: str = "", chiave: str = "") -> dict:
    return crea_notizia(
        chiave="pagina|" + (chiave or f"{pagina['url']}|{titolo}"),
        titolo=titolo, link=link or pagina["url"], testata=pagina["nome"], fonte="Pagina sorvegliata",
        pubblicata=None, ora=ora, etichette=list(gruppi), regole=regole, date_citate=date_citate)


def guarda_pagina(pagina: dict, codice: int, dati: bytes, charset, ricordo: dict,
                  regole: dict, film: dict, ora: datetime) -> tuple[list[dict], str]:
    """Confronta la pagina con quello che ricordava. La prima lettura fa solo da partenza."""
    tipo = pagina["tipo"]
    gia_letta = ricordo.get("letta", False)
    nuove: list[dict] = []
    if tipo == "esiste":
        esiste = codice == 200
        richiesto = normalizza(pagina.get("deve_contenere", ""))
        if esiste and richiesto and richiesto not in normalizza(leggi_html(decodifica(dati, charset)).testo()):
            # il 27 novembre 2026 alle 12:53 Medusa ha dato ai computer di GitHub una pagina diversa dalla scheda,
            # e con il solo codice 200 il controllo aveva scritto «È online» per sbaglio
            raise ErroreFonte("risponde 200 ma senza il titolo del film: non la conto come online")
        if esiste and gia_letta and not ricordo.get("esiste"):
            nuove.append(notizia_da_pagina(pagina, f"È online la pagina «{pagina['nome']}»",
                                           [pagina.get("gruppo", "notizia")], regole, ora))
        ricordo["esiste"] = esiste
        ricordo["letta"] = True
        return nuove, "online" if esiste else f"non ancora online (HTTP {codice})"
    if codice != 200:
        raise ErroreFonte(f"HTTP {codice}")
    lettore = leggi_html(decodifica(dati, charset))
    testo = normalizza(lettore.testo())
    richiesto = normalizza(pagina.get("deve_contenere", ""))
    if len(testo) < pagina.get("minimo", 300) or (richiesto and richiesto not in testo):
        raise ErroreFonte("pagina diversa dal solito, forse un controllo anti-robot: non la confronto")
    if tipo == "segnali":
        segnali = pagina["segnali"]
        presenti = [s for s in segnali if normalizza(s) in testo]
        visti = set(ricordo.get("segnali_visti", []))
        mai_visti = [s for s in presenti if s not in visti]
        if mai_visti and gia_letta:
            gruppi = sorted({segnali[s] for s in mai_visti}, key=ORDINE_GRUPPI.index)
            parole = ", ".join(f"«{s}»" for s in mai_visti)
            nuove.append(notizia_da_pagina(pagina, f"Sulla pagina «{pagina['nome']}» ora compare {parole}",
                                           gruppi, regole, ora))
        ricordo["segnali_visti"] = sorted(visti | set(presenti))
        nota = (("parole già sulla pagina: " + ", ".join(f"«{p}»" for p in presenti)
                 + "; avvisa quando ne compare una nuova") if presenti
                else "nessuna parola da segnalare per ora")
    elif tipo == "campo":
        trovato = re.search(pagina["campo"], testo)
        valore = trovato.group(1).strip() if trovato else ""
        prima = ricordo.get("valore", "")
        if gia_letta and valore and valore != prima:
            date_citate = date_da_campo(valore, ora.date())
            gruppo = pagina.get("gruppo", "notizia")
            if gruppo == "data" and film["uscita_nota"] in date_citate:
                gruppo = "conferma"
            nuove.append(notizia_da_pagina(
                pagina, f"«{pagina['nome']}»: la data d'uscita passa da «{prima or 'vuota'}» a «{valore}»",
                [gruppo], regole, ora, date_citate))
        if valore:
            ricordo["valore"] = valore
        nota = f"data d'uscita indicata: {valore or 'non trovata'}"
    elif tipo == "elenco":
        testi: dict[str, str] = {}
        for href, testo_link in lettore.link:
            indirizzo = urllib.parse.urljoin(pagina["url"], href).split("#")[0]
            if (pagina["link_contiene"] not in indirizzo or "?" in indirizzo
                    or indirizzo.rstrip("/") == pagina["url"].rstrip("/")):
                continue
            if normalizza(testo_link) in ("continua a leggere", "leggi tutto", ""):
                testi.setdefault(indirizzo, "")
            elif len(testo_link) > len(testi.get(indirizzo, "")):
                testi[indirizzo] = testo_link
        visti = set(ricordo.get("link_visti", []))
        filtro = [normalizza(f) for f in pagina["filtro"]]
        for indirizzo, testo_link in testi.items():
            if indirizzo in visti or not gia_letta:
                continue
            insieme = normalizza(f"{indirizzo.replace('-', ' ')} {testo_link}")
            if contiene(insieme, filtro):
                gruppi = etichette_di(insieme, regole) or [pagina.get("gruppo", "notizia")]
                nuove.append(notizia_da_pagina(pagina, testo_link or indirizzo, gruppi, regole, ora,
                                               link=indirizzo, chiave=indirizzo))
        ricordo["link_visti"] = sorted(visti | set(testi))
        nota = f"{len(testi)} notizie nell'elenco"
    else:
        raise ErroreFonte(f"tipo di pagina sconosciuto: {tipo}")
    ricordo["letta"] = True
    return nuove, nota


# ---------------------------------------------------------------- notifiche

def manda_notifica(pacchetto: dict, a_schermo: bool) -> bool:
    if a_schermo:
        print("  notifica (solo a schermo):", json.dumps(pacchetto, ensure_ascii=False))
        return True
    argomento = os.environ.get("NTFY_TOPIC", "").strip()
    if not argomento:
        print("  notifica non mandata, manca NTFY_TOPIC:", pacchetto.get("title", ""))
        return True
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").strip().rstrip("/")
    corpo = json.dumps(dict(pacchetto, topic=argomento), ensure_ascii=False).encode("utf-8")
    richiesta = urllib.request.Request(server + "/", data=corpo, method="POST",
                                       headers={"Content-Type": "application/json", "User-Agent": AGENTE})
    try:
        with urllib.request.urlopen(richiesta, timeout=20) as risposta:
            return 200 <= risposta.status < 300
    except (OSError, http.client.HTTPException) as errore:
        print("  notifica non partita:", descrivi_errore(errore))
        return False


def con_pagina(pacchetto: dict, pagina_url: str, click: str = "") -> dict:
    click = click or pagina_url
    if click:
        pacchetto["click"] = click
    if pagina_url:
        pacchetto["actions"] = [{"action": "view", "label": "Apri la pagina", "url": pagina_url}]
    return pacchetto


def pacchetto_notizia(notizia: dict, pagina_url: str) -> dict:
    gruppo = notizia["etichette"][0]
    righe = [notizia["titolo"]]
    quando = ora_leggibile(notizia["data"], notizia.get("solo_giorno", False))
    dettagli = ", ".join(x for x in (notizia["testata"], quando) if x)
    if dettagli:
        righe.append(dettagli)
    if gruppo == "data" and notizia.get("date_uscita"):
        righe.append("Date citate: " + ", ".join(data_leggibile(d) for d in notizia["date_uscita"])
                     + ". Controlla la fonte prima di fidarti.")
    return con_pagina({
        "title": f"{NOMI_GRUPPI.get(gruppo, 'Notizia')} · Magari un'altra volta",
        "message": taglia("\n".join(righe)),
        "priority": PRIORITA.get(gruppo, 3),
        "tags": [EMOJI.get(gruppo, "newspaper")],
    }, pagina_url, notizia["link"])


def pacchetto_altre(lista: list[dict], pagina_url: str) -> dict:
    righe = [f"• {n['titolo']} ({n['testata']})" for n in lista[:10]]
    return con_pagina({
        "title": f"Altre {len(lista)} notizie importanti · Magari un'altra volta",
        "message": taglia("\n".join(righe)),
        "priority": 4,
        "tags": ["rotating_light"],
    }, pagina_url)


def pacchetto_riepilogo(lista: list[dict], pagina_url: str) -> dict:
    righe = [f"• {n['titolo']} ({n['testata']})" for n in lista[:8]]
    if len(lista) > 8:
        righe.append(f"…e altre {len(lista) - 8} sulla pagina")
    quante = "1 notizia" if len(lista) == 1 else f"{len(lista)} notizie"
    return con_pagina({
        "title": f"Riepilogo del giorno: {quante} · Magari un'altra volta",
        "message": taglia("\n".join(righe)),
        "priority": 3,
        "tags": ["newspaper"],
    }, pagina_url)


def pacchetto_guasto(ore: float, errore: str, pagina_url: str) -> dict:
    ore = max(1, round(ore))
    return con_pagina({
        "title": "Il controllo del film non legge le fonti",
        "message": taglia(f"Da circa {ore} ore nessuna fonte risponde. Ultimo errore: {errore or 'non indicato'}. "
                          "La pagina mostra le notizie raccolte fino a ora."),
        "priority": 4,
        "tags": ["warning"],
    }, pagina_url)


def pacchetto_prova(pagina_url: str) -> dict:
    return con_pagina({
        "title": "Prova: le notifiche del film arrivano",
        "message": "Questa è la notifica di prova. Da adesso arrivano subito anteprime, incontri, "
                   "biglietti e cambi di data; le altre notizie in un riepilogo la sera.",
        "priority": 3,
        "tags": ["white_check_mark"],
    }, pagina_url)


# ---------------------------------------------------------------- un giro

def recente(notizia: dict, ora: datetime) -> bool:
    return not notizia["data"] or notizia["ts"] >= ora.timestamp() - GIORNI_PER_AVVISARE * 86400


def giro(fonti: dict, stato: dict, a_schermo: bool, pagina_url: str) -> tuple[dict, str]:
    inizio = time.monotonic()
    ora = adesso()
    oggi = ora.date().isoformat()
    film, impostazioni = fonti["film"], fonti["notifiche"]
    regole = prepara_regole(fonti["regole"])
    primo_giro = not stato.get("avviato")
    limite = datetime.fromisoformat(regole["data_minima"]).replace(tzinfo=FUSO).timestamp()
    visti = stato.setdefault("visti", {})
    visti_titoli = stato.setdefault("visti_titoli", {})
    notizie = stato.setdefault("notizie", [])
    nuove: list[dict] = []

    def registra(notizia: dict) -> None:
        chiave = normalizza(notizia["titolo"])[:140]
        if notizia["id"] in visti or chiave in visti_titoli:
            return
        visti[notizia["id"]] = oggi
        visti_titoli[chiave] = oggi
        if primo_giro:
            notizia["partenza"] = True
        notizie.append(notizia)
        nuove.append(notizia)

    esiti_feed = []
    letture = stato.setdefault("letture", {})
    for fonte in fonti["feed"]:
        esito = {"nome": fonte["nome"], "ok": False, "voci": 0, "pertinenti": 0, "nota": ""}
        esiti_feed.append(esito)
        if time.monotonic() - inizio > TEMPO_MASSIMO:
            esito["nota"] = "saltata per tempo, si riprova al giro dopo"
            continue
        passo = int(fonte.get("ogni_minuti", PASSO_MINIMO.get(fonte["tipo"], 0)))
        ultima = letture.get(fonte["nome"]) if passo else None
        if ultima and ora - datetime.fromisoformat(ultima["quando"]) < timedelta(minutes=passo):
            letta_alle = in_italia(datetime.fromisoformat(ultima["quando"])).strftime("%H:%M")
            esito.update(ok=bool(ultima.get("ok")), saltata=True,
                         nota=f"letta alle {letta_alle}: si rilegge ogni {passo} minuti")
            continue
        if passo:  # conta anche un tentativo andato male: una fonte rotta non si riprova ogni 5 minuti
            letture[fonte["nome"]] = {"quando": iso(ora), "ok": False}
        try:
            codice, dati, _ = scarica(indirizzo_feed(fonte))
            if codice != 200:
                raise ErroreFonte(f"HTTP {codice}")
            voci = leggi_feed(dati)
        except Exception as errore:  # una fonte rotta non ferma le altre
            esito["nota"] = descrivi_errore(errore) if not isinstance(errore, ErroreFonte) else str(errore)
            continue
        esito.update(ok=True, voci=len(voci))
        if passo:
            letture[fonte["nome"]]["ok"] = True
        for voce in voci:
            notizia = notizia_da_voce(voce, fonte, regole, film, ora)
            if notizia is None or notizia["ts"] < limite:
                continue
            esito["pertinenti"] += 1
            registra(notizia)

    esiti_pagine = []
    memoria = stato.setdefault("pagine", {})
    for pagina in fonti.get("pagine", []):
        esito = {"nome": pagina["nome"], "url": pagina["url"], "ok": False, "nota": ""}
        esiti_pagine.append(esito)
        if time.monotonic() - inizio > TEMPO_MASSIMO:
            esito["nota"] = "saltata per tempo, si riprova al giro dopo"
            continue
        ricordo = memoria.setdefault(pagina["url"], {})
        try:
            codice, dati, charset = scarica(pagina["url"], tentativi=1, accetta=ACCETTA_PAGINA)
            if codice in (404, 410) and pagina["tipo"] != "esiste":
                time.sleep(3)  # il 26 novembre The Space ha dato un 404, e subito dopo 7 letture su 7 a 200
                codice, dati, charset = scarica(pagina["url"], tentativi=1, accetta=ACCETTA_PAGINA)
            trovate, nota = guarda_pagina(pagina, codice, dati, charset, ricordo, regole, film, ora)
        except Exception as errore:
            esito["nota"] = descrivi_errore(errore) if not isinstance(errore, ErroreFonte) else str(errore)
            continue
        esito.update(ok=True, nota=nota)
        for notizia in trovate:
            registra(notizia)

    # notifiche
    mandate = 0
    rimaste: list[dict] = []

    def spedisci(pacchetto: dict) -> None:
        nonlocal mandate
        if manda_notifica(pacchetto, a_schermo):
            mandate += 1
        else:
            rimaste.append(pacchetto)

    for pacchetto in stato.get("da_mandare", []):
        spedisci(pacchetto)
    coda = stato.setdefault("coda_riepilogo", [])
    if primo_giro:
        stato["avviato"] = True
        stato["creato"] = iso(ora)
    else:
        da_avvisare = [n for n in nuove if recente(n, ora)]
        tutto_subito = bool(impostazioni.get("tutto_subito"))
        subito = [n for n in da_avvisare if n["urgente"] or tutto_subito]
        id_subito = {n["id"] for n in subito}
        massimo = int(impostazioni.get("massimo_per_giro", 4))
        for notizia in subito[:massimo]:
            spedisci(pacchetto_notizia(notizia, pagina_url))
        if len(subito) > massimo:
            spedisci(pacchetto_altre(subito[massimo:], pagina_url))
        coda.extend(n["id"] for n in da_avvisare if n["id"] not in id_subito)
    if coda and ora.hour >= int(impostazioni.get("ora_riepilogo", 20)) and stato.get("ultimo_riepilogo") != oggi:
        per_id = {n["id"]: n for n in notizie}
        lista = [per_id[i] for i in coda if i in per_id]
        if not lista or manda_notifica(pacchetto_riepilogo(lista, pagina_url), a_schermo):
            mandate += 1 if lista else 0
            stato["coda_riepilogo"] = []
            stato["ultimo_riepilogo"] = oggi

    # guasti: se nessun feed risponde per 3 ore, e poi per un giorno, arriva un avviso (SOGLIE_GUASTO).
    # Contano solo i feed letti in questo giro, non quelli saltati per il passo di 30 minuti.
    letti = [e for e in esiti_feed if not e.get("saltata")]
    if letti and not any(e["ok"] for e in letti):
        stato["giri_falliti"] = stato.get("giri_falliti", 0) + 1
        stato.setdefault("fonti_ferme_dal", iso(ora))
    elif letti:
        stato["giri_falliti"] = 0
        stato.pop("fonti_ferme_dal", None)
        stato.pop("avvisi_guasto", None)
    if "fonti_ferme_dal" in stato:
        ore = (ora - datetime.fromisoformat(stato["fonti_ferme_dal"])).total_seconds() / 3600
        superate = sum(1 for soglia in SOGLIE_GUASTO if ore >= soglia)
        if superate > stato.get("avvisi_guasto", 0):
            ultimo = next((e["nota"] for e in letti if e["nota"]), "")
            spedisci(pacchetto_guasto(ore, ultimo, pagina_url))
            stato["avvisi_guasto"] = superate
    stato["da_mandare"] = rimaste[-30:]

    # pulizia e battito quotidiano (un commit al giorno tiene vivo il repository)
    soglia = (ora - timedelta(days=GIORNI_MEMORIA)).date().isoformat()
    for diz in (visti, visti_titoli):
        for chiave in [k for k, v in diz.items() if v < soglia]:
            del diz[chiave]
    notizie.sort(key=lambda n: n["ts"], reverse=True)
    del notizie[MASSIMO_NOTIZIE:]
    stato["battito"] = oggi
    stato["versione"] = 1

    pagina = dati_pagina(fonti, stato, ora, esiti_feed, esiti_pagine, nuove, mandate, primo_giro)
    feed_ok = sum(e["ok"] for e in esiti_feed)
    pagine_ok = sum(e["ok"] for e in esiti_pagine)
    righe = [
        f"Giro del {ora:%d/%m/%Y} alle {ora:%H:%M}" + (" (primo giro: niente notifiche)" if primo_giro else ""),
        f"Fonti lette: {feed_ok} su {len(esiti_feed)} · pagine lette: {pagine_ok} su {len(esiti_pagine)}",
        f"Notizie in memoria: {len(notizie)} · nuove: {len(nuove)} (urgenti {sum(n['urgente'] for n in nuove)})",
        f"Notifiche mandate: {mandate} · in attesa: {len(stato['da_mandare'])} · "
        f"nel riepilogo della sera: {len(stato['coda_riepilogo'])}",
        f"Tempo: {time.monotonic() - inizio:.0f} secondi",
    ]
    righe += [f"  non letta: {e['nome']} ({e['nota']})" for e in esiti_feed + esiti_pagine if not e["ok"]]
    return pagina, "\n".join(righe)


# ---------------------------------------------------------------- i dati della pagina

def ridotta(notizia: dict | None) -> dict | None:
    if not notizia:
        return None
    return {k: notizia[k] for k in ("titolo", "link", "testata", "data", "trovata")}


def riassunto_uscita(film: dict, notizie: list[dict], ora: datetime) -> dict:
    nota = film["uscita_nota"]
    adesso_ts = ora.timestamp()
    conteggio: Counter = Counter()
    recenti: Counter = Counter()
    testate_recenti = defaultdict(set)
    ultima: dict[str, dict] = {}
    for notizia in notizie:  # dalla più recente
        for giorno in set(notizia.get("date_uscita", [])):
            conteggio[giorno] += 1
            ultima.setdefault(giorno, notizia)
            if notizia["ts"] >= adesso_ts - 14 * 86400:
                recenti[giorno] += 1
                testate_recenti[giorno].add(notizia["testata"])
    # la data mostrata cambia da sola solo se negli ultimi 14 giorni una data nuova è citata
    # almeno 3 volte, da almeno 2 testate, e più della data nota
    mostrata = nota
    for giorno, volte in recenti.most_common():
        if giorno != nota and volte >= 3 and len(testate_recenti[giorno]) >= 2 and volte > recenti.get(nota, 0):
            mostrata = giorno
            break
    return {
        "data": mostrata,
        "nota": nota,
        "cambiata": mostrata != nota,
        "fonte_nota": film["fonte_uscita"],
        "citazioni": conteggio.get(mostrata, 0),
        "ultima": ridotta(ultima.get(mostrata)),
        "altre": [{"data": g, "citazioni": c, "esempio": ridotta(ultima[g])}
                  for g, c in conteggio.most_common() if g != mostrata][:5],
    }


def dati_pagina(fonti, stato, ora, esiti_feed, esiti_pagine, nuove, mandate, primo_giro) -> dict:
    notizie = stato["notizie"]
    giorno_fa = ora.timestamp() - 86400

    def per_la_pagina(notizia: dict) -> dict:
        trovata = datetime.fromisoformat(notizia["trovata"]).timestamp()
        uscita = {k: notizia[k] for k in ("titolo", "link", "testata", "fonte", "data", "trovata",
                                          "etichette", "urgente")}
        uscita["nuova"] = trovata >= giorno_fa and not notizia.get("partenza", False) and recente(notizia, ora)
        uscita["solo_giorno"] = notizia.get("solo_giorno", False)
        return uscita

    return {
        "film": {k: fonti["film"][k] for k in ("titolo", "trio", "regia", "distribuzione")},
        "uscita": riassunto_uscita(fonti["film"], notizie, ora),
        "giro": {
            "quando": iso(ora),
            "prossimo": iso(ora + timedelta(minutes=ogni_minuti())),
            "feed_ok": sum(e["ok"] for e in esiti_feed),
            "feed_tot": len(esiti_feed),
            "pagine_ok": sum(e["ok"] for e in esiti_pagine),
            "pagine_tot": len(esiti_pagine),
            "nuove": len(nuove),
            "notifiche": mandate,
            "primo": primo_giro,
            "notifiche_attive": bool(os.environ.get("NTFY_TOPIC", "").strip()),
        },
        "urgenti": [per_la_pagina(n) for n in notizie if n["urgente"]][:30],
        "notizie": [per_la_pagina(n) for n in notizie][:200],
        "biglietti": fonti.get("biglietti", {}),
        "storia": fonti.get("storia", []),
        "controlli": {"feed": esiti_feed, "pagine": esiti_pagine},
    }


# ---------------------------------------------------------------- file

def salva_json(percorso: Path, dati) -> None:
    percorso.parent.mkdir(parents=True, exist_ok=True)
    temporaneo = percorso.with_name(percorso.name + ".tmp")
    with open(temporaneo, "w", encoding="utf-8", newline="\n") as f:
        json.dump(dati, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(temporaneo, percorso)


def carica_stato() -> dict:
    try:
        with open(FILE_STATO, encoding="utf-8") as f:
            stato = json.load(f)
        if not isinstance(stato, dict):
            raise ValueError("lo stato non è un oggetto")
        return stato
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as errore:
        rotto = FILE_STATO.with_name(f"stato-rotto-{adesso():%Y%m%d-%H%M}.json")
        try:
            FILE_STATO.replace(rotto)
        except OSError:
            pass
        print(f"Stato illeggibile ({errore}): riparto da capo senza notifiche, copia in {rotto.name}")
        return {}


def main(argomenti=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    parser = argparse.ArgumentParser(description="Controllo delle notizie sul film «Magari un'altra volta».")
    parser.add_argument("--senza-notifiche", action="store_true",
                        help="scrive a schermo le notifiche invece di mandarle")
    parser.add_argument("--prova-notifica", action="store_true", help="manda solo la notifica di prova")
    args = parser.parse_args(argomenti)
    pagina_url = os.environ.get("PAGINA_URL", "").strip()
    if args.prova_notifica:
        if not args.senza_notifiche and not os.environ.get("NTFY_TOPIC", "").strip():
            print("Manca NTFY_TOPIC: la notifica di prova non può partire.")
            return 1
        ok = manda_notifica(pacchetto_prova(pagina_url), args.senza_notifiche)
        print("Notifica di prova:", "partita" if ok else "NON partita")
        return 0 if ok else 1
    with open(FILE_FONTI, encoding="utf-8") as f:
        fonti = json.load(f)
    stato = carica_stato()
    pagina, riassunto = giro(fonti, stato, args.senza_notifiche, pagina_url)
    salva_json(FILE_STATO, stato)
    salva_json(FILE_PAGINA, pagina)
    print(riassunto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
