// A person's display name from their user ID (Task 24): names, not IDs, on screen.
import { useUsers } from "@/api/queries";

/** Maps a demo user ID to their name; "Assistant" for the agent; the ID until the list loads. */
export function useUserName(): (id: string | null | undefined) => string {
  const users = useUsers();
  return (id) => {
    if (id === "agent") return "Assistant";
    return users.data?.find((u) => u.id === id)?.name ?? id ?? "";
  };
}
