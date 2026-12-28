// Injecté par la fenêtre de Juice Maker dans les pages des apps (voir principal.py).
// Quand l'utilisateur active la traduction, remplace les textes visibles par leur version française.
// Le script ne parle qu'à la fenêtre parente, qui se charge de traduire.
(() => {
  if (window === window.top || window.__juice) return;
  window.__juice = true;
  let actif = false, prochain = 0, minuterie = null;
  const originaux = new Map(); // nœud ou élément+attribut -> { origine, traduit }
  const attente = new Map();
  const ATTRIBUTS = ["placeholder", "title", "aria-label"];
  const EXCLUS = "script,style,code,pre,textarea,svg,noscript,[contenteditable=true],.notranslate,[translate=no],.monaco-editor,.cm-editor";

  const racines = () => {
    const trouvees = [document.documentElement];
    document.querySelectorAll("*").forEach((e) => { if (e.shadowRoot) trouvees.push(e.shadowRoot); });
    return trouvees;
  };

  function* textes() {
    for (const racine of racines()) {
      const marcheur = document.createTreeWalker(racine, NodeFilter.SHOW_TEXT);
      for (let n; (n = marcheur.nextNode());) {
        if (n.data.trim().length > 1 && n.parentElement && !n.parentElement.closest(EXCLUS)) {
          yield { cle: n, lire: () => n.data, ecrire: (t) => { n.data = t; } };
        }
      }
      for (const nom of ATTRIBUTS) {
        for (const e of racine.querySelectorAll(`[${nom}]`)) {
          e.__juice ||= {};
          e.__juice[nom] ||= {};
          yield { cle: e.__juice[nom], lire: () => e.getAttribute(nom) || "", ecrire: (t) => e.setAttribute(nom, t) };
        }
      }
      for (const e of racine.querySelectorAll("input[type=submit],input[type=button]")) {
        yield { cle: e, lire: () => e.value, ecrire: (t) => { e.value = t; } };
      }
    }
  }

  function passer() {
    minuterie = null;
    if (!actif) return;
    const lot = [];
    for (const t of textes()) {
      const connu = originaux.get(t.cle), actuel = t.lire();
      if (!actuel.trim() || (connu && (connu.traduit === actuel || connu.demande === actuel))) continue;
      originaux.set(t.cle, { origine: actuel, demande: actuel, ...t });
      lot.push({ ...t, texte: actuel });
      if (lot.length >= 150) { planifier(50); break; }
    }
    if (!lot.length) return;
    const id = ++prochain;
    attente.set(id, lot);
    window.parent.postMessage({ juice: "traduire", id, textes: lot.map((l) => l.texte.trim()) }, "*");
  }
  const planifier = (delai = 350) => { if (!minuterie) minuterie = setTimeout(passer, delai); };

  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || !e.data) return;
    if (e.data.juice === "langue") {
      actif = !!e.data.actif;
      if (actif) planifier(0);
      else {
        for (const c of originaux.values()) if (c.traduit !== undefined && c.lire() === c.traduit) c.ecrire(c.origine);
        originaux.clear();
      }
    } else if (e.data.juice === "traduit" && attente.has(e.data.id)) {
      const lot = attente.get(e.data.id);
      attente.delete(e.data.id);
      if (!actif) return;
      lot.forEach((l, i) => {
        const connu = originaux.get(l.cle), brut = e.data.textes[i];
        // La page a pu changer pendant la traduction.
        if (!connu || typeof brut !== "string" || l.lire() !== l.texte) return;
        connu.traduit = l.texte.match(/^\s*/)[0] + brut + l.texte.match(/\s*$/)[0];
        if (connu.traduit !== l.texte) l.ecrire(connu.traduit);
      });
    }
  });

  const observer = () => {
    new MutationObserver(() => { if (actif) planifier(); }).observe(document.documentElement,
      { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRIBUTS });
    window.parent.postMessage({ juice: "pret" }, "*");
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", observer);
  else observer();
})();
