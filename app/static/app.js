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
