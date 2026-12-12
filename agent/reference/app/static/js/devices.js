// Справочник приборов: добавление, редактирование, удаление (REST API /api/devices)
(() => {
  const form = document.getElementById("device-form");
  const tbody = document.querySelector("#devices-table tbody");
  const saveBtn = document.getElementById("save-btn");
  const cancelBtn = document.getElementById("cancel-btn");
  const title = document.getElementById("form-title");
  let devices = [];

  // при смене типа подставляем типовую разрядность
  form.type.addEventListener("change", () => {
    if (form.id.value) return;
    form.digits_frac.value = form.type.value === "water" ? 3 : 1;
  });

  function resetForm() {
    form.reset();
    form.id.value = "";
    title.textContent = "Добавить прибор";
    saveBtn.textContent = "Добавить";
    cancelBtn.hidden = true;
  }

  function fill(d) {
    form.id.value = d.id;
    form.type.value = d.type;
    form.serial_number.value = d.serial_number;
    form.location.value = d.location;
    form.digits_int.value = d.digits_int;
    form.digits_frac.value = d.digits_frac;
    if (form.owner_id) form.owner_id.value = d.owner_id;
    title.textContent = `Редактирование прибора № ${d.serial_number}`;
    saveBtn.textContent = "Сохранить";
    cancelBtn.hidden = false;
    form.scrollIntoView({ behavior: "smooth" });
  }

  async function load() {
    devices = await api("/api/devices");
    const cols = window.IS_ADMIN ? 7 : 6;
    tbody.innerHTML = devices.length ? devices.map(d => `
      <tr data-id="${d.id}">
        <td><span class="tag ${d.type}">${esc(d.type_title)}</span></td>
        <td><a href="/devices/${d.id}"><b>${esc(d.serial_number)}</b></a></td>
        <td>${esc(d.location)}</td>
        <td>${d.digits_int}${d.digits_frac ? "+" + d.digits_frac : ""}</td>
        ${window.IS_ADMIN ? `<td>${esc(d.owner)}</td>` : ""}
        <td class="num">${d.last_value !== null ? fmtNum(d.last_value, d.digits_frac) + " " + d.unit : "—"}</td>
        <td><div class="actions">
          <a class="btn small" href="/devices/${d.id}">Показания</a>
          <button class="btn small secondary edit">Изменить</button>
          <button class="btn small danger del">Удалить</button>
        </div></td>
      </tr>`).join("") : `<tr><td colspan="${cols}" class="muted">Приборов пока нет — добавьте первый.</td></tr>`;
    tbody.querySelectorAll(".edit").forEach(b => b.onclick = () => fill(devices.find(d => d.id == b.closest("tr").dataset.id)));
    tbody.querySelectorAll(".del").forEach(b => b.onclick = () => remove(devices.find(d => d.id == b.closest("tr").dataset.id), b));
  }

  async function remove(d, btn) {
    // двойное нажатие вместо всплывающего окна подтверждения
    if (!btn.dataset.armed) {
      btn.dataset.armed = "1";
      btn.textContent = "Точно удалить?";
      setTimeout(() => { delete btn.dataset.armed; btn.textContent = "Удалить"; }, 3000);
      return;
    }
    try {
      await api(`/api/devices/${d.id}`, { method: "DELETE" });
      toast(`Прибор № ${d.serial_number} удалён`);
      if (form.id.value == d.id) resetForm();
      load();
    } catch (e) { toast(e.message, true); }
  }

  form.addEventListener("submit", async e => {
    e.preventDefault();
    const body = {
      type: form.type.value,
      serial_number: form.serial_number.value.trim(),
      location: form.location.value.trim(),
      digits_int: Number(form.digits_int.value),
      digits_frac: Number(form.digits_frac.value),
    };
    if (form.owner_id) body.owner_id = Number(form.owner_id.value);
    const id = form.id.value;
    try {
      if (id) {
        await api(`/api/devices/${id}`, { method: "PUT", json: body });
        toast("Прибор сохранён");
      } else {
        await api("/api/devices", { method: "POST", json: body });
        toast("Прибор добавлен");
      }
      resetForm();
      load();
    } catch (err) { toast(err.message, true); }
  });
  cancelBtn.onclick = resetForm;

  load().catch(e => toast(e.message, true));
})();
