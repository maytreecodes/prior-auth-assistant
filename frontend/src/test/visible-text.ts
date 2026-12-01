// Task 24: what a person can actually read on screen. Text inside a closed <details> (other than
// its <summary>), a `hidden` element or a display:none / visibility:hidden element doesn't count.
// Attributes (title tooltips, aria-labels, hrefs) are never text, so they don't count either.

function hiddenByAncestor(node: Node): boolean {
  let child: Node = node;
  let el = node.parentElement;
  while (el) {
    if (el.hidden || el.tagName === "SCRIPT" || el.tagName === "STYLE" || el.tagName === "TEMPLATE") return true;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden") return true;
    if (el.tagName === "DETAILS" && !(el as HTMLDetailsElement).open) {
      const inSummary = child instanceof Element && child.tagName === "SUMMARY";
      if (!inSummary) return true;
    }
    child = el;
    el = el.parentElement;
  }
  return false;
}

/** Every visible text node under `root`, joined with spaces. */
export function visibleText(root: HTMLElement = document.body): string {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const parts: string[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.textContent?.trim();
    if (text && !hiddenByAncestor(node)) parts.push(text);
  }
  return parts.join(" ");
}

/** Developer references that must never be visible outside the Order & chart and Logs tabs. */
export const DEVELOPER_TEXT: [string, RegExp][] = [
  ["a case ID", /case-[0-9a-f]/],
  ["a UUID (patient ID)", /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i],
  ["a FHIR resource reference", /DocumentReference\//],
  ["a FHIR field path", /attachment\.data/],
  ["a policy document ID", /\baetna-cpb-\d+\b|\baetna-precert-list\b|\buhc-injectable-chemo-pa\b|\buhc-oncology-medication\b|\bfda-label-bevacizumab\b/],
];

/** The developer references found in `text`, by name, with the matched text. */
export function developerReferences(text: string): string[] {
  return DEVELOPER_TEXT.flatMap(([name, pattern]) => {
    const match = pattern.exec(text);
    return match ? [`${name}: "${match[0]}"`] : [];
  });
}
