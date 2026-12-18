import ReactMarkdown from "react-markdown";

/** Only these link schemes are ever rendered as links. */
export function safeUrl(url: string): string {
  try {
    const u = new URL(url, "https://placeholder.invalid");
    if (["http:", "https:", "mailto:"].includes(u.protocol)) return url;
  } catch {
    /* fall through */
  }
  return "";
}

/** Markdown without raw HTML (react-markdown never executes or injects HTML); links are scheme-checked and open safely. */
export function Markdown({ text }: { text: string }) {
  return (
    <div className="prose-datra max-w-prose text-body-lg text-on-surface">
      <ReactMarkdown
        skipHtml
        urlTransform={safeUrl}
        components={{
          a: ({ href, children }) =>
            href ? (
              <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="text-primary underline underline-offset-2">
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
          img: () => null,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
