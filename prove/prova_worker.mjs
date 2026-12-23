// Prova senza rete del Worker (worker/worker.js): GitHub e ntfy sono finti, nessuna chiamata vera.
// Si lancia dalla cartella dell'app con:  node prove/prova_worker.mjs
// Esce con 0 se tutto torna, con 1 e l'elenco degli errori se qualcosa non torna.
import { readFile } from "node:fs/promises";

const codice = await readFile(new URL("../worker/worker.js", import.meta.url), "utf8");
const W = await import("data:text/javascript," + encodeURIComponent(codice));

const ADESSO = Date.parse("2026-12-10T21:00:00+01:00");
const MINUTO = 60000;
const GETTONE = "gettone-finto-123";
const ARGOMENTO = "argomento-finto";
const ENV = { GITHUB_TOKEN: GETTONE, NTFY_TOPIC: ARGOMENTO };
const errori = [];

function controlla(condizione, descrizione) {
  console.log((condizione ? "ok    " : "SBAGLIA ") + descrizione);
  if (!condizione) errori.push(descrizione);
}

// un giro come lo descrive GitHub: partito minutiFa minuti fa, finito un minuto dopo
function giroGitHub(minutiFa, stato = "completed", conclusione = "success") {
  return {
    status: stato,
    conclusion: stato === "completed" ? conclusione : null,
    created_at: new Date(ADESSO - minutiFa * MINUTO).toISOString(),
    updated_at: new Date(ADESSO - (minutiFa - 1) * MINUTO).toISOString(),
  };
}

function finto(r) {
  const chiamate = [];
  const chiama = async (url, opzioni = {}) => {
    chiamate.push({ url, metodo: opzioni.method || "GET", intestazioni: opzioni.headers || {}, corpo: opzioni.body });
    if (url.endsWith("/dispatches")) {
      if (r.avvio === "rete") throw new TypeError("rete giù");
      return new Response(null, { status: r.avvio });
    }
    if (url.includes("/runs?")) {
      if (r.giri.codice !== 200) return new Response("{}", { status: r.giri.codice });
      return new Response(JSON.stringify({ workflow_runs: r.giri.lista }), { status: 200 });
    }
    if (url.includes("/json?poll=1")) {
      return new Response((r.ntfyLetti || []).map((m) => JSON.stringify(m)).join("\n"), { status: 200 });
    }
    if (url === "https://ntfy.sh/") return new Response("{}", { status: 200 });
    throw new Error("indirizzo inatteso: " + url);
  };
  return { chiama, chiamate };
}

async function prova(env, risposte) {
  const f = finto(risposte);
  const righe = [];
  const scrivi = console.log;
  console.log = (...parti) => righe.push(parti.join(" "));
  let esito = null;
  let eccezione = null;
  try {
    esito = await W.giro(env, { adesso: () => ADESSO, chiama: f.chiama, aspetta: async () => {} });
  } catch (e) {
    eccezione = e;
  } finally {
    console.log = scrivi;
  }
  const avvisi = f.chiamate.filter((c) => c.url === "https://ntfy.sh/").map((c) => JSON.parse(c.corpo));
  return { esito, chiamate: f.chiamate, righe, avvisi, eccezione };
}

// 1. tutto bene: il giro parte, l'ultimo riuscito è di 4 minuti fa
let t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: [giroGitHub(0.2, "in_progress"), giroGitHub(5)] } });
controlla(t.esito.problema === null && t.avvisi.length === 0 && !t.eccezione, "tutto bene: il giro parte e nessun avviso");
const avvio = t.chiamate[0];
controlla(avvio.metodo === "POST" && avvio.url ===
  "https://api.github.com/repos/L0AM0/magari-un-altra-volta/actions/workflows/controlla.yml/dispatches",
  "chiede il giro al workflow controlla.yml del repository del film");
const corpo = JSON.parse(avvio.corpo);
controlla(corpo.ref === "main" && corpo.inputs.ogni_minuti === "5" && !("prova_notifica" in corpo.inputs),
  "ramo main, ogni_minuti 5, niente notifica di prova");
const aGitHub = t.chiamate.filter((c) => c.url.startsWith("https://api.github.com/"));
controlla(aGitHub.length === 2 && aGitHub.every((c) => c.intestazioni["User-Agent"] === "magari-un-altra-volta-worker"
  && c.intestazioni.Authorization === `Bearer ${GETTONE}`),
  "le due chiamate a GitHub hanno il nome del programma e il gettone");
controlla(t.righe.length === 1 && !t.righe[0].includes(GETTONE) && !t.righe[0].includes(ARGOMENTO),
  "il registro scrive una riga, senza gettone e senza argomento");

// 2. primo avvio: l'ultimo riuscito è di 9 ore fa, ma il giro appena chiesto è già in coda
t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: [giroGitHub(0.2, "queued"), giroGitHub(540)] } });
controlla(t.esito.problema === null && t.avvisi.length === 0,
  "primo avvio: ultimo giro riuscito di 9 ore fa, ma quello nuovo è in coda: nessun avviso");

// 3. GitHub accetta ma nessun giro riesce e nessuno è in corso: avviso della sentinella
t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: [giroGitHub(40)] }, ntfyLetti: [] });
const lettura = t.chiamate.find((c) => c.url.includes("/json?poll=1"));
controlla(lettura && lettura.url ===
  `https://ntfy.sh/${ARGOMENTO}/json?poll=1&since=${ADESSO / 1000 - 6 * 3600}&tags=sentinella`,
  "prima di avvisare guarda su ntfy gli avvisi della sentinella delle ultime 6 ore");
const a = t.avvisi[0] || {};
controlla(t.avvisi.length === 1 && a.topic === ARGOMENTO && a.title === "Il controllo del film è fermo"
  && a.tags.includes("sentinella") && a.message.startsWith("Da 39 minuti nessun giro")
  && a.click === "https://l0am0.github.io/magari-un-altra-volta/" && !("priority" in a),
  `fermo da 39 minuti: un avviso normale, con il link alla pagina («${(a.message || "").slice(0, 45)}…»)`);

// 4. stesso guasto, avviso già mandato nelle ultime 6 ore: niente doppione
t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: [giroGitHub(40)] },
  ntfyLetti: [{ event: "open" }, { event: "message", tags: ["warning", "sentinella"], title: "Il controllo del film è fermo" }] });
controlla(t.avvisi.length === 0 && t.esito.avviso === "già mandato nelle ultime 6 ore",
  "guasto che continua: nessun secondo avviso entro 6 ore");

// 5. se ntfy ignorasse il filtro e desse anche le notizie, l'avviso parte lo stesso
t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: [giroGitHub(40)] },
  ntfyLetti: [{ event: "message", tags: ["ticket"], title: "Prevendita" }] });
controlla(t.avvisi.length === 1, "una notizia senza il segno «sentinella» non zittisce l'avviso");

// 6. gettone scaduto: GitHub risponde 401 a tutte e due le chiamate
t = await prova(ENV, { avvio: 401, giri: { codice: 401 } });
controlla(t.avvisi.length === 1 && t.avvisi[0].message.includes("codice 401") && t.avvisi[0].message.includes("gettone"),
  "gettone scaduto: avviso subito, con il codice 401");

// 7. intoppo che passa da solo: rete giù per l'avvio, GitHub 502 per l'elenco
t = await prova(ENV, { avvio: "rete", giri: { codice: 502 } });
controlla(t.esito.problema === null && t.avvisi.length === 0 && !t.eccezione,
  "rete giù e GitHub 502: nessun avviso, si riprova fra 5 minuti");

// 8. fermo da 3 ore: il messaggio parla di ore
t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: [giroGitHub(181)] } });
controlla(t.avvisi.length === 1 && t.avvisi[0].message.startsWith("Da circa 3 ore"), "fermo da 3 ore: «Da circa 3 ore»");

// 9. gli ultimi 10 giri tutti falliti
t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: Array.from({ length: 10 }, (_, i) => giroGitHub(50 + i * 5, "completed", "failure")) } });
controlla(t.avvisi.length === 1 && t.avvisi[0].message.startsWith("Fra gli ultimi 10 giri"), "dieci giri falliti di fila: avviso");

// 10. manca il gettone fra i segreti: avviso, e nessuna chiamata a GitHub
t = await prova({ NTFY_TOPIC: ARGOMENTO }, { avvio: 204, giri: { codice: 200, lista: [] } });
controlla(t.avvisi.length === 1 && t.avvisi[0].message.includes("GITHUB_TOKEN")
  && !t.chiamate.some((c) => c.url.startsWith("https://api.github.com/")),
  "senza il segreto GITHUB_TOKEN: avviso e nessuna chiamata a GitHub");

// 11. manca l'argomento ntfy: il guasto si scrive nel registro, senza errori
t = await prova({ GITHUB_TOKEN: GETTONE }, { avvio: 401, giri: { codice: 401 } });
controlla(!t.eccezione && t.avvisi.length === 0 && t.esito.problema !== null,
  "senza il segreto NTFY_TOPIC: niente avviso, il guasto resta nel registro");

// 12. chi apre l'indirizzo del Worker non fa partire niente
const pagina = await W.default.fetch(new Request("https://esempio.workers.dev/"), ENV, {});
controlla(pagina.status === 404, "l'indirizzo del Worker risponde 404 e non fa partire giri");

// 13. dal 23 dicembre 2026: giri che partono e non finiscono mai bene. Ce n'è sempre uno in corso, e prima bastava a tacere
const inCoda = (quanti, riuscito) => [...Array.from({ length: quanti }, (_, i) => giroGitHub(i * 5, "in_progress", null)), giroGitHub(riuscito)];
t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: inCoda(8, 40) } });
controlla(t.avvisi.length === 1, "otto giri partiti e nessuno riuscito da 40 minuti: avviso, anche se uno è in corso");
t = await prova(ENV, { avvio: 204, giri: { codice: 200, lista: inCoda(3, 40) } });
controlla(t.avvisi.length === 0, "tre giri in corso dopo l'ultimo riuscito: nessun avviso");

console.log(`\n${errori.length} errori`);
process.exit(errori.length ? 1 : 0);
