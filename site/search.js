const search = document.querySelector("#search");
const sortOrder = document.querySelector("#sort-order");
const resultCount = document.querySelector("#result-count");
const emptySearch = document.querySelector("#empty-search");
const collator = new Intl.Collator("ja", {numeric: true, sensitivity: "base"});
const segmenter = typeof Intl.Segmenter === "function"
  ? new Intl.Segmenter("ja", {granularity: "grapheme"})
  : null;

function normalize(value) {
  return value.normalize("NFKC").toLowerCase();
}

function indexDescription(element) {
  if (!element) return null;
  const text = element.textContent;
  return {element, text, marked: false, ...indexText(text)};
}

function indexText(text) {
  const positions = [];
  const segments = segmenter?.segment(text) ?? Array.from(text, (segment) => ({segment}));
  let index = 0;
  for (const {segment} of segments) {
    const range = [index, index + segment.length];
    const length = normalize(segment).length;
    for (let i = 0; i < length; i++) positions.push(range);
    index += segment.length;
  }
  return {positions, normalized: normalize(text)};
}

function matchRanges({normalized, positions}, terms) {
  const ranges = [];
  for (const term of terms) {
    for (let match = normalized.indexOf(term); match !== -1; match = normalized.indexOf(term, match + 1)) {
      ranges.push([positions[match][0], positions[match + term.length - 1][1]]);
    }
  }
  return ranges.sort(([left], [right]) => left - right);
}

function markDescription(description, terms) {
  if (!description) return;
  const {element, text} = description;
  const ranges = matchRanges(description, terms);
  if (!ranges.length) {
    if (description.marked) element.textContent = text;
    description.marked = false;
    return;
  }

  element.replaceChildren(markedText(text, ranges));
  description.marked = true;
}

function markedText(text, ranges) {
  const content = document.createDocumentFragment();
  let cursor = 0;
  let mark = null;
  for (const [start, end] of ranges) {
    if (mark && start < cursor) {
      mark.textContent += text.slice(cursor, Math.max(cursor, end));
      cursor = Math.max(cursor, end);
      continue;
    }
    mark = document.createElement("mark");
    mark.textContent = text.slice(start, end);
    content.append(text.slice(cursor, start), mark);
    cursor = end;
  }
  content.append(text.slice(cursor));
  return content;
}

function markReadme(entry, terms) {
  for (const {node, wrapper} of entry.readmeMarks) wrapper.replaceWith(node);
  entry.readmeMarks = [];
  if (!entry.readme?.open || !terms.length) return;

  const content = entry.readme.querySelector(".readme-content");
  if (!content || !terms.some((term) => entry.readmeText.includes(term))) return;
  const ranges = matchRanges(indexText(content.textContent), terms);
  const walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);

  let offset = 0;
  let firstRange = 0;
  for (const node of nodes) {
    const end = offset + node.length;
    while (firstRange < ranges.length && ranges[firstRange][1] <= offset) firstRange++;
    const local = [];
    for (let i = firstRange; i < ranges.length && ranges[i][0] < end; i++) {
      const [start, stop] = ranges[i];
      if (stop > offset) local.push([Math.max(0, start - offset), Math.min(node.length, stop - offset)]);
    }
    if (local.length && node.length) {
      const wrapper = document.createElement("span");
      wrapper.append(markedText(node.data, local));
      node.replaceWith(wrapper);
      entry.readmeMarks.push({node, wrapper});
    }
    offset = end;
  }
}

const sections = [...document.querySelectorAll(".organization")].map((section) => {
  const navLink = document.querySelector(`a[href="#${section.id}"]`);
  const list = section.querySelector(".tool-list");
  const tools = [...list.querySelectorAll(".tool")].map((tool) => {
    const history = tool.querySelector(".release-history");
    const versions = [...(history?.querySelectorAll(".version-row") ?? [])].map((row) => ({
      row,
      tag: normalize(row.querySelector("code").textContent),
    }));
    const entry = {
      tool,
      history,
      versions,
      name: tool.dataset.name,
      keywords: normalize(tool.dataset.search),
      description: indexDescription(tool.querySelector(".about-description")),
      readmeText: normalize(tool.querySelector(".readme-content")?.textContent ?? ""),
      readmeMatch: tool.querySelector(".readme-match"),
      readme: tool.querySelector("details.readme"),
      readmeMarks: [],
      readmeTerms: [],
      openedBySearch: false,
    };
    entry.readme?.addEventListener("toggle", () => markReadme(entry, entry.readmeTerms));
    return entry;
  });
  return {
    section,
    navLink,
    list,
    tools,
    sectionCount: section.querySelector("[data-section-count]"),
    navCount: navLink.querySelector("[data-count]"),
  };
});

function filterTools() {
  const terms = normalize(search.value).trim().split(/\s+/).filter(Boolean);
  let total = 0;
  for (const {section, navLink, tools, sectionCount, navCount} of sections) {
    let count = 0;
    for (const entry of tools) {
      const {tool, history, versions, keywords, readmeText, readmeMatch} = entry;
      const detailTerms = terms.filter((term) => !keywords.includes(term));
      const visible = detailTerms.every((term) =>
        readmeText.includes(term) || versions.some(({tag}) => tag.includes(term)),
      );
      tool.hidden = !visible;
      count += Number(visible);
      markDescription(entry.description, visible ? terms : []);
      entry.readmeTerms = visible ? terms : [];
      if (entry.readmeMatch) markReadme(entry, entry.readmeTerms);
      if (readmeMatch) {
        readmeMatch.hidden = !(visible && detailTerms.some((term) => readmeText.includes(term)));
      }

      if (history) {
        let matchingHistory = false;
        for (const {row, tag} of versions) {
          const match = visible && detailTerms.some((term) => tag.includes(term));
          row.classList.toggle("version-match", match);
          matchingHistory ||= match;
        }
        if (matchingHistory && !history.open) {
          history.open = true;
          entry.openedBySearch = true;
        } else if (!matchingHistory && entry.openedBySearch) {
          history.open = false;
          entry.openedBySearch = false;
        }
      }
    }
    section.hidden = terms.length > 0 && count === 0;
    navLink.parentElement.hidden = section.hidden;
    sectionCount.textContent = `${count}件`;
    navCount.textContent = count;
    total += count;
  }
  resultCount.textContent = `${total}件のツール`;
  emptySearch.hidden = terms.length === 0 || total > 0;
  updateCurrentOrganization();
}

function reorderTools() {
  for (const {list, tools} of sections) {
    const sorted = sortOrder.value === "name"
      ? [...tools].sort((left, right) => collator.compare(left.name, right.name))
      : tools;
    list.append(...sorted.map(({tool}) => tool));
  }
}

function updateCurrentOrganization() {
  const visible = sections.filter(({section}) => !section.hidden);
  const current = visible.slice().reverse().find(({section}) => section.getBoundingClientRect().top <= 96) ?? visible[0];
  for (const entry of sections) {
    if (entry === current) entry.navLink.setAttribute("aria-current", "location");
    else entry.navLink.removeAttribute("aria-current");
  }
}

const initialQuery = new URL(location.href).searchParams.get("q");
if (initialQuery !== null) search.value = initialQuery;
function applyQuery() {
  filterTools();
  if (!["http:", "https:"].includes(location.protocol)) return;
  const url = new URL(location.href);
  if (search.value.trim()) url.searchParams.set("q", search.value.trim());
  else url.searchParams.delete("q");
  if (url.href !== location.href) window.history.replaceState(null, "", url);
}
document.querySelector("#catalog-controls").addEventListener("submit", (event) => {
  event.preventDefault();
  applyQuery();
});
search.addEventListener("input", applyQuery);
sortOrder.addEventListener("change", reorderTools);
document.querySelector("#clear-search").addEventListener("click", () => {
  search.value = "";
  applyQuery();
  search.focus();
});
let scrollFrame;
window.addEventListener("scroll", () => {
  if (scrollFrame) return;
  scrollFrame = requestAnimationFrame(() => {
    updateCurrentOrganization();
    scrollFrame = null;
  });
}, {passive: true});
reorderTools();
filterTools();
