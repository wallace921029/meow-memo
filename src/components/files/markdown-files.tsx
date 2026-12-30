import type { Components } from "react-markdown";
import { Link } from "react-router";
import type { FileAsset, PublicShareAttachment } from "@/types/api";

const internalFile = /^\/api\/v1\/files\/([\w-]+)\/content(?:\?.*)?$/;

// Markdown stores only stable paths. Resolve them against this note's authorized
// files, so neither signed URLs nor share credentials enter the editor.
export function markdownFiles(files: (FileAsset | PublicShareAttachment)[]): Components {
  const byId = new Map(files.map((file) => [file.id, file]));
  return {
    img({ src, alt, title }) {
      const id = src?.match(internalFile)?.[1];
      const file = id ? byId.get(id) : null;
      if (id && !file?.is_image) return <span>{alt}</span>;
      return (
        <img
          src={file ? ("url" in file ? file.url : file.signed_url) : src}
          alt={alt ?? ""}
          title={title}
          loading="lazy"
          className="max-w-full rounded-xl"
        />
      );
    },
    a({ href, children, title }) {
      const id = href?.match(internalFile)?.[1];
      const file = id ? byId.get(id) : null;
      // The source of an excerpt.
      if (href?.startsWith("/knowledge/")) return <Link to={href}>{children}</Link>;
      if (id && !file) return <span>{children}</span>;
      return (
        <a href={file?.download_url ?? href} title={title} download={file?.original_filename}>
          {children}
        </a>
      );
    },
  };
}
