const search = document.querySelector("#search");
const sortOrder = document.querySelector("#sort-order");
const resultCount = document.querySelector("#result-count");
const emptySearch = document.querySelector("#empty-search");
const collator = new Intl.Collator("ja", {numeric: true, sensitivity: "base"});

function normalize(value) {
  return value.normalize("NFKC").toLowerCase();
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
    return {
      tool,
      history,
      versions,
      name: tool.dataset.name,
      keywords: normalize(tool.dataset.search),
      readmeText: normalize(tool.querySelector(".readme-content")?.textContent ?? ""),
      readmeMatch: tool.querySelector(".readme-match"),
      openedBySearch: false,
    };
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
  const current = visible.findLast(({section}) => section.getBoundingClientRect().top <= 96) ?? visible[0];
  for (const entry of sections) {
    if (entry === current) entry.navLink.setAttribute("aria-current", "location");
    else entry.navLink.removeAttribute("aria-current");
  }
}

document.querySelector("#catalog-controls").hidden = false;
search.addEventListener("input", filterTools);
sortOrder.addEventListener("change", reorderTools);
document.querySelector("#clear-search").addEventListener("click", () => {
  search.value = "";
  filterTools();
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
