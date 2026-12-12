"use strict";
const $ = (selector) => document.querySelector(selector);
let spec, active, pending;
async function request(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) throw Error(body.error);
  return body;
}
function el(tag, label) {
  const item = document.createElement(tag);
  item.textContent = label;
  return item;
}
function restore(rows) {
  $("#input").value = JSON.stringify(rows, null, 2);
  pending = null;
  const table = document.createElement("table");
  const heading = table.insertRow();
  for (const key of Object.keys(spec.fields)) heading.append(el("th", key));
  for (const [index, row] of rows.entries()) {
    const tr = table.insertRow();
    for (const [key, rule] of Object.entries(spec.fields)) {
      const field = document.createElement(Array.isArray(rule) ? "select" : "input");
      if (Array.isArray(rule)) {
        for (const option of rule) field.append(new Option(option, option));
      } else if (typeof rule === "number") {
        field.type = "number";
        field.min = 0;
        field.max = rule;
      }
      field.setAttribute("aria-label", key + " row " + (index + 1));
      field.value = row[key];
      field.oninput = () => {
        row[key] =
          typeof spec.sample[0][key] === "number" && field.value !== "" ? Number(field.value) : field.value;
        $("#input").value = JSON.stringify(rows, null, 2);
      };
      tr.insertCell().append(field);
    }
    const remove = el("button", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", "Remove row " + (index + 1));
    remove.disabled = rows.length === 1;
    remove.onclick = () => restore(rows.filter((_, i) => i !== index));
    tr.insertCell().append(remove);
  }
  $("#grid").replaceChildren(table);
  $("#add").disabled = rows.length >= 100;
  $("#add").onclick = () => restore([...rows, { ...spec.sample[0], id: "" }]);
}
$("#input").onchange = () => {
  try {
    const rows = JSON.parse($("#input").value);
    if (
      !Array.isArray(rows) ||
      !rows.length ||
      rows.length > 100 ||
      rows.some((row) => !row || typeof row !== "object" || Array.isArray(row))
    )
      throw Error("Use 1 to 100 records.");
    restore(rows);
    $("#error").textContent = "";
  } catch (error) {
    $("#error").textContent = error.message;
  }
};
function display(run) {
  active = run;
  $("#report").replaceChildren(el("strong", run.metric + " " + run.unit), el("p", run.summary));
  const table = document.createElement("table");
  const header = table.insertRow();
  for (const name of Object.keys(run.details[0])) header.append(el("th", name));
  for (const row of run.details) {
    const tr = table.insertRow();
    for (const value of Object.values(row)) tr.append(el("td", value));
  }
  $("#report").append(table);
  $("#export").disabled = false;
}
async function historyList() {
  const runs = await request("/api/runs");
  $("#history").replaceChildren();
  for (const run of runs) {
    const button = el(
      "button",
      "#" + run.run + "   " + run.created + "   ·   " + run.metric + " " + run.unit,
    );
    button.onclick = () => {
      restore(run.rows);
      display(run);
    };
    $("#history").append(button);
  }
  if (!runs.length) $("#history").append(el("p", "Run the sample to start a comparison."));
  if (!active && runs.length) {
    restore(runs[0].rows);
    display(runs[0]);
  }
}
$("form").onsubmit = async (event) => {
  event.preventDefault();
  const submit = $("button[type=submit]");
  submit.disabled = true;
  $("#error").textContent = "";
  try {
    const body = JSON.stringify(JSON.parse($("#input").value));
    if (pending?.body !== body) pending = { body, id: crypto.randomUUID() };
    const run = await request("/api/runs", {
      method: "POST",
      body,
      headers: { "Content-Type": "application/json", "Idempotency-Key": pending.id },
    });
    pending = null;
    display(run);
    await historyList();
  } catch (error) {
    $("#error").textContent = error.message;
  } finally {
    submit.disabled = false;
  }
};
$("#export").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(active, null, 2)], { type: "application/json" }));
  a.download = "run-" + active.run + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
async function start() {
  spec = await request("/api/scenario");
  document.title = $("h1").textContent = spec.name;
  $("#purpose").textContent = spec.purpose;
  $("#rules").textContent = spec.rule;
  $("#reset").onclick = () => restore(structuredClone(spec.sample));
  $("#reset").click();
  await historyList();
}
start().catch((error) => ($("#error").textContent = error.message));
