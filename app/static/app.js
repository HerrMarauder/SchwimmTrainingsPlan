document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("[data-dynamic-rows], .stack-form");
  const rowsContainer = document.getElementById("dynamic-rows");
  if (!rowsContainer) return;

  const isUnits = form && form.hasAttribute("data-dynamic-rows");

  function renumber() {
    const groups = rowsContainer.querySelectorAll(".row-group");
    groups.forEach((group, idx) => {
      const i = idx + 1;
      group.querySelectorAll("input, textarea, select").forEach((el) => {
        if (el.name) {
          el.name = el.name.replace(/_\d+$/, "_" + i);
        }
      });
    });
  }

  const addBtn = document.querySelector("[data-add-row]");
  if (addBtn) {
    addBtn.addEventListener("click", () => {
      const tpl = document.getElementById("plan-row-template");
      let node;
      if (tpl && !isUnits) {
        node = tpl.content.querySelector(".row-group") || tpl.content.firstElementChild;
        node = node.cloneNode(true);
      } else {
        node = rowsContainer.querySelector(".row-group");
        node = node ? node.cloneNode(true) : null;
        if (node) {
          node.querySelectorAll("input, textarea").forEach((el) => {
            if (el.type !== "number") el.value = "";
            else el.value = el.value || (isUnits ? "45" : "");
          });
        }
      }
      if (node) {
        rowsContainer.appendChild(node);
        renumber();
      }
    });
  }

  rowsContainer.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-remove-row]");
    if (!btn) return;
    const group = btn.closest(".row-group");
    if (group) {
      group.remove();
      renumber();
    }
  });

  // Bahnen <-> Strecke live umrechnen (Basis: Bahnenlänge des Kurses);
  // nur eines der beiden Felder ausfüllen, das andere wird berechnet
  const laneLength = parseFloat((form && form.dataset.laneLength) || "");
  if (laneLength && laneLength > 0) {
    rowsContainer.addEventListener("input", (e) => {
      const t = e.target;
      const m = (t.name || "").match(/^item_(laps|distance)_(\d+)$/);
      if (!m) return;
      const group = t.closest(".row-group");
      if (!group) return;
      const lapsInput = group.querySelector('input[name^="item_laps_"]');
      const distInput = group.querySelector('input[name^="item_distance_"]');
      if (m[1] === "laps") {
        const laps = parseFloat(t.value);
        distInput.value = isNaN(laps) ? "" : (laps * laneLength).toFixed(2);
      } else {
        const dist = parseFloat(t.value);
        lapsInput.value = isNaN(dist) ? "" : String(Math.round(dist / laneLength));
      }
    });
  }

  // Katalog-Modal: Übungen mit Details anzeigen, Mehrfachauswahl einfügen
  const catalogModal = document.getElementById("catalog-modal");
  const catalogBtn = document.querySelector("[data-catalog-modal]");
  let catalogData = {};
  const catalogJson = document.getElementById("catalog-data");
  if (catalogJson) {
    try { catalogData = JSON.parse(catalogJson.textContent); } catch (err) { catalogData = {}; }
  }
  if (catalogBtn && catalogModal && !catalogModal.hasAttribute("data-bound")) {
    catalogModal.setAttribute("data-bound", "1");
    catalogBtn.addEventListener("click", () => catalogModal.showModal());
    const filter = catalogModal.querySelector("[data-catalog-filter]");
    if (filter) {
      filter.addEventListener("input", () => {
        const q = filter.value.toLowerCase();
        catalogModal.querySelectorAll(".catalog-item").forEach((el) => {
          el.hidden = !!q && !el.textContent.toLowerCase().includes(q);
        });
      });
    }
    const closeBtn = catalogModal.querySelector("[data-catalog-close]");
    if (closeBtn) closeBtn.addEventListener("click", () => catalogModal.close());
    const insertBtn2 = catalogModal.querySelector("[data-catalog-insert]");
    if (insertBtn2) {
      insertBtn2.addEventListener("click", () => {
        const selected = Array.from(
          catalogModal.querySelectorAll("input[data-catalog-id]:checked")
        );
        if (!selected.length) return;
        const add = document.querySelector("[data-add-row]");
        selected.forEach((cb) => {
          const ex = catalogData[cb.dataset.catalogId];
          if (!ex) return;
          add.click();
          const groups = rowsContainer.querySelectorAll(".row-group");
          const last = groups[groups.length - 1];
          last.querySelector('input[name^="item_title_"]').value = ex.title || "";
          last.querySelector('textarea[name^="item_content_"]').value = ex.content || "";
          last.querySelector('input[name^="item_location_"]').value = ex.location || "";
          last.querySelector('input[name^="item_media_"]').value = ex.media || "";
          last.querySelector('input[name^="item_remarks_"]').value = ex.remarks || "";
          const lapsInput = last.querySelector('input[name^="item_laps_"]');
          if (lapsInput && ex.laps !== null && ex.laps !== undefined) lapsInput.value = ex.laps;
          const distInput = last.querySelector('input[name^="item_distance_"]');
          if (distInput && ex.distance_m !== null && ex.distance_m !== undefined) distInput.value = ex.distance_m;
          const sel = last.querySelector('select[name^="item_exercise_"]');
          if (sel) sel.value = ex.id;
          cb.checked = false;
        });
        renumber();
        catalogModal.close();
      });
    }
  }

  // Übungszeilen im Plan per Drag & Drop sortieren (Reihenfolge
  // wird als item_1..N mit dem Formular gespeichert)
  enablePointerSort(rowsContainer, ".row-group", ".drag-handle", renumber);
});

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-print]").forEach((button) => {
    button.addEventListener("click", () => window.print());
  });
});

// ---------- Sortieren per Drag & Drop (Pointer-Events, touch-tauglich) ----------
function enablePointerSort(container, itemSelector, handleSelector, onReorder) {
  // HTML5-DnD funktioniert auf Touch-Geräten nicht; daher Pointer-Events:
  // Ziehen am Griff, Einfügeposition aus elementFromPoint live aktualisieren
  if (!container) return;
  container.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    const handle = e.target.closest(handleSelector);
    if (!handle) return;
    const dragEl = handle.closest(itemSelector);
    if (!dragEl) return;
    e.preventDefault();
    dragEl.classList.add("dragging");
    const startY = e.clientY;
    let moved = false;
    const move = (ev) => {
      if (Math.abs(ev.clientY - startY) > 3) moved = true;
      const target = document.elementFromPoint(ev.clientX, ev.clientY);
      if (!target) return;
      const over = target.closest(itemSelector);
      if (!over || over === dragEl || !container.contains(over)) return;
      const rect = over.getBoundingClientRect();
      const after = ev.clientY > rect.top + rect.height / 2;
      container.insertBefore(dragEl, after ? over.nextSibling : over);
    };
    const up = () => {
      dragEl.classList.remove("dragging");
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", up);
      document.removeEventListener("pointercancel", up);
      if (moved) onReorder();
    };
    document.addEventListener("pointermove", move);
    document.addEventListener("pointerup", up);
    document.addEventListener("pointercancel", up);
  });
}

// ---------- Offline-Bearbeitung, Merging & Synchronisierung ----------
const QUEUE_KEY = "sp-offline-queue";
const ROW_FIELDS = ["duration", "title", "content", "location", "media", "remarks", "laps", "distance", "exercise"];
const SCALAR_FIELDS = ["title", "theme", "plan_date", "tags"];

function loadQueue() {
  try { return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]"); }
  catch (e) { return []; }
}
function saveQueue(q) {
  try { localStorage.setItem(QUEUE_KEY, JSON.stringify(q)); } catch (e) { /* Speicher voll */ }
}

function syncBanner() { return document.getElementById("sync-banner"); }

function bannerContent(html) {
  const b = syncBanner();
  if (!b) return null;
  b.hidden = false;
  b.innerHTML = html;
  return b;
}

function hideBanner() {
  const b = syncBanner();
  if (b) { b.hidden = true; b.innerHTML = ""; }
}

function snapshot(form) {
  // Formular in {scalars, rows} zerlegen; Zeilen über das versteckte
  // item_id_N-Feld einem stabilen Schlüssel zugeordnet (Basis für diffOps)
  const scalars = {};
  const rowByNum = {};
  for (const [name, value] of new FormData(form).entries()) {
    if (name === "csrf_token" || name === "rows") continue;
    const m = name.match(/^item_(\w+)_(\d+)$/);
    if (m) {
      const row = (rowByNum[m[2]] = rowByNum[m[2]] || { id: "", fields: {} });
      if (m[1] === "id") { row.id = String(value); }
      else { row.fields[m[1]] = String(value); }
    } else {
      scalars[name] = String(value);
    }
  }
  return { scalars: scalars, rows: Object.values(rowByNum) };
}

function diffOps(base, cur) {
  // Vergleicht Basis-Snapshot mit aktuellem Stand und erzeugt feingranulare
  // Operationen (item_set mit base/value für serverseitige Konflikterkennung)
  const ops = { meta: {}, item_set: [], item_add: [], item_delete: [], tags: null };
  let changed = false;
  for (const key of SCALAR_FIELDS) {
    const b = base.scalars[key] || "";
    const c = cur.scalars[key] || "";
    if (b !== c) {
      if (key === "tags") { ops.tags = c; }
      else { ops.meta[key] = { base: b, value: c }; }
      changed = true;
    }
  }
  const baseById = new Map(base.rows.filter(r => r.id).map(r => [r.id, r]));
  const keptIds = new Set();
  for (const row of cur.rows) {
    if (row.id && baseById.has(row.id)) {
      keptIds.add(row.id);
      const b = baseById.get(row.id);
      const fields = {};
      for (const f of ROW_FIELDS) {
        if ((b.fields[f] || "") !== (row.fields[f] || "")) {
          fields[f] = { base: b.fields[f] || "", value: row.fields[f] || "" };
        }
      }
      if (Object.keys(fields).length) {
        ops.item_set.push({ id: parseInt(row.id, 10), fields: fields });
        changed = true;
      }
    } else if (!row.id) {
      const fields = {};
      for (const f of ROW_FIELDS) { fields[f] = row.fields[f] || ""; }
      if (fields.title || fields.content) {
        ops.item_add.push(fields);
        changed = true;
      }
    }
  }
  for (const r of base.rows) {
    if (r.id && !keptIds.has(r.id)) {
      ops.item_delete.push(parseInt(r.id, 10));
      changed = true;
    }
  }
  return changed ? ops : null;
}

function updateBanner() {
  const q = loadQueue();
  if (!q.length) { hideBanner(); return; }
  if (!navigator.onLine) {
    bannerContent(
      "<strong>\ud83d\udcf1 Offline.</strong> " + q.length +
      " \u00c4nderung(en) lokal gespeichert \u2013 sie werden automatisch synchronisiert, sobald wieder eine Verbindung besteht."
    );
  } else {
    const b = bannerContent(
      "<strong>" + q.length + " offline gespeicherte \u00c4nderung(en) warten auf Synchronisierung.</strong> " +
      "<button class=\"btn btn-small\" id=\"sync-now\">Jetzt synchronisieren</button>"
    );
    if (b) b.querySelector("#sync-now").addEventListener("click", syncQueue);
  }
}

function syncFailed(msg) {
  const b = bannerContent(
    "<strong>\u26a0\ufe0f " + msg + "</strong> " +
    "<button class=\"btn btn-small\" id=\"sync-now\">Erneut versuchen</button>"
  );
  if (b) b.querySelector("#sync-now").addEventListener("click", syncQueue);
}

function syncDone(summary) {
  const b = bannerContent(
    "<strong>\u2705 Synchronisierung abgeschlossen.</strong> " + summary + " " +
    "<button class=\"btn btn-small\" id=\"sync-reload\">Seite neu laden</button>"
  );
  if (b) b.querySelector("#sync-reload").addEventListener("click", () => location.reload());
}

function queueOffline(form, label) {
  const base = form.dataset.baseSnapshot ? JSON.parse(form.dataset.baseSnapshot) : null;
  const cur = snapshot(form);
  const pairs = Array.from(new FormData(form).entries()).map(([n, v]) => [n, String(v)]);
  const entry = {
    label: label || document.title,
    saved_at: new Date().toISOString(),
    url: form.action || location.href,
  };
  const planId = parseInt(form.dataset.planId, 10);
  if (base && Number.isInteger(planId)) {
    const ops = diffOps(base, cur);
    if (ops) {
      entry.kind = "ops";
      entry.plan_id = planId;
      entry.csrf = pairs.find(p => p[0] === "csrf_token")[1];
      entry.ops = ops;
    }
  }
  if (!entry.kind) {
    entry.kind = "form";
    entry.pairs = pairs;
  }
  const q = loadQueue();
  q.push(entry);
  saveQueue(q);
  updateBanner();
  return q.length;
}

function syncQueue(summary) {
  summary = summary || { applied: 0, added: 0, deleted: 0, conflicts: 0, errors: 0 };
  const q = loadQueue();
  if (!q.length) { hideBanner(); return; }
  if (!navigator.onLine) { updateBanner(); return; }
  const item = q[0];
  let req;
  if (item.kind === "ops") {
    const body = new FormData();
    body.append("csrf_token", item.csrf);
    body.append("ops", JSON.stringify(item.ops));
    req = fetch("/api/plans/" + item.plan_id + "/sync", { method: "POST", body: body });
  } else {
    req = fetch(item.url, {
      method: "POST",
      body: new URLSearchParams(item.pairs),
      redirect: "follow",
      headers: { "Accept": "text/html" },
    });
  }
  req.then((resp) => {
    if (item.kind === "ops") {
      return resp.json().then((data) => {
        if (resp.ok && data.ok) {
          summary.applied += data.applied || 0;
          summary.added += data.added || 0;
          summary.deleted += data.deleted || 0;
          summary.conflicts += data.conflicts || 0;
          summary.errors += data.errors || 0;
          q.shift();
          saveQueue(q);
          if (q.length) { syncQueue(summary); return; }
          const parts = [
            summary.applied + " \u00c4nderung(en) \u00fcbernommen",
            summary.added + " Zeile(n) hinzugef\u00fcgt",
            summary.deleted + " gel\u00f6scht",
          ];
          if (summary.conflicts) {
            parts.push(summary.conflicts + " Konfliktfeld(er) wurden mit deiner offline \u00c4nderung zusammengef\u00fchrt");
          }
          if (summary.errors) { parts.push(summary.errors + " nicht mehr vorhandene Eintr\u00e4ge \u00fcbersprungen"); }
          const formPath = new URL(item.url, location.href).pathname;
          if (location.pathname === formPath) { location.replace("/plans/" + item.plan_id); }
          else { syncDone(parts.join(", ") + "."); }
        } else if (resp.status === 403) {
          syncFailed("Sitzung abgelaufen \u2013 bitte neu anmelden. Die \u00c4nderungen bleiben lokal gespeichert.");
        } else {
          syncFailed("Synchronisierung fehlgeschlagen. Die \u00c4nderungen bleiben lokal gespeichert.");
        }
      }).catch(() => syncFailed("Synchronisierung fehlgeschlagen. Die \u00c4nderungen bleiben lokal gespeichert."));
    }
    if (resp.ok && !resp.url.includes("/auth/login")) {
      q.shift();
      saveQueue(q);
      if (q.length) { syncQueue(summary); return; }
      const formPath = new URL(item.url, location.href).pathname;
      if (location.pathname === formPath) { location.replace(resp.url); }
      else { syncDone("Alle \u00c4nderungen \u00fcbernommen."); }
    } else if (resp.status === 404) {
      q.shift();
      saveQueue(q);
      syncFailed("Der zugeh\u00f6rige Plan wurde gel\u00f6scht \u2013 die \u00c4nderung wurde verworfen.");
    } else {
      syncFailed("Synchronisierung fehlgeschlagen (Sitzung abgelaufen oder Server nicht erreichbar). Die \u00c4nderungen bleiben lokal gespeichert.");
    }
  }).catch(() => syncFailed("Keine Verbindung zum Server. Die \u00c4nderungen bleiben lokal gespeichert."));
}

// ---------- Sync-Button: PWA = offline speichern, Browser = Daten neu laden ----------
// Sync-Button: in installierter PWA (Standalone) offline speichern,
// im normalen Browser nur einmalig Daten vom Server laden (Seite neu laden)
function isStandalone() {
  return (
    (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
    window.navigator.standalone === true
  );
}

function prepareOfflineAll() {
  const b = bannerContent(
    "<strong>\ud83d\udcf1 Bereite Offline-Nutzung vor\u2026</strong> <span id=\"offline-progress\"></span>"
  );
  const progress = b ? b.querySelector("#offline-progress") : null;
  return fetch("/api/offline-manifest")
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status))))
    .then((data) => {
      const plans = data.plans || [];
      const courses = data.courses || [];
      if (!plans.length) {
        bannerContent(
          "<strong>Keine Pl\u00e4ne zum Offline-Speichern gefunden.</strong> " +
          "Gespeichert werden nur Kurse und Pl\u00e4ne, die dir geh\u00f6ren oder die f\u00fcr dich freigegeben wurden " +
          "(Admins und Kursadmins erfassen automatisch alle)."
        );
        return;
      }
      const urls = [];
      courses.forEach((c) => { urls.push(c.url); });
      plans.forEach((p) => { urls.push(p.url, p.edit_url); });
      let done = 0, failed = 0;
      function next() {
        if (!urls.length) {
          bannerContent(
            "<strong>\u2705 " + plans.length + " Pl\u00e4ne" +
            (courses.length ? " und " + courses.length + " Kurse" : "") +
            " offline verf\u00fcgbar" +
            (failed ? " (" + failed + " Anfragen fehlgeschlagen)" : "") + ".</strong> " +
            "Du kannst sie jetzt ohne Verbindung \u00f6ffnen und bearbeiten."
          );
          return;
        }
        if (progress) { progress.textContent = done + failed + " / " + (done + failed + urls.length) + " Anfragen"; }
        const url = urls.shift();
        fetch(url)
          .then((r) => { if (r.ok) { done++; } else { failed++; } })
          .catch(() => { failed++; })
          .finally(next);
      }
      next();
    })
    .catch(() => bannerContent("<strong>\u26a0\ufe0f Sync fehlgeschlagen \u2013 bitte erneut versuchen.</strong>"));
}

document.addEventListener("DOMContentLoaded", () => {
  // Offline-Funktionen (Queue, Banner, Auto-Sync) sind der installierten
  // PWA vorbehalten; im normalen Browser wird nichts gespeichert
  const pwa = isStandalone();
  if (!pwa) {
    try { localStorage.removeItem(QUEUE_KEY); } catch (err) { /* egal */ }
  }
  const offlineForm = document.querySelector("form[data-offline-sync]");
  if (offlineForm) {
    if (pwa) offlineForm.dataset.baseSnapshot = JSON.stringify(snapshot(offlineForm));
    offlineForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const pairs = Array.from(new FormData(offlineForm).entries())
        .map(([n, v]) => [n, String(v)]);
      const browserMessage = () => {
        bannerContent(
          "<strong>\u26a0\ufe0f Keine Verbindung zum Server.</strong> " +
          "Im normalen Browser wird nichts offline gespeichert \u2013 " +
          "das geht nur in der als App installierten Version (PWA)."
        );
      };
      if (!pwa) {
        // Browser: nur online speichern, sonst Meldung
        if (!navigator.onLine) { browserMessage(); return; }
        fetch(offlineForm.action || location.href, {
          method: "POST",
          body: new URLSearchParams(pairs),
          redirect: "follow",
          headers: { "Accept": "text/html" },
        }).then((resp) => {
          if (resp.ok && !resp.url.includes("/auth/login")) {
            location.replace(resp.url);
          } else if (resp.url.includes("/auth/login")) {
            location.href = resp.url;
          } else {
            resp.text().then((t) => {
              const div = document.createElement("div");
              div.textContent = t.trim().slice(0, 200);
              bannerContent("<strong>\u26a0\ufe0f Speichern fehlgeschlagen:</strong> " + div.innerHTML);
            });
          }
        }).catch(browserMessage);
        return;
      }
      if (!navigator.onLine) {
        const pending = queueOffline(offlineForm, offlineForm.dataset.offlineLabel);
        bannerContent(
          "<strong>\ud83d\udcbe Offline gespeichert.</strong> " + pending +
          " \u00c4nderung(en) liegen lokal vor und werden automatisch synchronisiert, sobald du wieder online bist. " +
          "Bei Konflikten werden deine \u00c4nderungen mit dem aktuellen Stand zusammengef\u00fchrt."
        );
        return;
      }
      fetch(offlineForm.action || location.href, {
        method: "POST",
        body: new URLSearchParams(pairs),
        redirect: "follow",
        headers: { "Accept": "text/html" },
      }).then((resp) => {
        if (resp.ok && !resp.url.includes("/auth/login")) {
          location.replace(resp.url);
        } else if (resp.url.includes("/auth/login")) {
          queueOffline(offlineForm, offlineForm.dataset.offlineLabel);
          syncFailed("Sitzung abgelaufen \u2013 bitte neu anmelden. Die \u00c4nderung wurde lokal gesichert und danach automatisch synchronisiert.");
        } else {
          resp.text().then((t) => {
            const div = document.createElement("div");
            div.textContent = t.trim().slice(0, 200);
            bannerContent("<strong>\u26a0\ufe0f Speichern fehlgeschlagen:</strong> " + div.innerHTML);
          });
        }
      }).catch(() => {
        queueOffline(offlineForm, offlineForm.dataset.offlineLabel);
        bannerContent(
          "<strong>\ud83d\udcbe Server nicht erreichbar \u2013 offline gespeichert.</strong> " +
          "Die \u00c4nderung wird automatisch synchronisiert, sobald eine Verbindung besteht."
        );
      });
    });
  }
  const syncAllBtn = document.getElementById("sync-all-offline");
  if (syncAllBtn) {
    syncAllBtn.addEventListener("click", () => {
      if (!isStandalone()) {
        syncAllBtn.disabled = true;
        fetch("/api/offline-manifest")
          .catch(() => {})
          .finally(() => { location.reload(); });
        return;
      }
      syncAllBtn.disabled = true;
      prepareOfflineAll().finally(() => { syncAllBtn.disabled = false; });
    });
  }
  if (pwa) {
    window.addEventListener("online", syncQueue);
    window.addEventListener("focus", () => {
      if (loadQueue().length && navigator.onLine) syncQueue();
    });
    updateBanner();
  }
});

// ---------- Trainingspläne im Kurs sortieren (Reihenfolge via API speichern) ----------
document.addEventListener("DOMContentLoaded", () => {
  const table = document.getElementById("plan-order-table");
  if (!table || !table.dataset.reorderUrl) return;
  const tbody = table.querySelector("tbody");
  if (!tbody) return;
  const meta = document.querySelector('meta[name="csrf-token"]');
  const csrf = meta ? meta.content : "";

  enablePointerSort(tbody, "tr[data-plan-id]", ".drag-handle", () => {
    // Neue Reihenfolge ans Backend; Seite neu laden, damit die Nummern stimmen
    const order = Array.from(tbody.querySelectorAll("tr[data-plan-id]")).map(
      (tr) => parseInt(tr.dataset.planId, 10)
    );
    fetch(table.dataset.reorderUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({ order: order }),
    })
      .then((r) => {
        if (r.ok) location.reload();
        else alert("Sortierung konnte nicht gespeichert werden.");
      })
      .catch(() => alert("Sortierung konnte nicht gespeichert werden."));
  });
});

// ---------- Modal: nicht katalogisierte Übungen in den Katalog übernehmen ----------
document.addEventListener("DOMContentLoaded", () => {
  const modal = document.getElementById("transfer-modal");
  if (!modal || modal.hasAttribute("data-bound")) return;
  modal.setAttribute("data-bound", "1");
  const form = modal.querySelector("form");

  document.querySelectorAll("[data-transfer-open]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const d = btn.dataset;
      // Vorschau befüllen + Werte als Hidden-Felder ans Formular geben
      modal.querySelector("[data-tf-title]").textContent = d.title || "(ohne Titel)";
      modal.querySelector("[data-tf-content]").textContent = d.content || "—";
      modal.querySelector("[data-tf-location]").textContent = d.location || "—";
      modal.querySelector("[data-tf-media]").textContent = d.media || "—";
      modal.querySelector("[data-tf-remarks]").textContent = d.remarks || "—";
      form.querySelector('[name="from_item"]').value = d.fromItem || "";
      form.querySelector('[name="title"]').value = d.title || "";
      form.querySelector('[name="content"]').value = d.content || "";
      form.querySelector('[name="location"]').value = d.location || "";
      form.querySelector('[name="media"]').value = d.media || "";
      form.querySelector('[name="remarks"]').value = d.remarks || "";
      form.querySelector('[name="laps"]').value = d.laps || "";
      form.querySelector('[name="distance_m"]').value = d.distance || "";
      modal.showModal();
    });
  });
  const closeBtn = modal.querySelector("[data-tf-close]");
  if (closeBtn) closeBtn.addEventListener("click", () => modal.close());
});

// ---------- Modal: Bulk-Freigabe mehrerer Benutzer (Kurs-Freigaben) ----------
document.addEventListener("DOMContentLoaded", () => {
  const modal = document.getElementById("bulk-share-modal");
  if (!modal || modal.hasAttribute("data-bound")) return;
  modal.setAttribute("data-bound", "1");

  document.querySelectorAll("[data-bulk-open]").forEach((btn) => {
    btn.addEventListener("click", () => modal.showModal());
  });
  const closeBtn = modal.querySelector("[data-bulk-close]");
  if (closeBtn) closeBtn.addEventListener("click", () => modal.close());
  // Klick auf den Hintergrund schliesst das Popup
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.close();
  });
});

// ---------- Modal: Export mit PDF/PNG-Auswahl (Einzell-Export) ----------
document.addEventListener("DOMContentLoaded", () => {
  const modal = document.getElementById("export-modal");
  if (!modal || modal.hasAttribute("data-bound")) return;
  modal.setAttribute("data-bound", "1");

  document.querySelectorAll("[data-export-open]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const urls = {
        "pdf": btn.dataset.pdfUrl,
        "png": btn.dataset.pngUrl,
        "short-pdf": btn.dataset.shortPdfUrl,
        "short-png": btn.dataset.shortPngUrl,
        "thermal55-pdf": btn.dataset.thermal55PdfUrl,
        "thermal55-png": btn.dataset.thermal55PngUrl,
        "thermal80-pdf": btn.dataset.thermal80PdfUrl,
        "thermal80-png": btn.dataset.thermal80PngUrl,
      };
      Object.entries(urls).forEach(([key, url]) => {
        const link = modal.querySelector(`[data-export-link="${key}"]`);
        if (link) link.href = url || "#";
      });
      modal.showModal();
    });
  });
  const closeBtn = modal.querySelector("[data-export-close]");
  if (closeBtn) closeBtn.addEventListener("click", () => modal.close());
  // Klick auf den Hintergrund schliesst das Popup
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.close();
  });
});

// ---------- Modal: Bulk-Export mit Teilauswahl der Trainingsplaene ----------
document.addEventListener("DOMContentLoaded", () => {
  const modal = document.getElementById("bulk-export-modal");
  if (!modal || modal.hasAttribute("data-bound")) return;
  modal.setAttribute("data-bound", "1");

  // Auswahl-Helfer: alle / nur zukuenftige Plaene (Datum >= heute)
  const selAll = modal.querySelector("[data-sel-all]");
  const selFuture = modal.querySelector("[data-sel-future]");
  const planBoxes = () => Array.from(modal.querySelectorAll('input[name="plan_ids"]'));
  const isFuture = (val) => {
    if (!val) return false;
    const d = new Date(val + "T00:00:00");
    const today = new Date(); today.setHours(0, 0, 0, 0);
    return d >= today;
  };
  if (selAll) selAll.addEventListener("change", () => {
    planBoxes().forEach((box) => { box.checked = selAll.checked; });
    if (selFuture) selFuture.checked = false;
  });
  if (selFuture) selFuture.addEventListener("change", () => {
    planBoxes().forEach((box) => { box.checked = selFuture.checked && isFuture(box.dataset.date); });
    if (selAll) selAll.checked = false;
  });
  modal.addEventListener("change", (e) => {
    if (e.target.name === "plan_ids") {
      if (selAll) selAll.checked = false;
      if (selFuture) selFuture.checked = false;
    }
  });

  document.querySelectorAll("[data-bulk-export-open]").forEach((btn) => {
    btn.addEventListener("click", () => modal.showModal());
  });
  const closeBtn = modal.querySelector("[data-bulk-export-close]");
  if (closeBtn) closeBtn.addEventListener("click", () => modal.close());
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.close();
  });
});
