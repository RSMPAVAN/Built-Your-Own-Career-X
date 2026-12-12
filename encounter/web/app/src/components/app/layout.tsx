import { Suspense, useCallback, useState } from "react";
import { Outlet } from "react-router";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Kbd } from "@/components/ui/kbd";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { SHORTCUTS, useGlobalShortcuts } from "@/lib/shortcuts";
import { AppSidebar } from "./app-sidebar";
import { RowsSkeleton } from "./states";
import { TopBar } from "./top-bar";

export function Layout() {
  const [help, setHelp] = useState(false);
  const openHelp = useCallback(() => setHelp(true), []);
  useGlobalShortcuts(openHelp);
  return (
    <SidebarProvider>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2">
        Skip to content
      </a>
      <AppSidebar />
      <SidebarInset>
        <TopBar onShortcuts={openHelp} />
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-5 outline-none sm:px-6">
          <Suspense fallback={<RowsSkeleton />}>
            <Outlet />
          </Suspense>
        </main>
      </SidebarInset>
      <Dialog open={help} onOpenChange={setHelp}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Keyboard shortcuts</DialogTitle>
            <DialogDescription>Shortcuts work anywhere except inside text fields.</DialogDescription>
          </DialogHeader>
          <dl className="grid grid-cols-[6rem_1fr] gap-y-2 text-sm">
            {SHORTCUTS.map(([k, v]) => (
              <div key={k} className="contents">
                <dt>{k.split(" ").map((p, i) => (p === "/" && i > 0 ? <span key={i} className="px-1 text-muted-foreground">/</span> : <Kbd key={i} className="mr-1">{p}</Kbd>))}</dt>
                <dd className="text-muted-foreground">{v}</dd>
              </div>
            ))}
          </dl>
        </DialogContent>
      </Dialog>
    </SidebarProvider>
  );
}
