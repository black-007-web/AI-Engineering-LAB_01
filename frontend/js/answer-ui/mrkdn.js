
function inline(parent, source) {
  const pattern =
    /(`[^`]+`|\*\*[^*]+\*\*|~~[^~]+~~|\*[^*]+\*)/g;

  let position = 0;

  for (const match of source.matchAll(pattern)) {
    const index = match.index;
    const value = match[0];

    if (index > position) {
      parent.append(
        document.createTextNode(source.slice(position, index))
      );
    }

    let element;

    if (value.startsWith("`")) {
      element = document.createElement("code");
      element.textContent = value.slice(1, -1);
    } else if (value.startsWith("**")) {
      element = document.createElement("strong");
      element.textContent = value.slice(2, -2);
    } else if (value.startsWith("~~")) {
      element = document.createElement("del");
      element.textContent = value.slice(2, -2);
    } else {
      element = document.createElement("em");
      element.textContent = value.slice(1, -1);
    }

    parent.append(element);
    position = index + value.length;
  }

  if (position < source.length) {
    parent.append(
      document.createTextNode(source.slice(position))
    );
  }
}

function splitTableRow(line) {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map(cell => cell.trim());
}

function isTableSeparator(line) {
  return /^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?$/
    .test(line);
}

export function renderMarkdown(source) {
  const root = document.createElement("div");
  root.className = "ans md";

  const lines = String(source ?? "")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .split("\n");

  let i = 0;

  while (i < lines.length) {
    const line = lines[i].trim();

    if (!line) {
      i++;
      continue;
    }

    // Fenced code blocks
    if (line.startsWith("```")) {
      const language = line.slice(3).trim();
      const pre = document.createElement("pre");
      const code = document.createElement("code");

      if (language) {
        code.dataset.language = language;
      }

      const codeLines = [];
      i++;

      while (
        i < lines.length &&
        !lines[i].trim().startsWith("```")
      ) {
        codeLines.push(lines[i]);
        i++;
      }

      if (i < lines.length) i++;

      code.textContent = codeLines.join("\n");
      pre.append(code);
      root.append(pre);
      continue;
    }

    // Headings
    const heading = line.match(/^(#{1,4})\s+(.+)$/);

    if (heading) {
      const element = document.createElement(
        `h${heading[1].length}`
      );

      inline(element, heading[2]);
      root.append(element);
      i++;
      continue;
    }

    // Horizontal rules
    if (/^([-*_])(?:\s*\1){2,}$/.test(line)) {
      root.append(document.createElement("hr"));
      i++;
      continue;
    }

    // Tables
    if (
      line.includes("|") &&
      i + 1 < lines.length &&
      isTableSeparator(lines[i + 1].trim())
    ) {
      const headers = splitTableRow(line);
      const table = document.createElement("table");
      const thead = document.createElement("thead");
      const tbody = document.createElement("tbody");
      const headerRow = document.createElement("tr");

      for (const value of headers) {
        const th = document.createElement("th");
        inline(th, value);
        headerRow.append(th);
      }

      thead.append(headerRow);
      i += 2;

      while (
        i < lines.length &&
        lines[i].trim().includes("|")
      ) {
        const row = document.createElement("tr");

        for (const value of splitTableRow(lines[i])) {
          const td = document.createElement("td");
          inline(td, value);
          row.append(td);
        }

        tbody.append(row);
        i++;
      }

      table.append(thead, tbody);
      root.append(table);
      continue;
    }

    // Unordered lists
    if (/^[-*+]\s+/.test(line)) {
      const list = document.createElement("ul");

      while (
        i < lines.length &&
        /^[-*+]\s+/.test(lines[i].trim())
      ) {
        const li = document.createElement("li");
        inline(
          li,
          lines[i].trim().replace(/^[-*+]\s+/, "")
        );
        list.append(li);
        i++;
      }

      root.append(list);
      continue;
    }

    // Numbered lists
    if (/^\d+[.)]\s+/.test(line)) {
      const list = document.createElement("ol");

      while (
        i < lines.length &&
        /^\d+[.)]\s+/.test(lines[i].trim())
      ) {
        const li = document.createElement("li");
        inline(
          li,
          lines[i].trim().replace(/^\d+[.)]\s+/, "")
        );
        list.append(li);
        i++;
      }

      root.append(list);
      continue;
    }

    // Blockquotes
    if (line.startsWith(">")) {
      const quote = document.createElement("blockquote");

      while (
        i < lines.length &&
        lines[i].trim().startsWith(">")
      ) {
        const p = document.createElement("p");
        inline(
          p,
          lines[i].trim().replace(/^>\s?/, "")
        );
        quote.append(p);
        i++;
      }

      root.append(quote);
      continue;
    }

    // Paragraphs
    const paragraph = document.createElement("p");
    const paragraphLines = [line];
    i++;

    while (i < lines.length && lines[i].trim()) {
      const next = lines[i].trim();

      if (
        /^(#{1,4})\s+/.test(next) ||
        /^[-*+]\s+/.test(next) ||
        /^\d+[.)]\s+/.test(next) ||
        next.startsWith("```") ||
        next.startsWith(">") ||
        /^([-*_])(?:\s*\1){2,}$/.test(next) ||
        (
          next.includes("|") &&
          i + 1 < lines.length &&
          isTableSeparator(lines[i + 1].trim())
        )
      ) {
        break;
      }

      paragraphLines.push(next);
      i++;
    }

    inline(paragraph, paragraphLines.join(" "));
    root.append(paragraph);
  }

  return root;
}
