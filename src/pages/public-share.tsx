import { useAbortableLoad } from "@/hooks/use-abortable-load";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { useTranslation } from "react-i18next";
import axios from "axios";
import dayjs from "dayjs";
import ReactMarkdown from "react-markdown";
import remarkFrontmatter from "remark-frontmatter";
import remarkGfm from "remark-gfm";
import {
  Check,
  Copy,
  Eye,
  Globe,
  ListTree,
  Lock,
  Monitor,
  Moon,
  Printer,
  Sun,
} from "lucide-react";
import { useAuth } from "@/context/auth-context";
import { useLanguage } from "@/context/language-context";
import { useTheme, type ThemePreference } from "@/context/theme-context";
import type { LanguagePreference } from "@/i18n";
import { useCopyText } from "@/hooks/use-copy-text";
import type { PublicNoteShare } from "@/types/api";
import { AttachmentList } from "@/components/files/attachment-list";
import { markdownFiles } from "@/components/files/markdown-files";
import { CatAvatar } from "@/components/ui/cat-avatar";
import { LiquidAurora } from "@/components/ui/liquid-aurora";
import { MeowEmptyCat, MeowLogo } from "@/components/ui/meow-logo";
import { SimpleTooltip } from "@/components/ui/simple-tooltip";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { toast } from "@/components/ui/toast";
import { Field, FieldError } from "@/components/ui/field";
import { useValidation } from "@/hooks/use-validation";
import { z } from "zod";
import { requiredText } from "@/lib/validation";

// Dedicated anonymous axios instance: NEVER attaches Bearer JWT or triggers /auth redirects.
const publicApi = axios.create({ baseURL: "/api/v1" });

const unlockSchema = z.object({ password: requiredText(128) });

interface OutlineHeading {
  line: number;
  level: number;
  text: string;
}

function extractHeadings(markdown: string): OutlineHeading[] {
  const headings: OutlineHeading[] = [];
  const lines = markdown.split("\n");
  let inFence = false;
  let fenceChar = "";
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const fenceMatch = raw.match(/^\s*(```+|~~~+)/);
    if (fenceMatch) {
      const ch = fenceMatch[1][0];
      if (!inFence) {
        inFence = true;
        fenceChar = ch;
      } else if (ch === fenceChar) {
        inFence = false;
        fenceChar = "";
      }
      continue;
    }
    if (inFence) continue;
    const match = raw.match(/^(#{1,4})\s+(.+?)\s*#*\s*$/);
    if (!match) continue;
    const text = match[2]
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/[*_`~]+/g, "")
      .trim();
    if (text) headings.push({ line: i + 1, level: match[1].length, text });
  }
  return headings;
}

const THEME_OPTIONS: Array<{ value: ThemePreference; labelKey: string; icon: typeof Monitor }> = [
  { value: "system", labelKey: "theme.system", icon: Monitor },
  { value: "light", labelKey: "theme.light", icon: Sun },
  { value: "dark", labelKey: "theme.dark", icon: Moon },
];

const LANGUAGE_OPTIONS: Array<{ value: LanguagePreference; labelKey: string }> = [
  { value: "system", labelKey: "language.system" },
  { value: "zh-CN", labelKey: "language.zhCN" },
  { value: "en", labelKey: "language.en" },
];

function shareStorageKey(token: string) {
  return `meow_memo_public_share_access_${token}`;
}

export default function PublicSharePage() {
  const { shareToken = "" } = useParams();
  const { t } = useTranslation();
  const { user } = useAuth();
  const { theme, setTheme } = useTheme();
  const { language, setLanguage } = useLanguage();
  const { copiedId, copyText } = useCopyText();

  const [data, setData] = useState<PublicNoteShare | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorKind, setErrorKind] = useState<"not_found" | "expired" | "error" | null>(null);

  const [password, setPassword] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [mobileTocOpen, setMobileTocOpen] = useState(false);
  const [activeHeadingLine, setActiveHeadingLine] = useState<number | null>(null);

  const articleRef = useRef<HTMLDivElement | null>(null);
  const fileRenderers = useMemo(
    () => markdownFiles([...(data?.attachments ?? []), ...(data?.inline_images ?? [])]),
    [data?.attachments, data?.inline_images],
  );

  const loadShare = useCallback(async (signal?: AbortSignal) => {
    if (!shareToken.trim()) {
      setErrorKind("not_found");
      if (!signal?.aborted) setLoading(false);
      return;
    }
    setLoading(true);
    setErrorKind(null);
    let savedAccess: string | null = null;
    try {
      savedAccess = sessionStorage.getItem(shareStorageKey(shareToken));
    } catch {
      // ignore storage errors
    }

    try {
      const res = await publicApi.get<PublicNoteShare>(
        `/public/shares/${encodeURIComponent(shareToken)}`,
        { signal, headers: savedAccess ? { "X-Share-Token": savedAccess } : undefined },
      );
      setData(res.data);
    } catch (err) {
      if (signal?.aborted) return;
      if (axios.isAxiosError(err)) {
        if (err.response?.status === 410) {
          setErrorKind("expired");
        } else if (err.response?.status === 404) {
          setErrorKind("not_found");
        } else {
          setErrorKind("error");
        }
      } else {
        setErrorKind("error");
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [shareToken]);

  useAbortableLoad(loadShare);

  useEffect(() => {
    if (data?.title) {
      document.title = `${data.title} — Meow Memo`;
    }
  }, [data?.title]);

  const form = useValidation(unlockSchema, { password }, { password: passwordError });

  async function handleUnlock(e: FormEvent) {
    e.preventDefault();
    if (verifying || !form.validate()) return;
    setVerifying(true);
    setPasswordError(null);
    try {
      const res = await publicApi.post<PublicNoteShare>(
        `/public/shares/${encodeURIComponent(shareToken)}/verify`,
        { password: password.trim() },
      );
      if (res.data.access_token) {
        try {
          sessionStorage.setItem(shareStorageKey(shareToken), res.data.access_token);
        } catch {
          // ignore storage errors
        }
      }
      setData(res.data);
      setPassword("");
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 403) {
        setPasswordError(t("share.publicWrongPassword"));
      } else {
        toast.add({ title: t("share.publicLoadFailed"), type: "error" });
      }
    } finally {
      setVerifying(false);
    }
  }

  const markdownBody = data?.content ?? "";
  const headings = useMemo(() => extractHeadings(markdownBody), [markdownBody]);
  const minLevel = useMemo(
    () => (headings.length > 0 ? Math.min(...headings.map((h) => h.level)) : 1),
    [headings],
  );

  const jumpToHeading = (line: number) => {
    setActiveHeadingLine(line);
    setMobileTocOpen(false);
    const root = articleRef.current;
    if (!root) return;
    const el = root.querySelector<HTMLElement>(`[data-source-line="${line}"]`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const ThemeIcon = theme === "system" ? Monitor : theme === "dark" ? Moon : Sun;

  return (
    <div className="relative flex min-h-[100dvh] flex-col bg-transparent text-foreground">
      <LiquidAurora />

      {/* Public Sticky Top Bar */}
      <header className="sticky top-0 z-30 border-b border-border/60 bg-card/75 backdrop-blur-xl print:hidden">
        <div className="mx-auto flex h-13 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <MeowLogo size={26} />
            <div className="min-w-0">
              <div className="truncate text-sm font-bold tracking-tight">Meow Memo</div>
              <div className="hidden text-[10.5px] text-muted-foreground sm:block">
                {t("share.publicPoweredBy")}
              </div>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1 sm:gap-1.5">
            {data && !data.requires_password && headings.length > 0 && (
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={t("share.publicOutline")}
                className="rounded-xl text-muted-foreground lg:hidden"
                onClick={() => setMobileTocOpen(true)}
              >
                <ListTree className="size-4" />
              </Button>
            )}

            {data && !data.requires_password && (
              <>
                <SimpleTooltip content={t("share.publicCopyMd")} side="bottom">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-8 rounded-xl px-2.5 text-xs text-muted-foreground hover:text-foreground"
                    onClick={() =>
                      void copyText("public-md", `# ${data.title}\n\n${markdownBody}`)
                    }
                  >
                    {copiedId === "public-md" ? (
                      <Check className="size-3.5 text-emerald-500" />
                    ) : (
                      <Copy className="size-3.5" />
                    )}
                    <span className="hidden sm:inline">{t("share.publicCopyMd")}</span>
                  </Button>
                </SimpleTooltip>

                <SimpleTooltip content={t("share.publicPrint")} side="bottom">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    className="hidden rounded-xl text-muted-foreground sm:inline-flex"
                    onClick={() => window.print()}
                  >
                    <Printer className="size-3.5" />
                  </Button>
                </SimpleTooltip>
              </>
            )}

            <DropdownMenu>
              <SimpleTooltip content={t("language.switchTooltip")} side="bottom">
                <DropdownMenuTrigger className="flex size-8 items-center justify-center rounded-xl text-muted-foreground outline-none transition-colors hover:bg-foreground/[0.06] hover:text-foreground">
                  <Globe className="size-4" />
                </DropdownMenuTrigger>
              </SimpleTooltip>
              <DropdownMenuContent align="end" className="w-36">
                {LANGUAGE_OPTIONS.map(({ value, labelKey }) => (
                  <DropdownMenuItem key={value} onClick={() => setLanguage(value)}>
                    <span className="flex-1">{t(labelKey)}</span>
                    {language === value && <Check className="size-3.5 text-primary" />}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>

            <DropdownMenu>
              <SimpleTooltip content={t("theme.switchTooltip")} side="bottom">
                <DropdownMenuTrigger className="flex size-8 items-center justify-center rounded-xl text-muted-foreground outline-none transition-colors hover:bg-foreground/[0.06] hover:text-foreground">
                  <ThemeIcon className="size-4" />
                </DropdownMenuTrigger>
              </SimpleTooltip>
              <DropdownMenuContent align="end" className="w-36">
                {THEME_OPTIONS.map(({ value, labelKey, icon: Icon }) => (
                  <DropdownMenuItem key={value} onClick={() => setTheme(value)}>
                    <Icon className="size-3.5" />
                    <span className="flex-1">{t(labelKey)}</span>
                    {theme === value && <Check className="size-3.5 text-primary" />}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>

            {user && (
              <Link
                to="/notes"
                className="ml-1 hidden rounded-xl bg-secondary px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-accent sm:inline-flex"
              >
                {t("share.publicBackToApp")}
              </Link>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="relative z-10 flex flex-1 flex-col">
        {loading ? (
          <div className="flex flex-1 items-center justify-center py-24 text-xs text-muted-foreground">
            {t("common.loading")}
          </div>
        ) : errorKind ? (
          <div className="flex flex-1 items-center justify-center px-4 py-16">
            <div className="glass-card flex max-w-md flex-col items-center rounded-3xl px-8 py-12 text-center">
              <MeowEmptyCat variant="sleeping" size={76} className="mb-4" />
              <h1 className="text-base font-bold">
                {errorKind === "expired"
                  ? t("share.publicExpiredTitle")
                  : t("share.publicNotFoundTitle")}
              </h1>
              <p className="mt-2 text-xs leading-5 text-muted-foreground">
                {errorKind === "expired"
                  ? t("share.publicExpiredDesc")
                  : t("share.publicNotFoundDesc")}
              </p>
            </div>
          </div>
        ) : data?.requires_password ? (
          <div className="flex flex-1 items-center justify-center px-4 py-16">
            <form
              noValidate
              onSubmit={(e) => void handleUnlock(e)}
              className="glass-card w-full max-w-sm space-y-5 rounded-3xl p-7 text-center"
            >
              <div className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-primary/12 text-primary">
                <Lock className="size-5" />
              </div>
              <div className="space-y-1.5">
                <h1 className="text-base font-bold">{data.title}</h1>
                <p className="text-xs leading-relaxed text-muted-foreground">
                  {t("share.publicLockedDesc")}
                </p>
              </div>
              <Field {...form.group("password")} className="text-left">
                <Input
                  type="password"
                  autoFocus
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setPasswordError(null);
                  }}
                  aria-label={t("share.publicPasswordPlaceholder")}
                  placeholder={t("share.publicPasswordPlaceholder")}
                  className="h-10 rounded-xl bg-secondary text-sm"
                  {...form.field("password")}
                />
                <FieldError {...form.error("password")} />
              </Field>
              <Button
                type="submit"
                disabled={verifying}
                className="h-10 w-full rounded-xl"
              >
                {verifying ? t("share.publicUnlocking") : t("share.publicUnlockButton")}
              </Button>
            </form>
          </div>
        ) : data ? (
          <div className="mx-auto flex w-full max-w-6xl flex-1 items-start gap-8 px-4 py-6 pb-20 sm:px-6 sm:py-10">
            {/* Article Sheet */}
            <article className="glass-sheet min-w-0 flex-1 rounded-3xl px-5 py-7 sm:px-10 sm:py-10 print:border-0 print:bg-transparent print:p-0 print:shadow-none">
              <header className="border-b border-border/60 pb-6">
                <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{data.title}</h1>

                <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground">
                  {data.author_name && (
                    <span className="inline-flex items-center gap-2 font-medium text-foreground/85">
                      <CatAvatar preset={data.author_avatar ?? undefined} className="size-5.5" />
                      <span>{data.author_name}</span>
                    </span>
                  )}
                  {data.updated_at && (
                    <span>
                      {t("share.publicUpdatedAt", {
                        time: dayjs(data.updated_at).format("YYYY-MM-DD HH:mm"),
                      })}
                    </span>
                  )}
                  {typeof data.view_count === "number" && (
                    <span className="inline-flex items-center gap-1 tabular-nums">
                      <Eye className="size-3.5" />
                      {t("share.viewCount", { count: data.view_count })}
                    </span>
                  )}
                </div>

                {data.tags.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {data.tags.map((tg) => (
                      <span
                        key={tg}
                        className="rounded-lg bg-secondary px-2 py-0.5 text-[11px] font-medium text-muted-foreground"
                      >
                        #{tg}
                      </span>
                    ))}
                  </div>
                )}
              </header>

              <div ref={articleRef} className="markdown-body mt-7 max-w-none">
                {markdownBody.trim() ? (
                  <ReactMarkdown
                    remarkPlugins={[remarkGfm, remarkFrontmatter]}
                    components={{
                      ...fileRenderers,
                      h1: ({ node, ...props }) => (
                        <h1
                          data-source-line={node?.position?.start?.line}
                          className="scroll-mt-20"
                          {...props}
                        />
                      ),
                      h2: ({ node, ...props }) => (
                        <h2
                          data-source-line={node?.position?.start?.line}
                          className="scroll-mt-20"
                          {...props}
                        />
                      ),
                      h3: ({ node, ...props }) => (
                        <h3
                          data-source-line={node?.position?.start?.line}
                          className="scroll-mt-20"
                          {...props}
                        />
                      ),
                      h4: ({ node, ...props }) => (
                        <h4
                          data-source-line={node?.position?.start?.line}
                          className="scroll-mt-20"
                          {...props}
                        />
                      ),
                      input(props) {
                        if (props.type !== "checkbox") return <input {...props} />;
                        return (
                          <input
                            type="checkbox"
                            checked={Boolean(props.checked)}
                            readOnly
                            className="mr-1.5 size-3.5 accent-primary align-middle"
                          />
                        );
                      },
                    }}
                  >
                    {markdownBody}
                  </ReactMarkdown>
                ) : (
                  <p className="text-xs text-muted-foreground">{t("notes.noPreviewContent")}</p>
                )}
              </div>
              {Boolean(data.attachments?.length) && (
                <section className="mt-8 space-y-3 border-t border-border/60 pt-5 print:hidden">
                  <h2 className="text-sm font-semibold">{t("files.attachmentsTitle")}</h2>
                  <AttachmentList files={data.attachments ?? []} />
                </section>
              )}
            </article>

            {/* Desktop Sticky Outline TOC */}
            {headings.length > 0 && (
              <aside className="sticky top-20 hidden w-60 shrink-0 lg:block print:hidden">
                <div className="glass-card rounded-2xl p-4">
                  <div className="mb-2.5 flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground">
                    <ListTree className="size-3.5" />
                    <span>{t("share.publicOutline")}</span>
                  </div>
                  <nav className="max-h-[calc(100dvh-10rem)] space-y-0.5 overflow-y-auto pr-1">
                    {headings.map((h) => {
                      const active = activeHeadingLine === h.line;
                      const indent = Math.max(0, h.level - minLevel) * 12;
                      return (
                        <button
                          key={`${h.line}-${h.text}`}
                          type="button"
                          onClick={() => jumpToHeading(h.line)}
                          style={{ paddingLeft: `${8 + indent}px` }}
                          className={`block w-full truncate rounded-lg py-1.5 pr-2 text-left text-xs transition-colors ${
                            active
                              ? "bg-accent font-semibold text-primary"
                              : "text-muted-foreground hover:bg-foreground/[0.04] hover:text-foreground"
                          }`}
                        >
                          {h.text}
                        </button>
                      );
                    })}
                  </nav>
                </div>
              </aside>
            )}
          </div>
        ) : null}
      </main>

      {/* Mobile TOC Sheet */}
      <Sheet open={mobileTocOpen} onOpenChange={setMobileTocOpen}>
        <SheetContent side="right" className="w-[min(80vw,18rem)] p-0">
          <SheetHeader className="border-b border-border/60 px-4 py-3.5">
            <SheetTitle className="text-sm font-bold">{t("share.publicOutline")}</SheetTitle>
          </SheetHeader>
          <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-3">
            {headings.map((h) => {
              const indent = Math.max(0, h.level - minLevel) * 12;
              return (
                <button
                  key={`${h.line}-${h.text}`}
                  type="button"
                  onClick={() => jumpToHeading(h.line)}
                  style={{ paddingLeft: `${10 + indent}px` }}
                  className="block w-full truncate rounded-xl py-2 pr-2 text-left text-xs text-foreground/85 active:bg-accent"
                >
                  {h.text}
                </button>
              );
            })}
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
