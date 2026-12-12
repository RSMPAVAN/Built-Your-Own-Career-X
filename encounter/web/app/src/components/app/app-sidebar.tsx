import { Activity, Bot, Clapperboard, Hand, Inbox, Plus, Server, SwatchBook } from "lucide-react";
import { NavLink, useLocation } from "react-router";
import { useManualTasks, useOpenGates, useClaudeTasks } from "@/api/queries";
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader,
  SidebarMenu, SidebarMenuBadge, SidebarMenuButton, SidebarMenuItem, useSidebar,
} from "@/components/ui/sidebar";

type Item = { to: string; label: string; Icon: typeof Activity; badge?: number; end?: boolean };

export function AppSidebar() {
  const gates = useOpenGates();
  const manual = useManualTasks();
  const claude = useClaudeTasks();
  const { pathname } = useLocation();
  const { setOpenMobile } = useSidebar();
  const ownerCount = (gates.data?.length ?? 0) + (manual.data?.filter((m) => m.status === "requested").length ?? 0);
  const claudeCount = claude.data?.filter((t) => t.status === "pending" || t.status === "claimed").length ?? 0;
  const manualCount = manual.data?.filter((m) => m.status !== "approved").length ?? 0;

  const work: Item[] = [
    { to: "/", label: "Episodes", Icon: Clapperboard, end: true },
    { to: "/timeline", label: "Timeline", Icon: Activity },
    { to: "/inbox", label: "Gate inbox", Icon: Inbox, badge: ownerCount },
  ];
  const queues: Item[] = [
    { to: "/claude-tasks", label: "Claude tasks", Icon: Bot, badge: claudeCount },
    { to: "/manual-tasks", label: "Manual tasks", Icon: Hand, badge: manualCount },
    { to: "/system", label: "System", Icon: Server },
  ];
  const isActive = (i: Item) => (i.end ? pathname === i.to : pathname.startsWith(i.to)) || (i.to === "/timeline" && /^\/episodes\/[^/]+$/.test(pathname));

  const render = (items: Item[]) =>
    items.map((i) => (
      <SidebarMenuItem key={i.to}>
        <SidebarMenuButton asChild isActive={isActive(i)} tooltip={i.label}>
          <NavLink to={i.to} end={i.end} onClick={() => setOpenMobile(false)}>
            <i.Icon aria-hidden />
            <span>{i.label}</span>
          </NavLink>
        </SidebarMenuButton>
        {!!i.badge && (
          <SidebarMenuBadge className={i.to === "/inbox" ? "bg-gold text-gold-foreground" : "text-muted-foreground"} aria-label={`${i.badge} open`}>
            {i.badge}
          </SidebarMenuBadge>
        )}
      </SidebarMenuItem>
    ));

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <div className="flex items-center gap-2 px-1 py-1">
          <img src="/brand/logo_mark_96.png" alt="" width={28} height={28} className="size-7 shrink-0 rounded-md" />
          <div className="min-w-0 leading-tight group-data-[collapsible=icon]:hidden">
            <p className="truncate text-sm font-medium">The Encounter</p>
            <p className="truncate text-xs text-muted-foreground">Navura Media</p>
          </div>
        </div>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton asChild isActive={pathname === "/new"} tooltip="New episode">
                  <NavLink to="/new" onClick={() => setOpenMobile(false)}>
                    <Plus aria-hidden />
                    <span>New episode</span>
                  </NavLink>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
        <SidebarGroup>
          <SidebarGroupLabel>Production</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>{render(work)}</SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
        <SidebarGroup>
          <SidebarGroupLabel>Queues</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>{render(queues)}</SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton asChild isActive={pathname === "/design"} tooltip="Design system">
              <NavLink to="/design" onClick={() => setOpenMobile(false)}>
                <SwatchBook aria-hidden />
                <span>Design system</span>
              </NavLink>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
    </Sidebar>
  );
}
