"use strict";
const $ = id => document.getElementById(id);
const labels = {todo: "К выполнению", doing: "В работе", done: "Готово"};
let board, selected, requestId = 0, dialogId = 0;

// Данные пользователя всегда вставляются как обычный текст.
function node(tag, text, cls = "") {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = cls;
  return item;
}

async function api(path, method = "GET", data) {
  const options = {method};
  if (data) {
    options.headers = {"Content-Type": "application/json"};
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error);
    error.status = response.status;
    throw error;
  }
  return result;
}

function card(task) {
  const button = node("button", "", "card");
  const name = board.members.find(m => m.id === task.member).name;
  const person = node("span", "", "assignee");
  person.append(node("span", name[0], "avatar m" + task.member), name);
  const meta = node("span", "", "meta");
  const date = task.due.split("-").reverse().join(".");
  const prefix = task.late ? "Просрочено · " : "";
  meta.append(person, node("time", prefix + date, task.late ? "overdue" : ""));
  button.append(node("span", "№ " + task.id, "num"), node("strong", task.title), meta);
  button.onclick = () => openEditor(task);
  return button;
}

// Все три фильтра действуют одновременно на последнюю полученную доску.
function render() {
  if (!board) return;
  const query = $("query").value.trim().toLowerCase();
  const person = Number($("person").value);
  const tasks = board.tasks.filter(t => (!person || t.member === person)
    && (!$("late").checked || t.late) && t.title.toLowerCase().includes(query));
  const done = tasks.filter(t => t.state === "done").length;
  const late = tasks.filter(t => t.late).length;
  $("summary").textContent = "Показано " + tasks.length + " из " + board.tasks.length
    + "   ·   Готово " + done + "   ·   Просрочено " + late;
  $("board").replaceChildren();
  for (const [state, label] of Object.entries(labels)) {
    const col = node("section", "", "column " + state);
    const list = tasks.filter(t => t.state === state);
    const heading = node("h2", label);
    heading.append(node("span", list.length));
    col.append(heading, ...list.map(card));
    if (!list.length) col.append(node("p", "Нет задач", "empty"));
    $("board").append(col);
  }
}

async function load() {
  const id = ++requestId;
  $("notice").textContent = "";
  try {
    const snapshot = await api("/api/board");
    if (id !== requestId) return;
    if (!board) {
      for (const m of snapshot.members) {
        $("person").add(new Option(m.name, m.id));
        $("member").add(new Option(m.name, m.id));
      }
    }
    board = snapshot;
    $("add").disabled = false;
    render();
  } catch {
    if (id === requestId) $("notice").textContent = "Нет связи с сервером. Нажмите «Обновить».";
  }
}

async function openEditor(task) {
  const id = ++dialogId;
  selected = task;
  $("heading").textContent = task ? "Задача № " + task.id : "Новая задача";
  $("title").value = task?.title ?? "";
  $("due").value = task?.due ?? board.today;
  $("member").value = task?.member ?? (Number($("person").value) || 1);
  $("state").value = task?.state ?? "todo";
  $("warning").textContent = "";
  $("stateLabel").hidden = $("log").hidden = !task;
  $("events").textContent = "Загрузка…";
  $("save").disabled = false;
  $("editor").showModal();
  if (!task) return;
  try {
    const {events} = await api("/api/tasks/" + task.id + "/history");
    if (id !== dialogId) return;
    $("events").replaceChildren();
    for (const event of events) {
      const from = event.previous ? labels[event.previous] + " → " : "Создание → ";
      const row = node("p", from + labels[event.current]);
      const time = new Date(event.changed.replace(" ", "T") + "Z");
      row.append(node("time", time.toLocaleString("ru-RU")));
      $("events").append(row);
    }
    $("events").scrollTop = $("events").scrollHeight;
  } catch {
    if (id === dialogId) $("events").textContent = "Не удалось получить историю.";
  }
}

function resetFilters() {
  $("person").value = $("query").value = "";
  $("late").checked = false;
  render();
}

$("form").onsubmit = async event => {
  event.preventDefault();
  const data = {title: $("title").value.trim(), member: Number($("member").value),
    due: $("due").value};
  const task = selected;
  if (task) Object.assign(data, {version: task.version, state: $("state").value});
  $("save").disabled = $("close").disabled = $("cancel").disabled = true;
  try {
    await api("/api/tasks" + (task ? "/" + task.id : ""), task ? "PUT" : "POST", data);
    $("editor").close();
    resetFilters();
    await load();
  } catch (error) {
    $("warning").textContent = error.status ? error.message : "Проверьте связь и обновите доску.";
    if (error.status === 409) await load();
    else $("save").disabled = false;
  } finally {
    $("close").disabled = $("cancel").disabled = false;
  }
};
$("editor").oncancel = event => { if ($("close").disabled) event.preventDefault(); };
$("cancel").onclick = $("close").onclick = () => $("editor").close();
$("add").onclick = () => openEditor(null);
$("refresh").onclick = load;
$("reset").onclick = resetFilters;
$("filters").oninput = render;
load();

