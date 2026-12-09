# Notizie del film «Magari un'altra volta»

Pagina personale e non ufficiale. Segue solo il film di Aldo, Giovanni e Giacomo (Medusa Film, in sala dal 28 gennaio 2027 secondo le notizie di luglio 2026): data d'uscita, trailer, anteprime e incontri con il trio, biglietti. Ogni notizia porta la fonte, il giorno in cui è uscita (con l'ora, quando la fonte la dà) e l'ora in cui l'app l'ha trovata.

La pagina per il telefono: https://l0am0.github.io/magari-un-altra-volta/

## Come funziona

- Ogni 5 minuti un Worker di Cloudflare (`worker/worker.js`) fa partire GitHub Actions, che lancia `controlla.py`; sotto resta la pianificazione di GitHub, ai minuti 7 e 37 di ogni ora, che però arriva anche con ore di ritardo. Lo script legge 15 fonti e sorveglia 5 pagine (notizie e scheda del film di Medusa, ComingSoon, MYmovies, sito del trio). Le fonti: tre ricerche di Bing News (titolo e trio, anteprime e incontri, biglietti e prevendita), BadTaste, Movieplayer, Cinefilos e, dal 9 dicembre 2026, nove giornali (ANSA, Sky TG24, TGCom24, la Repubblica, TV Sorrisi e Canzoni, ScreenWeek, Everyeye Cinema, ComingSoon, Adnkronos). The Space Cinema e UCI non si lasciano leggere dai computer di GitHub.
- Prima di leggere un sito lo script guarda il suo robots.txt, una volta al giorno, e salta gli indirizzi che vieta ai programmi. Per questo dal 9 dicembre 2026 non legge più Google News (`/rss/search` vietato) né i feed di YouTube (`/feeds/videos.xml` vietato). Lo script sa leggere i canali YouTube con la YouTube Data API v3 e la chiave `YOUTUBE_API_KEY`, ma dal 9 dicembre 2026 i due canali stanno in `feed_tolti`: la chiave non c'è, per scelta. In Bing News «OR» funziona solo fra parentesi. Una fonte nuova, alla prima lettura, fa da partenza e non manda notifiche per gli articoli di prima.
- Due sentinelle avvisano sul telefono: quella del Worker, se il controllo non riesce da più di 30 minuti; quella di GitHub, nei giri pianificati, se il Worker non fa partire un giro da più di un'ora (con almeno 20 giri del Worker nell'ultima settimana).
- Non usa intelligenza artificiale e non installa niente: solo la libreria standard di Python.
- Notifiche con ntfy: subito per anteprime, incontri, biglietti e cambi di data; le altre notizie in un riepilogo dopo le 20. Il primo giro fa solo da partenza e non manda niente.
- La memoria sta in `stato/stato.json`, salvata dal workflow. La pagina sta in `docs/` ed è pubblicata su GitHub Pages; i dati (`docs/notizie.json`) li scrive lo script a ogni giro.

## File

| File | A che cosa serve |
|---|---|
| `controlla.py` | lo script del controllo |
| `fonti.json` | fonti, pagine sorvegliate, parole delle regole, biglietti, anteprime dei film passati |
| `docs/index.html` | la pagina da aprire dal telefono |
| `.github/workflows/controlla.yml` | il giro su GitHub Actions: lo fa partire il Worker, sotto c'è la pianificazione di GitHub |
| `worker/worker.js` | il Worker di Cloudflare: fa partire il giro ogni 5 minuti, con la sua sentinella |
| `prove/prova_giro.py` | prova senza rete delle regole, delle notifiche, del robots.txt, di YouTube e della seconda sentinella |
| `prove/prova_worker.mjs` | prova senza rete del Worker (`node prove/prova_worker.mjs`) |
| `strumenti/icone.py` | disegna le icone (serve Pillow, una volta sola) |

## Sul computer

```
py -3.12 controlla.py --senza-notifiche
py -3.12 prove/prova_giro.py
py -3.12 -m http.server 8765 --directory docs
```

Il segreto `NTFY_TOPIC` (il nome dell'argomento ntfy) sta solo nei segreti del repository, mai nei file. Lo stesso varrebbe per `YOUTUBE_API_KEY`, la chiave della YouTube Data API, che oggi non c'è.
