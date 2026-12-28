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
  const donnees = await reponse.json();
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
  const mots = nom.split(/\s+/).filter(Boolean);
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
  actualiserFiches(donnees.apps);
  return donnees.apps;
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
  zone.hidden = false;
  $("mes-apps").hidden = true;
  if (page === 1) {
    quete = { texte, tri, page, fiches: [], suite: false };
    zone.replaceChildren(h("div", { class: "attente", role: "status" }, "Je parcours GitHub et je lis la page des projets les plus prometteurs…"));
  }
  let r;
  try {
    r = await api(`chercher?q=${encodeURIComponent(texte)}&tri=${tri}&page=${page}`);
  } catch (e) {
    if (numero !== numeroQuete) return;
    const delai = Number(e.message.match(/dans (\d+) s/)?.[1]);
    zone.replaceChildren(h("div", { class: "attente", role: "alert" }, e.message,
      h("button", { class: "bouton", onclick: () => chercher(tri) }, "Réessayer")));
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
  const { fiches, tri, suite, page, texte } = quete;
  const options = [["", "Les plus adaptés"], ["etoiles", "Les plus populaires"], ["recents", "Les plus récents"]];
  $("resultats").replaceChildren(
    h("div", { class: "resume" },
      h("h2", {}, fiches.length ? `${fiches.length} programmes pour « ${texte} »` : `Rien trouvé pour « ${texte} »`),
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
      h("div", { class: "infos" }, `${f.auteur} · ${nombre(f.etoiles)} étoiles${f.langage ? " · " + f.langage : ""}`),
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
  envois.set(f.depot, { etat: "installation", progression: 0 });
  document.querySelectorAll(`[data-depot="${CSS.escape(f.depot)}"]`).forEach((b) => etatBouton(b, envois.get(f.depot)));
  try {
    const app = await api("installer", { depot: f.depot });
    envois.set(f.depot, app);
    if (preferences.francais) await api(urlApp(app.id, "langue"), { actif: true });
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
    avis("J'installe le traducteur, une seule fois (environ 300 Mo)…");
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

/** Traduit les libellés et les explications du formulaire d'une app. */
async function traduireDetail(detail) {
  const cibles = [[detail, "description"]];
  const visiter = (f) => {
    for (const c of f?.champs || []) cibles.push([c, "libelle"], [c, "aide"]);
    for (const s of f?.sous || []) { cibles.push([s, "aide"]); visiter(s); }
  };
  detail.entrees.forEach((e) => visiter(e.formulaire));
  const textes = await enFrancais(cibles.map(([o, k]) => o[k] || ""));
  cibles.forEach(([o, k], i) => { o[k] = textes[i]; });
}

const cadreDe = (source) => [...cadres.values()].find((c) => c.el.contentWindow === source);

/** Les pages des apps demandent leurs traductions par message (voir traduire-page.js). */
addEventListener("message", action(async (e) => {
  const cadre = cadreDe(e.source);
  if (!cadre || !e.data?.juice) return;
  if (e.data.juice === "pret") {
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
  if (detail.francais && detail.etat === "prete") await traduireDetail(detail).catch((e) => avis(e.message));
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
    h("button", { onclick: action(() => api(urlApp(detail.id, "ouvrir"), {})) }, "Ouvrir le dossier"),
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
    h("span", { class: "espace" }), h("span", { id: "outils-entree", class: "actions", style: { margin: "0", "flex-wrap": "nowrap" } }),
    prete && h("button", { class: "bouton", onclick: basculerLangue }, detail.francais ? "Version originale" : "Traduire en français"),
    h("div", { class: "menu" }, boutonMenu, menu));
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
    h("p", {}, "Le projet, ses dépendances et les fichiers qu'il a créés dans son dossier seront effacés."),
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
  corps.replaceChildren(h("form", { style: { "max-width": "620px", margin: "0 auto", padding: "36px 32px" }, onsubmit: (e) => {
    e.preventDefault();
    action(() => demarrerProgramme(corps, valeurs))();
  } },
    h("h3", { style: { "font-size": "24px", "margin-bottom": "6px" } }, "Options de lancement"),
    detail.description && h("p", { class: "presentation" }, detail.description),
    champsAvecExemples(entree, valeurs),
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

function saisieConsole(id, entree) {
  const champ = h("input", { "aria-label": "Répondre au programme", placeholder: "Répondre au programme, puis Entrée", autocomplete: "off" });
  return h("form", { class: "saisie", onsubmit: action(async (e) => {
    e.preventDefault();
    const texte = champ.value;
    champ.value = "";
    await api(urlApp(id, "saisie"), { entree, texte });
  }) }, champ, h("button", { class: "bouton" }, "Envoyer"));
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
  if (p?.reparation === "reinstaller") boutons.push(h("button", { class: "bouton jus", onclick: action(reinstaller) }, "Réinstaller"));
  return h("div", { class: "panne", role: "alert" },
    h("p", {}, h("strong", {}, "Le programme s'est arrêté sur une erreur.")),
    h("p", {}, p ? p.message : "Le détail est dans le journal ci-dessous. Le mode d'emploi du projet donne parfois la solution."),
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
  if (cadre.traduisible) cadre.el.contentWindow.postMessage({ juice: "langue", actif: cadre.francais }, "*");
  for (const [c, { el }] of cadres) el.hidden = c !== cle;
  $("cadres").hidden = false;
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
  corps.replaceChildren(h("div", { class: "centre" }, cube, titre, derniere, aide, zonePanne, actions));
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
        page && h("button", { class: "bouton", onclick: () => window.open(r.url, "_blank") }, "Voir dans le navigateur"),
        boutonOptions(),
        h("button", { class: "bouton", onclick: basculerJournal }, "Journal"),
        h("button", { class: "bouton", onclick: arreter }, "Arrêter"));
    } else outilsEntree();
    if (r.etat === "pret") {
      cube.style.setProperty("--niveau", 100);
      cube.className = `cube geant jus-${detail.couleur} plein-de-jus`;
      if (entree.genre === "bureau") {
        titre.textContent = "L'app est ouverte dans sa propre fenêtre";
        aide.textContent = "Si tu ne la vois pas, regarde dans la barre des tâches.";
      } else if (r.integrable) montrerCadre(cle, r.url);
      else {
        titre.textContent = "L'app est ouverte dans ton navigateur";
        aide.textContent = "Ce projet refuse d'être affiché à l'intérieur d'une autre fenêtre.";
        actions.append(h("button", { class: "bouton jus", onclick: () => window.open(r.url, "_blank") }, "Ouvrir la page"));
        if (ouverteDehors !== r.url) { ouverteDehors = r.url; window.open(r.url, "_blank"); }
      }
    } else if (!enMarche(r.etat)) {
      retirerCadre(cle);
      $("cadres").hidden = true;
      $("cadres").classList.remove("avec-journal");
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

// ------------------------------------------------------------------ scripts : formulaire et résultat

const IMAGES = /\.(png|jpe?g|gif|webp|bmp|svg|ico|avif)$/i, SONS = /\.(mp3|wav|ogg|flac|m4a|opus)$/i, VIDEOS = /\.(mp4|webm|mov|mkv|m4v)$/i;
const taille = (o) => (o < 1024 ? `${o} o` : o < 1048576 ? `${(o / 1024).toFixed(0)} Ko` : `${(o / 1048576).toFixed(1).replace(".", ",")} Mo`);

function galerie(id, fichiers) {
  const images = fichiers.filter((f) => IMAGES.test(f.nom));
  const autres = fichiers.filter((f) => !IMAGES.test(f.nom));
  const rang = (f) => h("div", { class: "rang" }, h("span", { title: f.chemin }, `${f.nom} · ${taille(f.taille)}`),
    h("button", { class: "lien", onclick: action(() => api(urlApp(id, "ouvrir"), { chemin: f.chemin })) }, "Dossier"));
  return h("ul", { class: "fichiers" },
    images.slice(0, 60).map((f) => h("li", { class: images.length === 1 ? "seul" : "" },
      h("img", { src: lienFichier(id, f.chemin), alt: f.nom, loading: "lazy" }), rang(f))),
    autres.slice(0, 60).map((f) => h("li", { class: "large" },
      SONS.test(f.nom) ? h("audio", { controls: true, src: lienFichier(id, f.chemin) })
        : VIDEOS.test(f.nom) ? h("video", { controls: true, src: lienFichier(id, f.chemin) }) : null, rang(f))));
}

const duree = (s) => (s < 60 ? `${s.toFixed(s < 10 ? 1 : 0).replace(".", ",")} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);

function vueFormulaire(corps) {
  const { id, entree, detail } = ouverte;
  const session = ouverte;
  const f = entree.formulaire || { champs: [], sous: [] };
  const valeurs = structuredClone(detail.valeurs[entree.id] || depart(entree));
  const pre = h("pre", { class: "console" });
  const titre = h("h3", {}, "Résultat"), chrono = h("span", { style: { color: "var(--discret)" } });
  const arret = h("button", { class: "bouton", hidden: true, onclick: arreter }, "Arrêter");
  const zonePanne = h("div"), zoneFichiers = h("div"), clavier = saisieConsole(id, entree.id);
  const attente = h("div", {}, h("p", { class: "presentation" }, "Remplis le formulaire et lance : la réponse et les fichiers créés apparaîtront ici."),
    detail.apercu && h("figure", { class: "apercu" }, h("img", { src: srcImage(detail, detail.apercu), alt: "", onerror: (e) => e.target.parentElement.remove() }),
      h("figcaption", {}, "Image de la page GitHub du projet")));
  const bouton = h("button", { class: "bouton jus" }, "Lancer");
  pre.hidden = clavier.hidden = true;
  let affiche = "";

  const go = action(async () => {
    bouton.disabled = true;
    try { await lancer(valeurs); } catch (e) { bouton.disabled = false; throw e; }
    affiche = "";
    ouverte.suivi = suivi();
  });
  const suivi = () => suivreJournal(id, entree.id, pre, (r) => {
    if (ouverte !== session || !r) return;
    const marche = enMarche(r.etat);
    chrono.textContent = duree(r.duree);
    if (r.etat === affiche) return;
    affiche = r.etat;
    attente.hidden = true;
    pre.hidden = false;
    clavier.hidden = arret.hidden = !marche;
    bouton.disabled = marche;
    bouton.textContent = marche ? "En cours…" : "Lancer";
    titre.textContent = marche ? "En cours" : { termine: "Terminé", erreur: "Échec", arrete: "Arrêté" }[r.etat];
    zonePanne.replaceChildren(...(r.etat === "erreur" ? [cartePanne(r, async () => go())] : []));
    zoneFichiers.replaceChildren(...(r.fichiers.length ? [galerie(id, r.fichiers)] : []));
  });

  corps.append(h("div", { class: "atelier" },
    h("form", { onsubmit: (e) => { e.preventDefault(); go(); } },
      detail.description && h("p", { class: "presentation" }, detail.description),
      detail.avertissements.map((a) => h("p", { class: "note" }, a)),
      champsAvecExemples(entree, valeurs),
      h("div", { class: "lancer" }, bouton)),
    h("section", { class: "resultat", "aria-label": "Résultat" },
      h("div", { class: "etat" }, titre, chrono, h("span", { class: "espace" }), arret),
      attente, zonePanne, zoneFichiers, pre, clavier)));
  ouverte.suivi = suivi();
}

function vueConsole(corps) {
  const { id, entree } = ouverte;
  const session = ouverte;
  const pre = h("pre", { class: "console" }), zonePanne = h("div"), zoneFichiers = h("div");
  let affiche = "";
  corps.append(h("div", { class: "terminal" }, zonePanne, zoneFichiers, pre, saisieConsole(id, entree.id)));
  const go = action(async () => { await lancer({}); affiche = ""; ouverte.suivi = suivi(); });
  const suivi = () => suivreJournal(id, entree.id, pre, (r) => {
    if (ouverte !== session) return;
    if (!r) { go(); return; }
    if (r.etat + r.url === affiche) return;
    affiche = r.etat + r.url;
    zonePanne.replaceChildren(...(r.etat === "erreur" ? [cartePanne(r, async () => go())] : []));
    zoneFichiers.replaceChildren(...(r.fichiers.length ? [galerie(id, r.fichiers)] : []));
    outilsEntree(
      r.url && h("button", { class: "bouton jus", onclick: () => window.open(r.url, "_blank") }, "Ouvrir la page"),
      enMarche(r.etat) ? h("button", { class: "bouton", onclick: arreter }, "Arrêter")
        : h("button", { class: "bouton jus", onclick: go }, "Relancer"));
  });
  ouverte.suivi = suivi();
}

// ------------------------------------------------------------------ construction du formulaire

let compteur = 0;

/** Le formulaire, précédé des exemples trouvés sur la page GitHub : un clic le remplit. */
function champsAvecExemples(entree, valeurs) {
  const f = entree.formulaire || { champs: [], sous: [] };
  const zone = h("div", {}, formulaire(f, valeurs, true));
  if (!entree.exemples?.length) return zone;
  return [h("div", { class: "exemples" }, h("span", {}, "Exemples de la page GitHub"),
    entree.exemples.slice(0, 5).map((e) => h("button", { type: "button", title: e.titre, onclick: () => {
      for (const cle of Object.keys(valeurs)) delete valeurs[cle];
      Object.assign(valeurs, structuredClone(e.valeurs));
      zone.replaceChildren(...formulaire(f, valeurs, true));
    } }, e.titre))), zone];
}

function formulaire(f, valeurs, libre = false) {
  valeurs.champs ||= {};
  const requis = f.champs.filter((c) => c.requis);
  let courants = f.champs.filter((c) => !c.requis), avances = [];
  if (courants.length > 8) {
    // Beaucoup d'options : on met en avant les plus parlantes, le reste se déplie.
    const interet = (c) => (c.vedette ? -5 : 0) + ({ zone: 0, fichier: 1, dossier: 2, sortie: 2, choix: 3, secret: 4 }[c.genre] ?? 5) - (c.aide ? .5 : 0);
    const devant = new Set([...courants].sort((a, b) => interet(a) - interet(b)).slice(0, Math.max(6, courants.filter((c) => c.vedette).length)));
    avances = courants.filter((c) => !devant.has(c));
    courants = courants.filter((c) => devant.has(c));
  }
  const bloc = [...requis, ...courants].map((c) => champ(c, valeurs.champs));
  const plus = avances.map((c) => champ(c, valeurs.champs));
  if (libre) {
    const id = "libre-" + ++compteur;
    plus.push(h("div", { class: "champ" }, h("label", { for: id }, "Arguments supplémentaires"),
      h("input", { id, value: valeurs.libre || "", placeholder: "--exemple valeur", spellcheck: "false",
        oninput: (e) => { valeurs.libre = e.target.value; } }),
      h("small", {}, "Pour les habitués : ajoutés tels quels à la commande.")));
  }
  const details = plus.length ? h("details", { class: "options" },
    h("summary", {}, avances.length ? `Toutes les options (${avances.length})` : "Avancé"), plus) : null;

  let zoneSous = null;
  if (f.sous.length) {
    const cible = h("div");
    const noms = f.sous.map((s) => s.nom);
    if (!noms.includes(valeurs.sous) && f.sous_requis) valeurs.sous = actionEvidente(f)?.nom || noms[0];
    const montrer = () => {
      const s = f.sous.find((x) => x.nom === valeurs.sous);
      cible.replaceChildren(...(s ? formulaire(s, (valeurs.sous_valeurs ||= {})) : []));
    };
    const id = "sous-" + ++compteur;
    zoneSous = [h("div", { class: "champ" }, h("label", { for: id }, "Que veux-tu faire ?"),
      h("select", { id, onchange: (e) => { valeurs.sous = e.target.value; valeurs.sous_valeurs = {}; montrer(); } },
        !f.sous_requis && h("option", { value: "" }, "—"),
        f.sous.map((s) => h("option", { value: s.nom, selected: s.nom === valeurs.sous }, s.aide ? `${s.nom} : ${s.aide}` : s.nom)))), cible];
    montrer();
  }
  return [zoneSous, bloc, details].flat().filter(Boolean);
}

function champ(c, valeurs) {
  const id = "champ-" + ++compteur;
  const valeur = valeurs[c.cle];
  const defaut = c.defaut === null || c.defaut === undefined ? "" : String(c.defaut);
  const noter = (v) => { valeurs[c.cle] = v; };
  const etiquette = [c.libelle, c.requis && h("span", { class: "obligatoire" }, " (obligatoire)")];
  const aide = c.aide && h("small", { id: id + "-aide" }, c.aide);
  const decrit = { "aria-describedby": c.aide ? id + "-aide" : null };

  if (c.genre === "bascule") {
    return h("div", { class: "champ" }, h("label", { class: "interrupteur" },
      h("input", { type: "checkbox", checked: valeur ?? !!c.defaut, onchange: (e) => noter(e.target.checked) }),
      h("span", {}, c.libelle), aide));
  }
  if (c.genre === "choix" && !c.multiple) {
    const choisie = valeur ?? defaut;
    if (c.choix.length <= 4 && c.choix.join("").length < 40) {
      const options = defaut || c.requis ? c.choix : ["", ...c.choix];
      return h("fieldset", { class: "champ", ...decrit }, h("legend", {}, etiquette), h("div", { class: "segments" },
        options.map((o) => h("label", {}, h("input", { type: "radio", name: id, value: o, checked: o === choisie,
          onchange: () => noter(o) }), o || "Auto"))), aide);
    }
    return h("div", { class: "champ" }, h("label", { for: id }, etiquette),
      h("select", { id, ...decrit, onchange: (e) => noter(e.target.value) },
        (!defaut || !c.choix.includes(defaut)) && h("option", { value: "" }, c.requis ? "Choisir…" : "Auto"),
        c.choix.map((o) => h("option", { value: o, selected: o === choisie }, o))), aide);
  }
  if (c.genre === "zone" || (c.multiple && !["fichier", "dossier"].includes(c.genre))) {
    return h("div", { class: "champ" }, h("label", { for: id }, etiquette),
      h("textarea", { id, ...decrit, value: valeur ?? defaut, rows: c.multiple ? 2 : 3, oninput: (e) => noter(e.target.value) }),
      c.multiple && h("small", {}, c.choix ? `Une valeur par ligne, parmi : ${c.choix.join(", ")}` : "Une valeur par ligne."), aide);
  }

  const texte = c.multiple
    ? h("textarea", { id, ...decrit, rows: 2, value: valeur ?? defaut, placeholder: "Un fichier par ligne", oninput: (e) => noter(e.target.value) })
    : h("input", {
      id, ...decrit, value: valeur ?? "", placeholder: defaut, spellcheck: "false", autocomplete: "off",
      type: c.genre === "secret" ? "password" : ["entier", "nombre"].includes(c.genre) ? "number" : "text",
      step: c.genre === "nombre" ? "any" : null, oninput: (e) => noter(e.target.value) });
  if (!["fichier", "dossier", "sortie"].includes(c.genre)) {
    return h("div", { class: "champ" }, h("label", { for: id }, etiquette), texte, aide);
  }

  const poser = (chemins) => {
    if (!chemins.length) return;
    texte.value = c.multiple ? [texte.value.trim(), ...chemins].filter(Boolean).join("\n") : chemins[0];
    noter(texte.value);
  };
  const deposer = action(async (fichiers) => {
    const chemins = [];
    for (const fichier of fichiers) {
      if (chemins.length && !c.multiple) break;
      chemins.push((await api(urlApp(ouverte.id, "deposer?nom=" + encodeURIComponent(fichier.name)), fichier, true)).chemin);
    }
    poser(chemins);
  });
  const parcourir = native
    ? action(async () => poser((await api("choisir", { genre: c.genre, multiple: c.multiple })).chemins))
    : () => { const i = h("input", { type: "file", multiple: c.multiple, onchange: () => deposer(i.files) }); i.click(); };
  const zone = h("div", { class: "avec-bouton depose" }, texte,
    (native || c.genre === "fichier") && h("button", { class: "bouton", type: "button", onclick: parcourir }, c.genre === "sortie" ? "Enregistrer sous…" : "Parcourir…"));
  if (c.genre === "fichier") {
    zone.addEventListener("dragover", () => zone.classList.add("dessus-zone"));
    zone.addEventListener("dragleave", () => zone.classList.remove("dessus-zone"));
    zone.addEventListener("drop", (e) => { zone.classList.remove("dessus-zone"); deposer(e.dataTransfer.files); });
  }
  return h("div", { class: "champ" }, h("label", { for: id }, etiquette), zone, aide);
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
