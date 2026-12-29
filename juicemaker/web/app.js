// Interface de Juice Maker. Aucune dépendance : tout doit marcher hors connexion.

const JETON = location.hash.slice(1) || sessionStorage.getItem("jeton") || "";
sessionStorage.setItem("jeton", JETON);
history.replaceState(null, "", "/");

const $ = (id) => document.getElementById(id);
const racineApp = $("app");
let native = false;
let preferences = {};
let ouverte = null; // { id, detail, entree, lignes, depuis, ... } : l'app affichée
const cadres = new Map(); // les pages intégrées restent en vie quand on revient à l'accueil

// ------------------------------------------------------------------ utilitaires

function h(balise, attributs = {}, ...enfants) {
  const el = document.createElement(balise);
  for (const [cle, valeur] of Object.entries(attributs || {})) {
    if (valeur === null || valeur === undefined || valeur === false) continue;
    if (cle.startsWith("on")) el.addEventListener(cle.slice(2), valeur);
    else if (cle === "style") for (const [p, v] of Object.entries(valeur)) el.style.setProperty(p, v);
    else if (["value", "checked", "disabled", "hidden", "open", "selected"].includes(cle)) el[cle] = valeur;
    else el.setAttribute(cle, valeur === true ? "" : valeur);
  }
  el.append(...enfants.flat(3).filter((e) => e !== null && e !== undefined && e !== false && e !== ""));
  return el;
}

async function api(chemin, corps, brut = false) {
  const options = { headers: { "X-Juice": JETON } };
  if (corps !== undefined) Object.assign(options, { method: "POST", body: brut ? corps : JSON.stringify(corps) });
  let reponse;
  try {
    reponse = await fetch("/api/" + chemin, options);
  } catch {
    throw new Error("Juice Maker ne répond plus. Ferme la fenêtre et rouvre-le.");
  }
  const donnees = await reponse.json().catch(() => ({ erreur: "Juice Maker a reçu une réponse illisible. Réessaie." }));
  if (!reponse.ok) throw new Error(donnees.erreur || "Quelque chose s'est mal passé.");
  return donnees;
}

function avis(message) {
  const el = h("div", {}, message);
  $("avis").append(el);
  setTimeout(() => el.remove(), 6000);
}

/** Enveloppe une action : les erreurs s'affichent au lieu de se perdre. */
const action = (f) => async (...args) => {
  try { return await f(...args); } catch (e) { avis(e.message); }
};

const urlApp = (id, suite) => `apps/${encodeURIComponent(id)}${suite ? "/" + suite : ""}`;
const lienFichier = (id, chemin) => `/api/${urlApp(id, "fichier")}?chemin=${encodeURIComponent(chemin)}&jeton=${JETON}`;

function dialogue(classe, titre, ...contenu) {
  const d = $("dialogue");
  d.className = classe;
  d.replaceChildren(h("h2", {}, titre), ...contenu);
  d.showModal();
  return d;
}
$("dialogue").addEventListener("click", (e) => { if (e.target === $("dialogue")) $("dialogue").close(); });

// ------------------------------------------------------------------ cubes

function initiales(nom) {
  const mots = nom.split(/\s+|(?<=[a-z])(?=[A-Z])/).filter(Boolean);
  return ((mots[0]?.[0] || "?") + (mots[1]?.[0] || mots[0]?.[1] || "")).toUpperCase();
}

function boite(app) {
  const embleme = h("span", { class: "embleme" });
  if (app.icone) {
    const img = h("img", { src: `/api/${urlApp(app.id, "icone")}?jeton=${JETON}`, alt: "" });
    img.addEventListener("error", () => embleme.replaceChildren(initiales(app.nom)));
    embleme.append(img);
  } else embleme.append(initiales(app.nom));
  return h("span", { class: "boite", "aria-hidden": "true" },
    h("span", { class: "face dessus" }), h("span", { class: "face cote" }),
    h("span", { class: "face avant" },
      h("span", { class: "liquide" }),
      app.actives?.length ? h("span", { class: "bulles" }, h("i"), h("i"), h("i")) : null,
      embleme));
}

function classesCube(app) {
  const etat = { installation: "remplissage", prete: "plein-de-jus", echec: "en-panne" }[app.etat];
  return `cube jus-${app.couleur} ${etat}`;
}

const niveau = (app) => (app.etat === "installation" ? app.progression : app.etat === "prete" ? 100 : 0);

function statut(app) {
  if (app.etat === "installation") return [`${app.etape || "Installation"}…`, ""];
  if (app.etat === "echec") return ["Installation à revoir", "a-revoir"];
  if (app.actives.length) return ["En marche", "actif"];
  return [app.cadre, ""];
}

const signatures = new Map();

function dessinerAccueil(apps) {
  const grille = $("grille");
  $("vide").hidden = apps.length > 0;
  $("titre-apps").hidden = !apps.length;
  const presents = new Set(apps.map((a) => a.id));
  for (const el of [...grille.children]) {
    if (el.dataset.id && !presents.has(el.dataset.id)) { el.remove(); signatures.delete(el.dataset.id); }
  }
  for (const app of apps) {
    let el = [...grille.children].find((e) => e.dataset.id === app.id);
    const signature = JSON.stringify([app.nom, app.couleur, app.etat, app.actives.length > 0, app.icone]);
    if (!el) {
      el = h("button", { onclick: () => ouvrir(app.id) });
      el.dataset.id = app.id;
      grille.append(el);
    }
    // On ne redessine le cube que s'il change, pour ne pas interrompre l'animation du liquide.
    if (signatures.get(app.id) !== signature) {
      signatures.set(app.id, signature);
      el.className = classesCube(app);
      el.replaceChildren(boite(app), h("span", { class: "nom" }, app.nom), h("span", { class: "statut" }));
    }
    el.style.setProperty("--niveau", niveau(app));
    el.title = app.description;
    const [texte, classe] = statut(app);
    el.lastChild.textContent = texte;
    el.lastChild.className = "statut " + classe;
  }
}

async function actualiserAccueil() {
  const donnees = await api("apps");
  native = donnees.native;
  preferences = donnees.preferences;
  dessinerAccueil(donnees.apps);
  if (!$("maj").disabled) $("maj").hidden = !donnees.mise_a_jour.version;
  $("maj").textContent = $("maj").disabled ? "Mise à jour…" : `Mettre à jour (${donnees.mise_a_jour.version})`;
  $("maj").onclick = () => mettreAJour(donnees.mise_a_jour.version, donnees.apps.filter((a) => a.actives.length || a.etat === "installation"));
  actualiserFiches(donnees.apps);
  dessinerEpingles(donnees.apps);
  return donnees.apps;
}

/** Le Setup est déjà téléchargé. Sans ce bouton, il s'installe à la prochaine ouverture. */
function mettreAJour(version, occupees) {
  const d = dialogue("", `Passer à la version ${version}`,
    h("p", {}, "Juice Maker se ferme, s'installe, puis se rouvre tout seul. Tes apps et tes réglages restent."),
    occupees.length > 0 && h("p", {}, `Ça va arrêter : ${occupees.map((a) => a.nom).join(", ")}.`),
    h("div", { class: "actions" },
      h("button", { class: "bouton", onclick: () => d.close() }, "Plus tard"),
      h("button", { class: "bouton jus", onclick: action(async () => {
        await api("mettre-a-jour", {});
        $("maj").disabled = true;
        d.close();
      }) }, "Mettre à jour")));
}

// ------------------------------------------------------------------ ajout d'un projet

const envoyerZips = action(async (fichiers) => {
  const zips = [...fichiers].filter((f) => /\.zip$/i.test(f.name));
  if (!zips.length) throw new Error("Il me faut un fichier .zip (bouton Code, puis Download ZIP sur GitHub).");
  fermerRecherche();
  allerAccueil();
  for (const zip of zips) {
    avis(`J'ouvre ${zip.name}…`);
    await action(() => api("importer?nom=" + encodeURIComponent(zip.name), zip, true))();
    await actualiserAccueil();
  }
});

$("ajouter").onclick = () => $("fichier-zip").click();
$("fichier-zip").onchange = (e) => { envoyerZips(e.target.files); e.target.value = ""; };

const contientFichiers = (e) => e.dataTransfer?.types.includes("Files");
let survols = 0;
const surChamp = (e) => e.target.closest?.(".depose");
addEventListener("dragenter", (e) => { if (contientFichiers(e)) { e.preventDefault(); survols++; $("survol").hidden = !!document.querySelector(".atelier"); } });
addEventListener("dragleave", (e) => { if (contientFichiers(e) && --survols <= 0) { survols = 0; $("survol").hidden = true; } });
addEventListener("dragover", (e) => { if (contientFichiers(e)) e.preventDefault(); });
addEventListener("drop", (e) => {
  if (!contientFichiers(e)) return;
  e.preventDefault();
  survols = 0;
  $("survol").hidden = true;
  if (!surChamp(e)) envoyerZips(e.dataTransfer.files);
});

// ------------------------------------------------------------------ recherche sur GitHub

const THEMES = ["Créer des images", "Retoucher des photos", "Monter une vidéo", "Télécharger des vidéos", "Changer ma voix",
  "Sous-titres", "Musique", "Discuter avec une IA", "PDF", "Jeux", "Prendre des notes", "Nettoyer mon PC", "3D"];
$("themes").append(...THEMES.map((t) => h("button", { type: "button", onclick: () => { $("requete").value = t; chercher(); } }, t)));

// ------------------------------------------------------------------ grands projets épinglés

let epingles = null, epinglesReplies = false;
try { epinglesReplies = localStorage.getItem("epingles") === "replies"; } catch { /* stockage refusé */ }

/** Visibles avant toute recherche. On ne les dessine qu'une fois ; ensuite, seuls les boutons changent. */
async function dessinerEpingles(apps) {
  if (!epingles) {
    epingles = [];
    epingles = await api("epingles");
    const tuile = (e) => {
      const f = { ...e, nom: e.nom };
      const bouton = h("button", { class: "bouton", onclick: () => actionDepot(f) });
      Object.assign(e, { f, bouton });
      return h("article", { class: `epingle jus-${e.couleur}` }, h("img", { src: `/emblemes/${e.cle}.svg`, alt: "", width: 46, height: 46 }),
        h("div", {}, h("h3", {}, h("button", { onclick: () => (f.app ? ouvrir(f.app) : pageDepot(f)), title: f.phrase }, e.nom), e.etoiles > 0 && h("small", { title: `Environ ${e.etoiles} 000 étoiles sur GitHub` }, `★ ${e.etoiles} k`)), h("p", {}, e.phrase)), bouton);
    };
    const replier = h("button", { class: "lien", onclick: () => {
      epinglesReplies = !epinglesReplies;
      try { localStorage.setItem("epingles", epinglesReplies ? "replies" : ""); } catch { /* stockage refusé */ }
      surEtat();
    } });
    const groupe = (titre, phrase, cle) => h("div", { class: "groupe" }, h("div", { class: "entete-groupe" }, h("h2", {}, titre), h("p", {}, phrase), cle === "mesure" && replier), h("div", { class: "epingles" }, epingles.filter((e) => e.groupe === cle).map(tuile)));
    const groupes = [groupe("Les grands de GitHub, avec leur interface sur mesure", "Tes fichiers sont rangés dans l'app, dossier par dossier.", "mesure"),
      groupe("Les apps les plus étoilées", "Celles que GitHub préfère.", "etoiles"), groupe("Les plus impressionnantes", "À essayer juste pour voir.", "epatant"),
      groupe("Autres grands logiciels", "Avec leur propre fenêtre, installés sans rien régler.", "autres")];
    const surEtat = () => {
      groupes[0].lastChild.hidden = epinglesReplies;
      groupes.slice(1).forEach((g) => { g.hidden = epinglesReplies; });
      replier.textContent = epinglesReplies ? "Montrer" : "Réduire";
      replier.setAttribute("aria-expanded", String(!epinglesReplies));
    };
    surEtat();
    $("epingles").replaceChildren(...groupes);
    $("epingles").hidden = false;
  }
  for (const { f, bouton, sur_mesure } of epingles) {
    if (!bouton) continue;
    const app = apps.find((a) => a.depot.toLowerCase() === f.depot.toLowerCase()), ancienne = sur_mesure && app && !app.sur_mesure;
    if (app && !ancienne) envois.delete(f.depot);
    f.app = ancienne ? "" : app?.id || "";
    etatBouton(bouton, ancienne && !envois.has(f.depot) ? undefined : f.app ? app : envois.get(f.depot));
    if (ancienne && !envois.has(f.depot)) bouton.textContent = "Nouvelle interface";
    bouton.classList.toggle("jus", !!f.app && app.etat === "prete");
  }
}

let quete = null; // { texte, tri, page, fiches, numero }
let numeroQuete = 0;
const envois = new Map(); // dépôt -> app en cours d'installation

function fermerRecherche() {
  quete = null;
  $("requete").value = "";
  $("resultats").hidden = true;
  $("mes-apps").hidden = false;
}
$("logo").onclick = fermerRecherche;
$("recherche").onsubmit = (e) => { e.preventDefault(); chercher(); };
$("requete").oninput = () => { if (!$("requete").value) fermerRecherche(); };

const nombre = (n) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(".", ",").replace(",0", "")} k` : String(n));

async function chercher(tri = quete?.tri || "", page = 1) {
  const texte = $("requete").value.trim();
  if (!texte) return fermerRecherche();
  const numero = ++numeroQuete;
  const zone = $("resultats");
  const retour = () => h("button", { class: "bouton", onclick: fermerRecherche }, "Mes apps");
  zone.hidden = false;
  $("mes-apps").hidden = true;
  if (page === 1) {
    quete = { texte, tri, page, fiches: [], suite: false };
    zone.replaceChildren(h("div", { class: "attente", role: "status" }, "Je parcours GitHub et je lis la page des projets les plus prometteurs…", retour()));
  }
  let r;
  try {
    r = await api(`chercher?q=${encodeURIComponent(texte)}&tri=${tri}&page=${page}`);
  } catch (e) {
    if (numero !== numeroQuete) return;
    const delai = Number(e.message.match(/dans (\d+) s/)?.[1]);
    zone.replaceChildren(h("div", { class: "attente", role: "alert" }, e.message,
      h("button", { class: "bouton", onclick: () => chercher(tri) }, "Réessayer"), retour()));
    if (delai && delai <= 60) setTimeout(() => { if (numero === numeroQuete) chercher(tri); }, delai * 1000);
    return;
  }
  if (numero !== numeroQuete) return;
  const deja = new Set(quete.fiches.map((f) => f.depot));
  const nouvelles = r.resultats.filter((f) => !deja.has(f.depot));
  quete.fiches.push(...nouvelles);
  Object.assign(quete, { page, suite: r.suite, compris: r.compris });
  await traduireFiches(nouvelles, numero);
}

/** Affiche tout de suite, puis remplace les descriptions quand la traduction est prête. */
async function traduireFiches(fiches, numero) {
  dessinerResultats();
  if (!preferences.francais) return;
  try {
    // Le nom du projet ne se traduit pas.
    const textes = await enFrancais(fiches.map((f) => f.description.replaceAll(new RegExp(`(?<!\\w)${f.nom.replace(/\W/g, "\\$&")}(?!\\w)`, "gi"), "{1}")));
    fiches.forEach((f, i) => { f.francais = textes[i].replaceAll("{1}", f.nom); });
  } catch (e) { avis(e.message); }
  if (numero === numeroQuete && quete) dessinerResultats();
}

function dessinerResultats() {
  const { tri, suite, page, texte } = quete;
  const direct = quete.fiches.length === 1; // un dépôt demandé par son nom : on ne le cache pas
  const caches = direct || quete.avecCles ? [] : quete.fiches.filter((f) => f.compte && !f.app);
  const fiches = quete.fiches.filter((f) => !caches.includes(f));
  const options = [["", "Les plus adaptés"], ["etoiles", "Les plus populaires"], ["recents", "Les plus récents"]];
  $("resultats").replaceChildren(
    h("div", { class: "resume" },
      h("h2", {}, fiches.length ? `${fiches.length} programme${fiches.length > 1 ? "s" : ""} pour « ${texte} »` : `Rien trouvé pour « ${texte} »`),
      h("label", { class: "interrupteur" }, h("input", { type: "checkbox", checked: !!preferences.francais, onchange: action(async (e) => {
        preferences.francais = e.target.checked;
        await api("preferences", { francais: preferences.francais });
        await traduireFiches(quete.fiches.filter((f) => !f.francais), numeroQuete);
      }) }), "En français"),
      h("select", { "aria-label": "Trier", onchange: (e) => chercher(e.target.value) },
        options.map(([v, t]) => h("option", { value: v, selected: v === tri }, t))),
      h("button", { class: "bouton", onclick: fermerRecherche }, "Mes apps")),
    fiches.length ? h("div", { class: "fiches" }, fiches.map(fiche))
      : h("div", { class: "attente" }, "Essaie avec d'autres mots, ou plus simplement : « musique », « photo », « jeu d'échecs »…"),
    caches.length ? h("p", { class: "caches" }, caches.length > 1 ? `${caches.length} autres programmes demandent un compte et une clé. ` : "Un autre programme demande un compte et une clé. ",
      h("button", { class: "lien", onclick: () => { quete.avecCles = true; dessinerResultats(); } }, "Les montrer")) : "",
    suite ? h("div", { class: "actions" }, h("button", { class: "bouton", onclick: (e) => {
      e.target.disabled = true; e.target.textContent = "Je cherche…"; chercher(tri, page + 1);
    } }, "Chercher plus loin")) : "");
  actualiserAccueil().catch(() => {});
}

const couleurDepot = (depot) => [...depot].reduce((s, c) => s + c.charCodeAt(0), 0) % 8;

function fiche(f) {
  const vide = h("span", {}, initiales(f.nom.replace(/[-_]/g, " ")));
  const vue = h("button", { class: "vue", "aria-label": `Voir la page de ${f.nom}`, onclick: () => pageDepot(f) },
    f.apercu ? h("img", { src: f.apercu, alt: "", loading: "lazy", onerror: (e) => e.target.replaceWith(vide) }) : vide);
  const bouton = h("button", { class: "bouton jus" });
  bouton.dataset.depot = f.depot;
  bouton.onclick = () => actionDepot(f);
  etatBouton(bouton, f.app ? { id: f.app, etat: "prete" } : envois.get(f.depot));
  return h("article", { class: `fiche jus-${couleurDepot(f.depot)}` }, vue,
    h("div", { class: "texte" }, h("h3", {}, f.nom),
      h("div", { class: "infos", title: f.maj ? `Dernière modification : ${f.maj.split("-").reverse().join("/")}` : "" }, `${f.auteur} · ${nombre(f.etoiles)} étoiles${f.langage ? " · " + f.langage : ""}${f.maj ? " · " + f.maj.slice(0, 4) : ""}`),
      f.sur_mesure && h("div", { class: "sur-mesure" }, "Interface sur mesure"),
      f.compte && h("div", { class: "exige" }, "Demande un compte et une clé"),
      h("p", { title: f.description }, (preferences.francais && f.francais) || f.description),
      h("div", { class: "bas" }, bouton, h("button", { class: "lien", onclick: () => pageDepot(f) }, "Voir la page"))));
}

function etatBouton(bouton, app) {
  const installation = app?.etat === "installation";
  bouton.classList.toggle("avance", installation);
  bouton.style.setProperty("--part", app?.progression || 0);
  bouton.textContent = !app ? "Installer" : installation ? `Installation ${Math.round(app.progression || 0)} %`
    : app.etat === "echec" ? "Voir le problème" : "Ouvrir";
}

function actualiserFiches(apps) {
  if (!quete) return;
  const parId = new Map(apps.map((a) => [a.id, a]));
  for (const bouton of document.querySelectorAll("[data-depot]")) {
    const f = quete.fiches.find((x) => x.depot === bouton.dataset.depot);
    const id = envois.get(bouton.dataset.depot)?.id || f?.app;
    if (id) etatBouton(bouton, parId.get(id));
  }
}

const actionDepot = action(async (f) => {
  const connue = envois.get(f.depot)?.id || f.app;
  if (connue) { $("dialogue").close(); return ouvrir(connue); }
  if (envois.has(f.depot)) return;
  if (f.compte && !f.accepte && !f.sur_mesure) {
    const d = dialogue("", `${f.nom} demande un compte`,
      h("p", {}, `D'après sa page, ce programme a besoin d'un compte et d'une clé personnelle (${f.compte}), parfois payants. Sans eux, il ne marchera pas.`),
      h("div", { class: "actions" }, f.gratuit
        ? h("button", { class: "bouton jus", onclick: () => { d.close(); $("requete").value = f.gratuit; chercher(""); } }, "Trouver sans clé")
        : h("button", { class: "bouton jus", onclick: () => d.close() }, "En choisir un autre"),
        h("button", { class: "bouton", onclick: () => { d.close(); f.accepte = true; actionDepot(f); } }, "Installer quand même")));
    return;
  }
  envois.set(f.depot, { etat: "installation", progression: 0 });
  document.querySelectorAll(`[data-depot="${CSS.escape(f.depot)}"]`).forEach((b) => etatBouton(b, envois.get(f.depot)));
  try {
    const app = await api("installer", { depot: f.depot });
    envois.set(f.depot, app);
  } catch (e) {
    envois.delete(f.depot);
    dessinerResultats();
    throw e;
  }
});

const pageDepot = action(async (f) => {
  const { texte } = await api("page?depot=" + encodeURIComponent(f.depot));
  const bouton = h("button", { class: "bouton jus" });
  bouton.dataset.depot = f.depot;
  bouton.onclick = () => actionDepot(f);
  etatBouton(bouton, f.app ? { id: f.app, etat: "prete" } : envois.get(f.depot));
  const page = markdown(texte || "Ce projet n'a pas de page de présentation.", { distant: f.depot });
  const d = dialogue(`lecture jus-${couleurDepot(f.depot)}`, f.nom,
    h("div", { class: "actions haut" }, bouton, h("button", { class: "bouton", onclick: () => window.open(`https://github.com/${f.depot}`, "_blank") }, "Ouvrir sur GitHub"),
      h("button", { class: "bouton", onclick: () => d.close() }, "Fermer")), page);
  d.scrollTop = 0;
  if (preferences.francais) await traduireBlocs(page);
});

// ------------------------------------------------------------------ traduction en français

/** Traduit une liste de textes. La première fois, le traducteur s'installe : on tient au courant. */
async function enFrancais(textes) {
  if (!textes.some((t) => t && t.trim())) return textes;
  let guet = null;
  const { installe } = await api("traducteur");
  if (!installe) {
    avis("J'installe le traducteur, une seule fois…");
    guet = setInterval(() => avis("Le traducteur s'installe toujours…"), 20000);
  }
  try { return (await api("traduire", { textes })).textes; } finally { clearInterval(guet); }
}

/** Traduit un document déjà affiché. Le code et les liens restent en place au milieu des phrases. */
async function traduireBlocs(racine) {
  const blocs = [...racine.querySelectorAll("p, li, h3, h4, strong, a")].filter((b) => b.textContent.trim());
  const textes = blocs.map((b) => [...b.childNodes].map((n, i) => (n.nodeType === 3 ? n.data : `{${i + 1}}`)).join(""));
  const traduits = await enFrancais(textes);
  blocs.forEach((b, i) => {
    if (traduits[i] === textes[i]) return;
    const enfants = [...b.childNodes];
    b.replaceChildren(...traduits[i].split(/(\{\d+\})/).map((m) => {
      const n = m.match(/^\{(\d+)\}$/);
      return n && enfants[n[1] - 1] ? enfants[n[1] - 1] : m;
    }));
  });
}

/** Traduit ce qui est visible d'abord ; les réglages repliés suivent en coulisse (detail.reste). */
async function traduireDetail(detail) {
  const visibles = [[detail, "description"]], replies = [];
  const visiter = (f) => {
    for (const c of f?.champs || []) (c.groupe === "principal" ? visibles : replies).push([c, "aide"], ...(c.fr ? [] : [[c, "libelle"]]));
    for (const s of f?.sous || []) { visibles.push([s, "aide"], ...(s.fr ? [] : [[s, "titre"]])); visiter(s); }
  };
  detail.entrees.forEach((e) => visiter(e.formulaire));
  const traiter = async (cibles) => {
    const textes = await enFrancais(cibles.map(([o, k]) => o[k] || ""));
    cibles.forEach(([o, k], i) => { o[k] = textes[i]; });
  };
  const debut = traiter(visibles);
  detail.reste = debut.then(async () => {
    while (replies.length) await traiter(replies.splice(0, 60));
  }).catch(() => {});
  await debut;
}

/** Montre une page d'internet dans la fenêtre, sous une barre pour revenir. Sans fenêtre native : dans un onglet. */
let pageVue = 0;
async function voirPage(adresse) {
  if (!/^https?:\/\//i.test(adresse)) return;
  const numero = ++pageVue, retour = ouverte?.detail.nom || "Juice Maker";
  const hote = h("span", { class: "hote" });
  const montrer = (a) => { try { const { hostname } = new URL(a); hote.textContent = /^(localhost|127\.)/.test(hostname) ? "" : hostname.replace(/^www\./, ""); } catch { /* page vide */ } };
  montrer(adresse);
  document.querySelector(".barre-page")?.remove();
  const fermer = async () => { pageVue++; barrePage.remove(); await api("page/fermer", {}); };
  const barrePage = h("div", { class: "barre barre-page" },
    h("button", { class: "bouton retour", onclick: action(fermer) }, `← ${retour}`),
    h("button", { class: "bouton", onclick: action(() => api("page/reculer", {})) }, "Page précédente"), hote);
  document.body.append(barrePage);
  try {
    await api("page", { adresse, haut: Math.round(barrePage.getBoundingClientRect().bottom * devicePixelRatio) });
  } catch {
    barrePage.remove();
    window.open(adresse, "_blank", "noopener");
    return;
  }
  while (numero === pageVue) { // l'adresse affichée est toujours celle de la vraie page
    await new Promise((r) => setTimeout(r, 1000));
    const vue = await api("page").catch(() => null);
    if (vue && numero === pageVue) montrer(vue.adresse);
  }
}

const cadreDe = (source) => [...cadres.values()].find((c) => c.el.contentWindow === source);

/** Les pages des apps demandent leurs traductions par message (voir traduire-page.js). */
addEventListener("message", action(async (e) => {
  const cadre = cadreDe(e.source);
  if (!cadre || !e.data?.juice) return;
  if (e.data.juice === "voir" && cadre.integree) voirPage(String(e.data.adresse));
  else if (e.data.juice === "fichier" && cadre.surMesure) await api(urlApp(cadre.surMesure, "fichier-externe"), { chemin: String(e.data.chemin), montrer: !!e.data.montrer });
  else if (e.data.juice === "pret") {
    cadre.traduisible = true;
    if (cadre.francais) e.source.postMessage({ juice: "langue", actif: true }, "*");
  } else if (e.data.juice === "traduire" && cadre.francais && Array.isArray(e.data.textes)) {
    const textes = await enFrancais(e.data.textes.slice(0, 200).map((t) => String(t).slice(0, 6000)));
    e.source.postMessage({ juice: "traduit", id: e.data.id, textes }, "*");
  }
}));

const basculerLangue = action(async (e) => {
  const { id, detail, entree } = ouverte;
  const actif = !detail.francais;
  e.target.disabled = true;
  e.target.textContent = "Je traduis…";
  try {
    if (actif) await enFrancais(["Hello world"]); // installe le traducteur si besoin
    await api(urlApp(id, "langue"), { actif });
  } catch (erreur) { e.target.disabled = false; e.target.textContent = "Traduire en français"; throw erreur; }
  if (ouverte?.id !== id) return;
  const page = cadres.get(cleCadre(id, entree?.id));
  if (page && !$("cadres").hidden) {
    // La page de l'app reste ouverte, on change seulement sa langue.
    detail.francais = page.francais = actif;
    page.el.contentWindow.postMessage({ juice: "langue", actif }, "*");
    e.target.disabled = false;
    e.target.textContent = actif ? "Version originale" : "Traduire en français";
    if (actif && !page.traduisible) avis("Cette page ne peut pas être traduite dans cette fenêtre.");
    return;
  }
  await ouvrir(id, entree?.id);
});

// ------------------------------------------------------------------ navigation

function allerAccueil() {
  ouverte = null;
  racineApp.hidden = $("cadres").hidden = true;
  $("accueil").hidden = false;
  racineApp.replaceChildren();
  action(actualiserAccueil)();
}

const ouvrir = action(async (id, idEntree) => {
  const detail = await api(urlApp(id));
  if (detail.francais && detail.etat === "prete") {
    // L'app s'ouvre tout de suite ; si la traduction tarde, les textes changent dès qu'elle arrive.
    let faite = false;
    const traduction = traduireDetail(detail).then(() => { faite = true; }).catch((e) => avis(e.message));
    await Promise.race([traduction, new Promise((f) => setTimeout(f, 900))]);
    if (!faite) traduction.then(() => {
      if (faite && ouverte?.detail === detail && !ouverte.touche && $("cadres").hidden) dessinerApp();
    });
  }
  ouverte = { id, detail, entree: detail.entrees[0] || null, journal: false };
  const active = detail.entrees.find((e) => detail.actives.includes(e.id));
  if (active) ouverte.entree = active;
  if (idEntree) ouverte.entree = detail.entrees.find((e) => e.id === idEntree) || ouverte.entree;
  $("accueil").hidden = true;
  racineApp.hidden = false;
  racineApp.className = `ecran jus-${detail.couleur}`;
  dessinerApp();
});

function dessinerApp() {
  const { detail } = ouverte;
  $("cadres").hidden = true;
  $("cadres").classList.remove("avec-journal");
  ouverte.suivi = null;
  const corps = h("div", { class: "corps" });
  racineApp.replaceChildren(barre(), corps);
  ouverte.corps = corps;
  if (detail.etat === "installation") return vueInstallation(corps);
  if (detail.etat === "echec") return vueEchec(corps);
  vueEntree(corps);
}

function barre() {
  const { detail } = ouverte;
  const prete = detail.etat === "prete";
  const menu = h("div", { hidden: true },
    prete && h("button", { onclick: () => reglages() }, "Réglages"),
    detail.readme && h("button", { onclick: modeEmploi }, "Mode d'emploi"),
    h("button", { onclick: action(() => api(urlApp(detail.id, "ouvrir"), {})) }, detail.sur_mesure ? "Ouvrir mes fichiers" : "Ouvrir le dossier"),
    detail.etat !== "installation" && h("button", { onclick: action(reinstaller) }, "Réinstaller"),
    h("button", { class: "danger", onclick: supprimer }, "Supprimer l'app"));
  const boutonMenu = h("button", { class: "bouton", "aria-expanded": "false", onclick: (e) => {
    e.stopPropagation(); menu.hidden = !menu.hidden; boutonMenu.setAttribute("aria-expanded", String(!menu.hidden));
  } }, "Plus");
  const onglets = prete && detail.entrees.length > 1 && h("div", { class: "onglets", role: "tablist", "aria-label": "Programmes" },
    detail.entrees.map((e) => h("button", {
      role: "tab", "aria-selected": String(e === ouverte.entree),
      onclick: () => { ouverte.entree = e; ouverte.journal = false; dessinerApp(); },
    }, e.titre)));
  return h("header", { class: "barre" },
    h("button", { class: "bouton retour", onclick: allerAccueil }, "← Mes apps"),
    h("span", { class: "pastille", "aria-hidden": "true" }), h("h2", {}, detail.nom), onglets,
    h("span", { class: "espace" }), detail.compte && h("button", { class: "bouton jus", title: `Cette app a besoin d'une clé (${detail.compte})`, onclick: chercherGratuit }, "Trouver sans clé"),
    h("span", { id: "outils-entree", class: "actions", style: { margin: "0", "flex-wrap": "nowrap" } }),
    prete && !detail.integree && !detail.sur_mesure && h("button", { class: "bouton", onclick: basculerLangue }, detail.francais ? "Version originale" : "Traduire en français"),
    h("div", { class: "menu" }, boutonMenu, menu));
}

/** Cherche un programme qui fait la même chose sans clé : le dépôt conseillé, ou à défaut le même thème. */
function chercherGratuit() {
  const { detail } = ouverte;
  const mots = detail.gratuit || detail.nom.replace(/[-_]+/g, " ");
  allerAccueil();
  $("requete").value = mots;
  chercher("");
}
addEventListener("click", () => { const m = document.querySelector(".menu > div"); if (m) m.hidden = true; });
// Un clic dans la page intégrée ne remonte pas jusqu'ici, mais il nous fait perdre le focus.
addEventListener("blur", () => { const m = document.querySelector(".menu > div"); if (m) m.hidden = true; });

function outilsEntree(...boutons) { $("outils-entree")?.replaceChildren(...boutons.filter(Boolean)); }

function cubeGeant(app, classe) {
  const el = h("div", { class: `${classe} geant` }, boite(app));
  return el;
}

// ------------------------------------------------------------------ installation

function vueInstallation(corps) {
  const { detail } = ouverte;
  const cube = cubeGeant(detail, `cube jus-${detail.couleur} remplissage`);
  const etape = h("h3", {}), derniere = h("p", { class: "derniere" });
  const sortie = h("pre", { class: "console", style: { "text-align": "left", width: "min(820px, 86vw)", "max-height": "34vh" } });
  corps.append(h("div", { class: "centre" }, cube, etape, derniere,
    h("p", {}, "Tu peux revenir à tes apps, l'installation continue."),
    h("details", { class: "journal" }, h("summary", {}, "Voir les détails"), sortie)));
  let depuis = 0;
  ouverte.suivi = async () => {
    const etat = await api(urlApp(detail.id, `installation?depuis=${depuis}`));
    if (etat.total < depuis) { depuis = 0; sortie.textContent = ""; return; }
    depuis = etat.total;
    cube.style.setProperty("--niveau", etat.progression);
    etape.textContent = (etat.etape || "Installation") + "…";
    if (etat.lignes.length) {
      derniere.textContent = etat.lignes.at(-1).split("\n").at(-1);
      ajouterTexte(sortie, etat.lignes.join("\n") + "\n");
    }
    if (etat.etat !== "installation") await ouvrir(detail.id);
  };
}

function ajouterTexte(pre, texte) {
  const enBas = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
  pre.append(texte);
  if (enBas) pre.scrollTop = pre.scrollHeight;
}

function vueEchec(corps) {
  const { detail } = ouverte;
  const sortie = h("pre", { class: "console", style: { "text-align": "left", width: "min(820px, 86vw)", "max-height": "34vh" } });
  corps.append(h("div", { class: "centre" },
    cubeGeant(detail, `cube jus-${detail.couleur} en-panne`),
    h("h3", {}, detail.entrees.length ? "L'installation n'a pas abouti" : "Ce projet ne peut pas être lancé"),
    h("p", {}, detail.erreur),
    h("div", { class: "actions" },
      detail.entrees.length ? h("button", { class: "bouton jus", onclick: action(reinstaller) }, "Réessayer") : null,
      detail.readme ? h("button", { class: "bouton", onclick: modeEmploi }, "Mode d'emploi") : null,
      h("button", { class: "bouton danger", onclick: supprimer }, "Supprimer l'app")),
    h("details", { class: "journal", ontoggle: action(async () => {
      if (sortie.textContent) return;
      const { lignes } = await api(urlApp(detail.id, "installation"));
      sortie.textContent = lignes.join("\n") || "Le détail est dans journal.txt, dans le dossier de l'app.";
      sortie.scrollTop = sortie.scrollHeight;
    }) }, h("summary", {}, "Voir les détails"), sortie)));
}

const reinstaller = async () => {
  retirerCadres(ouverte.id);
  await api(urlApp(ouverte.id, "reinstaller"), {});
  await ouvrir(ouverte.id);
};

function supprimer() {
  const { detail } = ouverte;
  const d = dialogue("", `Supprimer ${detail.nom} ?`,
    h("p", {}, detail.sur_mesure ? `L'app sera effacée, pas tes fichiers. Ils restent dans ${detail.bibliotheque}.`
      : "Le projet, ses dépendances et les fichiers qu'il a créés dans son dossier seront effacés."),
    h("div", { class: "actions" },
      h("button", { class: "bouton", onclick: () => d.close() }, "Garder"),
      h("button", { class: "bouton danger", onclick: action(async (e) => {
        e.target.disabled = true;
        e.target.textContent = "Suppression…";
        retirerCadres(detail.id);
        try { await api(urlApp(detail.id, "supprimer"), {}); } finally { d.close(); }
        allerAccueil();
      }) }, "Supprimer")));
}

// ------------------------------------------------------------------ réglages, clés, mode d'emploi

function champsEnv(env, valeurs) {
  return env.map((c) => {
    const id = "env-" + c.cle;
    return h("div", { class: "champ" }, h("label", { for: id }, c.cle),
      h("input", { id, type: c.secret ? "password" : "text", value: c.valeur || "", placeholder: c.exemple || "",
        autocomplete: "off", spellcheck: "false", oninput: (e) => { valeurs[c.cle] = e.target.value; } }),
      c.aide && h("small", {}, c.aide));
  });
}

/** Image de la page GitHub : fichier du projet ou adresse https. */
const srcImage = (detail, source) => (source.startsWith("https://") ? source
  : detail.distant ? `https://raw.githubusercontent.com/${detail.distant}/HEAD/${source.replace(/^\.?\//, "")}` : lienFichier(detail.id, source));

const valeursEnv = (env) => Object.fromEntries(env.map((c) => [c.cle, c.valeur || ""]));

function reglages() {
  const { detail } = ouverte;
  const valeurs = valeursEnv(detail.env);
  let couleur = detail.couleur;
  const nom = h("input", { id: "reglage-nom", value: detail.nom, maxlength: 60 });
  const d = dialogue("", "Réglages",
    h("form", { onsubmit: action(async (e) => {
      e.preventDefault();
      const corps = { nom: nom.value, couleur };
      if (detail.env.length) corps.env = valeurs;
      await api(urlApp(detail.id, "reglages"), corps);
      d.close();
      const etaitActive = detail.actives.length > 0;
      await ouvrir(detail.id);
      if (etaitActive && detail.env.length) avis("Relance l'app pour appliquer les nouveaux réglages.");
    }) },
      h("div", { class: "champ" }, h("label", { for: "reglage-nom" }, "Nom"), nom),
      h("fieldset", { class: "champ" }, h("legend", {}, "Couleur du jus"), h("div", { class: "nuancier" },
        ["Orange", "Grenadine", "Kiwi", "Myrtille", "Citron", "Menthe", "Raisin", "Pamplemousse"].map((n, i) =>
          h("label", { class: "jus-" + i, title: n }, h("input", { type: "radio", name: "couleur", "aria-label": n,
            checked: i === couleur, onchange: () => { couleur = i; } }))))),
      detail.ia && h("p", { class: "note" }, "Cette app utilise l'IA gratuite installée sur ton PC, sans compte ni clé."),
      detail.env.length ? h("details", { class: "options" }, h("summary", {}, "Réglages internes du projet (facultatif)"),
        champsEnv(detail.env, valeurs)) : null,
      h("div", { class: "actions" },
        h("button", { class: "bouton", type: "button", onclick: () => d.close() }, "Annuler"),
        h("button", { class: "bouton jus" }, "Enregistrer"))));
  d.classList.add("jus-" + detail.couleur);
}

const modeEmploi = action(async () => {
  const { texte } = await api(urlApp(ouverte.id, "readme"));
  const d = dialogue("lecture jus-" + ouverte.detail.couleur, "Mode d'emploi",
    h("p", { class: "note" }, "Écrit par l'auteur du projet. Les commandes d'installation sont déjà faites, tu peux les ignorer."),
    markdown(texte, ouverte.detail), h("div", { class: "actions" }, h("button", { class: "bouton", onclick: () => d.close() }, "Fermer")));
  d.scrollTop = 0;
  if (ouverte.detail.francais) await traduireBlocs(d.querySelector(".md"));
});

/** Rendu Markdown minimal. Tout passe par des nœuds texte : le README ne peut rien injecter. */
function markdown(source, detail) {
  const bloc = h("div", { class: "md" });
  const images = (texte) => {
    for (const m of texte.matchAll(/!\[[^\]]*\]\(\s*([^)\s]+)|<img[^>]+src=["']([^"']+)/g)) {
      const src = (m[1] || m[2]).replace(/^https:\/\/github\.com\/([^/]+\/[^/]+)\/(?:blob|raw)\//, "https://raw.githubusercontent.com/$1/");
      if (/badge|shields\.io|star-history/i.test(src) || /^http:/.test(src)) continue;
      bloc.append(h("img", { src: srcImage(detail, src), alt: "", loading: "lazy", onerror: (e) => e.target.remove() }));
    }
  };
  const enLigne = (texte) => {
    const propre = texte.replace(/!\[[^\]]*\](\([^)]*\)|\[[^\]]*\])/g, "").replace(/<[^>]+>/g, "");
    const morceaux = [];
    const motif = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\((https?:[^)\s]+)[^)]*\)/g;
    let fin = 0;
    for (const m of propre.matchAll(motif)) {
      morceaux.push(propre.slice(fin, m.index));
      if (m[1]) morceaux.push(h("code", {}, m[1]));
      else if (m[2]) morceaux.push(h("strong", {}, m[2]));
      else morceaux.push(h("a", { href: m[4], target: "_blank", rel: "noreferrer" }, m[3]));
      fin = m.index + m[0].length;
    }
    return [...morceaux, propre.slice(fin)];
  };
  let code = null, liste = null, paragraphe = [];
  const fermer = () => {
    const texte = paragraphe.join(" ").trim();
    if (texte && enLigne(texte).some((m) => typeof m !== "string" || m.trim())) bloc.append(h("p", {}, enLigne(texte)));
    images(texte);
    paragraphe = [];
    liste = null;
  };
  for (const ligne of source.replace(/<!--[\s\S]*?-->/g, "").split(/\r?\n/)) {
    if (/^\s*(```|~~~)/.test(ligne)) {
      if (code) { bloc.append(h("pre", {}, code.join("\n"))); code = null; } else { fermer(); code = []; }
      continue;
    }
    if (code) { code.push(ligne); continue; }
    const titre = ligne.match(/^(#{1,6})\s+(.*)/);
    const puce = ligne.match(/^\s*(?:[-*+]|\d+\.)\s+(.*)/);
    if (titre) { fermer(); bloc.append(h(titre[1].length < 3 ? "h3" : "h4", {}, enLigne(titre[2]))); }
    else if (puce) {
      if (!liste) { fermer(); liste = h("ul"); bloc.append(liste); }
      liste.append(h("li", {}, enLigne(puce[1])));
    } else if (!ligne.trim() || /^\s*([-=*_]\s*){3,}$/.test(ligne)) fermer();
    else paragraphe.push(ligne);
  }
  if (code) bloc.append(h("pre", {}, code.join("\n")));
  fermer();
  return bloc;
}

// ------------------------------------------------------------------ une entrée : choisir la bonne vue

const cleCadre = (id, entree) => id + "\n" + entree;
const enMarche = (etat) => etat === "demarrage" || etat === "pret";

/** Faut-il poser une question avant de lancer ? Une action « run » évidente est choisie d'office. */
const actionEvidente = (f) => f?.sous.find((s) => /^(run|start|serve|web|webui|ui|gui|launch|app)$/.test(s.nom));
const demandeSaisie = (f) => !!f && (f.champs.some((c) => c.requis)
  || (f.sous_requis && f.sous.length > 0 && (!actionEvidente(f) || demandeSaisie(actionEvidente(f)))));
/** Valeurs du premier lancement : l'action montrée sur la page GitHub, sinon celle qui saute aux yeux. */
function depart(entree) {
  const f = entree.formulaire;
  if (!f?.sous_requis) return {};
  const exemple = entree.exemples?.find((e) => e.valeurs.sous);
  if (exemple) return structuredClone(exemple.valeurs);
  return actionEvidente(f) && !demandeSaisie(actionEvidente(f)) ? { sous: actionEvidente(f).nom } : {};
}

async function lancer(valeurs) {
  const { id, entree, detail } = ouverte;
  if (detail.ia) avis("Je réveille l'IA locale, quelques secondes…");
  await api(urlApp(id, "lancer"), { entree: entree.id, valeurs });
  ouverte.detail.valeurs[entree.id] = valeurs;
  ouverte.arretee = false;
}

const arreter = action(async () => {
  const { id, entree } = ouverte;
  retirerCadre(cleCadre(id, entree.id));
  await api(urlApp(id, "arreter"), { entree: entree.id });
});

async function vueEntree(corps) {
  const { entree, detail } = ouverte;
  if (entree.genre === "formulaire") return vueFormulaire(corps);
  if (entree.genre === "console") return vueConsole(corps);
  // Web et bureau : on lance tout de suite, sauf s'il manque une information.
  const actuel = await api(urlApp(detail.id, `journal?entree=${encodeURIComponent(entree.id)}&depuis=999999999`)).catch(() => ({}));
  if (enMarche(actuel.etat)) return vueProgramme(corps);
  const memoire = detail.valeurs[entree.id];
  if (demandeSaisie(entree.formulaire) && !memoire && !depart(entree).sous) return vueOptions(corps);
  await demarrerProgramme(corps, memoire || depart(entree));
}

async function demarrerProgramme(corps, valeurs) {
  try { await lancer(valeurs); } catch (e) { avis(e.message); return vueOptions(corps); }
  vueProgramme(corps);
}

function vueOptions(corps) {
  const { entree, detail } = ouverte;
  $("cadres").hidden = true;
  outilsEntree();
  ouverte.suivi = null;
  const valeurs = structuredClone(detail.valeurs[entree.id] || depart(entree));
  const reglages = h("div", {}, ...formulaire(entree.formulaire || { champs: [], sous: [] }, valeurs));
  corps.replaceChildren(h("form", { novalidate: true, class: "avant-lancement", onsubmit: (e) => {
    e.preventDefault();
    if (verifier(reglages)) return;
    action(() => demarrerProgramme(corps, valeurs))();
  } },
    h("h3", { style: { "font-size": "24px", "margin-bottom": "6px" } }, "Avant de commencer"),
    detail.description && h("p", { class: "presentation" }, detail.description),
    reglages,
    h("div", { class: "lancer" }, h("button", { class: "bouton jus" }, "Ouvrir l'app"))));
}

// ------------------------------------------------------------------ suivi d'un lancement

/** Interroge le journal d'une entrée et tient à jour un <pre>. */
function suivreJournal(id, entree, pre, surEtat) {
  let depuis = 0, stables = 0;
  const texte = document.createTextNode(""), derniere = document.createTextNode("");
  pre.replaceChildren(texte, derniere);
  return async () => {
    const r = await api(urlApp(id, `journal?entree=${encodeURIComponent(entree)}&depuis=${depuis}`));
    if (!r.etat) return surEtat(null);
    if (r.total < stables) { texte.data = ""; depuis = stables = 0; return; } // nouveau lancement
    const enBas = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
    if (r.lignes.length > 1) texte.appendData(r.lignes.slice(0, -1).join("\n") + "\n");
    if (r.lignes.length) derniere.data = r.lignes.at(-1);
    if (texte.length > 600000) texte.data = texte.data.slice(-400000);
    depuis = stables = r.total - 1; // la dernière ligne peut encore changer
    if (enBas) pre.scrollTop = pre.scrollHeight;
    surEtat(r);
  };
}

function cartePanne(r, relancer) {
  const { id } = ouverte;
  const p = r.panne;
  const boutons = [];
  const repares = (ouverte.repares ||= new Set());
  if (p?.reparation === "paquet" && !repares.has(p.detail)) {
    // Une dépendance oubliée par l'auteur : on l'ajoute et on relance, sans rien demander.
    repares.add(p.detail);
    action(async () => {
      try { await api(urlApp(id, "reparer"), { paquet: p.detail }); } catch (e) {
        document.querySelector(".panne")?.replaceChildren(h("p", {}, `Il manque « ${p.detail} » et je n'ai pas réussi à l'installer.`));
        throw e;
      }
      if (ouverte?.id === id) await relancer();
    })();
    return h("div", { class: "note", role: "status" }, `Il manquait « ${p.detail} ». Je l'installe et je relance…`);
  }
  if (p?.reparation === "relancer" && repares.size < 5) {
    repares.add(`relance ${repares.size}`);
    action(relancer)();
    return h("div", { class: "note", role: "status" }, "Je complète la base de données et je relance…");
  }
  if (p?.reparation === "reinstaller") boutons.push(h("button", { class: "bouton jus", onclick: action(reinstaller) }, "Réinstaller"));
  if (p?.reparation === "remplacer") boutons.push(h("button", { class: "bouton jus", onclick: chercherGratuit }, "Chercher une autre app"));
  return h("div", { class: "panne", role: "alert" },
    h("p", {}, h("strong", {}, "Le programme s'est arrêté sur une erreur.")),
    h("p", {}, p ? p.message : "Le détail est dans les détails techniques. Le mode d'emploi du projet donne parfois la solution."),
    boutons.length ? h("div", { class: "actions", style: { "justify-content": "flex-start" } }, boutons) : null);
}

// ------------------------------------------------------------------ apps web et bureau

function retirerCadre(cle) {
  cadres.get(cle)?.el.remove();
  cadres.delete(cle);
}
const retirerCadres = (id) => [...cadres.keys()].filter((c) => c.startsWith(id + "\n")).forEach(retirerCadre);

function montrerCadre(cle, url) {
  let cadre = cadres.get(cle);
  if (!cadre || cadre.url !== url) {
    retirerCadre(cle);
    cadre = { url, el: h("iframe", { src: url, title: "Page de l'app",
      allow: "camera; microphone; clipboard-read; clipboard-write; fullscreen; autoplay; display-capture; geolocation; midi; gamepad" }) };
    cadres.set(cle, cadre);
    $("cadres").append(cadre.el);
  }
  cadre.francais = !!ouverte.detail.francais;
  cadre.integree = ouverte.detail.integree;
  cadre.surMesure = ouverte.detail.sur_mesure ? ouverte.id : "";
  if (cadre.traduisible) cadre.el.contentWindow.postMessage({ juice: "langue", actif: cadre.francais }, "*");
  for (const [c, { el }] of cadres) el.hidden = c !== cle;
  $("cadres").hidden = false;
}

/** La page s'ouvre, mais ce qu'il y a derrière ne peut pas marcher : mieux vaut le dire que laisser essayer. */
function prevenirManque(detail) {
  if (!detail.manque || detail.manqueDit) return;
  detail.manqueDit = true;
  const d = dialogue("", "Cette app ne marchera pas complètement",
    h("p", {}, `Tu vois sa page, mais il lui faut aussi ${detail.manque}, que Juice Maker ne fournit pas. La plupart de ses boutons afficheront une erreur.`),
    h("div", { class: "actions" },
      h("button", { class: "bouton", onclick: () => d.close() }, "Regarder quand même"),
      h("button", { class: "bouton jus", onclick: () => { d.close(); chercherGratuit(); } }, "Chercher une autre app")));
}

function vueProgramme(corps) {
  const { id, entree, detail } = ouverte;
  const session = ouverte;
  const cle = cleCadre(id, entree.id);
  const pre = h("pre", { class: "console" });
  const cube = cubeGeant(detail, `cube jus-${detail.couleur} remplissage`);
  const titre = h("h3", {}, "Démarrage…"), derniere = h("p", { class: "derniere" }), aide = h("p", {});
  const actions = h("div", { class: "actions" });
  const zonePanne = h("div", { style: { "text-align": "left", width: "min(700px, 84vw)" } });
  corps.replaceChildren(h("div", { class: "centre" }, cube, titre, derniere, aide, zonePanne, actions,
    ...detail.avertissements.map((a) => h("p", { class: "note" }, a))));
  const volet = h("div", { class: "volet", hidden: true }, pre, saisieConsole(id, entree.id));
  racineApp.append(volet);
  const debut = Date.now();
  let affiche = "", ouverteDehors = "";

  const relancer = async () => { volet.remove(); await demarrerProgramme(corps, detail.valeurs[entree.id] || {}); };
  const basculerJournal = () => {
    volet.hidden = !volet.hidden;
    $("cadres").classList.toggle("avec-journal", !volet.hidden);
    pre.scrollTop = pre.scrollHeight;
  };
  const boutonOptions = () => entree.formulaire?.champs.length || entree.formulaire?.sous.length
    ? h("button", { class: "bouton", onclick: async () => { await arreter(); volet.remove(); vueOptions(corps); } }, "Options") : null;

  ouverte.suivi = suivreJournal(id, entree.id, pre, (r) => {
    if (ouverte !== session || !r) return;
    if (r.etat === "demarrage") {
      cube.style.setProperty("--niveau", 90 * (1 - Math.exp(-(Date.now() - debut) / 20000)));
      derniere.textContent = r.lignes.filter((l) => l.trim()).at(-1) || derniere.textContent;
      if (Date.now() - debut > 20000) aide.textContent = "Le premier démarrage peut être long : beaucoup de projets d'IA téléchargent leurs modèles à ce moment-là.";
    }
    const signature = r.etat + r.url;
    if (signature === affiche) return;
    affiche = signature;
    zonePanne.replaceChildren();
    actions.replaceChildren();
    derniere.hidden = r.etat !== "demarrage";
    if (enMarche(r.etat)) {
      const page = r.url && r.integrable;
      outilsEntree(
        page && !detail.sur_mesure && h("button", { class: "bouton", onclick: () => window.open(r.url, "_blank") }, "Voir dans le navigateur"),
        boutonOptions(),
        !(page && detail.sur_mesure) && h("button", { class: "bouton", onclick: basculerJournal }, "Journal"),
        h("button", { class: "bouton", onclick: arreter }, "Arrêter"));
    } else outilsEntree();
    if (r.etat === "pret") {
      cube.style.setProperty("--niveau", 100);
      cube.className = `cube geant jus-${detail.couleur} plein-de-jus`;
      if (entree.genre === "bureau") {
        titre.textContent = "L'app est ouverte dans sa propre fenêtre";
        aide.textContent = "Si tu ne la vois pas, regarde dans la barre des tâches.";
      } else if (r.integrable) { corps.querySelectorAll(".note").forEach((n) => n.remove()); montrerCadre(cle, r.url); prevenirManque(detail); }
      else {
        // Elle refuse d'être mise dans un cadre : elle a droit à sa propre vue, dans la même fenêtre.
        const voir = () => (r.url.startsWith("https:") ? window.open(r.url, "_blank") : voirPage(r.url));
        titre.textContent = "L'app est ouverte";
        aide.textContent = "Elle tourne toujours. Tu peux revenir sur sa page ou l'arrêter.";
        actions.append(h("button", { class: "bouton jus", onclick: voir }, "Ouvrir la page"));
        if (ouverteDehors !== r.url) { ouverteDehors = r.url; voir(); }
      }
    } else if (!enMarche(r.etat)) {
      retirerCadre(cle);
      $("cadres").hidden = true;
      $("cadres").classList.remove("avec-journal");
      if (entree.genre === "formulaire" || entree.genre === "console") return dessinerApp(); // retour au formulaire
      cube.className = `cube geant jus-${detail.couleur} en-panne`;
      cube.style.setProperty("--niveau", 0);
      aide.textContent = "";
      volet.hidden = true;
      titre.textContent = r.etat === "erreur" ? "" : "L'app est arrêtée";
      if (r.etat === "erreur") {
        zonePanne.replaceChildren(cartePanne(r, relancer), pre);
        pre.scrollTop = pre.scrollHeight;
      }
      actions.append(h("button", { class: "bouton jus", onclick: action(relancer) }, "Relancer"));
      const options = boutonOptions();
      if (options) actions.append(options);
    }
  });
}

// ------------------------------------------------------------------ outils : réglages et résultat

const IMAGES = /\.(png|jpe?g|gif|webp|bmp|svg|ico|avif)$/i, SONS = /\.(mp3|wav|ogg|flac|m4a|opus)$/i,
  VIDEOS = /\.(mp4|webm|mov|mkv|m4v)$/i, TEXTES = /\.(txt|srt|vtt|md|csv|tsv|json|log)$/i;
const taille = (o) => (o < 1024 ? `${o} o` : o < 1048576 ? `${(o / 1024).toFixed(0)} Ko` : `${(o / 1048576).toFixed(1).replace(".", ",")} Mo`);
const duree = (s) => (s < 60 ? `${s.toFixed(0)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);

/** Montre le résultat lui-même : l'image, le son, le texte. Pas un nom de fichier. */
function galerie(id, fichiers, source) {
  const enregistrer = (f) => h("a", { class: "bouton", href: lienFichier(id, f.chemin), download: f.nom.split("/").at(-1) }, "Enregistrer");
  const pied = (f) => h("div", { class: "rang" }, h("span", { title: f.chemin }, f.nom.split("/").at(-1), h("small", {}, taille(f.taille))),
    enregistrer(f), h("button", { class: "bouton", onclick: action(() => api(urlApp(id, "ouvrir"), { chemin: f.chemin })) }, "Voir le dossier"));
  const genre = (f) => (IMAGES.test(f.nom) ? 0 : VIDEOS.test(f.nom) ? 1 : SONS.test(f.nom) ? 2 : TEXTES.test(f.nom) ? 3 : 4);
  const tries = [...fichiers].sort((a, b) => genre(a) - genre(b)).slice(0, 60);
  const images = tries.filter((f) => genre(f) === 0);
  let textes = 0;
  return h("ul", { class: "fichiers" }, tries.map((f) => {
    const g = genre(f);
    const corps = g === 0 ? (images.length === 1 && source ? comparer(id, source, f) : h("img", { src: lienFichier(id, f.chemin), alt: f.nom, loading: "lazy" }))
      : g === 1 ? h("video", { controls: true, src: lienFichier(id, f.chemin) })
        : g === 2 ? h("audio", { controls: true, src: lienFichier(id, f.chemin) })
          : g === 3 && f.taille < 400000 && textes++ < 1 ? apercuTexte(id, f) : null;
    return h("li", { class: g === 0 && images.length > 1 ? "" : "large" }, corps, pied(f));
  }));
}

function boutonCopier(lire) {
  return h("button", { class: "bouton", type: "button", onclick: action(async (e) => {
    await navigator.clipboard.writeText(lire());
    e.target.textContent = "Copié";
    setTimeout(() => { e.target.textContent = "Copier le texte"; }, 1600);
  }) }, "Copier le texte");
}

function apercuTexte(id, f) {
  const texte = h("div", { class: "reponse" }, "…");
  fetch(lienFichier(id, f.chemin)).then((r) => r.text()).then((t) => { texte.textContent = t.slice(0, 200000); });
  return h("div", {}, texte, boutonCopier(() => texte.textContent));
}

/** Avant / après, avec une ligne à faire glisser. Seulement si les deux images se superposent. */
function comparer(id, source, f) {
  const apres = h("img", { src: lienFichier(id, f.chemin), alt: "Après" });
  const avant = h("img", { src: lienFichier(id, source), alt: "Avant" });
  const cadre = h("div", { class: "comparer" }, apres);
  Promise.all([apres.decode(), avant.decode()]).then(() => {
    const ecart = (avant.naturalWidth / avant.naturalHeight) / (apres.naturalWidth / apres.naturalHeight);
    if (Math.abs(ecart - 1) > .02) return;
    const curseur = h("input", { type: "range", min: 0, max: 100, value: 50, "aria-label": "Comparer avant et après",
      oninput: () => cadre.style.setProperty("--coupe", curseur.value + "%") });
    cadre.classList.add("actif");
    cadre.append(h("div", { class: "avant" }, avant), h("span", { class: "gauche" }, "Avant"), h("span", { class: "droite" }, "Après"), curseur);
  }).catch(() => {});
  return cadre;
}

/** Le texte écrit par le programme, sans la tuyauterie : barres de progression, avertissements, journaux. */
const TUYAUTERIE = /^\$ |\d+%\|| [\d.]+ ?[kMG]?i?B\/s|Warning\b|warnings\.warn|^\s*(\[?(INFO|DEBUG|WARN(ING)?)\b|\d{4}-\d\d-\d\d[ T]\d\d:)|^(Downloading|Loading|Using cache|Fetching) /i;
function texteLisible(brut) {
  const lignes = brut.slice(-120000).split("\n").filter((l) => !TUYAUTERIE.test(l));
  return lignes.join("\n").replace(/\n{3,}/g, "\n\n").trim();
}
const avecLiens = (texte) => texte.split(/(https?:\/\/[^\s"'<>)\]]+)/).map((m, i) => (i % 2 ? h("a", { href: m, target: "_blank", rel: "noreferrer" }, m) : m));
const avancement = (brut) => {
  const fin = brut.slice(-1500);
  const p = [...fin.matchAll(/(\d{1,3})(?:\.\d+)?\s?%/g)].at(-1) || null;
  if (p) return Math.min(100, +p[1]);
  const n = [...fin.matchAll(/\b(\d+)\s?\/\s?(\d+)\b/g)].at(-1);
  return n && +n[2] > 1 && +n[1] <= +n[2] ? (100 * n[1]) / n[2] : null;
};

/** Le programme pose une question ? Ses réponses possibles deviennent des boutons. */
function reponsesPossibles(brut) {
  const lignes = brut.trimEnd().split("\n").slice(-25);
  const question = lignes.at(-1) || "";
  if (/[([]\s*(y\/n|yes\/no|o\/n|oui\/non)\s*[)\]]/i.test(question)) {
    const fr = /o\/n|oui/i.test(question), longs = /yes|oui/i.test(question);
    return [["Oui", fr ? (longs ? "oui" : "o") : longs ? "yes" : "y"], ["Non", longs ? (fr ? "non" : "no") : "n"]];
  }
  const menu = [];
  for (const ligne of lignes.slice(0, -1).reverse()) {
    const m = ligne.match(/^\s*[[(]?(\d{1,2}|[a-zA-Z])\s*[\])).:-]+\s+(\S.{0,70})$/);
    if (m) menu.unshift([m[2].trim(), m[1]]);
    else if (menu.length && ligne.trim()) break;
  }
  return menu.length >= 2 && menu.length <= 15 ? menu : [];
}

function saisieConsole(id, entree) {
  const champ = h("input", { "aria-label": "Ta réponse", placeholder: "Ta réponse", autocomplete: "off" });
  const boutons = h("div", { class: "reponses" });
  const envoyer = action(async (texte) => { boutons.replaceChildren(); await api(urlApp(id, "saisie"), { entree, texte }); });
  const zone = h("div", { class: "saisie" }, boutons, h("form", { onsubmit: (e) => {
    e.preventDefault();
    const texte = champ.value;
    champ.value = "";
    envoyer(texte);
  } }, champ, h("button", { class: "bouton jus" }, "Répondre")));
  let vu = "";
  zone.proposer = (brut) => {
    if (brut === vu) return;
    vu = brut;
    boutons.replaceChildren(...reponsesPossibles(brut).map(([titre, valeur]) =>
      h("button", { class: "bouton", type: "button", onclick: () => envoyer(valeur) }, titre)));
  };
  return zone;
}

function vueFormulaire(corps) {
  const { id, entree, detail } = ouverte;
  const session = ouverte;
  const f = entree.formulaire || { champs: [], sous: [] };
  const valeurs = structuredClone(detail.valeurs[entree.id] || depart(entree));
  /** Le bouton dit ce qui va se passer : « Transcrire », « Traduire », « Enlever le fond »… */
  const verbe = () => {
    const sous = f.sous.find((s) => s.nom === valeurs.sous);
    const tache = (sous || f).champs.find((c) => c.verbes);
    const choix = tache && ((sous ? valeurs.sous_valeurs : valeurs).champs?.[tache.cle] ?? tache.defaut);
    return tache?.etiquettes[choix] || sous?.verbe || (sous?.technique ? "Lancer" : entree.verbe);
  };
  const pre = h("pre", { class: "console" }), reponse = h("div", { class: "reponse", hidden: true });
  const titre = h("h3", {}), chrono = h("span", { class: "chrono" }), barreProgres = h("progress", { max: 100, hidden: true });
  const arret = h("button", { class: "bouton", type: "button", hidden: true, onclick: arreter }, "Arrêter");
  const zonePanne = h("div"), zoneFichiers = h("div"), clavier = saisieConsole(id, entree.id);
  const copier = boutonCopier(() => reponse.textContent);
  const coulisses = h("details", { class: "coulisses" }, h("summary", {}, "Détails techniques"), pre);
  const attente = h("div", { class: "attente-resultat" },
    detail.apercu && h("img", { src: srcImage(detail, detail.apercu), alt: "", onerror: (e) => e.target.remove() }),
    h("p", {}, "Ton résultat apparaîtra ici."));
  const bouton = h("button", { class: "bouton jus" });
  coulisses.hidden = clavier.hidden = copier.hidden = true;
  let affiche = "", texteAffiche = null;

  const go = action(async () => {
    const manque = verifier(reglages);
    if (manque) return;
    bouton.disabled = true;
    try { await lancer(valeurs); } catch (e) { bouton.disabled = false; throw e; }
    affiche = "";
    ouverte.suivi = suivi();
  });
  const source = () => {
    const chercher = (g, v) => g?.champs.filter((c) => c.media === "image" && !c.multiple).map((c) => v?.champs?.[c.cle]).find(Boolean)
      || (v?.sous && chercher(g.sous.find((s) => s.nom === v.sous), v.sous_valeurs));
    return chercher(f, detail.valeurs[entree.id]);
  };
  const suivi = () => suivreJournal(id, entree.id, pre, (r) => {
    if (ouverte !== session || !r) return;
    if (r.url) { vueProgramme(corps); return; } // il a ouvert sa propre page : on la montre
    const marche = enMarche(r.etat), brut = pre.textContent;
    chrono.textContent = duree(r.duree);
    attente.hidden = true;
    const lisible = texteLisible(brut);
    if (lisible !== texteAffiche) { texteAffiche = lisible; reponse.replaceChildren(...avecLiens(lisible)); }
    const attend = marche && /[?:>»)\]]\s*$/.test(brut) && !brut.endsWith("\n") && !/%/.test(brut.slice(-200));
    clavier.hidden = !attend;
    if (attend) clavier.proposer(brut);
    if (marche) {
      const p = avancement(brut);
      if (p === null) barreProgres.removeAttribute("value"); else barreProgres.value = p;
      titre.textContent = p === null ? "C'est en cours…" : `C'est en cours : ${Math.round(p)} %`;
    }
    if (r.etat === affiche && !marche) return;
    affiche = r.etat;
    coulisses.hidden = false;
    arret.hidden = barreProgres.hidden = !marche;
    bouton.disabled = marche;
    bouton.textContent = marche ? "En cours…" : verbe();
    if (!marche) titre.textContent = { termine: "C'est prêt", erreur: "Ça n'a pas marché", arrete: "Arrêté" }[r.etat];
    // Quand il y a des fichiers, ce sont eux le résultat ; le texte reste dans les détails.
    const parFichier = r.fichiers.length > 0;
    reponse.hidden = !lisible || (!marche && (parFichier || r.etat === "erreur"));
    copier.hidden = reponse.hidden || marche;
    if (!marche && !lisible && !parFichier && r.etat === "termine") { reponse.hidden = false; reponse.textContent = "Le programme a fini son travail sans rien afficher."; }
    zonePanne.replaceChildren(...(r.etat === "erreur" ? [cartePanne(r, async () => go())] : []));
    zoneFichiers.replaceChildren(...(parFichier ? [galerie(id, r.fichiers, source())] : []));
  });

  const reglages = h("div", {}, ...formulaire(f, valeurs));
  bouton.textContent = verbe();
  corps.append(h("div", { class: "atelier" },
    h("form", { novalidate: true, onchange: () => { if (!bouton.disabled) bouton.textContent = verbe(); }, onsubmit: (e) => { e.preventDefault(); go(); } },
      detail.description && h("p", { class: "presentation" }, detail.description),
      detail.avertissements.map((a) => h("p", { class: "note" }, a)),
      reglages, h("div", { class: "lancer" }, bouton)),
    h("section", { class: "resultat", "aria-label": "Résultat" },
      h("div", { class: "etat" }, titre, chrono, h("span", { class: "espace" }), arret), barreProgres,
      attente, zonePanne, zoneFichiers, reponse, copier, clavier, coulisses)));
  ouverte.suivi = suivi();
}

/** Programmes qui dialoguent : une conversation, avec des boutons quand les réponses sont connues. */
function vueConsole(corps) {
  const { id, entree } = ouverte;
  const session = ouverte;
  const pre = h("pre", { class: "conversation" }), zonePanne = h("div"), zoneFichiers = h("div"), clavier = saisieConsole(id, entree.id);
  let affiche = "";
  corps.append(h("div", { class: "terminal" }, zonePanne, zoneFichiers, pre, clavier));
  const go = action(async () => { await lancer({}); affiche = ""; ouverte.suivi = suivi(); });
  const suivi = () => suivreJournal(id, entree.id, pre, (r) => {
    if (ouverte !== session) return;
    if (!r) { go(); return; }
    if (r.url) { vueProgramme(corps); return; } // il a ouvert sa propre page : on la montre
    const commande = pre.firstChild;
    if (commande?.data.startsWith("$ ")) commande.data = commande.data.replace(/^\$ .*\n?/, "");
    clavier.hidden = !enMarche(r.etat);
    if (enMarche(r.etat)) clavier.proposer(pre.textContent);
    if (r.etat + r.url === affiche) return;
    affiche = r.etat + r.url;
    zonePanne.replaceChildren(...(r.etat === "erreur" ? [cartePanne(r, async () => go())] : []));
    zoneFichiers.replaceChildren(...(r.fichiers.length ? [galerie(id, r.fichiers)] : []));
    outilsEntree(
      r.url && h("button", { class: "bouton jus", onclick: () => window.open(r.url, "_blank") }, "Ouvrir la page"),
      enMarche(r.etat) ? h("button", { class: "bouton", onclick: arreter }, "Arrêter")
        : h("button", { class: "bouton jus", onclick: go }, "Recommencer"));
  });
  ouverte.suivi = suivi();
}

// ------------------------------------------------------------------ construction des réglages

let compteur = 0;

/** Signale le premier champ obligatoire resté vide. Renvoie true s'il en manque un. */
function verifier(zone) {
  zone.querySelectorAll(".manque").forEach((e) => e.classList.remove("manque"));
  const vide = [...zone.querySelectorAll("[data-requis]")].find((e) => !e.valeurActuelle().trim());
  if (!vide) return false;
  vide.classList.add("manque");
  vide.scrollIntoView({ block: "center", behavior: "smooth" });
  vide.querySelector("button, input, textarea, select")?.focus({ preventScroll: true });
  return true;
}

function formulaire(f, valeurs) {
  valeurs.champs ||= {};
  const groupe = (nom) => f.champs.filter((c) => c.groupe === nom).map((c) => champ(c, valeurs.champs));
  const nombre = (nom) => f.champs.filter((c) => c.groupe === nom).length;
  const blocs = [];
  if (f.sous.length) {
    const cible = h("div");
    const visibles = f.sous.filter((s) => !s.technique), cachees = f.sous.filter((s) => s.technique);
    if (!f.sous.some((s) => s.nom === valeurs.sous) && (f.sous_requis || visibles.length === 1)) valeurs.sous = (actionEvidente(f) || visibles[0]).nom;
    const montrer = () => {
      const s = f.sous.find((x) => x.nom === valeurs.sous);
      cible.replaceChildren(...(s ? formulaire(s, (valeurs.sous_valeurs ||= {})) : []));
    };
    const nom = "action-" + ++compteur;
    const carte = (s) => h("label", {}, h("input", { type: "radio", name: nom, checked: s.nom === valeurs.sous,
      onchange: () => { valeurs.sous = s.nom; valeurs.sous_valeurs = {}; montrer(); } }), h("strong", {}, s.titre), s.aide && h("span", {}, s.aide));
    if (f.sous.length > 1) {
      const autres = h("div", { class: "cartes", hidden: !cachees.some((s) => s.nom === valeurs.sous) }, cachees.map(carte));
      blocs.push(h("fieldset", { class: "champ" }, h("legend", {}, "Que veux-tu faire ?"), h("div", { class: "cartes" }, visibles.map(carte)), autres,
        cachees.length > 0 && autres.hidden && h("button", { class: "lien", type: "button", onclick: (e) => { autres.hidden = false; e.target.remove(); } }, "Autres actions")));
    }
    blocs.push(cible);
    montrer();
  }
  blocs.push(...groupe("principal"));
  if (nombre("plus") + nombre("technique")) {
    const contenu = h("div");
    const remplir = async () => {
      if (contenu.childElementCount) return;
      contenu.append(h("p", { class: "note" }, "Un instant…"));
      await Promise.race([ouverte?.detail.reste, new Promise((fin) => setTimeout(fin, 3000))]);
      const technique = nombre("technique") > 0 && h("details", { class: "options" }, h("summary", {}, "Réglages techniques"),
        h("p", { class: "note" }, "Ils sont déjà bien réglés. Change-les seulement si tu sais à quoi ils servent."), groupe("technique"));
      const filtre = nombre("plus") + nombre("technique") > 14 && h("input", { type: "search", class: "filtre", placeholder: "Chercher un réglage", "aria-label": "Chercher un réglage",
        oninput: (e) => {
          const mots = e.target.value.toLowerCase();
          contenu.querySelectorAll(".champ").forEach((c) => { c.hidden = !c.textContent.toLowerCase().includes(mots); });
          if (technique) technique.open = !!mots;
        } });
      contenu.replaceChildren(...[filtre, ...groupe("plus"), technique].filter(Boolean));
    };
    blocs.push(h("details", { class: "options", ontoggle: remplir }, h("summary", {}, "Plus de réglages"), contenu));
  }
  return blocs.flat().filter(Boolean);
}

const MEDIAS = {
  image: ["ton image", "tes images", "image/*"], video: ["ta vidéo", "tes vidéos", "video/*"], audio: ["ton fichier audio", "tes fichiers audio", "audio/*,video/*"],
  pdf: ["ton PDF", "tes PDF", ".pdf"], tableau: ["ton tableau", "tes tableaux", ".csv,.tsv,.xlsx,.xls"], texte: ["ton document", "tes documents", ""], fichier: ["ton fichier", "tes fichiers", ""],
};
const nomCourt = (chemin) => chemin.split(/[\\/]/).filter(Boolean).at(-1) || chemin;

/** Les langues s'affichent en français, quelle que soit la façon dont le projet les écrit. */
function etiquettesLangues(choix) {
  const fr = new Intl.DisplayNames(["fr"], { type: "language" }), en = new Intl.DisplayNames(["en"], { type: "language" });
  const parNom = new Map();
  for (const a of "abcdefghijklmnopqrstuvwxyz") for (const b of "abcdefghijklmnopqrstuvwxyz") {
    const nom = en.of(a + b);
    if (nom !== a + b) parNom.set(nom.toLowerCase(), a + b);
  }
  const vus = new Map();
  for (const v of choix) {
    const code = /^[a-z]{2,3}([-_][a-z]{2,4})?$/i.test(v) ? v.replace("_", "-") : parNom.get(v.toLowerCase());
    let nom = v;
    try { nom = code ? fr.of(code) : v; } catch { /* pas un code de langue */ }
    nom = nom[0].toUpperCase() + nom.slice(1);
    if (!vus.has(nom)) vus.set(nom, v);
  }
  return [...vus].map(([nom, v]) => [v, nom]).sort((a, b) => a[1].localeCompare(b[1], "fr"));
}

function champ(c, valeurs) {
  const id = "champ-" + ++compteur;
  const valeur = valeurs[c.cle];
  const defaut = c.defaut === null || c.defaut === undefined ? "" : String(c.defaut);
  const noter = (v) => { valeurs[c.cle] = v; ouverte.touche = true; bloc?.classList.remove("manque"); };
  const aide = c.aide && h("small", { id: id + "-aide" }, c.aide);
  const decrit = { "aria-describedby": c.aide ? id + "-aide" : null };
  let bloc = null;
  /** Un champ avec son titre, son contrôle et son explication. */
  const monter = (controle, { groupe = false, cote = null } = {}) => {
    bloc = h(groupe ? "fieldset" : "div", { class: "champ" },
      groupe ? h("legend", {}, c.libelle) : h("div", { class: "titre" }, h("label", { for: id }, c.libelle), cote), controle, aide,
      c.requis && h("em", { class: "rappel", role: "alert" }, c.genre === "choix" ? "Fais ton choix ici." : ["fichier", "dossier"].includes(c.genre) ? "Il me faut ça pour commencer." : "Remplis ça pour commencer."));
    if (c.requis) {
      bloc.dataset.requis = "";
      bloc.valeurActuelle = () => String(valeurs[c.cle] ?? defaut);
    }
    return bloc;
  };

  if (c.genre === "bascule") {
    return h("div", { class: "champ" }, h("label", { class: "interrupteur" },
      h("input", { type: "checkbox", checked: valeur ?? !!c.defaut, onchange: (e) => noter(e.target.checked) }),
      h("span", {}, c.libelle), aide));
  }

  if (c.genre === "choix" && !c.multiple) return champChoix();
  if (c.style === "couleur") return champCouleur();
  if (["fichier", "dossier"].includes(c.genre)) return champFichier();
  if (c.style === "cases") {
    const parts = String(valeur ?? defaut).split("\n");
    return monter(h("div", { class: "cases" }, Array.from({ length: c.cases }, (_, i) => h("input", { type: "number", step: "any", value: parts[i] ?? "",
      "aria-label": `${c.libelle}, valeur ${i + 1}`, oninput: (e) => { parts[i] = e.target.value; noter(parts.every(Boolean) ? parts.join("\n") : ""); } }))), { groupe: true });
  }
  if (["entier", "nombre"].includes(c.genre) && !c.multiple) return champNombre();
  if (c.genre === "zone" || c.multiple) {
    const exemple = c.style === "lien" ? "Colle ton lien ici (un par ligne)" : c.multiple ? "Un par ligne" : c.exemple;
    return monter(h("textarea", { id, ...decrit, value: valeur ?? defaut, rows: c.multiple ? 2 : 4, placeholder: exemple && !c.multiple ? "Par exemple : " + exemple : exemple,
      oninput: (e) => noter(e.target.value) }));
  }
  return monter(h("input", { id, ...decrit, value: valeur ?? "", autocomplete: "off", spellcheck: "false",
    type: c.genre === "secret" ? "password" : "text",
    placeholder: c.style === "lien" ? "Colle le lien ici" : c.exemple && !defaut ? "Par exemple : " + c.exemple : defaut,
    oninput: (e) => noter(e.target.value) }));

  function champChoix() {
    const choisie = valeur ?? defaut;
    const paires = c.style === "langue" ? etiquettesLangues(c.choix) : c.choix.map((v) => [v, c.etiquettes?.[v] || v]);
    const court = paires.length <= 5 && paires.map((p) => p[1]).join("").length < 48 && !c.souple;
    const connue = c.choix.includes(choisie);
    if (court) {
      const options = defaut || c.requis ? paires : [["", "Automatique"], ...paires];
      return monter(h("div", { class: "segments" }, options.map(([v, nom]) => h("label", {},
        h("input", { type: "radio", name: id, value: v, checked: v === choisie, onchange: () => noter(v) }), nom))), { groupe: true });
    }
    const autre = h("input", { hidden: !choisie || connue, value: connue ? "" : choisie, placeholder: "Écris ta valeur", "aria-label": `${c.libelle}, autre valeur`,
      oninput: (e) => noter(e.target.value) });
    const option = ([v, nom]) => h("option", { value: v, selected: v === choisie }, nom);
    const conseilles = paires.length > 8 ? paires.filter(([v]) => v === defaut || c.conseilles?.includes(v)) : [];
    return monter([h("select", { id, ...decrit, onchange: (e) => {
      autre.hidden = e.target.value !== "\0";
      noter(autre.hidden ? e.target.value : autre.value);
      if (!autre.hidden) autre.focus();
    } },
      (!defaut || !c.choix.includes(defaut)) && h("option", { value: "" }, c.requis ? "Choisir…" : "Automatique"),
      conseilles.length ? [h("optgroup", { label: "Conseillés" }, conseilles.map(option)),
        h("optgroup", { label: "Tous" }, paires.filter((p) => !conseilles.includes(p)).map(option))] : paires.map(option),
      c.souple && h("option", { value: "\0", selected: !autre.hidden }, "Autre…")), c.souple && autre]);
  }

  function champNombre() {
    const depart = valeur ?? defaut;
    if (c.style === "hasard") {
      const nombre = h("input", { id, ...decrit, type: "number", value: valeur ?? "", placeholder: "Différent à chaque fois", oninput: (e) => noter(e.target.value) });
      return monter(h("div", { class: "avec-bouton" }, nombre, h("button", { class: "bouton", type: "button", onclick: () => {
        nombre.value = Math.floor(Math.random() * 1e9);
        noter(nombre.value);
      } }, "Tirer au hasard")));
    }
    if (!c.bornes) {
      const nombre = h("input", { id, ...decrit, type: "number", step: c.genre === "nombre" ? "any" : 1, value: valeur ?? "", placeholder: defaut || "Automatique", oninput: (e) => noter(e.target.value) });
      const pas = (sens) => () => { nombre.value = String((parseFloat(nombre.value || defaut || 0) || 0) + sens); noter(nombre.value); };
      return monter(h("div", { class: "pas-a-pas" }, h("button", { class: "bouton", type: "button", "aria-label": "Moins", onclick: pas(-1) }, "−"), nombre,
        h("button", { class: "bouton", type: "button", "aria-label": "Plus", onclick: pas(1) }, "+")));
    }
    const { min, max, pas } = c.bornes;
    const milieu = Math.round((min + (max - min) / 2) / pas) * pas;
    const remplir = () => glissiere.style.setProperty("--rempli", `${(100 * (glissiere.value - min)) / (max - min)}%`);
    const glissiere = h("input", { id, ...decrit, type: "range", min, max, step: pas, value: depart === "" ? milieu : depart, oninput: () => {
      exact.value = glissiere.value;
      noter(glissiere.value);
      remplir();
    } });
    // On peut aussi taper une valeur précise, même hors du curseur.
    const exact = h("input", { type: "number", class: "exact", step: "any", value: depart === "" ? "" : depart, "aria-label": `${c.libelle}, valeur précise`,
      placeholder: "Auto", oninput: () => { if (exact.value) glissiere.value = exact.value; noter(exact.value); remplir(); } });
    remplir();
    const bouts = c.reperes && h("div", { class: "reperes" }, h("span", {}, c.reperes[0]), h("span", {}, c.reperes[1]));
    return monter(bouts ? h("div", {}, glissiere, bouts) : glissiere, { cote: exact });
  }

  function champCouleur() {
    const lignes = String(valeur ?? "").split("\n").map(Number);
    const hexa = c.format === "hex" ? (valeur || defaut || "#ffffff") : lignes.length >= 3 ? "#" + lignes.slice(0, 3).map((n) => n.toString(16).padStart(2, "0")).join("") : "#ffffff";
    const ecrire = (h6) => (c.format === "hex" ? h6 : [1, 3, 5].map((i) => parseInt(h6.slice(i, i + 2), 16)).concat(c.format === "rgba" ? [255] : []).join("\n"));
    const pastille = h("input", { id, type: "color", value: hexa, oninput: () => { perso.checked = true; noter(ecrire(pastille.value)); } });
    const perso = h("input", { type: "radio", name: id, checked: !!valeur, onchange: () => noter(ecrire(pastille.value)) });
    const transparent = c.format === "rgba" && defaut.split("\n")[3] === "0";
    return monter(h("div", { class: "segments" },
      h("label", {}, h("input", { type: "radio", name: id, checked: !valeur, onchange: () => noter("") }), transparent ? "Transparent" : "Normal"),
      h("label", { class: "teinte" }, perso, "Une couleur", pastille)), { groupe: true });
  }

  function champFichier() {
    let chemins = String(valeur || "").split("\n").filter(Boolean);
    const estDossier = c.genre === "dossier";
    const [un, plusieurs, accepte] = MEDIAS[c.media] || MEDIAS.fichier;
    const quoi = estDossier ? "un dossier" : c.multiple ? plusieurs : un;
    const zone = h("div", { class: "depose" });
    const poser = (nouveaux) => {
      if (!nouveaux.length) return;
      chemins = c.multiple ? [...new Set([...chemins, ...nouveaux])] : [nouveaux[0]];
      noter(chemins.join("\n"));
      dessiner();
    };
    const deposer = action(async (fichiers) => {
      const recus = [];
      for (const fichier of [...fichiers].slice(0, c.multiple ? 200 : 1)) {
        recus.push((await api(urlApp(ouverte.id, "deposer?nom=" + encodeURIComponent(fichier.name)), fichier, true)).chemin);
      }
      poser(recus);
    });
    const parcourir = (genre) => (native
      ? action(async () => poser((await api("choisir", { genre, multiple: c.multiple && genre === "fichier" })).chemins))
      : () => { const i = h("input", { type: "file", accept: accepte, multiple: c.multiple, onchange: () => deposer(i.files) }); i.click(); });
    const vignette = (chemin) => {
      const lien = lienFichier(ouverte.id, chemin);
      return IMAGES.test(chemin) ? h("img", { src: lien, alt: "", onerror: (e) => e.target.remove() })
        : VIDEOS.test(chemin) ? h("video", { src: lien, controls: true, muted: true }) : SONS.test(chemin) ? h("audio", { src: lien, controls: true }) : null;
    };
    const dessiner = () => {
      zone.classList.toggle("rempli", chemins.length > 0);
      if (chemins.length) {
        zone.replaceChildren(...chemins.map((chemin) => h("div", { class: "choisi" }, vignette(chemin), h("div", {}, h("span", { title: chemin }, nomCourt(chemin)),
          h("button", { class: "lien", type: "button", onclick: () => { chemins = chemins.filter((x) => x !== chemin); noter(chemins.join("\n")); dessiner(); } }, "Retirer")))),
          h("button", { class: "bouton", type: "button", onclick: parcourir(estDossier ? "dossier" : "fichier") }, c.multiple ? "En ajouter" : "Changer"));
      } else if (estDossier && !native) {
        zone.replaceChildren(h("input", { id, placeholder: "Emplacement du dossier", oninput: (e) => noter(e.target.value) }));
      } else {
        zone.replaceChildren(...[h("button", { class: "inviter", id, type: "button", ...decrit, onclick: parcourir(estDossier ? "dossier" : "fichier") },
          h("strong", {}, estDossier ? "Choisir un dossier" : `Dépose ${quoi} ici`), !estDossier && h("span", {}, "ou clique pour choisir")),
          c.dossier_possible && native && h("button", { class: "lien", type: "button", onclick: parcourir("dossier") }, "Choisir tout un dossier")].filter(Boolean));
      }
    };
    if (!estDossier) {
      zone.addEventListener("dragover", () => zone.classList.add("dessus-zone"));
      zone.addEventListener("dragleave", () => zone.classList.remove("dessus-zone"));
      zone.addEventListener("drop", (e) => { zone.classList.remove("dessus-zone"); deposer(e.dataTransfer.files); });
    }
    dessiner();
    return monter(zone);
  }
}

// ------------------------------------------------------------------ boucle

async function boucle() {
  let attente = 600;
  try {
    if (ouverte?.suivi) await ouverte.suivi();
    else if (!ouverte) {
      const apps = await actualiserAccueil();
      if (!apps.some((a) => a.etat === "installation")) attente = 1500;
    }
  } catch (e) {
    attente = 3000;
    if (!$("avis").childElementCount) avis(e.message);
  }
  setTimeout(boucle, attente);
}
boucle();
