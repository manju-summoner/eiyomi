// The demo page: the trial page of the Python version (src/eiyomi/ui.py) with the
// readings computed in the browser by the JavaScript version, in a worker (worker.js).
// This module imports nothing, so it can tell when the worker or its modules fail to load.

const $ = (id) => document.getElementById(id);
const HOW_LABEL = { model: "モデル", unseen: "未知の単位（手書きのルール）", override: "上書きのルール", covered: "上書きのルールの範囲" };
const SRC_LABEL = { phonics: "phonics", loanword: "loanword", tuned: "tuned" };
const LOAD_HINT = "リポジトリのフォルダーをルートにしてページを配信しているか（モデルなどは ../../src/eiyomi/ から読み込みます）、ブラウザーが新しいか確かめてください。";
let selected = null;
let timer = null;
let seq = 0;
let failed = false;

// Requests to the worker: id -> {resolve, reject}.
const pending = new Map();
let nextId = 0;
let worker = null;
let startError = null;
try {
  worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
} catch (e) {
  // A browser without module workers, or a page not allowed to start one.
  startError = e;
}
worker?.addEventListener("message", ({ data }) => {
  const request = pending.get(data.id);
  if (request === undefined) return;
  pending.delete(data.id);
  if (data.loading) showLoadError(data.error);
  if ("error" in data) request.reject(new Error(data.error)); else request.resolve(data.result);
});
// The worker's modules did not load (a syntax the browser does not know, a missing file).
worker?.addEventListener("error", (ev) => {
  ev.preventDefault();
  showLoadError(ev.message || "ワーカーを起動できません");
  for (const request of pending.values()) request.reject(new Error("ワーカーを起動できません"));
  pending.clear();
});

function ask(type, ...args) {
  // Once loading failed, no answer comes (or only the same error): nothing is sent.
  if (failed) return Promise.reject(new Error("モデルを読み込めませんでした"));
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    worker.postMessage({ id, type, args });
  });
}

function showLoadError(message) {
  failed = true;
  closeDetail();
  $("converted").textContent = "";
  $("table").replaceChildren(el("div", { class: "empty warn" }, "モデルを読み込めませんでした: " + message),
    el("div", { class: "empty" }, LOAD_HINT));
}

function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v; else e.setAttribute(k, v);
  }
  for (const c of children) e.append(c instanceof Node ? c : document.createTextNode(c ?? ""));
  return e;
}

async function refresh() {
  const mine = ++seq;
  let data;
  try {
    data = await ask("convert", $("text").value);
  } catch (e) {
    if (mine === seq && !failed) {
      closeDetail();
      $("converted").textContent = "";
      $("table").replaceChildren(el("div", { class: "empty warn" }, "変換できませんでした: " + e.message));
    }
    return;
  }
  // A later edit wins over this result.
  if (mine !== seq) return;
  $("converted").textContent = data.text;
  $("copy").disabled = false;
  renderTable(data);
}

async function copyConverted() {
  const button = $("copy");
  try {
    await navigator.clipboard.writeText($("converted").textContent);
    button.textContent = "コピーしました";
  } catch (e) {
    button.textContent = "コピーできませんでした";
  }
  setTimeout(() => { button.textContent = "コピー"; }, 1500);
}

function closeDetail() {
  selected = null;
  $("detail").hidden = true;
  $("detail").replaceChildren();
}

function renderTable(data) {
  const box = $("table");
  box.replaceChildren();
  for (const n of data.notices) box.append(el("div", { class: "empty warn" }, n));
  if (selected !== null && !data.rows.some((row) => rowKey(row) === selected)) closeDetail();
  if (!data.rows.length) {
    box.append(el("div", { class: "empty" }, "英字の語がありません"));
    return;
  }
  const head = el("tr", {}, el("th", {}, "語"), el("th", {}, "既定の読み"),
    el("th", {}, "辞書なし"), el("th", {}, "辞書"), el("th", {}, "印"));
  const body = el("tbody");
  data.rows.forEach((row) => {
    const tr = el("tr", {}, el("td", { class: "word" }, row.word), el("td", { class: "default" }, row.default));
    tr.append(el("td", { class: row.bare === row.default ? "" : "diff" }, row.bare));
    tr.append(el("td", {}, row.dictionary.map((d) => (row.parts.length > 1 || d.part !== row.word.toLowerCase().replace(/’/g, "'") ? d.part + ": " : "") + d.kana).join(" / ")));
    const tags = el("td", { class: "tags" });
    if (row.parts.length > 1) tags.append(el("span", { class: "tag" }, "分割 " + row.parts.join(" | ")));
    if (row.acronyms.length) tags.append(el("span", { class: "tag" }, "頭字語 " + row.acronyms.join(" ")));
    if (row.shortened) tags.append(el("span", { class: "tag" }, "先頭だけ"));
    if (row.special) tags.append(el("span", { class: "tag" }, row.special));
    tr.append(tags);
    if (rowKey(row) === selected) tr.classList.add("selected");
    // Rows can be reached with Tab and opened with Enter or Space, as well as clicked.
    tr.tabIndex = 0;
    tr.addEventListener("click", () => select(row, tr));
    tr.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(row, tr); }
    });
    body.append(tr);
  });
  box.append(el("table", {}, el("thead", {}, head), body));
}

// A row is told apart by its word and the next word, by which the is read (the apple, the one).
function rowKey(row) {
  return JSON.stringify([row.word, row.next]);
}

async function select(row, tr) {
  const key = rowKey(row);
  selected = key;
  document.querySelectorAll("tbody tr.selected").forEach((r) => r.classList.remove("selected"));
  tr.classList.add("selected");
  let data;
  try {
    data = await ask("explain", row.word, row.next);
  } catch (e) {
    if (selected === key) {
      $("detail").hidden = false;
      $("detail").replaceChildren(el("p", { class: "warn" }, "内訳を出せませんでした: " + e.message));
    }
    return;
  }
  // A later click, or an edit that removed the word, wins over this result.
  if (selected === key) renderDetail(data);
}

function renderDetail(data) {
  const box = $("detail");
  box.hidden = false;
  box.replaceChildren(el("h2", {}, "内訳: " + data.word + " → " + data.default));
  for (const part of data.parts) {
    const sec = el("div", { class: "part" });
    if (data.parts.length > 1) sec.append(el("h3", {}, part.part));
    const facts = el("dl", { class: "facts" });
    const fact = (k, v) => facts.append(el("dt", {}, k), el("dd", {}, v));
    // The article the is read by the next word; the rules give the reading of a title.
    if (part.special) fact("読み", part.special + "として読みます: " + (data.next ? data.default : part.rules));
    if (data.next) fact("次の語", data.next.word + (data.next.kana === null ? "（読めない語なので ザ）" : "（" + data.next.kana + "）"));
    if (part.acronym) fact("読み", "頭字語として 1 文字ずつ: " + part.spelled);
    if (part.ending) fact("語尾", part.ending + " を付けて読みます（下の内訳は語尾の前の部分）");
    if (part.dictionary) fact("辞書", (part.dictionary.word === part.part.toLowerCase() ? "" : part.dictionary.word + " → ") + part.dictionary.kana + "（既定の読みはこちら）");
    fact("ルールの読み", part.rules + (part.fallback ? "（音素からカナにならないので 1 文字ずつ読みました）" : ""));
    sec.append(facts);
    if (part.steps.length) {
      const head = el("tr", {}, el("th", {}, "単位"), el("th", {}, "モデルの音素"), el("th", {}, "使った音素"),
        el("th", {}, "カナ（この単位だけ）"), el("th", {}, "どこから"), el("th", {}, "ルール"));
      const body = el("tbody");
      for (const s of part.steps) {
        const rule = s.rule;
        const ruleCell = el("td");
        if (rule && s.how === "override") {
          ruleCell.append(el("span", { class: "mono" }, rule.chunk + " → " + (rule.out || "(無音)")),
            " ", el("span", { class: "tag" }, SRC_LABEL[rule.src]),
            ...(rule.left || rule.right ? [" ", el("span", { class: "note mono" }, "左 " + (rule.left || "-") + " / 右 " + (rule.right || "-"))] : []),
            ...(rule.note ? [el("div", { class: "note" }, rule.note)] : []));
        }
        body.append(el("tr", { class: s.how },
          el("td", { class: "mono" }, s.unit), el("td", { class: "mono" }, s.how === "unseen" ? "—" : (s.model || "(無音)")),
          el("td", { class: "mono" }, s.how === "covered" ? "—" : (s.phones || "(無音)")), el("td", {}, s.kana),
          el("td", { class: "how" }, HOW_LABEL[s.how]), ruleCell));
      }
      sec.append(el("div", { class: "card" }, el("table", { class: "units" }, el("thead", {}, head), body)),
        el("p", { class: "note" }, "カナは単位の音素だけから作ったものです。前後の単位とつなげると、子音が次の母音と合わさったり、ッ・ー が付いたりして、読みが変わることがあります。"));
    }
    box.append(sec);
  }
}

$("text").addEventListener("input", () => {
  // The converted text shown is of the text before the edit until the new one comes, and
  // a conversion of the text before the edit that ends meanwhile is not shown.
  seq++;
  $("copy").disabled = true;
  clearTimeout(timer);
  timer = setTimeout(refresh, 150);
});
$("copy").addEventListener("click", copyConverted);
$("copy").disabled = true;
if (worker === null) showLoadError("ワーカーを起動できません（" + String(startError?.message ?? startError) + "）");
else refresh();
