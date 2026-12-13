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

  const exSelect = document.querySelector("[data-exercise-select]");
  const insertBtn = document.querySelector("[data-insert-from-exercise]");
  if (exSelect && insertBtn) {
    insertBtn.addEventListener("click", () => {
      const opt = exSelect.selectedOptions[0];
      if (!opt || !opt.value) return;
      fetch("/exercises/" + opt.value, { headers: { Accept: "application/json" } })
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status))))
        .then((ex) => {
          const add = document.querySelector("[data-add-row]");
          add.click();
          const groups = rowsContainer.querySelectorAll(".row-group");
          const last = groups[groups.length - 1];
          last.querySelector('input[name^="item_title_"]').value = ex.title;
          last.querySelector('textarea[name^="item_content_"]').value = ex.content;
          last.querySelector('input[name^="item_location_"]').value = ex.location;
          last.querySelector('input[name^="item_media_"]').value = ex.media;
          last.querySelector('input[name^="item_remarks_"]').value = ex.remarks;
          const sel = last.querySelector('select[name^="item_exercise_"]');
          if (sel) sel.value = ex.id;
          renumber();
        })
        .catch(() => alert("Übung konnte nicht geladen werden."));
    });
  }
});

// ---------- Offline-Bearbeitung & Synchronisierung ----------
const QUEUE_KEY = "sp-offline-queue";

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

function updateBanner() {
  const q = loadQueue();
  if (!q.length) {
    const b = syncBanner();
    if (b) { b.hidden = true; b.innerHTML = ""; }
    return;
  }
  if (!navigator.onLine) {
    bannerContent(
      "<strong>📱 Offline.</strong> " + q.length +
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

function syncDone() {
  const b = bannerContent(
    "<strong>\u2705 Alle offline gespeicherten \u00c4nderungen wurden synchronisiert.</strong> " +
    "<button class=\"btn btn-small\" id=\"sync-reload\">Seite neu laden</button>"
  );
  if (b) b.querySelector("#sync-reload").addEventListener("click", () => location.reload());
}

function syncQueue() {
  const q = loadQueue();
  if (!q.length) { updateBanner(); return; }
  if (!navigator.onLine) { updateBanner(); return; }
  const item = q[0];
  fetch(item.url, {
    method: "POST",
    body: new URLSearchParams(item.pairs),
    redirect: "follow",
    headers: { "Accept": "text/html" },
  })
    .then((resp) => {
      if (resp.ok && !resp.url.includes("/auth/login")) {
        q.shift();
        saveQueue(q);
        if (q.length) { syncQueue(); return; }
        const formPath = new URL(item.url, location.href).pathname;
        if (location.pathname === formPath) {
          location.replace(resp.url);
        } else {
          syncDone();
        }
      } else if (resp.status === 404) {
        q.shift();
        saveQueue(q);
        syncFailed("Der zugeh\u00f6rige Plan wurde gel\u00f6scht \u2013 die \u00c4nderung wurde verworfen.");
      } else {
        syncFailed("Synchronisierung fehlgeschlagen (Sitzung abgelaufen oder Server nicht erreichbar). Die \u00c4nderungen bleiben lokal gespeichert.");
      }
    })
    .catch(() => syncFailed("Keine Verbindung zum Server. Die \u00c4nderungen bleiben lokal gespeichert."));
}

document.addEventListener("DOMContentLoaded", () => {
  const offlineForm = document.querySelector("form[data-offline-sync]");
  if (offlineForm) {
    offlineForm.addEventListener("submit", (e) => {
      if (offlineForm.dataset.syncing === "1") return;
      e.preventDefault();
      const pairs = Array.from(new FormData(offlineForm).entries())
        .map(([name, value]) => [name, String(value)]);
      const q = loadQueue();
      q.push({
        url: offlineForm.action || location.href,
        label: offlineForm.dataset.offlineLabel || document.title,
        saved_at: new Date().toISOString(),
        pairs: pairs,
      });
      saveQueue(q);
      updateBanner();
      if (navigator.onLine) {
        syncQueue();
      } else {
        bannerContent(
          "<strong>💾 Offline gespeichert.</strong> Die \u00c4nderung wird automatisch synchronisiert, sobald du wieder online bist. Du kannst den Plan offline weiterbearbeiten."
        );
      }
    });
  }
  window.addEventListener("online", syncQueue);
  window.addEventListener("focus", () => {
    if (loadQueue().length && navigator.onLine) syncQueue();
  });
  updateBanner();
});
