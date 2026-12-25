const root = document.getElementById("root");
root.innerHTML = `
  <output data-testid="sum"></output>
  <form id="add">
    <input type="number" min="1" max="9" name="score" required>
    <input name="note" required>
    <button type="submit" disabled>Save</button>
  </form>`;
root.querySelector("output").textContent = root.dataset.total;
const form = root.querySelector("form");
const button = form.querySelector("button");
form.oninput = () => { button.disabled = !form.checkValidity(); };
form.onsubmit = (event) => {
  event.preventDefault();
  const data = new FormData(form);
  const score = Number(data.get("score"));
  const note = data.get("note");
  const send = () => fetch("/samples", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ score, note }),
  });
  send();
};
