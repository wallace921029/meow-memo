import { createBrowserRouter, Navigate } from "react-router";
import { useTranslation } from "react-i18next";
import { useAuth } from "@/context/auth-context";
import { AppShell } from "@/components/layout/app-shell";
import { MeowLogo } from "@/components/ui/meow-logo";
import AuthPage from "@/pages/auth";
import NotesPage from "@/pages/notes";
import MemoriesPage from "@/pages/memories";
import TrashPage from "@/pages/trash";
import SettingsPage from "@/pages/settings";

function ProtectedLayout() {
  const { t } = useTranslation();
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
    return <Navigate to="/auth" replace />;
  }
  return <AppShell />;
}

export const router = createBrowserRouter([
  {
    path: "/auth",
    element: <AuthPage />,
  },
  {
    path: "/",
    element: <ProtectedLayout />,
    children: [
      { index: true, element: <Navigate to="/notes" replace /> },
      { path: "notes", element: <NotesPage /> },
      { path: "memories", element: <MemoriesPage /> },
      { path: "trash", element: <TrashPage /> },
      { path: "settings", element: <SettingsPage /> },
    ],
  },
  {
    path: "*",
    element: <Navigate to="/notes" replace />,
  },
]);
