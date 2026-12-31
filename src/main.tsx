import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
import { MotionConfig } from "motion/react";
import "./i18n";
import { UpdateNotice } from "./components/update-notice";
import { AuthProvider } from "./context/auth-provider";
import { LanguageProvider } from "./context/language-provider";
import { ThemeProvider } from "./context/theme-provider";
import { Toaster } from "./components/ui/toaster";
import { TooltipProvider } from "./components/ui/tooltip";
import { router } from "./router";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <MotionConfig reducedMotion="user">
      <LanguageProvider>
        <ThemeProvider>
          <TooltipProvider delay={280}>
            <Toaster>
              <AuthProvider>
                <RouterProvider router={router} />
                {import.meta.env.PROD && <UpdateNotice />}
              </AuthProvider>
            </Toaster>
          </TooltipProvider>
        </ThemeProvider>
      </LanguageProvider>
    </MotionConfig>
  </StrictMode>,
);
