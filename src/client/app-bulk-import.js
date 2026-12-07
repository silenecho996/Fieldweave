// Bulk pipeline: raw articles/documents -> candidates -> human review.

const bulkImportDialog = byId("bulk-import-dialog");
const bulkImportCase = byId("bulk-import-case");
const bulkImportType = byId("bulk-import-type");
const bulkImportSelectAll = byId("bulk-import-select-all");
const bulkImportGenerate = byId("bulk-import-generate");
const bulkImportMessage = byId("bulk-import-message");
const bulkImportList = byId("bulk-import-list");
const bulkImportOpenCandidates = byId("bulk-import-open-candidates");
const bulkImportResults = element("section", "bulk-import-results");
bulkImportOpenCandidates.after(bulkImportResults);
let bulkImportItems = [];
let bulkImportBusy = false;
let bulkImportLoad = 0;
let bulkImportCandidates = new Map();

function fillBulkImportCases() {
  const current = bulkImportCase.value || lastLiteratureCase || active.case_code;
  if (bulkImportType.value === "document") {
    bulkImportCase.replaceChildren(...cases.map((item) => {
      const option = element("option", "", item.label);
      option.value = item.code;
      return option;
    }));
    bulkImportCase.value = cases.some((item) => item.code === current) ? current : cases[0]?.code;
    return;
  }
  fillLiteratureTopicSelect(bulkImportCase, current);
}

function bulkImportChecked() {
  return [...bulkImportList.querySelectorAll("input[type=checkbox]:checked")]
    .map((box) => box.dataset.id);
}

function updateBulkImportSelection(showCount = true) {
  const count = bulkImportChecked().length;
  const total = bulkImportItems.length;
  bulkImportGenerate.disabled = bulkImportBusy || count === 0;
  if (total && showCount) {
    bulkImportMessage.textContent = `已选择 ${count} / ${total} 条原始记录`
      + (count > 10 ? " · 本批处理前 10 条" : "");
  }
}

function renderBulkImportItems(checked = []) {
  if (!bulkImportItems.length) {
    const message = bulkImportType.value === "document"
      ? "这个案例还没有方法文档，请先在「方法文档」中采集"
      : "这个案例还没有文献，请先在「文献与数据」中采集";
    bulkImportMessage.textContent = message;
    bulkImportList.replaceChildren(element("p", "file-empty", message));
    bulkImportGenerate.disabled = true;
    bulkImportSelectAll.disabled = true;
    return;
  }
  bulkImportSelectAll.disabled = false;
  bulkImportList.replaceChildren(...bulkImportItems.map((item) => {
    const row = element("label", "bulk-import-row");
    const checkbox = element("input", "bulk-import-check");
    checkbox.type = "checkbox";
    checkbox.dataset.id = item.id;
    const main = element("span", "bulk-import-main");
    checkbox.checked = checked.includes(item.id);
    main.append(element("strong", "", item.title), element("small", "", item.meta));
    const candidates = bulkImportCandidates.get(item.id) || [];
    if (candidates.length) {
      main.append(element("small", "", `已有 ${candidates.length} 条候选 · `
        + candidates.map((candidate) => `${candidate.method}（${candidateStatusText(candidate)}）`).join("、")));
    }
    row.append(checkbox, main);
    return row;
  }));
  updateBulkImportSelection();
}

async function loadBulkImportItems() {
  const loading = ++bulkImportLoad;
  const caseCode = bulkImportCase.value;
  const type = bulkImportType.value;
  bulkImportResults.replaceChildren();
  bulkImportMessage.textContent = "正在读取原始数据…";
  bulkImportList.replaceChildren(element("p", "file-empty", "正在读取…"));
  bulkImportGenerate.disabled = true;
  bulkImportSelectAll.disabled = true;
  try {
    const path = type === "document"
      ? "/api/method-docs?case=" + encodeURIComponent(caseCode)
      : "/api/literature?case=" + encodeURIComponent(caseCode) + "&kind=article";
    const [data, review] = await Promise.all([request(path), request("/api/workspace/candidates")]);
    if (loading !== bulkImportLoad) return;
    bulkImportCandidates = new Map();
    for (const candidate of review.candidates) {
      if (candidate.case_code !== caseCode) continue;
      const matches = bulkImportCandidates.get(candidate.article_id) || [];
      matches.push(candidate);
      bulkImportCandidates.set(candidate.article_id, matches);
    }
    bulkImportItems = type === "document"
      ? (data.documents || []).map((item) => ({
        id: item.id, title: item.title,
        meta: item.source_label || item.source,
      }))
      : (data.articles || []).map((item) => ({
        id: item.id, title: item.title,
        meta: [item.provider, item.year].filter(Boolean).join(" · "),
      }));
    renderBulkImportItems();
  } catch (error) {
    if (loading !== bulkImportLoad) return;
    bulkImportItems = [];
    bulkImportMessage.textContent = error.message;
    bulkImportList.replaceChildren(element("p", "file-empty", error.message));
  }
}

function setBulkImportBusy(value) {
  bulkImportBusy = value;
  bulkImportCase.disabled = value;
  bulkImportType.disabled = value;
  bulkImportSelectAll.disabled = value;
  bulkImportGenerate.disabled = value;
  bulkImportGenerate.textContent = value ? "正在生成…" : "生成候选条目";
  for (const box of bulkImportList.querySelectorAll("input[type=checkbox]")) box.disabled = value;
  if (!value) updateBulkImportSelection(false);
}

async function generateBulkCandidates() {
  if (bulkImportBusy) return;
  if (!modelConfigured) {
    bulkImportMessage.textContent = "请先在 API 设置中配置模型，再生成候选条目";
    return;
  }
  const selected = bulkImportChecked();
  if (!selected.length) {
    bulkImportMessage.textContent = "请至少选择一条原始记录";
    return;
  }
  const ids = selected.slice(0, 10);
  const remaining = new Set(selected);
  bulkImportResults.replaceChildren(element("h3", "", "本批结果"));
  setBulkImportBusy(true);
  let created = 0;
  let skipped = 0;
  let failed = 0;
  try {
    for (const [index, id] of ids.entries()) {
      bulkImportMessage.textContent =
        `正在处理第 ${index + 1} 条原始记录 · 本批共 ${ids.length} 条`;
      const item = bulkImportItems.find((source) => source.id === id);
      const row = element("p", "file-meta");
      row.append(element("strong", "", item.title), document.createElement("br"));
      try {
        const result = await request(
          bulkImportType.value === "document"
            ? `/api/method-docs/${id}/candidates`
            : `/api/literature/${id}/candidates`,
          { case: bulkImportCase.value },
        );
        created += result.created.length;
        skipped += result.skipped.length;
        const names = result.created.map((candidate) => candidate.method);
        row.append(names.length ? `新增 ${names.length} 条 · ${names.join("、")}` : "本篇未新增候选");
        if (result.skipped.length) row.append(` · 跳过重复 · ${result.skipped.join("、")}`);
        bulkImportCandidates.set(id, [...result.created, ...(bulkImportCandidates.get(id) || [])]);
        remaining.delete(id);
      } catch (error) {
        failed += 1;
        row.append(`处理失败 · ${error.message}`);
        if (error.message.includes("配置模型")) {
          bulkImportResults.append(row);
          break;
        }
      }
      bulkImportResults.append(row);
    }
    renderBulkImportItems([...remaining]);
    bulkImportMessage.textContent =
      `生成完成：新增 ${created} 条，跳过重复 ${skipped} 条`
      + (failed ? `，失败 ${failed} 条` : "")
      + (remaining.size ? `。仍勾选 ${remaining.size} 条，可继续处理` : "");
    if (created) note("候选条目已生成，请在待核对条目中审核", "success");
  } finally {
    setBulkImportBusy(false);
  }
}

async function openBulkImport() {
  if (!ready || busy) return;
  if (!bulkImportDialog.open) bulkImportDialog.showModal();
  bulkImportOpenCandidates.disabled = false;
  if (bulkImportBusy) return;
  try {
    await loadLiteratureTopics();
  } catch (error) {
    bulkImportMessage.textContent = error.message;
    return;
  }
  if (!bulkImportDialog.open || bulkImportBusy) return;
  if (!bulkImportCase.value && literatureTopics.some((item) => item.code === lastLiteratureCase)) {
    bulkImportType.value = "article";
  }
  fillBulkImportCases();
  loadBulkImportItems();
}

byId("show-bulk-import").addEventListener("click", openBulkImport);
byId("bulk-import-close").addEventListener("click", () => bulkImportDialog.close());
bulkImportCase.addEventListener("change", loadBulkImportItems);
bulkImportType.addEventListener("change", () => {
  fillBulkImportCases();
  loadBulkImportItems();
});
bulkImportList.addEventListener("change", (event) => {
  if (event.target.matches("input[type=checkbox]")) updateBulkImportSelection();
});
bulkImportSelectAll.addEventListener("click", () => {
  const boxes = [...bulkImportList.querySelectorAll("input[type=checkbox]")];
  const target = !boxes.every((box) => box.checked);
  for (const box of boxes) box.checked = target;
  updateBulkImportSelection();
});
bulkImportGenerate.addEventListener("click", generateBulkCandidates);
bulkImportOpenCandidates.addEventListener("click", () => {
  bulkImportDialog.close();
  openCandidates(bulkImportCase.value);
});
