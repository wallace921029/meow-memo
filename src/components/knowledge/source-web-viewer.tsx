export function SourceWebViewer({
  url,
  title,
}: {
  url: string;
  title: string;
}) {
  return (
    <div className="relative min-h-0 flex-1 bg-white dark:bg-zinc-950">
      <iframe
        title={title}
        src={url}
        sandbox="allow-same-origin allow-scripts allow-popups allow-forms"
        referrerPolicy="no-referrer"
        className="h-full w-full border-0"
      />
    </div>
  );
}
