document.addEventListener("submit", event => {
  const message = event.submitter?.dataset.confirm;
  if (message && !window.confirm(message)) event.preventDefault();
});
for (const box of document.querySelectorAll("[data-copy]")) {
  const source = box.form.elements.namedItem(box.dataset.copy);
  const destination = box.form.elements.namedItem(box.dataset.destination);
  const sync = () => {
    destination.readOnly = box.checked;
    if (box.checked) destination.value = source.value;
  };
  source.addEventListener("input", sync);
  box.addEventListener("change", sync);
}
for (const input of document.querySelectorAll("[data-filter]")) {
  input.addEventListener("input", () => {
    const term = input.value.trim().toLowerCase();
    for (const row of document.querySelectorAll("tbody tr[data-row]")) {
      row.hidden = !row.textContent.toLowerCase().includes(term);
    }
  });
}
for (const input of document.querySelectorAll("input[data-max-mb]")) {
  input.addEventListener("change", () => {
    const limit = Number(input.dataset.maxMb);
    const tooBig = input.files[0]?.size > limit * 1024 * 1024;
    input.setCustomValidity(tooBig ? `Choose a file of ${limit} MB or smaller.` : "");
    input.reportValidity();
  });
}
document.querySelectorAll("[data-print]").forEach(button=>button.addEventListener("click",()=>window.print()));
document.addEventListener("submit",event=>{
  if(event.defaultPrevented||!event.submitter)return;
  const button=event.submitter;
  button.setAttribute("aria-busy","true");
  button.textContent="Working…";
});
window.addEventListener("pageshow",event=>{if(event.persisted&&document.querySelector("[aria-busy=true]"))location.reload()});
