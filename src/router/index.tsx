import { createBrowserRouter, Navigate, useLocation } from "react-router";
import { useTranslation } from "react-i18next";
import { useAuth } from "@/context/auth-context";
import { AppShell } from "@/components/layout/app-shell";
import { MeowLogo } from "@/components/ui/meow-logo";
import AuthPage from "@/pages/auth";
import PublicSharePage from "@/pages/public-share";
import WikiPage from "@/pages/wiki";
import QuickNotePage from "@/pages/quick-note";
import NotesPage from "@/pages/notes";
import TodosPage from "@/pages/todos";
import TodoEditorPage from "@/pages/todo-editor";
import TasksPage from "@/pages/tasks";
import TaskEditorPage from "@/pages/task-editor";
import KnowledgePage from "@/pages/knowledge";
import KnowledgeDocumentPage from "@/pages/knowledge-document";
import KnowledgeEditorPage from "@/pages/knowledge-editor";
import MemoriesPage from "@/pages/memories";
import MemoryEditorPage from "@/pages/memory-editor";
import FriendsPage from "@/pages/friends";
import MePage from "@/pages/me";
import TrashPage from "@/pages/trash";
import SettingsPage from "@/pages/settings";
import ProfilePage from "@/pages/settings/profile";
import EditProfilePage from "@/pages/settings/edit-profile";
import AppearancePage from "@/pages/settings/appearance";
import SharesSettingsPage from "@/pages/settings/shares";
import AiSettingsPage from "@/pages/settings/ai";
import AutomationSettingsPage from "@/pages/settings/automation";
import McpPage from "@/pages/settings/mcp";
import AccountPage from "@/pages/settings/account";
import FilesPage from "@/pages/settings/files";
import AuditPage from "@/pages/settings/audit";
import UsersAdminPage from "@/pages/settings/users";
import InviteCodesPage from "@/pages/settings/invite-codes";

function ProtectedLayout() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex h-[100dvh] flex-col items-center justify-center gap-3 bg-background text-sm text-muted-foreground">
        <MeowLogo size={40} className="animate-pulse" />
        <span className="text-xs">{t("common.openingApp")}</span>
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/auth" replace state={{ from: pathname }} />;
  }
  return <AppShell />;
}

export const router = createBrowserRouter([
  {
    path: "/auth",
    element: <AuthPage />,
  },
  {
    path: "/s/:shareToken",
    element: <PublicSharePage />,
  },
  {
    path: "/",
    element: <ProtectedLayout />,
    children: [
      { index: true, element: <Navigate to="/notes" replace /> },
      { path: "wiki", element: <WikiPage /> },
      { path: "notes/new", element: <QuickNotePage /> },
      { path: "notes", element: <NotesPage /> },
      {
        path: "todos",
        element: <TodosPage />,
        children: [
          { path: "new", element: <TodoEditorPage /> },
          { path: ":todoId/edit", element: <TodoEditorPage /> },
        ],
      },
      {
        path: "tasks",
        element: <TasksPage />,
        children: [
          { path: "new", element: <TaskEditorPage /> },
          { path: ":taskId/edit", element: <TaskEditorPage /> },
        ],
      },
      {
        path: "knowledge",
        element: <KnowledgePage />,
        children: [
          { path: "new", element: <KnowledgeEditorPage /> },
          { path: ":documentId", element: <KnowledgeDocumentPage /> },
          { path: ":documentId/edit", element: <KnowledgeEditorPage /> },
        ],
      },
      {
        path: "memories",
        element: <MemoriesPage />,
        children: [
          { path: "new", element: <MemoryEditorPage /> },
          { path: ":memoryId/edit", element: <MemoryEditorPage /> },
        ],
      },
      { path: "friends", element: <FriendsPage /> },
      { path: "me", element: <MePage /> },
      { path: "trash", element: <TrashPage /> },
      // Old addresses of what is now one page.
      { path: "settings/llm", element: <Navigate to="/settings/ai" replace /> },
      { path: "settings/embedding", element: <Navigate to="/settings/ai#embedding" replace /> },
      {
        path: "settings",
        element: <SettingsPage />,
        children: [
          { path: "profile", element: <ProfilePage /> },
          { path: "profile/edit", element: <EditProfilePage /> },
          { path: "appearance", element: <AppearancePage /> },
          { path: "files", element: <FilesPage /> },
          { path: "shares", element: <SharesSettingsPage /> },
          { path: "ai", element: <AiSettingsPage /> },
          { path: "automation", element: <AutomationSettingsPage /> },
          { path: "mcp", element: <McpPage /> },
          { path: "account", element: <AccountPage /> },
          { path: "audit", element: <AuditPage /> },
          { path: "users", element: <UsersAdminPage /> },
          { path: "invite-codes", element: <InviteCodesPage /> },
          { path: "*", element: <Navigate to="/settings" replace /> },
        ],
      },
    ],
  },
  {
    path: "*",
    element: <Navigate to="/notes" replace />,
  },
]);
