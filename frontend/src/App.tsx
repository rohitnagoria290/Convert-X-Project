import { Route, Routes } from "react-router-dom";
import { Toaster } from "sonner";
import { PageShell } from "./components/Layout";
import { AppProvider } from "./lib/app-context";
import { AiRoutes } from "./pages/ai/AiRoutes";
import { CategoryPage } from "./pages/CategoryPage";
import { HomePage } from "./pages/HomePage";
import { NotFound } from "./pages/NotFound";
import { PrivacyPage } from "./pages/PrivacyPage";
import { ToolPage } from "./pages/ToolPage";
import { ToolsPage } from "./pages/ToolsPage";

export default function App() {
  return (
    <AppProvider>
      <PageShell>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/tools" element={<ToolsPage />} />
          <Route path="/tool/:toolId" element={<ToolPage />} />
          <Route path="/category/:slug" element={<CategoryPage />} />
          <Route path="/ai/*" element={<AiRoutes />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </PageShell>
      <Toaster position="bottom-right" closeButton />
    </AppProvider>
  );
}
