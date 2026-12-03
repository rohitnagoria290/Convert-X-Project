import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { fetchTools } from "./api";
import type { ToolsResponse } from "./types";

type CatalogueState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: ToolsResponse };

interface AppContextValue {
  catalogue: CatalogueState;
  reload: () => void;
  /** Files dropped on the home page, held here until a tool page picks them up. */
  stashFiles: (files: File[]) => void;
  takeStashedFiles: () => File[];
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [catalogue, setCatalogue] = useState<CatalogueState>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const stash = useRef<File[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    setCatalogue({ status: "loading" });
    fetchTools(controller.signal)
      .then((data) => setCatalogue({ status: "ready", data }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setCatalogue({ status: "error", message: error instanceof Error ? error.message : "Something went wrong." });
      });
    return () => controller.abort();
  }, [attempt]);

  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  const stashFiles = useCallback((files: File[]) => {
    stash.current = files;
  }, []);
  const takeStashedFiles = useCallback(() => {
    const files = stash.current;
    stash.current = [];
    return files;
  }, []);

  const value = useMemo(
    () => ({ catalogue, reload, stashFiles, takeStashedFiles }),
    [catalogue, reload, stashFiles, takeStashedFiles],
  );
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const context = useContext(AppContext);
  if (!context) throw new Error("useApp must be used inside <AppProvider>");
  return context;
}

/** The loaded catalogue, or null while loading or after a failure (pages show their own state for those). */
export function useCatalogue(): ToolsResponse | null {
  const { catalogue } = useApp();
  return catalogue.status === "ready" ? catalogue.data : null;
}
