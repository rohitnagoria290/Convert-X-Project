import { Bot, FileSearch, FileText, HeartPulse, History, Languages, MessageSquare, ScanText, Settings, ShieldCheck, Sparkles, Volume2, Workflow, Gauge, Minimize2 } from "lucide-react";
import { NavLink, Route, Routes } from "react-router-dom";
import { CatalogueGate } from "../../components/Layout";
import { AiProvider } from "../../components/ai/shared";
import { AiAnalyze } from "./AiAnalyze";
import { AiAudio } from "./AiAudio";
import { AiChat } from "./AiChat";
import { AiHealth } from "./AiHealth";
import { AiHistory } from "./AiHistory";
import { AiHome } from "./AiHome";
import { AiOps } from "./AiOps";
import { AiPrivacy } from "./AiPrivacy";
import { AiPrompt } from "./AiPrompt";
import { AiQuality } from "./AiQuality";
import { AiSettings } from "./AiSettings";
import { AiWorkflows } from "./AiWorkflows";
import { NotFound } from "../NotFound";

export const AI_NAV = [
  { to: "/ai", label: "Command Center", icon: Sparkles, end: true },
  { to: "/ai/chat", label: "Chat with Files", icon: MessageSquare },
  { to: "/ai/analyze", label: "File Analyzer", icon: FileSearch },
  { to: "/ai/prompt", label: "Prompt Conversion", icon: Bot },
  { to: "/ai/translate", label: "Translation", icon: Languages },
  { to: "/ai/ocr", label: "OCR", icon: ScanText },
  { to: "/ai/privacy", label: "Privacy Shield", icon: ShieldCheck },
  { to: "/ai/health", label: "File Health", icon: HeartPulse },
  { to: "/ai/quality", label: "Quality Report", icon: Gauge },
  { to: "/ai/optimize", label: "Optimizer", icon: Minimize2 },
  { to: "/ai/audio", label: "Audio & Voice", icon: Volume2 },
  { to: "/ai/workflows", label: "Workflows", icon: Workflow },
  { to: "/ai/history", label: "History", icon: History },
  { to: "/ai/settings", label: "Provider Settings", icon: Settings },
] as const;

export function AiRoutes() {
  return (
    <CatalogueGate>
      {(catalogue) => (
        <AiProvider maxBytes={catalogue.max_upload_bytes}>
          <div className="mx-auto grid max-w-6xl grid-cols-1 gap-8 px-4 py-8 sm:px-6 lg:grid-cols-[14rem_minmax(0,1fr)] lg:px-8">
            <nav aria-label="AI Workspace" className="min-w-0 lg:sticky lg:top-20 lg:self-start">
              <p className="mb-2 flex items-center gap-1.5 font-display text-sm font-bold uppercase tracking-wide text-ink-soft"><FileText className="size-4" aria-hidden /> AI Workspace</p>
              <ul className="flex gap-1 overflow-x-auto pb-2 lg:flex-col lg:overflow-visible lg:pb-0">
                {AI_NAV.map(({ to, label, icon: Icon, ...rest }) => (
                  <li key={to} className="shrink-0">
                    <NavLink to={to} end={"end" in rest} className={({ isActive }) => `flex items-center gap-2 rounded-(--radius-field) px-3 py-2 text-[0.9375rem] font-medium whitespace-nowrap ${isActive ? "bg-accent-50 text-accent-700" : "text-ink-soft hover:bg-wash hover:text-ink"}`}>
                      <Icon className="size-4" aria-hidden />{label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </nav>
            <div className="min-w-0">
              <Routes>
                <Route index element={<AiHome />} />
                <Route path="chat" element={<AiChat />} />
                <Route path="analyze" element={<AiAnalyze />} />
                <Route path="prompt" element={<AiPrompt />} />
                <Route path="translate" element={<AiOps kind="translate" />} />
                <Route path="ocr" element={<AiOps kind="ocr" />} />
                <Route path="optimize" element={<AiOps kind="optimize" />} />
                <Route path="privacy" element={<AiPrivacy />} />
                <Route path="health" element={<AiHealth />} />
                <Route path="quality" element={<AiQuality />} />
                <Route path="audio" element={<AiAudio />} />
                <Route path="workflows" element={<AiWorkflows />} />
                <Route path="history" element={<AiHistory />} />
                <Route path="settings" element={<AiSettings />} />
                <Route path="*" element={<NotFound />} />
              </Routes>
            </div>
          </div>
        </AiProvider>
      )}
    </CatalogueGate>
  );
}
