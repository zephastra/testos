import React, { useState } from "react";
import { createRoot } from "react-dom/client";

const root = document.getElementById("root");

function Editor() {
  const [score, setScore] = useState("");
  const [note, setNote] = useState("");
  function submit(event) {
    event.preventDefault();
    const send = () => fetch("/samples", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ score: Number(score) + (FAULT === "wrong" ? 1 : 0), note }),
    });
    send();
    if (FAULT === "repeat") setTimeout(send, 50);
  }
  return <>
    <output data-testid="sum">{FAULT === "stale" ? "5" : root.dataset.total}</output>
    <form id="add" onSubmit={submit}>
      <input type="number" name="score" value={score} onChange={e => setScore(e.target.value)} />
      <textarea name="note" value={note} onChange={e => setNote(e.target.value)} />
      <button type="submit" disabled={!score || !note}>Save</button>
    </form>
  </>;
}
createRoot(root).render(<Editor />);
