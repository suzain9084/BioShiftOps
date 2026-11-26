import { useRef } from "react";

function escapeHtml(value) {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;");
}

export function highlightJson(source) {
  const pattern = /"(?:\\.|[^"\\])*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\b(?:true|false|null)\b|[{}\[\],:]/g;
  const pieces = [];
  let last = 0;
  for (const match of source.matchAll(pattern)) {
    pieces.push(escapeHtml(source.slice(last, match.index)));
    const token = match[0];
    const after = source.slice(match.index + token.length);
    const isKey = token.startsWith('"') && /^\s*:/.test(after);
    if (isKey) pieces.push(`<span class="key">${escapeHtml(token)}</span>`);
    else if (token.startsWith('"')) pieces.push(`<span class="str">${escapeHtml(token)}</span>`);
    else if (token === "true" || token === "false" || token === "null") pieces.push(`<span class="lit">${token}</span>`);
    else if (token === "-" || /[0-9]/.test(token[0])) pieces.push(`<span class="num">${escapeHtml(token)}</span>`);
    else pieces.push(escapeHtml(token));
    last = match.index + token.length;
  }
  pieces.push(escapeHtml(source.slice(last)));
  return pieces.join("");
}

export default function JsonEditor({ value, onChange, label }) {
  const layer = useRef(null);

  function syncScroll(event) {
    if (layer.current) {
      layer.current.scrollTop = event.target.scrollTop;
      layer.current.scrollLeft = event.target.scrollLeft;
    }
  }

  return (
    <label>
      {label}
      <div className="json-editor">
        <pre ref={layer} aria-hidden="true" dangerouslySetInnerHTML={{ __html: highlightJson(value) + "\n" }} />
        <textarea value={value} onChange={(event) => onChange(event.target.value)} onScroll={syncScroll} spellCheck={false} />
      </div>
    </label>
  );
}
