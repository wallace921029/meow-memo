import { memo, useDeferredValue, useMemo, type ComponentProps, type JSX } from "react";
import { useTranslation } from "react-i18next";
import ReactMarkdown, { type Components, type ExtraProps } from "react-markdown";
import remarkFrontmatter from "remark-frontmatter";
import remarkGfm from "remark-gfm";
import { NoteLinksPanel } from "@/components/wiki/note-links-panel";
import {
  preprocessWikilinks,
  WIKI_KB_SCHEME,
  WIKI_NOTE_SCHEME,
  wikilinkUrlTransform,
} from "@/lib/wikilinks";
import type { NoteLinksResponse, NoteSummary } from "@/types/api";

export type NotePreviewActions = {
  openNoteRef: (ref: string) => void;
  openKnowledgeRef: (ref: string) => void;
  openNote: (noteId: string) => void;
  openKnowledgeDoc: (docId: string) => void;
  createMissingNote: (title: string) => void;
  /** `line` counts from 1. */
  toggleTask: (line: number) => void;
};

interface NotePreviewProps {
  body: string;
  fileRenderers: Components;
  notes: NoteSummary[];
  links: NoteLinksResponse | null;
  readOnly: boolean;
  /** Must stay the same between renders, or every key renders the preview again. */
  actions: NotePreviewActions;
}

const REMARK_PLUGINS = [remarkGfm, remarkFrontmatter];

/** An element that knows its line in the source, which scroll sync and the outline look up. */
function withSourceLine<Tag extends keyof JSX.IntrinsicElements>(tag: Tag) {
  return function SourceLineElement({ node, ...props }: ComponentProps<Tag> & ExtraProps) {
    const Element = tag as "div";
    return (
      <Element
        data-source-line={node?.position?.start?.line}
        {...(props as ComponentProps<"div">)}
      />
    );
  };
}

// Defined once: a component made while rendering is a new type each time, and React
// would then build all of its elements again instead of updating them.
const BLOCK_RENDERERS: Components = {
  h1: withSourceLine("h1"),
  h2: withSourceLine("h2"),
  h3: withSourceLine("h3"),
  h4: withSourceLine("h4"),
  p: withSourceLine("p"),
  ul: withSourceLine("ul"),
  ol: withSourceLine("ol"),
  li: withSourceLine("li"),
  blockquote: withSourceLine("blockquote"),
  pre: withSourceLine("pre"),
  table: withSourceLine("table"),
  tr: withSourceLine("tr"),
  hr: withSourceLine("hr"),
};

const PreviewContent = memo(function PreviewContent({
  body,
  fileRenderers,
  notes,
  links,
  readOnly,
  actions,
}: NotePreviewProps) {
  const { t } = useTranslation();
  const components = useMemo<Components>(
    () => ({
      ...fileRenderers,
      ...BLOCK_RENDERERS,
      a: ({ href, children, ...props }) => {
        if (href?.startsWith(WIKI_NOTE_SCHEME)) {
          const ref = decodeURIComponent(href.slice(WIKI_NOTE_SCHEME.length));
          const outlink = links?.outlinks.find(
            (l) =>
              l.target_type === "note" &&
              (l.target_ref.toLowerCase() === ref.toLowerCase() || l.target_note_id === ref),
          );
          const existsLocally =
            Boolean(outlink && !outlink.is_broken) ||
            notes.some(
              (n) => n.id === ref || n.title.trim().toLowerCase() === ref.trim().toLowerCase(),
            );
          return (
            <button
              type="button"
              onClick={() => actions.openNoteRef(ref)}
              className={`mx-0.5 inline-flex items-center rounded-md border px-1.5 py-0.5 text-[12.5px] font-medium align-baseline transition-colors ${
                existsLocally
                  ? "border-violet-500/35 bg-violet-500/10 text-violet-700 hover:bg-violet-500/20 dark:text-violet-300"
                  : "border-dashed border-rose-500/45 bg-rose-500/8 text-rose-700 hover:bg-rose-500/15 dark:text-rose-300"
              }`}
            >
              {children}
            </button>
          );
        }
        if (href?.startsWith(WIKI_KB_SCHEME)) {
          const ref = decodeURIComponent(href.slice(WIKI_KB_SCHEME.length));
          return (
            <button
              type="button"
              onClick={() => actions.openKnowledgeRef(ref)}
              className="mx-0.5 inline-flex items-center rounded-md border border-cyan-500/35 bg-cyan-500/10 px-1.5 py-0.5 text-[12.5px] font-medium text-cyan-700 align-baseline transition-colors hover:bg-cyan-500/20 dark:text-cyan-300"
            >
              {children}
            </button>
          );
        }
        const FileLink = fileRenderers.a;
        if (typeof FileLink === "function") {
          return (
            <FileLink href={href} {...props}>
              {children}
            </FileLink>
          );
        }
        return (
          <a href={href} target="_blank" rel="noreferrer" {...props}>
            {children}
          </a>
        );
      },
      input: ({ node: _node, ...props }) => {
        if (props.type !== "checkbox") return <input {...props} />;
        return (
          <input
            type="checkbox"
            checked={Boolean(props.checked)}
            disabled={readOnly}
            onChange={(event) => {
              // The checkbox is not in the source as such, so only its item knows the line.
              const item = event.currentTarget.closest<HTMLElement>("li[data-source-line]");
              if (item) actions.toggleTask(Number(item.dataset.sourceLine));
            }}
            className="mr-1.5 size-3.5 cursor-pointer accent-primary align-middle disabled:cursor-default"
          />
        );
      },
    }),
    [fileRenderers, links, notes, readOnly, actions],
  );

  return (
    <>
      {body.trim() ? (
        <ReactMarkdown
          remarkPlugins={REMARK_PLUGINS}
          urlTransform={wikilinkUrlTransform}
          components={components}
        >
          {preprocessWikilinks(body)}
        </ReactMarkdown>
      ) : (
        <p className="text-xs text-muted-foreground">{t("notes.noPreviewContent")}</p>
      )}
      <NoteLinksPanel
        links={links}
        onOpenNote={actions.openNote}
        onOpenKnowledgeDoc={actions.openKnowledgeDoc}
        onCreateMissingNote={readOnly ? undefined : actions.createMissingNote}
      />
    </>
  );
});

/** The rendered note. It follows the text with a low priority, so that typing never waits for it. */
export function NotePreview(props: NotePreviewProps) {
  return <PreviewContent {...props} body={useDeferredValue(props.body)} />;
}
