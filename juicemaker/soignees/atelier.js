// La page commune des interfaces sur mesure : la commande, les travaux, la bibliothèque et le lecteur.

const $ = (id) => document.getElementById(id);
function h(balise, props = {}, ...enfants) {
  const e = document.createElement(balise);
  for (const [cle, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (cle.startsWith("on")) e.addEventListener(cle.slice(2), v);
    else if (["value", "checked", "disabled", "hidden", "selected", "className", "controls", "autoplay", "draggable", "htmlFor", "textContent"].includes(cle)) e[cle] = v;
    else e.setAttribute(cle, v === true ? "" : v);
  }
  e.append(...enfants.flat(3).filter((x) => x !== null && x !== undefined && x !== false && x !== ""));
  return e;
}
const DESSINS = {
  dossier: "M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z", video: "M4 5h16v14H4zM10 9l5 3-5 3z", audio: "M9 18V6l10-2v12M9 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0zM19 16a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z",
  image: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15 9h.01", texte: "M6 3h9l4 4v14H6zM9 12h7M9 16h7M9 8h3", autre: "M6 3h9l4 4v14H6z", avant: "M15 5l-7 7 7 7", apres: "M9 5l7 7-7 7", tout: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
};
function dessin(nom) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("fill", "none"); s.setAttribute("stroke", "currentColor"); s.setAttribute("stroke-width", "1.7"); s.setAttribute("stroke-linejoin", "round"); s.setAttribute("stroke-linecap", "round"); s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", DESSINS[nom]);
  s.append(p);
  return s;
}
async function api(chemin, corps) {
  let r;
  try { r = await fetch("/api/" + chemin, corps === undefined ? {} : { method: "POST", headers: { "X-Atelier": "1" }, body: JSON.stringify(corps) }); }
  catch { throw new Error("L'app s'est arrêtée. Relance-la avec le bouton en haut."); }
  const d = await r.json().catch(() => ({ erreur: "Réponse illisible." }));
  if (!r.ok) throw new Error(d.erreur || "Ça n'a pas marché.");
  return d;
}
function avis(texte) { const e = h("div", {}, texte); $("avis").append(e); setTimeout(() => e.remove(), 6000); }
const action = (f) => async (...a) => { try { return await f(...a); } catch (e) { avis(e.message); } };
const q = encodeURIComponent;
const horloge = (s) => { s = Math.round(s); const m = Math.floor(s / 60) % 60, hh = Math.floor(s / 3600); return (hh ? `${hh}:${String(m).padStart(2, "0")}` : m) + ":" + String(s % 60).padStart(2, "0"); };
const poids = (o) => (o < 1e6 ? `${Math.max(1, Math.round(o / 1e3))} Ko` : o < 1e9 ? `${(o / 1e6).toFixed(o < 1e7 ? 1 : 0).replace(".", ",")} Mo` : `${(o / 1e9).toFixed(1).replace(".", ",")} Go`);
const parent_ = (c) => c.split("/").slice(0, -1).join("/");
const garder = (cle, v) => { try { localStorage.setItem(cle, v); } catch { /* stockage refusé */ } };
const garde = (cle) => { try { return localStorage.getItem(cle); } catch { return null; } };

const F = await api("fiche");
document.title = F.nom;
document.body.classList.add(`jus-${F.jus}`);
if (F.contenu === "photos" || F.contenu === "images") $("grille").classList.add("photos");

/** Ouvrir avec Windows passe par Juice Maker : le lecteur ouvert ne se ferme pas avec l'app. */
function dehors(chemin, montrer = false) {
  if (window === parent) return avis(`Le fichier est ici : ${F.racine}/${chemin}`);
  parent.postMessage({ juice: "fichier", chemin, montrer }, "*");
}

// ------------------------------------------------------------------ dialogues

function dialogue(titre, ...contenu) { const d = $("dialogue"); d.replaceChildren(h("h2", {}, titre), ...contenu); d.showModal(); return d; }
function demander(titre, valeur, verbe, faire) {
  const champ = h("input", { type: "text", value: valeur, "aria-label": titre, maxlength: 140 }), erreur = h("p", { className: "erreur", role: "alert", hidden: true });
  const d = dialogue(titre, h("form", { onsubmit: async (e) => {
    e.preventDefault();
    try { await faire(champ.value); d.close(); } catch (x) { erreur.textContent = x.message; erreur.hidden = false; champ.focus(); }
  } }, champ, erreur, h("div", { className: "actions" }, h("button", { type: "button", className: "bouton", onclick: () => d.close() }, "Annuler"), h("button", { className: "bouton fort" }, verbe))));
  champ.focus(); champ.select();
}
$("dialogue").onclick = (e) => { if (e.target === $("dialogue")) $("dialogue").close(); };

// ------------------------------------------------------------------ commande

const choix = {}; // les options, telles qu'on les enverra
let options = [], apercu = null, deposes = [], attenteApercu = 0, dossierChoisi = null; // null : suit le dossier ouvert

const memoire = JSON.parse(garde("options") || "{}");
function dessinerComposer() {
  options = F.options;
  for (const o of options) if (!(o.cle in choix)) choix[o.cle] = memoire[o.cle] ?? o.defaut;
  const c = $("composer"), erreur = h("p", { className: "erreur", id: "erreur", role: "alert", hidden: true });
  const lancer = h("button", { className: "bouton fort", id: "lancer" }, F.verbe);
  let haut;
  if (F.entree === "adresse") haut = [h("div", { className: "saisie" }, h("input", { className: "adresse", id: "source", type: "text", autocomplete: "off", spellcheck: "false", placeholder: F.invite, "aria-label": F.invite, oninput: regarder }), lancer), h("div", { id: "vu", "aria-live": "polite" })];
  else if (F.entree === "texte") haut = [h("textarea", { className: "adresse", id: "source", placeholder: F.invite, "aria-label": F.invite, style: "width:100%" })];
  else haut = [h("ul", { className: "choisis", id: "choisis", hidden: true }), h("button", { type: "button", className: "depot", id: "depot", onclick: () => $("fichiers").click() }, h("strong", {}, F.invite), h("span", {}, "Glisse tes fichiers dans la fenêtre, ou clique pour les choisir"))];
  c.replaceChildren(...haut, h("p", { className: "accroche" }, F.accroche), h("div", { className: "options", id: "options" }), h("div", { id: "aides" }), erreur);
  if (F.entree !== "adresse") c.append(h("div", { className: "bas" }, lancer, F.essai && h("button", { type: "button", className: "bouton", id: "essai", onclick: ecouter }, "Écouter un essai")));
  $("fichiers").accept = F.accepte || "";
  c.onsubmit = envoyer;
  dessinerOptions();
}

function dessinerOptions() {
  const zone = $("options"), plus = options.filter((o) => o.plus), actif = document.activeElement?.id;
  const visible = (o) => Object.entries(o.si || {}).every(([k, v]) => choix[k] === v);
  const un = (o) => {
    const id = "o-" + o.cle, changer = (v, redessiner = true) => { choix[o.cle] = v; memoire[o.cle] = v; garder("options", JSON.stringify(memoire)); if (redessiner) dessinerOptions(); };
    if (o.genre === "segments") return h("div", { className: "option", role: "radiogroup", "aria-label": o.libelle }, h("span", { className: "nom" }, o.libelle), h("div", { className: "segments" },
      o.choix.map(([v, t]) => h("label", {}, h("input", { type: "radio", name: id, id: `${id}-${v}`, checked: choix[o.cle] === v, onchange: () => changer(v) }), h("span", {}, t)))));
    if (o.genre === "interrupteur") return h("div", { className: "option" }, h("label", { className: "bascule" }, h("input", { type: "checkbox", id, checked: !!choix[o.cle], onchange: (e) => changer(e.target.checked, false) }), o.libelle));
    if (o.genre === "curseur") {
      const sortie = h("output", {}, `${choix[o.cle]}${o.unite}`);
      return h("div", { className: "option" }, h("label", { htmlFor: id }, o.libelle), h("div", { className: "curseur" }, h("input", { type: "range", id, min: o.min, max: o.max, step: o.pas, value: choix[o.cle], oninput: (e) => { sortie.textContent = e.target.value + o.unite; changer(+e.target.value, false); } }), sortie));
    }
    const liste = o.selon ? o.choix[choix[o.selon]] || [] : o.choix;
    if (!liste.some(([v]) => v === choix[o.cle])) choix[o.cle] = liste[0]?.[0] ?? "";
    return h("div", { className: "option" }, h("label", { htmlFor: id }, o.libelle), h("select", { id, onchange: (e) => changer(e.target.value) }, liste.map(([v, t]) => h("option", { value: v, selected: v === choix[o.cle] }, t))));
  };
  const montrees = options.filter((o) => visible(o) && (!o.plus || zone.dataset.plus));
  zone.replaceChildren(...montrees.map(un), choixDossier(), plus.some(visible) && !zone.dataset.plus ? h("button", { type: "button", className: "lien", style: "height:38px", onclick: () => { zone.dataset.plus = "1"; dessinerOptions(); } }, "Plus d'options") : "");
  $("aides").replaceChildren(...montrees.filter((o) => o.aide).map((o) => h("p", { className: "aide" }, o.aide)));
  if (actif) $(actif)?.focus();
}

function choixDossier() {
  const vu = dossierChoisi ?? (apercu?.dossier || (contenu.pistes.length ? parent_(ici) : ici)), connus = tous.map((d) => d.chemin);
  if (vu && !connus.includes(vu)) connus.unshift(vu);
  return h("div", { className: "option" }, h("label", { htmlFor: "o-dossier" }, "Ranger dans"), h("select", { id: "o-dossier", onchange: (e) => {
    if (e.target.value !== "\n") { dossierChoisi = e.target.value; return; }
    e.target.value = vu;
    demander("Nouveau dossier", "", "Créer", async (nom) => { const r = await api("nouveau-dossier", { dans: "", nom }); dossierChoisi = r.chemin; await charger(); dessinerOptions(); });
  } }, h("option", { value: "", selected: !vu }, "Tous mes fichiers"), connus.map((c) => h("option", { value: c, selected: c === vu }, c.replaceAll("/", " › "))), h("option", { value: "\n" }, "Nouveau dossier…")));
}

const dire = (texte) => { $("erreur").textContent = texte; $("erreur").hidden = !texte; };

let minuteur = 0;
function regarder() {
  clearTimeout(minuteur);
  const source = $("source").value.trim();
  dire("");
  apercu = null; attenteApercu++;
  $("vu").replaceChildren();
  if (!F.apercu || !/^(https?:\/\/|www\.)\S+\.\S+/.test(source)) { dessinerOptions(); return; }
  minuteur = setTimeout(() => chercherApercu(source), 350);
}
async function chercherApercu(source) {
  const numero = ++attenteApercu;
  $("vu").replaceChildren(h("div", { className: "vu" }, h("span", {}, etat.preparation || "Je regarde ce lien…")));
  try {
    const r = await api("apercu", { source, options: choix });
    if (numero !== attenteApercu) return;
    apercu = r;
    const lignes = [r.auteur, r.liste ? `${r.liste} vidéos, toutes seront téléchargées` : r.direct ? "En direct" : r.duree ? horloge(r.duree) : ""].filter(Boolean).join(", ");
    $("vu").replaceChildren(h("div", { className: "vu" }, r.miniature && h("img", { src: r.miniature, alt: "", referrerpolicy: "no-referrer", onerror: (e) => e.target.remove() }), h("div", {}, h("strong", {}, r.titre), h("span", {}, lignes))));
    dessinerOptions();
  } catch (e) { if (numero === attenteApercu) { $("vu").replaceChildren(); dire(e.message); } }
}

async function envoyer(e) {
  e.preventDefault();
  dire("");
  const bouton = $("lancer");
  bouton.disabled = true;
  try {
    const source = F.entree === "fichiers" ? deposes.filter((d) => d.cle).map((d) => d.cle) : $("source").value;
    if (deposes.some((d) => !d.cle)) throw new Error("Attends que les fichiers soient prêts.");
    await api("lancer", { source, options: choix, dossier: $("o-dossier").value, apercu: apercu || {} });
    if (F.entree === "adresse") $("source").value = "";
    if (F.entree === "adresse") $("vu").replaceChildren();
    apercu = null; deposes = []; attenteApercu++;
    dessinerDeposes(); dessinerOptions();
    suivre();
  } catch (x) { dire(x.message); }
  bouton.disabled = false;
}

function recevoir(fichiers) {
  if (F.entree !== "fichiers") return avis(`Ici, ${F.entree === "texte" ? "écris ton texte" : "colle un lien"}.`);
  dire("");
  for (const f of fichiers) {
    const d = { nom: f.name, cle: "" };
    deposes.push(d);
    fetch("/api/deposer?nom=" + q(f.name), { method: "POST", headers: { "X-Atelier": "1" }, body: f }).then((r) => r.json()).then((r) => { if (!r.cle) throw new Error(r.erreur); d.cle = r.cle; })
      .catch((e) => { deposes = deposes.filter((x) => x !== d); dire(e.message || `${f.name} n'a pas pu être lu.`); }).finally(dessinerDeposes);
  }
  dessinerDeposes();
}
function dessinerDeposes() {
  if (!$("choisis")) return;
  $("choisis").hidden = !deposes.length;
  $("choisis").replaceChildren(...deposes.map((d) => h("li", {}, h("span", { title: d.nom }, d.cle ? d.nom : `${d.nom}…`), h("button", { type: "button", "aria-label": `Retirer ${d.nom}`, onclick: () => { deposes = deposes.filter((x) => x !== d); dessinerDeposes(); } }, "✕"))));
}
$("fichiers").onchange = (e) => { recevoir([...e.target.files]); e.target.value = ""; };

const son = new Audio();
const ecouter = action(async (e) => {
  const b = e.target;
  if (!son.paused) { son.pause(); b.textContent = "Écouter un essai"; return; }
  b.disabled = true; b.textContent = "Un instant…";
  try {
    const r = await fetch("/api/essai", { method: "POST", headers: { "X-Atelier": "1" }, body: JSON.stringify({ options: choix, source: $("source").value }) });
    if (!r.ok) throw new Error((await r.json()).erreur);
    son.src = URL.createObjectURL(await r.blob());
    son.onended = () => { b.textContent = "Écouter un essai"; };
    await son.play();
    b.textContent = "Arrêter";
  } catch (x) { b.textContent = "Écouter un essai"; throw x; } finally { b.disabled = false; }
});

// ------------------------------------------------------------------ travaux

let etat = { taches: [], preparation: "" }, horlogeSuivi = 0;
const lignes = new Map();
function dessinerTravaux() {
  const zone = $("travaux"), t = etat.taches, finis = t.filter((x) => x.etat === "fini").length, enCours = t.some((x) => ["attente", "marche"].includes(x.etat));
  zone.hidden = !t.length;
  if (!t.length) { lignes.clear(); return zone.replaceChildren(); }
  if (!zone.firstChild) zone.append(h("header", {}, h("h2"), h("button", { className: "lien", onclick: action(async () => { await api("nettoyer", {}); suivre(); }) }, "Effacer la liste")), h("div"));
  zone.querySelector("h2").textContent = enCours ? `En cours (${finis} sur ${t.length})` : t.some((x) => x.etat === "erreur") ? "Terminé, avec des problèmes" : "Terminé";
  zone.querySelector("header button").hidden = enCours && !finis;
  const corps = zone.lastChild, vus = new Set(t.map((x) => x.id));
  for (const [id, e] of lignes) if (!vus.has(id)) { e.remove(); lignes.delete(id); }
  t.slice(0, 60).forEach((x, rang) => {
    let e = lignes.get(x.id);
    const signature = x.etat + x.titre + x.resultats.length;
    if (!e || e.dataset.signature !== signature) {
      const neuf = h("div", { className: "travail" }, x.miniature ? h("img", { className: "vignette", src: x.miniature, alt: "", referrerpolicy: "no-referrer" }) : h("span", { className: "vignette" }, dessin(F.entree === "texte" ? "audio" : { photos: "image", images: "image", documents: "texte", morceaux: "audio" }[F.contenu] || "video")),
        h("div", {}, h("strong", { title: x.titre }, x.titre), ["attente", "marche"].includes(x.etat) && h("div", { className: "jauge" }, h("i")), h("span", { className: x.etat === "erreur" ? "etat rate" : "etat" })),
        h("div", { style: "display:flex;gap:8px" }, x.etat === "fini" && x.resultats.length > 0 && h("button", { className: "bouton", onclick: action(() => ouvrirResultat(x)) }, "Ouvrir"),
          x.etat === "erreur" && h("button", { className: "bouton", onclick: action(async () => { await api("taches", { id: x.id, geste: "relancer" }); suivre(); }) }, "Réessayer"),
          h("button", { className: "bouton", onclick: action(async () => { await api("taches", { id: x.id }); suivre(); }) }, ["attente", "marche"].includes(x.etat) ? "Annuler" : "Retirer")));
      neuf.dataset.signature = signature;
      e ? e.replaceWith(neuf) : null;
      lignes.set(x.id, e = neuf);
    }
    if (corps.children[rang] !== e) corps.insertBefore(e, corps.children[rang] || null);
    const jauge = e.querySelector(".jauge"), texte = e.querySelector(".etat");
    if (jauge) { jauge.classList.toggle("floue", x.etat === "marche" && x.progression === null); jauge.firstChild.style.width = x.progression === null ? "" : `${x.progression}%`; if (x.etat === "attente") jauge.firstChild.style.width = "0"; }
    texte.textContent = x.etat === "erreur" ? x.erreur : [x.etat === "fini" ? "" : x.etape + (x.progression > 0 && x.etat === "marche" ? ` ${Math.round(x.progression)} %` : ""), x.etat === "marche" ? x.details : "", x.etat === "fini" ? `Rangé dans ${x.dossier.replaceAll("/", " › ") || "Tous mes fichiers"}` : ""].filter(Boolean).join(", ");
  });
}
async function ouvrirResultat(x) {
  const c = x.resultats[0], cible = await api("dossier?chemin=" + q(c));
  if (cible.chemin === c) return aller(c);
  await aller(parent_(c));
  const f = contenu.fichiers.find((y) => y.chemin === c);
  if (f) lire(f);
}
async function suivre() {
  clearTimeout(horlogeSuivi);
  let attente = 4000;
  try {
    const avant = etat.taches.filter((x) => x.etat === "fini").length;
    etat = await api("etat");
    dessinerTravaux();
    if (etat.taches.some((x) => ["attente", "marche"].includes(x.etat))) attente = 600;
    if (attente === 4000 || etat.taches.filter((x) => x.etat === "fini").length !== avant) await charger();
  } catch { /* l'app se relance */ }
  horlogeSuivi = setTimeout(suivre, attente);
}

// ------------------------------------------------------------------ bibliothèque

let ici = "", contenu = { dossiers: [], fichiers: [], pistes: [] }, tous = [], signature = "", choisis = new Set(), dernier = "";
const elements = () => [...contenu.dossiers.map((d) => ({ ...d, estDossier: true })), ...ranges()];
function ranges() {
  const tri = $("tri").value, f = [...contenu.fichiers];
  return f.sort(tri === "nom" ? (a, b) => a.nom.localeCompare(b.nom, "fr", { numeric: true }) : tri === "taille" ? (a, b) => b.taille - a.taille : (a, b) => b.date - a.date);
}
async function charger(force = false) {
  const demande = ici, mot = $("mot").value;
  let r;
  try { r = await api(`dossier?chemin=${q(ici)}&mot=${q(mot)}`); } catch (e) { if (!ici) throw e; ici = ""; return charger(true); }
  if (demande !== ici || mot !== $("mot").value) return;
  const neuve = JSON.stringify(r);
  if (neuve === signature && !force) return;
  signature = neuve;
  const autresDossiers = JSON.stringify(tous) !== JSON.stringify(r.dossiers_tous);
  contenu = r; tous = r.dossiers_tous;
  const la = new Set([...r.dossiers, ...r.fichiers].map((x) => x.chemin));
  choisis = new Set([...choisis].filter((c) => la.has(c)));
  dessinerDossiers(); dessinerGrille(); dessinerTable();
  if (autresDossiers && document.activeElement?.id !== "o-dossier") dessinerOptions();
}
async function aller(chemin) {
  ici = chemin; choisis.clear(); $("mot").value = ""; dossierChoisi = null;
  await charger(true);
  dessinerOptions();
}

function dessinerDossiers() {
  const un = (nom, chemin, niveau, nombre, image) => viser(h("button", { "aria-current": String(chemin === ici), style: `padding-left:${10 + niveau * 16}px`, title: nom, onclick: action(() => aller(chemin)),
    oncontextmenu: (e) => { if (chemin) { e.preventDefault(); menu(e.clientX, e.clientY, { nom, chemin, estDossier: true }); } } }, dessin(image), h("span", {}, nom), nombre !== null && h("small", {}, nombre)), chemin);
  $("dossiers").replaceChildren(un("Tous mes fichiers", "", 0, null, "tout"), ...tous.map((d) => un(d.nom, d.chemin, d.niveau, d.nombre, "dossier")));
}
/** On peut glisser des fichiers sur ce dossier. */
function viser(e, chemin) {
  e.addEventListener("dragover", (x) => { if (glisses) { x.preventDefault(); e.classList.add("vise"); } });
  e.addEventListener("dragleave", () => e.classList.remove("vise"));
  e.addEventListener("drop", action(async (x) => { e.classList.remove("vise"); if (!glisses) return; x.preventDefault(); x.stopPropagation(); await deplacer(glisses, chemin); }));
  return e;
}
let glisses = null;
async function deplacer(chemins, vers) {
  chemins = chemins.filter((c) => c !== vers && parent_(c) !== vers);
  if (!chemins.length) return;
  await api("deplacer", { chemins, vers });
  choisis.clear();
  await charger(true);
  avis(`${chemins.length > 1 ? `${chemins.length} éléments rangés` : "Rangé"} dans ${vers || "Tous mes fichiers"}.`);
}

const mini = (c, v) => `/miniature?chemin=${q(c)}&v=${v}`;
const mesures = new Map();
async function mesurer(f, ecrire) {
  const cle = f.chemin + f.date;
  if (!mesures.has(cle)) mesures.set(cle, api("infos?chemin=" + q(f.chemin)).catch(() => ({ duree: 0 })));
  const m = await mesures.get(cle);
  if (m.duree) ecrire(horloge(m.duree));
}

function tuile(x) {
  let image, dessous;
  if (x.estDossier) {
    const vues = x.apercus.filter((a) => a.genre !== "audio" || x.apercus.length === 1);
    image = h("div", { className: "image" }, h("span", { className: "pochette" }), vues.length > 0 && !x.pistes && h("div", { className: "collage" + (vues.length < 3 ? " seul" : "") }, vues.slice(0, vues.length < 3 ? 1 : 4).map((a) => h("img", { src: mini(a.chemin, a.v), alt: "", loading: "lazy", draggable: false, onerror: (e) => e.target.remove() }))));
    dessous = x.pistes ? `${x.nombre} pistes à mixer` : x.nombre ? `${x.nombre} élément${x.nombre > 1 ? "s" : ""}` : "Vide";
  } else {
    const media = ["video", "image", "audio"].includes(x.genre), duree = h("span", { className: "duree", hidden: true });
    image = h("div", { className: "image" + (F.contenu === "photos" && x.extension === "PNG" ? " damier" : "") }, dessin(x.genre), media && h("img", { src: mini(x.chemin, Math.round(x.date)), alt: "", loading: "lazy", draggable: false, onerror: (e) => e.target.remove() }), duree, x.sous_titres.length > 0 && h("span", { className: "st" }, x.genre === "audio" ? "Texte" : "Sous-titres"));
    if (x.genre === "video" || x.genre === "audio") mesurer(x, (t) => { duree.textContent = t; duree.hidden = false; });
    dessous = [x.auteur, x.extension, poids(x.taille)].filter(Boolean).join(", ");
  }
  const e = h("div", { className: "tuile" + (x.estDossier ? " dossier" : ""), role: "option", "aria-selected": String(choisis.has(x.chemin)), draggable: true, title: x.nom,
    onclick: (ev) => { choisir(x, ev); $("grille").focus({ preventScroll: true }); }, ondblclick: () => ouvrir(x), oncontextmenu: (ev) => { ev.preventDefault(); if (!choisis.has(x.chemin)) choisir(x, {}); menu(ev.clientX, ev.clientY, x); },
    ondragstart: (ev) => { if (!choisis.has(x.chemin)) choisir(x, {}); glisses = [...choisis]; ev.dataTransfer.effectAllowed = "move"; ev.dataTransfer.setData("text/plain", x.nom); }, ondragend: () => { glisses = null; } },
  image, h("span", { className: "nom" }, x.estDossier ? x.nom : x.titre), h("small", {}, $("mot").value ? parent_(x.chemin) || "Tous mes fichiers" : dessous),
  h("button", { className: "trois-points", tabindex: "-1", "aria-label": `Actions pour ${x.nom}`, onclick: (ev) => { ev.stopPropagation(); choisir(x, {}); const r = ev.currentTarget.getBoundingClientRect(); menu(r.left, r.bottom + 4, x); }, ondblclick: (ev) => ev.stopPropagation() }, "•••"));
  e.dataset.chemin = x.chemin;
  return x.estDossier ? viser(e, x.chemin) : e;
}
function dessinerGrille() {
  const morceaux = ici ? ici.split("/") : [], mot = $("mot").value;
  $("fil").replaceChildren(...[h("button", { onclick: action(() => aller("")) }, "Tous mes fichiers"), ...morceaux.map((m, i) => ["›", h("button", { onclick: action(() => aller(morceaux.slice(0, i + 1).join("/"))) }, m)])].flat());
  $("fil").querySelectorAll("button").forEach((b, i, t) => { if (i === t.length - 1) { b.style.color = "var(--encre)"; b.setAttribute("aria-current", "page"); } });
  const e = elements();
  $("grille").replaceChildren(...e.map(tuile));
  $("vide").hidden = e.length > 0;
  $("vide").textContent = mot ? `Rien ne porte le nom « ${mot} » ici.` : ici ? "Ce dossier est vide. Glisse des fichiers dessus, ou choisis-le dans « Ranger dans »." : F.vide;
  barreChoix();
}
function choisir(x, ev) {
  const ordre = elements().map((y) => y.chemin);
  if (ev.shiftKey && dernier && ordre.includes(dernier)) {
    const [a, b] = [ordre.indexOf(dernier), ordre.indexOf(x.chemin)].sort((m, n) => m - n);
    choisis = new Set(ordre.slice(a, b + 1));
  } else if (ev.ctrlKey || ev.metaKey) { if (!choisis.delete(x.chemin)) choisis.add(x.chemin); dernier = x.chemin; }
  else { choisis = new Set([x.chemin]); dernier = x.chemin; }
  marquer();
}
function marquer() {
  for (const e of $("grille").children) e.setAttribute("aria-selected", String(choisis.has(e.dataset.chemin)));
  barreChoix();
}
function barreChoix() {
  const n = choisis.size;
  $("barre-choix").hidden = n < 2;
  if (n > 1) $("barre-choix").replaceChildren(`${n} éléments choisis`, h("button", { className: "bouton", onclick: () => ranger([...choisis]) }, "Ranger dans…"), h("button", { className: "bouton danger", onclick: () => jeter([...choisis]) }, "Supprimer"), h("button", { className: "bouton", onclick: () => { choisis.clear(); marquer(); } }, "Annuler"));
}
const ouvrir = action(async (x) => (x.estDossier ? aller(x.chemin) : ["video", "audio", "image", "texte"].includes(x.genre) ? lire(x) : dehors(x.chemin)));

function menu(x, y, cible) {
  const m = $("menu"), un = (texte, f, classe = "") => h("button", { role: "menuitem", className: classe, onclick: () => { m.hidden = true; f(); } }, texte);
  m.replaceChildren(...[un("Ouvrir", () => ouvrir(cible)), un(cible.estDossier ? "Ouvrir dans Windows" : "Ouvrir avec Windows", () => dehors(cible.chemin)), !cible.estDossier && un("Montrer dans son dossier Windows", () => dehors(cible.chemin, true)), h("hr"),
    un("Renommer", () => renommer(cible)), un("Ranger dans…", () => ranger(choisis.has(cible.chemin) ? [...choisis] : [cible.chemin])), cible.source && un("Copier le lien d'origine", action(async () => { await navigator.clipboard.writeText(cible.source); avis("Lien copié."); })),
    h("hr"), un("Supprimer", () => jeter(choisis.has(cible.chemin) ? [...choisis] : [cible.chemin]), "danger")].filter(Boolean));
  m.hidden = false;
  m.style.left = Math.max(8, Math.min(x, innerWidth - m.offsetWidth - 8)) + "px"; m.style.top = Math.max(8, Math.min(y, innerHeight - m.offsetHeight - 8)) + "px";
  m.firstChild.focus();
}
addEventListener("pointerdown", (e) => { if (!$("menu").contains(e.target)) $("menu").hidden = true; });
addEventListener("blur", () => { $("menu").hidden = true; });
$("principal").addEventListener("scroll", () => { $("menu").hidden = true; });

const renommer = (x) => demander(x.estDossier ? "Renommer le dossier" : "Renommer", x.estDossier ? x.nom : x.titre, "Renommer", async (nom) => {
  const r = await api("renommer", { chemin: x.chemin, nom });
  if (ici === x.chemin || ici.startsWith(x.chemin + "/")) ici = r.chemin + ici.slice(x.chemin.length);
  choisis = new Set([r.chemin]);
  if (vu) { const f = { ...vu, chemin: r.chemin, titre: nom }; await charger(true); lire(contenu.fichiers.find((y) => y.chemin === r.chemin) || f); } else await charger(true);
});
function ranger(chemins) {
  const liste = h("select", { "aria-label": "Dossier" }, h("option", { value: "" }, "Tous mes fichiers"), tous.filter((d) => !chemins.some((c) => d.chemin === c || d.chemin.startsWith(c + "/"))).map((d) => h("option", { value: d.chemin }, d.chemin.replaceAll("/", " › "))));
  const neuf = h("input", { type: "text", placeholder: "Ou un nouveau dossier", "aria-label": "Nouveau dossier", style: "margin-top:10px" });
  const d = dialogue(chemins.length > 1 ? `Ranger ${chemins.length} éléments` : "Ranger dans", h("form", { onsubmit: action(async (e) => {
    e.preventDefault();
    const vers = neuf.value.trim() ? (await api("nouveau-dossier", { dans: "", nom: neuf.value })).chemin : liste.value;
    await deplacer(chemins, vers); d.close();
  }) }, liste, neuf, h("div", { className: "actions" }, h("button", { type: "button", className: "bouton", onclick: () => d.close() }, "Annuler"), h("button", { className: "bouton fort" }, "Ranger ici"))));
}
function jeter(chemins) {
  const nom = chemins.length > 1 ? `ces ${chemins.length} éléments` : `« ${chemins[0].split("/").pop()} »`;
  const d = dialogue(`Supprimer ${nom} ?`, h("p", {}, "Tu pourras encore les reprendre dans la corbeille de Windows."), h("div", { className: "actions" }, h("button", { className: "bouton", onclick: () => d.close() }, "Garder"), h("button", { className: "bouton danger", onclick: action(async () => {
    fermerLecteur();
    if (chemins.some((c) => ici === c || ici.startsWith(c + "/"))) ici = parent_(chemins[0]);
    try { await api("supprimer", { chemins }); } finally { d.close(); await charger(true); }
  }) }, "Supprimer")));
}
$("nouveau").onclick = () => demander("Nouveau dossier", "", "Créer", async (nom) => { const r = await api("nouveau-dossier", { dans: ici, nom }); await charger(true); choisis = new Set([r.chemin]); marquer(); });
$("windows").onclick = () => dehors(ici);
$("mot").oninput = action(() => charger(true));
$("tri").value = garde("tri") || "date";
$("tri").onchange = () => { garder("tri", $("tri").value); dessinerGrille(); };

$("grille").onkeydown = (e) => {
  const liste = elements(), x = liste.find((y) => choisis.has(y.chemin)), rang = liste.indexOf(x);
  const colonnes = getComputedStyle($("grille")).gridTemplateColumns.split(" ").length, pas = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: colonnes, ArrowUp: -colonnes }[e.key];
  if (pas && liste.length) { e.preventDefault(); const y = liste[rang < 0 ? 0 : Math.max(0, Math.min(liste.length - 1, rang + pas))]; choisir(y, {}); $("grille").children[liste.indexOf(y)].scrollIntoView({ block: "nearest" }); }
  else if (e.key === "Enter" && x) ouvrir(x);
  else if (e.key === "F2" && x) { e.preventDefault(); renommer(x); }
  else if (e.key === "Delete" && x) jeter([...choisis]);
  else if (e.key === "Backspace" && ici) aller(parent_(ici));
  else if (e.key === "a" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); choisis = new Set(liste.map((y) => y.chemin)); marquer(); }
};

let survols = 0;
const externe = (e) => !glisses && e.dataTransfer?.types.includes("Files");
addEventListener("dragenter", (e) => { if (externe(e) && F.entree === "fichiers") { survols++; document.body.classList.add("depose"); } });
addEventListener("dragleave", (e) => { if (externe(e) && --survols <= 0) { survols = 0; document.body.classList.remove("depose"); } });
addEventListener("dragover", (e) => { if (externe(e)) e.preventDefault(); });
addEventListener("drop", (e) => { if (!externe(e)) return; e.preventDefault(); survols = 0; document.body.classList.remove("depose"); recevoir([...e.dataTransfer.files]); });

// ------------------------------------------------------------------ lecteur

let vu = null;
function fermerLecteur() { if (!vu) return; vu = null; $("lecteur").hidden = true; $("lecteur").replaceChildren(); $("grille").focus({ preventScroll: true }); }
async function lire(x) {
  vu = x;
  const suite = ranges().filter((f) => f.genre === x.genre), rang = suite.findIndex((f) => f.chemin === x.chemin), url = `/fichier?chemin=${q(x.chemin)}&v=${Math.round(x.date)}`;
  const fleche = (sens) => { const y = suite[rang + sens]; return y && h("button", { className: "fleche " + (sens < 0 ? "avant" : "apres"), "aria-label": sens < 0 ? "Précédent" : "Suivant", onclick: () => lire(y) }, dessin(sens < 0 ? "avant" : "apres")); };
  const vue = h("div", { className: "vue" }), scene = h("div", { className: "scene" }, vue);
  let media = null;
  if (x.genre === "video") {
    media = h("video", { controls: true, autoplay: true, src: url }, x.sous_titres.map((s, i) => h("track", { kind: "subtitles", srclang: /\.en\./.test(s) ? "en" : "fr", label: /\.en\./.test(s) ? "Anglais" : "Sous-titres", src: "/sous-titres?chemin=" + q(s), default: i === 0 })));
    vue.append(media);
  } else if (x.genre === "audio") {
    media = h("audio", { controls: true, autoplay: true, src: url });
    vue.append(h("div", { className: "pochette-son" }, h("img", { src: mini(x.chemin, Math.round(x.date)), alt: "", onerror: (e) => e.target.replaceWith(h("div", { className: "rien" }, dessin("audio"))) }), media));
  } else if (x.genre === "image") vue.append(...(x.avant ? comparer(x, url, vue) : [h("img", { src: url, alt: x.titre })]));
  else vue.append(await document_(url, x));
  if (vu !== x) return;
  if (media) media.addEventListener("error", () => { if (vu === x) vue.replaceChildren(h("div", { style: "text-align:center" }, h("p", {}, "Ce format ne se lit pas ici."), h("button", { className: "bouton fort", onclick: () => dehors(x.chemin) }, "Ouvrir avec Windows"))); });
  vue.append(...[x.genre !== "texte" && fleche(-1), x.genre !== "texte" && fleche(1)].filter(Boolean));
  if (x.sous_titres.length) paroles(x, media).then((p) => { if (p && vu === x) scene.append(p); });
  $("lecteur").replaceChildren(h("header", {}, h("button", { className: "bouton", id: "fermer", onclick: fermerLecteur }, "← Mes fichiers"), h("h2", { title: x.nom }, x.titre), h("button", { className: "bouton", onclick: () => { media?.pause(); dehors(x.chemin); } }, "Ouvrir avec Windows"),
    h("button", { className: "bouton", onclick: () => dehors(x.chemin, true) }, "Voir le dossier"), h("button", { className: "bouton", onclick: () => renommer(x) }, "Renommer"), h("button", { className: "bouton danger", onclick: () => jeter([x.chemin]) }, "Supprimer")), scene);
  $("lecteur").hidden = false;
  $("fermer").focus();
}
addEventListener("keydown", (e) => {
  if (e.key === "Escape") { if (!$("menu").hidden) $("menu").hidden = true; else if (!$("dialogue").open) fermerLecteur(); }
  if (vu && !$("dialogue").open && !/INPUT|TEXTAREA|VIDEO|AUDIO/.test(document.activeElement?.tagName) && (e.key === "ArrowLeft" || e.key === "ArrowRight")) document.querySelector(e.key === "ArrowLeft" ? ".fleche.avant" : ".fleche.apres")?.click();
});

/** Le texte de ce qui est dit : on clique sur une phrase, la vidéo y va. */
async function paroles(x, media) {
  const texte = await (await fetch("/sous-titres?chemin=" + q(x.sous_titres[0]))).text();
  const sec = (t) => t.split(":").reduce((s, n) => s * 60 + parseFloat(n), 0);
  const phrases = [...texte.matchAll(/((?:\d+:)?\d+:\d+\.\d+) --> ((?:\d+:)?\d+:\d+\.\d+).*\n([\s\S]*?)(?=\n\n|\n*$(?![\s\S]))/g)].map((m) => ({ debut: sec(m[1]), fin: sec(m[2]), texte: m[3].replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim() })).filter((p, i, t) => p.texte && p.texte !== t[i - 1]?.texte);
  if (!phrases.length) return null;
  const tout = () => phrases.map((p) => p.texte).join("\n");
  const liste = h("ol", {}, phrases.map((p) => h("li", {}, h("button", { onclick: () => { media.currentTime = p.debut + .01; media.play(); } }, h("small", {}, horloge(p.debut)), p.texte))));
  let dite = null;
  media.addEventListener("timeupdate", () => {
    const i = phrases.findLastIndex((p) => p.debut <= media.currentTime), li = liste.children[i];
    if (li === dite) return;
    dite?.classList.remove("dite"); li?.classList.add("dite"); dite = li;
    if (li && !liste.matches(":hover")) liste.scrollTo({ top: li.offsetTop - liste.offsetTop - liste.clientHeight / 3, behavior: "smooth" });
  });
  return h("aside", { className: "paroles", "aria-label": "Texte" }, h("div", { className: "haut" }, h("input", { type: "search", placeholder: "Chercher dans le texte", "aria-label": "Chercher dans le texte", oninput: (e) => { const m = e.target.value.toLowerCase(); [...liste.children].forEach((li, i) => { li.hidden = !phrases[i].texte.toLowerCase().includes(m); }); } }),
    h("button", { className: "bouton", onclick: action(async () => { await navigator.clipboard.writeText(tout()); avis("Texte copié."); }) }, "Copier"),
    h("button", { className: "bouton", onclick: action(async () => { const r = await api("enregistrer-texte", { chemin: x.chemin, nom: x.titre, texte: tout() }); avis(`Enregistré : ${r.chemin}`); await charger(true); }) }, "Enregistrer en .txt")), liste);
}

/** Avant et après, et un nouveau fond. */
function comparer(x, url, vue) {
  const png = x.extension === "PNG", cadre = h("div", { className: "compare" + (png ? " damier" : "") }, h("img", { src: url, alt: x.titre }), h("img", { className: "depart", src: "/avant?chemin=" + q(x.chemin), alt: "Photo de départ", onerror: (e) => { e.target.remove(); } }),
    h("input", { type: "range", min: 0, max: 100, value: 50, "aria-label": "Comparer avec la photo de départ", oninput: (e) => cadre.style.setProperty("--part", e.target.value + "%") }));
  if (!png) return [cadre];
  let couleur = "", photo = "";
  const appliquer = (c) => { couleur = c; photo = ""; cadre.style.backgroundImage = ""; cadre.classList.toggle("damier", !c); cadre.style.backgroundColor = c; cadre.style.setProperty("--part", "0%"); cadre.querySelector("input").value = 0; garderFond.hidden = !c; pastilles.forEach((p) => p.setAttribute("aria-pressed", String(p.dataset.c === c))); };
  const pastilles = [["", "Transparent"], ["#ffffff", "Blanc"], ["#000000", "Noir"], ["#2e7dd1", "Bleu"], ["#d9e4dc", "Gris clair"]].map(([c, nom]) => { const b = h("button", { className: "pastille" + (c ? "" : " damier"), title: nom, "aria-label": `Fond ${nom.toLowerCase()}`, "aria-pressed": String(!c), style: c ? `background:${c}` : "", onclick: () => appliquer(c) }); b.dataset.c = c; return b; });
  const garderFond = h("button", { className: "bouton fort", hidden: true, onclick: action(async () => { const r = await api("action", { chemin: x.chemin, couleur, photo }); photo = ""; await charger(true); avis(`Enregistré : ${r.chemin}`); const f = contenu.fichiers.find((y) => y.chemin === r.chemin); if (f) lire(f); }) }, "Enregistrer avec ce fond");
  const image = h("input", { type: "file", accept: "image/*", hidden: true, onchange: action(async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const r = await (await fetch("/api/deposer?nom=" + q(f.name), { method: "POST", headers: { "X-Atelier": "1" }, body: f })).json();
    if (!r.cle) throw new Error(r.erreur);
    appliquer("#000"); photo = r.cle; cadre.style.background = `center / cover url(${URL.createObjectURL(f)})`; pastilles.forEach((p) => p.setAttribute("aria-pressed", "false"));
  }) });
  vue.classList.add("avec-retouche");
  return [cadre, h("div", { className: "retouche" }, "Fond", pastilles, h("input", { type: "color", value: "#17ae8b", "aria-label": "Une autre couleur", oninput: (e) => appliquer(e.target.value) }), h("button", { className: "bouton", onclick: () => image.click() }, "Une photo…"), image, garderFond)];
}

/** Un petit Markdown : titres, listes, tableaux. Rien n'est interprété comme du HTML. */
async function document_(url, x) {
  const brut = await (await fetch(url)).text(), a = h("article");
  const gras = (t) => t.split(/(\*\*[^*]+\*\*)/).map((m) => (/^\*\*.+\*\*$/.test(m) ? h("strong", {}, m.slice(2, -2)) : m));
  if (x.extension !== "MD") a.append(h("pre", {}, brut.slice(0, 1e6)));
  else {
    const blocs = brut.slice(0, 1e6).split(/\n{2,}/);
    for (const b of blocs) {
      const l = b.split("\n"), titre = l[0].match(/^#{1,6}\s+(.*)/);
      if (titre) { a.append(h("h3", {}, titre[1])); if (l.length > 1) a.append(h("p", {}, gras(l.slice(1).join("\n")))); }
      else if (l.length > 1 && /^\|.*\|\s*$/.test(l[0]) && /^\|[\s:|-]+\|\s*$/.test(l[1])) { const cases = (r) => r.trim().slice(1, -1).split(/(?<!\\)\|/).map((c) => c.trim().replace(/^NaN$/, "")); a.append(h("div", { className: "tableau" }, h("table", {}, h("tr", {}, cases(l[0]).map((c) => h("th", {}, c))), l.slice(2).filter((r) => r.trim()).map((r) => h("tr", {}, cases(r).map((c) => h("td", {}, c))))))); }
      else if (l.every((r) => /^\s*([-*•]|\d+[.)])\s/.test(r))) a.append(h("ul", {}, l.map((r) => h("li", {}, gras(r.replace(/^\s*([-*•]|\d+[.)])\s+/, ""))))));
      else if (b.trim()) { const p = h("p", { style: "white-space:pre-line" }, gras(b)); a.append(p); }
    }
  }
  return h("div", { className: "document" }, h("div", { style: "text-align:right;max-width:76ch;margin:auto" }, h("button", { className: "bouton fort", onclick: action(async () => { await navigator.clipboard.writeText(brut); avis("Texte copié."); }) }, "Tout copier")), a);
}

// ------------------------------------------------------------------ table de mixage

let mixage = null;
function dessinerTable() {
  const zone = $("table"), cle = contenu.pistes.join("\n");
  if (zone.dataset.cle === cle) return;
  mixage?.fermer(); mixage = null;
  zone.dataset.cle = cle; zone.hidden = !cle;
  if (!cle) return zone.replaceChildren();
  const pistes = contenu.pistes.map((c) => ({ nom: c.split("/").pop().replace(/\.\w+$/, ""), audio: h("audio", { src: "/fichier?chemin=" + q(c), preload: "auto" }), volume: 1, muette: false, seule: false }));
  const maitre = pistes[0].audio, bouton = h("button", { className: "bouton fort" }, "Écouter"), temps = h("input", { type: "range", min: 0, max: 1000, value: 0, "aria-label": "Position" }), texte = h("span", {}, "0:00");
  const regler = () => { const seules = pistes.some((p) => p.seule); for (const p of pistes) { p.audio.volume = p.muette || (seules && !p.seule) ? 0 : p.volume; p.ligne.classList.toggle("muette", !p.audio.volume); } };
  const aller_ = (t) => { for (const p of pistes) p.audio.currentTime = t; };
  const pause = () => { for (const p of pistes) p.audio.pause(); bouton.textContent = "Écouter"; };
  bouton.onclick = action(async () => { if (!maitre.paused) return pause(); aller_(maitre.ended ? 0 : maitre.currentTime); await Promise.all(pistes.map((p) => p.audio.play())); bouton.textContent = "Pause"; });
  temps.oninput = () => aller_(maitre.duration * temps.value / 1000 || 0);
  maitre.ontimeupdate = () => { temps.value = 1000 * maitre.currentTime / maitre.duration || 0; texte.textContent = `${horloge(maitre.currentTime)} / ${horloge(maitre.duration || 0)}`; for (const p of pistes.slice(1)) if (!maitre.paused && Math.abs(p.audio.currentTime - maitre.currentTime) > .06) p.audio.currentTime = maitre.currentTime; };
  maitre.onended = pause;
  for (const p of pistes) {
    const muet = h("button", { className: "bouton", "aria-pressed": "false", onclick: () => { p.muette = !p.muette; muet.setAttribute("aria-pressed", String(p.muette)); regler(); } }, "Couper"), seul = h("button", { className: "bouton", "aria-pressed": "false", onclick: () => { p.seule = !p.seule; seul.setAttribute("aria-pressed", String(p.seule)); regler(); } }, "Seule"), sortie = h("output", {}, "100 %");
    p.ligne = h("div", { className: "piste" }, h("strong", {}, p.nom), muet, seul, h("input", { type: "range", min: 0, max: 100, value: 100, "aria-label": `Volume ${p.nom}`, oninput: (e) => { p.volume = e.target.value / 100; sortie.textContent = `${e.target.value} %`; regler(); } }), sortie);
  }
  zone.replaceChildren(h("div", { className: "transport" }, bouton, temps, texte), ...pistes.map((p) => p.ligne));
  mixage = { fermer: () => { pause(); for (const p of pistes) p.audio.removeAttribute("src"); } };
}

dessinerComposer();
await action(() => charger(true))();
dessinerOptions();
suivre();
addEventListener("focus", () => charger().catch(() => {}));
