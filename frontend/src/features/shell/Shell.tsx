import { ShieldAlert, Stethoscope } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { useHealth, useUsers } from "@/api/queries";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useActingUser } from "@/lib/acting-user";
import { href, useRoute } from "@/lib/route";
import { cn } from "@/lib/utils";
import { SimulateOrderDialog } from "./SimulateOrderDialog";

/** Shown on every screen while Maitri's demo switch is on, and never otherwise. */
function DemoBanner() {
  const health = useHealth();
  if (health.data?.demo_allow_unreviewed_criteria !== true) return null;
  return (
    <div role="status" className="flex items-center justify-center gap-2 bg-red-700 px-4 py-2 text-sm font-semibold text-white">
      <ShieldAlert className="size-4" aria-hidden />
      <span>UNREVIEWED CRITERIA — DEMO ONLY</span>
      <span className="hidden font-normal text-red-100 sm:inline">
        · criteria not yet reviewed by a person; no case using them can be handed off
      </span>
    </div>
  );
}

function ActingAs() {
  const { userId, setUserId } = useActingUser();
  const users = useUsers();
  // A remembered user who is no longer in the list would make every write fail: use the first one.
  const first = users.data?.[0]?.id;
  const known = users.data?.some((u) => u.id === userId);
  useEffect(() => {
    if (first && known === false) setUserId(first);
  }, [first, known, setUserId]);
  return (
    <div className="flex items-center gap-2">
      <Label htmlFor="acting-as" className="text-xs text-muted-foreground">
        Acting as
      </Label>
      <Select value={userId} onValueChange={setUserId}>
        <SelectTrigger id="acting-as" aria-label="Acting as" size="sm" className="min-w-40 bg-background">
          <SelectValue placeholder="Choose a user" />
        </SelectTrigger>
        <SelectContent>
          {(users.data ?? [{ id: userId, name: userId, role: "" }]).map((u) => (
            <SelectItem key={u.id} value={u.id}>
              {u.name}
              {u.role && <span className="text-muted-foreground"> · {u.role}</span>}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

function NavLink({ to, active, children }: { to: string; active: boolean; children: ReactNode }) {
  return (
    <a
      href={to}
      aria-current={active ? "page" : undefined}
      className={cn(
        "rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground hover:bg-accent hover:text-foreground",
        active && "bg-accent text-foreground",
      )}
    >
      {children}
    </a>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const route = useRoute();
  return (
    <div className="min-h-screen">
      <DemoBanner />
      <header className="border-b bg-card">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-3 px-4 py-3 sm:px-6">
          <a href={href.queue} className="flex items-center gap-2 font-semibold">
            <span className="flex size-8 items-center justify-center rounded-md bg-primary text-primary-foreground">
              <Stethoscope className="size-4" aria-hidden />
            </span>
            <span>Prior-Auth Assistant</span>
          </a>
          <nav className="flex items-center gap-1" aria-label="Main">
            <NavLink to={href.queue} active={route.page !== "coverage"}>
              Work queue
            </NavLink>
            <NavLink to={href.coverage} active={route.page === "coverage"}>
              Coverage
            </NavLink>
          </nav>
          <div className="ml-auto flex flex-wrap items-center gap-3">
            <SimulateOrderDialog />
            <ActingAs />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">{children}</main>
    </div>
  );
}
