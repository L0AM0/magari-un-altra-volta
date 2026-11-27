# Notizie del film «Magari un'altra volta»

Pagina personale e non ufficiale. Segue solo il film di Aldo, Giovanni e Giacomo (Medusa Film, in sala dal 28 gennaio 2027 secondo le notizie di luglio 2026): data d'uscita, trailer, anteprime e incontri con il trio, biglietti. Ogni notizia porta la fonte, il giorno in cui è uscita (con l'ora, quando la fonte la dà) e l'ora in cui l'app l'ha trovata.

Al 27 novembre 2026 la pianificazione ogni 30 minuti e la pagina su GitHub Pages non sono ancora accese.

## Come funziona

- Ogni 30 minuti GitHub Actions lancia `controlla.py`. Lo script legge 13 fonti (Google News, Bing News, i canali YouTube di Medusa e del trio, BadTaste, Movieplayer, Cinefilos) e sorveglia 6 pagine (notizie e scheda del film di Medusa, The Space Cinema, ComingSoon, MYmovies, sito del trio).
- Non usa intelligenza artificiale e non installa niente: solo la libreria standard di Python.
- Notifiche con ntfy: subito per anteprime, incontri, biglietti e cambi di data; le altre notizie in un riepilogo dopo le 20. Il primo giro fa solo da partenza e non manda niente.
- La memoria sta in `stato/stato.json`, salvata dal workflow. La pagina sta in `docs/` ed è pubblicata su GitHub Pages; i dati (`docs/notizie.json`) li scrive lo script a ogni giro.

## File

| File | A che cosa serve |
|---|---|
| `controlla.py` | lo script del controllo |
| `fonti.json` | fonti, pagine sorvegliate, parole delle regole, biglietti, anteprime dei film passati |
| `docs/index.html` | la pagina da aprire dal telefono |
| `.github/workflows/controlla.yml` | la pianificazione ogni 30 minuti (si carica quando si accende) |
| `prove/prova_giro.py` | prova senza rete delle regole e delle notifiche |
| `strumenti/icone.py` | disegna le icone (serve Pillow, una volta sola) |

## Sul computer

```
py -3.12 controlla.py --senza-notifiche
py -3.12 prove/prova_giro.py
py -3.12 -m http.server 8765 --directory docs
```

Il segreto `NTFY_TOPIC` (il nome dell'argomento ntfy) sta solo nei segreti del repository, mai nei file.
