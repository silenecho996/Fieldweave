const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const client = process.argv[2] || path.join(__dirname, "../src/client");

function sourceBetween(file, from, to) {
  const text = readFileSync(path.join(client, file), "utf8");
  const start = text.indexOf(from);
  const end = text.indexOf(to, start);
  assert.ok(start >= 0 && end > start, "Client functions must exist");
  return text.slice(start, end);
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

test("model fallback still shows curated concept and method explanations", () => {
  const runtime = vm.createContext({});
  vm.runInContext(sourceBetween("app-chat.js", "function localAlignmentOverview", "function matchingResults"), runtime);
  const method = { mode: "method", results: [{ method: "U-Net", definition: "输出像素级掩膜" }] };
  const concept = { mode: "concept", results: [{ source: "勾轮廓", target: "图像分割" }],
    alignment_detail: { heading: "轮廓对应图像分割" }, guidance: "补齐轮廓" };
  assert.match(runtime.localReplyOverview(method), /输出像素级掩膜/);
  assert.match(runtime.localReplyOverview(concept), /轮廓对应图像分割/);
  assert.equal(runtime.localReplyOverview({ ...concept, background_only: true }), "");
});

test("evidence count distinguishes linked papers from knowledge records", () => {
  const runtime = vm.createContext({});
  vm.runInContext(sourceBetween("app-chat.js", "function countLinkedPapers", "function evidenceDrawer"), runtime);
  const paper = (title, ...urls) => ({ title, urls: urls.map((url) => new URL(url)) });
  const items = [{entry_id: "MED-01"}, {entry_id: "MED-07"}, {entry_id: "MED-10"}];
  const refs = new Map([
    ["MED-01", {papers: [paper("U-Net", "https://doi.org/10.48550/arxiv.1505.04597")] }],
    ["MED-07", {papers: [paper("TransUNet（2021）", "https://doi.org/10.48550/arxiv.2102.04306"),
      paper("Free-text note")]}],
    ["MED-10", {papers: [paper("Alternate title", "https://arxiv.org/abs/1505.04597v2"),
      paper("TransUNet (2021)", "https://example.org/transunet"),
      paper("Deep Residual Learning", "https://doi.org/10.1109/cvpr.2016.90")] }],
  ]);
  assert.equal(runtime.countLinkedPapers(items, refs), 3);
});

function workspace() {
  const first = { question: "原来的问题", caseCode: "MED", response: { answer: "旧回答" } };
  const other = { question: "另一个聊天", caseCode: "MED", response: { answer: "独立回答" } };
  const chat = (id, turn) => ({ id, title: turn.question, case_code: "MED", project_id: null, turns: [turn] });
  const stored = new Map([["a", chat("a", first)], ["b", chat("b", other)]]);
  const generating = deferred();
  const asked = deferred();
  const transcript = {
    children: [],
    replaceChildren(...nodes) {
      for (const node of this.children) node.isConnected = false;
      this.children = nodes;
      for (const node of nodes) node.isConnected = true;
    },
    append(node) { this.children.push(node); node.isConnected = true; },
    get lastElementChild() { return this.children.at(-1); },
  };
  const question = { value: "", focus() {} };
  const notices = [];
  let sidebarRefreshes = 0;
  let nextRead;
  let nextSaveFails = false;
  const runtime = vm.createContext({
    API: "/api/workspace", active: structuredClone(stored.get("a")), ready: true, busy: false,
    loading: false, modelPending: false, modelConfigured: false,
    cases: [{ code: "MED", label: "医学影像" }], drafts: new Map(), pendingTurns: new Map(),
    expandedProjects: new Set(), projectFilter: null, editingIndex: null, conversations: [],
    byId: () => question, question, document: {}, submit: {}, transcript,
    viewport: { scrollHeight: 0, scrollTop: 0, clientHeight: 0, getBoundingClientRect: () => ({ bottom: 0 }) },
    AbortController, setTimeout, clearTimeout, crypto: { randomUUID: () => "generated-turn" },
    currentCase: () => ({ code: "MED" }), setBusy: (value) => { runtime.busy = value; },
    updateControls() {}, paintWorkspace() {}, saveTab() {}, closeNavigation() {}, scrollToTurn() {},
    renderSidebar() { sidebarRefreshes += 1; },
    note: (message) => { if (message) notices.push(message); }, announce() {}, greetingReply() {},
    matchMedia: () => ({ matches: true }),
    turnView(turn) {
      const view = { node: {}, reply: { getBoundingClientRect: () => ({ bottom: 0 }) } };
      runtime.renderReply(turn, 0, view);
      return view;
    },
    renderReply(turn, index, view) { view.node.text = turn.error || turn.response?.answer || "正在生成"; },
    async request(url, payload) {
      if (url === "/api/ask") {
        assert.equal(payload.chat_id, "a");
        asked.resolve();
        return generating.promise;
      }
      const [, id, action] = url.match(/\/chats\/([^/]+)(?:\/(.+))?$/);
      const target = stored.get(id);
      if (action === "truncate") {
        target.turns.length = payload.keep;
        if (!payload.keep) target.title = "新对话";
      }
      else if (payload) {
        if (nextSaveFails) {
          nextSaveFails = false;
          throw new Error("Save temporarily failed");
        }
        target.turns.push(structuredClone(payload.turn));
        if (target.title === "新对话") target.title = payload.turn.question;
      } else if (nextRead?.id === id) {
        const read = nextRead;
        nextRead = undefined;
        const stale = structuredClone(target);
        read.sent.resolve();
        await read.release.promise;
        return { chat: stale };
      }
      return { chat: structuredClone(target) };
    },
  });
  const shared = readFileSync(path.join(client, "app.js"), "utf8");
  for (const statement of shared.match(/^const \w+ = new Map\(\);$/gm) || []) {
    if (!/const (?:drafts|pendingTurns) /.test(statement)) vm.runInContext(statement, runtime);
  }
  vm.runInContext(sourceBetween("app-workspace.js", "function updatePane(", "const navigationPanel"), runtime);
  vm.runInContext(sourceBetween("app-chat.js", "async function rewindAndAsk(", "function cancelEditTurn("), runtime);
  vm.runInContext(sourceBetween("app-chat.js", "async function askQuestion(", 'form.addEventListener("submit"'), runtime);
  const start = () => runtime.regenerateTurn(0);
  const open = (id) => runtime.openConversation(id);
  const visible = () => transcript.children.map((node) => node.text);
  const finish = () => generating.resolve({ answer: "重新生成成功", results: [] });
  return { runtime, stored, asked, start, open, visible, finish, notices, sidebarRefreshes: () => sidebarRefreshes,
    failSave: () => { nextSaveFails = true; },
    delayRead: (id) => (nextRead = { id, sent: deferred(), release: deferred() }),
  };
}

test("returning before regeneration ends restores the question, title, and progress", async () => {
  const { runtime, asked, start, open, visible, finish, stored } = workspace();
  const operation = start();
  await asked.promise;
  let whilePending;
  try {
    assert.deepEqual(visible(), ["正在生成"]);
    await open("b");
    assert.deepEqual(visible(), ["独立回答"]);
    assert.equal(runtime.conversations.find(chat => chat.id === "a").title, "原来的问题");
    await open("a");
    whilePending = visible();
    assert.equal(runtime.active.title, "原来的问题");
  } finally {
    finish();
    await operation;
  }
  assert.deepEqual(whilePending, ["正在生成"]);
  assert.deepEqual(visible(), ["重新生成成功"]);
  assert.equal(stored.get("a").turns.length, 1);
});

test("an open request that started before save cannot replace the finished answer with stale history", async () => {
  const { asked, start, open, visible, finish, delayRead, stored, sidebarRefreshes } = workspace();
  const operation = start();
  await asked.promise;
  await open("b");
  const read = delayRead("a");
  const reopening = open("a");
  await read.sent.promise;
  finish();
  await operation;
  assert.deepEqual(visible(), ["独立回答"]);
  assert.equal(sidebarRefreshes(), 1);
  read.release.resolve();
  await reopening;
  assert.deepEqual(visible(), ["重新生成成功"]);
  assert.equal(stored.get("b").turns[0].response.answer, "独立回答");
});

test("a failed save is retried when the originating chat is opened", async () => {
  const { asked, start, open, visible, finish, failSave, stored } = workspace();
  const operation = start();
  await asked.promise;
  await open("b");
  failSave();
  finish();
  await operation;
  assert.equal(stored.get("a").turns.length, 0);
  assert.deepEqual(visible(), ["独立回答"]);
  await open("a");
  assert.deepEqual(visible(), ["重新生成成功"]);
  assert.equal(stored.get("a").turns.length, 1);
});

test("numeric entities render as text and blank or repeated proof excerpts are skipped", () => {
  const decode = vm.runInNewContext(
    sourceBetween("app-chat.js", "function decodeNumericEntities(", "function appendInline(")
      + "\ndecodeNumericEntities",
  );
  assert.equal(decode("&#x53EA;能报告像素数"), "只能报告像素数");
  assert.equal(decode("&#0; &#x110000;"), "&#0; &#x110000;");
  const proofs = vm.runInNewContext(
    sourceBetween("app-chat.js", "function distinctClaimProofs(", "function renderReply(")
      + "\ndistinctClaimProofs",
  );
  const rows = [
    { source: "MED-01", claim: "A", quote: "one note" },
    { source: "MED-01", claim: "B", quote: "one  note" },
    { source: "MED-01", claim: "", quote: "second note" },
    { source: "MED-02", claim: "C", quote: "another note" },
  ];
  assert.equal(proofs(rows, new Map([["MED-01", {}]])).length, 1);
});
