import { makeEditor, language } from "./editor.js";
import { $, $$, icon, esc, button as btn, basename, fileIcon, diffHTML, formatted } from "./ui.js";
import { t, fa, translate } from "./locale.js";

const token = $("meta[name=session]").content;
const dialog = $("#dialog"),
  inside = $("#inside"),
  space = $("#space");
const state = {
  tree: null,
  active: null,
  tabs: new Map(),
  closed: new Set(),
  side: "files",
  pin: new Set(),
  mode: "ask",
  model: "",
  models: [],
  history: [],
  run: null,
  proposal: null,
  testing: false,
  ctrl: null,
  menu: "",
  showProblems: false,
};
let timeout,
  lintTimer,
  queryId = 0;
const mobile = matchMedia("(max-width: 760px)");
const narrow = matchMedia("(max-width: 1030px)");
const editor = makeEditor($("#editor"), updated, () => execute(save));
const view = editor.current;
function toast(message) {
  const box = $("#toast");
  if (dialog.open) dialog.append(box);
  else document.body.append(box);
  box.textContent = message;
  box.hidden = false;
  clearTimeout(timeout);
  timeout = setTimeout(() => (box.hidden = true), 5000);
}
function modal(title, html, menu = "") {
  state.menu = menu;
  $("#title").textContent = title;
  inside.innerHTML = html;
  dialog.classList.toggle("wide", menu === "review" || menu === "diff");
  $("#toast").hidden = true;
  if (!dialog.open) dialog.showModal();
  inside.scrollTop = 0;
}
function close() {
  state.menu = "";
  dialog.close();
  inside.replaceChildren();
  $("#toast").hidden = true;
}
function execute(fn) {
  return Promise.resolve()
    .then(fn)
    .catch((e) => {
      if (e.name !== "AbortError") toast(e.message);
    });
}
async function request(path, data, method, signal) {
  let res;
  try {
    res = await fetch("/api/" + path, {
      method: method || (data ? "POST" : "GET"),
      signal,
      headers: { "X-Mamad-Session": token, "Content-Type": "application/json" },
      body: data ? JSON.stringify(data) : undefined,
      cache: "no-store",
    });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw Error(t("Cannot reach the workbench."));
  }
  if (!res.ok) {
    const info = await res.json().catch(() => ({}));
    throw Error(typeof info.detail === "string" ? info.detail : t("Check the input and try again."));
  }
  return res;
}
async function api(...args) {
  return (await request(...args)).json();
}
function hide() {
  space.classList.remove("left-open", "right-open");
}
function toggleRight() {
  if (narrow.matches) {
    space.classList.remove("left-open");
    space.classList.toggle("right-open");
  } else space.classList.toggle("right-off");
}
function showRight() {
  if (narrow.matches) {
    hide();
    space.classList.add("right-open");
  } else space.classList.remove("right-off");
}
async function reload() {
  const tree = await api("workspace");
  state.tree = tree;
  document.title = tree.name + " · Mamad Code";
  $("#project").textContent = tree.name;
  $("#branch").textContent = tree.git.branch || t("Local folder");
  $("[data-act=undo]").disabled = !tree.undo;
  if (tree.truncated) toast(t("Project exceeds limits. Open a smaller folder."));
  drawSide();
  if (state.active) drawTabs();
}
function side(which) {
  if (mobile.matches) {
    hide();
    space.classList.add("left-open");
  } else if (state.side === which) space.classList.toggle("left-off");
  else space.classList.remove("left-off");
  state.side = which;
  drawSide();
  if (which === "search") $("#search").focus();
}
function drawSide() {
  const pane = $("#side");
  $$("nav button").forEach((el) => el.classList.toggle("selected", el.dataset.act === state.side));
  $("#section").textContent = t({ files: "Explorer", search: "Search", git: "Source control" }[state.side]);
  $("#outline").hidden = state.side !== "files";
  if (state.side === "search") {
    pane.innerHTML =
      '<div class="padded"><input type="search" id="search" placeholder="' +
      t("Search project") +
      '"></div><div id="results"></div>';
    $("#search").oninput = (e) => execute(() => search(e.target.value, "#results"));
    return;
  }
  if (state.side === "git") {
    const { branch, url, changes } = state.tree.git;
    pane.innerHTML =
      '<div class="padded">' +
      (branch
        ? "<b>" +
          icon("branch") +
          " " +
          esc(branch) +
          "</b><p>" +
          t("Indexed changes vs HEAD") +
          "</p>" +
          (url
            ? '<a target="_blank" rel="noopener noreferrer" href="' +
              esc(url) +
              '">GitHub ' +
              icon("external") +
              "</a>"
            : "")
        : "<p>" + t("Open a Git repository root to inspect changes.") + "</p>") +
      "</div>" +
      changes
        .map((c) =>
          btn(
            "diff",
            fileIcon(c.path) + "<span>" + esc(c.path) + "</span><small>" + esc(c.state) + "</small>",
            c.path,
            "treefile",
          ),
        )
        .join("") +
      (branch && !changes.length ? '<p class="padded">' + t("No indexed changes") + "</p>" : "");
    return;
  }
  const root = { files: [], folders: new Map() };
  for (const { path } of state.tree.files) {
    const parts = path.split("/");
    parts.pop();
    let folder = root;
    for (const name of parts) {
      if (!folder.folders.has(name)) folder.folders.set(name, { files: [], folders: new Map() });
      folder = folder.folders.get(name);
    }
    folder.files.push(path);
  }
  const changes = new Map(state.tree.git.changes.map((c) => [c.path, c.state]));
  function tree(folder, dir, depth) {
    let html = "";
    for (const [name, child] of folder.folders) {
      const key = dir + name + "/",
        shut = state.closed.has(key);
      html += btn(
        "folder",
        icon(shut ? "next" : "down") + icon(shut ? "folder" : "opened") + "<span>" + esc(name) + "</span>",
        key,
        "folder",
      );
      if (!shut) html += '<div class="indent">' + tree(child, key, depth + 1) + "</div>";
    }
    for (const path of folder.files) {
      const changed = changes.get(path);
      html += btn(
        "open",
        fileIcon(path) +
          "<span>" +
          esc(basename(path)) +
          "</span>" +
          (changed ? "<small>" + esc(changed) + "</small>" : ""),
        path,
        "treefile " + (state.active === path ? "current" : ""),
        path,
      );
    }
    return html;
  }
  const scroll = pane.scrollTop;
  pane.innerHTML =
    btn(
      "folder",
      icon(state.closed.has("/") ? "next" : "down") + esc(state.tree.name),
      "/",
      "caption root",
    ) + (state.closed.has("/") ? "" : tree(root, "", 0));
  pane.scrollTop = scroll;
}
async function search(q, target) {
  const n = ++queryId;
  const list = q ? await api("search?q=" + encodeURIComponent(q)) : state.tree.files.slice(0, 40);
  if (n !== queryId || !$(target)) return;
  $(target).innerHTML =
    list
      .map((r) =>
        btn(
          "jump",
          fileIcon(r.path) +
            "<span>" +
            esc(r.path) +
            (r.line ? ":" + r.line : "") +
            (r.text ? "<small>" + esc(r.text) + "</small>" : "") +
            "</span>",
          JSON.stringify([r.path, r.line]),
          "result",
        ),
      )
      .join("") || '<p class="padded">' + t("No results") + "</p>";
}
async function quick() {
  modal(
    t("Go to file"),
    '<input id="quick-input" placeholder="' + t("Search project") + '"><div id="hits"></div>',
  );
  const input = $("#quick-input");
  input.focus();
  input.oninput = () => execute(() => search(input.value, "#hits"));
  input.onkeydown = (e) => {
    if (e.key === "Enter") $("#hits button")?.click();
  };
  await search("", "#hits");
}
function current() {
  return state.tabs.get(state.active);
}
function drawTabs() {
  $("#tabs").innerHTML = [...state.tabs]
    .map(
      ([path, data]) =>
        '<div class="tab ' +
        (path === state.active ? "active" : "") +
        '">' +
        btn("open", fileIcon(path) + "<span>" + esc(basename(path)) + "</span>", path, "", path) +
        btn("close-tab", data.dirty ? "●" : icon("x"), path, "ic", t("Close")) +
        "</div>",
    )
    .join("");
  if (state.active) $("#tabs .active")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  $("#path").innerHTML = state.active
    ? esc(state.tree.name) +
      " " +
      icon("next") +
      " " +
      state.active
        .split("/")
        .map(esc)
        .join(" " + icon("next") + " ")
    : "";
  $("#syntax").textContent = state.active ? language(state.active)[0] : "";
  $("[data-act=save]").disabled = !current()?.dirty;
}
function drawSymbols() {
  const { symbols = [], errors = [] } = current() || {};
  $("#symbols").innerHTML =
    symbols
      .map((s) =>
        btn(
          "line",
          '<span class="symbol ' +
            s.kind +
            '">' +
            (s.kind === "def" ? "ƒ" : "C") +
            "</span><span>" +
            esc(s.name) +
            "</span><small>" +
            s.line +
            "</small>",
          s.line,
          "treefile",
        ),
      )
      .join("") || '<p class="padded">' + t("No Python symbols") + "</p>";
  $("#errors").textContent = errors.length;
  $("#problem-count").textContent = errors.length;
  if (state.showProblems) drawOutput();
}
function cursor() {
  const pos = view.state.selection.main.head,
    line = view.state.doc.lineAt(pos);
  $("#cursor").textContent = "Ln " + line.number + ", Col " + (pos - line.from + 1);
}
function updated(update) {
  if (update.selectionSet || update.docChanged) cursor();
  if (!update.docChanged || !current()) return;
  const f = current();
  f.dirty = f.base === null || f.initial !== view.state.doc.toString();
  drawTabs();
  clearTimeout(lintTimer);
  lintTimer = setTimeout(
    () =>
      execute(async () => {
        const text = view.state.doc.toString();
        if (current() !== f) return;
        const data = await api("analyze", { path: f.path, text });
        if (current() !== f || view.state.doc.toString() !== text) return;
        Object.assign(f, data);
        editor.lint(f.errors);
        drawSymbols();
      }),
    320,
  );
}
async function openFile(path, line) {
  let f = state.tabs.get(path);
  if (!f) {
    const file = await api("file?path=" + encodeURIComponent(path));
    f = {
      ...file,
      base: file.hash,
      initial: file.text.replace(/\r\n?/g, "\n"),
      doc: editor.state(file),
      dirty: false,
    };
    state.tabs.set(path, f);
  }
  if (current()) current().doc = view.state;
  state.active = path;
  view.setState(f.doc);
  editor.lint(f.errors);
  $("#editor").classList.remove("blank");
  hide();
  drawTabs();
  drawSymbols();
  cursor();
  drawContext();
  if (state.side === "files") drawSide();
  if (line) editor.jump(Number(line));
}
async function closeTab(path, force = false) {
  const f = state.tabs.get(path);
  if (!force && f?.dirty && !confirm(t("Discard unsaved changes?"))) return;
  state.tabs.delete(path);
  if (state.active === path) {
    state.active = null;
    const last = [...state.tabs.keys()].pop();
    if (last) {
      await openFile(last);
      return;
    }
    $("#editor").classList.add("blank");
    drawContext();
    drawSymbols();
    drawSide();
  }
  drawTabs();
}
function create() {
  modal(
    t("New file"),
    '<form><input required maxlength="240" placeholder="src/example.py"><button class="primary">' +
      t("Create draft") +
      "</button></form>",
  );
  const input = $("#inside input");
  input.focus();
  $("#inside form").onsubmit = (e) => {
    e.preventDefault();
    execute(async () => {
      const path = input.value.trim();
      if (!path || state.tree.files.some((f) => f.path === path) || state.tabs.has(path))
        throw Error(t("That path is already in use."));
      const file = {
        path,
        text: "",
        base: null,
        initial: "",
        errors: [],
        symbols: [],
        related: [],
        dirty: true,
      };
      state.tabs.set(path, { ...file, doc: editor.state(file) });
      close();
      await openFile(path);
      view.focus();
    });
  };
}
async function save() {
  if (!current()?.dirty) return;
  const file = current();
  const draft = view.state.doc.toString();
  const proposal = await api("proposals", {
    path: file.path,
    text: draft,
    base: file.base,
  });
  if (file !== current() || draft !== view.state.doc.toString()) {
    await api("proposals/" + proposal.id, undefined, "DELETE");
    throw Error(t("The draft changed. Review it again."));
  }
  proposal.manual = true;
  proposal.draft = draft;
  review(proposal);
}
function drawOutput() {
  const box = $("#console");
  if (state.showProblems) {
    box.innerHTML =
      (current()?.errors || [])
        .map((e) => btn("line", esc(e.message) + " · " + e.line, e.line, "result"))
        .join("") || "<p>" + t("No syntax problems in the active file.") + "</p>";
  } else {
    box.innerHTML = state.testing
      ? '<p class="waiting">' + t("Running in Docker…") + "</p>"
      : state.run
        ? '<div class="row"><b class="' +
          (state.run.ok ? "pass" : "fail") +
          '">' +
          (state.run.ok ? t("Passed") : t("Failed")) +
          "</b><small>" +
          esc(state.run.elapsed) +
          "s · " +
          esc(state.run.image) +
          "</small>" +
          (!state.run.ok ? btn("fix", icon("sparkles") + t("Ask for a fix"), "", "chip") : "") +
          "</div><pre>" +
          esc(state.run.output) +
          "</pre>"
        : "<p>" + t("Run Python unittest in an isolated Docker container.") + "</p>";
  }
}
function bottom(type) {
  $("#bottom").hidden = false;
  state.showProblems = type === "problems";
  $$("#bottom .head [data-act]").forEach((b) => b.classList.toggle("active", b.dataset.act === type));
  drawOutput();
  hide();
}
async function runTests(preview = false) {
  if (state.testing) return;
  if (!preview && [...state.tabs.values()].some((f) => f.dirty))
    throw Error(t("Review your unsaved edits first."));
  const proposal = preview ? state.proposal : null;
  state.testing = true;
  $("#run").disabled = true;
  if (!preview) bottom("testpane");
  const results = $("#preview-output");
  if (results) {
    results.hidden = false;
    results.textContent = t("Running in Docker…");
  }
  try {
    const result = await api("tests", { proposal_id: proposal?.id || null });
    if (preview) {
      proposal.result = result;
      if (results) {
        results.className = result.ok ? "pass" : "fail";
        results.textContent = result.output;
      }
    } else state.run = result;
  } catch (e) {
    if (results) results.textContent = e.message;
    throw e;
  } finally {
    state.testing = false;
    $("#run").disabled = false;
    drawOutput();
    drawContext();
  }
}
function review(proposal) {
  state.proposal = proposal;
  const body = proposal.changes
    .map(
      (c) =>
        '<div class="change"><b>' +
        fileIcon(c.path) +
        esc(c.path) +
        "</b>" +
        c.errors.map((e) => '<p class="fail">' + esc(e.message) + "</p>").join("") +
        diffHTML(c.diff) +
        "</div>",
    )
    .join("");
  const overview =
    !proposal.manual && proposal.summary ? '<p dir="auto">' + esc(proposal.summary) + "</p>" : "";
  modal(
    t("Review changes") + " (" + proposal.changes.length + ")",
    overview +
      body +
      '<pre id="preview-output" aria-live="polite" hidden></pre><div class="bar">' +
      btn("discard", t("Discard")) +
      btn("patch", icon("download"), "", "ic", "Patch") +
      '<div class="spacer"></div>' +
      btn("preview", icon("play") + t("Test preview"), "", "chip") +
      btn("apply", icon("check") + t("Apply changes"), "", "primary") +
      "</div>",
    "review",
  );
  if (proposal.result) {
    $("#preview-output").hidden = false;
    $("#preview-output").className = proposal.result.ok ? "pass" : "fail";
    $("#preview-output").textContent = proposal.result.output;
  }
}
function download() {
  const data = state.proposal.changes
    .map(
      (c) =>
        "diff --git a/" + c.path + " b/" + c.path + "\n" + (c.new ? "new file mode 100644\n" : "") + c.diff,
    )
    .join("");
  const url = URL.createObjectURL(new Blob([data], { type: "text/plain" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "mamad-code.patch";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
async function syncFiles(paths) {
  const active = state.active;
  const order = [...state.tabs.keys()];
  for (const path of paths) state.tabs.delete(path);
  if (!current()) state.active = null;
  await reload();
  const available = state.tree.files.map((f) => f.path);
  for (const p of paths.filter((p) => order.includes(p) && available.includes(p))) await openFile(p);
  const next =
    active && (available.includes(active) || state.tabs.has(active))
      ? active
      : paths.find((p) => available.includes(p)) || [...state.tabs.keys()].pop() || available[0];
  if (next) await openFile(next);
  else {
    state.active = null;
    $("#editor").classList.add("blank");
    drawTabs();
    drawContext();
    drawSymbols();
  }
  state.run = null;
  drawOutput();
}
async function apply() {
  const proposal = state.proposal;
  if (state.testing) throw Error(t("Wait for tests to finish."));
  const dirty = proposal.changes.some(
    (c) =>
      state.tabs.get(c.path)?.dirty &&
      (!proposal.manual || c.path !== state.active || view.state.doc.toString() !== proposal.draft),
  );
  if (dirty) throw Error(t("Review your unsaved edits first."));
  if (
    ((proposal.result && !proposal.result.ok) || proposal.changes.some((c) => c.errors.length)) &&
    !confirm(t("Checks failed. Apply anyway?"))
  )
    return;
  const result = await api("proposals/" + proposal.id + "/apply", {});
  close();
  state.proposal = null;
  state.pending?.delete(proposal.id);
  await syncFiles(result.paths);
  toast(t("Changes applied. Undo is available."));
}
async function undo() {
  if (!state.tree.undo || !confirm(t("Undo the last applied change?"))) return;
  if ([...state.tabs.values()].some((f) => f.dirty)) throw Error(t("Review your unsaved edits first."));
  const result = await api("undo/" + state.tree.undo, {});
  await syncFiles(result.paths);
  toast(t("Change reverted."));
}

state.pending = new Map();
state.attach = true;
function context() {
  const selected = new Set(state.pin);
  if (selected.size < 8 && state.attach && current()?.base) selected.add(state.active);
  return [...selected];
}
function drawContext() {
  const selected = context();
  const title = $("#context-title");
  title.textContent =
    selected.length === 1
      ? basename(selected[0])
      : selected.length
        ? selected.length + " " + t("files selected")
        : t("Choose a file");
  title.title = selected.join("\n");
  const hint = $("#context-hint");
  hint.textContent = t(
    !selected.length
      ? "Use the paperclip to attach a file."
      : state.run && !state.run.ok
        ? "Tests failed. Fix includes the latest test output."
        : state.run?.ok
          ? "Tests passed on the saved files."
          : "Only attached files go to the model. Review edits before saving.",
  );
  hint.classList.toggle("failed", !!selected.length && !!state.run && !state.run.ok);
  $("#context").innerHTML =
    btn("attach", icon("clip"), "", "ic", t("Attach files")) +
    selected
      .map((p) =>
        btn("remove", fileIcon(p) + "<span>" + esc(basename(p)) + "</span>" + icon("x"), p, "tag", p),
      )
      .join("") +
    (state.mode === "fix" && state.run
      ? '<span class="tag">' + icon("test") + t("Test output") + "</span>"
      : "");
}
function attach() {
  const related = current()?.related || [];
  const files = state.tree.files
    .slice()
    .sort((a, b) => Number(related.includes(b.path)) - Number(related.includes(a.path)));
  modal(
    t("Attach files"),
    "<p>" +
      t("Only selected files are sent to the local model.") +
      '</p><input id="filter" placeholder="' +
      t("Search project") +
      '"><div id="choices"></div>',
  );
  const draw = () => {
    $("#choices").innerHTML = files
      .filter((f) => f.path.toLowerCase().includes($("#filter").value.toLowerCase()))
      .slice(0, 100)
      .map((f) =>
        btn(
          "pin",
          fileIcon(f.path) +
            "<span>" +
            esc(f.path) +
            "</span>" +
            (related.includes(f.path) ? "<small>" + t("Related") + "</small>" : "") +
            (context().includes(f.path) ? icon("check") : ""),
          f.path,
          "result",
        ),
      )
      .join("");
  };
  draw();
  $("#filter").oninput = draw;
  $("#filter").focus();
}
function pin(p, remove = false) {
  if (remove || context().includes(p)) {
    state.pin.delete(p);
    if (p === state.active) state.attach = false;
  } else {
    if (context().length >= 8) throw Error(t("Select up to eight files."));
    if (p === state.active) state.attach = true;
    else state.pin.add(p);
  }
  drawContext();
  if (dialog.open) $("#filter")?.oninput();
}
function mode(m) {
  state.mode = m;
  $$("#modes button").forEach((el) => {
    el.classList.toggle("active", el.dataset.id === m);
    el.setAttribute("aria-pressed", el.dataset.id === m);
  });
  $("#question").placeholder = t(
    { ask: "Ask about your code…", edit: "Describe a change…", fix: "Describe the bug…" }[m],
  );
  drawContext();
}
function starter(m) {
  return t(
    {
      ask: "Explain this file and point out any risky edge cases.",
      edit: "Write focused unit tests for the active file in a new test file.",
      fix: "Find the cause of the test failure and propose the smallest fix. Keep the tests unchanged.",
    }[m],
  );
}
function example(m) {
  if (!context().length) return attach();
  mode(m);
  showRight();
  const prompt = starter(m);
  const input = $("#question");
  if (!input.value.trim() || ["ask", "edit", "fix"].some((k) => input.value === starter(k)))
    input.value = prompt;
  input.focus();
}
function select(model) {
  state.model = model;
  $("#model-name").textContent = model || t("Connect a model");
  $(".dot").classList.toggle("online", !!model);
  if (model) localStorage.setItem("mc-model", model);
}
async function refreshModels() {
  const config = await api("models");
  state.config = config;
  state.models = config.models;
  select(
    config.models.includes(localStorage.getItem("mc-model"))
      ? localStorage.getItem("mc-model")
      : config.models[0] || "",
  );
}
async function models() {
  await refreshModels();
  const config = state.config;
  modal(
    t("Local models"),
    '<div class="row"><b>' +
      esc(config.provider) +
      '</b><div class="spacer"></div>' +
      btn("models", icon("refresh") + t("Refresh"), "", "chip") +
      "</div>" +
      (config.error ? '<p class="fail">' + esc(config.error) + "</p>" : "") +
      config.models
        .map((m) =>
          btn(
            "select",
            icon("box") + "<span>" + esc(m) + "</span>" + (m === state.model ? icon("check") : ""),
            m,
            "result",
          ),
        )
        .join("") +
      "<p>" +
      t("Start a local provider, then refresh. For Ollama, download a coding model first.") +
      "</p><pre>ollama pull qwen2.5-coder:1.5b</pre><p>" +
      t("Choose your provider at launch.") +
      "</p><pre>mamad-code . --provider llama.cpp\nmamad-code . --provider mamad-ai</pre>",
  );
}
function msg(you, text) {
  const node = document.createElement("article");
  node.className = you ? "you" : "ai";
  node.innerHTML =
    "<b>" + (you ? t("You") : icon("sparkles") + " Mamad Code") + '</b><div dir="auto"></div>';
  node.lastChild.textContent = text;
  $("#thread").append(node);
  $(".welcome").hidden = true;
  scroll();
  return node;
}
function scroll() {
  $("#conversation").scrollTop = $("#conversation").scrollHeight;
}
function sending(value) {
  $("#send").innerHTML = icon(value ? "stop" : "up");
  $("#send").title = t(value ? "Stop" : "Send");
  $("#send").setAttribute("aria-label", $("#send").title);
  $("#question").readOnly = value;
}
async function send() {
  if (state.ctrl) {
    state.ctrl.abort();
    return;
  }
  const input = $("#question");
  const prompt = input.value.trim();
  if (!prompt) {
    input.focus();
    return;
  }
  if (!state.model) {
    await models();
    return;
  }
  const files = context();
  if (files.some((p) => state.tabs.get(p)?.dirty)) throw Error(t("Review your unsaved edits first."));
  const task = {
    mode: state.mode,
    model: state.model,
    prompt,
    files,
    history: state.history.slice(-4),
    output: state.mode === "fix" && state.run ? state.run.output.slice(-3500) : "",
  };
  task.versions = Object.fromEntries(
    files.filter((p) => state.tabs.has(p)).map((p) => [p, state.tabs.get(p).base]),
  );
  state.ctrl = new AbortController();
  sending(true);
  const sent = msg(true, prompt);
  sent.innerHTML +=
    "<small>" + esc(task.mode + " · " + (files.map(basename).join(", ") || t("No files"))) + "</small>";
  const answer = msg(false, t("Thinking…")),
    out = answer.lastChild;
  out.className = "waiting";
  input.value = "";
  let text = "",
    done = false;
  try {
    const res = await request("assistant", task, "POST", state.ctrl.signal);
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += chunk.value;
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        const e = JSON.parse(line);
        if (e.error) throw Error(e.error);
        if (e.text) {
          text += e.text;
          out.className = "";
          out.textContent = text;
        }
        if (e.progress) out.textContent = t("Preparing edits…") + " " + e.progress;
        if (e.proposal) {
          const p = e.proposal;
          text = p.changes
            .map((c) => {
              const lines = c.diff.split("\n").slice(2);
              return (
                c.path +
                "   +" +
                lines.filter((l) => l.startsWith("+")).length +
                "  −" +
                lines.filter((l) => l.startsWith("-")).length
              );
            })
            .join("\n");
          out.textContent = text;
          const note = document.createElement("details");
          const label = document.createElement("summary");
          label.textContent = fa ? "توضیح مدل" : "Model note";
          note.append(label, document.createTextNode(p.summary));
          answer.append(note);
          state.pending.set(p.id, p);
          answer.insertAdjacentHTML(
            "beforeend",
            btn(
              "review",
              icon("diff") + t("Review changes") + " (" + p.changes.length + ")" + icon("right"),
              p.id,
              "chip reviewbtn",
            ),
          );
        }
        if (e.done) done = true;
        scroll();
      }
    }
    if (!done) throw Error(t("Response interrupted."));
    out.className = "";
    if (task.mode === "ask") out.innerHTML = formatted(text);
    state.history.push(
      { role: "user", content: prompt.slice(0, 2500) },
      { role: "assistant", content: text.slice(0, 2500) },
    );
    state.history = state.history.slice(-4);
  } catch (e) {
    out.className = "fail";
    out.textContent = e.name === "AbortError" ? t("Stopped") : e.message;
    input.value = prompt;
  } finally {
    state.ctrl = null;
    sending(false);
    scroll();
  }
}
function reset() {
  if (state.ctrl) return;
  if ($("#question").value.trim() && !confirm(t("Discard unsaved changes?"))) return;
  state.history = [];
  $("#thread").replaceChildren();
  $(".welcome").hidden = false;
  state.pin.clear();
  state.attach = true;
  mode("ask");
  $("#question").value = "";
}
function settings() {
  modal(
    t("Settings"),
    "<label>" +
      t("Language") +
      '<select id="language"><option value="en">English</option><option value="fa">فارسی</option></select></label><label>' +
      t("Editor font size") +
      '<input id="fontsize" min="11" max="19" type="range"></label><p>' +
      t("Only selected files are sent to the local model.") +
      "</p>" +
      btn("models", icon("box") + t("Local models"), "", "chip"),
  );
  $("#language").value = fa ? "fa" : "en";
  $("#language").onchange = lang;
  const size = $("#fontsize");
  size.value = localStorage.getItem("mc-size") || 14;
  size.oninput = () => {
    localStorage.setItem("mc-size", size.value);
    fontSize();
  };
}
function fontSize() {
  document.documentElement.style.setProperty(
    "--size",
    Math.max(11, Math.min(19, Number(localStorage.getItem("mc-size") || 14))) + "px",
  );
  view.requestMeasure();
}
function lang() {
  if ([...state.tabs.values()].some((f) => f.dirty) || state.ctrl || $("#thread").children.length) {
    if (!confirm(t("Reload and discard unsaved drafts and chat?"))) return;
  }
  localStorage.setItem("mc-language", fa ? "en" : "fa");
  location.reload();
}
function help() {
  modal(
    "Mamad Code · " + state.tree.version,
    "<p>" +
      t("Use Ask for explanations, Edit for code changes and Fix to include the most recent test output.") +
      "</p><p>" +
      t("Review the patch before applying it. Unsaved drafts and chat live only in this tab.") +
      "</p><pre>Ctrl K     " +
      t("Go to file") +
      "\nCtrl S     " +
      t("Review changes") +
      "\nCtrl F     " +
      t("Find in file") +
      "\nShift ↵    " +
      t("New line") +
      "</pre><p>" +
      t("Tests use Docker with networking disabled. Prepare the image once.") +
      '</p><pre>docker pull python:3.12-slim</pre><a target="_blank" rel="noopener noreferrer" href="https://github.com/mrmohammad-dev/mamad-code">GitHub ' +
      icon("external") +
      "</a>",
  );
}
async function refresh() {
  if ([...state.tabs.values()].some((f) => f.dirty) && !confirm(t("Discard unsaved changes?"))) return;
  await syncFiles([...state.tabs.keys()]);
  toast(t("Refreshed"));
}
const actions = {
  quick,
  files: () => side("files"),
  git: () => side("git"),
  search: () => side("search"),
  reload: refresh,
  settings,
  help,
  lang,
  undo,
  create,
  save,
  open: (p) => openFile(p),
  "close-tab": (p) => closeTab(p),
  folder: (p) => {
    if (state.closed.has(p)) state.closed.delete(p);
    else state.closed.add(p);
    drawSide();
  },
  jump: (s) => {
    const [p, n] = JSON.parse(s);
    close();
    return openFile(p, n);
  },
  line: (n) => {
    hide();
    editor.jump(Number(n));
  },
  diff: async (p) => {
    const data = await api("diff?path=" + encodeURIComponent(p));
    modal(
      p,
      diffHTML(data.diff || t("No indexed changes")) +
        btn("jump", t("Open file"), JSON.stringify([p, 1]), "chip"),
      "diff",
    );
  },
  outline: () => {
    $("#symbols").hidden = !$("#symbols").hidden;
  },
  testpane: () => bottom("testpane"),
  problems: () => bottom("problems"),
  bottom: () => ($("#bottom").hidden = true),
  run: () => runTests(),
  preview: () => runTests(true),
  apply,
  patch: download,
  discard: async () => {
    const p = state.proposal;
    await api("proposals/" + p.id, null, "DELETE");
    state.pending.delete(p.id);
    state.proposal = null;
    close();
  },
  review: (id) => {
    const p = state.pending.get(id);
    if (!p) throw Error(t("This review is closed."));
    review(p);
  },
  hide,
  close,
  right: toggleRight,
  send,
  mode,
  example,
  fix: () => example("fix"),
  attach,
  pin: (p) => pin(p),
  remove: (p) => pin(p, true),
  reset,
  models,
  select: (m) => {
    select(m);
    close();
  },
  copy: async (_, el) => {
    await navigator.clipboard.writeText(el.parentNode.querySelector("pre").textContent);
    el.innerHTML = icon("check");
  },
};
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-act]");
  if (!el) return;
  const fn = actions[el.dataset.act];
  if (fn) execute(() => fn(el.dataset.id, el));
});
dialog.addEventListener("cancel", (e) => {
  e.preventDefault();
  close();
});
document.addEventListener("keydown", (e) => {
  if (dialog.open) return;
  if (e.key === "Escape") hide();
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    execute(quick);
  }
  if (!e.defaultPrevented && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    execute(save);
  }
});
$("#question").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (!state.ctrl) execute(send);
  }
};
window.addEventListener("beforeunload", (e) => {
  if ([...state.tabs.values()].some((f) => f.dirty)) {
    e.preventDefault();
    e.returnValue = "";
  }
});
$$("[data-icon]").forEach((el) => {
  el.innerHTML = icon(el.dataset.icon);
  if (el.title) el.setAttribute("aria-label", t(el.title));
});
translate();
fontSize();
mode("ask");
narrow.onchange = hide;
execute(async () => {
  await reload();
  const paths = state.tree.files.map((f) => f.path);
  const first =
    paths.find((p) => p === "parcel/shipping.py") ||
    paths.find((p) => /^(src\/)?(main|app|index)\.\w+$/.test(p)) ||
    paths.find((p) => p.endsWith(".py") && !p.endsWith("__init__.py")) ||
    paths[0];
  if (first) {
    await openFile(first);
    if (first === "parcel/shipping.py" && paths.includes("tests/test_shipping.py")) {
      await openFile("tests/test_shipping.py");
      await openFile(first);
    }
  } else {
    $("#editor").classList.add("blank");
    drawContext();
  }
  await refreshModels();
});
