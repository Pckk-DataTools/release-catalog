const search = document.querySelector("#search");
const sections = [...document.querySelectorAll(".organization")].map((section) => ({
  section,
  tools: [...section.querySelectorAll(".tool")],
}));
const emptySearch = document.querySelector("#empty-search");

function normalize(value) {
  return value.normalize("NFKC").toLowerCase();
}

function filterTools() {
  const terms = normalize(search.value).trim().split(/\s+/).filter(Boolean);
  let matches = 0;
  for (const {section, tools} of sections) {
    let sectionMatches = 0;
    for (const tool of tools) {
      const text = normalize(tool.dataset.search);
      const visible = terms.every((term) => text.includes(term));
      tool.hidden = !visible;
      sectionMatches += Number(visible);
    }
    section.hidden = terms.length > 0 && sectionMatches === 0;
    matches += sectionMatches;
  }
  emptySearch.hidden = terms.length === 0 || matches > 0;
}

document.querySelector("#search-box").hidden = false;
search.addEventListener("input", filterTools);
window.addEventListener("hashchange", () => {
  search.value = "";
  filterTools();
});
document.querySelector("nav").addEventListener("click", (event) => {
  if (event.target.closest("a")) {
    search.value = "";
    filterTools();
  }
});
filterTools();
