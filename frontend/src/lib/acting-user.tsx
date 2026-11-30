// "Acting as" (design D9): a demo stand-in for sign-in. The chosen user goes in X-Acting-User on
// every write. Remembered per browser for convenience only; production replaces this with SSO.
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

const KEY = "prior-auth.acting-user";
const DEFAULT_USER = "maitri";

type ActingUser = { userId: string; setUserId: (id: string) => void };
const Context = createContext<ActingUser | null>(null);

function remembered(): string {
  try {
    return window.localStorage.getItem(KEY) ?? DEFAULT_USER;
  } catch {
    return DEFAULT_USER;
  }
}

export function ActingUserProvider({ children }: { children: ReactNode }) {
  const [userId, setState] = useState(remembered);
  const setUserId = useCallback((id: string) => {
    setState(id);
    try {
      window.localStorage.setItem(KEY, id);
    } catch {
      // storage unavailable: the choice lasts for this page only
    }
  }, []);
  return <Context.Provider value={{ userId, setUserId }}>{children}</Context.Provider>;
}

export function useActingUser(): ActingUser {
  const value = useContext(Context);
  if (!value) throw new Error("useActingUser needs ActingUserProvider");
  return value;
}
