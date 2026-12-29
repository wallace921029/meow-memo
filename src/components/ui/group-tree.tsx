import { useState } from "react";
import { useTranslation } from "react-i18next";
import { motion } from "motion/react";
import { Check, ChevronRight, Folder, FolderOpen, Home } from "lucide-react";
import type { NoteGroup } from "@/types/api";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { ScrollArea } from "@/components/ui/scroll-area";
import { TruncatedText } from "@/components/ui/truncated-tooltip";
import { SPRING_SNAPPY } from "@/lib/motion";

interface GroupTreeProps {
  groups: NoteGroup[];
  selectedGroupId: string; // "" means root
  onSelect: (groupId: string) => void;
  className?: string;
}

function collectAllGroupIds(nodes: NoteGroup[], out = new Set<string>()): Set<string> {
  for (const node of nodes) {
    if (node.children.length > 0) {
      out.add(node.id);
      collectAllGroupIds(node.children, out);
    }
  }
  return out;
}

interface TreeBranchProps {
  node: NoteGroup;
  selectedGroupId: string;
  expandedIds: Set<string>;
  onToggleExpand: (id: string) => void;
  onSelect: (id: string) => void;
}

function TreeBranch({
  node,
  selectedGroupId,
  expandedIds,
  onToggleExpand,
  onSelect,
}: TreeBranchProps) {
  const hasChildren = node.children.length > 0;
  const isOpen = expandedIds.has(node.id);
  const isSelected = selectedGroupId === node.id;

  if (!hasChildren) {
    return (
      <button
        type="button"
        role="treeitem"
        aria-selected={isSelected}
        onClick={() => onSelect(node.id)}
        className={`flex w-full items-center gap-1.5 rounded-xl py-1.5 pr-2.5 pl-2 text-left text-xs transition-colors ${
          isSelected
            ? "glass-active-row font-semibold text-foreground"
            : "text-foreground/85 hover:bg-foreground/[0.05]"
        }`}
      >
        <span className="size-4 shrink-0" />
        <Folder
          className={`size-3.75 shrink-0 ${isSelected ? "text-primary" : "text-primary/75"}`}
        />
        <TruncatedText text={node.name} side="right" className="min-w-0 flex-1" />
        {isSelected && <Check className="size-3.5 shrink-0 text-primary" />}
      </button>
    );
  }

  return (
    <Collapsible
      open={isOpen}
      onOpenChange={() => onToggleExpand(node.id)}
      role="treeitem"
      aria-expanded={isOpen}
      aria-selected={isSelected}
    >
      <div
        className={`flex w-full items-center gap-0.5 rounded-xl pr-2.5 pl-1 transition-colors ${
          isSelected
            ? "glass-active-row font-semibold text-foreground"
            : "text-foreground/85 hover:bg-foreground/[0.05]"
        }`}
      >
        <CollapsibleTrigger
          type="button"
          className="flex size-6 shrink-0 items-center justify-center rounded-lg text-muted-foreground outline-none hover:bg-foreground/[0.06] hover:text-foreground"
        >
          <motion.span
            animate={{ rotate: isOpen ? 90 : 0 }}
            transition={SPRING_SNAPPY}
            className="flex items-center justify-center"
          >
            <ChevronRight className="size-3.5" />
          </motion.span>
        </CollapsibleTrigger>

        <button
          type="button"
          onClick={() => onSelect(node.id)}
          className="flex min-w-0 flex-1 items-center gap-1.5 py-1.5 text-left text-xs"
        >
          {isOpen ? (
            <FolderOpen className="size-3.75 shrink-0 text-primary" />
          ) : (
            <Folder
              className={`size-3.75 shrink-0 ${isSelected ? "text-primary" : "text-primary/75"}`}
            />
          )}
          <TruncatedText text={node.name} side="right" className="min-w-0 flex-1" />
          {isSelected && <Check className="size-3.5 shrink-0 text-primary" />}
        </button>
      </div>

      <CollapsibleContent className="mt-0.5 ml-3.5 space-y-0.5 border-l border-border/70 pl-2">
        {node.children.map((child) => (
          <TreeBranch
            key={child.id}
            node={child}
            selectedGroupId={selectedGroupId}
            expandedIds={expandedIds}
            onToggleExpand={onToggleExpand}
            onSelect={onSelect}
          />
        ))}
      </CollapsibleContent>
    </Collapsible>
  );
}

export function GroupTree({
  groups,
  selectedGroupId,
  onSelect,
  className = "",
}: GroupTreeProps) {
  const { t } = useTranslation();
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => collectAllGroupIds(groups));

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const isRootSelected = selectedGroupId === "";

  return (
    <ScrollArea
      className={`max-h-72 rounded-2xl border border-border/70 bg-secondary/45 ${className}`}
    >
      <div role="tree" className="space-y-0.5 p-2">
        {/* Root Node */}
        <button
          type="button"
          role="treeitem"
          aria-selected={isRootSelected}
          onClick={() => onSelect("")}
          className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-xs transition-colors ${
            isRootSelected
              ? "glass-active-row font-semibold text-foreground"
              : "text-foreground/85 hover:bg-foreground/[0.05]"
          }`}
        >
          <Home
            className={`size-3.75 shrink-0 ${isRootSelected ? "text-primary" : "text-muted-foreground"}`}
          />
          <span className="flex-1 truncate">{t("common.rootDirectory")}</span>
          {isRootSelected && <Check className="size-3.5 shrink-0 text-primary" />}
        </button>

        {/* Nested Group Tree */}
        {groups.length > 0 && (
          <div className="mt-1 space-y-0.5 border-t border-border/50 pt-1.5">
            {groups.map((g) => (
              <TreeBranch
                key={g.id}
                node={g}
                selectedGroupId={selectedGroupId}
                expandedIds={expandedIds}
                onToggleExpand={toggleExpand}
                onSelect={onSelect}
              />
            ))}
          </div>
        )}
      </div>
    </ScrollArea>
  );
}
