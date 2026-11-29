/*
  WHAT THIS FILE DOES:
  Turns the AI's Markdown text into nicely formatted HTML: headings, lists,
  tables, links, and syntax-highlighted code blocks with a "Copy" button.

  Markdown is a simple way of writing formatting with plain characters,
  e.g. **bold**, `code`, and ``` for code blocks.
*/
import { useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm"; // adds tables, checklists, strikethrough
import rehypeHighlight from "rehype-highlight"; // adds code colors
import { Check, Copy } from "lucide-react";

export default function Markdown({ text }) {
  return (
    <div className="prose prose-zinc max-w-none prose-p:leading-relaxed prose-pre:my-3 prose-code:before:content-none prose-code:after:content-none prose-code:rounded prose-code:bg-zinc-200 prose-code:px-1 prose-code:py-0.5 prose-code:font-normal">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: true, ignoreMissing: true }]]}
        components={{ pre: CodeBlock }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}

// Wraps every code block so it gets a header with the language name and a Copy button.
function CodeBlock({ children, node, ...props }) {
  const ref = useRef(null);
  const [copied, setCopied] = useState(false);

  // Find the language from the class name, e.g. "language-python" -> "python".
  const className = node?.children?.[0]?.properties?.className || [];
  const lang = className.find?.((c) => String(c).startsWith("language-"))?.replace("language-", "") || "code";

  function copy() {
    navigator.clipboard.writeText(ref.current?.innerText || "");
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className="not-prose my-3 overflow-hidden rounded-lg border border-zinc-200 bg-[#F6F8FA]">
      <div className="flex items-center justify-between border-b border-zinc-200 px-3 py-1.5 text-xs text-zinc-600">
        <span>{lang}</span>
        <button onClick={copy} className="flex items-center gap-1 hover:text-zinc-900">
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre ref={ref} {...props} className="m-0 overflow-x-auto text-[13px] leading-relaxed">
        {children}
      </pre>
    </div>
  );
}
