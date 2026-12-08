// Literature: collection, listing and detail views.

const literatureDialog = byId("literature-dialog");
const literatureCase = byId("literature-case");
const literatureKinds = byId("literature-kinds");
const literatureMessage = byId("literature-message");
const literatureQuery = byId("literature-query");
const literatureFilter = byId("literature-filter");
const literatureResultsStatus = byId("literature-results-status");
const literatureCollect = byId("collect-literature");
const literatureList = byId("literature-list");
const literatureDetail = byId("literature-detail");
const literatureExport = byId("literature-export");
const literatureExpand = byId("expand-literature");
const literatureGenerate = byId("generate-candidates");
const literatureTopicForm = byId("literature-topic-form");
const literatureNewTopic = byId("literature-new-topic");
const literatureEditTopic = byId("literature-edit-topic");
const literatureTopicName = byId("literature-topic-name");
const literatureTopicQuery = byId("literature-topic-query");
const literatureTopicSave = byId("literature-topic-save");
const candidateDialog = byId("candidate-dialog");
const candidateForm = byId("candidate-form");
const candidatesDialog = byId("candidates-dialog");
const candidatesList = byId("candidates-list");
const candidatesHint = byId("candidates-hint");
const candidateTopicFilter = byId("candidate-topic-filter");
let pendingCandidateIds = [];
let candidateItems = [];
let builtinResearchTopics = [];
let literatureTopics = [];
let literatureTopicsRequest = 0;
let literatureTopicsRevision = 0;
let editingLiteratureTopic = null;
let savingLiteratureTopic = false;
let literatureOpenRevision = 0;
let lastLiteratureCase = "";
let literatureRevision = 0;
let literatureSelection = "";
let literatureFocusedId = "";
let literatureDetailRevision = 0;
let collectingLiterature = false;
let candidateArticle = null;
let literatureTotal = 0;
let literatureLoadingMore = false;
let literatureFilterTimer;
let appliedLiteratureFilter = "";
const LITERATURE_PAGE_SIZE = 30;

async function loadLiteratureTopics() {
  const revision = ++literatureTopicsRequest;
  const data = await request("/api/literature/topics");
  if (revision < literatureTopicsRevision) return;
  literatureTopicsRevision = revision;
  builtinResearchTopics = data.built_in || [];
  literatureTopics = data.topics || [];
}

function researchTopics() {
  return [...(builtinResearchTopics.length ? builtinResearchTopics : cases), ...literatureTopics];
}

function fillLiteratureTopicSelect(select, current, { all = "", disabledCode } = {}) {
  const option = (item) => {
    const isCurrent = item.code === disabledCode;
    const node = element("option", "", isCurrent ? `${item.label}（当前主题）` : item.label);
    node.value = item.code;
    node.disabled = isCurrent;
    return node;
  };
  const options = all ? [option({ code: "", label: all })] : [];
  options.push(...(builtinResearchTopics.length ? builtinResearchTopics : cases).map(option));
  if (literatureTopics.length) {
    const group = element("optgroup", "");
    group.label = "自定义主题";
    group.append(...literatureTopics.map(option));
    options.push(group);
  }
  select.replaceChildren(...options);
  select.value = current;
  if (select.selectedIndex === -1 && options.length) select.selectedIndex = 0;
}

function updateLiteratureTopicControls() {
  const locked = collectingLiterature || savingLiteratureTopic;
  literatureNewTopic.disabled = locked;
  literatureEditTopic.disabled = locked;
  literatureEditTopic.hidden = !literatureTopics.some((item) => item.code === literatureCase.value);
}

function showLiteratureTopicForm(topic = null, visible = true) {
  editingLiteratureTopic = visible ? topic : null;
  literatureTopicForm.hidden = !visible;
  literatureNewTopic.setAttribute("aria-expanded", String(visible && !topic));
  literatureEditTopic.setAttribute("aria-expanded", String(visible && Boolean(topic)));
  if (visible) {
    literatureTopicName.value = topic?.label || "";
    literatureTopicQuery.value = topic?.query || "";
    literatureTopicSave.textContent = topic ? "保存主题" : "创建主题";
    literatureTopicName.focus();
  }
}

function literatureTopicDestination(article) {
  const current = literatureCase.value;
  if (!researchTopics().some((item) => item.code !== current)) return null;
  const form = element("form", "literature-topic-file");
  const select = element("select", "");
  select.setAttribute("aria-label", "保存到哪个主题");
  fillLiteratureTopicSelect(select, "", { all: "选择主题", disabledCode: current });
  const save = element("button", "file-action", "保存到主题");
  save.type = "submit";
  save.disabled = true;
  const status = element("span", "file-meta");
  status.setAttribute("role", "status");
  select.addEventListener("change", () => { save.disabled = !select.value; status.textContent = ""; });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (save.disabled || !select.value) return;
    const code = select.value;
    const label = select.selectedOptions[0].textContent;
    select.disabled = save.disabled = true;
    try {
      const result = await request("/api/literature/topics/save-record", { code, article_id: article.id });
      status.textContent = result.added ? `已保存到「${label}」` : `「${label}」已有这条资料`;
    } catch (error) {
      status.textContent = error.message;
    } finally {
      select.disabled = save.disabled = false;
    }
  });
  form.append(select, save, status);
  return form;
}

const citationControls = new WeakMap();
const pendingCitationLookups = new Set();
let citationLookupScheduled = false;

function checkCitationControls(root) {
  const areas = root.matches?.(".citation-save") ? [root] : root.querySelectorAll(".citation-save");
  for (const area of areas) {
    const control = citationControls.get(area);
    if (!control) continue;
    control.revision += 1;
    pendingCitationLookups.add(area);
  }
  if (citationLookupScheduled || !pendingCitationLookups.size) return;
  citationLookupScheduled = true;
  queueMicrotask(() => {
    const connected = [...pendingCitationLookups].filter((area) => area.isConnected);
    pendingCitationLookups.clear();
    citationLookupScheduled = false;
    for (let start = 0; start < connected.length; start += 60) {
      const batch = connected.slice(start, start + 60).map((area) => {
        const control = citationControls.get(area);
        return { area, control, revision: control.revision };
      });
      const apply = (matches) => batch.forEach(({ area, control, revision }, index) => {
        if (area.isConnected && control.revision === revision) control.render(matches?.[index]);
      });
      request("/api/literature/citation-status", { citations: batch.map(({ control }) => control.citation) })
        .then(({ matches }) => apply(matches), () => apply());
    }
  });
}

function citationSaveControl(citation, caseCode) {
  const area = element("div", "literature-topic-file citation-save");
  const status = element("span", "file-meta");
  status.setAttribute("role", "status");
  let editing = false;
  let saved;
  function render(match, focus = false) {
    if (editing || (match === undefined && saved)) return;
    if (saved?.article_id === match?.article_id && saved?.case_code === match?.case_code && area.childElementCount > 1) return;
    const wasFocused = area.contains(document.activeElement);
    saved = match;
    const action = saved ? button("file-action", "查看已保存文献",
      () => openLiterature(saved.case_code, saved.article_id)) : reveal;
    area.replaceChildren(action, status);
    if (focus || wasFocused) action.focus();
  }
  const reveal = button("file-action", "保存到文献库", async () => {
    if (reveal.disabled) return;
    editing = true;
    reveal.disabled = true;
    try {
      await loadLiteratureTopics();
      const select = element("select", "");
      select.setAttribute("aria-label", "归档到研究主题");
      fillLiteratureTopicSelect(select, caseCode || lastLiteratureCase);
      const form = element("form", "literature-topic-file");
      const save = element("button", "file-action", "保存到此主题");
      save.type = "submit";
      const cancel = button("file-action", "取消", () => {
        editing = false;
        area.replaceChildren(reveal, status);
        reveal.focus();
        checkCitationControls(area);
      });
      form.append(select, save, cancel);
      area.replaceChildren(form, status);
      status.textContent = "";
      select.focus();
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (!select.value || save.disabled) return;
        const code = select.value;
        const label = select.selectedOptions[0].textContent;
        save.disabled = select.disabled = cancel.disabled = true;
        status.textContent = "正在保存…";
        try {
          const result = await request("/api/literature/save-citation", { case: code, citation });
          status.textContent = result.added ? `已保存到「${label}」` : `「${label}」已有这篇文献`;
          citationControls.get(area).citation.case = code;
          editing = false;
          render({ article_id: result.article_id, case_code: code }, true);
          checkCitationControls(document);
        } catch (error) {
          status.textContent = error.message;
          save.disabled = select.disabled = cancel.disabled = false;
        }
      });
    } catch (error) {
      editing = false;
      status.textContent = error.message;
    } finally {
      reveal.disabled = false;
    }
  });
  area.append(status);
  citationControls.set(area, { citation: { url: citation.url, doi: citation.doi, article_id: citation.article_id,
    case: caseCode }, render, revision: 0 });
  checkCitationControls(area);
  return area;
}

function articleLink(url, label) {
  if (typeof url !== "string" || !url.startsWith("https://")) return null;
  const link = element("a", "file-action", label);
  link.href = url;
  link.target = "_blank";
  link.rel = "noreferrer noopener";
  return link;
}

function literatureDoiUrl(article) {
  return article.doi ? "https://doi.org/" + article.doi.split("/").map(encodeURIComponent).join("/") : "";
}

function literatureCitation(article) {
  const { volume, issue, pages } = article.citation || {};
  const venue = article.journal || article.venue || (article.provider === "Zenodo" ? "Zenodo" : "");
  const issueLabel = (volume || "") + (issue ? `(${issue})` : "");
  const publication = [venue, issueLabel, pages].filter(Boolean).join(", ");
  const citation = [article.authors, article.year && `(${article.year})`, article.title, publication]
    .filter(Boolean).map((part) => /[.!?。！？]$/.test(part) ? part : part + ".").join(" ");
  return [citation, literatureDoiUrl(article) || article.url].filter(Boolean).join(" ");
}

function literatureRIS(article) {
  const { authors = [], volume, issue, pages } = article.citation || {};
  const dataset = article.provider === "Zenodo";
  const preprint = article.provider === "arXiv";
  const [startPage, endPage] = (pages || "").split(/\s*[-–—]\s*/, 2);
  const fields = [
    ["TY", dataset ? "DATA" : (preprint ? "UNPD" : "JOUR")],
    ["TI", article.title],
    ...authors.map((author) => ["AU", author]),
    ["PY", article.year], ["T2", preprint ? "" : article.journal || article.venue],
    ["DB", dataset ? "Zenodo" : (preprint ? "arXiv" : "")],
    ["VL", volume], ["IS", issue], ["SP", startPage], ["EP", endPage],
    ["DO", article.doi], ["UR", article.url || literatureDoiUrl(article)],
  ];
  return fields.filter(([, value]) => value).map(([tag, value]) =>
    `${tag}  - ${String(value).replace(/[\r\n\u2028\u2029]+/g, " ").trim()}\r\n`).join("") + "ER  - \r\n";
}

function downloadLiteratureRIS(article) {
  const blob = new Blob([literatureRIS(article)], { type: "application/x-research-info-systems;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = element("a");
  link.href = url;
  link.download = `fieldweave-${article.id.slice(0, 12)}.ris`;
  link.hidden = true;
  literatureDetail.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function articleDetails(article) {
  const title = element("h3", "", article.title);
  title.tabIndex = -1;
  const meta = element("p", "file-meta", [
    article.journal || article.venue, article.year, article.provider,
    article.citation_count ? "引用 " + article.citation_count : "",
    article.open_access ? "开放获取" : "",
  ].filter(Boolean).join(" · "));
  const topics = article.topics?.length
    ? element("p", "file-meta", "主题：" + article.topics.join(" · "))
    : null;
  const links = element("div", "literature-detail-actions");
  for (const link of [
    articleLink(article.url, "查看来源"),
    articleLink(literatureDoiUrl(article), "DOI"),
  ]) {
    if (link) links.append(link);
  }
  const citationStatus = element("span", "literature-citation-status");
  citationStatus.setAttribute("role", "status");
  const copy = button("file-action", "复制引用", async () => {
    if (copy.hasAttribute("aria-disabled")) return;
    copy.setAttribute("aria-disabled", "true");
    citationStatus.textContent = "正在复制…";
    try {
      await copyToClipboard(literatureCitation(article), literatureDetail);
      citationStatus.textContent = "已复制引用";
    } catch {
      citationStatus.textContent = "复制失败，可下载 RIS";
    } finally {
      copy.removeAttribute("aria-disabled");
      if (document.activeElement === document.body && copy.isConnected) copy.focus();
    }
  });
  const download = button("file-action", "下载 RIS", () => {
    downloadLiteratureRIS(article);
    citationStatus.textContent = "已开始下载 RIS";
  });
  download.title = "导入 Zotero 等文献管理工具";
  links.append(copy, download, citationStatus);
  const summary = element("section", "literature-abstract");
  const dataset = article.provider === "Zenodo";
  summary.append(element("h4", "", dataset ? "数据说明" : "摘要"),
    element("p", "", article.abstract || "来源未提供说明"));
  literatureDetail.replaceChildren(title, meta);
  if (topics) literatureDetail.append(topics);
  if (article.authors) literatureDetail.append(element("p", "file-meta", article.authors));
  literatureDetail.append(links, summary);
  const topicDestination = literatureTopicDestination(article);
  if (topicDestination) literatureDetail.append(topicDestination);
  if (dataset) {
    literatureDetail.append(datasetFiles(article));
    return;
  }
  if (article.fulltext) {
    const fulltext = element("details", "literature-fulltext");
    fulltext.append(element("summary", "", "已入库的开放全文"));
    const license = articleLink(article.fulltext.license, "查看开放许可");
    if (license) fulltext.append(license);
    if (article.fulltext.license_text) fulltext.append(element("p", "file-meta", article.fulltext.license_text));
    fulltext.append(element("p", "literature-text", article.fulltext.text));
    literatureDetail.append(fulltext);
  } else if (article.can_fetch) {
    const progress = element("p", "file-meta literature-action-status");
    progress.setAttribute("role", "status");
    const download = button("file-action", "采集开放全文", async () => {
      if (download.hasAttribute("aria-disabled")) return;
      download.setAttribute("aria-disabled", "true");
      progress.textContent = "正在采集全文…";
      try {
        const updated = await request("/api/literature/" + article.id + "/fulltext", {});
        if (literatureSelection === article.id && download.isConnected) {
          const wasFocused = document.activeElement === download;
          articleDetails(updated);
          const fulltext = literatureDetail.querySelector(".literature-fulltext");
          fulltext.open = true;
          if (wasFocused) fulltext.querySelector("summary").focus();
        }
      } catch (error) {
        progress.textContent = error.message;
      } finally {
        download.removeAttribute("aria-disabled");
      }
    });
    literatureDetail.append(download, progress);
  }
  const candidateStatus = element("p", "file-meta literature-action-status");
  candidateStatus.setAttribute("role", "status");
  const candidateNext = element("div", "");
  const generate = button("file-action", "生成候选条目", () => {
    generateCandidates([article.id], { status: candidateStatus, trigger: generate, next: candidateNext });
  });
  const manual = button("file-action", "加入待核对条目", () => openCandidate(article, literatureCase.value));
  literatureDetail.append(generate, " ", manual, candidateStatus, candidateNext);
}

function datasetFiles(dataset) {
  const section = element("section", "literature-data-files");
  section.append(element("h4", "", "原始文件"));
  if (dataset.license) section.append(element("p", "file-meta", "许可 " + dataset.license.toUpperCase()));
  if (!dataset.files.length) section.append(element("p", "file-meta", "来源未列出可用文件"));
  for (const file of dataset.files) {
    const row = element("div", "literature-file-row");
    const meta = element("div", "");
    meta.append(element("strong", "", file.name), element("small", "file-meta", readableSize(file.size)));
    row.append(meta);
    const endpoint = "/api/literature/" + dataset.id + "/files/" + file.id;
    if (file.imported) {
      const link = element("a", "file-action", "下载已入库文件");
      link.href = endpoint;
      link.dataset.file = file.id;
      row.append(link);
    } else if (file.can_import) {
      const status = element("p", "file-meta literature-action-status");
      status.setAttribute("role", "status");
      const save = button("file-action", "采集原始文件", async () => {
        if (save.hasAttribute("aria-disabled")) return;
        save.setAttribute("aria-disabled", "true");
        status.textContent = "下载并校验中…";
        try {
          const updated = await request(endpoint, {});
          if (literatureSelection === dataset.id && save.isConnected) {
            const wasFocused = document.activeElement === save;
            articleDetails(updated);
            if (wasFocused) literatureDetail.querySelector(`[data-file="${CSS.escape(file.id)}"]`)?.focus();
          }
        } catch (error) {
          status.textContent = error.message;
        } finally {
          save.removeAttribute("aria-disabled");
        }
      });
      row.append(save, status);
    } else {
      const source = articleLink(dataset.url, "前往来源");
      if (source) row.append(source);
    }
    section.append(row);
  }
  return section;
}

async function selectArticle(id, focusFrom = null) {
  const revision = ++literatureDetailRevision;
  const focusRetry = focusFrom && document.activeElement === focusFrom && literatureDetail.contains(focusFrom);
  literatureSelection = id;
  for (const row of literatureList.querySelectorAll("button[data-id]")) {
    row.setAttribute("aria-pressed", String(row.dataset.id === id));
  }
  literatureDetail.scrollTop = 0;
  const status = element("p", "file-empty", "正在读取详情…");
  status.setAttribute("role", "status");
  literatureDetail.replaceChildren(status);
  if (focusRetry) {
    status.tabIndex = -1;
    status.focus({ preventScroll: true });
    focusFrom = status;
  }
  if (matchMedia("(max-width: 33rem)").matches) literatureDetail.scrollIntoView({ block: "nearest" });
  try {
    const article = await request("/api/literature/" + id);
    if (revision !== literatureDetailRevision) return;
    const shouldFocusDetail = focusFrom && document.activeElement === focusFrom;
    articleDetails(article);
    if (shouldFocusDetail) literatureDetail.querySelector("h3").focus();
  } catch (error) {
    if (revision !== literatureDetailRevision) return;
    status.textContent = error.message;
    literatureDetail.append(button("file-action", "重新读取详情", (event) => selectArticle(id, event.currentTarget)));
  }
}

function literatureRow(article) {
  const row = button("literature-row", null, (event) => selectArticle(article.id, event.detail === 0 ? row : null));
  row.dataset.id = article.id;
  row.setAttribute("aria-pressed", String(literatureSelection === article.id));
  row.append(element("strong", "", article.title),
    element("small", "file-meta", [
      article.year, article.provider,
      article.citation_count ? "引用 " + article.citation_count : "",
      article.open_access ? "开放获取" : "",
      article.has_fulltext ? "已有全文" : "",
    ].filter(Boolean).join(" · ")));
  return row;
}

function appendLiteratureRows(articles) {
  const rows = articles.map(literatureRow);
  const more = literatureList.querySelector(".literature-more-button");
  if (more) more.before(...rows);
  else literatureList.append(...rows);
  return rows[0];
}

function appendLiteratureMore(data) {
  const more = literatureList.querySelector(".literature-more-button");
  if (more) {
    if (data.has_more) {
      more.removeAttribute("aria-disabled");
      more.textContent = "加载更多";
    } else {
      more.remove();
    }
    return;
  }
  if (!data.has_more) return;
  literatureList.append(button("secondary-button literature-more-button", "加载更多", loadMoreLiterature));
}

function literaturePageParams(offset = 0) {
  return new URLSearchParams({
    case: literatureCase.value,
    kind: literatureKinds.querySelector(":checked").value,
    limit: LITERATURE_PAGE_SIZE,
    offset,
    ...(appliedLiteratureFilter && { filter: appliedLiteratureFilter }),
    ...(literatureFocusedId && { focus: literatureFocusedId }),
  });
}

function updateLiteratureResultsStatus(data) {
  const loaded = literatureList.querySelectorAll("button[data-id]").length;
  const label = appliedLiteratureFilter ? `匹配 ${data.total} 条` : `已入库 ${data.total} 条`;
  literatureResultsStatus.textContent = data.has_more ? `${label} · 已显示 ${loaded} 条` : label;
}

async function loadMoreLiterature() {
  if (literatureLoadingMore) return;
  const revision = literatureRevision;
  const loaded = literatureList.querySelectorAll("button[data-id]").length;
  const loadButton = literatureList.querySelector(".literature-more-button");
  if (!loadButton) return;
  literatureLoadingMore = true;
  loadButton.setAttribute("aria-disabled", "true");
  loadButton.textContent = "正在加载…";
  try {
    const data = await request("/api/literature?" + literaturePageParams(loaded));
    if (revision !== literatureRevision) return;
    literatureTotal = data.total;
    const firstNew = appendLiteratureRows(data.articles);
    const wasFocused = document.activeElement === loadButton;
    appendLiteratureMore(data);
    updateLiteratureResultsStatus(data);
    if (wasFocused) (firstNew || (data.has_more ? loadButton : literatureFilter)).focus();
  } catch (error) {
    if (revision === literatureRevision) literatureResultsStatus.textContent = error.message;
  } finally {
    if (revision === literatureRevision) {
      literatureLoadingMore = false;
      if (loadButton.isConnected) {
        loadButton.removeAttribute("aria-disabled");
        loadButton.textContent = "加载更多";
      }
    }
  }
}

async function refreshLiterature({ message, selection = "", keepSelection = false, focusFrom = null } = {}) {
  clearTimeout(literatureFilterTimer);
  appliedLiteratureFilter = literatureFilter.value.trim();
  literatureFocusedId = selection;
  const revision = ++literatureRevision;
  const code = literatureCase.value;
  const kind = literatureKinds.querySelector(":checked").value;
  const dataset = kind === "dataset";
  if (!keepSelection) {
    literatureDetailRevision += 1;
    literatureSelection = "";
    literatureDetail.replaceChildren(element("p", "file-empty", dataset ? "选择一个数据集查看文件" : "选择一篇文献查看详情"));
  }
  literatureTotal = 0;
  literatureLoadingMore = false;
  literatureCollect.disabled = true;
  literatureExpand.disabled = true;
  literatureGenerate.disabled = true;
  literatureExport.hidden = true;
  literatureList.replaceChildren();
  literatureList.scrollTop = 0;
  literatureList.setAttribute("aria-busy", "true");
  literatureResultsStatus.textContent = "正在读取本地记录…";
  if (message !== undefined) literatureMessage.textContent = message;
  try {
    const data = await request("/api/literature?" + literaturePageParams());
    if (revision !== literatureRevision) return;
    literatureTotal = data.total;
    literatureQuery.placeholder = data.default_query.replaceAll('"', "");
    literatureExport.hidden = !data.collection_total;
    literatureExport.href = "/api/literature/export?" + new URLSearchParams({ case: code, kind });
    literatureCollect.disabled = collectingLiterature;
    literatureExpand.disabled = collectingLiterature || dataset;
    literatureGenerate.disabled = collectingLiterature || dataset || !data.total;
    if (!data.articles.length) {
      const emptyText = appliedLiteratureFilter
        ? "这个主题下没有匹配项，试试更短的关键词"
        : "这个主题还没有资料，可展开「采集公开资料」添加";
      literatureList.append(element("p", "file-empty", emptyText));
    }
    appendLiteratureRows(data.articles);
    appendLiteratureMore(data);
    updateLiteratureResultsStatus(data);
    if (selection) await selectArticle(selection, focusFrom);
  } catch (error) {
    if (revision === literatureRevision) literatureResultsStatus.textContent = error.message;
  } finally {
    if (revision === literatureRevision) literatureList.removeAttribute("aria-busy");
  }
}

async function openLiterature(caseCode = lastLiteratureCase || active.case_code, selection = "") {
  const opening = ++literatureOpenRevision;
  if (!literatureDialog.open) literatureDialog.showModal();
  if (collectingLiterature || savingLiteratureTopic) return;
  const focusFrom = document.activeElement;
  showLiteratureTopicForm(null, false);
  literatureMessage.textContent = "";
  try {
    await loadLiteratureTopics();
  } catch (error) {
    if (opening === literatureOpenRevision) literatureMessage.textContent = error.message;
  }
  if (opening !== literatureOpenRevision || !literatureDialog.open) return;
  fillLiteratureTopicSelect(literatureCase, caseCode);
  lastLiteratureCase = literatureCase.value;
  updateLiteratureTopicControls();
  literatureQuery.value = "";
  literatureFilter.value = "";
  if (selection) literatureKinds.querySelector('[value="article"]').checked = true;
  if (!selection) literatureFilter.focus({ preventScroll: true });
  refreshLiterature({ selection, focusFrom });
}

byId("show-literature").addEventListener("click", () => openLiterature());
byId("literature-close").addEventListener("click", () => literatureDialog.close());
literatureNewTopic.addEventListener("click", () => showLiteratureTopicForm());
literatureEditTopic.addEventListener("click", () => {
  const topic = literatureTopics.find((item) => item.code === literatureCase.value);
  if (topic) showLiteratureTopicForm(topic);
});
byId("literature-topic-cancel").addEventListener("click", () => {
  const button = editingLiteratureTopic ? literatureEditTopic : literatureNewTopic;
  showLiteratureTopicForm(null, false);
  button.focus();
});
literatureTopicForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (savingLiteratureTopic || collectingLiterature) return;
  const mode = editingLiteratureTopic ? "已保存主题" : "已创建主题";
  savingLiteratureTopic = literatureTopicSave.disabled = literatureCase.disabled = true;
  updateLiteratureTopicControls();
  try {
    const { topic } = await request("/api/literature/topics", {
      code: editingLiteratureTopic?.code, label: literatureTopicName.value, query: literatureTopicQuery.value,
    });
    literatureTopicsRevision = ++literatureTopicsRequest;
    const index = literatureTopics.findIndex((item) => item.code === topic.code);
    if (index < 0) literatureTopics.push(topic);
    else literatureTopics[index] = topic;
    fillLiteratureTopicSelect(literatureCase, topic.code);
    lastLiteratureCase = topic.code;
    literatureFilter.value = literatureQuery.value = "";
    showLiteratureTopicForm(null, false);
    byId("literature-capture").open = true;
    await refreshLiterature({ message: `${mode}「${topic.label}」` });
    if (literatureDialog.open) literatureQuery.focus();
  } catch (error) {
    literatureMessage.textContent = error.message;
  } finally {
    savingLiteratureTopic = literatureTopicSave.disabled = literatureCase.disabled = false;
    updateLiteratureTopicControls();
  }
});
literatureCase.addEventListener("change", () => {
  lastLiteratureCase = literatureCase.value;
  showLiteratureTopicForm(null, false);
  updateLiteratureTopicControls();
  literatureQuery.value = "";
  refreshLiterature({ message: "" });
});
literatureKinds.addEventListener("change", () => {
  literatureQuery.value = "";
  refreshLiterature({ message: "" });
});
literatureFilter.addEventListener("input", () => {
  clearTimeout(literatureFilterTimer);
  literatureFilterTimer = setTimeout(() => {
    if (literatureFilter.value.trim() !== appliedLiteratureFilter) refreshLiterature({ keepSelection: true });
  }, 200);
});
byId("literature-filter-form").addEventListener("submit", (event) => {
  event.preventDefault();
  refreshLiterature({ keepSelection: true });
});
byId("literature-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (collectingLiterature || savingLiteratureTopic) return;
  const caseCode = literatureCase.value;
  const kind = literatureKinds.querySelector(":checked").value;
  collectingLiterature = true;
  updateLiteratureTopicControls();
  literatureCollect.disabled = true;
  literatureExpand.disabled = true;
  literatureGenerate.disabled = true;
  literatureCase.disabled = true;
  literatureKinds.disabled = true;
  literatureMessage.textContent = "正在检索公开来源并写入本地库…";
  try {
    const result = await request("/api/literature/collect", {
      case: caseCode, kind, query: literatureQuery.value, limit: Number(byId("literature-limit").value),
    });
    checkCitationControls(document);
    const unit = kind === "dataset" ? " 个数据集" : " 篇";
    const message = "采集 " + result.found + unit + "，新增 " + result.added + unit;
    await refreshLiterature({ message });
  } catch (error) {
    literatureMessage.textContent = error.message;
  } finally {
    collectingLiterature = false;
    updateLiteratureTopicControls();
    literatureCase.disabled = false;
    literatureKinds.disabled = false;
    literatureCollect.disabled = false;
    literatureExpand.disabled = literatureKinds.querySelector(":checked").value === "dataset";
    literatureGenerate.disabled = literatureKinds.querySelector(":checked").value === "dataset" || !literatureTotal;
  }
});

literatureExpand.addEventListener("click", async () => {
  if (collectingLiterature || savingLiteratureTopic) return;
  const kind = literatureKinds.querySelector(":checked").value;
  if (kind !== "article") {
    literatureMessage.textContent = "批量扩展只用于论文";
    return;
  }
  collectingLiterature = true;
  updateLiteratureTopicControls();
  literatureCollect.disabled = true;
  literatureExpand.disabled = true;
  literatureGenerate.disabled = true;
  literatureCase.disabled = true;
  literatureKinds.disabled = true;
  literatureMessage.textContent = "正在从多个公开来源批量扩展文献，可能需要几十秒…";
  try {
    const result = await request("/api/literature/expand", {
      case: literatureCase.value, limit_per_query: 4,
    });
    checkCitationControls(document);
    const counts = Object.entries(result.provider_counts || {})
      .map(([name, value]) => `${name} ${value}`).join("，");
    const suffix = result.errors?.length ? `；部分来源未完成：${result.errors[0]}` : "";
    await refreshLiterature({
      message: `扩展完成：找到 ${result.found} 篇，新增 ${result.added} 篇（${counts}）${suffix}`,
    });
  } catch (error) {
    literatureMessage.textContent = error.message;
  } finally {
    collectingLiterature = false;
    updateLiteratureTopicControls();
    literatureCase.disabled = false;
    literatureKinds.disabled = false;
    literatureCollect.disabled = false;
    literatureExpand.disabled = literatureKinds.querySelector(":checked").value === "dataset";
    literatureGenerate.disabled = literatureKinds.querySelector(":checked").value === "dataset" || !literatureTotal;
  }
});

async function generateCandidates(articleIds, { status = literatureMessage, trigger = literatureGenerate, next = null } = {}) {
  if (!articleIds.length) return;
  if (collectingLiterature || savingLiteratureTopic) {
    status.textContent = "另一项文献操作正在进行，请稍候";
    return;
  }
  const caseCode = literatureCase.value;
  next?.replaceChildren();
  collectingLiterature = true;
  updateLiteratureTopicControls();
  literatureCollect.disabled = true;
  literatureExpand.disabled = true;
  literatureGenerate.disabled = true;
  literatureCase.disabled = true;
  literatureKinds.disabled = true;
  trigger.disabled = true;
  let created = 0;
  let skipped = 0;
  let failed = 0;
  let failure = "";
  try {
    for (const [index, articleId] of articleIds.entries()) {
      status.textContent = articleIds.length === 1 ? "正在生成候选条目…" :
        `正在处理第 ${index + 1} 篇 · 本批共 ${articleIds.length} 篇…`;
      try {
        const result = await request(`/api/literature/${articleId}/candidates`, {
          case: caseCode,
        });
        created += result.created.length;
        skipped += result.skipped.length;
      } catch (error) {
        failed += 1;
        failure ||= error.message;
        if (error.message.includes("配置模型")) break;
      }
    }
    if (created || skipped) {
      status.textContent = `新增 ${created} 条候选 · 跳过重复 ${skipped} 条`
        + (failed ? ` · ${failed} 篇处理失败，${failure}` : "");
      next?.append(button("file-action", "查看待核对条目", () => {
        literatureDialog.close();
        openCandidates(caseCode);
      }));
      if (created) note("候选条目已生成，可在「工具 → 待核对条目」审核", "success");
    } else if (failure) {
      status.textContent = failure.includes("配置模型") ? "连接模型后即可生成候选条目" : failure;
      if (failure.includes("配置模型") || /API Key|密钥|模型接口/.test(failure)) {
        const configure = button("file-action", "打开 API 设置", () => showModelSettings(undefined, null));
        if (next) next.append(configure);
        else status.append(" ", configure);
      }
    } else {
      status.textContent = "未生成候选条目，可核对论文摘要后手动加入待核对条目";
    }
  } finally {
    collectingLiterature = false;
    updateLiteratureTopicControls();
    literatureCase.disabled = false;
    literatureKinds.disabled = false;
    literatureCollect.disabled = false;
    trigger.disabled = false;
    literatureExpand.disabled = literatureKinds.querySelector(":checked").value === "dataset";
    literatureGenerate.disabled = literatureKinds.querySelector(":checked").value === "dataset" || !literatureTotal;
  }
}

literatureGenerate.addEventListener("click", () => {
  const ids = [...literatureList.querySelectorAll("button[data-id]")]
    .slice(0, 3).map((row) => row.dataset.id);
  if (!ids.length) {
    literatureMessage.textContent = "当前列表还没有文献，请先采集";
    return;
  }
  generateCandidates(ids);
});

function caseLabel(code) {
  return researchTopics().find((item) => item.code === code)?.label || code;
}

let candidateEditing = null;

const CANDIDATE_STATUS = {
  pending: "待核对",
  approved: "已通过",
  rejected: "已驳回",
  merged: "已入库",
};

function candidateStatusText(item) {
  return CANDIDATE_STATUS[item.status] || "待核对";
}

function fillCandidateForm(item, source) {
  byId("candidate-source").textContent = source;
  byId("candidate-scenario").value = item.scenario || "";
  byId("candidate-concept").value = item.concept || "";
  byId("candidate-method").value = item.method || "";
  byId("candidate-rationale").value = item.rationale || "";
  byId("candidate-conditions").value = item.conditions || "";
  byId("candidate-limitations").value = item.limitations || "";
  byId("candidate-evidence").value = item.evidence || "";
  byId("candidate-notes").value = item.notes || "";
  byId("candidate-error").hidden = true;
}

function openCandidate(article, caseCode) {
  candidateEditing = null;
  candidateArticle = { article, caseCode };
  const abstract = (article.abstract || "").trim();
  const evidence = [article.authors, article.year, article.journal,
    article.doi ? "DOI " + article.doi : "", article.url].filter(Boolean).join(" · ");
  fillCandidateForm({
    scenario: abstract.slice(0, 600),
    evidence: (evidence + (abstract ? "\n摘要：" + abstract.slice(0, 1200) : "")).trim(),
  }, "来源：" + article.title);
  if (!candidateDialog.open) candidateDialog.showModal();
  byId("candidate-scenario").focus();
}

function openCandidateEditor(item) {
  candidateEditing = item;
  candidateArticle = null;
  fillCandidateForm(item, "编辑候选条目：" + item.title);
  if (!candidateDialog.open) candidateDialog.showModal();
  byId("candidate-method").focus();
}

function candidatePayload() {
  if (!candidateEditing && !candidateArticle) return null;
  const source = candidateEditing
    ? {
      article_id: candidateEditing.article_id,
      case_code: candidateEditing.case_code,
      title: candidateEditing.title,
    }
    : {
      article_id: candidateArticle.article.id,
      case_code: candidateArticle.caseCode,
      title: candidateArticle.article.title,
    };
  return {
    ...source,
    scenario: byId("candidate-scenario").value.trim(),
    concept: byId("candidate-concept").value.trim(),
    method: byId("candidate-method").value.trim(),
    rationale: byId("candidate-rationale").value.trim(),
    conditions: byId("candidate-conditions").value.trim(),
    limitations: byId("candidate-limitations").value.trim(),
    evidence: byId("candidate-evidence").value.trim(),
    notes: byId("candidate-notes").value.trim(),
  };
}

function renderCandidates(allItems) {
  candidateItems = allItems;
  const caseCode = candidateTopicFilter.value;
  const items = caseCode ? allItems.filter((item) => item.case_code === caseCode) : allItems;
  pendingCandidateIds = items.filter((item) => item.status === "pending").map((item) => item.id);
  approvePendingButton.disabled = pendingCandidateIds.length === 0;
  approvePendingButton.textContent = pendingCandidateIds.length
    ? `一键通过 (${pendingCandidateIds.length})` : "一键通过";
  const approved = items.filter((item) => item.status === "approved" && !item.merged_entry_id).length;
  const mergeButton = byId("merge-candidates");
  mergeButton.disabled = !approved;
  mergeButton.textContent = approved ? `合并已通过 (${approved})` : "合并已通过";
  candidatesHint.textContent = items.length
    ? `${items.length} 条 · 待核对 ${pendingCandidateIds.length} · 已通过 ${approved}`
    : caseCode ? "这个主题还没有候选条目" : "还没有待核对条目";
  if (!items.length) {
    candidatesList.replaceChildren(element("p", "file-empty", "在文献详情中点击「加入待核对条目」"));
    return;
  }
  candidatesList.replaceChildren(...items.map((item) => {
    const row = element("article", "candidate-row");
    const main = element("div", "candidate-main");
    const title = element("h3");
    title.append(item.title, " ",
      element("span", "candidate-status is-" + (item.status || "pending"), candidateStatusText(item)));
    main.append(
      title,
      element("p", "file-meta", [caseLabel(item.case_code), item.method, item.concept]
        .filter(Boolean).join(" · ")),
      element("p", "", item.scenario),
    );
    if (item.rationale) main.append(element("p", "file-meta", item.rationale));
    if (item.review_note) main.append(element("p", "candidate-review-note", "审核备注：" + item.review_note));
    if (item.merged_entry_id) {
      main.append(element("p", "candidate-merged", "已入库条目：[" + item.merged_entry_id + "]"));
    }
    const actions = element("div", "candidate-actions");
    if (item.status !== "merged") {
      if (item.status !== "approved") {
        actions.append(button("file-action", "通过", () => reviewCandidate(item, "approved")));
      }
      if (item.status !== "rejected") {
        actions.append(button("file-action", "驳回", () => reviewCandidate(item, "rejected")));
      }
      if (item.status !== "pending") {
        actions.append(button("file-action", "设为待核对", () => reviewCandidate(item, "pending")));
      }
      actions.append(button("file-action", "编辑", () => openCandidateEditor(item)));
      actions.append(button("file-action", "移除", () => removeCandidate(item)));
    }
    row.append(main, actions);
    return row;
  }));
}

async function refreshCaseCatalog() {
  const catalog = await request("/api/cases");
  cases = catalog.cases;
  modelConfigured = catalog.model_configured;
  byId("cases").replaceChildren(...cases.map(caseButton));
  renderContext();
  updateControls();
  saveTab();
}

async function openCandidates(caseCode = candidateTopicFilter.value) {
  if (!candidatesDialog.open) candidatesDialog.showModal();
  byId("candidate-versions").hidden = true;
  candidatesList.hidden = false;
  approvePendingButton.hidden = false;
  approvePendingButton.disabled = true;
  approvePendingButton.textContent = "一键通过";
  mergeCandidatesButton.disabled = candidateTopicFilter.disabled = true;
  byId("candidate-versions-toggle").textContent = "版本记录";
  candidatesHint.textContent = "正在读取…";
  candidatesList.replaceChildren(element("p", "file-empty", "正在读取待核对条目…"));
  try {
    const [data] = await Promise.all([request("/api/workspace/candidates"), loadLiteratureTopics()]);
    fillLiteratureTopicSelect(candidateTopicFilter, caseCode, { all: "全部主题" });
    renderCandidates(data.candidates);
  } catch (error) {
    candidatesList.replaceChildren(element("p", "file-empty", error.message));
  } finally {
    candidateTopicFilter.disabled = false;
  }
}

async function approvePendingCandidates() {
  if (busy || approvePendingButton.disabled) return;
  const ids = pendingCandidateIds;
  setBusy(true);
  approvePendingButton.disabled = true;
  candidatesHint.textContent = `正在通过 ${ids.length} 条待核对记录…`;
  try {
    const { approved } = await request("/api/workspace/candidates/approve-pending", { ids });
    if (candidatesDialog.open && !candidatesList.hidden) await openCandidates();
    note(`已通过 ${approved} 条 · 可点击「合并已通过」入库`, "success");
  } catch (error) {
    candidatesHint.textContent = error.message;
    approvePendingButton.disabled = false;
  } finally {
    setBusy(false);
  }
}

async function reviewCandidate(item, status) {
  if (busy) return;
  setBusy(true);
  try {
    await request(`/api/workspace/candidates/${item.id}/review`, { status });
    await openCandidates();
    note("审核状态已更新", "success");
  } catch (error) {
    candidatesHint.textContent = error.message;
  } finally {
    setBusy(false);
  }
}

async function mergeApprovedCandidates() {
  const button = byId("merge-candidates");
  if (busy || button.disabled) return;
  setBusy(true);
  try {
    const result = await request("/api/workspace/knowledge/merge", {
      case: candidateTopicFilter.value || undefined,
    });
    await refreshCaseCatalog();
    await openCandidates();
    note(`已合并 ${result.merged} 条，工作台知识库共 ${result.total} 条`, "success");
  } catch (error) {
    candidatesHint.textContent = error.message;
  } finally {
    setBusy(false);
  }
}

async function showCandidateVersions(show) {
  byId("candidate-versions").hidden = !show;
  candidatesList.hidden = show;
  approvePendingButton.hidden = show;
  byId("candidate-versions-toggle").textContent = show ? "查看候选" : "版本记录";
  if (!show) return;
  const meta = byId("versions-meta");
  const list = byId("versions-list");
  meta.textContent = "正在读取…";
  list.replaceChildren();
  try {
    const data = await request("/api/workspace/knowledge/versions");
    meta.textContent = `当前工作台知识库覆盖层 ${data.entries} 条`;
    if (!data.versions.length) {
      list.append(element("p", "file-empty", "还没有知识库版本"));
      return;
    }
    list.replaceChildren(...data.versions.map((version) => {
      const row = element("article", "version-row");
      const main = element("div", "candidate-main");
      main.append(
        element("strong", "", version.note),
        element("p", "file-meta", `${version.created_at} · ${version.count} 条`),
      );
      const changes = [];
      for (const [sign, items] of [
        ["+", version.added], ["-", version.removed], ["~", version.changed],
      ]) {
        if (!items?.length) continue;
        const ids = items.slice(0, 5).map((item) => item.entry_id).join("、");
        changes.push(`${sign} ${ids}${items.length > 5 ? ` 等 ${items.length} 条` : ""}`);
      }
      if (changes.length) main.append(element("p", "version-diff", changes.join(" · ")));
      const actions = element("div", "candidate-actions");
      actions.append(button("file-action", "回滚到此版本", () => rollbackKnowledge(version)));
      row.append(main, actions);
      return row;
    }));
  } catch (error) {
    meta.textContent = error.message;
  }
}

async function rollbackKnowledge(version) {
  if (busy || !confirm(`回滚到「${version.note}」？当前覆盖层条目会被替换。`)) return;
  setBusy(true);
  try {
    await request("/api/workspace/knowledge/rollback", { version: version.id });
    await refreshCaseCatalog();
    const data = await request("/api/workspace/candidates");
    renderCandidates(data.candidates);
    await showCandidateVersions(true);
    note("已回滚知识库版本", "success");
  } catch (error) {
    byId("versions-meta").textContent = error.message;
  } finally {
    setBusy(false);
  }
}

async function removeCandidate(item) {
  if (busy || item.status === "merged" || !confirm("移除「" + item.title + "」？")) return;
  setBusy(true);
  try {
    await request("/api/workspace/candidates/" + item.id + "/remove", {});
    await openCandidates();
  } catch (error) {
    candidatesHint.textContent = error.message;
  } finally {
    setBusy(false);
  }
}

candidateForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if ((!candidateArticle && !candidateEditing) || busy) return;
  const errorNote = byId("candidate-error");
  const payload = candidatePayload();
  if (!payload) return;
  errorNote.hidden = true;
  if (!payload.scenario || !payload.method) {
    errorNote.textContent = "请填写研究场景和方法名称";
    errorNote.hidden = false;
    (payload.scenario ? byId("candidate-method") : byId("candidate-scenario")).focus();
    return;
  }
  setBusy(true);
  try {
    if (candidateEditing) {
      await request(`/api/workspace/candidates/${candidateEditing.id}`, payload);
      candidateDialog.close();
      await openCandidates();
      note("候选条目已保存", "success");
    } else {
      await request("/api/workspace/candidates", payload);
      candidateDialog.close();
      literatureMessage.textContent = "已加入待核对条目，可在「更多 → 待核对条目」查看";
      note("已加入待核对条目，可在「更多 → 待核对条目」查看", "success");
    }
  } catch (error) {
    errorNote.textContent = error.message;
    errorNote.hidden = false;
  } finally {
    setBusy(false);
  }
});

const approvePendingButton = button("secondary-button", "一键通过", approvePendingCandidates);
approvePendingButton.disabled = true;
approvePendingButton.title = "通过当前列表中的全部待核对条目";
candidatesHint.setAttribute("role", "status");
const mergeCandidatesButton = byId("merge-candidates");
mergeCandidatesButton.before(approvePendingButton);
mergeCandidatesButton.addEventListener("click", mergeApprovedCandidates);
candidateTopicFilter.addEventListener("change", () => renderCandidates(candidateItems));
byId("candidate-versions-toggle").addEventListener("click", () => {
  showCandidateVersions(byId("candidate-versions").hidden);
});
byId("versions-back").addEventListener("click", () => showCandidateVersions(false));
byId("candidates-close").addEventListener("click", () => candidatesDialog.close());
byId("candidate-cancel").addEventListener("click", () => candidateDialog.close());
candidateDialog.addEventListener("close", () => {
  candidateArticle = null;
  candidateEditing = null;
  candidateForm.reset();
  byId("candidate-error").hidden = true;
});

const knowledgeDialog = byId("knowledge-dialog");
const knowledgeCase = byId("knowledge-case");
const knowledgeFilter = byId("knowledge-filter");
const knowledgeShowInactive = byId("knowledge-show-inactive");
const knowledgeList = byId("knowledge-list");
const knowledgeMeta = byId("knowledge-meta");
const knowledgeCoveragePanel = byId("knowledge-coverage-panel");
const knowledgeCoverageEl = byId("knowledge-coverage");
const knowledgeEntryDialog = byId("knowledge-entry-dialog");
const knowledgeEntryForm = byId("knowledge-entry-form");
let knowledgeEntries = [];
let knowledgeCoverage = [];
let knowledgeEditing = null;
let knowledgeTask = null;
let knowledgeRequest = 0;

async function openKnowledge({ caseCode = "", taskKey = "" } = {}) {
  if (!ready || busy) return;
  knowledgeEntries = [];
  knowledgeCoverage = [];
  knowledgeTask = taskKey ? { caseCode, key: taskKey } : null;
  knowledgeCoveragePanel.open = false;
  fillLiteratureTopicSelect(knowledgeCase, caseCode, { all: "全部主题" });
  knowledgeFilter.value = "";
  knowledgeShowInactive.checked = false;
  if (!knowledgeDialog.open) knowledgeDialog.showModal();
  await loadKnowledge(caseCode);
}

async function loadKnowledge(caseCode = knowledgeCase.value) {
  const revision = ++knowledgeRequest;
  const previousCase = knowledgeCase.value;
  byId("knowledge-task-filter").hidden = true;
  knowledgeMeta.textContent = "正在读取…";
  knowledgeList.replaceChildren(element("p", "file-empty", "正在读取知识库…"));
  knowledgeCoverageEl.replaceChildren(element("p", "coverage-empty", "正在统计覆盖情况…"));
  try {
    const [data, coverage] = await Promise.all([
      request("/api/knowledge?include_inactive=1"),
      request("/api/coverage?include_topics=1"),
      loadLiteratureTopics(),
    ]);
    if (revision !== knowledgeRequest || !knowledgeDialog.open) return;
    const current = knowledgeCase.value;
    fillLiteratureTopicSelect(knowledgeCase, current === previousCase ? caseCode : current, { all: "全部主题" });
    knowledgeEntries = data.entries;
    knowledgeCoverage = coverage.cases || [];
    renderKnowledgeCoverage();
    renderKnowledge();
  } catch (error) {
    if (revision !== knowledgeRequest || !knowledgeDialog.open) return;
    knowledgeMeta.textContent = error.message;
    knowledgeList.replaceChildren(element("p", "file-empty", error.message));
    knowledgeCoverageEl.replaceChildren(element("p", "coverage-empty", error.message));
  }
}

function coverageTask(item, task, onTask) {
  const row = button("coverage-task is-" + task.status, null, () => onTask(item, task));
  row.dataset.coverageCase = item.code;
  row.dataset.coverageTask = task.key;
  row.setAttribute("aria-label", `${item.label} · ${task.label}，${task.count} 条，目标 ${task.target} 条`);
  const head = element("span", "coverage-task-head");
  head.append(
    element("span", "coverage-task-label", task.label),
    element("span", "coverage-task-count", `${task.count}/${task.target}`),
  );
  const meter = element("meter", "coverage-meter");
  meter.min = 0;
  meter.max = Math.max(1, task.target);
  meter.value = Math.min(task.count, meter.max);
  meter.setAttribute("aria-hidden", "true");
  row.append(head, meter);
  if (task.gap) row.append(element("span", "coverage-gap", task.count ? `还差 ${task.gap} 条` : "暂无支撑"));
  return row;
}

function renderCoverage(container, caseFilter, casesData, onTask) {
  if (!container) return;
  const allowed = Array.isArray(caseFilter)
    ? new Set(caseFilter)
    : caseFilter ? new Set([caseFilter]) : null;
  const casesToShow = (casesData || []).filter((item) => !allowed || allowed.has(item.code));
  if (!casesToShow.length) {
    container.replaceChildren(element("p", "coverage-empty", "还没有可统计的案例"));
    return;
  }
  container.replaceChildren(...casesToShow.map((item) => {
    const block = element("section", "coverage-case");
    const head = element("div", "coverage-case-head");
    const tasks = item.tasks || [];
    head.append(
      element("strong", "", item.label + " · " + item.code),
      element("span", "coverage-case-meta", tasks.length
        ? `覆盖 ${Math.round((item.coverage || 0) * 100)}% · 缺口 ${item.gaps.length} 项`
        : `${item.count ?? item.entries ?? 0} 条知识条目`),
    );
    block.append(head);
    if (tasks.length) {
      const taskList = element("div", "coverage-tasks");
      taskList.append(...tasks.map((task) => coverageTask(item, task, onTask)));
      block.append(taskList);
    }
    return block;
  }));
}

function renderKnowledgeCoverage() {
  const unavailable = knowledgeCase.value && !knowledgeCoverage.some((item) => item.code === knowledgeCase.value);
  knowledgeCoveragePanel.hidden = Boolean(unavailable);
  if (unavailable) {
    knowledgeCoverageEl.replaceChildren();
    knowledgeCoveragePanel.open = false;
    return;
  }
  renderCoverage(knowledgeCoverageEl, knowledgeCase.value, knowledgeCoverage, (item, task) => {
    const selected = knowledgeTask?.caseCode === item.code && knowledgeTask.key === task.key;
    knowledgeTask = selected ? null : { caseCode: item.code, key: task.key };
    renderKnowledge();
  });
}

function knowledgeMatches(entry) {
  if (!knowledgeShowInactive.checked && !entry.active) return false;
  const needle = knowledgeFilter.value.trim().toLowerCase();
  if (!needle) return true;
  return [entry.entry_id, entry.method, entry.concept, entry.scenario, entry.case_name,
    ...(entry.topic_codes || []).map(caseLabel)]
    .join(" ").toLowerCase().includes(needle);
}

function knowledgeEntryDetails(entry, title) {
  const details = element("details", "knowledge-entry-details");
  details.append(title);
  details.addEventListener("toggle", () => {
    if (!details.open || details.children.length > 1) return;
    const content = element("div", "knowledge-entry-body");
    for (const [label, value] of [["适用条件", entry.conditions], ["局限", entry.limitations]]) {
      if (!value?.trim()) continue;
      const line = element("p", "file-meta");
      line.append(element("strong", "", label), "　", value);
      content.append(line);
    }
    if (entry.evidence?.trim()) {
      const sources = element("div", "knowledge-evidence");
      sources.append(element("strong", "file-meta", "证据与来源"));
      const { papers, unassigned } = referenceDetails({ text: entry.evidence });
      for (const paper of papers) {
        const line = element("p", "file-meta");
        if (paper.urls.length === 1) {
          const anchor = element("a", "reference-title-link", paper.title || "打开原文");
          openReference(anchor, paper.urls[0]);
          line.append(anchor);
        } else {
          line.append(paper.title || "文献来源");
        }
        if (paper.details) line.append("\n", paper.details);
        sources.append(line);
        if (paper.urls.length > 1) sources.append(referenceLinkList(paper.urls));
      }
      if (unassigned.length) sources.append(referenceLinkList(unassigned));
      content.append(sources);
    }
    if (entry.source_row) content.append(element("p", "file-meta", entry.source_row));
    if (!content.childElementCount) content.append(element("p", "file-meta", "这条记录暂无补充详情"));
    details.append(content);
  });
  return details;
}

function renderKnowledge() {
  const caseCode = knowledgeCase.value;
  const topic = researchTopics().find((item) => item.code === caseCode);
  const scopedEntries = caseCode
    ? knowledgeEntries.filter((entry) => (entry.topic_codes || [entry.case_code]).includes(caseCode)) : knowledgeEntries;
  const local = scopedEntries.filter((entry) => entry.origin === "local").length;
  const inactive = scopedEntries.filter((entry) => !entry.active).length;
  knowledgeMeta.textContent = (topic ? `${topic.label} · 已入库 ${scopedEntries.length - inactive} 条` :
    `原始 ${scopedEntries.length - local} 条 · 工作台 ${local} 条`) + ` · 停用 ${inactive} 条`;
  const selectedCase = knowledgeCoverage.find((item) => item.code === knowledgeTask?.caseCode);
  const task = selectedCase?.tasks?.find((item) => item.key === knowledgeTask.key);
  const ids = task ? new Set(task.entry_ids) : null;
  const visible = scopedEntries.filter((entry) => (!ids || ids.has(entry.entry_id)) && knowledgeMatches(entry));
  for (const row of knowledgeCoverageEl.querySelectorAll("[data-coverage-task]")) {
    row.setAttribute("aria-pressed", String(Boolean(task && row.dataset.coverageCase === selectedCase.code
      && row.dataset.coverageTask === task.key)));
  }
  byId("knowledge-task-filter").hidden = !task;
  if (task) {
    byId("knowledge-task-status").textContent =
      `${selectedCase.label} · ${task.label} · 显示 ${visible.length} / ${task.count} 条支撑条目`;
  }
  if (!visible.length) {
    if (topic && !scopedEntries.length && !knowledgeFilter.value.trim()) {
      const empty = element("div", "file-empty");
      empty.append(element("p", "", "这个主题还没有知识条目。文献生成的候选经审核合并后会显示在这里"),
        button("file-action", "查看主题资料", () => {
          knowledgeDialog.close();
          openLiterature(topic.code);
        }));
      knowledgeList.replaceChildren(empty);
      return;
    }
    knowledgeList.replaceChildren(element("p", "file-empty",
      task?.count === 0 ? "该任务还没有入库的支撑条目" : "没有匹配的知识条目"));
    return;
  }
  knowledgeList.replaceChildren(...visible.map((entry) => {
    const row = element("article", "knowledge-row" + (entry.active ? "" : " is-inactive"));
    const main = element("div", "knowledge-main");
    const title = element("summary");
    title.append(
      element("span", "knowledge-id", `[${entry.entry_id}]`),
      " ",
      entry.method,
      " ",
      element("span", "knowledge-origin " + (entry.origin === "base" ? "is-base" : "is-local"),
        entry.origin === "base" ? "原始" : "工作台"),
    );
    if (!entry.active) title.append(" ", element("span", "knowledge-status", "已停用"));
    const topics = entry.topic_codes?.length ? entry.topic_codes.map(caseLabel).join(" / ") : entry.case_name;
    main.append(
      knowledgeEntryDetails(entry, title),
      element("p", "file-meta", [topics, entry.concept, entry.scenario]
        .filter(Boolean).join(" · ")),
      element("p", "knowledge-rationale", entry.rationale || ""),
    );
    const actions = element("div", "candidate-actions");
    if (entry.origin === "local") {
      actions.append(button("file-action", "编辑", () => openKnowledgeEditor(entry)));
      actions.append(button("file-action", entry.active ? "停用" : "启用",
        () => toggleKnowledgeEntry(entry)));
      actions.append(button("file-action", "移出", () => removeKnowledgeEntry(entry)));
    } else {
      actions.append(element("span", "file-meta", "只读"));
    }
    row.append(main, actions);
    return row;
  }));
}

function openKnowledgeEditor(entry) {
  knowledgeEditing = entry;
  byId("knowledge-entry-source").textContent =
    `[${entry.entry_id}] · ${entry.case_name} · ${entry.origin === "base" ? "原始" : "工作台"}`;
  byId("knowledge-entry-scenario").value = entry.scenario || "";
  byId("knowledge-entry-concept").value = entry.concept || "";
  byId("knowledge-entry-method").value = entry.method || "";
  byId("knowledge-entry-rationale").value = entry.rationale || "";
  byId("knowledge-entry-conditions").value = entry.conditions || "";
  byId("knowledge-entry-limitations").value = entry.limitations || "";
  byId("knowledge-entry-evidence").value = entry.evidence || "";
  byId("knowledge-entry-error").hidden = true;
  if (!knowledgeEntryDialog.open) knowledgeEntryDialog.showModal();
  byId("knowledge-entry-method").focus();
}

async function toggleKnowledgeEntry(entry) {
  if (busy) return;
  setBusy(true);
  try {
    await request(`/api/workspace/knowledge/entries/${encodeURIComponent(entry.entry_id)}/active`,
      { active: !entry.active });
    await refreshCaseCatalog();
    await loadKnowledge();
    note(entry.active ? "条目已停用" : "条目已启用", "success");
  } catch (error) {
    knowledgeMeta.textContent = error.message;
  } finally {
    setBusy(false);
  }
}

async function removeKnowledgeEntry(entry) {
  if (busy || !confirm(`把「${entry.method}」移出工作台知识库？对应候选会退回「已通过」。`)) return;
  setBusy(true);
  try {
    await request(`/api/workspace/knowledge/entries/${encodeURIComponent(entry.entry_id)}/remove`, {});
    await refreshCaseCatalog();
    await loadKnowledge();
    note("条目已移出知识库", "success");
  } catch (error) {
    knowledgeMeta.textContent = error.message;
  } finally {
    setBusy(false);
  }
}

knowledgeEntryForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!knowledgeEditing || busy) return;
  const errorNote = byId("knowledge-entry-error");
  const payload = {
    scenario: byId("knowledge-entry-scenario").value.trim(),
    concept: byId("knowledge-entry-concept").value.trim(),
    method: byId("knowledge-entry-method").value.trim(),
    rationale: byId("knowledge-entry-rationale").value.trim(),
    conditions: byId("knowledge-entry-conditions").value.trim(),
    limitations: byId("knowledge-entry-limitations").value.trim(),
    evidence: byId("knowledge-entry-evidence").value.trim(),
  };
  errorNote.hidden = true;
  if (!payload.scenario || !payload.method) {
    errorNote.textContent = "请填写研究场景和方法名称";
    errorNote.hidden = false;
    (payload.scenario ? byId("knowledge-entry-method") : byId("knowledge-entry-scenario")).focus();
    return;
  }
  setBusy(true);
  try {
    await request(`/api/workspace/knowledge/entries/${encodeURIComponent(knowledgeEditing.entry_id)}`,
      payload);
    knowledgeEntryDialog.close();
    await refreshCaseCatalog();
    await loadKnowledge();
    note("知识条目已保存", "success");
  } catch (error) {
    errorNote.textContent = error.message;
    errorNote.hidden = false;
  } finally {
    setBusy(false);
  }
});

byId("show-knowledge").addEventListener("click", () => openKnowledge());
byId("knowledge-close").addEventListener("click", () => knowledgeDialog.close());
knowledgeCase.addEventListener("change", () => {
  if (knowledgeCase.value && knowledgeTask?.caseCode !== knowledgeCase.value) knowledgeTask = null;
  renderKnowledgeCoverage();
  renderKnowledge();
});
byId("knowledge-clear-task").addEventListener("click", () => {
  knowledgeTask = null;
  renderKnowledge();
  knowledgeFilter.focus();
});
knowledgeFilter.addEventListener("input", renderKnowledge);
knowledgeShowInactive.addEventListener("change", renderKnowledge);
byId("knowledge-entry-cancel").addEventListener("click", () => knowledgeEntryDialog.close());
knowledgeEntryDialog.addEventListener("close", () => {
  knowledgeEditing = null;
  knowledgeEntryForm.reset();
  byId("knowledge-entry-error").hidden = true;
});
