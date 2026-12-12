import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router";
import { Layout } from "@/components/app/layout";
import { RowsSkeleton } from "@/components/app/states";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { LiveProvider } from "@/lib/live";
import { ThemeProvider } from "@/lib/theme";
import { EpisodesPage } from "@/pages/episodes";

const NewEpisodePage = lazy(() => import("@/pages/new-episode"));
const TimelinePage = lazy(() => import("@/pages/timeline"));
const GatePage = lazy(() => import("@/pages/gate"));
const InboxPage = lazy(() => import("@/pages/inbox"));
const ClaudeTasksPage = lazy(() => import("@/pages/claude-tasks"));
const ManualTasksPage = lazy(() => import("@/pages/manual-tasks"));
const SystemPage = lazy(() => import("@/pages/system"));
const DesignPage = lazy(() => import("@/pages/design"));
const NotFoundPage = lazy(() => import("@/pages/not-found"));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 10_000, retry: 1, refetchOnWindowFocus: false },
  },
});

export function App() {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <TooltipProvider delayDuration={300}>
          <BrowserRouter>
            <LiveProvider>
              <Suspense fallback={<RowsSkeleton className="p-6" />}>
                <Routes>
                  <Route element={<Layout />}>
                    <Route index element={<EpisodesPage />} />
                    <Route path="new" element={<NewEpisodePage />} />
                    <Route path="timeline" element={<TimelinePage />} />
                    <Route path="episodes/:id" element={<TimelinePage />} />
                    <Route path="episodes/:id/gates/:gateId" element={<GatePage />} />
                    <Route path="inbox" element={<InboxPage />} />
                    <Route path="claude-tasks" element={<ClaudeTasksPage />} />
                    <Route path="manual-tasks" element={<ManualTasksPage />} />
                    <Route path="system" element={<SystemPage />} />
                    <Route path="design" element={<DesignPage />} />
                    <Route path="*" element={<NotFoundPage />} />
                  </Route>
                </Routes>
              </Suspense>
            </LiveProvider>
            <Toaster position="bottom-right" closeButton />
          </BrowserRouter>
        </TooltipProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
