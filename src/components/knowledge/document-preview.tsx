import { memo, useDeferredValue } from "react";
import { useTranslation } from "react-i18next";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkFrontmatter from "remark-frontmatter";
import remarkGfm from "remark-gfm";

const REMARK_PLUGINS = [remarkGfm, remarkFrontmatter];

const COMPONENTS: Components = {
  a: ({ node: _node, ...props }) => <a target="_blank" rel="noreferrer noopener" {...props} />,
};

const PreviewContent = memo(function PreviewContent({ text }: { text: string }) {
  const { t } = useTranslation();
  if (!text.trim()) {
    return (
      <p className="py-12 text-center text-xs text-muted-foreground">
        {t("knowledge.editorPreviewEmpty")}
      </p>
    );
  }
  return (
    <ReactMarkdown remarkPlugins={REMARK_PLUGINS} components={COMPONENTS}>
      {text}
    </ReactMarkdown>
  );
});

/** The rendered document. It follows the text with a low priority, so that typing never waits. */
export function DocumentPreview({ text }: { text: string }) {
  return <PreviewContent text={useDeferredValue(text)} />;
}
