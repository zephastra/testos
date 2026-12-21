import Vue from "vue";

const root = document.getElementById("root");
const total = root.dataset.total;

new Vue({
  data: () => ({ score: "", note: "" }),
  methods: {
    submit(event) {
      event.preventDefault();
      const send = () => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", "/samples");
        xhr.setRequestHeader("Content-Type", "application/json; charset=UTF-8");
        xhr.send(JSON.stringify({
          note: this.note, score: Number(this.score) + (FAULT === "wrong" ? 1 : 0),
        }));
      };
      send();
      if (FAULT === "repeat") send();
    },
  },
  render(h) {
    return h("section", [
      h("output", { attrs: { "data-testid": "sum" } }, FAULT === "stale" ? "5" : total),
      h("form", { attrs: { id: "add" }, on: { submit: this.submit } }, [
        h("select", {
          attrs: { name: "score" },
          on: { change: e => { this.score = e.target.value; } },
        }, ["", "5", "7", "8"].map(value => h("option", { attrs: { value } }, value))),
        h("input", {
          attrs: { name: "note" },
          on: { input: e => { this.note = e.target.value; } },
        }),
        h("button", { attrs: { type: "submit", disabled: !this.score || !this.note } }, "Save"),
      ]),
    ]);
  },
}).$mount(root);
