// Chat: citation rendering, answer cards, transcript turns and question submission.

function sourceId(index, entryId) {
  return "reference-" + index + "-" + entryId;
}

function referenceUrl(value) {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url : null;
  } catch {
    return null;
  }
}

function uniqueReferenceUrls(urls) {
  return [...new Map(urls.filter(Boolean).map((url) => [url.href, url])).values()];
}

function referenceDetails(item) {
  const papers = [];
  let group = { lines: [], urls: [] };
  const pushGroup = () => {
    if (!group.lines.length && !group.urls.length) return;
    const [title, ...details] = group.lines;
    papers.push({ title: title || "", details: details.join("\n"), urls: group.urls });
    group = { lines: [], urls: [] };
  };
  for (const rawLine of (item.text || "").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) {
      if (group.urls.length) pushGroup();
      continue;
    }
    if (group.urls.length && /^.+[（(](?:19|20)\d{2}[）)]$/.test(line)) pushGroup();
    const description = line.replace(/https?:\/\/[^\s<>]+/gi, (value) => {
      const url = referenceUrl(value.replace(/[。，；、）】]+$/, ""));
      if (url) group.urls.push(url);
      return "";
    }).trim();
    if (description) group.lines.push(description);
  }
  pushGroup();
  if (!papers.length) papers.push({ title: "知识库条目", details: "", urls: [] });

  const declared = uniqueReferenceUrls((item.links || []).map(referenceUrl));
  let unassigned = declared.filter((url) => !papers.some((paper) => paper.urls.some((link) => link.href === url.href)));
  if (papers.length === 1) {
    // Some saved entries store the only paper's URL outside its text.
    papers[0].urls.push(...unassigned);
    unassigned = [];
  }
  for (const paper of papers) {
    if (!paper.urls.length) {
      const verified = verifiedPaperIds.get(paper.title.replace(/\s*[（(]\d{4}[）)]$/, ""));
      if (verified) paper.urls.push(new URL("https://arxiv.org/abs/" + verified));
    }
    paper.urls = uniqueReferenceUrls(paper.urls);
  }
  const urls = uniqueReferenceUrls([...papers.flatMap((paper) => paper.urls), ...unassigned]);
  return { papers, urls, unassigned, text: item.text || "" };
}

function openReference(anchor, url) {
  anchor.href = url.href;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
}

let citationTip;
let citationAnchor;
let citationHideTimer;

function hideCitationTip(immediate = false) {
  clearTimeout(citationHideTimer);
  const hide = () => {
    if (citationTip) citationTip.hidden = true;
    citationAnchor?.removeAttribute("aria-describedby");
    citationAnchor = null;
  };
  if (immediate) hide();
  else citationHideTimer = setTimeout(hide, 120);
}

function showCitationTip(anchor, id, entry) {
  clearTimeout(citationHideTimer);
  if (!citationTip) {
    citationTip = element("div", "citation-tip");
    citationTip.id = "citation-tip";
    citationTip.setAttribute("role", "tooltip");
    citationTip.hidden = true;
    citationTip.addEventListener("pointerenter", () => clearTimeout(citationHideTimer));
    citationTip.addEventListener("pointerleave", () => hideCitationTip());
    document.body.append(citationTip);
  }
  citationTip.replaceChildren(
    element("strong", "", "[" + id + "]"),
  );
  const titles = (entry.papers || []).map((paper) => paper.title).filter(Boolean);
  const preview = titles.length ? titles : [entry.text || "知识库条目"];
  for (const title of preview.slice(0, 3)) {
    citationTip.append(element("p", "", title));
  }
  if (preview.length > 3) citationTip.append(element("p", "", "另有 " + (preview.length - 3) + " 篇文献"));
  citationAnchor?.removeAttribute("aria-describedby");
  citationAnchor = anchor;
  anchor.setAttribute("aria-describedby", citationTip.id);
  citationTip.hidden = false;
  positionCitationTip(anchor);
}

function positionCitationTip(anchor) {
  if (!anchor.isConnected) {
    hideCitationTip(true);
    return;
  }
  const rect = anchor.getBoundingClientRect();
  const left = Math.max(8, Math.min(rect.left, window.innerWidth - citationTip.offsetWidth - 8));
  let top = rect.bottom + 8;
  if (top + citationTip.offsetHeight > window.innerHeight - 8) {
    top = Math.max(8, rect.top - citationTip.offsetHeight - 8);
  }
  citationTip.style.left = left + "px";
  citationTip.style.top = Math.max(8, top) + "px";
}

function describeCitation(anchor, id, entry) {
  anchor.addEventListener("pointerenter", (event) => {
    if (event.pointerType !== "touch") showCitationTip(anchor, id, entry);
  });
  anchor.addEventListener("pointerleave", () => {
    if (document.activeElement !== anchor) hideCitationTip();
  });
  anchor.addEventListener("focus", () => showCitationTip(anchor, id, entry));
  anchor.addEventListener("blur", () => hideCitationTip(true));
}

window.addEventListener("scroll", () => {
  if (citationTip && !citationTip.hidden && citationAnchor) positionCitationTip(citationAnchor);
}, true);
window.addEventListener("resize", () => {
  if (citationTip && !citationTip.hidden && citationAnchor) positionCitationTip(citationAnchor);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") hideCitationTip(true);
});

function citation(id, index, refs) {
  const anchor = element("a", "citation", "[" + id + "]");
  const entry = refs.get(id) || { urls: [], text: "" };
  const links = entry.urls || [];
  describeCitation(anchor, id, entry);
  if (links.length === 1 && (entry.papers?.length || 0) < 2) {
    openReference(anchor, links[0]);
    anchor.setAttribute("aria-label", "打开文献 " + id + "（新标签页）");
    anchor.addEventListener("click", () => hideCitationTip(true));
    return anchor;
  }
  const targetId = sourceId(index, id);
  anchor.href = "#" + encodeURIComponent(targetId);
  anchor.setAttribute("aria-label", "查看参考条目 " + id);
  anchor.addEventListener("click", (event) => {
    const target = byId(targetId);
    if (!target) return;
    event.preventDefault();
    hideCitationTip(true);
    target.closest("details").open = true;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "nearest" });
  });
  return anchor;
}

function citations(ids, index, refs) {
  const list = element("div", "citation-list");
  list.append(...ids.map((id) => citation(id, index, refs)));
  return list;
}

// Accept [ID], 【ID】, [ ID ], and comma-separated groups; render one marker per id.
const CITATION_GROUP = /[\[【]\s*([A-Z][A-Z0-9_-]{1,30}-\d+(?:\s*[,，、]\s*[A-Z][A-Z0-9_-]{1,30}-\d+)*)\s*[\]】]/g;

function normalizeCitations(line) {
  return line.replace(CITATION_GROUP, (_, group) => group
    .split(/[,，、]/).map((id) => id.trim()).filter(Boolean)
    .map((id) => "[" + id + "]").join(""));
}

const MATH_SYMBOLS = {
  "\\times": " × ", "\\cdot": " · ", "\\leq": " ≤ ", "\\geq": " ≥ ",
  "\\le": " ≤ ", "\\ge": " ≥ ", "\\neq": " ≠ ", "\\approx": " ≈ ",
  "\\infty": " ∞ ", "\\pm": " ± ", "\\mp": " ∓ ", "\\int": " ∫ ",
  "\\sum": " ∑ ", "\\prod": " ∏ ", "\\partial": " ∂ ", "\\nabla": " ∇ ",
  "\\alpha": "α", "\\beta": "β", "\\gamma": "γ", "\\delta": "δ",
  "\\theta": "θ", "\\lambda": "λ", "\\mu": "μ", "\\sigma": "σ",
  "\\pi": "π", "\\Delta": "Δ", "\\Omega": "Ω", "\\rightarrow": " → ",
  "\\to": " → ", "\\in": " ∈ ", "\\subset": " ⊂ ", "\\cup": " ∪ ",
  "\\cap": " ∩ ", "\\log": " log ", "\\ln": " ln ", "\\exp": " exp ",
  "\\max": " max ", "\\min": " min ", "\\arg": " arg ",
};

function mathNode(latex, display = false) {
  let text = String(latex).trim();
  text = text.replace(/\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, "($1)/($2)");
  text = text.replace(/\\sqrt\s*\{([^{}]*)\}/g, "√($1)");
  text = text.replace(/\\(?:text|mathrm|mathbf|mathbb|operatorname)\s*\{([^{}]*)\}/g, "$1");
  text = text.replace(/\\left|\\right/g, "");
  text = text.replace(/\\[,;:!]/g, " ");
  text = text.replace(/\\quad|\\qquad|\\\\/g, " ");
  text = text.replace(/\\ /g, " ");
  for (const [command, symbol] of Object.entries(MATH_SYMBOLS)) {
    text = text.split(command).join(symbol);
  }
  text = text.replace(/\s+/g, " ").trim();
  const node = element(display ? "div" : "span", display ? "math-block" : "math-inline");
  const pattern = /([_^])(?:\{([^{}]*)\}|([A-Za-z0-9+\-−π∑√]))/g;
  let offset = 0;
  for (const token of text.matchAll(pattern)) {
    node.append(text.slice(offset, token.index).replace(/[{}]/g, ""));
    const part = element(token[1] === "^" ? "sup" : "sub");
    part.textContent = token[2] ?? token[3] ?? "";
    node.append(part);
    offset = token.index + token[0].length;
  }
  node.append(text.slice(offset).replace(/[{}]/g, ""));
  return node;
}

function decodeNumericEntities(text) {
  return text.replace(/&#(?:x([\da-f]{1,6})|(\d{1,7}));/gi, (entity, hex, decimal) => {
    const value = hex ? Number.parseInt(hex, 16) : Number(decimal);
    if (value < 0x20 || value > 0x10ffff || (value >= 0xd800 && value <= 0xdfff)) return entity;
    return String.fromCodePoint(value);
  });
}

function appendInline(target, line, allowed, index) {
  line = normalizeCitations(line);
  const markers = /\*\*([^*\n]+)\*\*|\x60([^\x60\n]+)\x60|\\\((.+?)\\\)|\\\[(.+?)\\\]|\$([^$\n]+)\$|\[([A-Z][A-Z0-9_-]{1,30}-\d+)\]/g;
  let offset = 0;
  for (const token of line.matchAll(markers)) {
    target.append(decodeNumericEntities(line.slice(offset, token.index)));
    if (token[1]) {
      const strong = element("strong");
      appendInline(strong, token[1], allowed, index);
      target.append(strong);
    } else if (token[2]) {
      target.append(element("code", "", token[2]));
    } else if (token[3] || token[4] || token[5]) {
      target.append(mathNode(token[3] ?? token[4] ?? token[5], Boolean(token[4])));
    } else {
      target.append(allowed.has(token[6]) ? citation(token[6], index, allowed) : token[0]);
    }
    offset = token.index + token[0].length;
  }
  target.append(decodeNumericEntities(line.slice(offset)));
}

function tableCells(line) {
  if (!line?.trim().includes("|")) return [];
  const text = line.trim().replace(/^\|/, "").replace(/(?<!\\)\|$/, "");
  const cells = [""];
  let code = false;
  for (let i = 0; i < text.length; i += 1) {
    const character = text[i];
    if (character === "\\" && text[i + 1] === "|") {
      cells[cells.length - 1] += "|";
      i += 1;
    } else if (character === "|" && !code) {
      cells.push("");
    } else {
      if (character.charCodeAt(0) === 96) code = !code;
      cells[cells.length - 1] += character;
    }
  }
  return cells.map((cell) => cell.trim());
}

function readAnswerTable(lines, start, refs, index) {
  const headings = tableCells(lines[start]);
  const separators = tableCells(lines[start + 1]);
  if (headings.length < 2 || separators.length !== headings.length
      || !separators.every((cell) => /^:?-{3,}:?$/.test(cell))) return null;

  const frame = element("div", "answer-table-wrap");
  frame.tabIndex = 0;
  frame.setAttribute("role", "region");
  frame.setAttribute("aria-label", "回答表格");
  const table = element("table", "answer-table");
  const head = element("thead");
  const body = element("tbody");
  const header = element("tr");
  headings.forEach((value) => {
    const cell = element("th");
    cell.scope = "col";
    appendInline(cell, value, refs, index);
    header.append(cell);
  });
  head.append(header);
  table.append(head, body);
  frame.append(table);

  let cursor = start + 2;
  for (; cursor < lines.length; cursor += 1) {
    const values = tableCells(lines[cursor]);
    if (values.length !== headings.length) break;
    const row = element("tr");
    values.forEach((value) => {
      const cell = element("td");
      appendInline(cell, value, refs, index);
      row.append(cell);
    });
    body.append(row);
  }
  return body.rows.length ? { frame, end: cursor - 1 } : null;
}

function modelBlock(answer, allowed, index) {
  const article = element("article", "model-answer");
  let section = article;
  let list;
  let led = false;
  const lines = answer.split(/\r?\n/);
  for (let cursor = 0; cursor < lines.length; cursor += 1) {
    const line = lines[cursor];
    const trimmed = line.trim();
    if (!trimmed || trimmed === "---") {
      // A blank line between numbered items should not restart the list.
      continue;
    }
    const fence = /^\x60{3,}([\w+-]*)$/.exec(trimmed);
    if (fence) {
      list = null;
      const code = [];
      for (cursor += 1; cursor < lines.length; cursor += 1) {
        if (/^\s*\x60{3,}\s*$/.test(lines[cursor])) break;
        code.push(lines[cursor]);
      }
      const pre = element("pre", "answer-code");
      pre.tabIndex = 0;
      pre.append(element("code", "", code.join("\n")));
      section.append(pre);
      continue;
    }
    const table = trimmed.includes("|") && readAnswerTable(lines, cursor, allowed, index);
    if (table) {
      list = null;
      section.append(table.frame);
      cursor = table.end;
      continue;
    }
    const displayMath = /^\\\[([\s\S]+)\\\]$/.exec(trimmed);
    if (displayMath) {
      list = null;
      section.append(mathNode(displayMath[1], true));
      continue;
    }
    const heading = /^#{1,6}\s+(.+)$/.exec(trimmed);
    if (heading) {
      list = null;
      const title = heading[1].trim().replace(/^\*\*(.+)\*\*$/, "$1");
      if (!led && /^(结论|核心结论|结论先行)[：:]?$/.test(title)) {
        section = element("section", "answer-lead");
        article.prepend(section);
        led = true;
      } else {
        section = article;
      }
      section.append(element("h3", "", title));
      continue;
    }
    const bullet = /^([-*]|\d+\.)\s+(.+)$/.exec(trimmed);
    if (bullet) {
      const listType = /\d/.test(bullet[1]) ? "ol" : "ul";
      if (!list || list.localName !== listType) {
        list = element(listType);
        section.append(list);
      }
      const item = element("li");
      appendInline(item, bullet[2], allowed, index);
      list.append(item);
      continue;
    }
    list = null;
    const inlineConclusion = !led && /^(?:\*\*)?(?:结论|核心结论|结论先行)[：:](?:\*\*)?\s*/.exec(trimmed);
    if (inlineConclusion) {
      const lead = element("section", "answer-lead");
      lead.append(element("h3", "", "结论"));
      const paragraph = element("p");
      appendInline(paragraph, trimmed.slice(inlineConclusion[0].length), allowed, index);
      lead.append(paragraph);
      article.prepend(lead);
      led = true;
      continue;
    }
    const paragraph = element("p");
    appendInline(paragraph, trimmed, allowed, index);
    section.append(paragraph);
  }
  if (!led) article.querySelector("p")?.classList.add("answer-opening");
  return article;
}

function methodCard(item, index, refs, lead) {
  const card = element("article", "result-entry");
  if (lead) {
    card.classList.add("answer-lead");
    card.append(element("p", "answer-lead-label", "最相关的方法"));
  }
  card.append(element("h3", "", item.method), element("p", "result-context", item.scenario));
  const fields = element("dl", "result-data");
  for (const [label, key] of METHOD_FIELDS) {
    fields.append(element("dt", "", label), element("dd", "", item[key]));
  }
  card.append(fields, citations([item.entry_id], index, refs));
  return card;
}

function relationIcon() {
  const namespace = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(namespace, "svg");
  icon.setAttribute("viewBox", "0 0 26 16");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(namespace, "path");
  path.setAttribute("d", "M2 8h20m-5-5 5 5-5 5");
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "1.5");
  icon.append(path);
  return icon;
}

function mappingCard(item, index, refs, lead) {
  const card = element("article", "result-entry");
  if (lead) {
    card.classList.add("answer-lead");
    card.append(element("p", "answer-lead-label", "最匹配的概念对齐"));
  }
  const diagram = element("div", "concept-map");
  diagram.setAttribute("role", "img");
  diagram.setAttribute("aria-label", item.source + " 对应 " + item.target);
  const arrow = element("span", "concept-arrow");
  arrow.append(relationIcon());
  diagram.append(
    element("span", "concept-node concept-source", item.source),
    arrow,
    element("span", "concept-node concept-target", item.target),
  );
  card.append(element("h3", "", item.relation), diagram, element("p", "", item.explanation),
    citations(item.entry_ids, index, refs));
  return card;
}

function countLinkedPapers(items, refs) {
  const groups = [];
  for (const item of items) {
    for (const paper of refs.get(item.entry_id)?.papers || []) {
      if (!paper.title || !paper.urls.length) continue;
      const title = paper.title.normalize("NFKC").replace(/\s*\((?:19|20)\d{2}\)$/, "")
        .toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
      const keys = new Set(title ? ["title:" + title] : []);
      for (const url of paper.urls) {
        const host = url.hostname.replace(/^www\./, "");
        const path = url.pathname.replace(/\/$/, "");
        if (host === "doi.org" || host === "dx.doi.org") {
          keys.add("doi:" + path.slice(1).toLowerCase().replace(/(arxiv\..+)v\d+$/, "$1"));
        } else if (host === "arxiv.org" && /^\/(abs|pdf)\//.test(path)) {
          keys.add("doi:10.48550/arxiv." + path.replace(/^\/(abs|pdf)\//, "")
            .replace(/(?:v\d+)?(?:\.pdf)?$/, "").toLowerCase());
        } else {
          keys.add(host + path + url.search);
        }
      }
      for (let i = groups.length - 1; i >= 0; i -= 1) {
        if (![...groups[i]].some((key) => keys.has(key))) continue;
        for (const key of groups[i]) keys.add(key);
        groups.splice(i, 1);
      }
      groups.push(keys);
    }
  }
  return groups.length;
}

function evidenceDrawer(items, index, refs, caseCode) {
  const evidence = element("details", "evidence");
  evidence.addEventListener("toggle", () => { if (evidence.open) checkCitationControls(evidence); });
  const papers = countLinkedPapers(items, refs);
  evidence.append(element("summary", "", `参考依据 · ${items.length} 条知识库记录`
    + (papers ? ` · ${papers} 篇文献` : "")));
  for (const item of items) {
    const entry = element("article", "reference");
    entry.id = sourceId(index, item.entry_id);
    entry.tabIndex = -1;
    const { papers, unassigned } = refs.get(item.entry_id);
    entry.append(element("span", "reference-id", item.entry_id));
    for (const paper of papers) {
      const source = element("div", "reference-paper");
      const heading = element("h3", "", paper.title || "文献来源");
      if (paper.urls.length === 1) {
        const anchor = element("a", "reference-title-link", heading.textContent);
        openReference(anchor, paper.urls[0]);
        anchor.setAttribute("aria-label", heading.textContent + "（新标签页）");
        heading.replaceChildren(anchor);
      }
      source.append(heading);
      if (paper.details) source.append(element("p", "", paper.details));
      if (paper.urls.length > 1) source.append(referenceLinkList(paper.urls));
      if (paper.title && paper.urls.length) {
        const year = paper.title.match(/\s*[（(]((?:19|20)\d{2})[）)]$/);
        const url = paper.urls.find((item) => item.hostname === "doi.org") || paper.urls[0];
        const authors = paper.details.match(/(?:^|\n)作者[：:]\s*([^\n]+)/)?.[1] || "";
        source.append(citationSaveControl({
          title: year ? paper.title.slice(0, year.index) : paper.title,
          year: year?.[1] || "", authors, url: url.href,
        }, caseCode));
      }
      entry.append(source);
    }
    if (unassigned.length) entry.append(referenceLinkList(unassigned));
    evidence.append(entry);
  }
  return evidence;
}

function referenceLinkList(urls) {
  const links = element("div", "reference-links");
  for (const [position, url] of urls.entries()) {
    const anchor = element("a", "", "原文链接 " + (position + 1));
    openReference(anchor, url);
    links.append(anchor);
  }
  return links;
}

function responseBasis(payload, scopeText, index, refs) {
  if (payload.source === "conversation" || payload.kind === "general") return null;
  const references = (payload.references || []).length;
  const external = (payload.external_sources || []).length;
  const files = payload.kind === "files" ? (payload.local_sources || []).length : 0;
  const period = literaturePeriod(payload);
  if (!references && !external && !files && !period) return null;
  const detail = element("details", "reply-basis");
  detail.append(element("summary", "", "本次检索"));
  const lines = element("ul");
  if (payload.context?.follow_up) lines.append(element("li", "", "沿用这条对话中关联的问题继续检索"));
  if (references) lines.append(element("li", "", scopeText + " · 知识库条目 " + references + " 条"));
  if (external) lines.append(element("li", "", (payload.kind === "library" ? "已采集文献摘要 " : "外部公开文献 ") + external + " 篇"));
  if (period) lines.append(element("li", "", "发表年份 " + period));
  if (files) lines.append(element("li", "", "按所选文件的摘录回答"));
  const focused = (payload.context?.focus_ids || []).filter((id) => refs.has(id));
  if (focused.length) {
    const focus = element("li", "reply-basis-focus");
    focus.append("沿用的条目 ", ...focused.map((id) => citation(id, index, refs)));
    lines.append(focus);
  }
  detail.append(lines);
  return detail;
}

function literaturePeriod(payload) {
  if (!Array.isArray(payload.year_range)) return "";
  const [start, end] = payload.year_range;
  if (start && end) return start === end ? `${start} 年` : `${start}–${end} 年`;
  if (start) return `${start} 年起`;
  return end ? `截至 ${end} 年` : "";
}

function localAlignmentOverview(payload) {
  const first = payload.results?.[0];
  if (payload.answer || !first?.source || !first.target || first.method) return "";
  const detail = payload.alignment_detail || {};
  const line = (value) => typeof value === "string" ? value.replace(/\s+/g, " ").trim() : "";
  const evidenceIds = new Set((payload.references || []).map((item) => item.entry_id));
  const citationsFor = (ids) => Array.isArray(ids)
    ? [...new Set(ids)].filter((id) => evidenceIds.has(id)).map((id) => ` [${id}]`).join("") : "";
  const firstCitations = citationsFor(first.entry_ids);
  const heading = line(detail.heading);
  const relation = line(first.relation);
  const fallbackHeading = `${line(first.source)} → ${line(first.target)}`;
  const lines = [`#### ${heading || fallbackHeading}`];
  const append = (text, citations = "") => {
    if (text) lines.push("", text + citations);
  };
  const explanation = line(detail.explanation) || line(first.explanation);
  const reason = line(detail.reason);
  append(explanation || relation, detail.rows?.length ? "" : firstCitations);
  if (!heading && relation && explanation && relation !== explanation) append(`**关系** ${relation}`);
  if (reason !== explanation) append(reason);

  const tableCell = (value) => line(value).replaceAll("|", "\\|");
  const rows = (Array.isArray(detail.rows) ? detail.rows : [])
    .filter((row) => line(row?.goal) && line(row?.task))
    .map((row) => `| ${tableCell(row.goal)} | ${tableCell(row.task)}${citationsFor(row.entry_ids)} | ${tableCell(row.output)} |`);
  if (rows.length) {
    lines.push("", "**对照表**", "", "| 研究目标 | 对应任务 | 典型输出 |", "| --- | --- | --- |", ...rows);
  }
  for (const [label, key] of [["具体例子", "example"], ["适用边界", "boundary"]]) {
    const text = line(detail[key]);
    if (text) {
      append(`**${label}**`);
      append(text);
    }
  }
  if (lines.length === 1 && firstCitations) append(`匹配条目${firstCitations}`);
  return lines.join("\n");
}

function localMethodOverview(payload) {
  const [first, ...others] = payload.results || [];
  if (payload.answer || !first?.method) return "";
  const line = (value) => String(value || "").replace(/\s+/g, " ").trim();
  const reference = (item) => item.entry_id ? ` [${item.entry_id}]` : "";
  const lines = [`#### ${line(first.method)}`];
  const used = new Set();
  const newText = (value) => {
    const text = line(value);
    const key = text.replace(/[。.!！?？]+$/, "");
    if (!key || used.has(key)) return "";
    used.add(key);
    return text;
  };
  const section = (title, contents) => {
    const paragraphs = contents.filter(Boolean);
    if (paragraphs.length) lines.push("", `**${title}**`, "", ...paragraphs);
  };
  const citedText = (value) => {
    const text = newText(value);
    return text ? text + reference(first) : "";
  };
  section("方法简介", [newText(first.definition)]);
  section("匹配依据", [citedText(first.rationale || first.scenario)]);

  const conditions = citedText(first.conditions);
  const steps = (Array.isArray(first.first_steps) ? first.first_steps : []).map(newText).filter(Boolean);
  section(steps.length ? "需要哪些数据，怎么开始" : "数据与适用条件", [
    conditions,
    ...steps.map((step, index) => `${index + 1}. ${step}`),
  ]);

  const limitations = citedText(first.limitations);
  const alternatives = [];
  const methods = new Set([line(first.method).toLowerCase()]);
  for (const item of others) {
    const name = line(item.method);
    const key = name.toLowerCase();
    if (!name || methods.has(key)) continue;
    methods.add(key);
    const detail = newText(item.conditions) || newText(item.scenario) || newText(item.rationale);
    alternatives.push(`- **${name}**${detail ? ` · ${detail}` : ""}${reference(item)}`);
    if (alternatives.length === 2) break;
  }
  section(limitations ? (alternatives.length ? "局限与备选" : "局限") : "备选方法",
    [limitations, ...alternatives], limitations ? first : null);
  if (lines.length === 1 && first.entry_id) lines.push("", `匹配条目${reference(first)}`);
  return lines.join("\n").trim();
}

function localReplyOverview(payload) {
  if (payload.background_only) return "";
  return localAlignmentOverview(payload) || (payload.guidance ? "" : localMethodOverview(payload));
}

function matchingResults(payload, index, refs, overview) {
  const renderCard = payload.mode === "method" ? methodCard : mappingCard;
  const results = element("div", "answer-matches");
  const shown = overview ? 1 : 0;
  const visible = payload.answer || overview || payload.background_only || payload.guidance ? [] : payload.results.slice(0, 2);
  const details = payload.results.slice(shown + visible.length);
  visible.forEach((item, position) => {
    results.append(renderCard(item, index, refs, position === 0));
  });
  if (details.length) {
    const fold = element("details", "match-details");
    const label = payload.answer || payload.guidance || payload.background_only ? "查看知识库条目"
      : overview && payload.mode === "method" ? "其他方法的完整条目"
      : overview ? "其他概念关系" : "其他匹配";
    fold.append(element("summary", "", label + " · " + details.length + " 条"));
    const list = element("div", "result-list");
    list.append(...details.map((item) => renderCard(item, index, refs)));
    fold.append(list);
    results.append(fold);
  }
  return results;
}

function greetingReply(turn) {
  if (!/^(?:你好|您好|嗨|哈[喽啰]|hi|hello|hey)[\s!！.。~～]*$/i.test(turn.question.trim())) return null;
  return {
    mode: turn.mode,
    source: "conversation",
    answer: "你好！我是 Fieldweave。你可以问我一个研究问题，我可以帮你找相关方法、对齐概念和查看文献依据",
    results: [],
    references: [],
  };
}

function distinctClaimProofs(claims, refs) {
  const seen = new Set();
  return (claims || []).filter((item) => {
    if (!item?.claim?.trim() || !item.quote?.trim() || !refs.has(item.source)) return false;
    const key = item.source + "\n" + item.quote.replace(/\s+/g, " ").trim();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function replyNotice(payload) {
  return payload.results?.length ? "" : payload.notice?.trim() || "";
}

function renderReply(turn, index, view) {
  const { heading, body, reply } = view;
  body.replaceChildren();
  const saved = turn.response;
  const payload = saved?.source === "local" && !saved.results.length ? (greetingReply(turn) || saved) : saved;
  reply.setAttribute("aria-busy", String(!payload && !turn.error));
  if (turn.error) {
    heading.textContent = "查询未完成";
    body.append(element("p", "notice", statusText(turn.error)));
    const retry = element("button", "secondary-button", "填回输入框");
    retry.type = "button";
    retry.addEventListener("click", () => fillQuestion(turn.question, turn.caseCode));
    body.append(retry);
    return;
  }
  if (!payload) {
    heading.textContent = "科研助手";
    const progress = element("p", "reply-progress",
      modelConfigured ? "正在处理问题并核对可用资料…" : "正在查找可用资料…");
    const dots = element("span", "progress-dots");
    dots.setAttribute("aria-hidden", "true");
    dots.append(element("i"), element("i"), element("i"));
    progress.prepend(dots);
    body.append(progress);
    return;
  }
  heading.textContent = payload.kind === "library" ? "已采集文献"
    : payload.kind === "insufficient" ? "证据不足"
    : payload.kind === "external"
    ? (payload.answer && !payload.list_only ? "外部文献回答" : "公开文献")
    : payload.kind === "files" ? "文件问答"
      : payload.background_only ? (payload.guidance ? "科研助手" : "知识库依据")
      : (payload.kind !== "general" && payload.source === "local" ? "知识库回答" : "科研助手");
  const modeLabel = (MODES[payload.mode] || MODES[turn.mode] || {}).label || "问答";
  const scopeText = payload.kind === "files" ? "所选文件" : payload.kind === "library" ? "已采集文献" : payload.kind === "external"
    ? "公开文献 · 外部检索"
    : (payload.kind === "general" || payload.source === "conversation"
      ? "对话"
      : (cases.find((item) => item.code === payload.retrieval_case)?.label || turn.caseLabel) + " · " + modeLabel);
  view.user.title = scopeText;
  view.label.title = scopeText;
  const refs = new Map(payload.references.map((item) => [item.entry_id, referenceDetails(item)]));
  for (const source of payload.external_sources || []) {
    const sourceUrl = referenceUrl(source.url);
    refs.set(source.id, {
      urls: sourceUrl ? [sourceUrl] : [],
      text: [source.title, source.authors, source.year, source.venue, source.doi]
        .filter(Boolean).join(" · "),
    });
  }
  for (const source of payload.local_sources || []) {
    if (source.citation_id) refs.set(source.citation_id, { urls: [], text: source.name });
  }
  const overview = localReplyOverview(payload);
  if (payload.answer || overview) {
    body.append(modelBlock(payload.answer || overview, refs, index));
  }
  if (payload.guidance) {
    const label = element("p");
    label.append(element("strong", "", "条件式建议"));
    body.append(label, modelBlock(payload.guidance, new Map(), index));
  }
  const checkedClaims = distinctClaimProofs(payload.verification?.claims || payload.verification?.partial_claims, refs);
  if (checkedClaims.length) {
    const proofs = element("details", "local-sources");
    proofs.append(element("summary", "", "结论对应的证据片段"));
    for (const item of checkedClaims) {
      const proof = element("article", "local-source");
      const label = element("p", "", item.claim + " ");
      if (refs.has(item.source)) label.append(citation(item.source, index, refs));
      proof.append(label, element("blockquote", "", item.quote));
      proofs.append(proof);
    }
    body.append(proofs);
  }
  const basis = responseBasis(payload, scopeText, index, refs);
  if (basis) body.append(basis);
  if (payload.results.length && (!overview || payload.results.length > 1)) {
    body.append(matchingResults(payload, index, refs, overview));
  }
  const notice = replyNotice(payload);
  if (notice) body.append(element("p", "reply-note", statusText(notice)));
  const citationCase = payload.retrieval_case || turn.caseCode;
  if (payload.references.length) body.append(evidenceDrawer(payload.references, index, refs, citationCase));
  if (payload.external_sources?.length) body.append(externalSources(payload.external_sources, index, {
    open: !payload.answer, library: payload.kind === "library", listOnly: payload.list_only, caseCode: citationCase,
  }));
  if (payload.local_sources?.length) body.append(localSources(payload.local_sources, index, payload.kind === "files"));
  if (payload.published_sources?.length) body.append(publishedSources(payload.published_sources, payload.retrieval_case || turn.caseCode));
  if (payload.source !== "conversation") body.append(replyActions(turn, payload, index));
}

function plainReply(payload) {
  if ((payload.answer && !payload.list_only) || payload.guidance) {
    return [payload.answer, payload.guidance && "条件式建议\n" + payload.guidance].filter(Boolean).join("\n\n");
  }
  const lines = [];
  const overview = localReplyOverview(payload);
  if (payload.answer || overview) lines.push(payload.answer || overview, "");
  const notice = replyNotice(payload);
  if (notice) lines.push(notice);
  const results = payload.results || [];
  const additional = overview ? (payload.mode === "concept" ? results.slice(1) : []) : results;
  for (const item of additional) {
    if (item.method) {
      lines.push("方法：" + item.method);
      for (const [label, key] of [["研究场景", "scenario"], ...METHOD_FIELDS]) {
        if (item[key]) lines.push(label + "：" + item[key]);
      }
    } else {
      lines.push(item.source + " → " + item.target, item.explanation || "");
    }
    lines.push("");
  }
  for (const item of payload.references || []) lines.push("[" + item.entry_id + "] " + item.text);
  for (const item of payload.external_sources || []) {
    const row = payload.list_only && payload.answer
      ? [`[${item.id}]`, item.venue, item.doi, referenceUrl(item.url)?.href]
      : [item.title, item.year, referenceUrl(item.url)?.href];
    lines.push(row.filter(Boolean).join(" · "));
  }
  for (const item of payload.local_sources || []) {
    if (item.citation_id) lines.push(`[${item.citation_id}] ${item.name}\n${item.excerpt}`);
  }
  return lines.join("\n").trim();
}

function announce(message) {
  byId("turn-updates").textContent = message;
}

async function copyToClipboard(text, host = document.body) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch {
      // Fall through to execCommand when the browser denies the async API.
    }
  }
  const area = element("textarea");
  const focused = document.activeElement;
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.top = "-1000px";
  area.style.left = "0";
  host.append(area);
  area.focus();
  area.select();
  area.setSelectionRange(0, text.length);
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } finally {
    area.remove();
    if (focused?.isConnected) focused.focus({ preventScroll: true });
  }
  if (!copied) throw new Error("复制失败");
}

const COPY_ICON = ["M9 9h10v10H9z", "M5 15V5h10"];
const CHECK_ICON = ["m5 12 4 4L19 6"];
const REFRESH_ICON = ["M21 12a9 9 0 1 1-2.64-6.36", "M21 3v6h-6"];
const EDIT_ICON = ["m14 6 4 4", "M5 19l4.2-.8L19 8.4a2.4 2.4 0 0 0-3.4-3.4L5.8 14.8 5 19Z"];
const ICON_NS = "http://www.w3.org/2000/svg";

function iconSvg(paths) {
  const svg = document.createElementNS(ICON_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  for (const d of paths) {
    const path = document.createElementNS(ICON_NS, "path");
    path.setAttribute("d", d);
    svg.append(path);
  }
  return svg;
}

function iconAction(label, paths, handler) {
  const node = button("turn-action", null, handler);
  node.append(iconSvg(paths));
  node.setAttribute("aria-label", label);
  node.title = label;
  return node;
}

function setActionLabel(node, label, paths) {
  node.replaceChildren(iconSvg(paths));
  node.setAttribute("aria-label", label);
  node.title = label;
}

function flashAction(node, label, paths, message, success = true) {
  setActionLabel(node, message, success ? CHECK_ICON : paths);
  node.dataset.feedback = success ? "success" : "error";
  const feedback = element("span", "turn-feedback", message);
  feedback.dataset.kind = node.dataset.feedback;
  feedback.setAttribute("aria-hidden", "true");
  node.parentElement.querySelector(".turn-feedback")?.remove();
  node.parentElement.append(feedback);
  setTimeout(() => {
    delete node.dataset.feedback;
    feedback.remove();
    setActionLabel(node, label, paths);
  }, 2100);
}

let editingIndex = null;

function copyAction(text, label, success) {
  let copying = false;
  const node = iconAction(label, COPY_ICON, async () => {
    if (copying || node.dataset.feedback) return;
    copying = true;
    try {
      await copyToClipboard(text);
      flashAction(node, label, COPY_ICON, "已复制");
      announce(success);
    } catch {
      flashAction(node, label, COPY_ICON, "复制失败", false);
      announce("复制失败，请重试");
    } finally {
      copying = false;
    }
  });
  return node;
}

function userActions(turn, index) {
  const actions = element("div", "user-actions");
  actions.append(
    copyAction(turn.question, "复制问题", "问题已复制"),
    iconAction("编辑问题", EDIT_ICON, () => beginEditTurn(index)),
  );
  return actions;
}

function replyActions(turn, payload, index) {
  const actions = element("div", "turn-actions");
  const label = "导出本轮 Markdown";
  const download = iconAction(label, SIDEBAR_ICONS.download, () => {
    if (download.dataset.feedback) return;
    downloadMarkdown(turn.question, markdownForTurn(turn, "#") + "\n");
    flashAction(download, label, SIDEBAR_ICONS.download, "已导出");
    announce("本轮问答与证据已导出");
  });
  actions.append(
    copyAction(plainReply(payload), "复制回答", "回答已复制"),
    download,
    iconAction("重新生成", REFRESH_ICON, () => regenerateTurn(index)),
  );
  return actions;
}

async function rewindAndAsk(index, text, caseCode) {
  if (!ready || busy || loading || !active.id) return false;
  const id = active.id;
  const title = active.title;
  const fileId = active.turns[index]?.response?.local_sources?.find((item) => item.citation_id)?.id || "";
  setBusy(true);
  let prepared = false;
  try {
    if (pendingTurns.get(id)?.length) {
      try {
        active = await savePendingTurns(id);
      } catch {
        note("有回答还未写入本地记录，请稍后重试");
        return false;
      }
    }
    const { chat } = await request(`${API}/chats/${id}/truncate`, { keep: index });
    if (chat.title === "新对话") chat.title = title;
    active = chat;
    rememberChat(chat);
    renderTranscript();
    prepared = true;
  } catch (error) {
    note(error.status === 404 && error.message.includes("工作台接口")
      ? "这个操作需要重启本地服务后生效。请关闭启动窗口并重新启动（Windows：Start.cmd；macOS：Start.command），然后按 Ctrl+F5。"
      : error.message);
    renderTranscript();
  } finally {
    setBusy(false);
  }
  if (prepared) await askQuestion(text, caseCode, { clearInput: false, fileId });
  return prepared;
}

async function regenerateTurn(index) {
  const turn = active.turns[index];
  if (!turn) return;
  if (index < active.turns.length - 1) announce("正在重新生成这一轮，其后的回答会被移除");
  await rewindAndAsk(index, turn.question, turn.caseCode);
}

function cancelEditTurn() {
  if (editingIndex === null) return;
  editingIndex = null;
  const top = viewport.scrollTop;
  renderTranscript();
  viewport.scrollTop = top;
}

function beginEditTurn(index) {
  if (!ready || busy || !active.id) return;
  if (editingIndex !== null) cancelEditTurn();
  const turn = active.turns[index];
  const node = transcript.children[index];
  const message = node?.querySelector(".user-message");
  const text = message?.querySelector(".user-text");
  if (!turn || !message || !text) return;
  editingIndex = index;
  message.classList.add("is-editing");
  text.hidden = true;
  const userActionsNode = message.querySelector(".user-actions");
  if (userActionsNode) userActionsNode.hidden = true;
  const editor = element("textarea", "edit-question");
  editor.value = turn.question;
  editor.maxLength = 600;
  editor.rows = 2;
  editor.setAttribute("aria-label", "编辑问题");
  const save = button("primary-button", "保存并重新生成", () => saveEditedTurn(index, editor, save));
  const cancel = button("secondary-button", "取消", cancelEditTurn);
  cancel.classList.add("edit-cancel");
  const actions = element("div", "edit-actions");
  actions.append(save, cancel);
  message.append(editor);
  if (index < active.turns.length - 1) {
    message.append(element("p", "edit-hint", "保存后会重新生成这一轮，并移除其后的回答。"));
  }
  message.append(actions);
  editor.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      cancelEditTurn();
      return;
    }
    if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    if (!save.disabled) save.click();
  });
  editor.focus();
  editor.setSelectionRange(editor.value.length, editor.value.length);
  scrollToTurn(node);
}

async function saveEditedTurn(index, editor, saveButton) {
  if (editingIndex !== index) return;
  const value = editor.value.trim();
  if (!value) {
    editor.focus();
    return;
  }
  if (!ready || busy || !active.id) return;
  const turn = active.turns[index];
  if (!turn) return;
  editingIndex = null;
  const cancelButton = saveButton.parentElement?.querySelector(".edit-cancel");
  editor.disabled = true;
  saveButton.disabled = true;
  if (cancelButton) cancelButton.disabled = true;
  saveButton.textContent = "正在重新生成…";
  const prepared = await rewindAndAsk(index, value, turn.caseCode);
  if (!prepared && editor.isConnected) {
    editingIndex = index;
    editor.disabled = false;
    saveButton.disabled = false;
    if (cancelButton) cancelButton.disabled = false;
    saveButton.textContent = "保存并重新生成";
  }
}

function localSources(sources, index, open = false) {
  const drawer = element("details", "local-sources");
  drawer.open = open;
  drawer.append(element("summary", "", "本地资料摘录 · " + sources.length + " 份"));
  for (const source of sources) {
    const entry = element("article", "local-source");
    if (source.citation_id) {
      entry.id = sourceId(index, source.citation_id);
      entry.tabIndex = -1;
    }
    const name = source.citation_id ? `[${source.citation_id}] ${source.name}` : source.name;
    const actions = element("div", "source-actions");
    actions.append(button("file-action", name, () => openFiles(source.id)));
    if (source.citation_id) actions.append(button("file-action file-follow-up", "继续问这份文件", () => {
      const picker = byId("answer-file");
      if (picker.disabled) return;
      if (![...picker.options].some((option) => option.value === source.id)) {
        note("这份文件已不在当前聊天或项目中，可以重新上传");
        return;
      }
      picker.value = source.id;
      updateFileAnswerHint();
      question.focus();
    }));
    entry.append(actions, element("p", "file-excerpt", source.excerpt));
    drawer.append(entry);
  }
  return drawer;
}

function publishedSources(sources, caseCode) {
  const drawer = element("details", "local-sources");
  drawer.append(element("summary", "", "相关采集文献 · " + sources.length + " 篇"));
  for (const source of sources) {
    const entry = element("article", "local-source");
    entry.append(button("literature-link", source.title, () => openLiterature(caseCode, source.id)),
      element("p", "", [source.provider, source.year, source.doi].filter(Boolean).join(" · ")));
    drawer.append(entry);
  }
  return drawer;
}

function externalSources(sources, index, { open = false, library = false, listOnly = false, caseCode = "" } = {}) {
  const drawer = element("details", "local-sources external-sources");
  drawer.addEventListener("toggle", () => { if (drawer.open) checkCitationControls(drawer); });
  drawer.open = open;
  const label = library ? "已采集文献摘要" : listOnly ? "文献详情与原文" : "外部文献检索";
  drawer.append(element("summary", "", label + " · " + sources.length + " 篇"));
  for (const source of sources) {
    const entry = element("article", "local-source");
    entry.id = sourceId(index, source.id);
    entry.tabIndex = -1;
    const url = referenceUrl(source.url);
    const title = element(url ? "a" : "strong", url ? "literature-link" : "", source.title);
    if (url) openReference(title, url);
    entry.append(title,
      element("p", "",
        [source.provider, source.year, source.venue, source.doi]
          .filter(Boolean).join(" · ")));
    if (source.abstract) {
      entry.append(element("p", "external-abstract", source.abstract));
    } else {
      entry.append(element("p", "", "仅书目信息 · 可打开原文"));
    }
    if (source.title && (url || source.doi)) {
      entry.append(citationSaveControl({ ...source, year: String(source.year || ""), url: url?.href || "" }, caseCode));
    }
    drawer.append(entry);
  }
  return drawer;
}

function turnView(turn, index) {
  const node = element("article", "turn");
  const user = element("div", "user-message");
  const userLabel = element("div", "user-label");
  const initialScope = turn.mode === "auto"
    ? "自动"
    : turn.caseLabel + " · " + (MODES[turn.mode]?.label || "问答");
  user.title = initialScope;
  userLabel.title = initialScope;
  userLabel.append(element("strong", "", "你"));
  user.append(userLabel, element("p", "user-text", turn.question), userActions(turn, index));
  const reply = element("section", "reply");
  const title = element("header", "reply-title");
  const mark = element("span", "reply-mark");
  mark.append(byId("reply-mark").content.cloneNode(true));
  const heading = element("h2");
  const body = element("div", "reply-body");
  title.append(mark, heading);
  reply.append(title, body);
  node.append(user, reply);
  const view = { node, heading, body, reply, user, label: userLabel };
  renderReply(turn, index, view);
  return view;
}



async function askQuestion(text, caseCode = active.case_code, { clearInput = true, fileId = "" } = {}) {
  const item = cases.find((entry) => entry.code === caseCode) || currentCase();
  const value = (text || "").trim();
  if (!ready || busy || loading || modelPending || !item || !value) return;
  const turn = { question: value, caseCode: item.code, caseLabel: item.label, mode: "auto" };
  note();
  if (document.activeElement === submit) question.focus({ preventScroll: true });
  loading = true;
  updateControls();
  let id = active.id;
  try {
    if (!id) {
      setBusy(true);
      try {
        id = await ensureActiveChat();
      } finally {
        setBusy(false);
      }
    }
    const index = active.turns.length;
    active.turns.push(turn);
    if (clearInput) question.value = "";
    if (fileId) {
      byId("answer-file").value = "";
      updateFileAnswerHint();
    }
    const generation = { turn, index, title: active.title, view: turnView(turn, index) };
    inFlightTurns.set(id, generation);
    transcript.append(generation.view.node);
    updateControls();
    updatePane();
    scrollToTurn(generation.view.node);
    announce("正在查找可用资料");

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), modelConfigured ? 195000 : 55000);
    try {
      turn.response = (!fileId && greetingReply(turn)) || await request(
        "/api/ask", { case: turn.caseCode, mode: turn.mode, question: value, chat_id: id,
          ...(fileId ? { file_id: fileId } : {}) }, controller.signal,
      );
    } catch (error) {
      turn.error = error.name === "AbortError" ? "等待超时，可以把问题填回输入框后重试"
        : error instanceof TypeError ? "无法连接本地服务，请确认启动程序仍在运行" : error.message;
    } finally {
      clearTimeout(timeout);
    }
    const view = generation.view;
    const visible = active.id === id && view.node.isConnected;
    const following = visible && viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 32;
    if (visible) {
      renderReply(turn, index, view);
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
        view.body.classList.add("reply-arrived");
        view.body.addEventListener("animationend", () => view.body.classList.remove("reply-arrived"), { once: true });
      }
      announce(turn.error || (turn.response.answer ? "回答已就绪" :
        (turn.response.external_sources?.length || turn.response.local_sources?.length || turn.response.results.length)
          ? "资料已就绪" : turn.response.notice || "没有找到可用资料"));
    }
    if (following && view.reply.getBoundingClientRect().bottom > viewport.getBoundingClientRect().bottom) {
      scrollToTurn(view.node);
    }
    const queue = pendingTurns.get(id) || [];
    queue.push({ turn, turn_id: crypto.randomUUID(), case_code: turn.caseCode, mode: turn.mode });
    pendingTurns.set(id, queue);
    try {
      const saved = await savePendingTurns(id);
      generation.saved = saved;
      if (saved && active.id === id) {
        const showingTurn = active.turns[index] === turn;
        active = saved;
        if (!showingTurn) renderTranscript();
        paintWorkspace();
      } else if (saved) {
        renderSidebar();
      }
    } catch {
      if (active.id === id) note("这条回答暂未保存，重新打开这条对话时会尝试保存");
    }
    saveTab();
  } catch (error) {
    note(error.message);
  } finally {
    inFlightTurns.delete(id);
    loading = false;
    updateControls();
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  askQuestion(question.value, active.case_code, { fileId: byId("answer-file").value });
});

let composing = false;
let enterInComposition = false;

question.addEventListener("compositionstart", () => {
  composing = true;
  enterInComposition = false;
});
question.addEventListener("compositionend", () => {
  composing = false;
  if (!enterInComposition) return;
  enterInComposition = false;
  // Some IMEs leave a line break behind when Enter confirms a candidate.
  requestAnimationFrame(() => {
    if (question.value.endsWith("\n")) {
      question.value = question.value.replace(/\n+$/, "");
      updateInput();
    }
  });
});
question.addEventListener("input", updateInput);
question.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  if (event.isComposing || composing || event.keyCode === 229) {
    if (!event.shiftKey) enterInComposition = true;
    return;
  }
  if (event.defaultPrevented || event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return;
  event.preventDefault();
  if (!event.repeat && !submit.disabled) form.requestSubmit(submit);
});
