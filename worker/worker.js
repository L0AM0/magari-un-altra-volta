// Worker di Cloudflare del controllo del film «Magari un'altra volta» (la strategia E, scelta il 2 dicembre 2026).
//
// Ogni 5 minuti fa partire il giro del controllo su GitHub, poi guarda come vanno i giri.
// Sentinella: se GitHub rifiuta il gettone, o se da 30 minuti nessun giro è riuscito e nessuno è in corso
// (o ne sono già partiti 6 senza che nessuno riesca), manda un avviso su ntfy. Finché il guasto resta, ripete l'avviso al massimo una volta ogni 6 ore.
// Se si ferma Cloudflare stesso, questo Worker non può avvisare: sotto resta la pianificazione di GitHub,
// ogni 30 minuti sulla carta e a volte con ore di ritardo. La pagina segna «Controllo in ritardo»
// solo quando anche quella tarda, quindi da sola non dice che il Worker è fermo.
//
// I due segreti stanno nelle impostazioni del Worker, mai in questo file:
//   GITHUB_TOKEN  il gettone fine-grained: solo questo repository, Actions in lettura e scrittura
//   NTFY_TOPIC    l'argomento ntfy delle notizie del film
// Prova senza rete: dalla cartella dell'app, node prove/prova_worker.mjs

const REPO = "L0AM0/magari-un-altra-volta";
const WORKFLOW = "controlla.yml";
const PAGINA = "https://l0am0.github.io/magari-un-altra-volta/";
const NOME = "magari-un-altra-volta-worker"; // GitHub rifiuta le chiamate senza User-Agent: è il nome del programma
const OGNI_MINUTI = 5;
const FERMO_DOPO_MINUTI = 30;
const RIPETI_AVVISO_ORE = 6;
const ATTESA_SECONDI = 20; // il tempo perché il giro appena chiesto compaia nell'elenco di GitHub
const API = "https://api.github.com";
const NTFY = "https://ntfy.sh";
const RIFIUTI = new Set([401, 403, 404, 422]); // risposte che non passano da sole: gettone, permessi, workflow

function intestazioniGitHub(env) {
  return {
    Authorization: `Bearer ${env.GITHUB_TOKEN}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": NOME,
  };
}

// Chiede a GitHub di far partire il giro. GitHub risponde 204 se l'ha accettato.
export async function avviaGiro(env, chiama) {
  const risposta = await chiama(`${API}/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
    method: "POST",
    headers: { ...intestazioniGitHub(env), "Content-Type": "application/json" },
    body: JSON.stringify({ ref: "main", inputs: { ogni_minuti: String(OGNI_MINUTI) } }),
  });
  return risposta.status;
}

// Gli ultimi 10 giri: quando è finito l'ultimo riuscito, e se uno partito da poco non è ancora finito.
export async function leggiGiri(env, chiama, adesso) {
  const risposta = await chiama(
    `${API}/repos/${REPO}/actions/workflows/${WORKFLOW}/runs?per_page=10&exclude_pull_requests=true`,
    { headers: intestazioniGitHub(env) },
  );
  if (risposta.status !== 200) return { codice: risposta.status };
  const giri = (await risposta.json()).workflow_runs || [];
  const riuscito = giri.find((g) => g.conclusion === "success");
  const inCorso = giri.some((g) => g.status !== "completed" && adesso - Date.parse(g.created_at) < 10 * 60000);
  const chiestiDopo = riuscito ? giri.indexOf(riuscito) : giri.length; // giri chiesti dopo l'ultimo riuscito
  return { codice: 200, riuscitoAlle: riuscito ? Date.parse(riuscito.updated_at) : null, inCorso, chiestiDopo };
}

// Che cosa non va, in parole semplici; null se va tutto bene o se è un intoppo che passa da solo.
export function problema(codiceAvvio, giri, adesso) {
  const rifiuto = [codiceAvvio, giri.codice].find((codice) => RIFIUTI.has(codice));
  if (rifiuto) return `GitHub rifiuta il Worker (codice ${rifiuto}): il gettone può essere scaduto o sbagliato.`;
  if (giri.codice !== 200 || (giri.inCorso && giri.chiestiDopo < 6)) return null;
  if (giri.riuscitoAlle === null) return "Fra gli ultimi 10 giri del controllo nessuno è riuscito.";
  const minuti = Math.floor((adesso - giri.riuscitoAlle) / 60000);
  if (minuti < FERMO_DOPO_MINUTI) return null;
  if (minuti >= 120) return `Da circa ${Math.round(minuti / 60)} ore nessun giro del controllo è riuscito.`;
  return `Da ${minuti} minuti nessun giro del controllo è riuscito.`;
}

// Un avviso della sentinella è già partito nelle ultime 6 ore? ntfy.sh tiene i messaggi 12 ore.
export async function giaAvvisato(env, chiama, adesso) {
  const da = Math.floor(adesso / 1000) - RIPETI_AVVISO_ORE * 3600;
  const risposta = await chiama(
    `${NTFY}/${encodeURIComponent(env.NTFY_TOPIC)}/json?poll=1&since=${da}&tags=sentinella`,
    { headers: { "User-Agent": NOME } },
  );
  if (risposta.status !== 200) return false;
  // il filtro tags lo fa ntfy; si ricontrolla qui, così un server che lo ignora non zittisce gli avvisi
  return (await risposta.text()).split("\n").some((riga) => {
    try {
      const messaggio = JSON.parse(riga);
      return messaggio.event === "message" && (messaggio.tags || []).includes("sentinella");
    } catch {
      return false;
    }
  });
}

export async function avvisa(env, motivo, chiama) {
  const risposta = await chiama(`${NTFY}/`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "User-Agent": NOME },
    body: JSON.stringify({
      topic: env.NTFY_TOPIC,
      title: "Il controllo del film è fermo",
      message: `${motivo} Intanto resta solo il controllo lento di GitHub, anche con ore di ritardo: scrivilo a Claude.`,
      tags: ["warning", "sentinella"],
      click: PAGINA,
    }),
  });
  return risposta.status;
}

export async function giro(env, {
  adesso = () => Date.now(),
  chiama = fetch,
  aspetta = (ms) => new Promise((fatto) => setTimeout(fatto, ms)),
} = {}) {
  const esito = { avvio: null, giri: null, problema: null, avviso: null };
  if (!env.GITHUB_TOKEN) {
    esito.problema = "Nel Worker manca il segreto GITHUB_TOKEN.";
  } else {
    try {
      esito.avvio = await avviaGiro(env, chiama);
    } catch {
      esito.avvio = "rete";
    }
    await aspetta(ATTESA_SECONDI * 1000);
    try {
      esito.giri = await leggiGiri(env, chiama, adesso());
    } catch {
      esito.giri = { codice: "rete" };
    }
    esito.problema = problema(esito.avvio, esito.giri, adesso());
  }
  if (esito.problema && env.NTFY_TOPIC) {
    try {
      esito.avviso = (await giaAvvisato(env, chiama, adesso()))
        ? "già mandato nelle ultime 6 ore"
        : await avvisa(env, esito.problema, chiama);
    } catch {
      esito.avviso = "rete";
    }
  }
  console.log(JSON.stringify(esito)); // senza gettone e senza argomento
  return esito;
}

export default {
  async scheduled(controller, env, ctx) {
    const esito = await giro(env);
    // un guasto segna l'esecuzione come fallita fra gli eventi del Cron Trigger, dove si vede
    if (esito.problema) throw new Error(esito.problema);
  },
  async fetch() {
    return new Response("Questo Worker fa partire il controllo del film ogni 5 minuti: qui non c'è niente da vedere.\n", {
      status: 404,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  },
};
